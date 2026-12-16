#!/usr/bin/env python3
"""威科夫量价引擎（纯标准库，规则代理）。

说明：威科夫阶段（吸筹/派发 A-E）高度依赖主观判读，本引擎用可复现规则做代理：
  - 以「箱体 + 前序趋势 + 量价事件」判定阶段
  - Spring / UTAD / 放量滞涨 / 放量下跌吸筹 / 缩量回调 等用阈值规则识别
  - 所有结论固定标注 mode=wyckoff_proxy，不宣称等同经典原文判读
"""
from __future__ import annotations

import indicators as ind


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else 0.0


def analyze(bars, level="day"):
    n = len(bars)
    if n < 60:
        return {"engine": "wyckoff", "mode": "insufficient_data", "level": level, "bias": "neutral",
                "score": 0, "confidence": 0, "phase": "unclear", "notes": ["K线不足60根"], "events": [],
                "invalidation": None, "chart": {"bars": bars[-120:]}}
    W = 40  # 箱体观察窗口
    base = bars[-(W + 6):-6]
    box_high = max(b["high"] for b in base)
    box_low = min(b["low"] for b in base)
    box_mid = (box_high + box_low) / 2.0
    box_start, box_end = base[0]["date"], base[-1]["date"]
    box_width_pct = (box_high - box_low) / box_low * 100.0 if box_low else 0.0
    recent = bars[-6:]
    last = bars[-1]
    price = last["close"]

    closes = [b["close"] for b in bars]
    atr = ind.atr(bars, 14)
    atr_pct = (atr[-1] / price * 100.0) if (atr[-1] and price) else 0.0

    # 前序趋势：箱体之前 40 根的涨跌
    pre_start_idx = max(0, n - (W + 6) - W - 1)
    pre_start = bars[pre_start_idx]["close"]
    pre_end = base[0]["close"]
    prior_trend_pct = (pre_end / pre_start - 1.0) * 100.0 if pre_start else 0.0
    prior_down = prior_trend_pct <= -4.0
    prior_up = prior_trend_pct >= 4.0

    # 量价事件（最近 6 根）
    events = []
    spring_low = None
    utad_high = None
    vol_ma20 = _avg([b["volume"] for b in bars[-30:-10]])
    if vol_ma20 <= 0:
        vol_ma20 = _avg([b["volume"] for b in base])

    for b in recent:
        rng = b["high"] - b["low"]
        if rng <= 0:
            continue
        close_pos = (b["close"] - b["low"]) / rng  # 1=收在最高
        vr = b["volume"] / vol_ma20 if vol_ma20 else 1.0
        ret = (b["close"] / b["open"] - 1.0) * 100.0 if b["open"] else 0.0
        # Spring：跌破箱底后收回箱内，且当日收在上半区
        if b["low"] < box_low * 0.998 and b["close"] > box_low and close_pos >= 0.5:
            ev = {"date": b["date"], "type": "spring", "price": b["low"], "vol_ratio": round(vr, 2),
                  "desc": "Spring：最低%.2f跌破箱底%.2f后收回，收盘位于当日上半区" % (b["low"], box_low)}
            events.append(ev)
            spring_low = b["low"] if spring_low is None else min(spring_low, b["low"])
        # UTAD / Upthrust：突破箱顶后收回箱内，且当日收在下半区
        if b["high"] > box_high * 1.002 and b["close"] < box_high and close_pos <= 0.5:
            ev = {"date": b["date"], "type": "utad", "price": b["high"], "vol_ratio": round(vr, 2),
                  "desc": "UTAD/上冲回落：最高%.2f突破箱顶%.2f后收回，收盘位于当日下半区" % (b["high"], box_high)}
            events.append(ev)
            utad_high = b["high"] if utad_high is None else max(utad_high, b["high"])
        # 放量滞涨（努力无结果）
        if vr >= 1.5 and -0.6 <= ret <= 1.0 and close_pos <= 0.5:
            events.append({"date": b["date"], "type": "effort_no_result", "price": b["close"],
                           "vol_ratio": round(vr, 2), "desc": "放量滞涨：量比%.1f但涨幅%.2f%%，收盘偏弱" % (vr, ret)})
        # 放量下跌：收在低位=派发压力；收在高位=吸收
        if vr >= 1.5 and ret <= -1.0:
            if close_pos >= 0.6:
                events.append({"date": b["date"], "type": "absorption", "price": b["low"],
                               "vol_ratio": round(vr, 2), "desc": "放量下探后收回（吸筹迹象）：量比%.1f，收盘位于上半区" % vr})
            else:
                events.append({"date": b["date"], "type": "heavy_selling", "price": b["close"],
                               "vol_ratio": round(vr, 2), "desc": "放量下跌：量比%.1f，收于低位，供给压力" % vr})
        # 缩量回调（无供给）
        if vr <= 0.8 and ret < 0 and b["close"] > box_low:
            events.append({"date": b["date"], "type": "no_supply", "price": b["close"],
                           "vol_ratio": round(vr, 2), "desc": "缩量回调：量比%.1f，抛压收敛" % vr})

    # 阶段判定
    phase, phase_desc, phase_score = "range_unclear", "箱体震荡，方向不明", 0
    breakout_up = price > box_high * 1.003
    breakdown = price < box_low * 0.997
    has_spring = spring_low is not None
    has_utad = utad_high is not None

    if breakdown:
        if prior_up:
            phase, phase_desc, phase_score = "distribution_D", "派发D：跌破箱底，进入下行", -30
        else:
            phase, phase_desc, phase_score = "markdown", "下跌延续：跌破箱体下沿", -28
    elif breakout_up:
        last_pos = (price - last["low"]) / (last["high"] - last["low"]) if last["high"] > last["low"] else 0.5
        if prior_up:
            phase, phase_desc, phase_score = "markup", "上涨延续（再吸筹后突破箱顶）", 28
        elif last_pos >= 0.55:
            phase, phase_desc, phase_score = "accumulation_D", "吸筹D：放量突破箱顶，进入上升段", 32
        else:
            phase, phase_desc, phase_score = "breakout_weak", "突破箱顶但收盘回落，待确认", 14
    elif has_spring and price > box_low:
        phase, phase_desc, phase_score = "accumulation_C_spring", "吸筹C（Spring）：下破箱底后收回，测试供给", 35
    elif has_utad and price < box_high:
        phase, phase_desc, phase_score = "distribution_C_utad", "派发C（UTAD）：上破箱顶后回落，测试需求", -35
    else:
        pos = (price - box_low) / (box_high - box_low) if box_high > box_low else 0.5
        wide = box_width_pct > max(2.2 * atr_pct * 3.0, 14.0)
        if prior_down:
            if wide:
                phase, phase_desc, phase_score = "accumulation_A", "吸筹A：下跌后止跌，箱体初成（波动仍大）", 10
            else:
                phase, phase_desc, phase_score = "accumulation_B", "吸筹B：箱体内反复测试，构建底部", 16
        elif prior_up:
            if wide:
                phase, phase_desc, phase_score = "distribution_A", "派发A：上涨后滞涨，箱体初成", -10
            else:
                phase, phase_desc, phase_score = "distribution_B", "派发B：箱体内反复测试，构建顶部", -16
        else:
            phase, phase_desc, phase_score = "range_unclear", "无明显前序趋势的箱体震荡（%.0f%%~%.0f%%位置）" % (pos * 100, pos * 100), 0

    # 努力 vs 结果 评分
    effort = 0.0
    weights = {"spring": 14, "utad": -14, "absorption": 9, "heavy_selling": -9,
               "effort_no_result": -7, "no_supply": 6}
    for ev in events:
        effort += weights.get(ev["type"], 0)
    effort = max(-25.0, min(25.0, effort))

    # 量价配合：近 5 日上涨日量能 vs 下跌日量能
    up_vol = _avg([b["volume"] for b in bars[-10:] if b["close"] > b["open"]])
    dn_vol = _avg([b["volume"] for b in bars[-10:] if b["close"] < b["open"]])
    vol_price_ratio = (up_vol / dn_vol) if dn_vol > 0 else None
    vp_score = 0
    if vol_price_ratio is not None:
        if vol_price_ratio >= 1.3:
            vp_score = 8
        elif vol_price_ratio <= 0.8:
            vp_score = -8

    score = int(max(-100, min(100, phase_score + effort + vp_score)))
    bias = "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")
    conf = 46 + (8 if box_width_pct > 0 else 0) + (6 if events else 0) + (6 if vol_price_ratio else 0)
    conf = min(85, conf)

    # 失效位
    if phase.startswith("accumulation") or phase == "markup":
        inval = {"price": spring_low if spring_low is not None else box_low,
                 "basis": "箱底/Spring低点（跌破则吸筹逻辑失效）"}
    elif phase.startswith("distribution") or phase == "markdown":
        inval = {"price": utad_high if utad_high is not None else box_high,
                 "basis": "箱顶/UTAD高点（升破则派发逻辑失效）"}
    elif phase == "breakdown_watch":
        inval = {"price": box_high, "basis": "箱顶"}
    else:
        inval = {"price": box_low, "basis": "箱底（跌破转弱）"}

    notes = [
        "口径=wyckoff_proxy：阶段/Spring/UTAD 均为规则代理，不等同经典威科夫主观判读",
        "箱体（前40根，不含最近6根）：%.2f ~ %.2f，宽度%.1f%%，前序趋势%+.1f%%" % (
            box_low, box_high, box_width_pct, prior_trend_pct),
        "量价配合：上涨日均量/下跌日均量 = %s" % (("%.2f" % vol_price_ratio) if vol_price_ratio is not None else "n/a"),
    ]

    return {
        "engine": "wyckoff", "mode": "wyckoff_proxy", "level": level,
        "phase": phase, "phase_desc": phase_desc, "bias": bias, "score": score,
        "confidence": int(conf), "price": price,
        "box": {"high": round(box_high, 3), "low": round(box_low, 3), "start_date": box_start,
                "end_date": box_end, "width_pct": round(box_width_pct, 2), "mid": round(box_mid, 3)},
        "prior_trend_pct": round(prior_trend_pct, 2),
        "vol_price_ratio": round(vol_price_ratio, 2) if vol_price_ratio is not None else None,
        "events": events, "invalidation": inval, "notes": notes,
        "next_observation": _next_obs(phase, box_high, box_low, spring_low, utad_high),
        "chart": {"bars": [{"date": b["date"], "close": round(b["close"], 3), "volume": round(b["volume"], 2)}
                           for b in bars[-120:]],
                  "box": {"high": round(box_high, 3), "low": round(box_low, 3),
                          "start_date": box_start, "end_date": box_end},
                  "events": [{"date": e["date"], "type": e["type"], "price": e["price"]} for e in events]},
    }


def _next_obs(phase, hi, lo, spring_low, utad_high):
    if phase == "accumulation_C_spring":
        return "观察 Spring 低点%.2f是否守住；站上箱体中轴%.2f并放量则确认需求接管" % (spring_low or lo, (hi + lo) / 2)
    if phase == "distribution_C_utad":
        return "观察 UTAD 高点%.2f是否被收复；跌破箱体中轴则确认供给占优" % (utad_high or hi)
    if phase.startswith("accumulation"):
        return "观察箱底%.2f支撑与箱顶%.2f突破；放量突破箱顶才转为吸筹D" % (lo, hi)
    if phase.startswith("distribution"):
        return "观察箱顶%.2f压力与箱底%.2f跌破；放量跌破箱底才转为派发D" % (hi, lo)
    if phase == "accumulation_D" or phase == "markup":
        return "观察突破后回踩箱顶%.2f是否守住（守住为再吸筹，跌回箱内为假突破）" % hi
    if phase in ("markdown",):
        return "观察反抽箱底%.2f是否被压制" % lo
    return "观察箱体%.2f~%.2f的方向选择与量能变化" % (lo, hi)
