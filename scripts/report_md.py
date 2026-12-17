#!/usr/bin/env python3
"""Markdown 研究报告渲染（v1.5：三维九引擎）。"""
from __future__ import annotations

from datetime import datetime

import verdicts as vd
import weights
from report_common import (bias_cn, num, phase_cn, signal_cn, signed, state_cn, yi, LAYER_CN, THEORY_CN)

GRADE_DESC = {"A": "A（可跟踪）", "B": "B（待触发确认）", "C": "C（观察/中性）", "D": "D（风险提示/数据不足）"}
ENGINE_ORDER = ("chan", "dow", "wave", "wyckoff", "sr", "chips", "fundflow", "hotmoney")
DIM_ORDER = weights.DIM_KEYS
DIM_ENGINES = dict(weights.DIMENSIONS)


def _dim_summary(res, layer_key):
    agg = ((res.get("aggregates") or {}).get(layer_key) or {})
    dims = agg.get("dimensions") or {}
    if not dims:
        return ""
    parts = []
    for d in DIM_ORDER:
        if d in dims:
            parts.append("%s %s %+.1f" % (weights.DIM_NAMES[d], bias_cn(dims[d].get("bias")), dims[d].get("score", 0)))
    return "；".join(parts)


def _layer_md(title, layer, res, layer_key, extra_lines=None, full=False):
    out = ["### " + title, ""]
    if not layer:
        out.append("- 数据缺失/降级")
        out.append("")
        return out
    if extra_lines:
        out.extend(extra_lines)
        out.append("")
    v = vd.for_layer(layer, layer_key)
    for d in DIM_ORDER:
        out.append("**%s**（%s）" % (weights.DIM_NAMES[d], _dim_engine_line(v, d)))
        out.append("")
        for e in DIM_ENGINES[d]:
            x = v.get(e) or {}
            if not x.get("available"):
                out.append("- **%s**：数据缺失" % THEORY_CN.get(e, e))
                continue
            if full:
                out.append("- **%s**" % x["headline"])
                out.append("  - %s" % x["text"])
                if x.get("caveat"):
                    out.append("  - 口径：%s" % x["caveat"])
            else:
                kl = "；".join(x.get("key_levels") or [])
                out.append("- **%s**%s" % (x["headline"], ("；" + kl) if kl else ""))
        out.append("")
    if layer.get("degraded"):
        out.append("- 降级记录：" + "；".join(layer["degraded"]))
        out.append("")
    return out


def _dim_engine_line(v, dim):
    names = []
    for e in DIM_ENGINES[dim]:
        x = v.get(e) or {}
        if x.get("available"):
            names.append("%s %s %+d" % (weights.ENGINE_NAMES[e], bias_cn(x.get("bias")), x.get("score") or 0))
    return "；".join(names) if names else "缺失"


def _verdict_section(ctx, res, layer_key):
    out = ["## 一、九引擎分项结论（三维）", ""]
    vds = (res.get("verdicts") or {}).get(layer_key) or {}
    for d in DIM_ORDER:
        out.append("### %s" % weights.DIM_NAMES[d])
        out.append("")
        for e in DIM_ENGINES[d]:
            v = vds.get(e)
            out.append("#### %s" % THEORY_CN.get(e, e))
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
    out.append("**综合结论：%s** ｜ 立场：%s ｜ 评级：%s" % (
        con["label"], con["stance"], GRADE_DESC.get(con.get("grade", "C"), con.get("grade"))))
    out.append("")
    if con.get("summary"):
        out.append(con["summary"])
        out.append("")
    dims = comp.get("dimensions") or {}
    if dims:
        out.append("| 维度 | 维度分 | 偏置 | 基础权重 | 动态权重 | 加权贡献 | 维度内引擎（分/权重） |")
        out.append("|---|---|---|---|---|---|---|")
        for d in DIM_ORDER:
            if d not in dims:
                out.append("| %s | — | — | %.1f%% | 缺失 | — | — |" % (
                    weights.DIM_NAMES[d], weights.base_weights().get(d, 0.0) * 100))
                continue
            dv = dims[d]
            engs = "；".join("%s %+.0f / %.0f%%" % (weights.ENGINE_NAMES[e], ed["score"], ed["pct_in_dim"] * 1.0)
                            for e, ed in dv["engines"].items())
            out.append("| **%s** | %+.1f | %s | %.1f%% | **%.1f%%** | %+.1f | %s |" % (
                weights.DIM_NAMES[d], dv["score"], bias_cn(dv["bias"]), dv["base"] * 100, dv["pct"],
                dv["contrib"], engs))
        out.append("")
        out.append("| 引擎 | 维度 | 原始评分 | 置信度 | 数据质量 | 维度内静态权重 | 总基础权重 | 总动态权重 | 加权贡献 |")
        out.append("|---|---|---|---|---|---|---|---|---|")
        wts = comp.get("weights") or {}
        for e in ENGINE_ORDER:
            if e in wts:
                w = wts[e]
                out.append("| %s | %s | %+d | %d%% | %.2f | %.0f%% | %.1f%% | **%.1f%%** | %+.1f |" % (
                    THEORY_CN[e], w["dimension_cn"], w["score"], w["confidence"], w["quality"],
                    w.get("static", 0) * 100, w["base"] * 100, w["pct"], w["contrib"]))
            else:
                out.append("| %s | %s | — | — | — | — | 缺失 | — | — |" % (
                    THEORY_CN[e], weights.DIM_NAMES.get(weights.DIM_OF.get(e), "-")))
        out.append("")
        out.append("- 维度分 = Σ（维度内动态权重 × 引擎评分），维度内动态权重 ∝ 静态权重 × 置信度 × 数据质量，缺失引擎在该维度内重归一。")
        out.append("- 维度权重 ∝ 基础权重 × 维度置信度 × 维度数据质量；综合分 = Σ 维度动态权重 × 维度分；综合多空阈值 ±15（单引擎 ±20）。")
        out.append("- 数据质量：真实个股资金流 1.00，板块资金合计 0.85，量价代理 0.75；筹码换手率为东财历史 1.00 / 流通股本估算 0.75；游资有席位 1.00 / 无席位 0.90；波浪代理 0.90；行业合成指数再乘 0.90。")
        if comp.get("regime"):
            out.append("- 市场状态：**%s**（基准收盘 vs MA60 且 20 日收益判定）；维度基础权重取该状态的条件校准权重（先验收缩 + 限幅 20%%~50%%）。" % weights.REGIME_CN.get(comp.get("regime"), comp.get("regime")))
        cal = weights.load_calibration()
        if cal:
            sm = cal.get("sample", {})
            out.append("- 校准样本：%s 个截面 × %s 只标的 = %s 条记录（%s）；来源 `references/calibration.json`，样本期结论不代表未来。" % (
                sm.get("dates", "-"), len(cal.get("symbols", [])), sm.get("samples", "-"), " ~ ".join(sm.get("window", []))))
            if cal.get("version") == "1.5":
                ew = cal.get("engine_weights") or {}
                if ew:
                    out.append("- 维度内引擎静态权重（校准有效 IC 向先验收缩）：" + "；".join(
                        "%s[%s]" % (weights.DIM_NAMES.get(d, d), "、".join("%s %.0f%%" % (weights.ENGINE_NAMES.get(e, e), v * 100) for e, v in sorted(x.items(), key=lambda kv: -kv[1])))
                        for d, x in ew.items()))
                rw = (cal.get("regime_base_weights") or {}).get(comp.get("regime") or "") if comp.get("regime") else None
                if rw and isinstance(rw.get("base"), dict):
                    out.append("- 状态[%s]条件维度权重：%s（%s 个截面，λ=%.2f）。" % (
                        weights.REGIME_CN.get(comp["regime"], comp["regime"]),
                        " / ".join("%s %.1f%%" % (weights.DIM_NAMES[d], rw["base"].get(d, 0) * 100) for d in DIM_ORDER if d in rw["base"]),
                        rw.get("dates", 0), rw.get("lambda", 0)))
                em = cal.get("engine_metrics") or {}
                m20 = em.get("20") or {}
                if m20:
                    cells = []
                    for e in ENGINE_ORDER:
                        mt = m20.get(e) or {}
                        if mt:
                            cells.append("%s IC %s/%s 命中 %s" % (
                                weights.ENGINE_NAMES[e], num(mt.get("ic_pooled"), 3), num(mt.get("ic_cs_mean"), 3),
                                ("%.1f%%" % (mt["hit_rate"] * 100)) if mt.get("hit_rate") is not None else "—"))
                    if cells:
                        out.append("- 20日前向校准（混合IC / 截面IC / 方向命中率）：" + "；".join(cells) + "。")
        else:
            out.append("- 未找到校准文件，维度权重回退先验：结构 40% / 量价位置 30% / 资金行为 30%。")
        out.append("")
    return out


def _sentiment_md(s):
    out = ["### 市场情绪周期（背景参考，不参与综合分）", ""]
    if not s or not s.get("available"):
        out.append("- 情绪数据不可得：%s" % ((s or {}).get("reason") or "未知"))
        out.append("")
        return out
    out.append("| 指标 | 数值 |")
    out.append("|---|---|")
    out.append("| 数据日期 | %s（%s快照） |" % (s.get("date"), "盘中" if s.get("intraday") else "收盘"))
    out.append("| 情绪阶段 | **%s** — %s |" % (s.get("stage"), s.get("stage_desc")))
    out.append("| 涨停 / 跌停 / 炸板 | %s / %s / %s（炸板率 %.1f%%） |" % (s.get("zt"), s.get("dt"), s.get("zb"), s.get("zb_rate", 0)))
    out.append("| 最高连板 / 连板家数 | %s 板 / %s 家 |" % (s.get("max_lianban"), s.get("lianban_count")))
    out.append("| 连板梯队 | %s |" % "、".join("%d板%d家" % (k, v) for k, v in sorted((s.get("lb_dist") or {}).items(), key=lambda kv: -int(kv[0]))))
    hs = s.get("hot_sectors") or []
    if hs:
        out.append("| 涨停板块分布 | %s |" % "、".join("%s(%d)" % (x["name"], x["count"]) for x in hs))
    tgt = s.get("target") or {}
    if tgt:
        out.append("| 标的状态 | %s%s |" % (tgt.get("status", "-"), ("；连板 %s 板" % tgt.get("lbc")) if tgt.get("lbc") else ""))
    out.append("")
    for n in s.get("notes") or []:
        out.append("- 口径：%s" % n)
    out.append("")
    return out


def _events_md(ctx):
    out = ["### 事件与组合层提示", ""]
    ev = ctx.get("events") or {}
    if ev.get("available"):
        if ev.get("upcoming"):
            out.append("- 未来90天限售解禁：")
            for x in ev["upcoming"]:
                out.append("  - %s：%s 万股%s（%s）" % (
                    x["date"], num(x.get("shares_wan"), 1),
                    ("，占流通股约 %.2f%%" % x["ratio_pct"]) if x.get("ratio_pct") is not None else "",
                    x.get("ftype") or "解禁"))
        else:
            out.append("- 未来90天限售解禁：%s" % (ev.get("note") or "无记录"))
    else:
        out.append("- 解禁事件数据不可得：%s" % (ev.get("reason") or "-"))
    out.append("- 组合层：本报告为单标的；多标的筛选时请同时检查候选间 60 日相关性、行业集中度与等权组合回撤（`portfolio.py`）。")
    out.append("")
    return out


def render_markdown(ctx, res) -> str:
    name, code = ctx["name"], ctx["code"]
    con = res["conclusion"]
    comp = res.get("composite") or {}
    layer_key = "index" if ctx.get("is_index") else "target"
    out = []
    out.append("# %s（%s）三维九引擎四级研究简报" % (name, code))
    out.append("")
    out.append("> 数据截至 **%s**　|　生成时间 %s　|　市场状态 **%s**　|　口径：结构（缠论/道氏/波浪）× 量价位置（威科夫/支撑压力/筹码）× 资金行为（资金流/游资）× 四级背景" % (
        ctx.get("last_date", "-"), datetime.now().strftime("%Y-%m-%d %H:%M"),
        weights.REGIME_CN.get(ctx.get("regime"), ctx.get("regime") or "-")))
    out.append("> **免责声明：本报告为技术结构研究输出，不构成投资建议，不构成买卖指令，不承诺任何收益。**")
    out.append("")

    out.append("## 结论速览")
    out.append("")
    out.append("| 项目 | 内容 |")
    out.append("|---|---|")
    out.append("| 研究结论等级 | **%s** |" % con["label"])
    out.append("| 结论评级 | %s |" % GRADE_DESC.get(con.get("grade", "C"), con.get("grade")))
    out.append("| 立场（研究） | %s |" % con["stance"])
    if comp.get("score") is not None:
        dims = comp.get("dimensions") or {}
        wt = " / ".join("%s %.0f%%" % (weights.DIM_NAMES[d], dims[d]["pct"]) for d in DIM_ORDER if d in dims)
        out.append("| 加权综合分 | **%+.1f**（%s）｜维度权重 %s |" % (comp["score"], bias_cn(comp.get("bias")), wt))
    else:
        out.append("| 加权综合分 | —（数据不足） |")
    out.append("| 三维共振 | %s —— %s |" % (res["resonance"]["verdict"], res["resonance"]["detail"]))
    out.append("| 多周期 | %s |" % con.get("multi_tf", "—"))
    ver = con.get("verification") or {}
    out.append("| 验证层一致性 | %s |" % ver.get("detail", "—"))
    out.append("| 30分钟触发 | %s —— %s |" % (
        {"confirmed": "已确认", "unconfirmed": "未确认", "conflict": "方向冲突", "na": "不适用"}.get(res["trigger"]["status"], res["trigger"]["status"]),
        res["trigger"]["detail"]))
    s = ctx.get("sentiment") or {}
    if s.get("available"):
        tgt = s.get("target") or {}
        out.append("| 情绪周期（背景） | %s（涨停%s / 跌停%s / 炸板率%.0f%% / 最高%s板）；标的：%s |" % (
            s.get("stage"), s.get("zt"), s.get("dt"), s.get("zb_rate", 0), s.get("max_lianban"),
            tgt.get("status", "-")))
    for g in res["gates"]:
        out.append("| 背景参考·%s | %s —— %s |" % (
            g["gate"], {"pass": "通过", "fail": "未通过", "warn": "警示", "skipped": "豁免/缺失", "neutral": "中性"}.get(g["status"], g["status"]), g["detail"]))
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

    out.extend(_verdict_section(ctx, res, layer_key))
    out.extend(_weight_section(res))

    # 共振矩阵
    out.append("## 三、共振矩阵（三维九引擎 × 四级）")
    out.append("")
    out.append("| 层级 | 缠论 | 道氏 | 波浪 | 威科夫 | 支撑压力 | 筹码 | 资金流 | 游资 | 层级综合 |")
    out.append("|---|---|---|---|---|---|---|---|---|---|")
    aggs = res.get("aggregates", {})
    for k in ("index", "industry", "leader", "target"):
        if k not in res["matrix"]:
            out.append("| %s | — | — | — | — | — | — | — | — | — |" % LAYER_CN[k])
            continue
        cells = res["matrix"][k]
        row = []
        for e in ENGINE_ORDER:
            if e in cells:
                row.append("%s %+d" % (bias_cn(cells[e]["bias"]), cells[e]["score"]))
            else:
                row.append("缺失")
        ag = aggs.get(k, {})
        out.append("| %s | %s | %s |" % (
            LAYER_CN[k], " | ".join(row),
            bias_cn(ag.get("bias")) + (" %+.1f" % ag["score"] if ag.get("score") is not None else "")))
    out.append("")

    # 逐级
    out.append("## 四、逐级分析")
    out.append("")
    layers = ctx.get("layers", {})
    idx = layers.get("index") or {}
    out.extend(_layer_md("① 指数层：%s（%s）" % (idx.get("name", "-"), idx.get("code", "-")), idx, res, "index",
                         ["- 基准角色：%s" % ("目标本身为指数" if ctx.get("is_index") else "市场基准，作背景参考（不参与评级）")]))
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
            extra.append("- 说明：行业层引擎基于前10只成分等权合成的代理指数；资金流为前10只成分主力净额合计；筹码/游资在行业层不可得")
            out.extend(_layer_md("② 行业层：%s（代理指数）" % ind.get("name", "-"), ind_layer, res, "industry", extra))
        else:
            out.append("### ② 行业层")
            out.append("")
            out.append("- 降级：%s" % (ind.get("reason") or "行业数据不可得"))
            out.append("")

        ldr = layers.get("leader")
        if ldr:
            extra = ["- 龙头：**%s（%s）**%s" % (ldr.get("name", "-"), ldr.get("code", "-"), "（标的同时为行业龙头，与标的层合并）" if ldr.get("is_target") else "")]
            out.extend(_layer_md("③ 龙头层：%s" % ldr.get("name", "-"), ldr, res, "leader", extra))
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
        out.extend(_layer_md("④ 标的层：%s" % tgt.get("name", "-"), tgt, res, "target", extra, full=True))

    out.extend(_sentiment_md(ctx.get("sentiment")))
    out.extend(_events_md(ctx))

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
    rp = ctx.get("risk_plan") or {}
    if rp:
        stop = rp.get("stop") or {}
        out.append("- 波动与赔率（研究算例）：ATR14=%.2f（%.1f%%）；最近支撑 %s / 最近压力 %s；上方空间 %s%% / 下方空间 %s%%；结构失效位 %s（%s，距现价 %.1f%%）；赔率 %s。" % (
            rp.get("atr14") or 0, rp.get("atr_pct") or 0, num(rp.get("support"), 2), num(rp.get("resistance"), 2),
            num(rp.get("up_room_pct"), 1), num(rp.get("down_room_pct"), 1),
            num(stop.get("price"), 2), stop.get("basis", "-")[:40], stop.get("dist_pct", 0),
            num(rp.get("rr"), 2)))
        if rp.get("risk1_pos_pct") is not None:
            out.append("- 仓位算例（非指令）：若单笔风险预算为总资金 1%%，按最近结构失效位计算对应仓位上限约 **%.1f%%**（=1%% / %.1f%%；不含杠杆，上限 50%%）。" % (
                rp["risk1_pos_pct"], stop.get("dist_pct", 0)))
    out.append("- 可交易性口径：研究信号在信号日收盘生成，现实执行按 **T+1 开盘价** 买入；次日开盘涨停（主板 10%%、创业板/科创板 20%%、北交所 30%%、ST 5%%）或成交量≤0 视为按开盘价**不可成交**；默认双边成本+滑点 %.2f%%（`risk.COST_ROUND_TRIP_PCT`）。" % rk.get("cost_round_trip_pct", 0.15))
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
    out.append("- 缠论口径：`structure_proxy`（包含/分型/笔/线段代理/笔中枢/背驰/买卖点候选）；买卖点均为**候选**，不宣称 strict_chanlun。")
    out.append("- 威科夫口径：`wyckoff_proxy`；道氏：`dow_proxy`（分形枢轴 HH/HL + 周线主趋势 + 均线排列/量价配合）；波浪：`wave_proxy`（ZigZag 摆动段数 + 斐波那契回撤，主观性强、置信度低）。")
    out.append("- 支撑压力：`sr_proxy`（分形枢轴聚类 + MA20/60/120 + 斐波那契 + 区间高低点）；筹码：`chips_proxy`（日线换手衰减三角形分布；换手率优先东财历史 f61，失败按流通股本估算 quality=0.75）。")
    out.append("- 资金流：新浪分档推断口径（超大单+大单），非真实席位；缺失时降级为 MFI/CMF/OBV 量价代理。游资：`hotmoney_proxy`（东财龙虎榜 + 买方席位，机构/北向/知名游资为席位名称归类；未上榜按中性处理）。")
    out.append("- 情绪：`sentiment`（东财涨停池/炸板池/跌停池最新快照；接口按最新交易日返回，不可历史回溯；阶段为经验规则，仅背景参考，不进入综合分）。")
    out.append("- 事件：东财限售解禁日历（未来90天）；财报/减持/公告等事件未纳入量化评分，需另行核验。")
    out.append("- 权重口径：维度先验（40/30/30）与历史校准条件权重收缩融合；维度内引擎静态权重 = 先验与有效 IC 实证权重收缩；动态权重 = 静态 × 置信度 × 数据质量；样本期校准不代表未来。")
    if ctx.get("notes"):
        for n in ctx["notes"]:
            out.append("- 备注：%s" % n)
    out.append("")

    out.append("## 七、免责声明")
    out.append("")
    out.append("本报告由规则化研究引擎自动生成，仅用于技术分析研究与学习交流，不构成任何证券投资建议或买卖指令，不承诺任何收益。技术结构存在主观性与失效风险，据此操作风险自负。")
    out.append("")
    return "\n".join(out)
