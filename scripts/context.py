#!/usr/bin/env python3
"""上下文层：指数 → 行业 → 龙头 → 标的 的自动定位与数据准备。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import chan
import chips
import datasource as ds
import dow
import events
import fundflow
import hotmoney
import risk
import sentiment
import sr
import wave
import weights
import wyckoff


def _full(code6: str) -> str:
    if code6[0] == "6":
        return "sh" + code6
    if code6[0] in "03":
        return "sz" + code6
    return "bj" + code6


def _ret(closes, n):
    if closes and len(closes) > n and closes[-n - 1]:
        return (closes[-1] / closes[-n - 1] - 1.0) * 100.0
    return None


_KLINE_META = {}


def _load_bars(code):
    out = {}
    src = {}
    for per, cnt in (("day", 320), ("week", 160), ("30m", 320)):
        try:
            k = ds.get_kline(code, per, cnt)
            out[per] = k["bars"]
            src[per] = "%s（%d根，%s ~ %s）" % (k["source"], len(k["bars"]), k["bars"][0]["date"], k["bars"][-1]["date"])
        except ds.DataError as e:
            out[per] = None
            out[per + "_err"] = str(e)
    _KLINE_META[code] = src
    return out


def _eval_layer(code, name, bars, market, quote=None, allow_chips=True, allow_hotmoney=True):
    """对单个标的/指数跑九引擎。bars: {'day','week','30m'}"""
    layer = {"code": code, "name": name, "status": "ok", "engines": {}, "degraded": []}
    day = bars.get("day")
    if not day or len(day) < 60:
        layer["status"] = "insufficient_data"
        layer["error"] = "日线数据不足60根"
        return layer
    layer["engines"]["chan"] = chan.analyze(day, "day")
    if bars.get("week") and len(bars["week"]) >= 60:
        layer["engines"]["chan_week"] = chan.analyze(bars["week"], "week")
    if bars.get("30m"):
        layer["engines"]["chan_30m"] = chan.analyze(bars["30m"], "30m")
    else:
        layer["degraded"].append("无30分钟数据（%s），触发级别降级为仅日线" % bars.get("30m_err", "缺失"))
    layer["engines"]["dow"] = dow.analyze(day, "day", week_bars=bars.get("week"))
    layer["engines"]["wave"] = wave.analyze(day, "day")
    layer["engines"]["wyckoff"] = wyckoff.analyze(day, "day")
    layer["engines"]["sr"] = sr.analyze(day, "day")
    if allow_chips:
        tv = ds.get_turnover(code, day, quote)
        if tv:
            layer["engines"]["chips"] = chips.analyze(day, tv["turnover"], tv["source"], "day")
        else:
            layer["engines"]["chips"] = None
            layer["degraded"].append("换手率不可得，筹码分布引擎缺失")
    layer["engines"]["fundflow"] = fundflow.analyze(day, code, market, "day")
    if allow_hotmoney:
        try:
            recs = ds.get_lhb(code)
            try:
                seats = ds.get_lhb_seats(code)
            except ds.DataError:
                seats = []
            layer["engines"]["hotmoney"] = hotmoney.analyze(code, recs, day, seats, "day")
        except ds.DataError as e:
            layer["engines"]["hotmoney"] = None
            layer["degraded"].append("龙虎榜数据不可得（%s），游资引擎缺失" % str(e)[:40])
    layer["last_date"] = day[-1]["date"]
    layer["last_close"] = day[-1]["close"]
    return layer


def _proxy_bars(members, top_n=10, count=200):
    """用行业前 top_n 只（按流通市值/成交额排序后的 members）等权收益合成行业代理指数。"""
    picks = members[:top_n]
    codes = [_full(m["code"]) for m in picks]

    def fetch(c):
        try:
            return ds.get_kline(c, "day", 320)["bars"]
        except ds.DataError:
            return []
    with ThreadPoolExecutor(max_workers=6) as ex:
        series = list(ex.map(fetch, codes))
    series = [s for s in series if len(s) >= 60]
    if len(series) < 2:
        return None, 0
    maps = [{b["date"]: b for b in s} for s in series]
    all_dates = sorted(set().union(*[set(m.keys()) for m in maps]))
    last_close = [None] * len(maps)
    idx = 1000.0
    out = []
    for d in all_dates:
        rc, rh, rl, vol, n = [], [], [], 0.0, 0
        for i, m in enumerate(maps):
            b = m.get(d)
            if not b:
                continue
            if last_close[i]:
                rc.append(b["close"] / last_close[i] - 1.0)
                rh.append(b["high"] / last_close[i] - 1.0)
                rl.append(b["low"] / last_close[i] - 1.0)
                vol += b["volume"]
                n += 1
            last_close[i] = b["close"]
        if n >= max(2, int(0.5 * len(maps))):
            o = idx
            c = o * (1.0 + sum(rc) / len(rc))
            h = o * (1.0 + sum(rh) / len(rh))
            l = o * (1.0 + sum(rl) / len(rl))
            h = max(h, o, c)
            l = min(l, o, c)
            out.append({"date": d, "open": o, "high": h, "low": l, "close": c, "volume": vol})
            idx = c
    return (out[-count:] if len(out) >= 60 else None)


def _aggregate_industry_flows(members, top_n=10):
    picks = members[:top_n]

    def fetch(m):
        try:
            return ds.get_fundflow(_full(m["code"]), 30)
        except ds.DataError:
            return None
    with ThreadPoolExecutor(max_workers=6) as ex:
        res = list(ex.map(fetch, picks))
    lists = [r for r in res if r]
    if not lists:
        return None
    return fundflow.aggregate_flows(lists, "industry", "行业资金合计（前%d只）" % len(lists), len(lists))


def build_context(text: str, verbose: bool = True) -> dict:
    def log(msg):
        if verbose:
            print("[context] " + msg)

    info = ds.resolve(text)
    code, market, is_index = info["code"], info["market"], info["is_index"]
    quote = {}
    try:
        quote = ds.get_quote([code]).get(code, {})
    except ds.DataError:
        pass
    name = quote.get("name") or info.get("name") or ds.get_name(code) or code
    bench_code = code if is_index else info["benchmark"]
    bench_name = ds.BENCH_NAMES.get(bench_code) or ds.get_name(bench_code) or bench_code

    ctx = {"input": text, "code": code, "name": name, "market": market, "is_index": is_index,
           "digits": info["digits"], "quote": quote, "benchmark": {"code": bench_code, "name": bench_name},
           "notes": [], "layers": {}, "industry": None}

    # ---------- ① 指数层
    log("分析指数层 %s %s" % (bench_code, bench_name))
    idx_bars = _load_bars(bench_code)
    idx_layer = _eval_layer(bench_code, bench_name, idx_bars, bench_code[:2],
                            allow_chips=False, allow_hotmoney=False)
    idx_layer["role"] = "benchmark"
    ctx["layers"]["index"] = idx_layer
    ctx["regime"] = weights.regime_from_bars(idx_bars.get("day"))
    ctx["regime_cn"] = weights.REGIME_CN.get(ctx["regime"], ctx["regime"])

    if is_index:
        ctx["notes"].append("输入为指数本身：只做指数层（三引擎）分析，不展开行业/龙头/标的层")
        ctx["last_date"] = idx_bars["day"][-1]["date"] if idx_bars.get("day") else None
        ctx["as_of"] = "数据截至 %s（指数无复权；抓取时间 %s）" % (ctx.get("last_date", "-"), ds.latest_quote_or_none())
        ctx["kline_meta"] = {bench_code: _KLINE_META.get(bench_code, {})}
        ctx["risk"] = {"flags": [], "max_level": None, "limit_pct": 0.0,
                       "cost_round_trip_pct": risk.COST_ROUND_TRIP_PCT}
        try:
            ctx["sentiment"] = sentiment.analyze()
        except Exception as e:  # noqa: BLE001
            ctx["sentiment"] = {"available": False, "reason": str(e)[:80]}
        ctx["events"] = {"available": False, "reason": "指数无解禁数据", "upcoming": [], "next": None}
        return ctx

    # ---------- ② 行业层 + ③ 龙头层
    industry_meta = {"status": "degraded", "reason": "", "name": None, "source": None,
                     "members_count": 0, "leader": None, "leaders": [], "rs_20": None, "rs_60": None,
                     "breadth": {}, "filtered_st_suspended": 0}
    if market in ("sh", "sz"):
        log("定位行业")
        ind_info = None
        try:
            ind_info = ds.get_industry_info(info["digits"], market)
        except ds.DataError:
            ind_info = None
        if ind_info and ind_info.get("members"):
            members = ind_info["members"]
            use_nmc = any((m.get("nmc_yi") or 0) > 0 for m in members)
            members_sorted = sorted(members, key=lambda m: (-(m.get("nmc_yi") or 0) if use_nmc else -m["amount"]))
            # 行业宽度与集中度（采用全部成分的快照涨跌，避免只看前 10 只的合成偏差）
            pcts = [m["pct"] for m in members if isinstance(m.get("pct"), (int, float))]
            breadth = {}
            if pcts:
                sp = sorted(pcts)
                breadth = {
                    "n": len(pcts),
                    "up": sum(1 for p in pcts if p > 0),
                    "down": sum(1 for p in pcts if p < 0),
                    "up_pct": round(sum(1 for p in pcts if p > 0) / float(len(pcts)) * 100.0, 1),
                    "median_pct": round(sp[len(sp) // 2], 2),
                }
            amt_total = sum((m.get("amount") or 0) for m in members_sorted)
            top5_amt = sum((m.get("amount") or 0) for m in members_sorted[:5])
            if amt_total > 0:
                breadth["top5_amount_share"] = round(top5_amt / amt_total * 100.0, 1)
            # 剔除 ST/退市与无成交（停牌）成分后再选龙头与合成代理，防止失真
            def _clean(m):
                nm = (m.get("name") or "").upper()
                return (m.get("amount") or 0) > 0 and "ST" not in nm and "退" not in nm
            active = [m for m in members_sorted if _clean(m)]
            picks = active or members_sorted
            industry_meta["filtered_st_suspended"] = len(members_sorted) - len(picks)
            industry_meta["breadth"] = breadth
            leaders = picks[:3]
            leaders_codes = [{"code": _full(m["code"]), "code6": m["code"], "name": m["name"],
                              "nmc_yi": m.get("nmc_yi"), "amount": m.get("amount")} for m in leaders]
            industry_meta.update({"status": "ok", "name": ind_info["name"], "source": ind_info["source"],
                                  "members_count": len(members), "leaders": leaders_codes,
                                  "leader_basis": ind_info.get("leader_basis")})
            # 行业代理指数
            log("合成行业代理指数（前10只等权）")
            proxy_bars = _proxy_bars(picks, 10)
            ind_layer = {"role": "industry_proxy", "code": "PROXY:" + str(ind_info["node"]),
                         "name": ind_info["name"] + "（成分代理）", "status": "ok", "engines": {}, "degraded": []}
            if proxy_bars:
                ind_layer["engines"]["chan"] = chan.analyze(proxy_bars, "day")
                ind_layer["engines"]["dow"] = dow.analyze(proxy_bars, "day")
                ind_layer["engines"]["wave"] = wave.analyze(proxy_bars, "day")
                ind_layer["engines"]["wyckoff"] = wyckoff.analyze(proxy_bars, "day")
                ind_layer["engines"]["sr"] = sr.analyze(proxy_bars, "day")
                pcloses = [b["close"] for b in proxy_bars]
                industry_meta["rs_20"] = _ret(pcloses, 20)
                industry_meta["rs_60"] = _ret(pcloses, 60)
                # 相对基准的超额
                bcloses = [b["close"] for b in idx_bars["day"]]
                br20, br60 = _ret(bcloses, 20), _ret(bcloses, 60)
                if industry_meta["rs_20"] is not None and br20 is not None:
                    industry_meta["rs_20"] -= br20
                if industry_meta["rs_60"] is not None and br60 is not None:
                    industry_meta["rs_60"] -= br60
                ind_layer["last_date"] = proxy_bars[-1]["date"]
                ind_layer["last_close"] = proxy_bars[-1]["close"]
            else:
                ind_layer["status"] = "degraded"
                ind_layer["degraded"].append("行业成分K线不足，无法合成代理指数")
            log("汇总行业资金流（前10只成分股）")
            agg_flow = _aggregate_industry_flows(picks, 10)
            if agg_flow:
                ind_layer["engines"]["fundflow"] = agg_flow
            else:
                ind_layer["engines"]["fundflow"] = None
                ind_layer["degraded"].append("行业资金聚合失败（成分股资金流不可得）")
            ctx["layers"]["industry"] = ind_layer
            ctx["industry"] = industry_meta

            # 龙头层
            leader = leaders_codes[0]
            log("分析龙头层 %s %s" % (leader["code"], leader["name"]))
            if leader["code"] == code:
                leader_bars = _load_bars(code)  # 复用
            else:
                leader_bars = _load_bars(leader["code"])
            leader_layer = _eval_layer(leader["code"], leader["name"], leader_bars, leader["code"][:2])
            leader_layer["role"] = "leader"
            leader_layer["is_target"] = (leader["code"] == code)
            ctx["layers"]["leader"] = leader_layer
        else:
            industry_meta["reason"] = "新浪49行业与F10行业板块均未返回有效成分"
            ctx["industry"] = industry_meta
            ctx["notes"].append("行业层缺失：%s" % industry_meta["reason"])
    else:
        industry_meta["reason"] = "北交所/港股不在新浪行业分类覆盖内" if market == "bj" else "港股无新浪行业成分"
        ctx["industry"] = industry_meta
        ctx["notes"].append("行业层与龙头层降级：%s；共振合议时这两层记「缺失」不参与打分" % industry_meta["reason"])

    # ---------- ④ 标的层
    log("分析标的层 %s %s" % (code, name))
    if "leader" in ctx["layers"] and ctx["layers"]["leader"].get("is_target"):
        tgt_bars = None
    else:
        tgt_bars = _load_bars(code)
    if tgt_bars is not None:
        tgt_layer = _eval_layer(code, name, tgt_bars, market, quote=quote)
    else:
        tgt_layer = ctx["layers"]["leader"]
        tgt_layer = {**tgt_layer, "role": "target"}
    tgt_layer["role"] = "target"
    ctx["layers"]["target"] = tgt_layer
    ctx["notes"].extend(tgt_layer.get("degraded", []))
    # 标的相对强度（vs 基准）
    day = (tgt_bars or _load_bars(code))["day"]
    if day:
        tcloses = [b["close"] for b in day]
        bcloses = [b["close"] for b in idx_bars["day"]]
        ctx["rs_target"] = {"rs_20": None if _ret(tcloses, 20) is None or _ret(bcloses, 20) is None else _ret(tcloses, 20) - _ret(bcloses, 20),
                            "rs_60": None if _ret(tcloses, 60) is None or _ret(bcloses, 60) is None else _ret(tcloses, 60) - _ret(bcloses, 60)}
        ctx["last_date"] = day[-1]["date"]
    ctx["risk"] = risk.detect(code, name, day or [], idx_bars.get("day") or [], quote)
    ctx["risk_plan"] = risk.plan(day or [], tgt_layer.get("engines") or {},
                                 (day[-1]["close"] if day else None))
    try:
        ctx["sentiment"] = sentiment.analyze(target_code=code)
    except Exception as e:  # noqa: BLE001
        ctx["sentiment"] = {"available": False, "reason": str(e)[:80]}
    if market in ("sh", "sz", "bj"):
        ctx["events"] = events.lockup_events(code, quote, as_of=ctx.get("last_date"))
    else:
        ctx["events"] = {"available": False, "reason": "该市场无解禁数据", "upcoming": [], "next": None}
    ctx["as_of"] = "数据截至 %s（前复权；抓取时间 %s）" % (ctx.get("last_date", "-"), ds.latest_quote_or_none())
    used = [bench_code, code]
    if "leader" in ctx["layers"]:
        used.append(ctx["layers"]["leader"]["code"])
    ctx["kline_meta"] = {k: v for k, v in _KLINE_META.items() if k in used}
    return ctx
