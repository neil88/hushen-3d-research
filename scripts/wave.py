#!/usr/bin/env python3
"""波浪理论引擎（纯标准库，规则代理 wave_proxy）。

说明：艾略特波浪高度依赖主观计数，本引擎只做可复现的简化代理：
  - ZigZag 摆动点（自适应阈值 = 1.8×ATR%，限制在 3%~8%）
  - 用高低点抬升/降低识别推动与调整，用已完成的上涨/下跌段数近似浪级（第1/3/5浪或ABC）
  - 以最近一段推动浪的斐波那契回撤（0.382/0.5/0.618/0.786）衡量当前位置
  - 所有输出固定标注 mode=wave_proxy，置信度低于结构引擎；不宣称等同经典波浪原文计数
"""
from __future__ import annotations

import indicators as ind


def _bias(score):
    return "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")


def zigzag(bars, pct=0.05):
    """收盘外的高低点 ZigZag：价格自极值反向超过 pct 即确认一个摆动点。"""
    n = len(bars)
    if n < 3:
        return []
    pts = []
    hi_i = lo_i = 0
    hi = bars[0]["high"]
    lo = bars[0]["low"]
    direction = 0  # 0 未定, 1 上行寻顶, -1 下行寻底
    for i in range(1, n):
        h, l = bars[i]["high"], bars[i]["low"]
        if direction <= 0 and l < lo:
            lo, lo_i = l, i
        if direction >= 0 and h > hi:
            hi, hi_i = h, i
        if direction == 0:
            if h >= lo * (1.0 + pct):
                pts.append({"i": lo_i, "date": bars[lo_i]["date"], "price": lo, "kind": "L"})
                direction = 1
                hi, hi_i = h, i
            elif l <= hi * (1.0 - pct):
                pts.append({"i": hi_i, "date": bars[hi_i]["date"], "price": hi, "kind": "H"})
                direction = -1
                lo, lo_i = l, i
        elif direction == 1:
            if l <= hi * (1.0 - pct):
                pts.append({"i": hi_i, "date": bars[hi_i]["date"], "price": hi, "kind": "H"})
                direction = -1
                lo, lo_i = l, i
        else:
            if h >= lo * (1.0 + pct):
                pts.append({"i": lo_i, "date": bars[lo_i]["date"], "price": lo, "kind": "L"})
                direction = 1
                hi, hi_i = h, i
    # 末尾未确认的极值（当前正在走的这一段）
    if direction == 1 and (not pts or pts[-1]["kind"] == "L"):
        pts.append({"i": hi_i, "date": bars[hi_i]["date"], "price": hi, "kind": "H", "unconfirmed": True})
    elif direction == -1 and (not pts or pts[-1]["kind"] == "H"):
        pts.append({"i": lo_i, "date": bars[lo_i]["date"], "price": lo, "kind": "L", "unconfirmed": True})
    return pts


def _bias_ctx(highs, lows):
    if len(highs) < 2 or len(lows) < 2:
        return "range"
    hh = highs[-1]["price"] > highs[-2]["price"]
    hl = lows[-1]["price"] > lows[-2]["price"]
    lh = highs[-1]["price"] < highs[-2]["price"]
    ll = lows[-1]["price"] < lows[-2]["price"]
    if hh and hl:
        return "up"
    if lh and ll:
        return "down"
    return "range"


def _count_legs(pts):
    """自最近一次反向极值起，连续的同向推动段数（近似浪级）。"""
    if not pts:
        return 0, 0
    ups = downs = 0
    seq = pts[-7:]
    for a, b in zip(seq[:-1], seq[1:]):
        if a["kind"] == "L" and b["kind"] == "H":
            ups += 1
        elif a["kind"] == "H" and b["kind"] == "L":
            downs += 1
    return ups, downs


def analyze(bars, level="day"):
    n = len(bars)
    if n < 60:
        return {"engine": "wave", "mode": "insufficient_data", "level": level, "bias": "neutral",
                "score": 0, "confidence": 0, "wave": "数据不足", "notes": ["K线不足60根"],
                "invalidation": None, "next_observation": "", "mode_label": "wave_proxy"}
    closes = [b["close"] for b in bars]
    price = closes[-1]
    atr = ind.atr(bars, 14)
    atr_pct = (atr[-1] / price * 100.0) if (atr[-1] and price) else 2.0
    pct = max(3.0, min(8.0, atr_pct * 1.8)) / 100.0
    seg = bars[-160:]
    pts = zigzag(seg, pct)
    if len(pts) < 3:
        return {"engine": "wave", "mode": "insufficient_swings", "level": level, "bias": "neutral",
                "score": 0, "confidence": 30, "wave": "摆动不足", "notes": ["ZigZag 摆动点不足 3 个"],
                "invalidation": None, "next_observation": "等待形成清晰的推动/调整波段", "mode_label": "wave_proxy"}
    highs = [p for p in pts if p["kind"] == "H"]
    lows = [p for p in pts if p["kind"] == "L"]
    ctx = _bias_ctx(highs, lows)
    ups, downs = _count_legs(pts)
    last = pts[-1]

    # 斐波那契回撤：以最近一段已完成推动浪为基准
    fib = None
    ratio = None
    if ctx == "up" and len(lows) >= 1 and len(highs) >= 1:
        # 最近一段推动：最后一个已确认低点 → 最近高点
        start = lows[-1] if lows[-1]["i"] < highs[-1]["i"] else (lows[-2] if len(lows) >= 2 else lows[-1])
        end = highs[-1]
        rng = end["price"] - start["price"]
        if rng > 0:
            ratio = (end["price"] - price) / rng  # >0 回调；<0 创新高延伸
            fib = {"start": round(start["price"], 2), "end": round(end["price"], 2),
                   "ratio": round(ratio, 3),
                   "l382": round(end["price"] - 0.382 * rng, 2), "l500": round(end["price"] - 0.5 * rng, 2),
                   "l618": round(end["price"] - 0.618 * rng, 2), "l786": round(end["price"] - 0.786 * rng, 2)}
    elif ctx == "down" and len(highs) >= 1 and len(lows) >= 1:
        start = highs[-1] if highs[-1]["i"] < lows[-1]["i"] else (highs[-2] if len(highs) >= 2 else highs[-1])
        end = lows[-1]
        rng = start["price"] - end["price"]
        if rng > 0:
            ratio = (price - end["price"]) / rng
            fib = {"start": round(start["price"], 2), "end": round(end["price"], 2),
                   "ratio": round(ratio, 3),
                   "r382": round(end["price"] + 0.382 * rng, 2), "r500": round(end["price"] + 0.5 * rng, 2),
                   "r618": round(end["price"] + 0.618 * rng, 2), "r786": round(end["price"] + 0.786 * rng, 2)}

    # 动量是否配合（近段上涨/下跌的量能与 MACD 柱）
    dif, dea, hist = ind.macd(closes)
    hist_now = hist[-1]
    hist_prev = hist[-6] if len(hist) >= 6 else hist_now
    up_leg = last["kind"] == "L"  # 最后一个摆动点是低点 → 当前在上涨段
    score = 0.0
    reasons = []
    if ctx == "up":
        score += 20; reasons.append("结构为上升推动（高点/低点同步抬升）")
        if ups <= 2:
            score += 8; reasons.append("处于第%d段上涨（启动/主升段）" % max(1, ups))
        else:
            score -= 6; reasons.append("已出现%d段上涨（第5浪末段附近），追高风险上升" % ups)
            if hist_now < hist_prev:
                score -= 8; reasons.append("MACD动能较前段减弱（疑似顶背离/末段衰竭）")
        if ratio is not None:
            if ratio < 0:
                score += 8; reasons.append("价格创新高延伸（斐波那契延伸段）")
            elif ratio <= 0.5:
                score += 10; reasons.append("回撤 %.1f%%（0.2~0.5 健康回调）" % (ratio * 100))
            elif ratio <= 0.618:
                score += 4; reasons.append("回撤 %.1f%%（0.5~0.618 尚属强势）" % (ratio * 100))
            elif ratio <= 0.786:
                score -= 6; reasons.append("回撤 %.1f%%（超过0.618，趋势转弱）" % (ratio * 100))
            else:
                score -= 14; reasons.append("回撤 %.1f%%（接近/跌破推动起点，上升浪失效）" % (ratio * 100))
        wave = ("上升浪·第%d浪%s" % (max(1, ups), "启动" if ups <= 1 else ("主升" if ups == 2 else "末段"))) if up_leg \
            else "上升趋势·回调浪（斐波那契回撤中）"
    elif ctx == "down":
        score -= 20; reasons.append("结构为下降推动（高点/低点同步下移）")
        if downs <= 2:
            score -= 8; reasons.append("处于第%d段下跌（下跌中继）" % max(1, downs))
        else:
            score -= 2; reasons.append("已出现%d段下跌（第5浪末段附近），空头动能可能衰竭" % downs)
        if ratio is not None:
            if ratio < 0.2:
                score -= 6; reasons.append("贴近低点（反弹乏力）")
            elif ratio <= 0.5:
                score -= 6; reasons.append("反弹 %.1f%%（0.2~0.5 弱反弹）" % (ratio * 100))
            elif ratio <= 0.618:
                score -= 2; reasons.append("反弹 %.1f%%（0.5~0.618 仍属下跌修复）" % (ratio * 100))
            elif ratio <= 0.786:
                score += 6; reasons.append("反弹 %.1f%%（超过0.618，下降结构可能被破坏）" % (ratio * 100))
            else:
                score += 12; reasons.append("反弹 %.1f%%（接近前高，下降浪可能结束）" % (ratio * 100))
        wave = ("下跌浪·第%d浪%s" % (max(1, downs), "启动" if downs <= 1 else ("主跌" if downs == 2 else "末段"))) if not up_leg \
            else "下跌趋势·反弹浪（斐波那契反弹中）"
    else:
        if len(highs) >= 1 and len(lows) >= 1:
            rng = highs[-1]["price"] - lows[-1]["price"]
            pos = (price - lows[-1]["price"]) / rng if rng > 0 else 0.5
        else:
            pos = 0.5
        if pos <= 0.3:
            score += 6; reasons.append("调整浪箱体低位（%.0f%%分位，潜在反弹）" % (pos * 100))
        elif pos >= 0.8:
            score -= 6; reasons.append("调整浪箱体高位（%.0f%%分位，接近阻力）" % (pos * 100))
        else:
            reasons.append("调整浪箱体中部（%.0f%%分位）" % (pos * 100))
        wave = "调整浪（箱体震荡）"

    score = int(round(max(-100.0, min(100.0, score))))
    bias = _bias(score)
    conf = 42 + (6 if len(pts) >= 6 else 0) + (6 if ctx != "range" else 0) + (4 if abs(score) >= 30 else 0)
    conf = min(62, conf)

    inv = None
    if ctx == "up" and lows:
        inv = {"price": round(lows[-1]["price"], 2),
               "basis": "波浪失效位：跌破最近推动起点/低点 %.2f（%s）" % (lows[-1]["price"], lows[-1]["date"])}
    elif ctx == "down" and highs:
        inv = {"price": round(highs[-1]["price"], 2),
               "basis": "波浪失效位：收复最近反弹高点 %.2f（%s）" % (highs[-1]["price"], highs[-1]["date"])}
    elif pts:
        inv = {"price": round(last["price"], 2), "basis": "最近摆动点 %.2f" % last["price"]}

    if bias == "bullish":
        nxt = "观察回调是否守住 0.5/0.618 回撤位（%s）及最近低点 %.2f；创新高需量能配合" % (
            ("%.2f / %.2f" % (fib["l500"], fib["l618"])) if (fib and "l500" in fib) else "n/a",
            lows[-1]["price"] if lows else 0)
    elif bias == "bearish":
        nxt = "观察反弹能否突破 0.382/0.5 反弹位（%s）与最近高点 %.2f；未突破前按下跌浪处理" % (
            ("%.2f / %.2f" % (fib["r382"], fib["r500"])) if (fib and "r382" in fib) else "n/a",
            highs[-1]["price"] if highs else 0)
    else:
        nxt = "等待箱体突破方向选择，并确认浪型级别"

    return {
        "engine": "wave", "mode": "wave_proxy", "mode_label": "wave_proxy", "level": level,
        "bias": bias, "score": score, "confidence": int(conf),
        "wave": wave, "context": ctx, "up_legs": ups, "down_legs": downs,
        "zigzag_pct": round(pct * 100, 1),
        "fib": fib, "ratio": round(ratio, 3) if ratio is not None else None,
        "points": [{"date": p["date"], "price": round(p["price"], 2), "kind": p["kind"]} for p in pts[-7:]],
        "reasons": reasons,
        "notes": ["wave_proxy：ZigZag 阈值%.1f%%；浪级为摆动段数近似，非严格艾略特计数" % (pct * 100),
                  "斐波那契回撤基于最近一段推动浪", "MACD柱 %+.3f（6根前 %+.3f）" % (hist_now, hist_prev)],
        "invalidation": inv, "next_observation": nxt,
        "chart": {"points": [{"date": p["date"], "price": round(p["price"], 2), "kind": p["kind"]} for p in pts[-7:]],
                  "fib": fib},
    }
