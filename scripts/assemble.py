#!/usr/bin/env python3
"""合议层：三级理论 × 四级传导 → 加权综合分 + 共振矩阵 + 四道门控 + 分项结论 + 研究结论卡（非投资建议）。"""
from __future__ import annotations

import weights
import verdicts

THEORIES = ("chan", "wyckoff", "fundflow")
THEORY_NAMES = {"chan": "缠论结构", "wyckoff": "威科夫量价", "fundflow": "资金流"}
LAYERS = ("index", "industry", "leader", "target")
LAYER_NAMES = {"index": "① 指数", "industry": "② 行业", "leader": "③ 龙头", "target": "④ 标的"}
_BIAS_CN = {"bullish": "偏多", "bearish": "偏空", "neutral": "中性", "na": "缺失"}


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _bias_of(score, hi=15, lo=-15):
    if score is None:
        return "na"
    return "bullish" if score >= hi else ("bearish" if score <= lo else "neutral")


def _eng(layer, name):
    if not layer:
        return None
    e = (layer.get("engines") or {}).get(name)
    if not isinstance(e, dict) or e.get("bias") is None:
        return None
    return e


def layer_scores(layer):
    """返回 {theory: {'bias','score','tag'}}"""
    out = {}
    c = _eng(layer, "chan")
    if c:
        tag = c.get("state", "")
        if c.get("primary_signal") and c["primary_signal"] != "none":
            tag += " / " + c["primary_signal"]
        out["chan"] = {"bias": c["bias"], "score": c["score"], "tag": tag,
                       "confidence": c.get("confidence")}
    w = _eng(layer, "wyckoff")
    if w:
        out["wyckoff"] = {"bias": w["bias"], "score": w["score"], "tag": w.get("phase", ""),
                          "confidence": w.get("confidence")}
    f = _eng(layer, "fundflow")
    if f:
        if f.get("mode") == "sina_fundflow":
            tag = "主力5日%+.2f亿" % (f.get("net5") or 0.0)
        elif f.get("mode") == "sina_fundflow_aggregate":
            tag = "成分合计5日%+.2f亿" % (f.get("net5") or 0.0)
        else:
            tag = "量价代理(MFI/CMF/OBV)"
        out["fundflow"] = {"bias": f["bias"], "score": f["score"], "tag": tag,
                           "confidence": f.get("confidence"), "mode": f.get("mode")}
    return out


def _layer_key(layer, fallback="target"):
    role = (layer or {}).get("role")
    if role in ("benchmark", "index"):
        return "index"
    if role in ("industry_proxy", "industry"):
        return "industry"
    if role in ("leader",):
        return "leader"
    if role in ("target",):
        return "target"
    return fallback


def layer_aggregate(layer, layer_key=None, regime=None):
    """加权综合：基础权重（先验+校准，可按市场状态条件化）× 置信度 × 数据质量，缺失重归一。"""
    if not layer:
        return {"bias": "na", "score": None, "confidence": 0, "weights": {}, "agreement": 0.0,
                "n_bull": 0, "n_bear": 0, "n_neutral": 0, "n_avail": 0, "regime": regime}
    sc = layer_scores(layer)
    comp = weights.compute(layer_key or _layer_key(layer), sc, regime=regime)
    comp["scores"] = {t: {"bias": sc[t]["bias"], "score": sc[t]["score"], "tag": sc[t].get("tag", "")}
                      for t in sc}
    return comp


# ---------------------------------------------------------------- 共振判定
def resonance(target_layer):
    sc = layer_scores(target_layer)
    biases = {k: sc[k]["bias"] for k in THEORIES if k in sc}
    n_b = sum(1 for b in biases.values() if b == "bullish")
    n_s = sum(1 for b in biases.values() if b == "bearish")
    n_n = sum(1 for b in biases.values() if b == "neutral")
    n_na = 3 - len(biases)
    detail = "、".join("%s=%s" % (THEORY_NAMES[k], {"bullish": "多", "bearish": "空", "neutral": "中"}.get(biases[k], "缺"))
                       for k in THEORIES if k in biases)
    if n_na >= 2:
        return {"verdict": "数据不足", "n_bull": n_b, "n_bear": n_s, "n_neutral": n_n, "detail": detail}
    if n_b == 3:
        v = "强共振（三理论同向偏多）"
    elif n_s == 3:
        v = "强共振（三理论同向偏空）"
    elif n_b == 2 and n_n == 1:
        v = "弱共振（两多一中性）"
    elif n_s == 2 and n_n == 1:
        v = "弱共振（两空一中性）"
    elif n_b == 2 and n_s == 1:
        v = "分歧（两多一空）"
    elif n_s == 2 and n_b == 1:
        v = "分歧（两空一多）"
    elif n_b == 1 and n_s == 1 and n_n == 1:
        v = "分歧（多空中各一）"
    elif n_b == 1 and n_n == 2:
        v = "偏多（一多两中性）"
    elif n_s == 1 and n_n == 2:
        v = "偏空（一空两中性）"
    else:
        v = "中性（三理论均中性）"
    return {"verdict": v, "n_bull": n_b, "n_bear": n_s, "n_neutral": n_n, "detail": detail}


def _gate(name, status, detail):
    return {"gate": name, "status": status, "detail": detail}


def _grade(label: str) -> str:
    """结论评级：A=可跟踪；B=待触发确认；C=观察/中性/分歧/降级；D=风险提示或数据不足。"""
    if "数据不足" in label:
        return "D"
    if "可跟踪" in label:
        return "A"
    if "待触发确认" in label:
        return "B"
    if "风险提示" in label or "空头共振" in label:
        return "D"
    return "C"


def _summary(scope, comp, res, label, stance, gates, trig, regime=None):
    parts = []
    if comp and comp.get("score") is not None:
        parts.append("加权综合分 %+.1f（%s）" % (comp["score"], _BIAS_CN.get(comp.get("bias"), comp.get("bias"))))
        wt = []
        for t in THEORIES:
            if t in comp.get("weights", {}):
                w = comp["weights"][t]
                wt.append("%s %+d×%.0f%%=%+.1f" % (THEORY_NAMES[t], w.get("score") or 0, w.get("pct", 0), w.get("contrib", 0)))
        if wt:
            parts.append("权重贡献：" + "；".join(wt))
        parts.append("三理论 %d多 %d空 %d中" % (comp.get("n_bull", 0), comp.get("n_bear", 0), comp.get("n_neutral", 0)))
        if regime:
            parts.append("市场状态：%s（按该状态校准条件权重）" % weights.REGIME_CN.get(regime, regime))
    gate_txt = "；".join("%s%s" % (g["gate"], {"pass": "通过", "fail": "未通过", "warn": "警示", "skipped": "豁免", "neutral": "中性"}.get(g["status"], g["status"])) for g in gates)
    parts.append("门控：" + gate_txt)
    parts.append("触发：" + {"confirmed": "已确认", "unconfirmed": "未确认", "conflict": "方向冲突", "na": "不适用"}.get(trig.get("status"), str(trig.get("status", "-"))))
    return "%s研究结论「%s」，立场：%s。%s。" % (scope, label, stance, "；".join(parts))


def evaluate(ctx: dict) -> dict:
    layers = ctx.get("layers", {})
    idx = layers.get("index") or {}
    ind = layers.get("industry")
    ldr = layers.get("leader")
    tgt = layers.get("target") or {}
    ind_meta = ctx.get("industry") or {}

    matrix = {}
    for k in LAYERS:
        if layers.get(k):
            matrix[k] = layer_scores(layers[k])
    regime = ctx.get("regime")
    aggs = {k: layer_aggregate(layers[k], k, regime=regime) for k in layers if layers.get(k)}
    vds = {k: verdicts.for_layer(layers[k], k) for k in layers if layers.get(k)}

    # ---------- 门 1：环境门（指数层）
    idx_agg = aggs.get("index", {"bias": "na", "score": None})
    idx_chan = _eng(idx, "chan") or {}
    idx_wy = _eng(idx, "wyckoff") or {}
    if idx_agg["bias"] == "na":
        env = _gate("环境门", "skipped", "指数层数据不足")
    elif idx_agg["bias"] == "bearish" or idx_chan.get("bias") == "bearish" or idx_wy.get("bias") == "bearish":
        if idx_agg["bias"] == "bearish":
            why = "指数层三引擎综合偏空（%.1f）" % (idx_agg["score"] or 0)
        else:
            why = "指数结构偏空（综合%s %.1f；缠论=%s，威科夫=%s）" % (
                {"bullish": "偏多", "neutral": "中性"}.get(idx_agg["bias"], idx_agg["bias"]),
                idx_agg["score"] or 0, idx_chan.get("state", "-"), idx_wy.get("phase", "-"))
        env = _gate("环境门", "fail", why + " → 个股买点候选降级为观察")
    else:
        env = _gate("环境门", "pass",
                    "指数层%s（综合分%.1f；缠论=%s，威科夫=%s）" % (
                        {"bullish": "偏多", "neutral": "中性"}.get(idx_agg["bias"], idx_agg["bias"]),
                        idx_agg["score"] or 0, idx_chan.get("state", "-"), idx_wy.get("phase", "-")))

    # ---------- 门 2：行业门
    if not ind:
        ind_gate = _gate("行业门", "skipped", ind_meta.get("reason") or "行业层缺失（不阻断，标记降级）")
    else:
        ind_agg = aggs.get("industry", {"bias": "na", "score": None})
        rs20 = ind_meta.get("rs_20")
        agg_flow = _eng(ind, "fundflow") or {}
        net5 = agg_flow.get("net5")
        reasons = []
        if ind_agg["bias"] == "bearish":
            reasons.append("行业层三引擎综合偏空(%.1f)" % (ind_agg["score"] or 0))
        if rs20 is not None and rs20 < 0:
            reasons.append("行业20日相对基准超额%+.2f%%（跑输）" % rs20)
        if net5 is not None and net5 < 0:
            reasons.append("行业前10成分5日主力净额%+.2f亿（净流出）" % net5)
        if ind_agg["bias"] == "na":
            ind_gate = _gate("行业门", "skipped", "行业层数据不足")
        elif reasons:
            ind_gate = _gate("行业门", "fail", "；".join(reasons) + " → 降级")
        else:
            ind_gate = _gate("行业门", "pass",
                             "行业=%s（%s），综合分%.1f，20日超额%s，5日资金%s" % (
                                 ind_meta.get("name", "-"), ind_meta.get("source", "-"),
                                 ind_agg["score"] or 0,
                                 ("%+.2f%%" % rs20) if rs20 is not None else "n/a",
                                 ("%+.2f亿" % net5) if net5 is not None else "n/a"))

    # ---------- 门 3：龙头门（确认/预警，不直接否决）
    if not ldr:
        ldr_gate = _gate("龙头门", "skipped", "无龙头层数据（行业缺失）")
    elif ldr.get("is_target"):
        ldr_gate = _gate("龙头门", "skipped", "标的同时为行业龙头，龙头层与标的层合并")
    else:
        ldr_agg = aggs.get("leader", {"bias": "na", "score": None})
        lc, lw = _eng(ldr, "chan") or {}, _eng(ldr, "wyckoff") or {}
        if ldr_agg["bias"] == "bearish":
            ldr_gate = _gate("龙头门", "warn",
                             "行业龙头 %s(%s) 综合偏空（%.1f；%s/%s）→ 风向标走弱，标的信号降一档" % (
                                 ldr.get("name", "-"), ldr.get("code", "-"), ldr_agg["score"] or 0,
                                 lc.get("primary_signal", lc.get("state", "-")), lw.get("phase", "-")))
        elif ldr_agg["bias"] == "bullish":
            ldr_gate = _gate("龙头门", "pass",
                             "行业龙头 %s(%s) 综合偏多（%.1f；%s/%s）→ 风向标配合" % (
                                 ldr.get("name", "-"), ldr.get("code", "-"), ldr_agg["score"] or 0,
                                 lc.get("primary_signal", lc.get("state", "-")), lw.get("phase", "-")))
        else:
            ldr_gate = _gate("龙头门", "neutral",
                             "行业龙头 %s(%s) 综合中性（%.1f）" % (
                                 ldr.get("name", "-"), ldr.get("code", "-"), ldr_agg["score"] or 0))

    # ---------- 共振门（标的层）
    if ctx.get("is_index"):
        res = resonance(idx)
        trig = {"status": "na", "detail": "指数研究不设30分钟触发确认"}
        gates = [env]
        inval, nobs = [], []
        c = _eng(idx, "chan")
        if c and c.get("invalidation"):
            inval.append("指数结构失效位 %.2f（%s）" % (c["invalidation"]["price"], c["invalidation"].get("basis", "")))
        if c:
            nobs.append("缠论：" + c.get("next_observation", ""))
        w = _eng(idx, "wyckoff")
        if w:
            nobs.append("威科夫：" + w.get("next_observation", ""))
        f = _eng(idx, "fundflow")
        if f:
            nobs.append("资金流：" + f.get("next_observation", ""))
        comp = aggs.get("index") or {}
        cscore, cbias = comp.get("score"), comp.get("bias", "na")
        if cbias == "bullish":
            if (res.get("n_bull") == 3 and cscore is not None and cscore >= 25):
                label, stance = "指数强共振·偏多", "偏多（研究）"
            else:
                label, stance = "指数弱共振·偏多", "偏多（研究）"
        elif cbias == "bearish":
            if (res.get("n_bear") == 3 and cscore is not None and cscore <= -25):
                label, stance = "指数强共振·偏空", "偏空（研究）"
            else:
                label, stance = "指数弱共振·偏空", "偏空（研究）"
        elif res["verdict"].startswith("分歧"):
            label, stance = "指数分歧·观察", "中性（分歧）"
        else:
            label, stance = "指数中性·观望", "中性"
        concl = {"label": label, "stance": stance, "invalidation": inval, "next_observation": nobs,
                 "grade": _grade(label), "regime": regime,
                 "summary": _summary("指数", comp, res, label, stance, gates, trig, regime),
                 "disclaimer": "只做技术结构研究，不构成投资建议，不构成买卖指令。"}
        return {"matrix": matrix, "aggregates": aggs, "gates": gates, "resonance": res,
                "trigger": trig, "verdicts": vds, "composite": comp, "conclusion": concl}

    # 标的层缺失
    tgt_sc = matrix.get("target") or {}
    if not tgt_sc:
        return {"matrix": matrix, "aggregates": aggs, "gates": [env, ind_gate, ldr_gate],
                "resonance": {"verdict": "数据不足", "detail": "标的层数据不足"},
                "trigger": {"status": "na", "detail": "-"}, "verdicts": vds,
                "composite": aggs.get("target") or {},
                "conclusion": {"label": "数据不足·无法结论", "stance": "无", "grade": "D", "invalidation": [],
                               "next_observation": ["标的日线数据不足，无法计算结构"],
                               "summary": "数据不足，未生成综合结论。",
                               "disclaimer": "只做技术结构研究，不构成投资建议，不构成买卖指令。"}}
    res = resonance(tgt)

    # ---------- 30 分钟触发确认
    tgt_full = layers.get("target") or {}
    c30 = _eng(tgt_full, "chan_30m")
    c_day = _eng(tgt_full, "chan") or {}
    if c30 is None:
        trig = {"status": "unconfirmed", "detail": "无30分钟数据（港股或数据缺失），触发级别降级为仅日线"}
    else:
        buy30 = c30.get("bias") == "bullish" or str(c30.get("primary_signal", "")).endswith("_buy_candidate")
        sell30 = c30.get("bias") == "bearish" or str(c30.get("primary_signal", "")).endswith("_sell_candidate")
        day_buy = c_day.get("bias") == "bullish" or str(c_day.get("primary_signal", "")).endswith("_buy_candidate")
        day_sell = c_day.get("bias") == "bearish" or str(c_day.get("primary_signal", "")).endswith("_sell_candidate")
        if day_buy and buy30:
            trig = {"status": "confirmed", "detail": "日线偏多且30分钟触发配合（30m：%s / %s）" % (
                c30.get("state"), c30.get("primary_signal"))}
        elif day_sell and sell30:
            trig = {"status": "confirmed", "detail": "日线偏空且30分钟触发配合（30m：%s / %s）" % (
                c30.get("state"), c30.get("primary_signal"))}
        elif (day_buy and sell30) or (day_sell and buy30):
            trig = {"status": "conflict", "detail": "日线与30分钟方向相反（30m：%s / %s）" % (
                c30.get("state"), c30.get("primary_signal"))}
        else:
            trig = {"status": "unconfirmed", "detail": "30分钟未给出同向触发（30m：%s / %s，bias=%s）" % (
                c30.get("state"), c30.get("primary_signal"), c30.get("bias"))}

    # ---------- 结论合成：加权综合分 + 门控 + 触发
    v = res["verdict"]
    comp = aggs.get("target") or {}
    cscore, cbias = comp.get("score"), comp.get("bias", "na")
    n_b, n_s = res.get("n_bull", 0), res.get("n_bear", 0)
    gate_fail = [g["gate"] for g in (env, ind_gate, ldr_gate) if g["status"] == "fail"]
    gate_warn = [g["gate"] for g in (ldr_gate,) if g["status"] == "warn"]

    if v == "数据不足" or cscore is None or cbias == "na":
        label, stance = "数据不足·无法结论", "无"
    elif cbias == "neutral":
        if n_b >= 1 and n_s >= 1:
            label, stance = "分歧·观察", "中性（分歧）"
        else:
            label, stance = "中性·观望", "中性"
    elif gate_fail:
        if cbias == "bullish":
            label, stance = "偏多信号·门控降级（观察）", "观察（门控降级）"
        else:
            label, stance = "偏空信号·门控降级（观察）", "观察（门控降级）"
    elif cbias == "bullish":
        if cscore >= 25 and n_b >= 2 and n_s == 0:
            if trig["status"] == "confirmed":
                label, stance = "强共振·可跟踪", "偏多（研究）"
            else:
                label, stance = "偏多共振·待触发确认", "偏多（研究）"
        elif cscore >= 18 and n_b >= 2 and n_s <= 1:
            if trig["status"] == "confirmed":
                label, stance = "偏多共振·可跟踪", "偏多（研究）"
            else:
                label, stance = "偏多共振·待触发确认", "偏多（研究）"
        elif n_s > 0:
            label, stance = "偏多分歧·观察", "偏多（观察）"
        else:
            label, stance = "偏多·观察（信号单薄）", "偏多（观察）"
    elif cbias == "bearish":
        if cscore <= -25 and n_s >= 2 and n_b == 0:
            label, stance = "空头共振·风险提示", "偏空（研究）"
        elif cscore <= -18 and n_s >= 2:
            label, stance = "偏空结构·等待确认", "偏空（研究）"
        else:
            label, stance = "偏空·观察", "偏空（观察）"
    else:
        if n_b >= 1 and n_s >= 1:
            label, stance = "分歧·观察", "中性（分歧）"
        else:
            label, stance = "中性·观望", "中性"

    # 龙头门 warn → 降一档
    if gate_warn and label in ("强共振·可跟踪", "弱共振·可跟踪", "偏多共振·可跟踪", "偏多共振·待触发确认"):
        label, stance = "偏多信号·龙头走弱（降档观察）", "观察（龙头降档）"

    inval = []
    if c_day.get("invalidation") and c_day["invalidation"].get("price") is not None:
        inval.append("结构失效位 %.2f：%s" % (c_day["invalidation"]["price"], c_day["invalidation"].get("basis", "")))
    wgt = _eng(tgt_full, "wyckoff")
    if wgt and wgt.get("invalidation") and wgt["invalidation"].get("price") is not None:
        inval.append("威科夫失效位 %.2f：%s" % (wgt["invalidation"]["price"], wgt["invalidation"].get("basis", "")))
    fgt = _eng(tgt_full, "fundflow")
    if fgt and fgt.get("invalidation"):
        inval.append("资金流：" + fgt["invalidation"].get("basis", ""))
    miss = []
    if res.get("n_bull") == 1 and res.get("n_neutral") == 2:
        miss.append("单理论偏多、另两理论中性：共振不足（%s）" % res.get("detail", ""))
    if res.get("n_bear") == 1 and res.get("n_neutral") == 2:
        miss.append("单理论偏空、另两理论中性：空头证据不足（%s）" % res.get("detail", ""))
    nobs = []
    if c_day.get("next_observation"):
        nobs.append("缠论（日线）：" + c_day["next_observation"])
    if c30 and c30.get("next_observation"):
        nobs.append("缠论（30分钟）：" + c30["next_observation"])
    if wgt and wgt.get("next_observation"):
        nobs.append("威科夫：" + wgt["next_observation"])
    if fgt and fgt.get("next_observation"):
        nobs.append("资金流：" + fgt["next_observation"])
    nobs.append("下一交易日收盘后复盘上述观察点；触发未确认前不升级结论")

    conclusion = {"label": label, "stance": stance, "grade": _grade(label), "regime": regime,
                  "summary": _summary("标的", comp, res, label, stance, (env, ind_gate, ldr_gate), trig, regime),
                  "invalidation": inval, "next_observation": nobs, "missing_confirm": miss,
                  "disclaimer": "本结论为技术结构研究输出，不构成投资建议，不构成买卖指令，不承诺收益。"}
    return {"matrix": matrix, "aggregates": aggs, "gates": [env, ind_gate, ldr_gate],
            "resonance": res, "trigger": trig, "verdicts": vds, "composite": comp,
            "conclusion": conclusion}
