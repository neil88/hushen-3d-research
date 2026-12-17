#!/usr/bin/env python3
"""报告公共格式化工具。"""
from __future__ import annotations

import html as _html

BIAS_CN = {"bullish": "偏多", "bearish": "偏空", "neutral": "中性", "na": "缺失"}
BIAS_COLOR = {"bullish": "up", "bearish": "down", "neutral": "flat", "na": "na"}
THEORY_CN = {"chan": "缠论结构", "dow": "道氏趋势", "wave": "波浪结构", "wyckoff": "威科夫量价",
              "sr": "支撑压力", "chips": "筹码分布", "fundflow": "资金流", "hotmoney": "游资龙虎榜"}
LAYER_CN = {"index": "① 指数", "industry": "② 行业", "leader": "③ 龙头", "target": "④ 标的"}
LAYER_FULL = {"index": "指数层", "industry": "行业层", "leader": "龙头层", "target": "标的层"}

STATE_CN = {
    "above_center": "中枢上方运行", "below_center": "中枢下方运行", "center_oscillation": "中枢震荡",
    "center_breakout_hold": "中枢突破后守住（三买候选）", "breakdown_hold": "跌破中枢后反抽受制（三卖候选）",
    "reversal_attempt": "底部反转尝试", "top_attempt": "顶部转弱尝试", "unclear": "结构不明",
    "trend_up_uncentered": "无中枢上行段", "trend_down_uncentered": "无中枢下行段",
}
SIGNAL_CN = {
    "third_buy_candidate": "三买候选", "third_sell_candidate": "三卖候选",
    "first_buy_candidate": "一买候选", "first_sell_candidate": "一卖候选",
    "second_buy_candidate": "二买候选", "second_sell_candidate": "二卖候选",
    "breakout_watch": "中枢上方运行（待回抽确认）", "breakdown_watch": "中枢下方运行（待反抽确认）",
    "none": "无明确买卖点候选",
}
PHASE_CN = {
    "accumulation_A": "吸筹A（止跌）", "accumulation_B": "吸筹B（筑底）", "accumulation_C_spring": "吸筹C（Spring）",
    "accumulation_D": "吸筹D（突破上行）", "markup": "上涨延续", "breakout_weak": "突破待确认",
    "distribution_A": "派发A（滞涨）", "distribution_B": "派发B（筑顶）", "distribution_C_utad": "派发C（UTAD）",
    "distribution_D": "派发D（破位下行）", "markdown": "下跌延续", "range_unclear": "箱体震荡（不明）",
    "unclear": "不明",
}


def esc(s) -> str:
    return _html.escape(str(s if s is not None else ""))


def num(v, nd=2, dash="—"):
    if v is None:
        return dash
    try:
        return ("%." + str(nd) + "f") % float(v)
    except Exception:  # noqa: BLE001
        return dash


def signed(v, nd=2, suffix="", dash="—"):
    if v is None:
        return dash
    try:
        return ("%+." + str(nd) + "f") % float(v) + suffix
    except Exception:  # noqa: BLE001
        return dash


def yi(v, nd=2):
    """元 → 亿元字符串"""
    if v is None:
        return "—"
    try:
        return "%+.2f 亿" % (float(v) / 1e8)
    except Exception:  # noqa: BLE001
        return "—"


def state_cn(s):
    return STATE_CN.get(s, s or "—")


def signal_cn(s):
    return SIGNAL_CN.get(s, s or "—")


def phase_cn(p):
    return PHASE_CN.get(p, p or "—")


def bias_cn(b):
    return BIAS_CN.get(b, b or "—")


def chan_line(c, prefix="缠论"):
    """一行式缠论摘要（Markdown 用）"""
    if not c:
        return "- %s：数据缺失" % prefix
    lc = c.get("last_center")
    parts = [
        "%s（%s，评分 %+d，置信 %d）" % (prefix, state_cn(c.get("state")), c.get("score", 0), c.get("confidence", 0)),
        "主信号：%s" % signal_cn(c.get("primary_signal")),
    ]
    if lc:
        parts.append("最近中枢 zd=%.2f / zg=%.2f（%s ~ %s，%d笔%s）" % (
            lc["zd"], lc["zg"], lc["start_date"], lc["end_date"], lc["strokes"], "·延伸" if lc.get("extended") else ""))
    dv = c.get("divergence")
    if dv:
        parts.append("背驰：%s%s（力度比 %.2f，比较 %s→%s 与 %s→%s）" % (
            "底" if dv["type"] == "bottom" else "顶", "线段" if dv["level"] == "segment" else "笔",
            dv["force_ratio"], dv["move_a"]["start_date"], dv["move_a"]["end_date"],
            dv["move_b"]["start_date"], dv["move_b"]["end_date"]))
    if c.get("invalidation") and c["invalidation"].get("price") is not None:
        parts.append("失效位 %.2f（%s）" % (c["invalidation"]["price"], c["invalidation"].get("basis", "")))
    return "- " + "；".join(parts)
