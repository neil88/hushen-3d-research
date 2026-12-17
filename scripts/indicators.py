#!/usr/bin/env python3
"""纯标准库技术指标：MA / EMA / MACD / RSI / ATR / MFI / CMF / OBV / 量比。"""
from __future__ import annotations


def sma(vals, n):
    out = [None] * len(vals)
    s = 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(vals, n):
    out = []
    k = 2.0 / (n + 1.0)
    prev = None
    for v in vals:
        prev = v if prev is None else v * k + prev * (1 - k)
        out.append(prev)
    return out


def macd(closes, fast=12, slow=26, signal=9):
    """返回 (dif, dea, hist=2*(dif-dea))，长度与 closes 对齐。"""
    ef = ema(closes, fast)
    es = ema(closes, slow)
    dif = [a - b for a, b in zip(ef, es)]
    dea = ema(dif, signal)
    hist = [2.0 * (a - b) for a, b in zip(dif, dea)]
    return dif, dea, hist


def rsi(closes, n=14):
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    ag, al = gains / n, losses / n
    out[n] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0.0)) / n
        al = (al * (n - 1) + max(-d, 0.0)) / n
        out[i] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    return out


def atr(bars, n=14):
    out = [None] * len(bars)
    trs = []
    for i, b in enumerate(bars):
        if i == 0:
            tr = b["high"] - b["low"]
        else:
            pc = bars[i - 1]["close"]
            tr = max(b["high"] - b["low"], abs(b["high"] - pc), abs(b["low"] - pc))
        trs.append(tr)
        if i >= n:
            out[i] = sum(trs[i - n + 1:i + 1]) / n
        elif i == n - 1:
            out[i] = sum(trs) / n
    return out


def mfi(bars, n=14):
    """资金流量指标（量价资金代理）：tp*vol 的流向占比。"""
    out = [None] * len(bars)
    if len(bars) <= n:
        return out
    tps, flows = [], []
    for b in bars:
        tp = (b["high"] + b["low"] + b["close"]) / 3.0
        tps.append(tp)
        flows.append(tp * b["volume"])
    for i in range(1, len(bars)):
        pos = neg = 0.0
        start = max(1, i - n + 1)
        for j in range(start, i + 1):
            if tps[j] > tps[j - 1]:
                pos += flows[j]
            elif tps[j] < tps[j - 1]:
                neg += flows[j]
        if i >= n:
            out[i] = 100.0 if neg == 0 else 100.0 - 100.0 / (1.0 + pos / neg)
    return out


def cmf(bars, n=20):
    """Chaikin Money Flow：收市位置加权成交量的净额占比。"""
    out = [None] * len(bars)
    mfv = []
    for b in bars:
        rng = b["high"] - b["low"]
        m = 0.0 if rng <= 0 else ((b["close"] - b["low"]) - (b["high"] - b["close"])) / rng * b["volume"]
        mfv.append(m)
    for i in range(len(bars)):
        if i >= n - 1:
            sv = sum(b["volume"] for b in bars[i - n + 1:i + 1])
            out[i] = None if sv <= 0 else sum(mfv[i - n + 1:i + 1]) / sv
    return out


def obv(bars):
    out = [0.0] * len(bars)
    for i in range(1, len(bars)):
        if bars[i]["close"] > bars[i - 1]["close"]:
            out[i] = out[i - 1] + bars[i]["volume"]
        elif bars[i]["close"] < bars[i - 1]["close"]:
            out[i] = out[i - 1] - bars[i]["volume"]
        else:
            out[i] = out[i - 1]
    return out


def vol_ratio(bars, n=5):
    """最新一根成交量 / 前 n 根均量。"""
    if len(bars) < n + 1:
        return None
    avg = sum(b["volume"] for b in bars[-n - 1:-1]) / n
    return None if avg <= 0 else bars[-1]["volume"] / avg


def pct(a, b):
    """(a/b - 1) * 100"""
    if b in (0, None) or a is None:
        return None
    return (a / b - 1.0) * 100.0


def last_valid(seq):
    for v in reversed(seq):
        if v is not None:
            return v
    return None


def fractal_pivots(bars, k=4):
    """分形枢轴：左右各 k 根内的最高/最低点，同类型相邻只保留更极端者。返回按时间排序列表。"""
    pts = []
    n = len(bars)
    for i in range(k, n - k):
        hi, lo = bars[i]["high"], bars[i]["low"]
        is_h = True
        is_l = True
        for j in range(i - k, i + k + 1):
            if j == i:
                continue
            if bars[j]["high"] > hi or (bars[j]["high"] == hi and j < i):
                is_h = False
            if bars[j]["low"] < lo or (bars[j]["low"] == lo and j < i):
                is_l = False
            if not is_h and not is_l:
                break
        if is_h:
            pts.append({"i": i, "date": bars[i]["date"], "price": hi, "kind": "H"})
        elif is_l:
            pts.append({"i": i, "date": bars[i]["date"], "price": lo, "kind": "L"})
    # 交替化：相邻同类取更极端
    out = []
    for p in pts:
        if out and out[-1]["kind"] == p["kind"]:
            better = (p["price"] > out[-1]["price"]) if p["kind"] == "H" else (p["price"] < out[-1]["price"])
            if better:
                out[-1] = p
        else:
            out.append(p)
    return out


def sma_slope(ma, n_back=10):
    """均线斜率（百分比）：最新值相对 n_back 根前的变化，数据不足返回 None。"""
    if not ma or len(ma) <= n_back or ma[-1] is None or ma[-1 - n_back] in (None, 0):
        return None
    return (ma[-1] / ma[-1 - n_back] - 1.0) * 100.0
