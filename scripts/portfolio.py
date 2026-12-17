#!/usr/bin/env python3
"""事件风险（解禁）与组合层工具（研究用）。

events: 东财限售解禁日历，输出未来 90 天内解禁批次与占流通股比例估算（需 quote 的流通市值/价格）。
portfolio: 多标的相关性/波动/回撤/行业集中度汇总，供筛选汇总与组合层检查。
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

import datasource as ds


def lockup_events(code, quote=None, as_of=None):
    """返回 {'next': {...} or None, 'upcoming': [...], 'available': bool}。"""
    try:
        rows = ds.get_lockups(code)
    except ds.DataError as e:
        return {"available": False, "reason": str(e)[:80], "upcoming": [], "next": None}
    if not rows:
        return {"available": True, "upcoming": [], "next": None, "note": "无待解禁记录"}
    try:
        base = as_of or datetime.now().strftime("%Y-%m-%d")
        d0 = datetime.strptime(base[:10], "%Y-%m-%d")
        end = d0 + timedelta(days=90)
        q = quote or ds.get_quote([code]).get(code, {})
        nmc, px = q.get("nmc_yi"), q.get("price") or q.get("preclose")
        float_shares = (nmc * 1e8 / px) if (nmc and px) else None
        up = []
        for r in rows:
            try:
                dt = datetime.strptime(r["date"], "%Y-%m-%d")
            except Exception:  # noqa: BLE001
                continue
            if dt < d0 or dt > end:
                continue
            sh = (r.get("shares_wan") or 0.0) * 1e4
            ratio = round(sh / float_shares * 100.0, 2) if float_shares else None
            up.append({"date": r["date"], "shares_wan": r.get("shares_wan"),
                       "ratio_pct": ratio, "ftype": r.get("ftype", ""),
                       "days_to": (dt - d0).days})
        up.sort(key=lambda x: x["date"])
        return {"available": True, "upcoming": up[:5], "next": up[0] if up else None,
                "note": "未来90天限售解禁；比例按当前流通股本估算" if up else "未来90天无解禁记录"}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": str(e)[:80], "upcoming": [], "next": None}


def portfolio_check(codes, out_dir=None, verbose=True):
    """等权组合的 60 日相关性与波动/回撤（研究性风险提示，不构成配置建议）。"""
    data = {}
    for c in codes:
        info = ds.resolve(c)
        code = info["code"]
        try:
            bars = ds.get_kline(code, "day", 120)["bars"]
        except ds.DataError:
            continue
        if len(bars) >= 61:
            data[code] = {b["date"]: b["close"] for b in bars}
    codes_ok = list(data.keys())
    if len(codes_ok) < 2:
        return {"available": False, "reason": "有效标的不足2只", "codes": codes_ok}
    dates = sorted(set.intersection(*[set(m.keys()) for m in data.values()]))[-61:]
    rets = {}
    for c, m in data.items():
        r = []
        for a, b in zip(dates[:-1], dates[1:]):
            r.append(m[b] / m[a] - 1.0)
        rets[c] = r
    # 相关性
    pairs = []
    for i, a in enumerate(codes_ok):
        for b in codes_ok[i + 1:]:
            x, y = rets[a], rets[b]
            n = len(x)
            mx, my = sum(x) / n, sum(y) / n
            cov = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
            vx = math.sqrt(sum((xi - mx) ** 2 for xi in x))
            vy = math.sqrt(sum((yi - my) ** 2 for yi in y))
            corr = cov / (vx * vy) if vx > 0 and vy > 0 else None
            pairs.append({"a": a, "b": b, "corr": round(corr, 2) if corr is not None else None})
    valid = [p["corr"] for p in pairs if p["corr"] is not None]
    # 等权组合
    eq = [sum(rets[c][i] for c in codes_ok) / len(codes_ok) for i in range(len(dates) - 1)]
    n = len(eq)
    vol20 = None
    if n >= 20:
        seg = eq[-20:]
        mu = sum(seg) / len(seg)
        vol20 = round(math.sqrt(sum((x - mu) ** 2 for x in seg) / (len(seg) - 1)) * math.sqrt(252) * 100, 1)
    nav = 1.0
    peak = 1.0
    mdd = 0.0
    for x in eq:
        nav *= (1 + x)
        peak = max(peak, nav)
        mdd = min(mdd, nav / peak - 1.0)
    out = {"available": True, "codes": codes_ok, "n_days": len(dates) - 1,
           "avg_corr": round(sum(valid) / len(valid), 2) if valid else None,
           "max_corr": max(pairs, key=lambda p: p["corr"] or -2) if pairs else None,
           "pairs": sorted(pairs, key=lambda p: -(p["corr"] or -2))[:6],
           "eq_vol20_ann_pct": vol20, "eq_max_drawdown_pct": round(mdd * 100, 1)}
    return out
