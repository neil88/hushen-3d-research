#!/usr/bin/env python3
"""HTML 研究报告渲染（v1.5 三维九引擎；自包含，SVG 图表纯 Python 拼接，无外部依赖）。"""
from __future__ import annotations

import math
from datetime import datetime

import verdicts as vd
import weights
from report_common import (bias_cn, esc, num, phase_cn, signal_cn, signed, state_cn, THEORY_CN)

SHORT_SIG = {"third_buy_candidate": "三买", "third_sell_candidate": "三卖", "first_buy_candidate": "一买",
             "first_sell_candidate": "一卖", "second_buy_candidate": "二买", "second_sell_candidate": "二卖"}
ENGINE_ORDER = ("chan", "dow", "wave", "wyckoff", "sr", "chips", "fundflow", "hotmoney")
DIM_ORDER = weights.DIM_KEYS
DIM_ENGINES = dict(weights.DIMENSIONS)
DIM_NAMES = weights.DIM_NAMES

CSS = """
:root{--ink:#1b2734;--sub:#5b6b7c;--line:#e2e8f0;--bg:#f3f5f8;--card:#ffffff;--accent:#1f3a5f;
--up:#c0392b;--up-bg:#fbe9e7;--down:#1e8449;--down-bg:#e6f4ea;--flat:#5b6673;--flat-bg:#eef1f5;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.65}
.wrap{max-width:1140px;margin:0 auto;padding:24px 20px 48px}
.hero{display:flex;justify-content:space-between;gap:18px;align-items:flex-end;background:linear-gradient(135deg,#1f3a5f,#2c5282);color:#fff;border-radius:16px;padding:26px 28px}
.hero .kicker{font-size:12px;letter-spacing:.12em;opacity:.8}
.hero h1{margin:6px 0 6px;font-size:28px;font-weight:700}
.hero h1 span{font-size:15px;font-weight:500;opacity:.8;margin-left:8px}
.hero .meta{font-size:12.5px;opacity:.86}
.badge-box{text-align:right;min-width:230px}
.badge-label{font-size:12px;opacity:.8;margin-bottom:6px}
.badge{display:inline-block;padding:7px 16px;border-radius:999px;font-size:17px;font-weight:700;background:#fff;color:#1f3a5f}
.badge.up{color:#b3261e}.badge.down{color:#1e7a45}.badge.warn{color:#9a5b00}.badge.flat{color:#425466}
.stance{font-size:12.5px;opacity:.9;margin-top:8px}
.cards{display:grid;gap:14px;margin-top:16px}
.grid4{grid-template-columns:repeat(4,1fr)}.grid2{grid-template-columns:1.35fr 1fr}.grid3{grid-template-columns:repeat(3,1fr)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.card h2{font-size:15px;margin:0 0 12px;font-weight:700;color:var(--accent);letter-spacing:.02em}
.card h3{font-size:14px;margin:0 0 8px}
.kpi .k{font-size:12px;color:var(--sub)}.kpi .v{font-size:17px;font-weight:700;margin-top:4px}
.kpi .s{font-size:12px;color:var(--sub);margin-top:4px}
.chip{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.chip.up{background:var(--up-bg);color:var(--up)}.chip.down{background:var(--down-bg);color:var(--down)}
.chip.flat{background:var(--flat-bg);color:var(--flat)}.chip.na{background:#f1f3f5;color:#9aa3ad}
.chip.gray{background:#eef1f5;color:#44546a}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{border-bottom:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
th{font-size:12px;color:var(--sub);font-weight:600;background:#f8fafc}
tr:last-child td{border-bottom:none}
ul.clean{margin:0;padding-left:18px}ul.clean li{margin:3px 0}
.small{font-size:12px;color:var(--sub)}
.sec{margin-top:16px}
.chart-wrap{overflow-x:auto}
svg{display:block;max-width:100%;height:auto}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:12px;color:var(--sub);margin:6px 0 2px}
.legend i{display:inline-block;width:14px;height:8px;border-radius:2px;margin-right:5px;vertical-align:middle}
.layer-card{background:#fbfcfd;border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.layer-head{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px}
.layer-head .t{font-weight:700;font-size:14px;color:var(--accent)}
.layer-head .code{font-size:12px;color:var(--sub);font-weight:400;margin-left:4px}
.eng{display:flex;align-items:flex-start;gap:8px;padding:6px 0;border-top:1px dashed var(--line);font-size:12.5px}
.eng:first-of-type{border-top:none}
.eng .en{width:78px;flex:0 0 78px;color:var(--sub)}
.eng .tag{color:var(--sub);word-break:break-all}
.gate-pass{color:var(--up);font-weight:600}.gate-fail{color:var(--down);font-weight:600}
.gate-warn{color:#9a5b00;font-weight:600}.gate-skip{color:var(--sub)}
.wrow{display:grid;grid-template-columns:130px 1fr 230px;gap:10px;align-items:center;font-size:12.5px;margin:7px 0}
.wbar{height:9px;background:#eef1f5;border-radius:5px;position:relative;overflow:hidden}
.wbar i{position:absolute;left:0;top:0;bottom:0;border-radius:5px;background:linear-gradient(90deg,#2c5282,#5b8def)}
footer{margin-top:22px;font-size:12px;color:var(--sub);line-height:1.8}
.note-box{border-left:3px solid #2c5282;background:#f5f8fc;padding:10px 14px;border-radius:0 8px 8px 0;font-size:13px}
@media (max-width:900px){.grid4{grid-template-columns:repeat(2,1fr)}.grid2,.grid3{grid-template-columns:1fr}.hero{flex-direction:column;align-items:flex-start}.badge-box{text-align:left}}
.verdicts{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}
.verdict{border:1px solid var(--line);border-radius:10px;padding:14px 16px;background:#fbfcfd}
.verdict .vh{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;font-weight:700;color:var(--accent);font-size:13.5px}
.verdict p{margin:4px 0 0;font-size:12.6px;line-height:1.7;color:#334155}
.verdict .cav{font-size:11.5px;color:var(--sub);margin-top:8px;border-top:1px dashed var(--line);padding-top:6px;line-height:1.6}
.grade{display:inline-block;font-size:22px;font-weight:800;color:var(--accent);margin-right:8px;vertical-align:middle}
.dim-title{margin:14px 0 8px;font-weight:700;color:var(--accent);font-size:13.5px}
@media (max-width:900px){.verdicts{grid-template-columns:1fr}.wrow{grid-template-columns:100px 1fr 160px}}
@media print{body{background:#fff}.card{box-shadow:none}}
"""


def _chip(bias):
    return '<span class="chip %s">%s</span>' % ({"bullish": "up", "bearish": "down", "neutral": "flat"}.get(bias, "na"), esc(bias_cn(bias)))


def _svg_kline(chart, width=1060, height=392):
    bars = chart.get("bars") or []
    if not bars:
        return "<p class='small'>无 K 线图数据</p>"
    n = len(bars)
    dates = [b["date"] for b in bars]
    intraday = len(dates[-1]) > 10
    exact = {d: i for i, d in enumerate(dates)}
    by_day = {}
    for i, d in enumerate(dates):
        by_day.setdefault(d[:10], []).append(i)

    def idx_of(d):
        if d is None:
            return None
        s = str(d)
        if s in exact:
            return exact[s]
        cand = by_day.get(s[:10])
        return cand[-1] if cand else None

    centers = chart.get("centers") or []
    strokes = chart.get("strokes") or []
    markers = chart.get("markers") or []

    left, right, top, ph = 56, 14, 22, 268
    pw = width - left - right
    lows = [b["low"] for b in bars]
    highs = [b["high"] for b in bars]
    for c in centers:
        lows.append(c["zd"]); highs.append(c["zg"])
    for m in markers:
        highs.append(m["price"] * 1.03); lows.append(m["price"] * 0.97)
    minp, maxp = min(lows), max(highs)
    pad = (maxp - minp) * 0.05 or 1.0
    minp -= pad; maxp += pad

    def x(i):
        return left + (i + 0.5) * pw / n

    def y(p):
        return top + (maxp - p) / (maxp - minp) * ph

    out = ['<svg viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg" font-family="Microsoft YaHei,PingFang SC,Segoe UI,sans-serif">' % (width, height)]
    for k in range(5):
        p = minp + (maxp - minp) * k / 4.0
        yy = y(p)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e5eaf0" stroke-width="0.8"/>' % (left, yy, width - right, yy))
        out.append('<text x="%d" y="%.1f" font-size="11" fill="#7b8794" text-anchor="end">%.2f</text>' % (left - 6, yy + 4, p))
    for idx in (0, n // 4, n // 2, 3 * n // 4, n - 1):
        lab = dates[idx][5:] if not intraday else dates[idx][5:16]
        anchor = "start" if idx == 0 else ("end" if idx == n - 1 else "middle")
        out.append('<text x="%.1f" y="%d" font-size="11" fill="#7b8794" text-anchor="%s">%s</text>' % (x(idx), top + ph + 16, anchor, esc(lab)))
    for c in centers:
        i0 = idx_of(c.get("start_date"))
        i1 = idx_of(c.get("end_date"))
        i0 = 0 if i0 is None else i0
        i1 = n - 1 if i1 is None else i1
        x0 = x(max(0, i0 - 0.5)); x1 = x(min(n - 1, i1 + 0.5))
        y0 = y(c["zg"]); y1 = y(c["zd"])
        if x1 <= x0:
            x1 = x0 + 2
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#f0b429" fill-opacity="0.16" stroke="#b7791f" stroke-width="1" stroke-dasharray="4 3"><title>中枢 zd=%.2f zg=%.2f</title></rect>' % (x0, y0, x1 - x0, max(1.0, y1 - y0), c["zd"], c["zg"]))
        lab = "中枢 %.2f~%.2f" % (c["zd"], c["zg"])
        if x1 > width * 0.78:
            out.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="#8a5a00" text-anchor="end">%s</text>' % (x1 - 3, max(10, y0 - 4), lab))
        else:
            out.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="#8a5a00">%s</text>' % (x0 + 3, max(10, y0 - 4), lab))
    cw = max(1.6, pw / n * 0.6)
    for i, b in enumerate(bars):
        up = b["close"] >= b["open"]
        col = "#c0392b" if up else "#1e8449"
        cx = x(i)
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1"/>' % (cx, y(b["high"]), cx, y(b["low"]), col))
        yo, yc = y(b["open"]), y(b["close"])
        yt, yb = min(yo, yc), max(yo, yc)
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (cx - cw / 2, yt, cw, max(1.0, yb - yt), col))
    for s in strokes:
        i0 = idx_of(s.get("start_date"))
        i1 = idx_of(s.get("end_date"))
        if i0 is None or i1 is None:
            continue
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1f3a5f" stroke-width="1.5" stroke-opacity="0.85"/>' % (x(i0), y(s["start_price"]), x(i1), y(s["end_price"])))
    for m in markers:
        i = idx_of(m.get("date"))
        if i is None:
            continue
        col = "#c0392b" if m.get("side") == "buy" else "#1e8449"
        cx, cy = x(i), y(m["price"])
        out.append('<circle cx="%.1f" cy="%.1f" r="5" fill="%s" stroke="#fff" stroke-width="1.5"><title>%s</title></circle>' % (cx, cy, col, esc(m.get("type", ""))))
        lab = SHORT_SIG.get(m.get("type", ""), "")
        if lab:
            ly = cy - 10 if m.get("side") == "buy" else cy + 16
            out.append('<text x="%.1f" y="%.1f" font-size="11" font-weight="600" fill="%s" text-anchor="middle">%s</text>' % (cx, ly, col, lab))
    vt = top + ph + 34
    vh = 44
    maxv = max([b["volume"] for b in bars] or [1.0]) or 1.0
    out.append('<text x="%d" y="%d" font-size="11" fill="#7b8794">成交量</text>' % (left, vt - 4))
    for i, b in enumerate(bars):
        h = max(0.6, b["volume"] / maxv * vh)
        col = "#c0392b" if b["close"] >= b["open"] else "#1e8449"
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.45"/>' % (x(i) - cw / 2, vt + vh - h, cw, h, col))
    out.append("</svg>")
    return "".join(out)


def _svg_flows(flows, width=1060, height=150):
    if not flows:
        return "<p class='small'>无资金流数据（已降级为量价代理）</p>"
    n = len(flows)
    left, right, top, bottom = 56, 14, 16, 24
    pw, ph = width - left - right, height - top - bottom
    vals = [f.get("net") or 0.0 for f in flows]
    m = max([abs(v) for v in vals] + [0.5])
    mid = top + ph / 2
    out = ['<svg viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg" font-family="Microsoft YaHei,PingFang SC,Segoe UI,sans-serif">' % (width, height)]
    out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#c9d2dc" stroke-width="1"/>' % (left, mid, width - right, mid))
    out.append('<text x="%d" y="%.1f" font-size="11" fill="#7b8794" text-anchor="end">0</text>' % (left - 6, mid + 4))
    out.append('<text x="%d" y="%.1f" font-size="11" fill="#7b8794" text-anchor="end">%+.1f亿</text>' % (left - 6, top + 10, m))
    out.append('<text x="%d" y="%.1f" font-size="11" fill="#7b8794" text-anchor="end">%+.1f亿</text>' % (left - 6, top + ph, -m))
    bw = max(8, pw / n * 0.56)
    for i, f in enumerate(flows):
        v = f.get("net") or 0.0
        h = abs(v) / m * (ph / 2)
        cx = left + (i + 0.5) * pw / n
        col = "#c0392b" if v >= 0 else "#1e8449"
        if v >= 0:
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" fill="%s" fill-opacity="0.82"/>' % (cx - bw / 2, mid - h, bw, max(1.0, h), col))
            out.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="#8a2f24" text-anchor="middle">%+.2f</text>' % (cx, mid - h - 4, v))
        else:
            out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" fill="%s" fill-opacity="0.82"/>' % (cx - bw / 2, mid, bw, max(1.0, h), col))
            out.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="#1e6b3c" text-anchor="middle">%+.2f</text>' % (cx, mid + h + 12, v))
        if n <= 14 or i % 2 == 0:
            out.append('<text x="%.1f" y="%d" font-size="10.5" fill="#7b8794" text-anchor="middle">%s</text>' % (cx, height - 6, esc(str(f.get("date", ""))[5:10])))
    out.append("</svg>")
    return "".join(out)


def _svg_spark(bars, width=240, height=54):
    if not bars or len(bars) < 2:
        return ""
    closes = [b["close"] for b in bars[-60:]]
    n = len(closes)
    lo, hi = min(closes), max(closes)
    rng = (hi - lo) or 1.0
    pts = []
    for i, c in enumerate(closes):
        xx = 4 + (width - 8) * i / (n - 1)
        yy = 6 + (height - 14) * (1 - (c - lo) / rng)
        pts.append("%.1f,%.1f" % (xx, yy))
    col = "#c0392b" if closes[-1] >= closes[0] else "#1e8449"
    return ('<svg viewBox="0 0 %d %d" width="%d" height="%d" xmlns="http://www.w3.org/2000/svg">'
            '<polyline points="%s" fill="none" stroke="%s" stroke-width="1.8"/>'
            '<text x="4" y="%d" font-size="10" fill="#7b8794">近%d日 %+.1f%%</text></svg>') % (
        width, height, width, height, " ".join(pts), col, height - 2, n,
        (closes[-1] / closes[0] - 1) * 100 if closes[0] else 0)


def _svg_chips(chart, width=520, height=420):
    hist = (chart or {}).get("hist") or []
    if not hist:
        return "<p class='small'>无筹码分布数据</p>"
    price = chart.get("price") or 0
    avg = chart.get("avg_cost") or 0
    peak = chart.get("peak_price") or 0
    left, right, top, bottom = 58, 16, 16, 26
    pw, ph = width - left - right, height - top - bottom
    prices = [h["price"] for h in hist]
    lo, hi = min(prices), max(prices)
    maxs = max([h["share"] for h in hist] + [1.0])

    def y(p):
        return top + (hi - p) / ((hi - lo) or 1.0) * ph

    out = ['<svg viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg" font-family="Microsoft YaHei,PingFang SC,Segoe UI,sans-serif">' % (width, height)]
    for h in hist:
        w = (h["share"] / maxs) * pw
        yy = y(h["price"])
        bh = max(1.5, ph / len(hist) * 0.78)
        col = "#c0392b" if h["price"] <= price else "#1e8449"
        out.append('<rect x="%d" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.55"><title>%.2f：%.2f%%</title></rect>' % (
            left, yy - bh / 2, max(0.6, w), bh, col, h["price"], h["share"]))
    for val, lab, col in ((price, "现价 %.2f" % price, "#1b2734"), (avg, "平均成本 %.2f" % avg, "#2c5282"), (peak, "主筹码峰 %.2f" % peak, "#b7791f")):
        if val:
            yy = y(val)
            out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1.2" stroke-dasharray="4 3"/>' % (left, yy, width - right, yy, col))
            out.append('<text x="%d" y="%.1f" font-size="10.5" fill="%s" text-anchor="end">%s</text>' % (width - right, yy - 3, col, esc(lab)))
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        p = lo + (hi - lo) * frac
        out.append('<text x="%d" y="%.1f" font-size="10.5" fill="#7b8794" text-anchor="end">%.2f</text>' % (left - 6, y(p) + 4, p))
    out.append('<text x="%d" y="%d" font-size="10.5" fill="#7b8794">筹码占比（红=获利盘 绿=套牢盘）</text>' % (left, height - 8))
    out.append("</svg>")
    return "".join(out)


def _svg_radar(engines, width=520, height=380):
    keys = ENGINE_ORDER
    vals = [max(-100.0, min(100.0, float((engines.get(k) or {}).get("score") or 0))) for k in keys]
    cx, cy = width / 2.0, height / 2.0 + 4
    R = min(width, height) / 2.0 - 58
    n = len(keys)
    ang = [-math.pi / 2 + 2 * math.pi * i / n for i in range(n)]

    def pt(v, r):
        return cx + r * math.cos(v), cy + r * math.sin(v)

    out = ['<svg viewBox="0 0 %d %d" role="img" xmlns="http://www.w3.org/2000/svg" font-family="Microsoft YaHei,PingFang SC,Segoe UI,sans-serif">' % (width, height)]
    for frac, col in ((1.0, "#e2e8f0"), (0.5, "#c9d2dc")):
        out.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="%s" stroke-width="1"/>' % (cx, cy, R * frac, col))
    for a in ang:
        x1, y1 = pt(a, 0); x2, y2 = pt(a, R)
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#e2e8f0" stroke-width="1"/>' % (x1, y1, x2, y2))
    poly = []
    for a, v in zip(ang, vals):
        r = R * (v + 100.0) / 200.0
        poly.append(pt(a, r))
    out.append('<polygon points="%s" fill="#2c5282" fill-opacity="0.18" stroke="#1f3a5f" stroke-width="1.8"/>' % " ".join("%.1f,%.1f" % p for p in poly))
    for a, v, k in zip(ang, vals, keys):
        r = R * (v + 100.0) / 200.0
        px, py = pt(a, r)
        out.append('<circle cx="%.1f" cy="%.1f" r="3" fill="#1f3a5f"/>' % (px, py))
        lx, ly = pt(a, R + 22)
        anchor = "middle" if abs(math.cos(a)) < 0.3 else ("start" if math.cos(a) > 0 else "end")
        out.append('<text x="%.1f" y="%.1f" font-size="11" fill="#334155" text-anchor="%s">%s %+.0f</text>' % (
            lx, ly + 4, anchor, esc(weights.ENGINE_NAMES.get(k, k)), v))
    out.append('<text x="%d" y="14" font-size="10.5" fill="#7b8794">外圈=+100，中线=0（中性），内圈=-100；原始引擎评分</text>' % (8))
    out.append("</svg>")
    return "".join(out)


def _eng_rows(layer):
    eng = layer.get("engines") or {}
    rows = []
    for e in ENGINE_ORDER:
        x = eng.get(e)
        if not x or x.get("score") is None:
            continue
        if e == "chan":
            tag = "%s / %s" % (state_cn(x.get("state")), signal_cn(x.get("primary_signal")))
        elif e == "wyckoff":
            tag = phase_cn(x.get("phase"))
        elif e == "fundflow":
            if x.get("mode") == "sina_fundflow":
                tag = "主力 5日 %+.2f 亿" % (x.get("net5") or 0.0)
            elif x.get("mode") == "sina_fundflow_aggregate":
                tag = "成分合计 5日 %+.2f 亿" % (x.get("net5") or 0.0)
            else:
                tag = "量价代理（MFI/CMF/OBV）"
        else:
            tag = x.get("tag") or x.get("state") or x.get("trend") or x.get("wave") or ""
        rows.append('<div class="eng"><span class="en">%s</span>%s<span class="tag">%+d · %s</span></div>' % (
            esc(THEORY_CN.get(e, e)), _chip(x.get("bias")), x.get("score", 0), esc(str(tag))))
    return "".join(rows)


GRADE_DESC = {"A": "A 级 · 可跟踪（研究）", "B": "B 级 · 待触发确认", "C": "C 级 · 观察/中性", "D": "D 级 · 风险提示/数据不足"}


def _verdict_html(title, v):
    if not v or not v.get("available"):
        return "<div class='verdict'><div class='vh'><span>%s</span>%s</div><p>数据缺失，未参与综合评分。</p></div>" % (esc(title), _chip("na"))
    cav = ("<div class='cav'>口径：%s</div>" % esc(v.get("caveat", ""))) if v.get("caveat") else ""
    return "<div class='verdict'><div class='vh'><span>%s</span><span>%s</span></div><p><b>%s</b></p><p>%s</p>%s</div>" % (
        esc(title), _chip(v.get("bias")), esc(v.get("headline", "")), esc(v.get("text", "")), cav)


def _verdicts_html(res, layer_key):
    vds = (res.get("verdicts") or {}).get(layer_key) or {}
    blocks = []
    for d in DIM_ORDER:
        blocks.append("<div class='dim-title'>%s</div><div class='verdicts'>" % esc(DIM_NAMES[d]))
        for e in DIM_ENGINES[d]:
            blocks.append(_verdict_html(THEORY_CN.get(e, e), vds.get(e)))
        blocks.append("</div>")
    return "".join(blocks)


def _weight_html(res):
    comp = res.get("composite") or {}
    con = res["conclusion"]
    out = ["<div class='card sec'><h2>综合结论与权重计算</h2>"]
    out.append("<div class='note-box'><span class='grade'>%s</span><b>%s</b>　立场：%s</div>" % (
        esc(con.get("grade", "C")), esc(con["label"]), esc(con["stance"])))
    if con.get("summary"):
        out.append("<p class='small' style='margin:10px 0 4px'>%s</p>" % esc(con["summary"]))
    dims = comp.get("dimensions") or {}
    if dims:
        out.append("<h3 style='margin-top:12px'>维度权重与贡献</h3>")
        for d in DIM_ORDER:
            if d in dims:
                dv = dims[d]
                out.append("<div class='wrow'><b>%s</b><div class='wbar'><i style='width:%.1f%%'></i></div><span class='small'>维度分 %+.1f × %.1f%% = %+.1f（%s）</span></div>" % (
                    esc(DIM_NAMES[d]), dv["pct"], dv["score"], dv["pct"], dv["contrib"], esc(bias_cn(dv["bias"]))))
            else:
                out.append("<div class='wrow'><b>%s</b><div class='wbar'></div><span class='small'>缺失（不参与归一）</span></div>" % esc(DIM_NAMES[d]))
        out.append("<table style='margin-top:10px'><thead><tr><th>引擎</th><th>维度</th><th>评分</th><th>置信</th><th>质量</th><th>维度内权重</th><th>总权重</th><th>贡献</th></tr></thead><tbody>")
        wts = comp.get("weights") or {}
        for e in ENGINE_ORDER:
            if e in wts:
                w = wts[e]
                out.append("<tr><td><b>%s</b></td><td class='small'>%s</td><td>%+d</td><td>%d%%</td><td>%.2f</td><td>%.0f%%</td><td><b>%.1f%%</b></td><td>%+.1f</td></tr>" % (
                    esc(THEORY_CN[e]), esc(w["dimension_cn"]), w["score"], w["confidence"], w["quality"],
                    w.get("static", 0) * 100, w["pct"], w["contrib"]))
            else:
                out.append("<tr><td class='small'>%s</td><td colspan='7' class='small'>数据缺失，不参与该维度归一</td></tr>" % esc(THEORY_CN[e]))
        out.append("</tbody></table>")
        out.append("<div class='small' style='margin-top:8px'>公式：维度内动态权重 ∝ 静态权重 × 置信度 × 数据质量（缺失重归一）；维度分 = Σ 权重 × 评分；综合分 = Σ 维度动态权重 × 维度分；综合多空阈值 ±15，单引擎 ±20。数据质量：真实资金流 1.00 / 板块合计 0.85 / 量价代理 0.75；筹码东财换手 1.00 / 估算 0.75；游资有席位 1.00 / 无 0.90；波浪 0.90；行业合成 ×0.90。</div>")
        cal = weights.load_calibration()
        if cal:
            sm = cal.get("sample", {})
            out.append("<div class='small' style='margin-top:4px'>校准样本：%s 个截面 × %s 只标的 = %s 条记录（%s）；样本期结论不代表未来。</div>" % (
                sm.get("dates", "-"), len(cal.get("symbols", [])), sm.get("samples", "-"), esc(" ~ ".join(sm.get("window", [])))))
            if cal.get("version") == "1.5":
                ew = cal.get("engine_weights") or {}
                if ew:
                    out.append("<div class='small' style='margin-top:4px'>维度内引擎静态权重（校准有效 IC 向先验收缩）：%s。</div>" % esc("；".join(
                        "%s[%s]" % (DIM_NAMES.get(d, d), "、".join("%s %.0f%%" % (weights.ENGINE_NAMES.get(e, e), v * 100) for e, v in sorted(x.items(), key=lambda kv: -kv[1])))
                        for d, x in ew.items())))
                rw = (cal.get("regime_base_weights") or {}).get(comp.get("regime") or "") if comp.get("regime") else None
                if rw and isinstance(rw.get("base"), dict):
                    out.append("<div class='small' style='margin-top:4px'>当前市场状态：<b>%s</b>；条件维度基础权重 %s（%s 个截面，λ=%.2f）。</div>" % (
                        esc(weights.REGIME_CN.get(comp["regime"], comp["regime"])),
                        esc(" / ".join("%s %.1f%%" % (DIM_NAMES[d], rw["base"].get(d, 0) * 100) for d in DIM_ORDER if d in rw["base"])),
                        rw.get("dates", 0), rw.get("lambda", 0)))
                m20 = (cal.get("engine_metrics") or {}).get("20") or {}
                if m20:
                    cells = []
                    for e in ENGINE_ORDER:
                        mt = m20.get(e) or {}
                        if mt:
                            cells.append("%s IC %s/%s 命中 %s" % (
                                weights.ENGINE_NAMES[e], num(mt.get("ic_pooled"), 3), num(mt.get("ic_cs_mean"), 3),
                                ("%.1f%%" % (mt["hit_rate"] * 100)) if mt.get("hit_rate") is not None else "—"))
                    if cells:
                        out.append("<div class='small' style='margin-top:4px'>20日前向校准（混合IC / 截面IC / 命中率）：%s。</div>" % esc("；".join(cells)))
        out.append("</div>")
    return "".join(out)


def _sentiment_html(ctx):
    s = ctx.get("sentiment") or {}
    out = ["<div class='card sec'><h2>情绪周期 · 事件 · 组合层</h2><div class='cards grid3' style='margin-top:0'>"]
    if s.get("available"):
        tgt = s.get("target") or {}
        hs = s.get("hot_sectors") or []
        out.append("<div class='layer-card'><div class='layer-head'><span class='t'>情绪周期（背景）</span><span class='chip gray'>%s</span></div>" % esc(s.get("stage")))
        out.append("<div class='small'>%s快照 %s：涨停 <b>%s</b> / 跌停 <b>%s</b> / 炸板 <b>%s</b>（炸板率 %.1f%%），最高连板 <b>%s</b> 板，连板 %s 家</div>" % (
            "盘中" if s.get("intraday") else "收盘", esc(str(s.get("date"))), s.get("zt"), s.get("dt"), s.get("zb"), s.get("zb_rate", 0), s.get("max_lianban"), s.get("lianban_count")))
        out.append("<div class='small'>%s</div>" % esc(s.get("stage_desc", "")))
        if hs:
            out.append("<div class='small'>涨停板块：%s</div>" % esc("、".join("%s(%d)" % (x["name"], x["count"]) for x in hs)))
        out.append("<div class='small'>标的状态：%s</div>" % esc(tgt.get("status", "-")))
        out.append("</div>")
    else:
        out.append("<div class='layer-card'><div class='t'>情绪周期</div><div class='small'>数据不可得：%s</div></div>" % esc((s or {}).get("reason") or "-"))
    ev = ctx.get("events") or {}
    out.append("<div class='layer-card'><div class='layer-head'><span class='t'>事件风险（解禁）</span><span class='chip gray'>研究参考</span></div>")
    if ev.get("available"):
        if ev.get("upcoming"):
            out.append("<ul class='clean small'>")
            for x in ev["upcoming"]:
                out.append("<li>%s：%s 万股%s（%s）</li>" % (esc(x["date"]), num(x.get("shares_wan"), 1), ("，占流通约 %.2f%%" % x["ratio_pct"]) if x.get("ratio_pct") is not None else "", esc(x.get("ftype") or "解禁")))
            out.append("</ul>")
        else:
            out.append("<div class='small'>%s</div>" % esc(ev.get("note") or "无记录"))
    else:
        out.append("<div class='small'>数据不可得：%s</div>" % esc(ev.get("reason") or "-"))
    out.append("</div>")
    out.append("<div class='layer-card'><div class='layer-head'><span class='t'>组合层提示</span><span class='chip gray'>多标的使用</span></div><div class='small'>本报告为单标的。多标的筛选时用 <code>portfolio.py</code> 检查候选间 60 日相关性、行业集中度与等权组合波动/回撤；避免同行业高相关标的重复押注。情绪周期为背景参考，不进入综合分。</div></div>")
    out.append("</div></div>")
    return "".join(out)


def render_html(ctx, res) -> str:
    con = res["conclusion"]
    comp = res.get("composite") or {}
    layer_key = "index" if ctx.get("is_index") else "target"
    name, code = ctx["name"], ctx["code"]
    label = con["label"]
    bcls = "up" if ("可跟踪" in label or ("强共振" in label and "偏空" not in label)) else ("down" if "空头" in label else ("warn" if ("观察" in label or "降级" in label or "分歧" in label) else "flat"))
    layers = ctx.get("layers", {})
    bench = ctx["benchmark"]
    ind = ctx.get("industry") or {}
    h = []
    h.append('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">')
    h.append("<title>%s（%s）三维九引擎研究简报</title><style>%s</style></head><body><div class='wrap'>" % (esc(name), esc(code), CSS))

    h.append("<header class='hero'><div><div class='kicker'>三维九引擎 · 四级背景研究简报 · 技术结构研究 · 不构成投资建议</div>")
    h.append("<h1>%s<span>%s</span></h1>" % (esc(name), esc(code)))
    h.append("<div class='meta'>数据截至 %s　|　基准 %s（%s）　|　行业 %s%s　|　市场状态 %s　|　生成 %s</div></div>" % (
        esc(ctx.get("last_date", "-")), esc(bench["name"]), esc(bench["code"]),
        esc(ind.get("name") or "—"), ("（" + esc(ind.get("source") or "") + "）") if ind.get("source") else "",
        esc(weights.REGIME_CN.get(ctx.get("regime"), ctx.get("regime") or "-")),
        datetime.now().strftime("%Y-%m-%d %H:%M")))
    h.append("<div class='badge-box'><div class='badge-label'>研究结论等级</div><div class='badge %s'>%s</div><div class='stance'>立场（研究）：%s</div><div class='stance'>%s</div><div class='stance'>评级：%s</div></div></header>" % (
        bcls, esc(label), esc(con["stance"]),
        ("加权综合分 %+.1f（%s）" % (comp["score"], bias_cn(comp.get("bias")))) if comp.get("score") is not None else "加权综合分 —",
        esc(GRADE_DESC.get(con.get("grade", "C"), con.get("grade", "C")))))

    gates = {g["gate"]: g for g in res["gates"]}
    k1 = res["resonance"]
    k2 = res["trigger"]
    k3 = gates.get("环境门", {})
    k4 = gates.get("行业门", {})
    s = ctx.get("sentiment") or {}
    h.append("<div class='cards grid4'>")
    h.append("<div class='card kpi'><div class='k'>三维共振</div><div class='v'>%s</div><div class='s'>%s</div></div>" % (esc(k1["verdict"]), esc(k1["detail"])))
    h.append("<div class='card kpi'><div class='k'>30分钟触发</div><div class='v'>%s</div><div class='s'>%s</div></div>" % (
        {"confirmed": "已确认", "unconfirmed": "未确认", "conflict": "方向冲突", "na": "不适用"}.get(k2["status"], k2["status"]), esc(k2["detail"])))
    h.append("<div class='card kpi'><div class='k'>情绪周期（背景）</div><div class='v'>%s</div><div class='s'>涨停%s / 跌停%s / 炸板率%.0f%% / 最高%s板</div></div>" % (
        esc(s.get("stage", "—")), s.get("zt", "—"), s.get("dt", "—"), s.get("zb_rate", 0), s.get("max_lianban", "—")))
    h.append("<div class='card kpi'><div class='k'>背景参考 · 指数 / 行业</div><div class='v'>%s / %s</div><div class='s'>%s</div></div>" % (
        {"pass": "通过", "fail": "未通过", "skipped": "豁免", "neutral": "中性", "warn": "警示"}.get(k3.get("status"), k3.get("status", "-")),
        {"pass": "通过", "fail": "未通过", "skipped": "豁免", "neutral": "中性", "warn": "警示"}.get(k4.get("status"), k4.get("status", "-")),
        esc((k3.get("detail") or "")[:70])))
    h.append("</div>")

    h.append("<div class='cards grid2'>")
    h.append("<div class='card'><h2>结论说明 · 失效位 · 下一步观察</h2>")
    h.append("<div class='note-box'>%s　立场：%s。共振判定：%s。%s%s</div>" % (
        esc(label), esc(con["stance"]), esc(k1["verdict"]),
        ("　触发：" + esc(k2["detail"])) if k2.get("detail") else "",
        ("　多周期：" + esc(con.get("multi_tf"))) if con.get("multi_tf") else ""))
    if con.get("verification"):
        h.append("<div class='small' style='margin-top:6px'>验证层一致性：%s</div>" % esc(con["verification"].get("detail", "")))
    if con.get("invalidation"):
        h.append("<h3 style='margin-top:12px'>失效位 / 风险线</h3><ul class='clean'>")
        for x in con["invalidation"]:
            h.append("<li>%s</li>" % esc(x))
        h.append("</ul>")
    if con.get("next_observation"):
        h.append("<h3 style='margin-top:10px'>下一步观察点</h3><ul class='clean'>")
        for x in con["next_observation"]:
            h.append("<li>%s</li>" % esc(x))
        h.append("</ul>")
    h.append("</div>")
    h.append("<div class='card'><h2>背景参考（指数 / 行业 / 龙头）</h2><div class='small' style='margin-bottom:8px'>以下三层仅作背景参考，不直接否决或降级标的评级；评级由标的层三维九引擎加权综合分、维度共振与 30 分钟触发决定。</div><table><thead><tr><th>层级</th><th>参考状态</th><th>说明</th></tr></thead><tbody>")
    cls = {"pass": "gate-pass", "fail": "gate-fail", "warn": "gate-warn"}
    for g in res["gates"]:
        h.append("<tr><td><b>%s</b></td><td class='%s'>%s</td><td class='small'>%s</td></tr>" % (
            esc(g["gate"]), cls.get(g["status"], "gate-skip"),
            {"pass": "通过", "fail": "未通过", "warn": "警示", "skipped": "豁免/缺失", "neutral": "中性"}.get(g["status"], g["status"]), esc(g["detail"])))
    h.append("</tbody></table></div></div>")

    h.append("<div class='card sec'><h2>九引擎分项结论（三维）</h2>")
    h.append("<div class='small' style='margin-bottom:10px'>以下为各引擎独立结论，随后按「维度 → 维度内引擎」两层权重合议；全部只做技术结构研究，不构成投资建议。</div>")
    h.append(_verdicts_html(res, layer_key))
    h.append("</div>")

    h.append(_weight_html(res))

    h.append("<div class='card sec'><h2>共振矩阵（三维九引擎 × 四级）</h2><div class='chart-wrap'><table><thead><tr><th>层级</th><th>缠论</th><th>道氏</th><th>波浪</th><th>威科夫</th><th>支撑压力</th><th>筹码</th><th>资金流</th><th>游资</th><th>层级综合</th></tr></thead><tbody>")
    ag = res.get("aggregates", {})
    labs = {"index": "① 指数", "industry": "② 行业", "leader": "③ 龙头", "target": "④ 标的"}
    for k in ("index", "industry", "leader", "target"):
        if k not in res["matrix"]:
            h.append("<tr><td><b>%s</b></td><td colspan='9' class='small'>缺失 / 降级</td></tr>" % esc(labs[k]))
            continue
        cells = res["matrix"][k]
        tds = []
        for e in ENGINE_ORDER:
            if e in cells:
                c = cells[e]
                tds.append("<td>%s <b>%+d</b><div class='small'>%s</div></td>" % (_chip(c["bias"]), c["score"], esc(str(c.get("tag", ""))[:22])))
            else:
                tds.append("<td class='small'>缺失</td>")
        a = ag.get(k, {})
        h.append("<tr><td><b>%s</b></td>%s<td>%s <b>%s</b></td></tr>" % (
            esc(labs[k]), "".join(tds), _chip(a.get("bias")), ("%+.1f" % a["score"]) if a.get("score") is not None else "—"))
    h.append("</tbody></table></div></div>")

    tgt = layers.get("target") or layers.get("index") or {}
    teng = tgt.get("engines") or {}
    tchan = teng.get("chan")
    h.append("<div class='card sec'><h2>%s（%s）缠论结构图 · 近120根日K（前复权）</h2>" % (esc(tgt.get("name", name)), esc(tgt.get("code", code))))
    h.append("<div class='legend'><span><i style='background:#c0392b'></i>阳线 / 偏多</span><span><i style='background:#1e8449'></i>阴线 / 偏空</span><span><i style='background:#1f3a5f'></i>笔</span><span><i style='background:#f0b429;opacity:.55;border:1px dashed #b7791f'></i>笔中枢（zd~zg）</span><span>● 买卖点候选标记</span></div>")
    h.append("<div class='chart-wrap'>%s</div>" % (_svg_kline(tchan.get("chart", {})) if tchan else "<p class='small'>无结构图数据</p>"))
    h.append("<div class='small'>注：K线、笔、中枢、背驰均为 `structure_proxy` 口径；图内仅绘制窗口内完整笔与中枢（跨窗笔不画）；分型基于包含处理后的合并K线；买卖点为候选标记，不构成买卖指令。</div></div>")

    t30 = teng.get("chan_30m")
    if t30:
        h.append("<div class='card sec'><h2>%s（%s）缠论结构图 · 30分钟（重点）</h2>" % (esc(tgt.get("name", name)), esc(tgt.get("code", code))))
        h.append("<div class='legend'><span><i style='background:#c0392b'></i>阳线</span><span><i style='background:#1e8449'></i>阴线</span><span><i style='background:#1f3a5f'></i>笔</span><span><i style='background:#f0b429;opacity:.55;border:1px dashed #b7791f'></i>笔中枢（zd~zg）</span><span>● 买卖点候选标记</span></div>")
        ch30 = t30.get("chart", {})
        h.append("<div class='chart-wrap'>%s</div>" % _svg_kline(ch30))
        bars30 = ch30.get("bars") or []
        lc = t30.get("last_center")
        h.append("<ul class='clean' style='margin-top:8px'>")
        h.append("<li>状态：<b>%s</b>；主信号：<b>%s</b>；评分 %+d，置信 %d%%；口径 %s；图内区间 %s ~ %s（%d 根）</li>" % (
            esc(state_cn(t30.get("state"))), esc(signal_cn(t30.get("primary_signal"))), t30.get("score", 0),
            t30.get("confidence", 0), esc(t30.get("mode", "-")),
            esc(bars30[0]["date"]) if bars30 else "-", esc(bars30[-1]["date"]) if bars30 else "-", len(bars30)))
        if lc:
            h.append("<li>最近中枢：<b>zd=%.2f / zg=%.2f</b>，gg=%.2f / dd=%.2f，区间 %s ~ %s，%d 笔%s</li>" % (
                lc["zd"], lc["zg"], lc["gg"], lc["dd"], esc(lc["start_date"]), esc(lc["end_date"]), lc["strokes"], "（已延伸）" if lc.get("extended") else ""))
        for sg in (t30.get("signals") or [])[:3]:
            h.append("<li>信号：%s <span class='small'>(%s，强度 %+d)</span></li>" % (esc(sg.get("desc", "")), esc(sg.get("type", "")), sg.get("strength", 0)))
        dv30 = t30.get("divergence")
        if dv30:
            h.append("<li>背驰：%s（%s级，力度比 %.2f；比较 %s~%s 与 %s~%s）</li>" % (
                esc(dv30.get("note", "")), "线段" if dv30.get("level") == "segment" else "笔", dv30.get("force_ratio", 0),
                esc(dv30["move_a"]["start_date"]), esc(dv30["move_a"]["end_date"]), esc(dv30["move_b"]["start_date"]), esc(dv30["move_b"]["end_date"])))
        inv30 = t30.get("invalidation") or {}
        if inv30.get("price") is not None:
            h.append("<li>失效位：%.2f（%s）</li>" % (inv30["price"], esc(inv30.get("basis", ""))))
        if t30.get("next_observation"):
            h.append("<li>观察点：%s</li>" % esc(t30["next_observation"]))
        h.append("</ul>")
        strokes30 = ch30.get("strokes") or []
        if strokes30:
            h.append("<div class='small' style='margin-top:6px'><b>图内最近 %d 笔（30分钟，按时间）</b></div>" % min(6, len(strokes30)))
            h.append("<table><thead><tr><th>方向</th><th>起点</th><th>终点</th><th>价格区间</th></tr></thead><tbody>")
            for sg in strokes30[-6:]:
                h.append("<tr><td>%s</td><td class='small'>%s</td><td class='small'>%s</td><td>%.2f → %.2f</td></tr>" % (
                    "向上笔" if sg.get("dir") == "up" else "向下笔", esc(sg.get("start_date", "-")), esc(sg.get("end_date", "-")), sg.get("start_price", 0), sg.get("end_price", 0)))
            h.append("</tbody></table>")
        h.append("<div class='small'>注：30 分钟 K 线来自腾讯 mkline（含最新盘中一根），笔/中枢为 `structure_proxy` 口径代理；图内仅绘制窗口内完整笔与中枢，分型基于包含处理后的合并K线；图内买卖点均为候选标记，不构成买卖指令。</div></div>")

    # 支撑压力 / 筹码 / 雷达
    tsr = teng.get("sr") or {}
    tchips = teng.get("chips") or {}
    h.append("<div class='card sec'><h2>量价位置：支撑压力 · 筹码分布 · 引擎雷达</h2><div class='cards grid2' style='margin-top:0'>")
    h.append("<div class='layer-card'><div class='layer-head'><span class='t'>筹码分布（chips_proxy）</span>%s</div>" % _chip(tchips.get("bias")))
    h.append("<div class='chart-wrap'>%s</div>" % (_svg_chips(tchips.get("chart") or {}) if tchips else "<p class='small'>无筹码数据</p>"))
    if tchips:
        h.append("<div class='small'>获利盘 %.0f%% · 平均成本 %.2f · 主筹码峰 %.2f（占 %.0f%%）· 90%%成本区间 %.2f~%.2f · 集中度 %.1f%% · 换手率来源 %s</div>" % (
            (tchips.get("profit_ratio") or 0) * 100, tchips.get("avg_cost") or 0, tchips.get("peak_price") or 0,
            tchips.get("peak_share") or 0, (tchips.get("cost_range90") or [0, 0])[0], (tchips.get("cost_range90") or [0, 0])[1],
            tchips.get("conc90") or 0, esc(str(tchips.get("turnover_source", "-")))))
    h.append("</div>")
    h.append("<div class='layer-card'><div class='layer-head'><span class='t'>引擎雷达（8 引擎原始分）</span><span class='small'>外圈+100 / 中线0 / 内圈-100</span></div>")
    h.append("<div class='chart-wrap'>%s</div>" % _svg_radar(teng))
    h.append("</div></div>")
    if tsr:
        h.append("<div class='cards grid2' style='margin-top:12px'><div class='layer-card'><div class='layer-head'><span class='t'>支撑压力（sr_proxy）</span>%s</div>" % _chip(tsr.get("bias")))
        h.append("<table><thead><tr><th>类型</th><th>价位</th><th>强度</th><th>来源</th></tr></thead><tbody>")
        for x in (tsr.get("supports") or []):
            h.append("<tr><td>支撑</td><td><b>%.2f</b></td><td>%d</td><td class='small'>%s</td></tr>" % (x["price"], x["strength"], esc("/".join(x.get("types", [])))))
        for x in (tsr.get("resistances") or []):
            h.append("<tr><td>压力</td><td><b>%.2f</b></td><td>%d</td><td class='small'>%s</td></tr>" % (x["price"], x["strength"], esc("/".join(x.get("types", [])))))
        h.append("</tbody></table><div class='small' style='margin-top:6px'>上方空间 %s%% / 下方空间 %s%% / 赔率 %s（研究参考）</div></div>" % (
            num(tsr.get("up_room_pct"), 1), num(tsr.get("down_room_pct"), 1), num(tsr.get("rr"), 2)))
        h.append("<div class='layer-card'><div class='layer-head'><span class='t'>道氏 / 波浪 / 游资 / 其他引擎要点</span></div><ul class='clean small'>")
        for e in ("dow", "wave", "hotmoney"):
            v = ((res.get("verdicts") or {}).get("target") or {}).get(e) or {}
            if v.get("available"):
                h.append("<li><b>%s</b>：%s</li>" % (esc(THEORY_CN.get(e, e)), esc(v.get("text", "")[:220])))
        h.append("</ul></div></div>")
    h.append("</div>")

    tflow = teng.get("fundflow") or {}
    flows = (tflow.get("chart") or {}).get("flows") or []
    h.append("<div class='card sec'><h2>标的资金流 · 近12个交易日主力净额（亿元）</h2>")
    h.append("<div class='chart-wrap'>%s</div>" % _svg_flows(flows))
    for nl in tflow.get("notes", [])[:3]:
        h.append("<div class='small'>· %s</div>" % esc(nl))
    h.append("</div>")

    h.append("<div class='card sec'><h2>四级逐层解析</h2><div class='cards grid2' style='margin-top:0'>")
    order = [("index", "① 指数", layers.get("index")), ("industry", "② 行业", layers.get("industry")),
             ("leader", "③ 龙头", layers.get("leader")), ("target", "④ 标的", layers.get("target"))]
    for k, lab, layer in order:
        if k == "industry" and not layer:
            h.append("<div class='layer-card'><div class='layer-head'><span class='t'>② 行业</span><span class='chip na'>降级</span></div><div class='small'>%s</div></div>" % esc(ind.get("reason") or "行业数据不可得"))
            continue
        if not layer:
            h.append("<div class='layer-card'><div class='layer-head'><span class='t'>%s</span><span class='chip na'>缺失</span></div><div class='small'>行业层缺失，龙头不展开</div></div>" % esc(lab))
            continue
        a = ag.get(k, {})
        if k == "index":
            sub = "%s <span class='code'>%s</span>" % (esc(layer.get("name", "-")), esc(layer.get("code", "-")))
        elif k == "industry":
            sub = "%s（代理指数）" % esc(ind.get("name", "-"))
        else:
            sub = "%s <span class='code'>%s</span>%s" % (esc(layer.get("name", "-")), esc(layer.get("code", "-")), " · 标的同时为龙头" if layer.get("is_target") else "")
        sc = (layer.get("engines") or {}).get("chan") or {}
        spark = _svg_spark((sc.get("chart") or {}).get("bars") or [])
        h.append("<div class='layer-card'><div class='layer-head'><span class='t'>%s %s</span>%s <b>%s</b></div>" % (
            esc(lab), sub, _chip(a.get("bias")), ("%+.1f" % a["score"]) if a.get("score") is not None else "—"))
        if spark:
            h.append(spark)
        h.append(_eng_rows(layer))
        lv = vd.for_layer(layer, k)
        heads = [lv[t]["headline"] for t in ENGINE_ORDER if lv.get(t, {}).get("available")]
        h.append("<div class='small' style='margin-top:6px'><b>本层分项结论：</b>%s</div>" % "；".join(esc(x) for x in heads))
        if k == "target":
            extra = []
            if ctx.get("rs_target"):
                extra.append("相对基准超额：20日 %s，60日 %s" % (signed(ctx["rs_target"].get("rs_20"), 2, "%"), signed(ctx["rs_target"].get("rs_60"), 2, "%")))
            for d in layer.get("degraded", []):
                extra.append("降级：" + d)
            if extra:
                h.append("<div class='small' style='margin-top:6px'>%s</div>" % "；".join(esc(x) for x in extra))
        if k == "industry":
            extra = "相对基准超额：20日 %s，60日 %s；成分 %d 只，龙头口径 %s" % (signed(ind.get("rs_20"), 2, "%"), signed(ind.get("rs_60"), 2, "%"), ind.get("members_count", 0), ind.get("leader_basis", "-"))
            bd = ind.get("breadth") or {}
            if bd:
                extra += "；宽度：上涨 %s / 下跌 %s（%.1f%% 上涨），中位数 %+.2f%%，前5成交额占比 %s%%；剔除ST/停牌 %s 只" % (
                    bd.get("up", "-"), bd.get("down", "-"), bd.get("up_pct", 0.0), bd.get("median_pct", 0.0),
                    ("%.1f" % bd["top5_amount_share"]) if bd.get("top5_amount_share") is not None else "-", ind.get("filtered_st_suspended", 0))
            h.append("<div class='small' style='margin-top:6px'>%s</div>" % esc(extra))
        h.append("</div>")
    h.append("</div></div>")

    h.append(_sentiment_html(ctx))

    rk = ctx.get("risk") or {}
    rp = ctx.get("risk_plan") or {}
    rflags = rk.get("flags") or []
    h.append("<div class='card sec'><h2>风险与可交易性</h2>")
    if rflags:
        h.append("<ul class='clean'>")
        for rf in rflags:
            lv = {"high": "高", "medium": "中", "low": "低"}.get(rf.get("level"), rf.get("level", "-"))
            h.append("<li><b>[%s]</b> %s</li>" % (esc(lv), esc(rf.get("text", ""))))
        h.append("</ul>")
    else:
        h.append("<div class='small'>规则化风险标记：未触发（ST/次新/停牌滞后/涨跌停/跳空/异常放量）。</div>")
    if rp:
        stop = rp.get("stop") or {}
        h.append("<div class='small' style='margin-top:8px'>波动与赔率（研究算例）：ATR14=%.2f（%.1f%%）；最近支撑 %s / 最近压力 %s；上方空间 %s%% / 下方空间 %s%%；结构失效位 %s（距现价 %.1f%%）；赔率 %s。%s</div>" % (
            rp.get("atr14") or 0, rp.get("atr_pct") or 0, num(rp.get("support"), 2), num(rp.get("resistance"), 2),
            num(rp.get("up_room_pct"), 1), num(rp.get("down_room_pct"), 1), num(stop.get("price"), 2), stop.get("dist_pct", 0), num(rp.get("rr"), 2),
            ("若单笔风险预算 1%%，按该失效位对应仓位上限约 <b>%.1f%%</b>（研究算例，非指令）。" % rp["risk1_pos_pct"]) if rp.get("risk1_pos_pct") is not None else ""))
    h.append("<div class='small' style='margin-top:8px'>可交易性口径：研究信号在信号日收盘生成，执行按 <b>T+1 开盘价</b>；次日开盘涨停（主板 10%%、创业板/科创板 20%%、北交所 30%%、ST 5%%）或成交量≤0 视为不可成交；默认双边成本+滑点 %.2f%%（可调）。风险标记只作提示，不改变结论等级。</div></div>" % rk.get("cost_round_trip_pct", 0.15))

    h.append("<div class='card sec'><h2>数据与口径</h2><table><thead><tr><th>对象</th><th>日线</th><th>周线</th><th>30分钟</th></tr></thead><tbody>")
    for k, meta in (ctx.get("kline_meta") or {}).items():
        h.append("<tr><td><b>%s</b></td><td class='small'>%s</td><td class='small'>%s</td><td class='small'>%s</td></tr>" % (esc(k), esc(meta.get("day", "—")), esc(meta.get("week", "—")), esc(meta.get("30m", "—"))))
    h.append("</tbody></table><ul class='clean small' style='margin-top:10px'>")
    h.append("<li>缠论：structure_proxy（包含/分型/笔/线段代理/笔中枢/背驰/买卖点候选）；买卖点均为候选，不宣称 strict_chanlun。</li>")
    h.append("<li>道氏：dow_proxy（分形枢轴 HH/HL + 周线主趋势 + 均线排列 + 量价配合 + 次级折返）；波浪：wave_proxy（ZigZag 摆动段数 + 斐波那契回撤，主观性强、置信度低）。</li>")
    h.append("<li>威科夫：wyckoff_proxy；支撑压力：sr_proxy（分形枢轴聚类 + MA20/60/120 + 斐波那契 + 区间高低点）；筹码：chips_proxy（日线换手衰减三角形分布，换手率东财历史或流通股本估算）。</li>")
    h.append("<li>资金流：新浪分档推断（超大单+大单），非真实席位；缺失时降级 MFI/CMF/OBV 量价代理。游资：东财龙虎榜 + 买方席位（机构/北向/知名游资为席位名称经验归类；近60日未上榜按中性）。</li>")
    h.append("<li>情绪：东财涨停/炸板/跌停池最新快照（接口按最新交易日返回，不可历史回溯；阶段为经验规则，仅背景参考，不进入综合分）。事件：东财限售解禁日历（未来90天）。</li>")
    h.append("<li>行业分类：新浪49行业为主，F10行业板块兜底；北交所/港股无行业层。权重：维度先验 + 历史校准条件权重，维度内引擎静态权重由有效 IC 收缩确定。</li>")
    for nline in ctx.get("notes", []):
        h.append("<li>备注：%s</li>" % esc(nline))
    h.append("</ul></div>")

    h.append("<footer><b>免责声明：</b>本报告由规则化研究引擎自动生成，仅用于技术分析研究与学习交流，不构成任何证券投资建议或买卖指令，不承诺任何收益。技术结构存在主观性与失效风险，据此操作风险自负。<br>数据来源：腾讯行情接口、新浪财经（行业/资金流/F10/北交所K线）、东方财富（换手率历史、龙虎榜与席位、涨停池快照、限售解禁）。</footer>")
    h.append("</div></body></html>")
    return "\n".join(h)
