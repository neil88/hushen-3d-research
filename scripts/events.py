#!/usr/bin/env python3
"""事件风险：限售解禁日历（东财，研究参考，不构成投资建议）。"""
from __future__ import annotations

from datetime import datetime, timedelta

import datasource as ds


def lockup_events(code, quote=None, as_of=None):
    """返回 {'available': bool, 'upcoming': [...], 'next': {...} or None, 'note': str}。"""
    try:
        rows = ds.get_lockups(code)
    except ds.DataError as e:
        return {"available": False, "reason": str(e)[:80], "upcoming": [], "next": None}
    if not rows:
        return {"available": True, "upcoming": [], "next": None, "note": "无解禁记录"}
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
                       "ratio_pct": ratio, "ftype": r.get("ftype", ""), "days_to": (dt - d0).days})
        up.sort(key=lambda x: x["date"])
        return {"available": True, "upcoming": up[:5], "next": up[0] if up else None,
                "note": "未来90天限售解禁；比例按当前流通股本估算" if up else "未来90天无解禁记录"}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": str(e)[:80], "upcoming": [], "next": None}
