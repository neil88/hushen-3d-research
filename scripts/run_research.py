#!/usr/bin/env python3
"""「沪深三维研究」统一入口 CLI。

用法（仅标准库，直接运行）：
  python run_research.py 600519
  python run_research.py 贵州茅台
  python run_research.py 300750 --out ./reports
  python run_research.py 00700 --md-only
  python run_research.py 430047

输出：{out}/<code>_<name>_<数据日期>.md 与 .html（默认 out 为技能目录下 out/）
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import assemble  # noqa: E402
import context  # noqa: E402
import journal  # noqa: E402
import report_html  # noqa: E402
import report_md  # noqa: E402
import weights  # noqa: E402


def _safe(s: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff.-]", "_", (s or "").strip()) or "x"


def run(target: str, out_dir=None, write_html: bool = True, verbose: bool = True,
        journal_path=None, write_journal: bool = True):
    ctx = context.build_context(target, verbose=verbose)
    res = assemble.evaluate(ctx)
    md = report_md.render_markdown(ctx, res)
    out_dir = Path(out_dir) if out_dir else (HERE.parent / "out")
    out_dir.mkdir(parents=True, exist_ok=True)
    date_tag = (ctx.get("last_date") or "nodate").replace("-", "")
    base = "%s_%s_%s" % (ctx["code"], _safe(ctx["name"]), date_tag)
    md_path = out_dir / (base + ".md")
    md_path.write_text(md, encoding="utf-8")
    html_path = None
    if write_html:
        html = report_html.render_html(ctx, res)
        html_path = out_dir / (base + ".html")
        html_path.write_text(html, encoding="utf-8")
    # 复盘记录：同一 code@as_of 覆盖，写入日报 JSON（默认 out/journal.json，可用 --journal 指定）
    rec = None
    if write_journal and ctx.get("last_date"):
        jp = Path(journal_path) if journal_path else (out_dir / "journal.json")
        try:
            rec = journal.record(ctx, res, path=jp)
        except Exception as e:  # noqa: BLE001
            if verbose:
                print("[journal] 写入失败（不影响报告）：%s" % str(e)[:80])
    return {"ctx": ctx, "res": res, "md": str(md_path), "html": str(html_path) if html_path else None,
            "journal_record": rec}


def main(argv=None):
    ap = argparse.ArgumentParser(description="沪深三维九引擎四级研究（结构×量价位置×资金行为，九引擎加权；研究用途，不构成投资建议）")
    ap.add_argument("target", help="代码或名称：600519 / 沪深300 / 贵州茅台 / 00700 / 430047")
    ap.add_argument("--out", default=None, help="输出目录（默认：技能目录下 out/）")
    ap.add_argument("--md-only", action="store_true", help="只输出 Markdown 报告")
    ap.add_argument("--quiet", action="store_true", help="不打印过程")
    ap.add_argument("--no-journal", action="store_true", help="不写入复盘记录 journal.json")
    ap.add_argument("--journal", default=None, help="复盘记录 JSON 路径（默认 <out>/journal.json）")
    args = ap.parse_args(argv)
    out = run(args.target, out_dir=args.out, write_html=not args.md_only, verbose=not args.quiet,
              write_journal=not args.no_journal, journal_path=args.journal)
    ctx, res = out["ctx"], out["res"]
    con = res["conclusion"]
    print("\n========== 研究结论卡（非投资建议） ==========")
    print("标的：%s（%s）  数据截至 %s" % (ctx["name"], ctx["code"], ctx.get("last_date", "-")))
    comp = res.get("composite") or {}
    if comp.get("score") is not None:
        print("加权综合分：%+.1f（%s）｜评级 %s" % (comp["score"], {"bullish": "偏多", "bearish": "偏空", "neutral": "中性"}.get(comp.get("bias"), comp.get("bias")), con.get("grade", "-")))
        ws = comp.get("weights", {})
        dims = comp.get("dimensions") or {}
        dparts = []
        for d in weights.DIM_KEYS:
            v = dims.get(d)
            if v:
                dparts.append("%s %+.1f×%.0f%%" % (weights.DIM_NAMES.get(d, d), v.get("score", 0), v.get("pct", 0)))
        if dparts:
            print("维度权重：" + " ｜ ".join(dparts))
        eparts = []
        for e in weights.ENGINES:
            w = ws.get(e)
            if w:
                eparts.append("%s %.0f%%（%+d）" % (weights.ENGINE_NAMES.get(e, e), w.get("pct", 0), w.get("score") or 0))
        if eparts:
            print("九引擎权重：" + " ｜ ".join(eparts))
    print("结论等级：%s ｜ 立场：%s" % (con["label"], con["stance"]))
    print("三维共振：%s ｜ %s" % (res["resonance"]["verdict"], res["resonance"]["detail"]))
    if con.get("multi_tf"):
        print("多周期：%s" % con["multi_tf"])
    if con.get("verification"):
        ver = con["verification"]
        print("验证层一致性：%s" % (ver.get("detail") if isinstance(ver, dict) else ver))
    vds = (res.get("verdicts") or {}).get("index" if ctx.get("is_index") else "target") or {}
    for e in weights.ENGINES:
        v = vds.get(e)
        if v and v.get("available"):
            print("分项结论｜%s" % v["headline"])
    sent = ctx.get("sentiment") or {}
    if sent.get("available"):
        print("情绪周期（背景）：%s ｜ 涨停 %s / 跌停 %s / 炸板率 %s%% / 最高 %s 板" % (
            sent.get("stage", "-"), sent.get("zt", "-"), sent.get("dt", "-"),
            sent.get("zb_rate", "-"), sent.get("max_lianban", "-")))
    print("30分钟触发：%s" % res["trigger"]["detail"])
    for g in res["gates"]:
        print("背景参考[%s] %s：%s" % (g["gate"], g["status"], g["detail"]))
    if con.get("invalidation"):
        print("失效位：" + "；".join(con["invalidation"]))
    print("报告：\n  Markdown: %s" % out["md"])
    if out["html"]:
        print("  HTML    : %s" % out["html"])
    if out.get("journal_record"):
        print("  复盘记录: %s@%s 已入 journal（horizon=%d 交易日后可 review）" % (
            out["journal_record"]["code"], out["journal_record"]["as_of"], out["journal_record"]["horizon"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
