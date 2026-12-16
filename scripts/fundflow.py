#!/usr/bin/env python3
"""资金流引擎（纯标准库）。

主源：新浪个股资金流历史（A股：沪深 + 北交所新代码），字段为按单笔金额分档的推断口径
      （netamount 主力净额、ratioamount 净流入率、r0_net 超大单净额、cate_na 行业净额）。
降级：港股或数据缺失/陈旧 → 量价资金代理（MFI / CMF / OBV 斜率 / 量比）。
"""
from __future__ import annotations

from datetime import date

import datasource as ds
import indicators as ind


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else 0.0


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def _proxy_volume_price(bars, level, reason):
    closes = [b["close"] for b in bars]
    mfi = ind.mfi(bars, 14)
    cmf = ind.cmf(bars, 20)
    obv = ind.obv(bars)
    vr = ind.vol_ratio(bars, 5)
    m = mfi[-1]
    c = cmf[-1]
    score = 0.0
    if m is not None:
        score += 15 if m >= 55 else (-15 if m <= 45 else 0)
    if c is not None:
        score += _clip(c * 200, -20, 20)
    if len(obv) > 21:
        denom = 20 * (_avg([b["volume"] for b in bars[-20:]]) or 1.0)
        slope = (obv[-1] - obv[-21]) / denom
        score += _clip(slope * 12, -15, 15)
    if vr is not None:
        chg = bars[-1]["close"] - bars[-2]["close"]
        if vr >= 1.3:
            score += 5 if chg > 0 else -5
    score = int(round(_clip(score, -100, 100)))
    bias = "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")
    return {
        "engine": "fundflow", "mode": "volume_price_proxy", "level": level, "degraded": True,
        "bias": bias, "score": score, "confidence": 55,
        "netamount_latest": None, "net5": None, "net10": None, "r0_5": None,
        "pos_days_10": None, "consec_days": None, "ratio_latest": None, "flows": [],
        "indicators": {"mfi14": round(m, 1) if m is not None else None,
                       "cmf20": round(c, 4) if c is not None else None,
                       "vol_ratio5": round(vr, 2) if vr is not None else None,
                       "obv_slope20": round(slope, 2) if len(obv) > 21 else None},
        "notes": ["资金流降级：%s；改用 MFI/CMF/OBV 量价代理" % reason,
                  "量价代理不含真实资金分档数据，置信度上限较低"],
        "next_observation": "跟踪 MFI 是否站上50、CMF 是否转正，以及量能能否随价格回升放大",
        "invalidation": {"price": None, "basis": "量价代理无明确价位失效点，参考结构引擎失效位"},
        "chart": {"series": [{"date": b["date"], "mfi": (round(mfi[i], 1) if mfi[i] is not None else None),
                              "cmf": (round(cmf[i], 4) if cmf[i] is not None else None)}
                             for i, b in enumerate(bars[-60:])]},
    }


def analyze(bars, code, market, level="day", flows=None):
    """flows: 可选的历史资金流切片（供回测校准使用），None 时抓取最新30日。"""
    if len(bars) < 30:
        return {"engine": "fundflow", "mode": "insufficient_data", "level": level, "bias": "neutral",
                "score": 0, "confidence": 0, "degraded": True, "flows": [],
                "notes": ["K线不足30根"], "invalidation": None, "chart": {}}
    if market == "hk" and flows is None:
        return _proxy_volume_price(bars, level, "港股无逐股资金流数据")
    try:
        ff = flows if flows is not None else ds.get_fundflow(code, 30)
    except ds.DataError as e:
        return _proxy_volume_price(bars, level, "资金流抓取失败（%s）" % str(e)[:40])
    if not ff:
        return _proxy_volume_price(bars, level, "资金流无数据")

    # 时效校验：资金流最新日期不能落后最后一根K线超过 5 个自然日
    try:
        d_ff = date.fromisoformat(ff[-1]["date"][:10])
        d_bar = date.fromisoformat(bars[-1]["date"][:10])
        if (d_bar - d_ff).days > 5:
            return _proxy_volume_price(bars, level, "资金流数据陈旧（最新%s，K线截至%s）" % (ff[-1]["date"], bars[-1]["date"]))
    except Exception:  # noqa: BLE001
        pass

    last10 = ff[-10:]
    valid = [x for x in last10 if x["netamount"] is not None]
    net5 = sum(x["netamount"] for x in ff[-5:] if x["netamount"] is not None)
    net10 = sum(x["netamount"] for x in last10 if x["netamount"] is not None)
    r0_5 = sum(x["r0_net"] for x in ff[-5:] if x["r0_net"] is not None)
    pos_days = sum(1 for x in valid if x["netamount"] > 0)
    consec = 0
    for x in reversed(ff):
        n = x["netamount"]
        if n is None:
            break
        if n > 0 and (consec >= 0):
            consec += 1
        elif n < 0 and (consec <= 0):
            consec -= 1
        else:
            break
    latest = ff[-1]
    ratio_latest = latest.get("ratioamount")
    cum_ratio5 = sum(x["ratioamount"] for x in ff[-5:] if x["ratioamount"] is not None)

    score = 0.0
    if latest["netamount"] is not None:
        score += 10 if latest["netamount"] > 0 else -10
    if valid:
        score += (pos_days - len(valid) / 2.0) * 6.0
    score += _clip(consec * 4.0, -12, 12)
    score += _clip(cum_ratio5 * 3.0, -20, 20)
    if r0_5:
        score += 6 if r0_5 > 0 else -6
    # 连续净流入但价格不涨：提示吸收
    score = int(round(_clip(score, -100, 100)))
    bias = "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")
    conf = 55 + (10 if len(valid) >= 8 else 0) + (8 if abs(score) >= 40 else 0)
    conf = min(82, conf)

    flows = [{"date": x["date"], "net": round((x["netamount"] or 0) / 1e8, 2),
              "ratio": round(x["ratioamount"], 2) if x["ratioamount"] is not None else None,
              "r0": round((x["r0_net"] or 0) / 1e8, 2)} for x in ff[-12:]]
    notes = [
        "口径=sina_fundflow：主力净额/净流入率为按单笔金额分档的推断值（超大单+大单），非真实席位数据",
        "近5日主力净额 %+.2f 亿，近10日 %+.2f 亿；10日净流入天数 %d/%d；连续净流入(出) %d 日" % (
            net5 / 1e8, net10 / 1e8, pos_days, len(valid), consec),
        "最新交易日 %s：主力净流入 %+.2f 亿，净流入率 %s%%，超大单净额 %+.2f 亿" % (
            latest["date"], (latest["netamount"] or 0) / 1e8,
            ("%.2f" % ratio_latest) if ratio_latest is not None else "n/a", (latest["r0_net"] or 0) / 1e8),
    ]
    if latest.get("cate_na") is not None:
        notes.append("个股接口给出的行业净额（新浪口径）%+.2f 亿" % (latest["cate_na"] / 1e8))

    inval = {"price": None, "basis": "资金流转弱条件：连续3日主力净流出或5日累计净额转负"}
    if bias == "bullish":
        nxt = "观察主力净流入能否延续（连续3日净流出则资金逻辑转弱）"
    elif bias == "bearish":
        nxt = "观察主力净流出是否收敛，出现连续2日以上净流入才谈修复"
    else:
        nxt = "资金面中性，等待连续净流入或净流出方向确认"

    return {
        "engine": "fundflow", "mode": "sina_fundflow", "level": level, "degraded": False,
        "bias": bias, "score": score, "confidence": int(conf),
        "netamount_latest": round((latest["netamount"] or 0) / 1e8, 3),
        "net5": round(net5 / 1e8, 3), "net10": round(net10 / 1e8, 3), "r0_5": round(r0_5 / 1e8, 3),
        "pos_days_10": pos_days, "consec_days": consec,
        "ratio_latest": round(ratio_latest, 2) if ratio_latest is not None else None,
        "flows": flows, "data_date": latest["date"],
        "notes": notes, "next_observation": nxt, "invalidation": inval,
        "chart": {"flows": flows},
    }


def aggregate_flows(flow_lists, level="industry", label="", member_count=0):
    """把多只成分股的资金流按日加总，作为板块资金流代理。"""
    agg = {}
    for fl in flow_lists:
        for x in fl:
            d = x.get("date")
            if not d:
                continue
            a = agg.setdefault(d, {"net": 0.0, "r0": 0.0})
            if x.get("netamount") is not None:
                a["net"] += x["netamount"]
            if x.get("r0_net") is not None:
                a["r0"] += x["r0_net"]
    dates = sorted(agg)
    if len(dates) < 3:
        return None
    flows = [{"date": d, "netamount": agg[d]["net"], "r0_net": agg[d]["r0"], "ratioamount": None}
             for d in dates]
    last10 = flows[-10:]
    net5 = sum(x["netamount"] for x in flows[-5:])
    net10 = sum(x["netamount"] for x in last10)
    pos_days = sum(1 for x in last10 if x["netamount"] > 0)
    consec = 0
    for x in reversed(flows):
        if x["netamount"] > 0 and consec >= 0:
            consec += 1
        elif x["netamount"] < 0 and consec <= 0:
            consec -= 1
        else:
            break
    score = 0.0
    score += 10 if flows[-1]["netamount"] > 0 else -10
    score += (pos_days - len(last10) / 2.0) * 6.0
    score += _clip(consec * 4.0, -12, 12)
    if net5 > 0:
        score += 10
    else:
        score -= 10
    score = int(round(_clip(score, -100, 100)))
    bias = "bullish" if score >= 20 else ("bearish" if score <= -20 else "neutral")
    out_flows = [{"date": x["date"], "net": round(x["netamount"] / 1e8, 2)} for x in flows[-12:]]
    return {
        "engine": "fundflow", "mode": "sina_fundflow_aggregate", "level": level, "degraded": False,
        "label": label, "members_count": member_count,
        "bias": bias, "score": score, "confidence": 58 if member_count >= 5 else 50,
        "netamount_latest": round(flows[-1]["netamount"] / 1e8, 3), "net5": round(net5 / 1e8, 3),
        "net10": round(net10 / 1e8, 3), "pos_days_10": pos_days, "consec_days": consec,
        "flows": out_flows, "data_date": flows[-1]["date"],
        "notes": ["板块资金流=%d只成分股主力净额加总（新浪分档口径，代理值）" % member_count,
                  "近5日合计 %+.2f 亿，近10日 %+.2f 亿，10日净流入天数 %d/%d" % (
                      net5 / 1e8, net10 / 1e8, pos_days, len(last10))],
        "next_observation": "观察板块资金合计能否连续3日为正，以及龙头是否同步吸金",
        "invalidation": {"price": None, "basis": "板块资金连续3日合计净流出则资金逻辑转弱"},
        "chart": {"flows": out_flows},
    }
