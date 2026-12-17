#!/usr/bin/env python3
"""三理论分项结论：为缠论 / 威科夫 / 资金流分别生成独立、可读、带关键位的结论段。"""
from __future__ import annotations

from report_common import (bias_cn, phase_cn, signal_cn, state_cn, LAYER_FULL, num, signed)

CAVEAT = {
    "chan": "structure_proxy：包含/分型/笔为规则实现，线段为笔序列分型代理，中枢为三笔重叠；买卖点均为候选，不等同 strict_chanlun。",
    "wyckoff": "wyckoff_proxy：阶段与 Spring/UTAD/放量滞涨等均为阈值规则代理，不等同经典威科夫主观判读。",
    "dow": "dow_proxy：摆动结构=分形枢轴 HH/HL，周线主趋势与均线排列作交叉验证；不等同经典道氏原文判读。",
    "wave": "wave_proxy：ZigZag 摆动段数近似浪级 + 斐波那契回撤，非严格艾略特计数，置信度较低。",
    "sr": "sr_proxy：分形枢轴聚类 + 均线 + 斐波那契 + 区间高低点；赔率仅研究参考。",
    "chips": "chips_proxy：日线换手衰减三角形分布模型；换手率来自东财历史或流通股本估算，不代表真实账户持仓。",
    "hotmoney": "hotmoney_proxy：东财龙虎榜与买方席位；席位名称为经验归类，龙虎榜仅覆盖异动股，未上榜按中性处理。",
}
_LAYER_PREFIX = {"index": "指数层", "industry": "行业层", "leader": "龙头层", "target": ""}
_ENGINE_CN = {"chan": "缠论结构", "dow": "道氏趋势", "wave": "波浪结构", "wyckoff": "威科夫量价",
              "sr": "支撑压力", "chips": "筹码分布", "fundflow": "资金流", "hotmoney": "游资龙虎榜"}


def _clean(s):
    return str(s or "").strip().rstrip("。；; ")


def _bias_tag(bias, score, conf):
    return "%s（%+d，置信 %d%%）" % (bias_cn(bias), score if score is not None else 0, conf or 0)


def _empty(engine, layer_label):
    nm = _ENGINE_CN.get(engine, engine)
    return {"engine": engine, "available": False, "bias": "na", "bias_cn": "缺失",
            "score": None, "confidence": 0,
            "headline": "%s：数据缺失" % nm, "text": "%s%s：数据缺失，未参与综合评分。" % (layer_label, nm),
            "key_levels": [], "caveat": CAVEAT.get(engine, "")}


def chan_verdict(c, layer_label="", period="日线"):
    if not c or c.get("score") is None:
        return _empty("chan", layer_label)
    state = state_cn(c.get("state"))
    sig = signal_cn(c.get("primary_signal"))
    parts = ["%s缠论结构（%s，structure_proxy）：结构处于「%s」，主信号为「%s」。" % (layer_label, period, state, sig)]

    desc = ""
    for s in c.get("signals") or []:
        if s.get("type") == c.get("primary_signal") and s.get("desc"):
            desc = _clean(s["desc"])
            break
    if desc:
        parts.append("信号依据：%s。" % desc)
    elif c.get("primary_signal") in ("none", None):
        parts.append("当前未出现满足门槛的一/二/三类买卖点候选。")

    lc = c.get("last_center")
    if lc:
        parts.append("最近中枢区间 %s ~ %s，zd=%.2f / zg=%.2f（%d 笔%s）；价格%s。" % (
            lc.get("start_date", "-"), lc.get("end_date", "-"), lc["zd"], lc["zg"], lc.get("strokes", 0),
            "，已延伸" if lc.get("extended") else "",
            {"above_center": "在中枢上方运行", "below_center": "在中枢下方运行",
             "center_oscillation": "在中枢内震荡", "center_breakout_hold": "突破中枢上沿后守住",
             "breakdown_hold": "跌破中枢下沿后反抽受制"}.get(c.get("state"), "围绕中枢运行")))
    else:
        parts.append("尚未形成有效中枢（笔=%s），结构处于趋势未完成状态。" % c.get("strokes_count", "-"))

    dv = c.get("divergence")
    if dv:
        parts.append("背驰：%s（%s级，力度比 %.2f，比较 %s~%s 与 %s~%s）。" % (
            _clean(dv.get("note", "")), "线段" if dv.get("level") == "segment" else "笔",
            dv.get("force_ratio", 0), dv["move_a"]["start_date"], dv["move_a"]["end_date"],
            dv["move_b"]["start_date"], dv["move_b"]["end_date"]))
    else:
        parts.append("当前未识别到同级别背驰。")

    parts.append("结构评分 %+d、置信 %d%%，分项结论判定为 **%s**。" % (
        c.get("score", 0), c.get("confidence", 0), bias_cn(c.get("bias"))))

    key_levels = []
    inv = c.get("invalidation")
    if inv and inv.get("price") is not None:
        key_levels.append("失效位 %.2f：%s" % (inv["price"], _clean(inv.get("basis", ""))))
    if lc:
        key_levels.append("中枢上沿 %.2f / 下沿 %.2f" % (lc["zg"], lc["zd"]))
    if key_levels:
        parts.append("关键位：%s。" % "；".join(key_levels))
    if c.get("next_observation"):
        parts.append("观察点：%s。" % _clean(c["next_observation"]))

    return {
        "engine": "chan", "available": True, "bias": c.get("bias"), "bias_cn": bias_cn(c.get("bias")),
        "score": c.get("score"), "confidence": c.get("confidence"),
        "headline": "缠论：%s（%+d）｜%s" % (bias_cn(c.get("bias")), c.get("score", 0), sig),
        "text": "".join(parts), "key_levels": key_levels, "caveat": CAVEAT["chan"],
        "state": c.get("state"), "signal": c.get("primary_signal"),
    }


def wyckoff_verdict(w, layer_label="", period="日线"):
    if not w or w.get("score") is None:
        return _empty("wyckoff", layer_label)
    parts = ["%s威科夫量价（%s，wyckoff_proxy）：当前阶段为「%s」——%s。" % (
        layer_label, period, phase_cn(w.get("phase")), _clean(w.get("phase_desc", "")))]
    box = w.get("box")
    if box:
        parts.append("箱体 %.2f ~ %.2f（宽度 %.1f%%，前序趋势 %+.1f%%），上涨/下跌日均量比 %s。" % (
            box["low"], box["high"], box.get("width_pct", 0), w.get("prior_trend_pct", 0),
            num(w.get("vol_price_ratio"))))
    evs = w.get("events") or []
    if evs:
        ev_txt = "；".join("%s（%s）" % (_clean(e.get("desc", "")), e.get("date", "")) for e in evs[:2])
        parts.append("近端量价事件：%s。" % ev_txt)
    else:
        parts.append("近端未触发 Spring / UTAD / 放量滞涨 / 缩量回调等阈值事件。")
    parts.append("量价评分 %+d、置信 %d%%，分项结论判定为 **%s**。" % (
        w.get("score", 0), w.get("confidence", 0), bias_cn(w.get("bias"))))
    key_levels = []
    inv = w.get("invalidation")
    if inv and inv.get("price") is not None:
        key_levels.append("失效位 %.2f：%s" % (inv["price"], _clean(inv.get("basis", ""))))
    if box:
        key_levels.append("箱体上沿 %.2f / 下沿 %.2f" % (box["high"], box["low"]))
    if key_levels:
        parts.append("关键位：%s。" % "；".join(key_levels))
    if w.get("next_observation"):
        parts.append("观察点：%s。" % _clean(w["next_observation"]))
    return {
        "engine": "wyckoff", "available": True, "bias": w.get("bias"), "bias_cn": bias_cn(w.get("bias")),
        "score": w.get("score"), "confidence": w.get("confidence"),
        "headline": "威科夫：%s（%+d）｜%s" % (bias_cn(w.get("bias")), w.get("score", 0), phase_cn(w.get("phase"))),
        "text": "".join(parts), "key_levels": key_levels, "caveat": CAVEAT["wyckoff"],
        "phase": w.get("phase"),
    }


def flow_verdict(f, layer_label=""):
    if not f or f.get("score") is None:
        return _empty("fundflow", layer_label)
    mode = f.get("mode", "")
    parts = []
    caveat = ""
    if mode in ("sina_fundflow", "sina_fundflow_aggregate"):
        if mode == "sina_fundflow":
            parts.append("%s资金流（新浪个股资金流，按单笔金额分档推断口径）：最新交易日 %s 主力净流入 %+.2f 亿，净流入率 %s%%，近5日累计 %+.2f 亿、近10日累计 %+.2f 亿，10日净流入 %s/10 天，连续%s %s 日，近5日超大单净额 %+.2f 亿。" % (
                layer_label, f.get("data_date", "-"), f.get("netamount_latest") or 0.0,
                num(f.get("ratio_latest")), f.get("net5") or 0.0, f.get("net10") or 0.0,
                f.get("pos_days_10", "-"),
                "净流入" if (f.get("consec_days") or 0) >= 0 else "净流出", abs(f.get("consec_days") or 0),
                f.get("r0_5") or 0.0))
            caveat = "主力净额为超大单+大单的按单笔金额分档推断值，非真实席位数据。"
        else:
            parts.append("%s资金流（行业前 %d 只成分股主力净额合计，新浪分档口径）：近5日合计 %+.2f 亿、近10日合计 %+.2f 亿，10日净流入 %s/10 天，连续%s %s 日。" % (
                layer_label, f.get("members_count", 0), f.get("net5") or 0.0, f.get("net10") or 0.0,
                f.get("pos_days_10", "-"),
                "净流入" if (f.get("consec_days") or 0) >= 0 else "净流出", abs(f.get("consec_days") or 0)))
            caveat = "板块资金为成分股主力净额加总，属代理口径，不代表个股真实资金。"
        parts.append("资金评分 %+d、置信 %d%%，分项结论判定为 **%s**。" % (
            f.get("score", 0), f.get("confidence", 0), bias_cn(f.get("bias"))))
    else:
        ind = f.get("indicators") or {}
        parts.append("%s资金流（量价代理口径，因数据不可得降级）：MFI14=%s、CMF20=%s、OBV20日斜率=%s、5日量比=%s；评分 %+d、置信 %d%%，分项结论判定为 **%s**。" % (
            layer_label, num(ind.get("mfi14"), 1), num(ind.get("cmf20"), 3), num(ind.get("obv_slope20")),
            num(ind.get("vol_ratio5")), f.get("score", 0), f.get("confidence", 0), bias_cn(f.get("bias"))))
        caveat = "volume_price_proxy（MFI/CMF/OBV 量价代理），不含真实资金分档数据，只做量价近似，置信度低于真实资金流。"
    if f.get("next_observation"):
        parts.append("观察点：%s。" % _clean(f["next_observation"]))
    mode_cn = {"sina_fundflow": "新浪个股资金流", "sina_fundflow_aggregate": "板块资金合计",
               "volume_price_proxy": "量价代理"}.get(mode, mode or "—")
    headline_tag = "量价代理" if mode == "volume_price_proxy" else ("主力5日%+.2f亿" % (f.get("net5") or 0.0) if mode == "sina_fundflow" else "成分合计5日%+.2f亿" % (f.get("net5") or 0.0))
    return {
        "engine": "fundflow", "available": True, "bias": f.get("bias"), "bias_cn": bias_cn(f.get("bias")),
        "score": f.get("score"), "confidence": f.get("confidence"), "mode": mode, "mode_cn": mode_cn,
        "headline": "资金流：%s（%+d）｜%s" % (bias_cn(f.get("bias")), f.get("score", 0), headline_tag),
        "text": "".join(parts), "key_levels": [], "caveat": caveat or "量价代理口径。",
    }


def dow_verdict(d, layer_label="", period="日线"):
    if not d or d.get("score") is None:
        return _empty("dow", layer_label)
    parts = ["%s道氏趋势（%s，dow_proxy）：当前判定「%s」，评分 %+d、置信 %d%%。" % (
        layer_label, period, d.get("trend", "-"), d.get("score", 0), d.get("confidence", 0))]
    reasons = d.get("reasons") or []
    if reasons:
        parts.append("依据：%s。" % "；".join(_clean(r) for r in reasons[:5]))
    wk = d.get("weekly") or {}
    if wk:
        parts.append("周线主要趋势：%s（周线MA10=%.2f / MA30=%.2f）。" % (
            {"up": "向上", "down": "向下", "range": "震荡"}.get(wk.get("trend"), "-"),
            wk.get("ma10") or 0, wk.get("ma30") or 0))
    else:
        parts.append("周线数据不足，主趋势判断仅依赖日线。")
    key_levels = []
    inv = d.get("invalidation")
    if inv and inv.get("price") is not None:
        key_levels.append("失效位 %.2f：%s" % (inv["price"], _clean(inv.get("basis", ""))))
    if key_levels:
        parts.append("关键位：%s。" % "；".join(key_levels))
    if d.get("next_observation"):
        parts.append("观察点：%s。" % _clean(d["next_observation"]))
    return {"engine": "dow", "available": True, "bias": d.get("bias"), "bias_cn": bias_cn(d.get("bias")),
            "score": d.get("score"), "confidence": d.get("confidence"),
            "headline": "道氏：%s（%+d）｜%s" % (bias_cn(d.get("bias")), d.get("score", 0), d.get("trend", "")),
            "text": "".join(parts), "key_levels": key_levels, "caveat": CAVEAT["dow"], "state": d.get("trend_state")}


def wave_verdict(w, layer_label="", period="日线"):
    if not w or w.get("score") is None:
        return _empty("wave", layer_label)
    parts = ["%s波浪结构（%s，wave_proxy）：浪型代理「%s」，评分 %+d、置信 %d%%。" % (
        layer_label, period, w.get("wave", "-"), w.get("score", 0), w.get("confidence", 0))]
    reasons = w.get("reasons") or []
    if reasons:
        parts.append("依据：%s。" % "；".join(_clean(r) for r in reasons[:5]))
    fib = w.get("fib")
    if fib and w.get("ratio") is not None:
        if "l500" in fib:
            parts.append("斐波那契回撤 %.1f%%（0.382/0.5/0.618 = %.2f / %.2f / %.2f）。" % (
                w["ratio"] * 100, fib["l382"], fib["l500"], fib["l618"]))
        elif "r500" in fib:
            parts.append("斐波那契反弹 %.1f%%（0.382/0.5/0.618 = %.2f / %.2f / %.2f）。" % (
                w["ratio"] * 100, fib["r382"], fib["r500"], fib["r618"]))
    key_levels = []
    inv = w.get("invalidation")
    if inv and inv.get("price") is not None:
        key_levels.append("失效位 %.2f：%s" % (inv["price"], _clean(inv.get("basis", ""))))
    if key_levels:
        parts.append("关键位：%s。" % "；".join(key_levels))
    if w.get("next_observation"):
        parts.append("观察点：%s。" % _clean(w["next_observation"]))
    return {"engine": "wave", "available": True, "bias": w.get("bias"), "bias_cn": bias_cn(w.get("bias")),
            "score": w.get("score"), "confidence": w.get("confidence"),
            "headline": "波浪：%s（%+d）｜%s" % (bias_cn(w.get("bias")), w.get("score", 0), w.get("wave", "")),
            "text": "".join(parts), "key_levels": key_levels, "caveat": CAVEAT["wave"], "state": w.get("context")}


def sr_verdict(s, layer_label="", period="日线"):
    if not s or s.get("score") is None:
        return _empty("sr", layer_label)
    parts = ["%s支撑压力（%s，sr_proxy）：评分 %+d、置信 %d%%。" % (
        layer_label, period, s.get("score", 0), s.get("confidence", 0))]
    ns, nr = s.get("nearest_support"), s.get("nearest_resistance")
    lv = []
    if ns:
        lv.append("最近支撑 %.2f（强度%d，%s）" % (ns["price"], ns["strength"], "/".join(ns.get("types", [])[:3])))
    if nr:
        lv.append("最近压力 %.2f（强度%d，%s）" % (nr["price"], nr["strength"], "/".join(nr.get("types", [])[:3])))
    if lv:
        parts.append("；".join(lv) + "。")
    if s.get("rr") is not None:
        parts.append("上方空间 %.1f%% / 下方空间 %.1f%%，赔率 %.2f（研究参考）。" % (
            s.get("up_room_pct") or 0, s.get("down_room_pct") or 0, s["rr"]))
    reasons = s.get("reasons") or []
    if reasons:
        parts.append("依据：%s。" % "；".join(_clean(r) for r in reasons[:4]))
    key_levels = []
    inv = s.get("invalidation")
    if inv and inv.get("price") is not None:
        key_levels.append("失效位 %.2f：%s" % (inv["price"], _clean(inv.get("basis", ""))))
    if s.get("next_observation"):
        parts.append("观察点：%s。" % _clean(s["next_observation"]))
    return {"engine": "sr", "available": True, "bias": s.get("bias"), "bias_cn": bias_cn(s.get("bias")),
            "score": s.get("score"), "confidence": s.get("confidence"),
            "headline": "支撑压力：%s（%+d）｜支撑%s/压力%s" % (
                bias_cn(s.get("bias")), s.get("score", 0),
                ("%.2f" % ns["price"]) if ns else "-", ("%.2f" % nr["price"]) if nr else "-"),
            "text": "".join(parts), "key_levels": key_levels, "caveat": CAVEAT["sr"], "state": s.get("range_position")}


def chips_verdict(c, layer_label="", period="日线"):
    if not c or c.get("score") is None:
        return _empty("chips", layer_label)
    parts = ["%s筹码分布（%s，chips_proxy）：状态「%s」，评分 %+d、置信 %d%%。" % (
        layer_label, period, c.get("state", "-"), c.get("score", 0), c.get("confidence", 0))]
    parts.append("获利盘 %.0f%%、平均成本 %.2f、主筹码峰 %.2f（占筹码 %.0f%%）、90%%成本区间 %.2f~%.2f（集中度 %.1f%%）；换手率来源=%s。" % (
        (c.get("profit_ratio") or 0) * 100, c.get("avg_cost") or 0, c.get("peak_price") or 0,
        c.get("peak_share") or 0, (c.get("cost_range90") or [0, 0])[0], (c.get("cost_range90") or [0, 0])[1],
        c.get("conc90") or 0, c.get("turnover_source", "-")))
    reasons = c.get("reasons") or []
    if reasons:
        parts.append("依据：%s。" % "；".join(_clean(r) for r in reasons[:4]))
    key_levels = []
    inv = c.get("invalidation")
    if inv and inv.get("price") is not None:
        key_levels.append("关键位 %.2f：%s" % (inv["price"], _clean(inv.get("basis", ""))))
    if c.get("next_observation"):
        parts.append("观察点：%s。" % _clean(c["next_observation"]))
    return {"engine": "chips", "available": True, "bias": c.get("bias"), "bias_cn": bias_cn(c.get("bias")),
            "score": c.get("score"), "confidence": c.get("confidence"),
            "headline": "筹码：%s（%+d）｜%s" % (bias_cn(c.get("bias")), c.get("score", 0), c.get("state", "")),
            "text": "".join(parts), "key_levels": key_levels, "caveat": CAVEAT["chips"], "state": c.get("state")}


def hotmoney_verdict(h, layer_label="", period="日线"):
    if not h or h.get("score") is None:
        return _empty("hotmoney", layer_label)
    parts = ["%s游资龙虎榜（%s，hotmoney_proxy）：状态「%s」，评分 %+d、置信 %d%%。" % (
        layer_label, period, h.get("state", "-"), h.get("score", 0), h.get("confidence", 0))]
    if h.get("lhb_count_60"):
        parts.append("近60日上榜 %d 次，最近 %s（距今 %s 天）净买 %+.2f 亿（占成交 %s%%），近60日累计净买 %+.2f 亿；%s%s。" % (
            h.get("lhb_count_60", 0), h.get("last_date", "-"), h.get("days_since", "-"),
            h.get("net_buy_latest") or 0, h.get("net_ratio_pct"), h.get("net_buy_60") or 0,
            "有机构买入；" if h.get("inst") else "", "有北向席位；" if h.get("north") else ""))
    else:
        parts.append("近60日未上榜，无游资/机构席位异动（按中性处理）。")
    fam = h.get("famous_seats") or []
    if fam:
        parts.append("知名游资席位：%s。" % "、".join(s["name"][:18] for s in fam[:2]))
    reasons = h.get("reasons") or []
    if reasons:
        parts.append("依据：%s。" % "；".join(_clean(r) for r in reasons[:4]))
    if h.get("next_observation"):
        parts.append("观察点：%s。" % _clean(h["next_observation"]))
    return {"engine": "hotmoney", "available": True, "bias": h.get("bias"), "bias_cn": bias_cn(h.get("bias")),
            "score": h.get("score"), "confidence": h.get("confidence"),
            "headline": "游资：%s（%+d）｜%s" % (bias_cn(h.get("bias")), h.get("score", 0), h.get("state", "")),
            "text": "".join(parts), "key_levels": [], "caveat": CAVEAT["hotmoney"], "state": h.get("state")}


ENGINE_VERDICTS = {"chan": lambda e, lab: chan_verdict(e, lab), "dow": lambda e, lab: dow_verdict(e, lab),
                   "wave": lambda e, lab: wave_verdict(e, lab), "wyckoff": lambda e, lab: wyckoff_verdict(e, lab),
                   "sr": lambda e, lab: sr_verdict(e, lab), "chips": lambda e, lab: chips_verdict(e, lab),
                   "fundflow": lambda e, lab: flow_verdict(e, lab),
                   "hotmoney": lambda e, lab: hotmoney_verdict(e, lab)}


def for_layer(layer, layer_key="target", prefix=True):
    """返回该层级全部九引擎的分项结论 {engine: verdict}。"""
    eng = (layer or {}).get("engines") or {}
    lab = _LAYER_PREFIX.get(layer_key, "") if prefix else ""
    return {k: fn(eng.get(k), lab) for k, fn in ENGINE_VERDICTS.items()}
