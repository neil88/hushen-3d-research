#!/usr/bin/env python3
"""HTML 研究报告渲染（自包含，SVG 图表由纯 Python 拼接，无外部依赖）。"""
from __future__ import annotations

from datetime import datetime

import verdicts as vd
import weights
from report_common import (bias_cn, chan_line, esc, num, phase_cn, signal_cn, signed, state_cn, yi, THEORY_CN,
                           STATE_CN, SIGNAL_CN, PHASE_CN)

SHORT_SIG = {"third_buy_candidate": "三买", "third_sell_candidate": "三卖", "first_buy_candidate": "一买",
             "first_sell_candidate": "一卖", "second_buy_candidate": "二买", "second_sell_candidate": "二卖"}

CSS = """
:root{--ink:#1b2734;--sub:#5b6b7c;--line:#e2e8f0;--bg:#f3f5f8;--card:#ffffff;--accent:#1f3a5f;
--up:#c0392b;--up-bg:#fbe9e7;--down:#1e8449;--down-bg:#e6f4ea;--flat:#5b6673;--flat-bg:#eef1f5;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.65}
.wrap{max-width:1120px;margin:0 auto;padding:24px 20px 48px}
.hero{display:flex;justify-content:space-between;gap:18px;align-items:flex-end;background:linear-gradient(135deg,#1f3a5f,#2c5282);color:#fff;border-radius:16px;padding:26px 28px}
.hero .kicker{font-size:12px;letter-spacing:.12em;opacity:.8}
.hero h1{margin:6px 0 6px;font-size:28px;font-weight:700}
.hero h1 span{font-size:15px;font-weight:500;opacity:.8;margin-left:8px}
.hero .meta{font-size:12.5px;opacity:.86}
.badge-box{text-align:right;min-width:220px}
.badge-label{font-size:12px;opacity:.8;margin-bottom:6px}
.badge{display:inline-block;padding:7px 16px;border-radius:999px;font-size:17px;font-weight:700;background:#fff;color:#1f3a5f}
.badge.up{color:#b3261e}.badge.down{color:#1e7a45}.badge.warn{color:#9a5b00}.badge.flat{color:#425466}
.stance{font-size:12.5px;opacity:.9;margin-top:8px}
.cards{display:grid;gap:14px;margin-top:16px}
.grid4{grid-template-columns:repeat(4,1fr)}.grid2{grid-template-columns:1.35fr 1fr}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.card h2{font-size:15px;margin:0 0 12px;font-weight:700;color:var(--accent);letter-spacing:.02em}
.card h3{font-size:14px;margin:0 0 8px}
.kpi .k{font-size:12px;color:var(--sub)}.kpi .v{font-size:19px;font-weight:700;margin-top:4px}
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
.eng .en{width:74px;flex:0 0 74px;color:var(--sub)}
.eng .tag{color:var(--sub);word-break:break-all}
.gate-pass{color:var(--up);font-weight:600}.gate-fail{color:var(--down);font-weight:600}
.gate-warn{color:#9a5b00;font-weight:600}.gate-skip{color:var(--sub)}
.bar-row{display:flex;align-items:center;gap:8px;margin:5px 0;font-size:12.5px}
.bar-row .nm{width:74px;flex:0 0 74px;color:var(--sub)}
.bar{flex:1;height:7px;border-radius:4px;background:#eef1f5;position:relative;overflow:hidden}
.bar i{position:absolute;top:0;bottom:0;border-radius:4px}
.bar i.up{left:50%;background:var(--up)}.bar i.down{right:50%;background:var(--down)}
footer{margin-top:22px;font-size:12px;color:var(--sub);line-height:1.8}
.note-box{border-left:3px solid #2c5282;background:#f5f8fc;padding:10px 14px;border-radius:0 8px 8px 0;font-size:13px}
@media (max-width:900px){.grid4{grid-template-columns:repeat(2,1fr)}.grid2{grid-template-columns:1fr}.hero{flex-direction:column;align-items:flex-start}.badge-box{text-align:left}}
.verdicts{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.verdict{border:1px solid var(--line);border-radius:10px;padding:14px 16px;background:#fbfcfd}
.verdict .vh{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;font-weight:700;color:var(--accent);font-size:13.5px}
.verdict p{margin:4px 0 0;font-size:12.8px;line-height:1.75;color:#334155}
.verdict .cav{font-size:11.5px;color:var(--sub);margin-top:8px;border-top:1px dashed var(--line);padding-top:6px;line-height:1.6}
.wrow{display:grid;grid-template-columns:96px 1fr 200px;gap:10px;align-items:center;font-size:12.5px;margin:7px 0}
.wbar{height:9px;background:#eef1f5;border-radius:5px;position:relative;overflow:hidden}
.wbar i{position:absolute;left:0;top:0;bottom:0;border-radius:5px;background:linear-gradient(90deg,#2c5282,#5b8def)}
.grade{display:inline-block;font-size:22px;font-weight:800;color:var(--accent);margin-right:8px;vertical-align:middle}
@media (max-width:900px){.verdicts{grid-template-columns:1fr}.wrow{grid-template-columns:84px 1fr 150px}}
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
    d2i = {d: i for i, d in enumerate(dates)}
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
    # 网格与价格标签
    for k in range(5):
        p = minp + (maxp - minp) * k / 4.0
        yy = y(p)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e5eaf0" stroke-width="0.8"/>' % (left, yy, width - right, yy))
        out.append('<text x="%d" y="%.1f" font-size="11" fill="#7b8794" text-anchor="end">%.2f</text>' % (left - 6, yy + 4, p))
    # 日期标签
    for idx in (0, n // 4, n // 2, 3 * n // 4, n - 1):
        out.append('<text x="%.1f" y="%d" font-size="11" fill="#7b8794" text-anchor="middle">%s</text>' % (x(idx), top + ph + 16, esc(dates[idx][5:] if len(dates[idx]) > 10 else dates[idx][5:])))
    # 中枢矩形
    for c in centers:
        i0 = d2i.get(str(c["start_date"])[:10], 0)
        i1 = d2i.get(str(c["end_date"])[:10], n - 1)
        x0 = x(max(0, i0 - 0.5)); x1 = x(min(n - 1, i1 + 0.5))
        y0 = y(c["zg"]); y1 = y(c["zd"])
        if x1 <= x0:
            x1 = x0 + 2
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#f0b429" fill-opacity="0.16" stroke="#b7791f" stroke-width="1" stroke-dasharray="4 3"><title>中枢 zd=%.2f zg=%.2f</title></rect>' % (x0, y0, x1 - x0, max(1.0, y1 - y0), c["zd"], c["zg"]))
        out.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="#8a5a00">中枢 %.1f~%.1f</text>' % (x0 + 3, max(10, y0 - 4), c["zd"], c["zg"]))
    # 蜡烛
    cw = max(1.6, pw / n * 0.6)
    for i, b in enumerate(bars):
        up = b["close"] >= b["open"]
        col = "#c0392b" if up else "#1e8449"
        cx = x(i)
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1"/>' % (cx, y(b["high"]), cx, y(b["low"]), col))
        yo, yc = y(b["open"]), y(b["close"])
        yt, yb = min(yo, yc), max(yo, yc)
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (cx - cw / 2, yt, cw, max(1.0, yb - yt), col))
    # 笔
    for s in strokes:
        i0 = d2i.get(str(s["start_date"])[:10])
        i1 = d2i.get(str(s["end_date"])[:10])
        if i0 is None or i1 is None:
            continue
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#1f3a5f" stroke-width="1.5" stroke-opacity="0.85"/>' % (x(i0), y(s["start_price"]), x(i1), y(s["end_price"])))
    # 买卖点标记
    for m in markers:
        i = d2i.get(str(m["date"])[:10])
        if i is None:
            continue
        col = "#c0392b" if m.get("side") == "buy" else "#1e8449"
        cx, cy = x(i), y(m["price"])
        out.append('<circle cx="%.1f" cy="%.1f" r="5" fill="%s" stroke="#fff" stroke-width="1.5"><title>%s</title></circle>' % (cx, cy, col, esc(m.get("type", ""))))
        lab = SHORT_SIG.get(m.get("type", ""), "")
        if lab:
            ly = cy - 10 if m.get("side") == "buy" else cy + 16
            out.append('<text x="%.1f" y="%.1f" font-size="11" font-weight="600" fill="%s" text-anchor="middle">%s</text>' % (cx, ly, col, lab))
    # 成交量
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


def _eng_rows(layer):
    eng = layer.get("engines") or {}
    rows = []
    c = eng.get("chan")
    if c:
        tag = "%s / %s" % (state_cn(c.get("state")), signal_cn(c.get("primary_signal")))
        rows.append('<div class="eng"><span class="en">缠论结构</span>%s<span class="tag">%+d · %s</span></div>' % (_chip(c.get("bias")), c.get("score", 0), esc(tag)))
    w = eng.get("wyckoff")
    if w:
        rows.append('<div class="eng"><span class="en">威科夫量价</span>%s<span class="tag">%+d · %s</span></div>' % (_chip(w.get("bias")), w.get("score", 0), esc(phase_cn(w.get("phase")))))
    f = eng.get("fundflow")
    if f:
        if f.get("mode") == "sina_fundflow":
            tag = "主力 5日 %+.2f 亿" % (f.get("net5") or 0.0)
        elif f.get("mode") == "sina_fundflow_aggregate":
            tag = "成分合计 5日 %+.2f 亿" % (f.get("net5") or 0.0)
        else:
            tag = "量价代理（MFI/CMF/OBV）"
        rows.append('<div class="eng"><span class="en">资金流</span>%s<span class="tag">%+d · %s</span></div>' % (_chip(f.get("bias")), f.get("score", 0), esc(tag)))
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
    blocks = [_verdict_html("1. 缠论结构结论", vds.get("chan")),
              _verdict_html("2. 威科夫量价结论", vds.get("wyckoff")),
              _verdict_html("3. 资金流结论", vds.get("fundflow"))]
    return "<div class='verdicts'>%s</div>" % "".join(blocks)


def _weight_html(res):
    comp = res.get("composite") or {}
    con = res["conclusion"]
    out = ["<div class='card sec'><h2>综合结论与权重计算</h2>"]
    out.append("<div class='note-box'><span class='grade'>%s</span><b>%s</b>　立场：%s</div>" % (
        esc(con.get("grade", "C")), esc(con["label"]), esc(con["stance"])))
    if con.get("summary"):
        out.append("<p class='small' style='margin:10px 0 4px'>%s</p>" % esc(con["summary"]))
    wts = comp.get("weights") or {}
    if wts:
        out.append("<h3 style='margin-top:12px'>动态权重与加权贡献</h3>")
        for t in ("chan", "wyckoff", "fundflow"):
            if t in wts:
                w = wts[t]
                out.append("<div class='wrow'><b>%s</b><div class='wbar'><i style='width:%.1f%%'></i></div><span class='small'>%+d × %.1f%% = %+.1f（置信 %d%% · 质量 %.2f）</span></div>" % (
                    THEORY_CN[t], w["pct"], w["score"], w["pct"], w["contrib"], w["confidence"], w["quality"]))
            else:
                out.append("<div class='wrow'><b>%s</b><div class='wbar'></div><span class='small'>缺失（不参与归一）</span></div>" % THEORY_CN[t])
        out.append("<div class='small' style='margin-top:8px'>公式：动态权重 = 归一化（基础权重 × 置信度 × 数据质量）；综合分 = Σ 动态权重 × 原始评分；综合多空阈值 ±15。数据质量：真实个股资金流 1.00 / 板块资金合计 0.85 / 量价代理 0.75，行业合成指数再乘 0.90。</div>")
        cal = weights.load_calibration()
        if cal:
            sm = cal.get("sample", {})
            m20 = (cal.get("metrics") or {}).get("20", {})
            ics = "；".join("%s IC %s / 命中率 %s" % (
                THEORY_CN[t], num((m20.get(t) or {}).get("ic_pooled"), 3),
                ("%.1f%%" % (m20[t]["hit_rate"] * 100)) if m20.get(t, {}).get("hit_rate") is not None else "—") for t in ("chan", "wyckoff", "fundflow"))
            out.append("<div class='small' style='margin-top:4px'>基础权重来源：理论先验 %s 与历史校准收缩融合（λ=%.2f，限幅 20%%~50%%）；校准样本 %s 个截面 × %s 只标的 = %s 条记录（%s）。20日前向：%s。</div>" % (
                " / ".join("%.2f" % cal.get("prior", {}).get(t, 0) for t in ("chan", "wyckoff", "fundflow")),
                cal.get("shrinkage_lambda", 0), sm.get("dates", "-"), len(cal.get("symbols", [])), sm.get("samples", "-"),
                " ~ ".join(sm.get("window", [])), esc(ics)))
            rw = (cal.get("regime_base_weights") or {}).get(comp.get("regime") or "")
            if rw:
                out.append("<div class='small' style='margin-top:4px'>当前市场状态：<b>%s</b>；条件基础权重 缠论 %.1f%% / 威科夫 %.1f%% / 资金流 %.1f%%（该状态 %d 个截面，λ=%.2f）。</div>" % (
                    esc(weights.REGIME_CN.get(comp["regime"], comp["regime"])),
                    rw["base"]["chan"] * 100, rw["base"]["wyckoff"] * 100, rw["base"]["fundflow"] * 100,
                    rw.get("dates", 0), rw.get("lambda", 0)))
            rb = []
            for t in ("chan", "wyckoff", "fundflow"):
                mt = m20.get(t) or {}
                bs = mt.get("ic_cs_bootstrap") or {}
                if bs:
                    rb.append("%s 95%%CI [%+.3f, %+.3f]，p(≤0)=%.2f；T+1扣费后命中 %s" % (
                        THEORY_CN[t], bs.get("lo", 0), bs.get("hi", 0), bs.get("p_le0", 0),
                        ("%.1f%%" % (mt["exec_hit_rate"] * 100)) if mt.get("exec_hit_rate") is not None else "—"))
            if rb:
                out.append("<div class='small' style='margin-top:4px'>稳健性（按日 bootstrap，B=300；T+1 开盘买入并扣 %.2f%% 成本）：%s。</div>" % (
                    sm.get("cost_round_trip_pct", 0.15), esc("；".join(rb))))
        out.append("</div>")
    return "".join(out)


def render_html(ctx, res) -> str:
    con = res["conclusion"]
    comp = res.get("composite") or {}
    layer_key = "index" if ctx.get("is_index") else "target"
    name, code = ctx["name"], ctx["code"]
    label = con["label"]
    bcls = "up" if ("可跟踪" in label or "强共振" in label and "偏空" not in label) else ("down" if "空头" in label else ("warn" if ("观察" in label or "降级" in label or "分歧" in label) else "flat"))
    layers = ctx.get("layers", {})
    bench = ctx["benchmark"]
    ind = ctx.get("industry") or {}
    h = []
    h.append('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">')
    h.append("<title>%s（%s）三维四级研究简报</title><style>%s</style></head><body><div class='wrap'>" % (esc(name), esc(code), CSS))

    # hero
    h.append("<header class='hero'><div><div class='kicker'>三维四级研究简报 · 技术结构研究 · 不构成投资建议</div>")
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

    # KPI 卡片
    gates = {g["gate"]: g for g in res["gates"]}
    k1 = res["resonance"]
    k2 = res["trigger"]
    k3 = gates.get("环境门", {})
    k4 = gates.get("行业门", {})
    h.append("<div class='cards grid4'>")
    h.append("<div class='card kpi'><div class='k'>三理论共振</div><div class='v'>%s</div><div class='s'>%s</div></div>" % (esc(k1["verdict"]), esc(k1["detail"])))
    h.append("<div class='card kpi'><div class='k'>30分钟触发</div><div class='v'>%s</div><div class='s'>%s</div></div>" % (
        {"confirmed": "已确认", "unconfirmed": "未确认", "conflict": "方向冲突", "na": "不适用"}.get(k2["status"], k2["status"]), esc(k2["detail"])))
    h.append("<div class='card kpi'><div class='k'>环境门（指数）</div><div class='v'>%s</div><div class='s'>%s</div></div>" % (
        {"pass": "通过", "fail": "未通过", "skipped": "豁免/缺失"}.get(k3.get("status"), k3.get("status", "-")), esc(k3.get("detail", ""))))
    h.append("<div class='card kpi'><div class='k'>行业门</div><div class='v'>%s</div><div class='s'>%s</div></div>" % (
        {"pass": "通过", "fail": "未通过", "skipped": "豁免/缺失"}.get(k4.get("status"), k4.get("status", "-")), esc(k4.get("detail", ""))))
    h.append("</div>")

    # 失效位与观察点
    h.append("<div class='cards grid2'>")
    h.append("<div class='card'><h2>结论说明 · 失效位 · 下一步观察</h2>")
    h.append("<div class='note-box'>%s　立场：%s。共振判定：%s。%s</div>" % (esc(label), esc(con["stance"]), esc(k1["verdict"]),
             ("　触发：" + esc(k2["detail"])) if k2.get("detail") else ""))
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
    # 门控表
    h.append("<div class='card'><h2>四道门控</h2><table><thead><tr><th>门</th><th>结果</th><th>说明</th></tr></thead><tbody>")
    cls = {"pass": "gate-pass", "fail": "gate-fail", "warn": "gate-warn"}
    for g in res["gates"]:
        h.append("<tr><td><b>%s</b></td><td class='%s'>%s</td><td class='small'>%s</td></tr>" % (
            esc(g["gate"]), cls.get(g["status"], "gate-skip"),
            {"pass": "通过", "fail": "未通过", "warn": "警示", "skipped": "豁免/缺失", "neutral": "中性"}.get(g["status"], g["status"]), esc(g["detail"])))
    h.append("</tbody></table></div></div>")

    # 三理论分项结论
    h.append("<div class='card sec'><h2>三理论分项结论</h2>")
    h.append("<div class='small' style='margin-bottom:10px'>以下三段为各理论独立结论，随后按权重合议；三段均只做技术结构研究，不构成投资建议。</div>")
    h.append(_verdicts_html(res, layer_key))
    h.append("</div>")

    # 综合结论与权重
    h.append(_weight_html(res))

    # 共振矩阵
    h.append("<div class='card sec'><h2>共振矩阵（三理论 × 四级）</h2><table><thead><tr><th>层级</th><th>缠论结构</th><th>威科夫量价</th><th>资金流</th><th>层级综合</th></tr></thead><tbody>")
    ag = res.get("aggregates", {})
    for k in ("index", "industry", "leader", "target"):
        if k not in res["matrix"]:
            h.append("<tr><td><b>%s</b></td><td colspan='4' class='small'>缺失 / 降级</td></tr>" % esc({"index": "① 指数", "industry": "② 行业", "leader": "③ 龙头", "target": "④ 标的"}[k]))
            continue
        cells = res["matrix"][k]
        tds = []
        for t in ("chan", "wyckoff", "fundflow"):
            if t in cells:
                c = cells[t]
                tds.append("<td>%s <b>%+d</b><div class='small'>%s</div></td>" % (_chip(c["bias"]), c["score"], esc(c.get("tag", ""))))
            else:
                tds.append("<td class='small'>缺失</td>")
        a = ag.get(k, {})
        h.append("<tr><td><b>%s</b></td>%s<td>%s <b>%s</b></td></tr>" % (
            esc({"index": "① 指数", "industry": "② 行业", "leader": "③ 龙头", "target": "④ 标的"}[k]), "".join(tds),
            _chip(a.get("bias")), ("%+.1f" % a["score"]) if a.get("score") is not None else "—"))
    h.append("</tbody></table></div>")

    # 标的 K 线图
    tgt = layers.get("target") or layers.get("index") or {}
    tchan = (tgt.get("engines") or {}).get("chan")
    h.append("<div class='card sec'><h2>%s（%s）缠论结构图 · 近120根日K（前复权）</h2>" % (esc(tgt.get("name", name)), esc(tgt.get("code", code))))
    h.append("<div class='legend'><span><i style='background:#c0392b'></i>阳线 / 偏多</span><span><i style='background:#1e8449'></i>阴线 / 偏空</span><span><i style='background:#1f3a5f'></i>笔</span><span><i style='background:#f0b429;opacity:.55;border:1px dashed #b7791f'></i>笔中枢（zd~zg）</span><span>● 买卖点候选标记</span></div>")
    h.append("<div class='chart-wrap'>%s</div>" % (_svg_kline(tchan.get("chart", {})) if tchan else "<p class='small'>无结构图数据</p>"))
    h.append("<div class='small'>注：K线、笔、中枢、背驰均为规则化 `structure_proxy` 口径输出；图中买卖点为候选标记，不构成买卖指令。</div></div>")

    # 标的资金流图
    tflow = (tgt.get("engines") or {}).get("fundflow") or {}
    flows = (tflow.get("chart") or {}).get("flows") or []
    h.append("<div class='card sec'><h2>标的资金流 · 近12个交易日主力净额（亿元）</h2>")
    h.append("<div class='chart-wrap'>%s</div>" % _svg_flows(flows))
    for nl in tflow.get("notes", [])[:3]:
        h.append("<div class='small'>· %s</div>" % esc(nl))
    h.append("</div>")

    # 四级卡片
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
        sub = ""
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
        h.append("<div class='small' style='margin-top:6px'><b>本层分项结论：</b>%s</div>" % "；".join(esc(lv[t]["headline"]) for t in ("chan", "wyckoff", "fundflow")))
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
                    ("%.1f" % bd["top5_amount_share"]) if bd.get("top5_amount_share") is not None else "-",
                    ind.get("filtered_st_suspended", 0))
            h.append("<div class='small' style='margin-top:6px'>%s</div>" % esc(extra))
        h.append("</div>")
    h.append("</div></div>")

    # 标的引擎细节
    h.append("<div class='card sec'><h2>标的层引擎细节</h2>")
    eng = (tgt.get("engines") or {})
    c = eng.get("chan")
    if c:
        h.append("<h3>缠论结构（日线）</h3><ul class='clean'>")
        h.append("<li>状态：<b>%s</b>；主信号：<b>%s</b>；评分 %+d，置信 %d%%；口径 %s</li>" % (esc(state_cn(c.get("state"))), esc(signal_cn(c.get("primary_signal"))), c.get("score", 0), c.get("confidence", 0), esc(c.get("mode", "-"))))
        lc = c.get("last_center")
        if lc:
            h.append("<li>最近中枢：zd=%.2f / zg=%.2f，gg=%.2f / dd=%.2f，区间 %s ~ %s，%d 笔%s</li>" % (lc["zd"], lc["zg"], lc["gg"], lc["dd"], esc(lc["start_date"]), esc(lc["end_date"]), lc["strokes"], "（已延伸）" if lc.get("extended") else ""))
        for s in c.get("signals", [])[:3]:
            h.append("<li>信号：%s <span class='small'>(%s，强度 %+d)</span></li>" % (esc(s.get("desc", "")), esc(s.get("type", "")), s.get("strength", 0)))
        dv = c.get("divergence")
        if dv:
            h.append("<li>背驰：%s（力度比 %.2f；比较 %s~%s 与 %s~%s）</li>" % (esc(dv.get("note", "")), dv["force_ratio"], esc(dv["move_a"]["start_date"]), esc(dv["move_a"]["end_date"]), esc(dv["move_b"]["start_date"]), esc(dv["move_b"]["end_date"])))
        if c.get("next_observation"):
            h.append("<li>观察点：%s</li>" % esc(c["next_observation"]))
        h.append("</ul>")
    c30 = eng.get("chan_30m")
    if c30:
        h.append("<h3 style='margin-top:10px'>缠论结构（30分钟）</h3><ul class='clean'><li>状态：%s；主信号：%s；评分 %+d，置信 %d%%</li>%s</ul>" % (
            esc(state_cn(c30.get("state"))), esc(signal_cn(c30.get("primary_signal"))), c30.get("score", 0), c30.get("confidence", 0),
            ("<li>观察点：" + esc(c30.get("next_observation", "")) + "</li>")))
    w = eng.get("wyckoff")
    if w:
        h.append("<h3 style='margin-top:10px'>威科夫量价</h3><ul class='clean'>")
        h.append("<li>阶段：<b>%s</b> — %s；评分 %+d；口径 %s</li>" % (esc(phase_cn(w.get("phase"))), esc(w.get("phase_desc", "")), w.get("score", 0), esc(w.get("mode", "-"))))
        b = w.get("box")
        if b:
            h.append("<li>箱体：%.2f ~ %.2f（宽度 %.1f%%，前序趋势 %+.1f%%）</li>" % (b["low"], b["high"], b["width_pct"], w.get("prior_trend_pct", 0)))
        for ev in w.get("events", [])[:4]:
            h.append("<li>%s <span class='small'>(%s)</span></li>" % (esc(ev.get("desc", "")), esc(ev.get("date", ""))))
        h.append("</ul>")
    f = eng.get("fundflow")
    if f:
        h.append("<h3 style='margin-top:10px'>资金流</h3><ul class='clean'>")
        h.append("<li>口径：%s；评分 %+d；置信 %d%%</li>" % (esc(f.get("mode", "-")), f.get("score", 0), f.get("confidence", 0)))
        for nl in f.get("notes", [])[:4]:
            h.append("<li>%s</li>" % esc(nl))
        h.append("</ul>")
    h.append("</div>")

    # 风险与可交易性
    rk = ctx.get("risk") or {}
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
    h.append("<div class='small' style='margin-top:8px'>可交易性口径：研究信号在信号日收盘生成，执行按 <b>T+1 开盘价</b>；次日开盘涨停（主板 10%%、创业板/科创板 20%%、北交所 30%%、ST 5%%）或成交量≤0 视为不可成交；默认双边成本+滑点 %.2f%%（可调）。风险标记只作提示，不改变结论等级。</div></div>" % rk.get("cost_round_trip_pct", 0.15))

    # 数据与口径
    h.append("<div class='card sec'><h2>数据与口径</h2><table><thead><tr><th>对象</th><th>日线</th><th>周线</th><th>30分钟</th></tr></thead><tbody>")
    for k, meta in (ctx.get("kline_meta") or {}).items():
        h.append("<tr><td><b>%s</b></td><td class='small'>%s</td><td class='small'>%s</td><td class='small'>%s</td></tr>" % (esc(k), esc(meta.get("day", "—")), esc(meta.get("week", "—")), esc(meta.get("30m", "—"))))
    h.append("</tbody></table><ul class='clean small' style='margin-top:10px'>")
    h.append("<li>缠论：固定 structure_proxy（包含/分型/笔规则实现；线段=笔序列分型代理；中枢=三笔重叠；背驰=同向笔/线段代理力度对比）；买卖点均为候选，不宣称 strict_chanlun。</li>")
    h.append("<li>威科夫：wyckoff_proxy（箱体+前序趋势+量价事件规则判定阶段）。</li>")
    h.append("<li>资金流：新浪个股资金流为按单笔金额分档推断值（超大单+大单），非真实席位；港股/数据不可得时降级为 MFI/CMF/OBV 量价代理。</li>")
    h.append("<li>行业分类：新浪49行业为主，F10行业板块兜底（同行业个股可能有噪声）；北交所/港股无行业层。</li>")
    for nline in ctx.get("notes", []):
        h.append("<li>备注：%s</li>" % esc(nline))
    h.append("</ul></div>")

    h.append("<footer><b>免责声明：</b>本报告由规则化研究引擎自动生成，仅用于技术分析研究与学习交流，不构成任何证券投资建议或买卖指令，不承诺任何收益。技术结构存在主观性与失效风险，据此操作风险自负。<br>数据来源：腾讯行情接口（fqkline / mkline / 实时快照）、新浪财经（行业列表、资金流、F10 行业、北交所K线）。</footer>")
    h.append("</div></body></html>")
    return "\n".join(h)
