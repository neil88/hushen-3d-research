#!/usr/bin/env python3
"""风险与可交易性规则检查（纯标准库）。

用途：用公开日线/名称做规则化风险标记，并统一 T+1 开盘执行与涨跌停不可成交判定。
不构成投资建议，只用于把「研究信号」与「可执行信号」区分开。

口径：
  - 涨跌幅限制：主板 10%；创业板/科创板 20%；北交所 30%；ST/*ST 5%；港股 0（无涨跌幅限制）。
  - T+1 执行：以信号日次日开盘价为买入价；若次日开盘价已达到涨停价（≥ 涨停价 × 0.998）
    或成交量≤0（停牌/一字板），视为「按开盘价不可成交」。
  - 默认双边成本 + 滑点估计 0.15%（佣金、印花税、过户费与冲击成本的粗略合计），
    仅为可复现的默认假设，可按用户实际费率调整该常量。
"""
from __future__ import annotations

import math

COST_ROUND_TRIP_PCT = 0.15


def _num(x):
    try:
        v = float(x)
        return None if math.isnan(v) else v
    except Exception:  # noqa: BLE001
        return None


def limit_pct(code: str, name: str = "") -> float:
    """按代码与名称返回涨跌幅限制百分比。"""
    c = (code or "").lower()
    n = (name or "").upper()
    if "ST" in n or "退" in n:
        return 5.0
    digits = "".join(ch for ch in c if ch.isdigit())[-6:]
    if c.startswith("bj") or digits.startswith(("43", "83", "87", "88", "92")):
        return 30.0
    if c.startswith("hk"):
        return 0.0
    if digits.startswith(("300", "301", "688", "689")):
        return 20.0
    return 10.0


def can_enter_next_open(code: str, name: str, prev_close: float, bar: dict):
    """判断次日能否以开盘价买入。返回 (tradable, reason, entry_price)。"""
    if not bar:
        return False, "无次日K线", None
    o = _num(bar.get("open"))
    v = _num(bar.get("volume"))
    if o is None or o <= 0:
        return False, "次日无开盘价", None
    if v is not None and v <= 0:
        return False, "次日无成交量（停牌/一字板）", None
    lim = limit_pct(code, name)
    if lim > 0 and prev_close and prev_close > 0:
        threshold = prev_close * (1.0 + lim / 100.0)
        if o >= threshold * 0.998:
            return False, "次日开盘涨停（%.0f%% 限制），按开盘价不可成交" % lim, o
    return True, "", o


def detect(code: str, name: str, bars: list, bench_bars: list | None = None, quote: dict | None = None):
    """规则化风险标记。返回 {'flags': [{level, code, text}], 'max_level': str|None, ...}"""
    flags = []
    n = (name or "").upper()
    if "ST" in n or "退" in n:
        flags.append({"level": "high", "code": "ST",
                      "text": "名称含 ST/退市标记，涨跌幅限制与退市风险需单独处理"})
    if not bars or len(bars) < 120:
        flags.append({"level": "medium", "code": "NEW",
                      "text": "日线不足120根（次新或长期停牌），结构样本有限"})
    if bars and bench_bars:
        last = bars[-1].get("date", "")
        bdates = [b.get("date", "") for b in bench_bars]
        if last and bdates:
            later = sum(1 for d in bdates if d > last)
            if later >= 2:
                flags.append({"level": "high", "code": "SUSPEND",
                              "text": "最新K线落后基准 %d 个交易日（停牌或数据滞后）" % later})
    if bars and len(bars) >= 21:
        lim = limit_pct(code, name)
        if lim > 0:
            ups = downs = 0
            for i in range(len(bars) - 20, len(bars)):
                prev = _num(bars[i - 1].get("close"))
                cur = _num(bars[i].get("close"))
                if not prev or prev <= 0 or cur is None:
                    continue
                chg = (cur / prev - 1.0) * 100.0
                if chg >= lim - 0.6:
                    ups += 1
                elif chg <= -(lim - 0.6):
                    downs += 1
            if ups or downs:
                flags.append({"level": "medium", "code": "LIMIT",
                              "text": "近20日涨停 %d 次、跌停 %d 次（%.0f%% 限制）" % (ups, downs, lim)})
        gaps = []
        for i in range(max(1, len(bars) - 5), len(bars)):
            prev = _num(bars[i - 1].get("close"))
            op = _num(bars[i].get("open"))
            if prev and prev > 0 and op is not None and abs(op / prev - 1.0) >= 0.05:
                gaps.append("%s %+.1f%%" % (bars[i].get("date", ""), (op / prev - 1.0) * 100.0))
        if gaps:
            flags.append({"level": "medium", "code": "GAP", "text": "近5日跳空≥5%%：%s" % "、".join(gaps)})
        vols = [_num(b.get("volume")) or 0.0 for b in bars[-21:]]
        if len(vols) >= 21:
            avg20 = sum(vols[:-1]) / 20.0
            if avg20 > 0 and vols[-1] >= avg20 * 2.5:
                flags.append({"level": "low", "code": "VOL",
                              "text": "最新成交量 %.1f 倍于20日均量，注意事件/情绪驱动" % (vols[-1] / avg20)})
    order = {"high": 3, "medium": 2, "low": 1}
    max_level = max((f["level"] for f in flags), key=lambda x: order.get(x, 0), default=None)
    return {"flags": flags, "max_level": max_level, "limit_pct": limit_pct(code, name),
            "cost_round_trip_pct": COST_ROUND_TRIP_PCT}


def plan(bars, engines, price=None):
    """研究性风险/赔率/仓位算例（不构成投资建议、不构成买卖指令）。

    数据：ATR14 波动率、最近支撑/压力空间、结构失效位（缠论/威科夫/道氏/支撑压力/筹码中低于现价且最近者）、
    赔率 = 到压力空间 / 到失效位空间；单笔风险 1% 对应仓位 = 1% / 失效位距离（研究算例，上限 50%，不含杠杆）。
    """
    try:
        import indicators as ind
        if not bars or len(bars) < 20:
            return None
        price = price or bars[-1]["close"]
        atr14 = ind.atr(bars, 14)[-1]
        atr_pct = round(atr14 / price * 100.0, 2) if (atr14 and price) else None
        sr = (engines or {}).get("sr") or {}
        sup = (sr.get("nearest_support") or {}).get("price")
        res = (sr.get("nearest_resistance") or {}).get("price")
        up_room = round((res - price) / price * 100.0, 2) if res else None
        down_room = round((price - sup) / price * 100.0, 2) if sup else None
        cands = []
        for e in ("chan", "wyckoff", "dow", "sr", "chips"):
            x = (engines or {}).get(e) or {}
            inv = x.get("invalidation") or {}
            p = inv.get("price")
            if p is not None and 0 < p < price:
                cands.append({"engine": e, "price": p, "dist_pct": round((price - p) / price * 100.0, 2),
                              "basis": inv.get("basis", "")})
        cands.sort(key=lambda c: c["dist_pct"])
        stop = cands[0] if cands else None
        rr = round(up_room / stop["dist_pct"], 2) if (up_room and stop and stop["dist_pct"] > 0) else None
        pos = round(min(50.0, 1.0 / (stop["dist_pct"] / 100.0)), 1) if (stop and stop["dist_pct"] > 0) else None
        return {"price": price, "atr14": round(atr14, 2) if atr14 else None, "atr_pct": atr_pct,
                "support": sup, "resistance": res, "up_room_pct": up_room, "down_room_pct": down_room,
                "stop": stop, "rr": rr, "risk1_pos_pct": pos,
                "note": "研究性算例：单笔风险1%对应仓位=1%/失效位距离，上限50%；不构成仓位或买卖指令"}
    except Exception:  # noqa: BLE001
        return None
