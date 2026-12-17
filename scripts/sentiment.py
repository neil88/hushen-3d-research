#!/usr/bin/env python3
"""市场/龙头情绪引擎（背景层，不进入个股综合分）。

数据：东财涨停池/炸板池/跌停池最新快照（盘中或收盘后；接口按最新交易日返回）。
指标：涨停数、跌停数、炸板数、炸板率、最高连板、连板梯队、涨停板块分布、封单额。
阶段：冰点 / 修复 / 发酵 / 高潮 / 退潮 / 分歧（经验阈值规则）。
用途：报告「背景参考 · 情绪周期」与短线风险提示；不改变加权综合分与评级。
"""
from __future__ import annotations

import datasource as ds

STAGES = ("冰点", "修复", "发酵", "高潮", "退潮", "分歧")


def analyze(raw=None, target_code=None):
    if raw is None:
        try:
            raw = ds.get_sentiment_raw()
        except Exception:  # noqa: BLE001
            return {"available": False, "reason": "情绪数据获取失败"}
    zt_d, zb_d, dt_d = raw.get("zt") or {}, raw.get("zb") or {}, raw.get("dt") or {}
    zt_pool = zt_d.get("pool") or []
    zb_pool = zb_d.get("pool") or []
    dt_pool = dt_d.get("pool") or []
    zt = zt_d.get("tc") if zt_d.get("tc") is not None else len(zt_pool)
    zb = zb_d.get("tc") if zb_d.get("tc") is not None else len(zb_pool)
    dt = dt_d.get("tc") if dt_d.get("tc") is not None else len(dt_pool)
    if not zt and not zb and not dt:
        return {"available": False, "reason": "涨停池无数据"}

    zb_rate = (zb / float(zt + zb) * 100.0) if (zt + zb) > 0 else 0.0
    lbc = [x["lbc"] for x in zt_pool if x.get("lbc")]
    max_lb = max(lbc) if lbc else 0
    lb_dist = {}
    for n in lbc:
        lb_dist[n] = lb_dist.get(n, 0) + 1
    lianban_n = sum(1 for n in lbc if n >= 2)
    zt_amount = sum((x.get("amount_yi") or 0) for x in zt_pool)
    dt_amount = sum((x.get("amount_yi") or 0) for x in dt_pool)
    # 板块热度（涨停家数）
    sec = {}
    for x in zt_pool:
        k = x.get("hybk") or "未分类"
        sec[k] = sec.get(k, 0) + 1
    hot_sectors = sorted(sec.items(), key=lambda kv: -kv[1])[:5]

    # 阶段判定（经验规则）
    if (zb_rate >= 35 and zt < 45) or dt >= max(30, zt) or (zt <= 35 and max_lb <= 3 and zb_rate >= 30):
        stage = "退潮"
        desc = "涨停家数收缩、炸板率偏高或跌停增多，短线资金退潮"
        sent_bias = "bearish"
    elif zt <= 30 and max_lb <= 3:
        stage = "冰点"
        desc = "涨停家数处于低位、连板高度受抑，情绪冰点（后续留意修复机会）"
        sent_bias = "bearish"
    elif zt >= 90 and max_lb >= 6:
        stage = "高潮"
        desc = "涨停家数多且连板高度高，情绪高潮（分歧与获利了结压力同步累积）"
        sent_bias = "bullish"
    elif zt >= 50 and zb_rate <= 30 and max_lb >= 4:
        stage = "发酵"
        desc = "涨停家数扩张、炸板率可控，赚钱效应发酵"
        sent_bias = "bullish"
    elif zt >= 30 and zb_rate <= 38:
        stage = "修复"
        desc = "涨停家数回升、炸板率下降，情绪从冰点修复"
        sent_bias = "bullish"
    else:
        stage = "分歧"
        desc = "涨停与炸板并存，情绪分歧"
        sent_bias = "neutral"

    # 目标是否在涨停/炸板/跌停池
    tgt = None
    if target_code:
        c6 = target_code[2:] if len(target_code) > 6 else target_code
        for x in zt_pool:
            if x.get("code") == c6:
                tgt = {"status": "涨停", "lbc": x.get("lbc"), "hybk": x.get("hybk"),
                       "fund_yi": x.get("fund_yi"), "zbc": x.get("zbc")}
                break
        if tgt is None:
            for x in zb_pool:
                if x.get("code") == c6:
                    tgt = {"status": "炸板", "zbc": x.get("zbc"), "hybk": x.get("hybk")}
                    break
        if tgt is None:
            for x in dt_pool:
                if x.get("code") == c6:
                    tgt = {"status": "跌停", "hybk": x.get("hybk")}
                    break
        if tgt is not None:
            tgt["in_pool"] = True
        else:
            tgt = {"status": "未上榜（非涨停/炸板/跌停）", "in_pool": False}

    return {
        "available": True, "date": raw.get("date"), "intraday": raw.get("intraday"),
        "zt": int(zt), "dt": int(dt), "zb": int(zb), "zb_rate": round(zb_rate, 1),
        "max_lianban": int(max_lb), "lianban_count": int(lianban_n), "lb_dist": lb_dist,
        "zt_amount_yi": round(zt_amount, 1), "dt_amount_yi": round(dt_amount, 1),
        "hot_sectors": [{"name": k, "count": v} for k, v in hot_sectors],
        "stage": stage, "stage_desc": desc, "sentiment_bias": sent_bias,
        "target": tgt,
        "notes": ["情绪为最新交易日%s快照（东财涨停/炸板/跌停池）；接口按最新交易日返回，非历史可回溯" % (
            "盘中" if raw.get("intraday") else "收盘"),
                  "阶段划分为经验阈值规则，仅作背景参考，不进入加权综合分与评级"],
    }
