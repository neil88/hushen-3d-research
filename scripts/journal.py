#!/usr/bin/env python3
"""复盘记录与跟踪统计（纯标准库）。

作用：每次运行 run_research 自动把「结论卡」落盘为一条 JSON 记录（记录 = code@as_of），
     之后用 `journal.py review` 回填前向收益与命中情况，用 `journal.py stats` 看滚动胜率。
这解决「权重校准只是静态快照、结论没有可追踪的胜负记录」的缺口。

用法：
  python journal.py list   [--journal PATH]
  python journal.py review [--journal PATH] [--horizon 20] [--refresh]
  python journal.py stats  [--journal PATH]

记录字段（节选）：
  id/code/name/market/is_index/as_of/created_at/horizon/baseline_close
  composite {score,bias,grade,label,stance}
  weights {theory:{pct,score,bias,confidence,quality}}
  headlines {theory:"headline"}
  invalidation [{engine,price,direction,basis}]
  invalidation_conditions ["..."]
  key_levels {center_zd,center_zg,box_low,box_high,utad,...}
  data_quality {fundflow_mode, sources}
  review {checked_at, days, forward_return_pct, direction_hit, engine_hits, invalidation_breaches, max_high, min_low}
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import risk

DEFAULT_JOURNAL = HERE.parent / "out" / "journal.json"
HIT_TH = 20  # 单引擎方向判定阈值（与各引擎偏多/偏空阈值一致）


# ------------------------------------------------------------------ 存储

def load(path=None):
    p = Path(path) if path else DEFAULT_JOURNAL
    if not p.exists():
        return {"version": 1, "updated_at": None, "records": []}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        d = {"version": 1, "records": []}
    if not isinstance(d.get("records"), list):
        d["records"] = []
    return d


def save(data, path=None):
    p = Path(path) if path else DEFAULT_JOURNAL
    p.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


# ------------------------------------------------------------------ 抽取

def _num(x):
    try:
        v = float(x)
        return None if math.isnan(v) else v
    except Exception:  # noqa: BLE001
        return None


def _invalidation_from_target(layers, is_index, res):
    """从各引擎层（标的或指数）抽取可机器核验的失效位。"""
    out = []
    layer_key = "index" if is_index else "target"
    layer = (layers or {}).get(layer_key) or {}
    eng = layer.get("engines") or {}
    c = eng.get("chan") or {}
    inv = c.get("invalidation") or {}
    if inv.get("price") is not None:
        out.append({"engine": "chan", "price": round(float(inv["price"]), 4),
                    "direction": "below", "basis": inv.get("basis", "")})
    w = eng.get("wyckoff") or {}
    iw = w.get("invalidation") or {}
    if iw.get("price") is not None:
        out.append({"engine": "wyckoff", "price": round(float(iw["price"]), 4),
                    "direction": iw.get("direction") or ("above" if "箱顶" in iw.get("basis", "") or "UTAD" in iw.get("basis", "") else "below"),
                    "basis": iw.get("basis", "")})
    # 仅保留有价格的；资金流的失效位是条件型，放到 invalidation_conditions
    conds = []
    for line in (res.get("conclusion") or {}).get("invalidation", []):
        if isinstance(line, str) and not line.startswith("结构失效位") and not line.startswith("威科夫失效位"):
            conds.append(line)
    return out, conds


def _key_levels(ctx, is_index):
    layers = ctx.get("layers") or {}
    layer = (layers or {}).get("index" if is_index else "target") or {}
    eng = layer.get("engines") or {}
    c = eng.get("chan") or {}
    w = eng.get("wyckoff") or {}
    lc = c.get("last_center") or {}
    box = w.get("box") or {}
    kl = {}
    for k, v in (("center_zd", lc.get("zd")), ("center_zg", lc.get("zg")),
                 ("box_low", box.get("low")), ("box_high", box.get("high")),
                 ("utad_high", w.get("utad_high")), ("spring_low", w.get("spring_low"))):
        if _num(v) is not None:
            kl[k] = round(float(v), 4)
    return kl


def build_record(ctx, res, horizon=20):
    """把一次研究的输出抽成一条可复盘记录（不含 review）。"""
    is_index = bool(ctx.get("is_index"))
    scope_key = "index" if is_index else "target"
    comp = res.get("composite") or {}
    con = res.get("conclusion") or {}
    vds = ((res.get("verdicts") or {}).get(scope_key) or {})
    weights_map = {}
    for t, wv in (comp.get("weights") or {}).items():
        weights_map[t] = {"pct": wv.get("pct"), "score": wv.get("score"), "bias": wv.get("bias"),
                          "confidence": wv.get("confidence"), "quality": wv.get("quality")}
    headlines = {t: (vds.get(t) or {}).get("headline", "") for t in ("chan", "wyckoff", "fundflow")}
    inval, conds = _invalidation_from_target(ctx.get("layers"), is_index, res)
    layers = ctx.get("layers") or {}
    layer = layers.get(scope_key) or {}
    ff_mode = ((layer.get("engines") or {}).get("fundflow") or {}).get("mode")
    # 基准价必须是数据截至日（as_of）的收盘价，不能用实时快照（盘中会漂移）
    baseline = _num(layer.get("last_close"))
    if baseline is None:
        chart = ((layer.get("engines") or {}).get("chan") or {}).get("chart") or {}
        bars_c = chart.get("bars") or chart.get("kline") or []
        if bars_c:
            baseline = _num(bars_c[-1].get("close"))
    if baseline is None:
        baseline = _num((ctx.get("quote") or {}).get("price"))
    return {
        "id": "%s@%s" % (ctx.get("code"), ctx.get("last_date")),
        "code": ctx.get("code"), "name": ctx.get("name"), "market": ctx.get("market"),
        "is_index": is_index, "as_of": ctx.get("last_date"), "horizon": horizon,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "baseline_close": round(baseline, 4) if baseline is not None else None,
        "composite": {"score": comp.get("score"), "bias": comp.get("bias"),
                      "grade": con.get("grade"), "label": con.get("label"), "stance": con.get("stance")},
        "weights": weights_map,
        "headlines": headlines,
        "invalidation": inval,
        "invalidation_conditions": conds,
        "key_levels": _key_levels(ctx, is_index),
        "data_quality": {"fundflow_mode": ff_mode},
        "review": None,
    }


def record(ctx, res, path=None, horizon=20):
    """追加（同 id 覆盖）一条记录，返回该记录。"""
    data = load(path)
    rec = build_record(ctx, res, horizon=horizon)
    recs = data["records"]
    for i, r in enumerate(recs):
        if r.get("id") == rec["id"]:
            # 保留已有 review（若同日重跑）
            if r.get("review"):
                rec["review"] = r["review"]
            recs[i] = rec
            break
    else:
        recs.append(rec)
    save(data, path)
    return rec


# ------------------------------------------------------------------ 复盘

def _default_fetcher(code):
    import datasource as ds
    return ds.get_kline(code, "day", 400)["bars"]


def review_one(rec, bars):
    """用已获取的日线 bars（升序）回填一条记录的前向结果。
    返回更新后的 review dict；样本不足（未到 horizon 日）返回 None。"""
    as_of = rec.get("as_of")
    h = int(rec.get("horizon") or 20)
    base = rec.get("baseline_close")
    if not as_of or base is None or base == 0:
        return None
    idx = None
    for i, b in enumerate(bars):
        if b["date"] <= as_of:
            idx = i
        else:
            break
    if idx is None or idx + h >= len(bars):
        return None
    window = bars[idx + 1: idx + 1 + h]
    ret_pct = (window[-1]["close"] / base - 1.0) * 100.0
    max_high = max(b["high"] for b in window)
    min_low = min(b["low"] for b in window)
    max_gain = (max_high / base - 1.0) * 100.0
    max_draw = (min_low / base - 1.0) * 100.0

    comp_bias = (rec.get("composite") or {}).get("bias")
    if comp_bias == "bullish":
        hit = ret_pct > 0
    elif comp_bias == "bearish":
        hit = ret_pct < 0
    else:
        hit = None

    engine_hits = {}
    for t, wv in (rec.get("weights") or {}).items():
        sc = wv.get("score")
        if sc is None or abs(sc) < HIT_TH:
            engine_hits[t] = None
        elif sc >= HIT_TH:
            engine_hits[t] = ret_pct > 0
        else:
            engine_hits[t] = ret_pct < 0

    breaches = []
    for iv in rec.get("invalidation") or []:
        price = iv.get("price")
        if price is None:
            continue
        if iv.get("direction") == "above":
            breached = max_high >= price
            bdate = next((b["date"] for b in window if b["high"] >= price), None)
        else:
            breached = min_low <= price
            bdate = next((b["date"] for b in window if b["low"] <= price), None)
        breaches.append({"engine": iv.get("engine"), "price": price,
                         "breached": bool(breached), "date": bdate})

    # T+1 开盘执行口径：信号日收盘给出，次日开盘买入；涨停开盘/无成交视为不可成交；计入成本
    next_bar = window[0]
    ok_entry, entry_reason, entry_px = risk.can_enter_next_open(
        rec.get("code", ""), rec.get("name", ""), base, next_bar)
    fwd_next_open = None
    net_ret = None
    if ok_entry and entry_px:
        fwd_next_open = (window[-1]["close"] / entry_px - 1.0) * 100.0
        net_ret = fwd_next_open - risk.COST_ROUND_TRIP_PCT

    return {
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "days": h,
        "end_date": window[-1]["date"],
        "forward_return_pct": round(ret_pct, 3),
        "max_gain_pct": round(max_gain, 3),
        "max_drawdown_pct": round(max_draw, 3),
        "direction_hit": hit,
        "engine_hits": engine_hits,
        "invalidation_breaches": breaches,
        "any_invalidation_breached": any(x["breached"] for x in breaches),
        # 可执行口径（不改变旧字段，只追加）
        "entry_tradable": bool(ok_entry),
        "entry_price": round(entry_px, 3) if entry_px else None,
        "entry_note": entry_reason,
        "forward_return_next_open_pct": round(fwd_next_open, 3) if fwd_next_open is not None else None,
        "cost_pct": risk.COST_ROUND_TRIP_PCT,
        "net_return_pct": round(net_ret, 3) if net_ret is not None else None,
    }


def review(path=None, fetcher=None, refresh=False, verbose=True, pause=0.3):
    """对所有未复盘记录回填结果；已到期的跳过（refresh=True 重算）。"""
    data = load(path)
    fetcher = fetcher or _default_fetcher
    cache = {}
    n_done = n_pending = n_wait = 0
    for rec in data["records"]:
        if rec.get("review") and not refresh:
            n_done += 1
            continue
        code = rec.get("code")
        if code not in cache:
            try:
                cache[code] = fetcher(code)
            except Exception as e:  # noqa: BLE001
                cache[code] = None
                if verbose:
                    print("[review] 拉取失败 %s：%s" % (code, str(e)[:60]))
            if pause:
                time.sleep(pause)
        bars = cache[code]
        if not bars:
            n_wait += 1
            continue
        rv = review_one(rec, bars)
        if rv is None:
            n_wait += 1
            continue
        rec["review"] = rv
        n_pending += 1
    save(data, path)
    if verbose:
        print("[review] 新回填 %d 条，未到期/无数据 %d 条，已有 %d 条" % (n_pending, n_wait, n_done))
    return data


# ------------------------------------------------------------------ 统计

def _spearman(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 6:
        return None
    def ranks(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[o[j + 1]] == v[o[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for k in range(i, j + 1):
                r[o[k]] = avg
            i = j + 1
        return r
    rx, ry = ranks([p[0] for p in pairs]), ranks([p[1] for p in pairs])
    n = len(pairs)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return num / (dx * dy) if dx > 0 and dy > 0 else None


def stats(path=None):
    data = load(path)
    recs = [r for r in data["records"] if r.get("review")]
    out = {"total_records": len(data.get("records", [])), "reviewed": len(recs)}
    if not recs:
        return out

    def hit_rate(items):
        vals = [x for x in items if x is not None]
        return (sum(1 for v in vals if v) / len(vals), len(vals)) if vals else (None, 0)

    # 综合方向
    hr, n = hit_rate([r["review"].get("direction_hit") for r in recs])
    rets = [r["review"]["forward_return_pct"] for r in recs]
    out["composite"] = {"n": n, "hit_rate": round(hr, 4) if hr is not None else None,
                        "avg_return_pct": round(sum(rets) / len(rets), 3) if rets else None}
    # 分引擎命中率与均值
    out["engines"] = {}
    for t in ("chan", "wyckoff", "fundflow"):
        h, k = hit_rate([r["review"].get("engine_hits", {}).get(t) for r in recs])
        sub = [r["review"]["forward_return_pct"] for r in recs
               if r["review"].get("engine_hits", {}).get(t) is not None]
        out["engines"][t] = {"n": k, "hit_rate": round(h, 4) if h is not None else None,
                             "avg_return_if_signal_pct": round(sum(sub) / len(sub), 3) if sub else None}
    # 评级分布与命中
    out["by_grade"] = {}
    for g in ("A", "B", "C", "D"):
        sub = [r for r in recs if (r.get("composite") or {}).get("grade") == g]
        if sub:
            h, k = hit_rate([r["review"].get("direction_hit") for r in sub])
            out["by_grade"][g] = {"total": len(sub), "directional_n": k,
                                  "hit_rate": round(h, 4) if h is not None else None,
                                  "avg_return_pct": round(sum(r["review"]["forward_return_pct"] for r in sub) / len(sub), 3)}
    # 综合分与前向收益的秩相关
    ic = _spearman([(r.get("composite") or {}).get("score") for r in recs], rets)
    out["ic_spearman"] = round(ic, 4) if ic is not None else None
    # 失效位被击穿比例
    n_inv = sum(1 for r in recs if r["review"].get("invalidation_breaches"))
    n_br = sum(1 for r in recs if r["review"].get("any_invalidation_breached"))
    out["invalidation_breach_rate"] = round(n_br / n_inv, 4) if n_inv else None
    # 可执行口径统计（T+1 开盘、涨停过滤、扣费）
    ex = [r for r in recs if r["review"].get("entry_tradable")]
    if ex:
        def _hit_exec(r):
            bias = (r.get("composite") or {}).get("bias")
            nr = r["review"].get("net_return_pct")
            if nr is None or bias not in ("bullish", "bearish"):
                return None
            return nr > 0 if bias == "bullish" else nr < 0
        hx, kx = hit_rate([_hit_exec(r) for r in ex])
        out["executable"] = {
            "n": kx,
            "tradable_records": len(ex),
            "untradable_records": len(recs) - len(ex),
            "avg_next_open_return_pct": round(sum(r["review"]["forward_return_next_open_pct"] for r in ex) / len(ex), 3),
            "avg_net_return_pct": round(sum(r["review"]["net_return_pct"] for r in ex) / len(ex), 3),
            "net_hit_rate": round(hx, 4) if hx is not None else None,
            "cost_pct": risk.COST_ROUND_TRIP_PCT,
        }
    else:
        out["executable"] = {"n": 0, "tradable_records": 0, "untradable_records": len(recs),
                             "cost_pct": risk.COST_ROUND_TRIP_PCT}
    return out


def format_stats(st):
    lines = ["复盘统计：记录 %d 条，已复盘 %d 条" % (st.get("total_records", 0), st.get("reviewed", 0))]
    if not st.get("reviewed"):
        return "\n".join(lines + ["（暂无已到期记录：需要运行记录后再过 horizon 个交易日）"])
    c = st.get("composite") or {}
    if c.get("n"):
        lines.append("综合方向：命中率 %.1f%%（%d 条有方向信号），平均前向收益 %+.2f%%" % (
            (c["hit_rate"] or 0) * 100, c["n"], c.get("avg_return_pct") or 0))
    for t, m in (st.get("engines") or {}).items():
        if m.get("n"):
            lines.append("  %-9s 信号 %d 条，命中率 %.1f%%，信号期平均收益 %+.2f%%" % (
                t, m["n"], (m["hit_rate"] or 0) * 100, m.get("avg_return_if_signal_pct") or 0))
    if st.get("ic_spearman") is not None:
        lines.append("综合分与前向收益 Spearman IC：%+.3f" % st["ic_spearman"])
    if st.get("invalidation_breach_rate") is not None:
        lines.append("失效位击穿比例：%.1f%%" % (st["invalidation_breach_rate"] * 100))
    ex = st.get("executable") or {}
    if ex.get("n"):
        lines.append("可执行口径（T+1 开盘、扣费 %.2f%%）：可成交 %d 条 / 不可成交 %d 条，次日开盘起平均收益 %+.2f%%，扣费后 %+.2f%%，扣费后方向命中率 %.1f%%" % (
            ex.get("cost_pct", 0), ex.get("tradable_records", 0), ex.get("untradable_records", 0),
            ex.get("avg_next_open_return_pct", 0), ex.get("avg_net_return_pct", 0),
            (ex.get("net_hit_rate") or 0) * 100))
    return "\n".join(lines)


# ------------------------------------------------------------------ CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description="研究结论复盘记录与统计")
    ap.add_argument("cmd", choices=["list", "review", "stats"], nargs="?", default="stats")
    ap.add_argument("--journal", default=None)
    ap.add_argument("--refresh", action="store_true", help="重新计算已有 review")
    args = ap.parse_args(argv)
    if args.cmd == "list":
        d = load(args.journal)
        for r in d["records"]:
            rv = r.get("review")
            tail = ("→ %+.2f%%（%s）" % (rv["forward_return_pct"], "命中" if rv.get("direction_hit") else "未命中/无方向")) if rv else "待复盘"
            print("%-28s %-6s %+.1f %-4s %s" % (r.get("id"), (r.get("composite") or {}).get("label") or "-",
                                                 ((r.get("composite") or {}).get("score") or 0),
                                                 (r.get("composite") or {}).get("grade") or "-", tail))
        print("共 %d 条；文件：%s" % (len(d["records"]), args.journal or DEFAULT_JOURNAL))
        return 0
    if args.cmd == "review":
        review(args.journal, refresh=args.refresh)
        print(format_stats(stats(args.journal)))
        return 0
    print(format_stats(stats(args.journal)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
