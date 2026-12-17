#!/usr/bin/env python3
"""缠论结构引擎（纯标准库，可复现）。

口径声明（继承 chanlun-trading-system 的降级矩阵）：
  - K线包含、分型、笔：规则化实现（可复现）
  - 线段：笔序列分型代理（segment_proxy）
  - 中枢：三笔重叠（笔中枢）
  - 背驰：同向笔 / 同向线段代理的力度对比（MACD 面积 + 幅度）
  - 买卖点：只能标记为 *_candidate（候选），整体定义口径固定为 structure_proxy，
    不宣称 strict_chanlun（缺少严格递归次级别走势类型）。

输出 bias/score 仅作研究分层，不是交易指令。
"""
from __future__ import annotations

import indicators as ind
from report_common import signal_cn

MIN_STROKE_GAP = 4  # 顶底分型中间 K 线在合并序列中的最小间隔


# ---------------------------------------------------------------- 包含处理
def merge_bars(bars):
    merged = []
    for i, b in enumerate(bars):
        nb = {"high": b["high"], "low": b["low"], "high_date": b["date"], "low_date": b["date"],
              "date": b["date"], "start": i, "end": i, "close": b["close"]}
        if not merged:
            merged.append(nb)
            continue
        last = merged[-1]
        inc = (b["high"] <= last["high"] and b["low"] >= last["low"]) or \
              (b["high"] >= last["high"] and b["low"] <= last["low"])
        if not inc:
            merged.append(nb)
            continue
        if len(merged) >= 2:
            prev = merged[-2]
            up = (last["high"] > prev["high"]) or (last["high"] == prev["high"] and last["low"] >= prev["low"])
        else:
            # 仅有 1 根合并K线时无前序方向：用本根 K 线相对上一根的收盘方向近似
            up = b["close"] >= last["close"]
        if up:
            if b["high"] > last["high"]:
                last["high"] = b["high"]
                last["high_date"] = b["date"]
            if b["low"] > last["low"]:
                last["low"] = b["low"]
                last["low_date"] = b["date"]
        else:
            if b["high"] < last["high"]:
                last["high"] = b["high"]
                last["high_date"] = b["date"]
            if b["low"] < last["low"]:
                last["low"] = b["low"]
                last["low_date"] = b["date"]
        last["end"] = i
        last["date"] = b["date"]
        last["close"] = b["close"]
    return merged


def find_fractals(merged):
    fr = []
    for i in range(1, len(merged) - 1):
        a, m, c = merged[i - 1], merged[i], merged[i + 1]
        if m["high"] > a["high"] and m["high"] > c["high"] and m["low"] > a["low"] and m["low"] > c["low"]:
            fr.append({"type": "top", "idx": i, "price": m["high"], "date": m["high_date"]})
        elif m["low"] < a["low"] and m["low"] < c["low"] and m["high"] < a["high"] and m["high"] < c["high"]:
            fr.append({"type": "bottom", "idx": i, "price": m["low"], "date": m["low_date"]})
    return fr


# ---------------------------------------------------------------- 力度计算
def _macd_area(bars, hist, start_date, end_date, direction):
    """同向 MACD 面积：上涨取正柱面积，下跌取负柱面积。"""
    s = 0.0
    for b, h in zip(bars, hist):
        if start_date < b["date"] <= end_date:
            if direction == "up" and h > 0:
                s += h
            elif direction == "down" and h < 0:
                s += -h
    if s <= 0:
        for b, h in zip(bars, hist):
            if start_date < b["date"] <= end_date:
                s += abs(h)
    return s


def _count_bars(bars, start_date, end_date):
    return sum(1 for b in bars if start_date < b["date"] <= end_date)


# ---------------------------------------------------------------- 笔
def _more_extreme(f, last):
    return (f["type"] == "top" and f["price"] > last["price"]) or \
           (f["type"] == "bottom" and f["price"] < last["price"])


def build_strokes(fractals, merged, bars, hist):
    """笔：顶底分型交替 + 最小间隔；同向分型更极端时延伸上一条笔的终点。"""
    if len(fractals) < 2:
        return []
    pairs = []  # [(start_fractal, end_fractal)]
    last = fractals[0]
    for f in fractals[1:]:
        if f["type"] == last["type"]:
            if _more_extreme(f, last):
                old = last
                last = f
                # 上一条笔的终点就是 old → 延伸终点到更极端的 f
                if pairs and pairs[-1][1] is old:
                    pairs[-1] = (pairs[-1][0], f)
            continue
        gap = f["idx"] - last["idx"]
        if gap < MIN_STROKE_GAP:
            continue
        valid = (last["type"] == "bottom" and f["price"] > last["price"]) or \
                (last["type"] == "top" and f["price"] < last["price"])
        if not valid:
            continue
        pairs.append((last, f))
        last = f
    strokes = []
    for a, b in pairs:
        if a["idx"] >= b["idx"]:
            continue
        if (a["type"] == "bottom" and b["price"] <= a["price"]) or (a["type"] == "top" and b["price"] >= a["price"]):
            continue
        strokes.append(_make_stroke(a, b, merged, bars, hist))
    return strokes


def _make_stroke(a, b, merged, bars, hist, kind="stroke"):
    up = b["price"] > a["price"]
    s, e = (a, b) if up else (b, a)
    # 起止点：a 在前、b 在后
    start, end = (a, b) if a["idx"] < b["idx"] else (b, a)
    d = "up" if end["price"] > start["price"] else "down"
    hi = max(start["price"], end["price"])
    lo = min(start["price"], end["price"])
    for m in merged[start["idx"]:end["idx"] + 1]:
        hi = max(hi, m["high"])
        lo = min(lo, m["low"])
    amp = abs(end["price"] / start["price"] - 1.0) * 100.0 if start["price"] else None
    nb = _count_bars(bars, start["date"], end["date"])
    area = _macd_area(bars, hist, start["date"], end["date"], d)
    return {"dir": d, "start_idx": start["idx"], "end_idx": end["idx"], "start_date": start["date"],
            "end_date": end["date"], "start_price": start["price"], "end_price": end["price"],
            "high": hi, "low": lo, "bars": nb, "amplitude_pct": amp, "macd_area": area,
            "slope": (amp / nb) if (amp is not None and nb) else None, "kind": kind}


# ---------------------------------------------------------------- 线段（代理）
def build_segments(strokes, merged, bars, hist):
    if len(strokes) < 3:
        return []
    pts = [{"m_idx": strokes[0]["start_idx"], "price": strokes[0]["start_price"], "date": strokes[0]["start_date"]}]
    for s in strokes:
        pts.append({"m_idx": s["end_idx"], "price": s["end_price"], "date": s["end_date"]})
    fr = []
    for i in range(1, len(pts) - 1):
        a, m, c = pts[i - 1], pts[i], pts[i + 1]
        if m["price"] > a["price"] and m["price"] > c["price"]:
            fr.append({"type": "top", "p": i, "price": m["price"], "date": m["date"]})
        elif m["price"] < a["price"] and m["price"] < c["price"]:
            fr.append({"type": "bottom", "p": i, "price": m["price"], "date": m["date"]})
    if len(fr) < 2:
        # 没有分型时退化为整段一条
        fr = [{"type": "bottom" if strokes[0]["start_price"] < strokes[-1]["end_price"] else "top",
               "p": 0, "price": strokes[0]["start_price"], "date": strokes[0]["start_date"]},
              {"type": "top" if strokes[-1]["end_price"] > strokes[0]["start_price"] else "bottom",
               "p": len(pts) - 1, "price": strokes[-1]["end_price"], "date": strokes[-1]["end_date"]}]
    segs = []
    last = fr[0]
    for f in fr[1:]:
        if f["type"] == last["type"]:
            if (f["type"] == "top" and f["price"] > last["price"]) or \
               (f["type"] == "bottom" and f["price"] < last["price"]):
                last = f
            continue
        if f["p"] - last["p"] < 3:
            continue
        valid = (last["type"] == "bottom" and f["price"] > last["price"]) or \
                (last["type"] == "top" and f["price"] < last["price"])
        if not valid:
            continue
        a, b = last, f
        start, end = (a, b) if a["p"] < b["p"] else (b, a)
        d = "up" if end["price"] > start["price"] else "down"
        rng_s = strokes[start["p"]:end["p"]]
        hi = max([s["high"] for s in rng_s] + [start["price"], end["price"]])
        lo = min([s["low"] for s in rng_s] + [start["price"], end["price"]])
        amp = abs(end["price"] / start["price"] - 1.0) * 100.0 if start["price"] else None
        nb = _count_bars(bars, start["date"], end["date"])
        area = _macd_area(bars, hist, start["date"], end["date"], d)
        segs.append({"dir": d, "start_date": start["date"], "end_date": end["date"],
                     "start_price": start["price"], "end_price": end["price"], "high": hi, "low": lo,
                     "bars": nb, "strokes": len(rng_s), "amplitude_pct": amp, "macd_area": area,
                     "slope": (amp / nb) if (amp is not None and nb) else None, "kind": "segment"})
        last = f
    return segs


# ---------------------------------------------------------------- 中枢（笔中枢）
def build_centers(strokes):
    centers = []
    i = 0
    n = len(strokes)
    while i + 2 < n:
        three = strokes[i:i + 3]
        zg = min(s["high"] for s in three)
        zd = max(s["low"] for s in three)
        if zd < zg:
            gg = max(s["high"] for s in three)
            dd = min(s["low"] for s in three)
            j = i + 2
            while j + 1 < n and strokes[j + 1]["low"] <= zg and strokes[j + 1]["high"] >= zd:
                j += 1
                gg = max(gg, strokes[j]["high"])
                dd = min(dd, strokes[j]["low"])
            centers.append({"start_idx": i, "end_idx": j, "start_date": strokes[i]["start_date"],
                            "end_date": strokes[j]["end_date"], "zg": zg, "zd": zd, "gg": gg, "dd": dd,
                            "strokes": j - i + 1, "extended": (j - i + 1) > 3})
            i = j + 1
        else:
            i += 1
    return centers


def _overlap(a, b):
    lo = max(a["zd"], b["zd"])
    hi = min(a["zg"], b["zg"])
    return lo <= hi


# ---------------------------------------------------------------- 背驰（代理）
def find_divergence(moves, level, bars=None, max_age=15):
    """同向移动力度对比：新极值 + 力度减弱 → 背驰。只返回最近 max_age 根K线内的背驰，避免拿陈旧结构说事。"""
    if len(moves) < 3:
        return None
    cutoff = None
    if bars and len(bars) > max_age:
        cutoff = bars[-max_age - 1]["date"]
    for i in range(len(moves) - 1, 0, -1):
        b = moves[i]
        if b["dir"] not in ("up", "down"):
            continue
        if cutoff and b["end_date"] < cutoff:
            return None
        a = None
        for k in range(i - 1, -1, -1):
            if moves[k]["dir"] == b["dir"]:
                a = moves[k]
                break
        if a is None:
            continue
        if b["kind"] != level:
            continue
        if a["kind"] != level:
            continue
        fa = max(a["macd_area"], 1e-9)
        fb = b["macd_area"]
        ratio = fb / fa
        new_extreme = (b["dir"] == "down" and b["end_price"] < a["end_price"] * 0.999) or \
                      (b["dir"] == "up" and b["end_price"] > a["end_price"] * 1.001)
        amp_ratio = (b["amplitude_pct"] / a["amplitude_pct"]) if (a["amplitude_pct"] and b["amplitude_pct"]) else None
        if new_extreme and ratio < 0.9:
            return {"level": level, "type": "bottom" if b["dir"] == "down" else "top",
                    "dir": b["dir"], "force_ratio": round(ratio, 2),
                    "amp_ratio": round(amp_ratio, 2) if amp_ratio is not None else None,
                    "move_a": {"start_date": a["start_date"], "end_date": a["end_date"],
                               "start_price": a["start_price"], "end_price": a["end_price"],
                               "amplitude_pct": round(a["amplitude_pct"], 2) if a["amplitude_pct"] else None,
                               "macd_area": round(a["macd_area"], 2)},
                    "move_b": {"start_date": b["start_date"], "end_date": b["end_date"],
                               "start_price": b["start_price"], "end_price": b["end_price"],
                               "amplitude_pct": round(b["amplitude_pct"], 2) if b["amplitude_pct"] else None,
                               "macd_area": round(b["macd_area"], 2)},
                    "note": "同向%s代理力度对比：后段创新%s但MACD面积缩至前段的%.0f%%" % (
                        "线段" if level == "segment" else "笔",
                        "低" if b["dir"] == "down" else "高", ratio * 100)}
    return None


# ---------------------------------------------------------------- 主入口
def analyze(bars, level="day"):
    if len(bars) < 60:
        return {"engine": "chan", "mode": "insufficient_data", "level": level, "bias": "neutral", "score": 0,
                "confidence": 0, "state": "unclear", "signals": [], "primary_signal": "none",
                "notes": ["K线不足60根，无法做结构分析"], "invalidation": None, "chart": {"bars": bars[-120:]}}
    closes = [b["close"] for b in bars]
    _, _, hist = ind.macd(closes)
    merged = merge_bars(bars)
    fractals = find_fractals(merged)
    strokes = build_strokes(fractals, merged, bars, hist)
    segments = build_segments(strokes, merged, bars, hist)
    centers = build_centers(strokes)
    last_close = bars[-1]["close"]
    last_date = bars[-1]["date"]

    div_seg = find_divergence(segments, "segment", bars, max_age=15)
    div_str = find_divergence(strokes, "stroke", bars, max_age=8)
    # 背驰必须落在最近 12 根K线内，避免把陈旧结构当作当前信号
    recent_cut = bars[-13]["date"] if len(bars) > 13 else bars[0]["date"]
    divergence = None
    for d in (div_seg, div_str):
        if d and d["move_b"]["end_date"] >= recent_cut:
            divergence = d
            break

    last_center = centers[-1] if centers else None
    signals = []
    notes = []
    if last_center:
        c = last_center
        after = strokes[c["end_idx"] + 1:]
        ls = strokes[-1] if strokes else None
        prev = strokes[-2] if len(strokes) >= 2 else None
        # 三买：离开中枢向上后，回抽笔低点不回到中枢（> zg）
        if last_close > c["zg"] and ls and prev and ls["dir"] == "down" and prev["dir"] == "up":
            if ls["low"] > c["zg"] and prev["high"] > c["zg"]:
                signals.append({"type": "third_buy_candidate", "side": "buy", "strength": 45,
                                "date": ls["end_date"], "price": ls["end_price"],
                                "invalidation": c["zg"],
                                "desc": "价格离开中枢[%.2f,%.2f]后回抽低点%.2f未回到中枢，构成三买候选" % (c["zd"], c["zg"], ls["end_price"])})
        # 三卖
        if last_close < c["zd"] and ls and prev and ls["dir"] == "up" and prev["dir"] == "down":
            if ls["high"] < c["zd"] and prev["low"] < c["zd"]:
                signals.append({"type": "third_sell_candidate", "side": "sell", "strength": -45,
                                "date": ls["end_date"], "price": ls["end_price"],
                                "invalidation": c["zd"],
                                "desc": "价格跌破中枢[%.2f,%.2f]后反抽高点%.2f未回到中枢，构成三卖候选" % (c["zd"], c["zg"], ls["end_price"])})
        # 三买延续：回抽笔守住 zg 后已重新向上（最新笔为向上、回抽为上一笔、再前一笔为离开笔），
        # 只要价格未跌回回抽低点/中枢，三买候选不因出现新笔而消失。
        p2 = strokes[-3] if len(strokes) >= 3 else None
        if not any(s["type"] == "third_buy_candidate" for s in signals) and last_close > c["zg"] \
                and ls and prev and p2 and ls["dir"] == "up" and prev["dir"] == "down" and p2["dir"] == "up" \
                and prev["end_date"] >= c["end_date"] and p2["high"] > c["zg"] and prev["low"] > c["zg"] \
                and ls["high"] > prev["high"] and last_close > prev["low"]:
            signals.append({"type": "third_buy_candidate", "side": "buy", "strength": 45,
                            "date": prev["end_date"], "price": prev["end_price"],
                            "invalidation": c["zg"],
                            "desc": "价格离开中枢[%.2f,%.2f]后回抽低点%.2f未回到中枢并重新向上，三买候选延续" % (
                                c["zd"], c["zg"], prev["end_price"])})
        # 三卖延续（镜像）
        if not any(s["type"] == "third_sell_candidate" for s in signals) and last_close < c["zd"] \
                and ls and prev and p2 and ls["dir"] == "down" and prev["dir"] == "up" and p2["dir"] == "down" \
                and prev["end_date"] >= c["end_date"] and p2["low"] < c["zd"] and prev["high"] < c["zd"] \
                and ls["low"] < prev["low"] and last_close < prev["high"]:
            signals.append({"type": "third_sell_candidate", "side": "sell", "strength": -45,
                            "date": prev["end_date"], "price": prev["end_price"],
                            "invalidation": c["zd"],
                            "desc": "价格跌破中枢[%.2f,%.2f]后反抽高点%.2f未回到中枢并重新向下，三卖候选延续" % (
                                c["zd"], c["zg"], prev["end_price"])})
        if not any(s["type"].startswith("third") for s in signals) and last_close > c["zg"]:
            signals.append({"type": "breakout_watch", "side": "buy", "strength": 12,
                            "date": last_date, "price": last_close, "invalidation": c["zg"],
                            "desc": "价格运行在中枢上沿%.2f之上，尚未出现回抽确认" % c["zg"]})
        if not any(s["type"].startswith("third") for s in signals) and last_close < c["zd"]:
            signals.append({"type": "breakdown_watch", "side": "sell", "strength": -12,
                            "date": last_date, "price": last_close, "invalidation": c["zd"],
                            "desc": "价格运行在中枢下沿%.2f之下，尚未出现反抽确认" % c["zd"]})

    # 一买 / 一卖：最新线段（不足则笔）新极值 + 同向背驰
    moves = segments if len(segments) >= 2 else strokes
    move_level = "segment" if len(segments) >= 2 else "stroke"
    if moves:
        last_m = moves[-1]
        d_obj = div_seg if (move_level == "segment" and div_seg) else (div_str if move_level == "stroke" else None)
        if d_obj and d_obj["move_b"]["end_date"] == last_m["end_date"]:
            if last_m["dir"] == "down" and d_obj["type"] == "bottom":
                signals.append({"type": "first_buy_candidate", "side": "buy", "strength": 25,
                                "date": last_m["end_date"], "price": last_m["end_price"],
                                "invalidation": last_m["end_price"],
                                "desc": "下跌%s创新低但力度衰减（面积比%.2f），构成一买候选" % (
                                    "线段" if move_level == "segment" else "笔", d_obj["force_ratio"])})
            if last_m["dir"] == "up" and d_obj["type"] == "top":
                signals.append({"type": "first_sell_candidate", "side": "sell", "strength": -25,
                                "date": last_m["end_date"], "price": last_m["end_price"],
                                "invalidation": last_m["end_price"],
                                "desc": "上涨%s创新高但力度衰减（面积比%.2f），构成一卖候选" % (
                                    "线段" if move_level == "segment" else "笔", d_obj["force_ratio"])})

    # 二买 / 二卖：出现过底部/顶部背驰后，回抽不破前低/反抽不过前高
    if divergence and divergence["type"] == "bottom" and divergence["level"] == move_level:
        low1 = divergence["move_b"]["end_price"]
        low_date = divergence["move_b"]["end_date"]
        ls = strokes[-1] if strokes else None
        prev = strokes[-2] if len(strokes) >= 2 else None
        if ls and prev and ls["dir"] == "down" and prev["dir"] == "up" and ls["end_date"] > low_date:
            if ls["low"] > low1 and ls["low"] > 0:
                signals.append({"type": "second_buy_candidate", "side": "buy", "strength": 35,
                                "date": ls["end_date"], "price": ls["end_price"], "invalidation": low1,
                                "desc": "一买低点%.2f后首次回抽低点%.2f未创新低，构成二买候选" % (low1, ls["low"])})
    if divergence and divergence["type"] == "top" and divergence["level"] == move_level:
        high1 = divergence["move_b"]["end_price"]
        high_date = divergence["move_b"]["end_date"]
        ls = strokes[-1] if strokes else None
        prev = strokes[-2] if len(strokes) >= 2 else None
        if ls and prev and ls["dir"] == "up" and prev["dir"] == "down" and ls["end_date"] > high_date:
            if ls["high"] < high1:
                signals.append({"type": "second_sell_candidate", "side": "sell", "strength": -35,
                                "date": ls["end_date"], "price": ls["end_price"], "invalidation": high1,
                                "desc": "一卖高点%.2f后首次反抽高点%.2f未创新高，构成二卖候选" % (high1, ls["high"])})

    # 排序：绝对值强度大的优先
    signals.sort(key=lambda s: -abs(s["strength"]))
    primary = signals[0] if signals else None

    # 状态
    if last_center:
        zg, zd = last_center["zg"], last_center["zd"]
        if last_close > zg:
            state = "above_center"
        elif last_close < zd:
            state = "below_center"
        else:
            state = "center_oscillation"
        if primary and primary["type"] == "third_buy_candidate":
            state = "center_breakout_hold"
        elif primary and primary["type"] == "third_sell_candidate":
            state = "breakdown_hold"
        elif primary and primary["type"].endswith("_buy_candidate"):
            state = "reversal_attempt"
        elif primary and primary["type"].endswith("_sell_candidate"):
            state = "top_attempt"
    else:
        state = "unclear" if len(strokes) < 2 else ("trend_up_uncentered" if strokes[-1]["dir"] == "up" else "trend_down_uncentered")

    # 评分
    score = 0
    if last_center:
        if last_close > last_center["zg"]:
            score += 10
        elif last_close < last_center["zd"]:
            score -= 10
    if divergence:
        score += 10 if divergence["type"] == "bottom" else -10
    for s in signals:
        score += s["strength"]
    score = max(-100, min(100, score))
    bias = "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")

    conf = 46
    conf += 8 if centers else 0
    conf += 8 if divergence else 0
    conf += 8 if primary and primary["type"] != "breakout_watch" and primary["type"] != "breakdown_watch" else 0
    conf += 5 if segments else 0
    conf = min(85, conf)

    notes.append("口径=structure_proxy：分型/笔为规则实现，线段为笔序列分型代理，中枢为三笔重叠")
    notes.append("笔=%d 线段=%d 中枢=%d（合并K线=%d）" % (len(strokes), len(segments), len(centers), len(merged)))
    if last_center:
        notes.append("最近中枢 [zd=%.2f, zg=%.2f] 区间 %s ~ %s，含%d笔%s" % (
            last_center["zd"], last_center["zg"], last_center["start_date"], last_center["end_date"],
            last_center["strokes"], "（已延伸）" if last_center["extended"] else ""))

    # 失效位
    invalidation = None
    if primary:
        invalidation = {"price": primary["invalidation"],
                        "basis": "%s 失效位（%s）" % (signal_cn(primary["type"]), primary["desc"][:40])}
    elif last_center:
        invalidation = {"price": last_center["zd"] if last_close > last_center["zd"] else last_center["zg"],
                        "basis": "中枢下沿" if last_close > last_center["zd"] else "中枢上沿"}

    return {
        "engine": "chan", "mode": "structure_proxy", "level": level,
        "bars": len(bars), "range": [bars[0]["date"], bars[-1]["date"]],
        "merged_count": len(merged), "fractals": len(fractals),
        "strokes_count": len(strokes), "segments_count": len(segments), "centers_count": len(centers),
        "strokes": strokes[-6:], "segments": segments[-4:],
        "centers": centers[-4:], "last_center": last_center,
        "divergence": divergence,
        "signals": signals, "primary_signal": primary["type"] if primary else "none",
        "state": state, "bias": bias, "score": int(score), "confidence": int(conf),
        "invalidation": invalidation,
        "next_observation": _next_obs(primary, last_center, last_close, divergence),
        "notes": notes,
        "chart": _chart_payload(bars, strokes, centers, signals, divergence,
                                 tail_n=_chart_tail_n(level, bars, centers)),
    }


def _next_obs(primary, center, close, divergence):
    if primary and primary["type"] == "third_buy_candidate":
        return "跟踪回抽后能否守住 zg=%.2f；若跌回中枢则三买失效" % center["zg"]
    if primary and primary["type"] == "third_sell_candidate":
        return "跟踪反抽能否压回 zd=%.2f 之下；若重新站回中枢则三卖失效" % center["zd"]
    if primary and primary["type"] == "first_buy_candidate":
        return "观察低点%.2f是否被跌破，以及是否出现30分钟级别转折/底分型确认" % primary["invalidation"]
    if primary and primary["type"] == "first_sell_candidate":
        return "观察高点%.2f是否被突破，以及30分钟级别是否出现顶分型确认" % primary["invalidation"]
    if primary and primary["type"] == "second_buy_candidate":
        return "观察一买低点%.2f是否守住，回抽结束后是否重新站上短期均线" % primary["invalidation"]
    if primary and primary["type"] == "second_sell_candidate":
        return "观察一卖高点%.2f是否被突破，反抽结束后是否重新跌破短期均线" % primary["invalidation"]
    if center:
        if close > center["zg"]:
            return "等待回抽确认（不破 zg=%.2f 才具备三买结构）" % center["zg"]
        if close < center["zd"]:
            return "等待反抽确认（不过 zd=%.2f 才具备三卖结构）" % center["zd"]
        return "中枢震荡中，等待离开中枢的笔方向选择（上沿%.2f / 下沿%.2f）" % (center["zg"], center["zd"])
    return "结构未完成，等待出现中枢或背驰信号"


def _chart_tail_n(level, bars, centers):
    """日/周线固定 120 根；分钟级至少 240 根，并向前扩展到包含最近中枢的起点。"""
    if level in ("day", "week"):
        return 120
    n = 240
    if centers:
        c0 = centers[-1]["start_date"]
        for i, b in enumerate(bars):
            if b["date"] >= c0:
                n = max(n, len(bars) - i + 4)
                break
    return min(len(bars), n)


def _chart_payload(bars, strokes, centers, signals, divergence, tail_n=120):
    tail = bars[-tail_n:]
    start_d = tail[0]["date"]

    def rng(x):
        return {"date": x["date"], "open": round(x["open"], 3), "high": round(x["high"], 3),
                "low": round(x["low"], 3), "close": round(x["close"], 3), "volume": round(x["volume"], 2)}
    return {
        "bars": [rng(b) for b in tail],
        "strokes": [{"start_date": s["start_date"], "end_date": s["end_date"],
                     "start_price": s["start_price"], "end_price": s["end_price"], "dir": s["dir"]}
                    for s in strokes if s["start_date"] >= start_d and s["end_date"] >= start_d],
        "centers": [{"start_date": c["start_date"], "end_date": c["end_date"], "zg": c["zg"], "zd": c["zd"],
                     "gg": c["gg"], "dd": c["dd"]} for c in centers if c["start_date"] >= start_d and c["end_date"] >= start_d],
        "markers": [{"date": s["date"], "price": s["price"], "type": s["type"], "side": s["side"]}
                    for s in signals if s["date"] >= start_d and not s["type"].endswith("_watch")],
        "divergence": None if not divergence else {
            "type": divergence["type"], "date_b": divergence["move_b"]["end_date"],
            "price_b": divergence["move_b"]["end_price"], "level": divergence["level"]},
    }
