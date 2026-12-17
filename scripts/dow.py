#!/usr/bin/env python3
"""道氏理论引擎（纯标准库，规则代理 dow_proxy）。

道氏三公理/三假设的可计算代理：
  - 三种趋势：主要趋势（周线级别）、次级折返（日线回调）、日常波动（噪声，忽略）
  - 趋势判定：摆动高点/低点序列（HH/HL vs LH/LL）+ 均线排列/斜率交叉验证
  - 量价配合：上涨日均量 vs 下跌日均量
  - 趋势延续直到明确反转信号：以最近摆动低点/高点（HL/LH）为失效位
所有输出固定标注 mode=dow_proxy，不宣称等同于经典道氏原文判读。
"""
from __future__ import annotations

import indicators as ind


def _bias(score):
    return "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")


def _swing_state(bars, k=4, lookback=180):
    seg = bars[-lookback:]
    piv = ind.fractal_pivots(seg, k)
    highs = [p for p in piv if p["kind"] == "H"]
    lows = [p for p in piv if p["kind"] == "L"]
    state = "range"
    if len(highs) >= 2 and len(lows) >= 2:
        hh = highs[-1]["price"] > highs[-2]["price"]
        hl = lows[-1]["price"] > lows[-2]["price"]
        lh = highs[-1]["price"] < highs[-2]["price"]
        ll = lows[-1]["price"] < lows[-2]["price"]
        if hh and hl:
            state = "up"
        elif lh and ll:
            state = "down"
        elif hh or hl:
            state = "up_weak"
        elif lh or ll:
            state = "down_weak"
    return state, piv, highs, lows


def _weekly_state(week_bars):
    if not week_bars or len(week_bars) < 30:
        return None
    w = week_bars[-120:]
    closes = [b["close"] for b in w]
    ma10 = ind.sma(closes, 10)
    ma30 = ind.sma(closes, 30)
    st, piv, _, _ = _swing_state(w, k=3, lookback=120)
    up = closes[-1] > (ma10[-1] or 0) and (ma10[-1] or 0) > (ma30[-1] or 0)
    dn = closes[-1] < (ma10[-1] or 0) and (ma10[-1] or 0) < (ma30[-1] or 0)
    if st == "up" or (up and st != "down"):
        trend = "up"
    elif st == "down" or (dn and st != "up"):
        trend = "down"
    else:
        trend = "range"
    return {"trend": trend, "ma10": round(ma10[-1] or 0, 2), "ma30": round(ma30[-1] or 0, 2),
            "swing": st, "close": closes[-1]}


def analyze(bars, level="day", week_bars=None):
    n = len(bars)
    if n < 60:
        return {"engine": "dow", "mode": "insufficient_data", "level": level, "bias": "neutral",
                "score": 0, "confidence": 0, "trend": "unclear", "notes": ["K线不足60根"],
                "invalidation": None, "next_observation": "", "mode_label": "dow_proxy"}
    closes = [b["close"] for b in bars]
    price = closes[-1]
    ma20 = ind.sma(closes, 20)[-1]
    ma60 = ind.sma(closes, 60)[-1]
    ma120 = ind.sma(closes, 120)[-1] if n >= 120 else None
    ma60_s = ind.sma_slope(ind.sma(closes, 60), 10)
    ma20_s = ind.sma_slope(ind.sma(closes, 20), 5)

    st, piv, highs, lows = _swing_state(bars)
    piv_dates = [p["date"] for p in piv[-6:]]

    # 周线主要趋势（道氏 primary trend）
    wk = _weekly_state(week_bars)
    primary = wk["trend"] if wk else None

    # 量价配合：近 20 日上涨日均量 / 下跌日均量
    seg = bars[-21:-1] if n >= 22 else bars
    up_vol = sum(b["volume"] for b in seg if b["close"] > b["open"]) or 0.0
    dn_vol = sum(b["volume"] for b in seg if b["close"] <= b["open"]) or 0.0
    vol_ratio = round(up_vol / dn_vol, 2) if dn_vol > 0 else None

    # 次级折返：距 60 日高点的回撤、60 日区间位置
    h60 = max(b["high"] for b in bars[-60:])
    l60 = min(b["low"] for b in bars[-60:])
    dd_from_high = round((h60 - price) / h60 * 100.0, 1) if h60 else 0.0
    position = round((price - l60) / (h60 - l60), 2) if h60 > l60 else 0.5

    # ---- 评分
    score = 0.0
    reasons = []
    if st == "up":
        score += 22; reasons.append("摆动结构 HH/HL（上升）")
    elif st == "down":
        score -= 22; reasons.append("摆动结构 LH/LL（下降）")
    elif st == "up_weak":
        score += 8; reasons.append("摆动结构偏多但未确认")
    elif st == "down_weak":
        score -= 8; reasons.append("摆动结构偏空但未确认")
    else:
        reasons.append("摆动结构无明确方向（震荡）")

    # 均线排列
    if ma20 and ma60 and (ma120 is None or price > ma20 > ma60 and ma60 > ma120):
        if price > ma20 > ma60 and (ma120 is None or ma60 > ma120):
            score += 14; reasons.append("均线多头排列")
    elif price < ma20 < ma60 and (ma120 is None or ma60 < ma120):
        score -= 14; reasons.append("均线空头排列")
    else:
        if ma60 and price > ma60 and ma20 > ma60:
            score += 6; reasons.append("价格站上MA60且MA20在MA60上方")
        elif ma60 and price < ma60 and ma20 < ma60:
            score -= 6; reasons.append("价格跌破MA60且MA20在MA60下方")
    if ma60_s is not None:
        if ma60_s > 0.5:
            score += 6; reasons.append("MA60上行（斜率%+.1f%%）" % ma60_s)
        elif ma60_s < -0.5:
            score -= 6; reasons.append("MA60下行（斜率%+.1f%%）" % ma60_s)

    # 周线主要趋势
    if primary == "up":
        score += 12; reasons.append("周线主要趋势向上")
    elif primary == "down":
        score -= 12; reasons.append("周线主要趋势向下")
    elif primary == "range":
        reasons.append("周线主要趋势震荡")

    # 量价配合
    if vol_ratio is not None:
        if st in ("up", "up_weak"):
            if vol_ratio >= 1.05:
                score += 8; reasons.append("上涨放量（量比%.2f）配合" % vol_ratio)
            elif vol_ratio < 0.95:
                score -= 4; reasons.append("上涨缩量（量比%.2f）配合不足" % vol_ratio)
        elif st in ("down", "down_weak"):
            if vol_ratio >= 1.05:
                score -= 8; reasons.append("下跌放量（量比%.2f）" % vol_ratio)
            elif vol_ratio < 0.95:
                score += 3; reasons.append("下跌缩量（量比%.2f）" % vol_ratio)

    # 次级折返健康度
    if st in ("up", "up_weak"):
        if dd_from_high <= 10:
            score += 6
        elif dd_from_high <= 20:
            score += 2
        else:
            score -= 8; reasons.append("自60日高点回撤%.1f%%（次级折返过深）" % dd_from_high)
    elif st in ("down", "down_weak"):
        if position <= 0.15:
            score -= 4; reasons.append("处于60日区间低位")

    score = int(round(max(-100.0, min(100.0, score))))
    bias = _bias(score)
    trend = {"up": "上升趋势", "down": "下降趋势", "up_weak": "上升趋势（待确认）",
             "down_weak": "下降趋势（待确认）", "range": "震荡无趋势"}.get(st, "震荡无趋势")
    if st == "range" and ma20 and ma60:
        if score >= 20 and price > ma20 > ma60:
            trend = "上升趋势（均线确认·摆动未确认）"
        elif score <= -20 and price < ma20 < ma60:
            trend = "下降趋势（均线确认·摆动未确认）"

    conf = 48 + (8 if len(piv) >= 6 else 0) + (5 if n >= 120 else 0) + (7 if wk else 0) + (4 if abs(score) >= 35 else 0)
    conf = min(78, conf)

    inv = None
    if bias == "bullish" and lows:
        inv = {"price": round(lows[-1]["price"], 2),
               "basis": "道氏上升结构失效：跌破最近摆动低点 %.2f（%s）" % (lows[-1]["price"], lows[-1]["date"])}
        if ma60 and ma60 < lows[-1]["price"]:
            inv = {"price": round(lows[-1]["price"], 2),
                   "basis": "道氏上升结构失效：跌破最近摆动低点 %.2f（%s；MA60=%.2f）" % (
                       lows[-1]["price"], lows[-1]["date"], ma60)}
    elif bias == "bearish" and highs:
        inv = {"price": round(highs[-1]["price"], 2),
               "basis": "道氏下降结构失效：收复最近摆动高点 %.2f（%s）" % (highs[-1]["price"], highs[-1]["date"])}
    elif lows and highs:
        inv = {"price": round(lows[-1]["price"], 2), "basis": "区间下沿/最近摆动低点 %.2f" % lows[-1]["price"]}
    if inv is None:
        # 平滑趋势无分形枢轴时的兜底：用 MA60 / 区间高低点作为趋势失效参考
        if bias == "bullish":
            lvl = ma60 if (ma60 and ma60 < price) else l60
            inv = {"price": round(lvl, 2), "basis": "道氏趋势失效参考：跌破 MA60/60日低点 %.2f（平滑趋势无摆动低点，兜底口径）" % lvl}
        elif bias == "bearish":
            lvl = ma60 if (ma60 and ma60 > price) else h60
            inv = {"price": round(lvl, 2), "basis": "道氏趋势失效参考：收复 MA60/60日高点 %.2f（平滑趋势无摆动高点，兜底口径）" % lvl}
        else:
            inv = {"price": round(l60, 2), "basis": "60日区间下沿 %.2f（趋势不明，作区间失效参考）" % l60}

    if bias == "bullish":
        ref = lows[-1]["price"] if lows else ((inv or {}).get("price"))
        nxt = "观察周线主趋势与最近失效参考 %s 能否守住；跌破则上升趋势暂停" % (("%.2f" % ref) if ref is not None else "n/a")
    elif bias == "bearish":
        ref = highs[-1]["price"] if highs else ((inv or {}).get("price"))
        nxt = "观察能否收复最近失效参考 %s 与 MA60（%.2f）；未收复前下降趋势未改" % (
            ("%.2f" % ref) if ref is not None else "n/a", ma60 or 0)
    else:
        nxt = "趋势不明：等待价格突破60日区间（%.2f~%.2f）并伴随量能配合" % (l60, h60)

    return {
        "engine": "dow", "mode": "dow_proxy", "mode_label": "dow_proxy", "level": level,
        "bias": bias, "score": score, "confidence": int(conf),
        "trend": trend, "trend_state": st, "primary_week": primary,
        "ma": {"ma20": round(ma20, 2) if ma20 else None, "ma60": round(ma60, 2) if ma60 else None,
               "ma120": round(ma120, 2) if ma120 else None,
               "ma20_slope5": round(ma20_s, 2) if ma20_s is not None else None,
               "ma60_slope10": round(ma60_s, 2) if ma60_s is not None else None},
        "vol_ratio": vol_ratio, "drawdown_from_60d_high": dd_from_high, "range_position": position,
        "pivots": [{"date": p["date"], "price": round(p["price"], 2), "kind": p["kind"]} for p in piv[-6:]],
        "weekly": wk, "reasons": reasons,
        "notes": ["dow_proxy：摆动结构=分形枢轴 HH/HL；均线 MA20/60/120；周线主趋势=%s" % (
            {"up": "向上", "down": "向下", "range": "震荡"}.get(primary, "缺失（数据不足）")),
                  "次级折返：距60日高点回撤 %.1f%%，60日区间位置 %.2f" % (dd_from_high, position)],
        "invalidation": inv, "next_observation": nxt,
        "chart": {"pivots": [{"date": p["date"], "price": round(p["price"], 2), "kind": p["kind"]} for p in piv[-8:]],
                  "ma": {"ma20": round(ma20, 2) if ma20 else None, "ma60": round(ma60, 2) if ma60 else None}},
    }
