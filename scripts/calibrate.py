#!/usr/bin/env python3
"""历史校准：用滚动截面样本评估三引擎的方向预测力，生成 references/calibration.json。

方法（可复现）：
  - 样本：一篮子跨市场指数 + 沪深个股（默认 12 只），日线前复权 520 根。
  - 时点：在最近约 200 个交易日里每 10 个交易日取一个截面（约 19 个时点）。
  - 每个时点只用该日及之前的数据重跑三引擎（缠论/威科夫/资金流），杜绝未来函数；
    个股资金流使用截至该日的历史切片，指数无逐股资金流按量价代理口径。
  - 指标：评分与前向 5/20 日收益的 Spearman 秩相关（混合 IC 与截面 IC 均值）、
    方向命中率（score≥20 看涨、≤-20 看跌）、多空收益差。
  - 经验权重 ∝ max(IC_20d, 0)，与理论先验做收缩融合：λ=N/(N+20)，再限幅 [0.20,0.50] 归一。

用法：python calibrate.py [--symbols ...] [--step 10] [--window 200] [--horizons 5,20]
输出：references/calibration.json + 控制台摘要
"""
from __future__ import annotations

import argparse
import json
import math
import random
from datetime import date
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import chan  # noqa: E402
import datasource as ds  # noqa: E402
import fundflow  # noqa: E402
import risk  # noqa: E402
import weights  # noqa: E402
import wyckoff  # noqa: E402

# 样本池：跨市场、跨行业（6 宽基指数 + 50 只沪深个股 + 4 只港股 + 2 只北交所 = 62 只）
# 目的：摊薄单一行业/单一风格对 IC 的影响，并检查权重在不同市场、不同时段的稳健性。
DEFAULT_SYMBOLS = [
    # 指数（资金流按量价代理口径）
    "sh000001", "sz399001", "sh000300", "sz399006", "sh000852", "sh000905",
    # 金融
    "sh601318", "sh600036", "sh601398", "sh600030", "sh601166",
    # 消费
    "sh600519", "sz000858", "sh603288", "sz000568", "sh600887",
    # 医药
    "sh600276", "sz300760", "sh603259", "sz000538",
    # 电子/科技
    "sz000725", "sh688981", "sh600584", "sz002415", "sz002475", "sh603501",
    # 新能源
    "sz300750", "sz002594", "sh601012", "sh600438", "sz300274",
    # 机械/家电制造
    "sh600031", "sh601766", "sz000333", "sz000651", "sh600690",
    # 周期资源
    "sh601899", "sh600028", "sh601857", "sh600019", "sh601088", "sh600585",
    # 基建/交通
    "sh601668", "sh601390", "sh600009", "sh601111",
    # 农业/食品/军工/通信/地产
    "sz000876", "sh600298", "sz002714", "sh600760", "sz000768",
    "sh600050", "sz002230", "sh600941", "sz000002", "sh600048",
    # 港股（无逐股资金流，自动走量价代理）
    "hk00700", "hk09988", "hk03690", "hk00005",
    # 北交所（新浪日线；资金流陈旧时自动降级为量价代理）
    "bj920047", "bj920002",
]
INDEX_PREFIX = ("sh000", "sz399", "sh000852")


def _ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def _pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


def spearman(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 8:
        return None
    rx = _ranks([p[0] for p in pairs])
    ry = _ranks([p[1] for p in pairs])
    return _pearson(rx, ry)


def _is_index(code: str) -> bool:
    if code.startswith("sz399") or code.startswith("sh000"):
        return code in ("sh000001", "sh000300", "sh000852", "sh000905", "sh000016", "sz399001", "sz399006", "sz399005")
    return False


def _load_symbol(code: str, bars_n: int, flow_n: int):
    bars = ds.get_kline(code, "day", bars_n)["bars"]
    flows = None
    if not _is_index(code):
        try:
            flows = ds.get_fundflow(code, flow_n)
        except ds.DataError:
            flows = None
    return bars, flows


def collect(symbols, step=10, window=400, horizons=(5, 20), bars_n=800, flow_n=600, verbose=True):
    """返回 samples: [{date, code, scores:{chan,wyckoff,fundflow}, modes:{...}, fwd:{5:..,20:..}}]"""
    def log(m):
        if verbose:
            print("[calibrate] " + m, flush=True)

    data = {}
    for code in symbols:
        try:
            bars, flows = _load_symbol(code, bars_n, flow_n)
            if len(bars) < 260:
                log("跳过 %s：日线不足260根（%d）" % (code, len(bars)))
                continue
            data[code] = {"bars": bars, "flows": flows}
            log("已载入 %s：%d根日线%s" % (code, len(bars), "，资金流 %d 日" % len(flows) if flows else "，无逐股资金流（代理）"))
        except Exception as e:  # noqa: BLE001
            log("载入失败 %s：%s" % (code, str(e)[:60]))

    # 交易日历以基准指数（sh000300 或首个可用）为准
    base_code = "sh000300" if "sh000300" in data else next(iter(data))
    cal = data[base_code]["bars"]
    n_cal = len(cal)
    end = n_cal - max(horizons) - 1
    start = max(120, end - window)
    cut_dates = [cal[i]["date"] for i in range(start, end + 1, step)]
    # 市场状态（以基准指数定义）：close>MA60 且 20日收益>0 → trend_up；close<MA60 且 20日收益<0 → trend_down；其余 range
    def _regime_at(d):
        j = None
        for k in range(len(cal) - 1, -1, -1):
            if cal[k]["date"] <= d:
                j = k
                break
        if j is None:
            return "range"
        return weights.regime_from_bars(cal[:j + 1])
    regime_by_date = {d: _regime_at(d) for d in cut_dates}
    log("交易日历 %s ~ %s，切点 %d 个（步长 %d 交易日，窗口 %d 日）" % (
        cut_dates[0], cut_dates[-1], len(cut_dates), step, window))

    samples = []
    for di, d in enumerate(cut_dates):
        for code, dset in data.items():
            bars = dset["bars"]
            # 该标的不晚于 d 的最后一根 K 线
            i = None
            for k in range(len(bars) - 1, -1, -1):
                if bars[k]["date"] <= d:
                    i = k
                    break
            if i is None or i + 1 < 120:
                continue
            fwd = {}
            ok = True
            for h in horizons:
                if i + h >= len(bars):
                    ok = False
                    break
                fwd[h] = (bars[i + h]["close"] / bars[i]["close"] - 1.0) * 100.0
            if not ok:
                continue
            bars_t = bars[:i + 1]
            # 可执行口径：T+1 开盘买入（涨停开盘/停牌视为不可成交），持有到 i+h 收盘并扣双边成本
            fwd_exec = {}
            if i + 1 < len(bars):
                ok_e, _, px = risk.can_enter_next_open(code, "", bars[i]["close"], bars[i + 1])
                if ok_e and px:
                    for h in horizons:
                        if i + h < len(bars):
                            fwd_exec[str(h)] = round((bars[i + h]["close"] / px - 1.0 - risk.COST_ROUND_TRIP_PCT / 100.0) * 100.0, 3)
            rec = {"date": d, "code": code, "market": ds.market_of(code), "regime": regime_by_date.get(d, "range"),
                   "scores": {}, "modes": {}, "fwd": {str(h): round(fwd[h], 3) for h in horizons},
                   "fwd_exec": fwd_exec}
            try:
                rec["scores"]["chan"] = chan.analyze(bars_t, "day")["score"]
                rec["scores"]["wyckoff"] = wyckoff.analyze(bars_t, "day")["score"]
                fl = [] if dset["flows"] is None else [x for x in dset["flows"] if x["date"] <= bars[i]["date"]]
                f = fundflow.analyze(bars_t, code, ds.market_of(code), "day", flows=fl)
                rec["scores"]["fundflow"] = f["score"]
                rec["modes"]["fundflow"] = f.get("mode")
            except Exception as e:  # noqa: BLE001
                log("切点 %s %s 分析失败：%s" % (d, code, str(e)[:50]))
                continue
            samples.append(rec)
        if (di + 1) % 5 == 0:
            log("进度 %d/%d 切点，累计样本 %d" % (di + 1, len(cut_dates), len(samples)))
    return samples, cut_dates


def _bootstrap_mean_ci(vals, B=300, seed=20261216):
    """按截面（日期）有放回重抽样的均值 95% 百分位 CI，以及单侧 p(均值≤0)。"""
    if not vals or len(vals) < 4:
        return None
    rnd = random.Random(seed)
    n = len(vals)
    means = []
    for _ in range(B):
        tot = 0.0
        for _ in range(n):
            tot += vals[rnd.randrange(n)]
        means.append(tot / n)
    means.sort()
    return {"lo": round(means[int(0.025 * (B - 1))], 4), "hi": round(means[int(0.975 * (B - 1))], 4),
            "p_le0": round(sum(1 for m in means if m <= 0) / float(B), 4), "B": B}


def _wilson_ci(k, n, z=1.96):
    if not n:
        return None
    p = k / float(n)
    den = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / den
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / den
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _cs_ic_list(sub, t, key, dates):
    vals = []
    for d in dates:
        pairs = [(s["scores"].get(t), s["fwd"].get(key)) for s in sub if s["date"] == d]
        pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
        if len(pairs) >= 6:
            v = spearman([p[0] for p in pairs], [p[1] for p in pairs])
            if v is not None:
                vals.append(v)
    return vals


def _hit_stats(rows):
    n_sig = n_hit = 0
    bull, bear = [], []
    for x, y in rows:
        if x >= 20:
            bull.append(y)
            n_sig += 1
            n_hit += 1 if y > 0 else 0
        elif x <= -20:
            bear.append(y)
            n_sig += 1
            n_hit += 1 if y < 0 else 0
    return n_sig, n_hit, bull, bear


def evaluate_horizon(samples, h, cut_dates):
    key = str(h)
    out = {}
    dates = sorted(set(s["date"] for s in samples))
    for t in weights.THEORIES:
        rows = [(s["scores"].get(t), s["fwd"].get(key)) for s in samples if s["scores"].get(t) is not None and s["fwd"].get(key) is not None]
        xs = [r[0] for r in rows]
        ys = [r[1] for r in rows]
        ic_pool = spearman(xs, ys)
        # 截面 IC：同一时点内跨标的秩相关，再对时点取均值
        cs = _cs_ic_list(samples, t, key, dates)
        ic_cs = sum(cs) / len(cs) if cs else None
        if len(cs) >= 4:
            mu = sum(cs) / len(cs)
            sd = math.sqrt(sum((v - mu) ** 2 for v in cs) / (len(cs) - 1))
            ic_ir = (mu / sd) if sd > 0 else None
        else:
            ic_ir = None
        # 稳定性：按时间对半拆分的混合 IC
        dates_sorted = sorted(dates)
        mid_d = dates_sorted[len(dates_sorted) // 2] if dates_sorted else None
        first = [(s["scores"].get(t), s["fwd"].get(key)) for s in samples if s["date"] < mid_d]
        second = [(s["scores"].get(t), s["fwd"].get(key)) for s in samples if s["date"] >= mid_d]
        ic_h1 = spearman([p[0] for p in first if p[0] is not None and p[1] is not None],
                         [p[1] for p in first if p[0] is not None and p[1] is not None])
        ic_h2 = spearman([p[0] for p in second if p[0] is not None and p[1] is not None],
                         [p[1] for p in second if p[0] is not None and p[1] is not None])
        n_sig, n_hit, bull, bear = _hit_stats(rows)
        # 可执行口径（T+1 开盘、涨停不可成交、扣费）
        exec_rows = [(s["scores"].get(t), s.get("fwd_exec", {}).get(key)) for s in samples
                     if s["scores"].get(t) is not None and s.get("fwd_exec", {}).get(key) is not None]
        ex_ic_pool = spearman([r[0] for r in exec_rows], [r[1] for r in exec_rows]) if len(exec_rows) >= 8 else None
        ex_cs_vals = []
        for d in dates:
            pairs = [(s["scores"].get(t), s.get("fwd_exec", {}).get(key)) for s in samples if s["date"] == d]
            pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
            if len(pairs) >= 6:
                v = spearman([p[0] for p in pairs], [p[1] for p in pairs])
                if v is not None:
                    ex_cs_vals.append(v)
        ex_ic_cs = sum(ex_cs_vals) / len(ex_cs_vals) if ex_cs_vals else None
        ex_sig, ex_hit, _, _ = _hit_stats(exec_rows)
        # 市场状态分层（trend_up / range / trend_down）
        regime_break = {}
        for rg in ("trend_up", "range", "trend_down"):
            sub = [s for s in samples if s.get("regime") == rg]
            if len(sub) < 20:
                continue
            r_rows = [(s["scores"].get(t), s["fwd"].get(key)) for s in sub
                      if s["scores"].get(t) is not None and s["fwd"].get(key) is not None]
            r_dates = sorted(set(s["date"] for s in sub))
            r_cs = _cs_ic_list(sub, t, key, r_dates)
            r_sig, r_hit, _, _ = _hit_stats(r_rows)
            regime_break[rg] = {
                "n": len(r_rows),
                "dates": len(r_dates),
                "ic_pooled": round(spearman([r[0] for r in r_rows], [r[1] for r in r_rows]), 4) if len(r_rows) >= 8 else None,
                "ic_cross_section": round(sum(r_cs) / len(r_cs), 4) if r_cs else None,
                "n_signals": r_sig,
                "hit_rate": round(r_hit / r_sig, 4) if r_sig else None,
            }
        out[t] = {
            "n": len(rows),
            "mean_score": round(sum(xs) / len(xs), 2) if xs else None,
            "ic_pooled": round(ic_pool, 4) if ic_pool is not None else None,
            "ic_cross_section": round(ic_cs, 4) if ic_cs is not None else None,
            "ic_cs_dates": len(cs),
            "ic_cs_bootstrap": _bootstrap_mean_ci(cs),
            "ic_ir": round(ic_ir, 3) if ic_ir is not None else None,
            "ic_first_half": round(ic_h1, 4) if ic_h1 is not None else None,
            "ic_second_half": round(ic_h2, 4) if ic_h2 is not None else None,
            "n_signals": n_sig,
            "hit_rate": round(n_hit / n_sig, 4) if n_sig else None,
            "hit_rate_wilson95": _wilson_ci(n_hit, n_sig),
            "avg_fwd_if_bull": round(sum(bull) / len(bull), 3) if bull else None,
            "avg_fwd_if_bear": round(sum(bear) / len(bear), 3) if bear else None,
            "spread_pct": round(sum(bull) / len(bull) - sum(bear) / len(bear), 3) if (bull and bear) else None,
            "exec_n": len(exec_rows),
            "exec_ic_pooled": round(ex_ic_pool, 4) if ex_ic_pool is not None else None,
            "exec_ic_cross_section": round(ex_ic_cs, 4) if ex_ic_cs is not None else None,
            "exec_n_signals": ex_sig,
            "exec_hit_rate": round(ex_hit / ex_sig, 4) if ex_sig else None,
            "regime_breakdown": regime_break,
        }
    return out


def _bounded(w, lo, hi):
    """迭代投影：每轮归一化后截断到 [lo,hi]，直到落界内且 Σw=1。"""
    x = dict(w)
    for _ in range(100):
        s = sum(x.values()) or 1.0
        x = {k: v / s for k, v in x.items()}
        y = {k: max(lo, min(hi, v)) for k, v in x.items()}
        if all(abs(y[k] - x[k]) < 1e-9 for k in x):
            return y
        x = y
    s = sum(x.values()) or 1.0
    return {k: v / s for k, v in x.items()}


MIN_EFFECTIVE_IC = 0.01


def effective_ic(m):
    """稳健口径的有效 IC：只有「混合 IC 与截面 IC 同时为正」才计入，取两者较小值；
    任一为负（口径互相矛盾）或低于 MIN_EFFECTIVE_IC（噪声量级）一律记 0。
    这样避免单一聚合口径的偶然正值把某个引擎抬到权重上限。"""
    p = m.get("ic_pooled")
    c = m.get("ic_cross_section")
    if p is None or p <= 0:
        return 0.0
    if c is not None and c <= 0:
        return 0.0
    v = min(p, c) if c is not None else p
    return v if v >= MIN_EFFECTIVE_IC else 0.0


def derive_weights(metrics, n_dates, prior=None):
    prior = prior or weights.PRIOR
    ics = {t: effective_ic(metrics[t]) for t in weights.THEORIES}
    if sum(ics.values()) <= 0:
        emp = {t: 1.0 / 3.0 for t in weights.THEORIES}
    else:
        s = sum(ics.values())
        emp = {t: ics[t] / s for t in weights.THEORIES}
    lam = n_dates / float(n_dates + 20)
    blend = {t: lam * emp[t] + (1 - lam) * prior[t] for t in weights.THEORIES}
    base = _bounded(blend, weights.FLOOR, weights.CAP)
    return {"empirical": {t: round(emp[t], 4) for t in weights.THEORIES},
            "effective_ic": {t: round(ics[t], 4) for t in weights.THEORIES},
            "lambda": round(lam, 4), "blend": {t: round(blend[t], 4) for t in weights.THEORIES},
            "base": {t: round(base[t], 4) for t in weights.THEORIES}}


def derive_regime_weights(metrics, regime_dates, prior=None):
    """按市场状态分别做同一套「有效 IC → 经验权重 → 向先验收缩 → 限幅」。
    N 用该状态的截面数；样本少的区间 λ 小，自动更依赖先验，降低过拟合。"""
    prior = prior or weights.PRIOR
    out = {}
    for rg in weights.REGIMES:
        nd = int(regime_dates.get(rg, 0))
        if nd <= 0:
            continue
        ics = {}
        for t in weights.THEORIES:
            rb = (metrics.get(t) or {}).get("regime_breakdown", {}).get(rg)
            ics[t] = effective_ic(rb) if rb else 0.0
        if sum(ics.values()) <= 0:
            emp = {t: 1.0 / 3.0 for t in weights.THEORIES}
        else:
            s = sum(ics.values())
            emp = {t: ics[t] / s for t in weights.THEORIES}
        lam = nd / float(nd + 20)
        blend = {t: lam * emp[t] + (1 - lam) * prior[t] for t in weights.THEORIES}
        base = _bounded(blend, weights.FLOOR, weights.CAP)
        out[rg] = {"dates": nd, "lambda": round(lam, 4),
                   "effective_ic": {t: round(ics[t], 4) for t in weights.THEORIES},
                   "empirical": {t: round(emp[t], 4) for t in weights.THEORIES},
                   "base": {t: round(base[t], 4) for t in weights.THEORIES}}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="三引擎历史校准（滚动截面，无未来函数）")
    ap.add_argument("--symbols", nargs="*", default=DEFAULT_SYMBOLS)
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--window", type=int, default=400)
    ap.add_argument("--bars", type=int, default=800, help="每只标的日线根数（--window + 余量）")
    ap.add_argument("--flows", type=int, default=600, help="每只个股资金流历史条数")
    ap.add_argument("--horizons", default="5,20")
    ap.add_argument("--out", default=str(HERE.parent / "references" / "calibration.json"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    horizons = [int(x) for x in args.horizons.split(",") if x.strip()]

    samples, cut_dates = collect(args.symbols, args.step, args.window, horizons,
                                 bars_n=args.bars, flow_n=args.flows, verbose=not args.quiet)
    if len(samples) < 30:
        print("样本不足（%d），终止" % len(samples))
        return 1
    n_dates = len(set(s["date"] for s in samples))
    comp = {}
    for s in samples:
        mk = s.get("market") or ds.market_of(s["code"])
        comp[mk] = comp.get(mk, 0) + 1
    ff_modes = {}
    for s in samples:
        md = (s.get("modes") or {}).get("fundflow") or "none"
        ff_modes[md] = ff_modes.get(md, 0) + 1
    regimes = {}
    regime_dates = {}
    for s in samples:
        rg = s.get("regime") or "range"
        regimes[rg] = regimes.get(rg, 0) + 1
    for rg in regimes:
        regime_dates[rg] = len(set(s["date"] for s in samples if (s.get("regime") or "range") == rg))
    res = {
        "generated": date.today().isoformat(),
        "method": "rolling cross-section; no look-ahead; Spearman IC(score, forward return); hit-rate on |score|>=20; "
                  "effective IC = min(pooled IC, cross-sectional IC) only if BOTH > 0 and >= %.3f, else 0; "
                  "empirical ∝ effective IC (equal if none); shrinkage λ=N/(N+20) toward theory prior; clipped [0.20,0.50]; "
                  "robustness: date-block bootstrap (B=300) on cross-sectional IC, regime stratification (benchmark vs MA60 & 20d return), "
                  "executable return = T+1 open entry (limit-up/suspended excluded) minus %.2f%% round-trip cost" % (
                      MIN_EFFECTIVE_IC, risk.COST_ROUND_TRIP_PCT),
        "symbols": sorted(set(s["code"] for s in samples)),
        "sample": {"dates": n_dates, "samples": len(samples), "window": [cut_dates[0], cut_dates[-1]],
                   "cutoff_step_trading_days": args.step, "horizons": horizons,
                   "composition": comp, "fundflow_modes": ff_modes, "regime_composition": regimes,
                   "cost_round_trip_pct": risk.COST_ROUND_TRIP_PCT},
        "metrics": {},
        "prior": weights.PRIOR,
    }
    for h in horizons:
        res["metrics"][str(h)] = evaluate_horizon(samples, h, cut_dates)
    # 默认视界 20 日；5 日用于说明视界敏感性
    d20 = derive_weights(res["metrics"]["20"], n_dates)
    res["effective_ic_20"] = d20["effective_ic"]
    res["empirical_weights_20"] = d20["empirical"]
    res["shrinkage_lambda"] = d20["lambda"]
    res["blend_pre_clip"] = d20["blend"]
    res["base_weights"] = d20["base"]
    res["regime_base_weights"] = derive_regime_weights(res["metrics"]["20"], regime_dates)
    if "5" in res["metrics"]:
        d5 = derive_weights(res["metrics"]["5"], n_dates)
        res["base_weights_5"] = d5["base"]
        res["effective_ic_5"] = d5["effective_ic"]
        res["empirical_weights_5"] = d5["empirical"]
        res["shrinkage_lambda_5"] = d5["lambda"]

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    # 摘要
    print("\n样本：%d 个截面 × %d 只标的 = %d 条记录（%s ~ %s）" % (
        n_dates, len(res["symbols"]), len(samples), cut_dates[0], cut_dates[-1]))
    print("构成：", comp, "；资金流口径：", ff_modes, "；市场状态：", regimes)
    for h in horizons:
        print("\n== 前向 %d 日 ==" % h)
        print("%-9s %5s %9s %9s %9s %8s %8s %10s %14s" % ("引擎", "n", "IC混合", "IC截面", "ICIR", "命中率", "信号数", "多空差%", "前半/后半IC"))
        for t in weights.THEORIES:
            m = res["metrics"][str(h)][t]
            print("%-9s %5d %9s %9s %9s %8s %8d %10s %14s" % (
                t, m["n"], m["ic_pooled"], m["ic_cross_section"], m["ic_ir"],
                ("%.1f%%" % (m["hit_rate"] * 100)) if m["hit_rate"] is not None else "—",
                m["n_signals"], m["spread_pct"], "%s / %s" % (m["ic_first_half"], m["ic_second_half"])))
            bs = m.get("ic_cs_bootstrap")
            if bs:
                print("          截面IC 95%%CI [%+.3f, %+.3f]，p(≤0)=%.3f；命中率95%%CI %s；可执行口径 n=%d IC混合=%s IC截面=%s 扣费命中率=%s" % (
                    bs["lo"], bs["hi"], bs["p_le0"],
                    m.get("hit_rate_wilson95"), m.get("exec_n"), m.get("exec_ic_pooled"),
                    m.get("exec_ic_cross_section"),
                    ("%.1f%%" % (m["exec_hit_rate"] * 100)) if m.get("exec_hit_rate") is not None else "—"))
            reg = m.get("regime_breakdown") or {}
            if reg:
                print("          状态分层：" + "；".join(
                    "%s n=%d IC混合=%s 命中=%s" % (rg, v["n"], v["ic_pooled"],
                                                ("%.1f%%" % (v["hit_rate"] * 100)) if v.get("hit_rate") is not None else "—")
                    for rg, v in reg.items()))
    print("\n先验权重：", weights.PRIOR)
    print("有效IC(20日)：", d20["effective_ic"], "；经验权重(20日)：", d20["empirical"], "λ=", d20["lambda"])
    print("收缩后基础权重(20日)：", res["base_weights"])
    for rg, rw in res.get("regime_base_weights", {}).items():
        print("  状态[%s] 截面 %d，λ=%.2f，有效IC=%s → 条件基础权重=%s" % (
            rg, rw["dates"], rw["lambda"], rw["effective_ic"], rw["base"]))
    if "5" in res["metrics"]:
        print("收缩后基础权重(5日) ：", res["base_weights_5"])
    print("已写入：", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
