#!/usr/bin/env python3
"""支撑压力引擎（纯标准库，规则代理 sr_proxy）。

水平位来源：分形枢轴高低点聚类 + MA20/60/120 + 120日区间斐波那契回撤 + 20/60/120日高低点；
按触碰次数、时间远近、多空属性与量能计算强度；比较现价与最近支撑/压力的距离、突破/跌破状态与赔率。
所有结论只用于研究，不构成买卖指令。
"""
from __future__ import annotations

import indicators as ind


def _bias(score):
    return "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")


def _cluster(raw, tol):
    """raw: [{price, kind, i, weight}] → 价格聚类，返回按价格升序列表。"""
    if not raw:
        return []
    items = sorted(raw, key=lambda x: x["price"])
    groups = [[items[0]]]
    for x in items[1:]:
        cur = groups[-1]
        center = sum(y["price"] for y in cur) / len(cur)
        if abs(x["price"] - center) <= tol:
            cur.append(x)
        else:
            groups.append([x])
    out = []
    for g in groups:
        wsum = sum(y.get("weight", 1.0) for y in g)
        price = sum(y["price"] * y.get("weight", 1.0) for y in g) / wsum if wsum else g[0]["price"]
        kinds = set(y.get("kind", "") for y in g)
        last_i = max(y.get("i", 0) for y in g)
        out.append({"price": price, "touches": len(g), "kinds": kinds, "last_i": last_i,
                    "weight": wsum, "n_pivots": sum(1 for y in g if y.get("kind") in ("H", "L"))})
    return out


def analyze(bars, level="day"):
    n = len(bars)
    if n < 60:
        return {"engine": "sr", "mode": "insufficient_data", "level": level, "bias": "neutral",
                "score": 0, "confidence": 0, "supports": [], "resistances": [],
                "notes": ["K线不足60根"], "invalidation": None, "next_observation": "", "mode_label": "sr_proxy"}
    closes = [b["close"] for b in bars]
    price = closes[-1]
    atr = ind.atr(bars, 14)
    atr_v = atr[-1] or (price * 0.02)
    tol = min(price * 0.025, max(price * 0.015, atr_v * 0.5))

    # 1) 分形枢轴（近 180 根）
    seg_start = max(0, n - 180)
    seg = bars[seg_start:]
    piv = ind.fractal_pivots(seg, 3)
    raw = [{"price": p["price"], "kind": p["kind"], "i": seg_start + p["i"], "weight": 1.0} for p in piv]

    # 2) 均线
    ma20 = ind.sma(closes, 20)[-1]
    ma60 = ind.sma(closes, 60)[-1]
    ma120 = ind.sma(closes, 120)[-1] if n >= 120 else None
    for nm, v, w in (("MA20", ma20, 1.5), ("MA60", ma60, 2.2), ("MA120", ma120, 1.8)):
        if v:
            raw.append({"price": v, "kind": nm, "i": n - 1, "weight": w})

    # 3) 区间高低点与斐波那契
    win = bars[-120:] if n >= 120 else bars
    hi = max(b["high"] for b in win)
    lo = min(b["low"] for b in win)
    raw.append({"price": hi, "kind": "HI", "i": n - 1, "weight": 2.0})
    raw.append({"price": lo, "kind": "LO", "i": n - 1, "weight": 2.0})
    if hi > lo:
        for f in (0.382, 0.5, 0.618):
            raw.append({"price": hi - f * (hi - lo), "kind": "FIB", "i": n - 1, "weight": 1.2})
    h60 = max(b["high"] for b in bars[-60:])
    l60 = min(b["low"] for b in bars[-60:])
    raw.append({"price": h60, "kind": "H60", "i": n - 1, "weight": 1.5})
    raw.append({"price": l60, "kind": "L60", "i": n - 1, "weight": 1.5})

    levels = _cluster(raw, tol)
    for lv in levels:
        recency = 1.0 if lv["last_i"] >= n - 20 else (0.6 if lv["last_i"] >= n - 60 else 0.25)
        both = 0.5 if ({"H", "L"} <= lv["kinds"]) else 0.0
        strength = 25 + 16 * min(3, lv["touches"]) + 12 * lv["weight"] / 2.0 + 10 * recency + 8 * both
        lv["strength"] = int(round(min(100.0, strength)))
        lv["types"] = sorted(k for k in lv["kinds"] if k in ("H", "L", "MA20", "MA60", "MA120", "FIB", "HI", "LO", "H60", "L60"))

    supports = sorted([l for l in levels if l["price"] <= price * 0.995], key=lambda x: -x["price"])
    resistances = sorted([l for l in levels if l["price"] >= price * 1.005], key=lambda x: x["price"])
    ns = supports[0] if supports else None
    nr = resistances[0] if resistances else None

    def _fmt(lv):
        return {"price": round(lv["price"], 2), "strength": lv["strength"], "touches": lv["touches"],
                "types": lv["types"]}

    sup_out = [_fmt(x) for x in supports[:3]]
    res_out = [_fmt(x) for x in resistances[:3]]
    down_room = ((price - ns["price"]) / price * 100.0) if ns else None
    up_room = ((nr["price"] - price) / price * 100.0) if nr else None
    rr = (up_room / down_room) if (up_room is not None and down_room not in (None, 0)) else None

    # ---- 量价与位置
    up20 = max(b["high"] for b in bars[-21:-1])
    lo20 = min(b["low"] for b in bars[-21:-1])
    vr = ind.vol_ratio(bars, 5)
    last = bars[-1]
    rng = last["high"] - last["low"]
    upper_shadow = ((last["high"] - max(last["open"], last["close"])) / rng) if rng > 0 else 0.0
    lower_shadow = ((min(last["open"], last["close"]) - last["low"]) / rng) if rng > 0 else 0.0
    h120 = hi
    l120 = lo
    pos = (price - l120) / (h120 - l120) if h120 > l120 else 0.5

    score = 0.0
    reasons = []
    if price > up20:
        if vr is not None and vr >= 1.2:
            score += 22; reasons.append("放量突破20日高点 %.2f（量比%.2f）" % (up20, vr))
        else:
            score += 10; reasons.append("突破20日高点 %.2f（量能未明显放大）" % up20)
        if price > h60:
            score += 10; reasons.append("站上60日高点 %.2f" % h60)
    elif price < lo20:
        score -= 20; reasons.append("跌破20日低点 %.2f" % lo20)
    # 跌破/突破水平位（用前一日收盘与当日收盘比较，避免"支撑永远在下方"的选择偏差）
    prev_close = bars[-2]["close"]
    if n >= 2:
        for lv in levels:
            if prev_close > lv["price"] and price < lv["price"] * 0.99 and lv["price"] <= prev_close * 1.02:
                if (vr or 0) >= 1.2:
                    score -= 18; reasons.append("放量跌破水平位 %.2f（%s）" % (lv["price"], "/".join(lv["types"][:3])))
                else:
                    score -= 9; reasons.append("跌破水平位 %.2f" % lv["price"])
                break
        for lv in levels:
            if prev_close < lv["price"] and price > lv["price"] * 1.01 and lv["price"] >= prev_close * 0.98:
                if (vr or 0) >= 1.2:
                    score += 14; reasons.append("放量突破水平位 %.2f（%s）" % (lv["price"], "/".join(lv["types"][:3])))
                else:
                    score += 6; reasons.append("突破水平位 %.2f" % lv["price"])
                break
    if nr and (nr["price"] - price) / price <= 0.025 and upper_shadow >= 0.45 and (vr or 0) >= 1.2:
        score -= 10; reasons.append("逼近压力 %.2f 且放量长上影（冲高回落）" % nr["price"])
    if ns and (price - ns["price"]) / price <= 0.02 and lower_shadow >= 0.4 and price >= last["open"]:
        score += 8; reasons.append("回踩支撑 %.2f 收长下影（承接）" % ns["price"])
    if pos >= 0.85 and price > ma20:
        score += 6; reasons.append("处于120日区间高位（%.0f%%分位）且站上MA20" % (pos * 100))
    elif pos <= 0.15 and price < ma20:
        score -= 8; reasons.append("处于120日区间低位（%.0f%%分位）且跌破MA20" % (pos * 100))
    if ma20 and ma60:
        if price > ma20 > ma60:
            score += 6; reasons.append("价格站上MA20且MA20>MA60")
        elif price < ma20 < ma60:
            score -= 6; reasons.append("价格跌破MA20且MA20<MA60")
    if rr is not None:
        if rr >= 2.0:
            score += 8; reasons.append("上方空间/下方空间赔率 %.2f（≥2）" % rr)
        elif rr < 0.8:
            score -= 8; reasons.append("上方空间/下方空间赔率 %.2f（<0.8，空间不足）" % rr)

    score = int(round(max(-100.0, min(100.0, score))))
    bias = _bias(score)
    conf = 48 + (6 if len(levels) >= 5 else 0) + (4 if len(sup_out) >= 2 and len(res_out) >= 2 else 0) + (4 if n >= 120 else 0)
    conf = min(70, conf)

    inv = None
    if bias == "bullish" and ns:
        inv = {"price": round(ns["price"], 2), "basis": "支撑失效：跌破最近支撑 %.2f（强度%d）" % (ns["price"], ns["strength"])}
    elif bias == "bearish" and nr:
        inv = {"price": round(nr["price"], 2), "basis": "空头失效：收复最近压力 %.2f（强度%d）" % (nr["price"], nr["strength"])}
    elif ns:
        inv = {"price": round(ns["price"], 2), "basis": "最近支撑 %.2f" % ns["price"]}

    if ns and nr:
        nxt = "观察支撑 %.2f 与压力 %.2f 的突破/跌破方向；有效突破需成交量配合" % (ns["price"], nr["price"])
    elif nr:
        nxt = "上方最近压力 %.2f，观察能否放量突破" % nr["price"]
    else:
        nxt = "下方最近支撑 %.2f，观察能否守住" % (ns["price"] if ns else 0)

    return {
        "engine": "sr", "mode": "sr_proxy", "mode_label": "sr_proxy", "level": level,
        "bias": bias, "score": score, "confidence": int(conf),
        "supports": sup_out, "resistances": res_out,
        "nearest_support": sup_out[0] if sup_out else None,
        "nearest_resistance": res_out[0] if res_out else None,
        "down_room_pct": round(down_room, 2) if down_room is not None else None,
        "up_room_pct": round(up_room, 2) if up_room is not None else None,
        "rr": round(rr, 2) if rr is not None else None,
        "range_position": round(pos, 2), "range": {"high120": round(h120, 2), "low120": round(l120, 2)},
        "vol_ratio5": round(vr, 2) if vr is not None else None,
        "ma": {"ma20": round(ma20, 2) if ma20 else None, "ma60": round(ma60, 2) if ma60 else None,
               "ma120": round(ma120, 2) if ma120 else None},
        "reasons": reasons,
        "notes": ["sr_proxy：水平位=分形枢轴聚类+均线+斐波那契+区间高低点，容差±%.1f%%" % (tol / price * 100),
                  "赔率=到最近压力空间/到最近支撑空间（研究参考，非交易指令）"],
        "invalidation": inv, "next_observation": nxt,
        "chart": {"supports": sup_out, "resistances": res_out, "ma": {"ma20": round(ma20, 2) if ma20 else None,
                                                                     "ma60": round(ma60, 2) if ma60 else None}},
    }
