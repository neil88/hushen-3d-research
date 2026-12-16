#!/usr/bin/env python3
"""Markdown 研究报告渲染。"""
from __future__ import annotations

from datetime import datetime

import verdicts as vd
import weights
from report_common import (bias_cn, esc, num, phase_cn, signal_cn, signed, state_cn, yi, LAYER_CN,
                           THEORY_CN)

GRADE_DESC = {"A": "A（可跟踪）", "B": "B（待触发确认）", "C": "C（观察/中性）", "D": "D（风险提示/数据不足）"}


def _chan_md(title, c):
    if not c:
        return ["- **%s**：数据缺失" % title]
    out = ["- **%s**（%s，评分 %+d，置信 %d）：%s；主信号：**%s**" % (
        title, c.get("mode", "-"), c.get("score", 0), c.get("confidence", 0),
        state_cn(c.get("state")), signal_cn(c.get("primary_signal")))]
    lc = c.get("last_center")
    if lc:
        out.append("  - 最近中枢：zd=%.2f / zg=%.2f，gg=%.2f / dd=%.2f，区间 %s ~ %s，%d笔%s" % (
            lc["zd"], lc["zg"], lc["gg"], lc["dd"], lc["start_date"], lc["end_date"], lc["strokes"],
            "（已延伸）" if lc.get("extended") else ""))
    for s in c.get("signals", [])[:3]:
        out.append("  - 信号：%s（%s，强度 %+d）" % (s.get("desc", ""), s.get("type", ""), s.get("strength", 0)))
    dv = c.get("divergence")
    if dv:
        out.append("  - 背驰：%s（%s级，力度比 %.2f；比较 %s~%s 与 %s~%s）" % (
            dv.get("note", ""), "线段" if dv["level"] == "segment" else "笔", dv["force_ratio"],
            dv["move_a"]["start_date"], dv["move_a"]["end_date"], dv["move_b"]["start_date"], dv["move_b"]["end_date"]))
    inv = c.get("invalidation")
    if inv and inv.get("price") is not None:
        out.append("  - 失效位：%.2f（%s）" % (inv["price"], inv.get("basis", "")))
    if c.get("next_observation"):
        out.append("  - 观察点：%s" % c["next_observation"])
    return out


def _wyckoff_md(title, w):
    if not w:
        return ["- **%s**：数据缺失" % title]
    out = ["- **%s**（%s，评分 %+d，置信 %d）：**%s** — %s" % (
        title, w.get("mode", "-"), w.get("score", 0), w.get("confidence", 0), phase_cn(w.get("phase")), w.get("phase_desc", ""))]
    box = w.get("box")
    if box:
        out.append("  - 箱体：%.2f ~ %.2f（宽度 %.1f%%，前序趋势 %+.1f%%），量价配合 上涨/下跌日均量比 %s" % (
            box["low"], box["high"], box["width_pct"], w.get("prior_trend_pct", 0), num(w.get("vol_price_ratio"))))
    for ev in w.get("events", [])[:4]:
        out.append("  - 事件：%s（%s）" % (ev.get("desc", ""), ev.get("date", "")))
    inv = w.get("invalidation")
    if inv and inv.get("price") is not None:
        out.append("  - 失效位：%.2f（%s）" % (inv["price"], inv.get("basis", "")))
    if w.get("next_observation"):
        out.append("  - 观察点：%s" % w["next_observation"])
    return out


def _flow_md(title, f):
    if not f:
        return ["- **%s**：数据缺失" % title]
    mode = f.get("mode", "-")
    out = ["- **%s**（%s，评分 %+d，置信 %d）：%s" % (title, mode, f.get("score", 0), f.get("confidence", 0), bias_cn(f.get("bias")))]
    if mode in ("sina_fundflow", "sina_fundflow_aggregate"):
        out.append("  - 最新 %s：%s，近5日 %s，近10日 %s；10日净流入天数 %s/%s；连续净流入(出) %s 日" % (
            f.get("data_date", "-"), yi((f.get("netamount_latest") or 0) * 1e8), yi((f.get("net5") or 0) * 1e8),
            yi((f.get("net10") or 0) * 1e8), f.get("pos_days_10", "-"), 10, f.get("consec_days", "-")))
    ind = f.get("indicators")
    if ind:
        out.append("  - 量价代理指标：MFI14=%s，CMF20=%s，量比5=%s，OBV20日斜率=%s" % (
            num(ind.get("mfi14"), 1), num(ind.get("cmf20"), 3), num(ind.get("vol_ratio5")), num(ind.get("obv_slope20"))))
    for nline in f.get("notes", [])[:3]:
        out.append("  - 口径：%s" % nline)
    if f.get("next_observation"):
        out.append("  - 观察点：%s" % f["next_observation"])
    return out


def _layer_md(title, layer, extra_lines=None, layer_key="target"):
    out = ["### " + title, ""]
    if not layer:
        out.append("- 数据缺失/降级")
        return out
    if extra_lines:
        out.extend(extra_lines)
        out.append("")
    eng = layer.get("engines") or {}
    out.extend(_chan_md("缠论（日线）", eng.get("chan")))
    if eng.get("chan_week"):
        out.extend(_chan_md("缠论（周线）", eng.get("chan_week")))
    if eng.get("chan_30m"):
        out.extend(_chan_md("缠论（30分钟）", eng.get("chan_30m")))
    out.extend(_wyckoff_md("威科夫（日线）", eng.get("wyckoff")))
    out.extend(_flow_md("资金流", eng.get("fundflow")))
    v = vd.for_layer(layer, layer_key)
    out.append("- **本层分项结论**：" + "；".join(v[t]["headline"] for t in ("chan", "wyckoff", "fundflow")))
    if layer.get("degraded"):
        out.append("- 降级记录：" + "；".join(layer["degraded"]))
    out.append("")
    return out


def _verdict_section(ctx, res, layer_key):
    out = ["## 一、三理论分项结论", ""]
    vds = (res.get("verdicts") or {}).get(layer_key) or {}
    meta = [("chan", "1. 缠论结构结论", "缠论结构"),
            ("wyckoff", "2. 威科夫量价结论", "威科夫量价"),
            ("fundflow", "3. 资金流结论", "资金流")]
    for t, title, _ in meta:
        v = vds.get(t)
        out.append("### " + title)
        out.append("")
        if not v or not v.get("available"):
            out.append("- 数据缺失，未参与综合评分。")
            out.append("")
            continue
        out.append("**分项结论：%s**" % v["headline"])
        out.append("")
        out.append(v["text"])
        out.append("")
        if v.get("caveat"):
            out.append("> 口径：%s" % v["caveat"])
            out.append("")
    return out


def _weight_section(res):
    comp = res.get("composite") or {}
    con = res["conclusion"]
    out = ["## 二、综合结论与权重计算", ""]
    out.append("**综合结论：%s** ｜ 立场：%s ｜ 评级：%s" % (con["label"], con["stance"], GRADE_DESC.get(con.get("grade", "C"), con.get("grade"))))
    out.append("")
    if con.get("summary"):
        out.append(con["summary"])
        out.append("")
    wts = comp.get("weights") or {}
    if wts:
        out.append("| 引擎 | 原始评分 | 置信度 | 数据质量 | 基础权重 | 动态权重 | 加权贡献 |")
        out.append("|---|---|---|---|---|---|---|")
        for t in ("chan", "wyckoff", "fundflow"):
            if t in wts:
                w = wts[t]
                out.append("| %s | %+d | %d%% | %.2f | %.1f%% | **%.1f%%** | %+.1f |" % (
                    THEORY_CN[t], w["score"], w["confidence"], w["quality"],
                    w["base"] * 100, w["pct"], w["contrib"]))
            else:
                out.append("| %s | — | — | — | %.1f%% | 缺失 | — |" % (
                    THEORY_CN[t], (weights.base_weights().get(t, 0.0)) * 100))
        out.append("")
        out.append("- 动态权重 = 归一化（基础权重 × 置信度 × 数据质量）；综合分 = Σ 动态权重 × 原始评分；综合多空阈值 ±15（单引擎 ±20）。")
        out.append("- 数据质量：真实个股资金流 1.00；板块资金合计 0.85；量价代理 0.75；行业合成指数再乘 0.90。")
        if comp.get("regime"):
            out.append("- 市场状态：**%s**（基准收盘 vs MA60 且 20 日收益判定）；基础权重采用该状态的条件校准权重（先验收缩 + 限幅 20%%~50%%）。" % weights.REGIME_CN.get(comp["regime"], comp["regime"]))
        cal = weights.load_calibration()
        if cal:
            sm = cal.get("sample", {})
            out.append("- 基础权重来源：理论先验 %s 与历史校准 IC 权重收缩融合（λ=%.2f，限幅 20%%~50%%）；校准样本 %s 个截面 × %s 只标的 = %s 条记录（%s）。" % (
                "/".join("%.2f" % cal.get("prior", {}).get(t, 0) for t in ("chan", "wyckoff", "fundflow")),
                cal.get("shrinkage_lambda", 0), sm.get("dates", "-"), len(cal.get("symbols", [])), sm.get("samples", "-"),
                " ~ ".join(sm.get("window", []))))
            rw = (cal.get("regime_base_weights") or {}).get(comp.get("regime") or "")
            if rw:
                out.append("- 状态[%s]条件基础权重：缠论 %.1f%% / 威科夫 %.1f%% / 资金流 %.1f%%（该状态 %d 个截面，λ=%.2f；结果随状态变化，见 `references/weighting.md`）。" % (
                    weights.REGIME_CN.get(comp["regime"], comp["regime"]),
                    rw["base"]["chan"] * 100, rw["base"]["wyckoff"] * 100, rw["base"]["fundflow"] * 100,
                    rw.get("dates", 0), rw.get("lambda", 0)))
            m = cal.get("metrics", {})
            if "20" in m:
                cells = []
                for t in ("chan", "wyckoff", "fundflow"):
                    mt = m["20"].get(t, {})
                    cells.append("%s IC %s / 命中率 %s" % (
                        THEORY_CN[t], num(mt.get("ic_pooled"), 3),
                        ("%.1f%%" % (mt["hit_rate"] * 100)) if mt.get("hit_rate") is not None else "—"))
                out.append("- 20日前向校准：%s（样本期结论，不保证未来有效；详见 `references/weighting.md`）。" % "；".join(cells))
                rbs = []
                for t in ("chan", "wyckoff", "fundflow"):
                    mt = m["20"].get(t, {})
                    bs = mt.get("ic_cs_bootstrap") or {}
                    if bs:
                        rbs.append("%s 截面IC 95%%CI [%+.3f, %+.3f]，p(≤0)=%.2f；可执行口径扣费后命中率 %s" % (
                            THEORY_CN[t], bs.get("lo", 0), bs.get("hi", 0), bs.get("p_le0", 0),
                            ("%.1f%%" % (mt["exec_hit_rate"] * 100)) if mt.get("exec_hit_rate") is not None else "—"))
                if rbs:
                    out.append("- 稳健性检验（按日 block bootstrap，B=300；T+1 开盘买入并扣 %.2f%% 成本）：%s。" % (
                        cal.get("sample", {}).get("cost_round_trip_pct", 0.15), "；".join(rbs)))
        else:
            out.append("- 基础权重来源：未找到校准文件，回退理论先验（缠论 40% / 威科夫 30% / 资金流 30%）。")
        out.append("")
    return out


def render_markdown(ctx, res) -> str:
    name, code = ctx["name"], ctx["code"]
    con = res["conclusion"]
    comp = res.get("composite") or {}
    layer_key = "index" if ctx.get("is_index") else "target"
    out = []
    out.append("# %s（%s）三维四级研究简报" % (name, code))
    out.append("")
    out.append("> 数据截至 **%s**　|　生成时间 %s　|　市场状态 **%s**　|　研究口径：缠论结构 × 威科夫量价 × 资金流 × 四级传导" % (
        ctx.get("last_date", "-"), datetime.now().strftime("%Y-%m-%d %H:%M"),
        weights.REGIME_CN.get(ctx.get("regime"), ctx.get("regime") or "-")))
    out.append("> **免责声明：本报告为技术结构研究输出，不构成投资建议，不构成买卖指令，不承诺任何收益。**")
    out.append("")

    # 结论速览
    out.append("## 结论速览")
    out.append("")
    out.append("| 项目 | 内容 |")
    out.append("|---|---|")
    out.append("| 研究结论等级 | **%s** |" % con["label"])
    out.append("| 结论评级 | %s |" % GRADE_DESC.get(con.get("grade", "C"), con.get("grade")))
    out.append("| 立场（研究） | %s |" % con["stance"])
    if comp.get("score") is not None:
        out.append("| 加权综合分 | **%+.1f**（%s）｜权重 缠论 %.0f%% / 威科夫 %.0f%% / 资金流 %.0f%% |" % (
            comp["score"], bias_cn(comp.get("bias")),
            comp.get("weights", {}).get("chan", {}).get("pct", 0),
            comp.get("weights", {}).get("wyckoff", {}).get("pct", 0),
            comp.get("weights", {}).get("fundflow", {}).get("pct", 0)))
    else:
        out.append("| 加权综合分 | —（数据不足） |")
    out.append("| 三理论共振 | %s —— %s |" % (res["resonance"]["verdict"], res["resonance"]["detail"]))
    out.append("| 30分钟触发 | %s —— %s |" % ({"confirmed": "已确认", "unconfirmed": "未确认", "conflict": "方向冲突", "na": "不适用"}.get(res["trigger"]["status"], res["trigger"]["status"]), res["trigger"]["detail"]))
    for g in res["gates"]:
        out.append("| %s | %s —— %s |" % (g["gate"], {"pass": "通过", "fail": "未通过", "warn": "警示", "skipped": "豁免/缺失", "neutral": "中性"}.get(g["status"], g["status"]), g["detail"]))
    out.append("")
    if con.get("summary"):
        out.append("**一句话结论**：%s" % con["summary"])
        out.append("")
    if con.get("invalidation"):
        out.append("**失效位 / 风险线**")
        for x in con["invalidation"]:
            out.append("- %s" % x)
        out.append("")
    if con.get("next_observation"):
        out.append("**下一步观察点**")
        for x in con["next_observation"]:
            out.append("- %s" % x)
        out.append("")

    # 一、分项结论
    out.extend(_verdict_section(ctx, res, layer_key))
    # 二、综合结论与权重
    out.extend(_weight_section(res))

    # 共振矩阵
    out.append("## 三、共振矩阵（三理论 × 四级）")
    out.append("")
    out.append("| 层级 | 缠论结构 | 威科夫量价 | 资金流 | 层级加权综合 |")
    out.append("|---|---|---|---|---|")
    aggs = res.get("aggregates", {})
    for k in ("index", "industry", "leader", "target"):
        if k not in res["matrix"]:
            out.append("| %s | — | — | — | — |" % LAYER_CN[k])
            continue
        cells = res["matrix"][k]
        row = ["%s %s" % (bias_cn(cells[t]["bias"]) + " %+d" % cells[t]["score"], "（%s）" % cells[t]["tag"] if cells[t].get("tag") else "") if t in cells else "缺失" for t in ("chan", "wyckoff", "fundflow")]
        ag = aggs.get(k, {})
        out.append("| %s | %s | %s | %s | %s |" % (LAYER_CN[k], row[0], row[1], row[2], bias_cn(ag.get("bias")) + (" %+.1f" % ag["score"] if ag.get("score") is not None else "")))
    out.append("")

    # 逐级
    out.append("## 四、逐级分析")
    out.append("")
    layers = ctx.get("layers", {})
    # 指数
    idx = layers.get("index") or {}
    out.extend(_layer_md("① 指数层：%s（%s）" % (idx.get("name", "-"), idx.get("code", "-")), idx,
                         ["- 基准角色：%s" % ("目标本身为指数" if ctx.get("is_index") else "市场基准，决定环境门")],
                         layer_key="index"))
    if ctx.get("is_index"):
        out.append("> 输入为指数本身，研究到指数层结束。")
    else:
        ind = ctx.get("industry") or {}
        ind_layer = layers.get("industry")
        if ind_layer:
            extra = [
                "- 行业：**%s**（来源 %s，成分 %d 只，龙头口径 %s）" % (ind.get("name", "-"), ind.get("source", "-"), ind.get("members_count", 0), ind.get("leader_basis", "-")),
                "- 行业相对强度：20日超额 %s，60日超额 %s（相对基准 %s）" % (signed(ind.get("rs_20"), 2, "%"), signed(ind.get("rs_60"), 2, "%"), ctx["benchmark"]["name"]),
            ]
            if ind.get("leaders"):
                extra.append("- 行业前3（%s）：%s" % (ind.get("leader_basis", "市值"), "、".join("%s(%s)" % (x["name"], x["code6"]) for x in ind["leaders"])))
            bd = ind.get("breadth") or {}
            if bd:
                extra.append("- 行业宽度：上涨 %s / 下跌 %s（共 %s 只，%.1f%% 上涨），中位数涨跌 %+.2f%%%s；已剔除 ST/停牌 %s 只后合成代理" % (
                    bd.get("up", "-"), bd.get("down", "-"), bd.get("n", "-"), bd.get("up_pct", 0.0),
                    bd.get("median_pct", 0.0),
                    ("，前5成交额占比 %.1f%%" % bd["top5_amount_share"]) if bd.get("top5_amount_share") is not None else "",
                    ind.get("filtered_st_suspended", 0)))
            extra.append("- 说明：行业层引擎基于前10只成分等权合成的代理指数；资金流为前10只成分主力净额合计")
            out.extend(_layer_md("② 行业层：%s（代理指数）" % ind.get("name", "-"), ind_layer, extra, layer_key="industry"))
        else:
            out.append("### ② 行业层")
            out.append("")
            out.append("- 降级：%s" % (ind.get("reason") or "行业数据不可得"))
            out.append("")

        ldr = layers.get("leader")
        if ldr:
            extra = ["- 龙头：**%s（%s）**%s" % (ldr.get("name", "-"), ldr.get("code", "-"), "（标的同时为行业龙头，与标的层合并）" if ldr.get("is_target") else "")]
            out.extend(_layer_md("③ 龙头层：%s" % ldr.get("name", "-"), ldr, extra, layer_key="leader"))
        else:
            out.append("### ③ 龙头层")
            out.append("")
            out.append("- 降级：行业层缺失，龙头层不展开")
            out.append("")

        tgt = layers.get("target") or {}
        extra = ["- 标的：**%s（%s）**，市场 %s，基准 %s" % (tgt.get("name", "-"), tgt.get("code", "-"), ctx.get("market", "-"), ctx["benchmark"]["name"])]
        rs = ctx.get("rs_target") or {}
        if rs:
            extra.append("- 相对基准强度：20日超额 %s，60日超额 %s" % (signed(rs.get("rs_20"), 2, "%"), signed(rs.get("rs_60"), 2, "%")))
        out.extend(_layer_md("④ 标的层：%s" % tgt.get("name", "-"), tgt, extra, layer_key="target"))

    # 风险与可交易性
    out.append("## 五、风险与可交易性")
    out.append("")
    rk = ctx.get("risk") or {}
    flags = rk.get("flags") or []
    if flags:
        for f in flags:
            out.append("- **[%s] %s**" % ({"high": "高", "medium": "中", "low": "低"}.get(f.get("level"), f.get("level", "-")), f.get("text", "")))
    else:
        out.append("- 规则化风险标记：未触发（ST/次新/停牌滞后/涨跌停/跳空/异常放量）。")
    out.append("- 可交易性口径：研究信号在信号日收盘生成，现实执行按 **T+1 开盘价** 买入；次日开盘涨停（主板 10%%、创业板/科创板 20%%、北交所 30%%、ST 5%%）或成交量≤0 视为按开盘价**不可成交**；默认双边成本+滑点 %.2f%%（`risk.COST_ROUND_TRIP_PCT`，可按实际费率调整）。" % rk.get("cost_round_trip_pct", 0.15))
    out.append("- 说明：风险标记只作提示，不改变结论等级；ST/次新/停牌等标的的结构统计意义较弱，应单独看待。")
    out.append("")

    # 数据与口径
    out.append("## 六、数据与口径")
    out.append("")
    out.append("| 对象 | 日线 | 周线 | 30分钟 |")
    out.append("|---|---|---|---|")
    for k, meta in (ctx.get("kline_meta") or {}).items():
        out.append("| %s | %s | %s | %s |" % (k, meta.get("day", "—"), meta.get("week", "—"), meta.get("30m", "—")))
    out.append("")
    out.append("- 缠论口径：固定为 `structure_proxy`（包含/分型/笔为规则实现，线段为笔序列分型代理，中枢为三笔重叠，背驰为同向笔或线段代理力度对比）；买卖点均为**候选**，不宣称 strict_chanlun。")
    out.append("- 威科夫口径：`wyckoff_proxy`（箱体+前序趋势+量价事件规则判定阶段，Spring/UTAD 为阈值规则代理）。")
    out.append("- 资金流口径：新浪个股资金流为按单笔金额分档的推断值（超大单+大单），非真实席位；港股/北交所（如数据不可得）降级为 MFI/CMF/OBV 量价代理；指数层资金流为量价代理。")
    out.append("- 行业分类：新浪49行业为主；未收录个股使用新浪F10行业板块（同行业个股可能有噪声）；北交所/港股无行业层。")
    out.append("- 权重口径：基础权重来自理论先验与历史校准的收缩融合，再按引擎置信度与数据质量动态调整；样本期校准结果不代表未来，不构成收益承诺。")
    if ctx.get("notes"):
        for n in ctx["notes"]:
            out.append("- 备注：%s" % n)
    out.append("")

    out.append("## 七、免责声明")
    out.append("")
    out.append("本报告由规则化研究引擎自动生成，仅用于技术分析研究与学习交流，不构成任何证券投资建议或买卖指令，不承诺任何收益。技术结构存在主观性与失效风险，据此操作风险自负。")
    out.append("")
    return "\n".join(out)
