#!/usr/bin/env python3
"""游资/龙虎榜引擎（纯标准库，规则代理 hotmoney_proxy）。

数据：东方财富龙虎榜个股记录 + 买方营业部席位（近 240 日，按 as_of 截断防未来函数）。
识别：上榜次数、最近上榜距今天数、净买额/成交额、机构专用、北向（沪深股通）、知名游资营业部关键词、上榜后 D5 跟随效应。
局限：龙虎榜只覆盖异动股（多数交易日无记录 = 中性）；席位名称与实际操盘方无官方对应，关键词表为经验归类。
"""
from __future__ import annotations

import re
from datetime import datetime

FAMOUS_KEYWORDS = (
    "溧阳路", "江苏路", "桑田路", "绍兴", "上塘路", "绿景路", "金田路",
    "荣超商务中心", "蛇口工业七路", "宛平南路", "太平南路", "上海分公司",
    "深圳益田路", "佛山季华", "宁波解放南", "杭州体育场路",
)
INST_KEYWORDS = ("机构专用",)
NORTH_KEYWORDS = ("深股通专用", "沪股通专用")


def _bias(score):
    return "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")


def _days_between(a, b):
    try:
        d1 = datetime.strptime(a[:10], "%Y-%m-%d")
        d2 = datetime.strptime(b[:10], "%Y-%m-%d")
        return (d1 - d2).days
    except Exception:  # noqa: BLE001
        return None


def _age(as_of, d):
    """距今自然日数；解析失败按极大值处理（注意 0 是合法值，不能用 `or 999`）。"""
    v = _days_between(as_of, d)
    return 9999 if v is None else v


def _classify_seat(name):
    n = name or ""
    if any(k in n for k in INST_KEYWORDS):
        return "机构"
    if any(k in n for k in NORTH_KEYWORDS):
        return "北向"
    if "拉萨" in n:
        return "拉萨（散户/量化）"
    if any(k in n for k in FAMOUS_KEYWORDS):
        return "知名游资"
    return "营业部"


def analyze(code, lhb_records, bars=None, seats=None, level="day"):
    """lhb_records: datasource.get_lhb() 输出（按日期倒序）；seats: get_lhb_seats() 输出。"""
    as_of = bars[-1]["date"] if bars else (lhb_records[0]["date"] if lhb_records else None)
    if as_of is None:
        return None
    recs = [r for r in (lhb_records or []) if r.get("date") and r["date"] <= as_of]
    recs.sort(key=lambda r: r["date"], reverse=True)
    recent_60 = [r for r in recs if _age(as_of, r["date"]) <= 60]
    recent_20 = [r for r in recs if _age(as_of, r["date"]) <= 20]

    # 席位（仅取最近一次上榜日，且该日 ≤ as_of）
    seat_info = []
    last_date = recs[0]["date"] if recs else None
    if last_date and seats:
        for s in seats:
            if s.get("date") != last_date:
                continue
            kind = _classify_seat(s.get("name", ""))
            seat_info.append({"date": s["date"], "name": s.get("name", ""), "kind": kind,
                              "buy_yi": s.get("buy_yi"), "sell_yi": s.get("sell_yi"), "prob3": s.get("prob3")})
    kinds = {}
    for s in seat_info:
        kinds[s["kind"]] = kinds.get(s["kind"], 0) + 1
    famous = [s for s in seat_info if s["kind"] == "知名游资"]
    inst_seat = any(s["kind"] == "机构" for s in seat_info)
    north_seat = any(s["kind"] == "北向" for s in seat_info)

    if not recent_60:
        # 近 60 日未上榜：游资/机构异动缺失，中性低置信（不是利空）
        return {
            "engine": "hotmoney", "mode": "hotmoney_proxy", "mode_label": "hotmoney_proxy", "level": level,
            "bias": "neutral", "score": 0, "confidence": 38, "lhb_count_60": 0, "lhb_count_20": 0,
            "last_date": recs[0]["date"] if recs else None,
            "days_since": _days_between(as_of, recs[0]["date"]) if recs else None,
            "net_buy_latest": None, "net_buy_60": 0.0, "inst": False, "north": False,
            "famous_seats": [], "seat_kinds": {}, "follow_d5": None,
            "state": "近60日未上榜（无游资/机构席位异动）",
            "reasons": ["近60日龙虎榜无记录 → 无上榜资金异动，游资维度中性"],
            "notes": ["hotmoney_proxy：数据来源东财龙虎榜；近60日无记录按中性处理"],
            "invalidation": {"price": None, "basis": "若后续上榜且净卖出，游资逻辑转弱"},
            "next_observation": "关注是否首次上榜且为买方净买入（机构/知名游资席位）",
            "records": recs[:5], "seats": seat_info[:8],
        }

    latest = recent_60[0]
    net_buy_60 = round(sum(r["net_yi"] for r in recent_60), 3)
    net_buy_20 = round(sum(r["net_yi"] for r in recent_20), 3)
    deal_latest = latest.get("deal_yi") or 0.0
    # 净买占成交比优先用当日全场成交额（ACCUM_AMOUNT）；缺失时退回榜单买卖额（会偏高，仅兜底）
    base_amount = latest.get("amount_yi") or deal_latest
    net_ratio = (latest["net_yi"] / base_amount * 100.0) if base_amount > 0 else None
    ratio_base = "当日总成交额" if latest.get("amount_yi") else "榜单买卖额（兜底）"
    days_since = _days_between(as_of, latest["date"])
    inst = any("机构" in (r.get("explain") or "") for r in recent_60[:3]) or inst_seat
    # 上榜后 D5 跟随效应（仅用已走完 D5 的旧记录，避免未来函数：最近 60 日以外的记录）
    old = [r for r in recs if r.get("d5") is not None and _age(as_of, r["date"]) > 15][:5]
    follow_d5 = round(sum(r["d5"] for r in old) / len(old), 2) if old else None

    score = 0.0
    reasons = []
    # 最近一次上榜方向
    if latest["net_yi"] > 0:
        if net_ratio is not None and net_ratio >= 5:
            score += 12; reasons.append("最近上榜净买 %.2f 亿（占成交 %.1f%%）" % (latest["net_yi"], net_ratio))
        else:
            score += 5; reasons.append("最近上榜净买 %.2f 亿" % latest["net_yi"])
    else:
        if net_ratio is not None and net_ratio <= -5:
            score -= 12; reasons.append("最近上榜净卖 %.2f 亿（占成交 %.1f%%）" % (latest["net_yi"], net_ratio))
        else:
            score -= 4; reasons.append("最近上榜净卖 %.2f 亿" % latest["net_yi"])
    if inst and latest["net_yi"] > 0:
        score += 8; reasons.append("有机构专用/机构买入（%s）" % (latest.get("explain") or "")[:24])
    if north_seat and latest["net_yi"] > 0:
        score += 4; reasons.append("北向席位参与且上榜净买")
    if famous:
        buy_famous = sum((s.get("buy_yi") or 0) for s in famous)
        if buy_famous > 0 and latest["net_yi"] > 0:
            score += 6; reasons.append("知名游资席位买入（%s）" % "、".join(s["name"][:14] for s in famous[:2]))
        elif famous:
            score += 2; reasons.append("知名游资席位现身（净买需结合榜单）")
    if len(recent_60) >= 3 and latest["net_yi"] <= 0:
        score -= 6; reasons.append("近60日上榜 %d 次且最近净卖（反复上榜）" % len(recent_60))
    if follow_d5 is not None:
        if follow_d5 > 2:
            score += 6; reasons.append("历史上榜后5日平均 %+.1f%%（跟随效应正）" % follow_d5)
        elif follow_d5 < -2:
            score -= 6; reasons.append("历史上榜后5日平均 %+.1f%%（上榜后走弱）" % follow_d5)
    if days_since is not None and days_since <= 5 and latest["net_yi"] > 0:
        score += 4; reasons.append("上榜距今仅 %d 天（资金仍在场）" % days_since)
    score = int(round(max(-60.0, min(60.0, score))))
    bias = _bias(score)
    conf = 42 + (6 if len(recent_60) >= 1 else 0) + (5 if seat_info else 0) + (4 if len(recent_60) >= 3 else 0)
    conf = min(62, conf)

    if bias == "bullish":
        state = "游资/机构席位净买"
        inv = {"price": None, "basis": "游资逻辑转弱条件：最近上榜净卖或跌破上榜日最低价"}
        nxt = "观察近5日是否持续净买/席位接力；最新上榜日 %.2f 为参考防守位" % (latest.get("change_pct") or 0)
    elif bias == "bearish":
        state = "游资席位净卖/反复上榜滞涨"
        inv = {"price": None, "basis": "若再次上榜且转为净买，游资逻辑修复"}
        nxt = "观察是否出现新的买方席位净买或机构介入"
    else:
        state = "龙虎榜信号中性"
        inv = {"price": None, "basis": "游资信号无明确方向"}
        nxt = "观察下一次上榜方向与席位质量"

    return {
        "engine": "hotmoney", "mode": "hotmoney_proxy", "mode_label": "hotmoney_proxy", "level": level,
        "bias": bias, "score": score, "confidence": int(conf),
        "lhb_count_60": len(recent_60), "lhb_count_20": len(recent_20),
        "last_date": latest["date"], "days_since": days_since,
        "net_buy_latest": latest["net_yi"], "net_ratio_pct": round(net_ratio, 1) if net_ratio is not None else None,
        "net_ratio_base": ratio_base, "amount_latest_yi": latest.get("amount_yi"),
        "net_buy_60": net_buy_60, "net_buy_20": net_buy_20,
        "inst": bool(inst), "north": bool(north_seat), "famous_seats": famous[:3],
        "seat_kinds": kinds, "follow_d5": follow_d5, "state": state,
        "reasons": reasons,
        "notes": ["hotmoney_proxy：东财龙虎榜 + 买方席位（近240日）；机构/北向/知名游资为席位名称归类",
                  "近60日上榜 %d 次，最近 %s（距今 %s 天），最近净买 %+.2f 亿" % (
                      len(recent_60), latest["date"], days_since, latest["net_yi"])],
        "invalidation": inv, "next_observation": nxt,
        "records": recs[:6], "seats": seat_info[:8],
    }
