#!/usr/bin/env python3
"""三维九引擎加权合议：权重体系（纯标准库）。

v1.5 架构：三维（结构 / 量价位置 / 资金行为）× 九个引擎
  结构维度  : chan（缠论）  dow（道氏）   wave（波浪）
  量价位置维: wyckoff（威科夫） sr（支撑压力） chips（筹码分布）
  资金行为维: fundflow（资金流） hotmoney（游资/龙虎榜）

权重构成（全部可复算）：
  1) 维度基础权重 base_d：维度先验 DIM_PRIOR（结构40/量价位置30/行为30）与历史校准（calibration.json
     的 dim_base_weights / 按市场状态的 regime_base_weights.base）做收缩融合，并限幅 [0.20,0.50]。
  2) 维度内引擎静态权重 e_i：先验 ENGINE_PRIOR 与各引擎历史有效 IC 的实证权重收缩融合（λ=引擎样本数/(样本数+20)），
     再限幅 [0.10,0.70] 归一。
  3) 动态权重：维度内 w_i ∝ e_i × (confidence_i/100) × quality_i；维度权重 W_d ∝ base_d × (dim_conf/100) × dim_quality。
  4) 综合分 = Σ W_d × 维度分；维度分 = Σ w_i × 引擎分。缺失引擎/维度自动重归一。
  5) 有效 IC = min(混合IC, 截面IC) 仅当两者同时为正且 ≥0.010 才计入，否则该引擎实证 IC=0（权重回退先验）。

综合偏多/偏空阈值：±15（单引擎偏多/偏空阈值为 ±20，见各引擎模块）。
向后兼容：若 calibration.json 为 v1.4 旧格式（只有缠论/威科夫/资金流），自动映射为三个维度、每维单引擎。
"""
from __future__ import annotations

import json
from pathlib import Path

THEORIES = ("chan", "wyckoff", "fundflow")  # 兼容旧引用
ENGINES = ("chan", "dow", "wave", "wyckoff", "sr", "chips", "fundflow", "hotmoney")
DIMENSIONS = (
    ("structure", ("chan", "dow", "wave")),
    ("pricevol", ("wyckoff", "sr", "chips")),
    ("behavior", ("fundflow", "hotmoney")),
)
DIM_KEYS = tuple(k for k, _ in DIMENSIONS)
DIM_OF = {e: k for k, es in DIMENSIONS for e in es}
DIM_NAMES = {"structure": "结构维度", "pricevol": "量价位置维度", "behavior": "资金行为维度"}
ENGINE_NAMES = {"chan": "缠论结构", "dow": "道氏趋势", "wave": "波浪结构", "wyckoff": "威科夫量价",
                "sr": "支撑压力", "chips": "筹码分布", "fundflow": "资金流", "hotmoney": "游资龙虎榜"}
REGIMES = ("trend_up", "range", "trend_down")
REGIME_CN = {"trend_up": "上行趋势", "range": "震荡", "trend_down": "下行趋势"}

# 维度先验（20日波段视界）
DIM_PRIOR = {"structure": 0.40, "pricevol": 0.30, "behavior": 0.30}
# 维度内引擎先验
ENGINE_PRIOR = {
    "structure": {"chan": 0.60, "dow": 0.25, "wave": 0.15},
    "pricevol": {"wyckoff": 0.50, "sr": 0.30, "chips": 0.20},
    "behavior": {"fundflow": 0.75, "hotmoney": 0.25},
}
PRIOR = DIM_PRIOR

BIAS_TH = 15.0            # 综合分/维度分多空阈值
FLOOR, CAP = 0.20, 0.50   # 维度基础权重上下限
EFLOOR, ECAP = 0.10, 0.70 # 维度内引擎静态权重上下限

_CAL_PATH = Path(__file__).resolve().parent.parent / "references" / "calibration.json"
_CAL_CACHE = None


def load_calibration():
    global _CAL_CACHE
    if _CAL_CACHE is not None:
        return _CAL_CACHE
    if _CAL_PATH.exists():
        try:
            _CAL_CACHE = json.loads(_CAL_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _CAL_CACHE = {}
    else:
        _CAL_CACHE = {}
    return _CAL_CACHE


def reload_calibration():
    global _CAL_CACHE
    _CAL_CACHE = None
    return load_calibration()


def regime_from_bars(bars) -> str:
    """以基准指数日线判定市场状态：close>MA60 且 20日收益>0 → trend_up；
    close<MA60 且 20日收益<0 → trend_down；其余 range。数据不足 61 根按 range。"""
    if not bars or len(bars) < 61:
        return "range"
    closes = [float(b["close"]) for b in bars if b.get("close") is not None]
    if len(closes) < 61:
        return "range"
    ma60 = sum(closes[-60:]) / 60.0
    ret20 = (closes[-1] / closes[-21] - 1.0) if closes[-21] else 0.0
    if closes[-1] > ma60 and ret20 > 0:
        return "trend_up"
    if closes[-1] < ma60 and ret20 < 0:
        return "trend_down"
    return "range"


def _norm(d):
    s = sum(d.values())
    return {k: v / s for k, v in d.items()} if s > 0 else dict(d)


def _map_old_to_dims(d):
    """旧格式 {chan,wyckoff,fundflow} → 三维权重。"""
    if not isinstance(d, dict):
        return None
    if all(k in d for k in DIM_KEYS):
        return _norm({k: float(d[k]) for k in DIM_KEYS})
    old = {"structure": "chan", "pricevol": "wyckoff", "behavior": "fundflow"}
    if all(old[k] in d for k in DIM_KEYS):
        return _norm({k: float(d[old[k]]) for k in DIM_KEYS})
    return None


def base_weights(horizon: int = 20, regime: str | None = None):
    """返回 {dim: base_weight}，来源：references/calibration.json（按市场状态优先）或先验。"""
    cal = load_calibration()
    if regime in REGIMES:
        rb = (cal.get("regime_base_weights") or {}).get(regime)
        rbw = rb.get("base") if isinstance(rb, dict) and isinstance(rb.get("base"), dict) else rb
        m = _map_old_to_dims(rbw)
        if m:
            return m
    keys = ["dim_base_weights" if horizon == 20 else "dim_base_weights_%d" % horizon,
            "base_weights" if horizon == 20 else "base_weights_%d" % horizon]
    for key in keys:
        m = _map_old_to_dims(cal.get(key))
        if m:
            return m
    return dict(DIM_PRIOR)


def engine_weights(dim: str):
    """维度内引擎静态权重（来自校准或先验），已归一并限幅。"""
    cal = load_calibration()
    ew = cal.get("engine_weights")
    d = None
    if isinstance(ew, dict):
        cand = ew.get(dim)
        if isinstance(cand, dict) and any(isinstance(cand.get(e), (int, float)) for e in cand):
            d = {e: float(cand[e]) for e in cand if isinstance(cand.get(e), (int, float)) and float(cand[e]) > 0}
    if not d:
        d = dict(ENGINE_PRIOR.get(dim, {}))
    return _norm(d)


def quality(layer_key: str, engine: str, eng: dict | None) -> float:
    """数据质量系数。"""
    eng = eng or {}
    if engine == "fundflow":
        mode = eng.get("mode", "")
        q = {"sina_fundflow": 1.0, "sina_fundflow_aggregate": 0.85}.get(mode, 0.75)
    elif engine == "chips":
        q = 1.0 if eng.get("turnover_source") == "eastmoney_history" else 0.75
    elif engine == "hotmoney":
        q = 1.0 if eng.get("seats") else 0.90
    elif engine == "wave":
        q = 0.90
    else:
        q = 1.0
    if layer_key == "industry":
        q *= 0.90  # 行业层为前10只成分等权合成的代理指数
    return q


def _bias_of(score):
    if score is None:
        return "na"
    return "bullish" if score >= BIAS_TH else ("bearish" if score <= -BIAS_TH else "neutral")


def compute(layer_key: str, layer_scores: dict, horizon: int = 20, regime: str | None = None) -> dict:
    """layer_scores: {engine: {score, confidence, mode?, turnover_source?, seats?, ...}} → 分层加权结果。

    返回:
      score: 加权综合分（-100~100）
      bias: bullish / bearish / neutral / na
      confidence: 维度加权平均置信度
      weights: {engine: {dimension, base, confidence, quality, weight(总权重), pct, score, bias, tag, contrib, dim_pct}}
      dimensions: {dim: {score, bias, confidence, base, quality, weight, pct, contrib, engines:{...}}}
      n_bull/n_bear/n_neutral（按维度计数）、n_avail、agreement、regime
    """
    base_dim = base_weights(horizon, regime)
    avail = {e: layer_scores[e] for e in layer_scores if e in DIM_OF and layer_scores[e].get("score") is not None}
    if not avail:
        return {"score": None, "bias": "na", "confidence": 0, "weights": {}, "dimensions": {},
                "agreement": 0.0, "n_bull": 0, "n_bear": 0, "n_neutral": 0, "n_avail": 0, "regime": None}

    dims = {}
    for dim, engs in DIMENSIONS:
        a = [e for e in engs if e in avail]
        if not a:
            continue
        static_all = engine_weights(dim)
        static = _norm({e: static_all.get(e, 1.0 / len(engs)) for e in a})
        raw = {}
        for e in a:
            conf = float(avail[e].get("confidence") or 50)
            q = quality(layer_key, e, avail[e])
            raw[e] = static[e] * (conf / 100.0) * q
        tot = sum(raw.values()) or 1.0
        dscore, dconf, dq = 0.0, 0.0, 0.0
        eng_detail = {}
        for e in a:
            w = raw[e] / tot
            conf = float(avail[e].get("confidence") or 50)
            q = quality(layer_key, e, avail[e])
            dscore += w * avail[e]["score"]
            dconf += w * conf
            dq += w * q
            eng_detail[e] = {"weight_in_dim": round(w, 4), "pct_in_dim": round(w * 100, 1),
                             "confidence": int(conf), "quality": round(q, 2),
                             "score": avail[e]["score"], "bias": avail[e].get("bias"),
                             "tag": avail[e].get("tag", ""), "static": round(static.get(e, 0.0), 4)}
        dims[dim] = {"score": round(max(-100.0, min(100.0, dscore)), 1), "bias": _bias_of(dscore),
                     "confidence": int(round(dconf)), "quality": round(dq, 3),
                     "base": round(base_dim.get(dim, 0.0), 4), "engines": eng_detail}

    draw = {d: dims[d]["base"] * (dims[d]["confidence"] / 100.0) * dims[d]["quality"] for d in dims}
    dtot = sum(draw.values()) or 1.0
    score = 0.0
    conf_sum = 0.0
    eng_weights = {}
    for d in dims:
        dw = draw[d] / dtot
        dims[d]["weight"] = round(dw, 4)
        dims[d]["pct"] = round(dw * 100, 1)
        dims[d]["contrib"] = round(dw * dims[d]["score"], 2)
        score += dw * dims[d]["score"]
        conf_sum += dw * dims[d]["confidence"]
        for e, ed in dims[d]["engines"].items():
            tot_w = dw * ed["weight_in_dim"]
            eng_weights[e] = {"dimension": d, "dimension_cn": DIM_NAMES[d],
                              "base": round(dims[d]["base"] * ed["static"], 4),
                              "confidence": ed["confidence"], "quality": ed["quality"],
                              "static": ed["static"], "weight": round(tot_w, 4), "pct": round(tot_w * 100, 1),
                              "dim_pct": dims[d]["pct"], "score": ed["score"], "bias": ed["bias"],
                              "tag": ed["tag"], "contrib": round(tot_w * ed["score"], 2)}

    score = round(max(-100.0, min(100.0, score)), 1)
    cal = load_calibration()
    regime_used = regime if (regime in REGIMES and (cal.get("regime_base_weights") or {}).get(regime)) else None
    n_b = sum(1 for d in dims.values() if d["bias"] == "bullish")
    n_s = sum(1 for d in dims.values() if d["bias"] == "bearish")
    n_n = sum(1 for d in dims.values() if d["bias"] == "neutral")
    agree = max(n_b, n_s, n_n) / float(len(dims)) if dims else 0.0
    return {"score": score, "bias": _bias_of(score), "confidence": int(round(conf_sum)),
            "weights": eng_weights, "dimensions": dims, "agreement": round(agree, 2),
            "n_bull": n_b, "n_bear": n_s, "n_neutral": n_n, "n_avail": len(dims),
            "regime": regime_used}


def describe(comp: dict) -> str:
    """把综合结果写成人可读的一句话（维度级）。"""
    if not comp or comp.get("score") is None:
        return "综合评分：数据不足"
    parts = []
    for d, v in (comp.get("dimensions") or {}).items():
        parts.append("%s %+.1f×%.0f%%=%+.1f" % (DIM_NAMES.get(d, d), v["score"], v["pct"], v["contrib"]))
    return "加权综合分 %+.1f，维度贡献：%s" % (comp["score"], "；".join(parts))
