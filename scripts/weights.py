#!/usr/bin/env python3
"""三维加权合议：权重体系（纯标准库）。

权重构成（三层，全部可复算）：
  1) 基础权重 base_i：理论先验 prior_i 与历史校准 empirical_i 的收缩融合
       w_base = normalize( λ·w_emp + (1-λ)·w_prior )，λ = N/(N+20)
       并做上下限 [0.20, 0.50] 与再归一，避免小样本过拟合或单一理论被清零。
  2) 动态调整：w_i ∝ base_i × (confidence_i/100) × quality_i
       confidence_i：引擎自报置信度（结构完整性/数据可得性）
       quality_i   ：数据质量系数（真实资金流 1.0；板块合计 0.85；量价代理 0.75；行业合成指数 ×0.90）
  3) 缺失重归一：只对可用的引擎归一化，缺项不贡献分数。

综合评分 = Σ w_i · score_i ，w_i 为归一化后的动态权重。
综合偏多/偏空阈值：±15（单引擎偏多/偏空阈值为 ±20，见 chan.py/wyckoff.py/fundflow.py）。
"""
from __future__ import annotations

import json
from pathlib import Path

THEORIES = ("chan", "wyckoff", "fundflow")
REGIMES = ("trend_up", "range", "trend_down")
REGIME_CN = {"trend_up": "上行趋势", "range": "震荡", "trend_down": "下行趋势"}

# 理论先验（20日波段视界）：缠论提供主结构与失效位，威科夫提供量价阶段，资金流提供需求证据但口径为分档推断
PRIOR = {"chan": 0.40, "wyckoff": 0.30, "fundflow": 0.30}

# 无校准文件时的回退基础权重（=先验）
_DEFAULT_BASE = dict(PRIOR)

BIAS_TH = 15.0          # 综合分多空阈值
FLOOR, CAP = 0.20, 0.50  # 基础权重上下限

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


def base_weights(horizon: int = 20, regime: str | None = None):
    """返回 {theory: base_weight}，来源：references/calibration.json（按市场状态优先）或先验。"""
    cal = load_calibration()
    if regime in REGIMES:
        rb = (cal.get("regime_base_weights") or {}).get(regime)
        rbw = rb.get("base") if isinstance(rb, dict) and isinstance(rb.get("base"), dict) else rb
        if isinstance(rbw, dict) and all(isinstance(rbw.get(t), (int, float)) for t in THEORIES):
            s = sum(rbw[t] for t in THEORIES)
            if s > 0:
                return {t: rbw[t] / s for t in THEORIES}
    key = "base_weights" if horizon == 20 else "base_weights_%d" % horizon
    bw = cal.get(key)
    if isinstance(bw, dict) and all(isinstance(bw.get(t), (int, float)) for t in THEORIES):
        s = sum(bw[t] for t in THEORIES)
        if s > 0:
            return {t: bw[t] / s for t in THEORIES}
    return dict(_DEFAULT_BASE)


def quality(layer_key: str, engine: str, eng: dict | None) -> float:
    """数据质量系数。"""
    if engine == "fundflow":
        mode = (eng or {}).get("mode", "")
        q = {"sina_fundflow": 1.0, "sina_fundflow_aggregate": 0.85}.get(mode, 0.75)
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
    """layer_scores: {theory: {'score','confidence','bias','tag'}} → 加权综合结果。

    返回:
      score: 加权综合分（-100~100）
      bias: bullish / bearish / neutral / na
      confidence: 加权平均置信度
      weights: {theory: {base, confidence, quality, raw, weight, pct, score, contrib}}
      agreement: 三理论偏置一致度（0~1，同号占比）
      n_bull/n_bear/n_neutral
    """
    base = base_weights(horizon, regime)
    avail = [t for t in THEORIES if t in layer_scores and layer_scores[t].get("score") is not None]
    if not avail:
        return {"score": None, "bias": "na", "confidence": 0, "weights": {}, "agreement": 0.0,
                "n_bull": 0, "n_bear": 0, "n_neutral": 0, "n_avail": 0, "regime": regime}

    detail, raws = {}, {}
    for t in avail:
        e = layer_scores[t]
        conf = float(e.get("confidence") or 50)
        q = quality(layer_key, t, e)
        raw = base.get(t, 1.0 / 3.0) * (conf / 100.0) * q
        raws[t] = raw
        detail[t] = {"base": round(base.get(t, 0.0), 4), "confidence": int(conf), "quality": round(q, 2),
                     "score": e.get("score"), "bias": e.get("bias"), "tag": e.get("tag", "")}
    total = sum(raws.values()) or 1.0
    score = 0.0
    conf_sum = 0.0
    for t in avail:
        w = raws[t] / total
        contrib = w * layer_scores[t]["score"]
        score += contrib
        conf_sum += w * float(layer_scores[t].get("confidence") or 50)
        detail[t].update({"weight": round(w, 4), "pct": round(w * 100, 1), "contrib": round(contrib, 2)})

    score = round(max(-100.0, min(100.0, score)), 1)
    regime_used = regime if (regime in REGIMES and (load_calibration().get("regime_base_weights") or {}).get(regime)) else None
    n_b = sum(1 for t in avail if layer_scores[t].get("bias") == "bullish")
    n_s = sum(1 for t in avail if layer_scores[t].get("bias") == "bearish")
    n_n = sum(1 for t in avail if layer_scores[t].get("bias") == "neutral")
    agree = max(n_b, n_s, n_n) / float(len(avail)) if avail else 0.0
    return {"score": score, "bias": _bias_of(score), "confidence": int(round(conf_sum)),
            "weights": detail, "agreement": round(agree, 2),
            "n_bull": n_b, "n_bear": n_s, "n_neutral": n_n, "n_avail": len(avail),
            "regime": regime_used}


def describe(comp: dict) -> str:
    """把综合结果写成人可读的一句话。"""
    if not comp or comp.get("score") is None:
        return "综合评分：数据不足"
    parts = []
    for t in THEORIES:
        if t in comp["weights"]:
            w = comp["weights"][t]
            parts.append("%s %+d×%.0f%%=%+.1f" % (t, w["score"], w["pct"], w["contrib"]))
    return "加权综合分 %+.1f（%s），权重：" % (comp["score"], parts)
