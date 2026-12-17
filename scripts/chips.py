#!/usr/bin/env python3
"""筹码分布引擎（纯标准库，规则代理 chips_proxy）。

模型：以日线 OHLC + 换手率做衰减换手（经典三角形分布）：
  每日 chips_new = chips_old * (1 - t) + t * 当日成交筹码分布（三角形，峰在均价 (H+L+C)/3）
  t = 当日换手率（%/100，截断至 0.9）。
输出：获利盘比例、平均成本、90%/70% 筹码集中度、主筹码峰（价格与占比）、套牢盘比例、峰与现价关系。
局限：换手率为历史值（东财）或按流通股本估算；筹码分布本身是概率模型，不代表真实持仓账户。
"""
from __future__ import annotations

import indicators as ind  # noqa: F401


def _bias(score):
    return "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")


def _metrics(chips, centers, price):
    tot = sum(chips)
    if tot <= 0:
        return None
    prof = sum(c for c, p in zip(chips, centers) if p < price) / tot
    avg = sum(c * p for c, p in zip(chips, centers)) / tot
    cum = 0.0
    p5 = p15 = p85 = p95 = None
    for c, p in zip(chips, centers):
        cum += c / tot
        if p5 is None and cum >= 0.05:
            p5 = p
        if p15 is None and cum >= 0.15:
            p15 = p
        if p85 is None and cum >= 0.85:
            p85 = p
        if p95 is None and cum >= 0.95:
            p95 = p
            break
    p5 = p5 or centers[0]
    p15 = p15 or p5
    p85 = p85 or centers[-1]
    p95 = p95 or centers[-1]
    conc90 = (p95 - p5) / (p95 + p5) * 100.0 if (p95 + p5) > 0 else 0.0
    conc70 = (p85 - p15) / (p85 + p15) * 100.0 if (p85 + p15) > 0 else 0.0
    peak_i = max(range(len(chips)), key=lambda i: chips[i])
    return {"profit_ratio": round(prof, 3), "avg_cost": round(avg, 2),
            "p5": round(p5, 2), "p95": round(p95, 2), "conc90": round(conc90, 1),
            "p15": round(p15, 2), "p85": round(p85, 2), "conc70": round(conc70, 1),
            "peak_price": round(centers[peak_i], 2), "peak_share": round(chips[peak_i] / tot * 100.0, 2)}


def _run(bars, turnover, bins=100, lookback=250, collect=True):
    """核心循环：返回 (series, last_chips, centers)。因果计算，前段为 None。"""
    n = len(bars)
    out = [None] * n
    if n == 0 or not turnover:
        return out, None, None
    start = max(0, n - lookback)
    seg = bars[start:]
    tseg = turnover[start:]
    hi = max(b["high"] for b in seg)
    lo = min(b["low"] for b in seg)
    if hi <= lo:
        return out, None, None
    step = (hi - lo) / bins
    centers = [lo + (k + 0.5) * step for k in range(bins)]
    chips = [0.0] * bins
    first = True
    for idx, b in enumerate(seg):
        t = tseg[idx]
        t = 0.0 if t is None else max(0.0, min(0.9, float(t) / 100.0))
        if first:
            avg = (b["high"] + b["low"] + b["close"]) / 3.0
            k = max(0, min(bins - 1, int((avg - lo) / step)))
            chips[k] = 1.0
            first = False
        elif t > 0:
            decay = 1.0 - t
            chips = [c * decay for c in chips]
            a = max(0, min(bins - 1, int((b["low"] - lo) / step)))
            z = max(0, min(bins - 1, int((b["high"] - lo) / step)))
            avg = (b["high"] + b["low"] + b["close"]) / 3.0
            half = max((b["high"] - b["low"]) / 2.0, step)
            ws = [max(0.0, 1.0 - abs(centers[k] - avg) / half) + 1e-6 for k in range(a, z + 1)]
            sw = sum(ws) or 1.0
            for k, w in zip(range(a, z + 1), ws):
                chips[k] += t * w / sw
        s = sum(chips)
        if s > 0:
            chips = [c / s for c in chips]
        if collect:
            out[start + idx] = _metrics(chips, centers, b["close"])
    return out, chips, centers


def series(bars, turnover, bins=100, lookback=250):
    """逐日筹码指标列表（与 bars 等长，前段为 None），供校准使用。"""
    out, _, _ = _run(bars, turnover, bins, lookback, collect=True)
    return out


def score_metrics(m, price):
    pr = m["profit_ratio"]
    conc = m["conc90"]
    peak = m["peak_price"]
    avg = m["avg_cost"]
    score = 0.0
    reasons = []
    if 0.25 <= pr <= 0.85:
        score += 10; reasons.append("获利盘 %.0f%%（健康区间）" % (pr * 100))
    elif pr < 0.15:
        score -= 10; reasons.append("获利盘仅 %.0f%%（套牢盘沉重）" % (pr * 100))
    elif pr > 0.95:
        score -= 5; reasons.append("获利盘 %.0f%%（获利了结压力大）" % (pr * 100))
    if price > avg * 1.02:
        score += 10; reasons.append("现价站上平均成本 %.2f" % avg)
    elif price < avg * 0.98:
        score -= 10; reasons.append("现价低于平均成本 %.2f" % avg)
    dist_peak = (price - peak) / price * 100.0 if price else 0.0
    if 0.0 <= dist_peak <= 8.0:
        score += 10; reasons.append("主筹码峰 %.2f 在下方构成支撑（距离 %.1f%%）" % (peak, dist_peak))
    elif -8.0 <= dist_peak < 0.0:
        score -= 10; reasons.append("主筹码峰 %.2f 在上方构成压力（距离 %.1f%%）" % (peak, -dist_peak))
    if conc < 15:
        score += 8; reasons.append("90%%筹码集中度 %.1f%%（集中）" % conc)
    elif conc > 30:
        score -= 8; reasons.append("90%%筹码集中度 %.1f%%（发散）" % conc)
    if pr < 0.35 and price > avg:
        score += 4; reasons.append("刚突破成本区（获利盘仍低，抛压有限）")
    if pr > 0.90 and conc > 25:
        score -= 4; reasons.append("高位获利盘丰厚且筹码发散")
    score = int(round(max(-100.0, min(100.0, score))))
    if pr >= 0.6 and price > avg and peak <= price:
        state = "获利盘主导·筹码峰支撑"
    elif pr <= 0.4 and price < avg:
        state = "套牢盘主导·筹码峰压制"
    elif conc < 15 and abs(price - avg) / price < 0.05:
        state = "成本区附近·筹码集中"
    elif conc < 15:
        state = "筹码集中（单峰）"
    else:
        state = "筹码分散"
    return {"score": score, "bias": _bias(score), "state": state, "reasons": reasons}


def analyze(bars, turnover=None, turnover_source="", level="day"):
    n = len(bars)
    if n < 60 or not turnover or len(turnover) < n:
        return {"engine": "chips", "mode": "insufficient_data", "level": level, "bias": "na",
                "score": None, "confidence": 0, "notes": ["缺少换手率或K线不足，筹码分布不可得"],
                "invalidation": None, "next_observation": "", "mode_label": "chips_proxy"}
    ser, chips, centers = _run(bars, turnover, bins=100, lookback=250, collect=False)
    m = _metrics(chips, centers, bars[-1]["close"]) if chips else None
    if m is None:
        return {"engine": "chips", "mode": "insufficient_data", "level": level, "bias": "na",
                "score": None, "confidence": 0, "notes": ["筹码分布计算失败"],
                "invalidation": None, "next_observation": "", "mode_label": "chips_proxy"}
    price = bars[-1]["close"]
    sc = score_metrics(m, price)
    conf = 52 + (8 if n >= 120 else 0) + (5 if turnover_source == "eastmoney_history" else -4)
    conf = max(35, min(68, conf))

    peak = m["peak_price"]
    avg = m["avg_cost"]
    if sc["bias"] == "bullish":
        inv = {"price": round(peak, 2), "basis": "筹码峰 %.2f 若被跌破，获利盘转套牢，筹码支撑失效" % peak}
        nxt = "观察主筹码峰 %.2f 与平均成本 %.2f 能否守住；获利盘>90%%且放量滞涨需防派发" % (peak, avg)
    elif sc["bias"] == "bearish":
        inv = {"price": round(peak, 2), "basis": "收复主筹码峰 %.2f 则套牢盘压力缓解" % peak}
        nxt = "观察能否放量收复主筹码峰 %.2f / 平均成本 %.2f；未收复前反弹视为套牢盘解套压力" % (peak, avg)
    else:
        inv = {"price": round(avg, 2), "basis": "平均成本 %.2f 为筹码中枢" % avg}
        nxt = "观察筹码是否向现价附近收敛（集中度下降）以及能否站稳平均成本 %.2f" % avg

    # 图表：真实分布按 2 档合并为 50 根
    tot = sum(chips) or 1.0
    hist = []
    for i in range(0, len(chips), 2):
        pair = chips[i:i + 2]
        share = sum(pair) / tot * 100.0
        c = sum(c for p, c in zip(centers[i:i + 2], pair)) / max(len(pair), 1)
        hist.append({"price": round(c, 2), "share": round(share, 2)})

    return {
        "engine": "chips", "mode": "chips_proxy", "mode_label": "chips_proxy", "level": level,
        "bias": sc["bias"], "score": sc["score"], "confidence": int(conf), "state": sc["state"],
        "profit_ratio": m["profit_ratio"], "avg_cost": m["avg_cost"],
        "conc90": m["conc90"], "conc70": m["conc70"], "cost_range90": [m["p5"], m["p95"]],
        "peak_price": m["peak_price"], "peak_share": m["peak_share"],
        "trapped_ratio": round(1.0 - m["profit_ratio"], 3),
        "turnover_source": turnover_source or "unknown",
        "reasons": sc["reasons"],
        "notes": ["chips_proxy：日线换手衰减模型（三角形分布，100档）",
                  "换手率来源：%s；90%%成本区间 %.2f~%.2f，集中度 %.1f%%" % (
                      turnover_source or "unknown", m["p5"], m["p95"], m["conc90"])],
        "invalidation": inv, "next_observation": nxt,
        "chart": {"hist": hist, "price": round(price, 2), "avg_cost": m["avg_cost"],
                  "peak_price": m["peak_price"], "profit_ratio": m["profit_ratio"]},
    }
