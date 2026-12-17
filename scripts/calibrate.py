#!/usr/bin/env python3
"""历史校准（v1.5）：用滚动截面样本评估三维九引擎的方向预测力，生成 references/calibration.json。

方法（可复现、无未来函数）：
  - 样本：一篮子跨市场指数 + 沪深个股 + 港股 + 北交所（默认 62 只），日线前复权 800 根。
  - 时点：在最近约 400 个交易日里每 10 个交易日取一个截面（约 41 个时点）。
  - 每个时点只用该日及之前的数据重跑 8 个引擎（chan/dow/wave/wyckoff/sr/chips/fundflow/hotmoney）：
    筹码用截至该日的换手率重算（窗口随切点滚动，避免价格箱体用到未来高低点）；游资用 ≤ 该日的龙虎榜记录与席位。
  - 指标：评分与前向 5/20 日收益的 Spearman 秩相关（混合 IC 与截面 IC 均值）、方向命中率（|score|>=20）、多空收益差；
    稳健性：日期块 bootstrap 95%CI、Wilson 命中率 CI、市场状态分层、T+1 开盘扣 0.15% 可执行口径。
  - 权重推导（两层）：
      维度内引擎静态权重：有效 IC → 经验权重 → 向 ENGINE_PRIOR 收缩（λ=N/(N+20)）→ 限幅 [0.10,0.70] 归一；
      维度基础权重：由「引擎静态权重合成后的维度分」再算 IC（混合/截面）→ 向 DIM_PRIOR 收缩 → 限幅 [0.20,0.50] 归一；
      分市场状态重复维度层推导 → regime_base_weights。
  - 样本外：按时间前 60% 训练（推导引擎权重与维度权重）→ 后 40% 仅做检验：报告各引擎与合成综合分的测试 IC/命中率。

用法：python calibrate.py [--symbols ...] [--step 10] [--window 400] [--horizons 5,20]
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
import chips  # noqa: E402
import datasource as ds  # noqa: E402
import dow  # noqa: E402
import fundflow  # noqa: E402
import hotmoney  # noqa: E402
import risk  # noqa: E402
import sr  # noqa: E402
import wave  # noqa: E402
import weights  # noqa: E402
import wyckoff  # noqa: E402

# 样本池：跨市场、跨行业（6 宽基指数 + 50 只沪深个股 + 4 只港股 + 2 只北交所 = 62 只）
DEFAULT_SYMBOLS = [
    # 指数（资金流按量价代理口径；无筹码/游资）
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
    # 港股（无逐股资金流/龙虎榜，自动走量价代理与中性）
    "hk00700", "hk09988", "hk03690", "hk00005",
    # 北交所（新浪日线；资金流陈旧时自动降级为量价代理）
    "bj920047", "bj920002",
]


def _r4(v, n=4):
    return round(v, n) if v is not None else None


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


def _load_symbol(code: str, bars_n: int, flow_n: int, extras: bool = True):
    bars = ds.get_kline(code, "day", bars_n)["bars"]
    flows = None
    if not _is_index(code):
        try:
            flows = ds.get_fundflow(code, flow_n)
        except ds.DataError:
            flows = None
    turn, turn_src = None, ""
    lhb, seats = None, []
    if extras and not _is_index(code):
        try:
            tv = ds.get_turnover(code, bars)
            if tv and len(tv.get("turnover") or []) >= len(bars):
                turn, turn_src = tv["turnover"], tv.get("source") or ""
        except Exception:  # noqa: BLE001
            turn, turn_src = None, ""
        try:
            lhb = ds.get_lhb(code)
        except Exception:  # noqa: BLE001
            lhb = None
        try:
            seats = ds.get_lhb_seats(code) or []
        except Exception:  # noqa: BLE001
            seats = []
    return {"bars": bars, "flows": flows, "turnover": turn, "turnover_src": turn_src,
            "lhb": lhb, "seats": seats}


def collect(symbols, step=10, window=400, horizons=(5, 20), bars_n=800, flow_n=600, verbose=True,
            use_extras=True):
    """返回 samples: [{date, code, scores:{8 engines}, modes:{...}, fwd:{5:..,20:..}, fwd_exec:{...}}]"""
    def log(m):
        if verbose:
            print("[calibrate] " + m, flush=True)

    data = {}
    for code in symbols:
        try:
            dset = _load_symbol(code, bars_n, flow_n, extras=use_extras)
            bars = dset["bars"]
            if len(bars) < 260:
                log("跳过 %s：日线不足260根（%d）" % (code, len(bars)))
                continue
            data[code] = dset
            log("已载入 %s：%d根日线%s%s" % (
                code, len(bars),
                "，资金流 %d 日" % len(dset["flows"]) if dset["flows"] else "，无逐股资金流（代理）",
                "，换手率=%s" % dset["turnover_src"] if dset["turnover"] else "，无换手率"))
        except Exception as e:  # noqa: BLE001
            log("载入失败 %s：%s" % (code, str(e)[:60]))

    base_code = "sh000300" if "sh000300" in data else next(iter(data))
    cal = data[base_code]["bars"]
    n_cal = len(cal)
    end = n_cal - max(horizons) - 1
    start = max(120, end - window)
    cut_dates = [cal[i]["date"] for i in range(start, end + 1, step)]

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
            # 逐引擎独立 try：单个引擎失败只置 None，不丢整条样本
            def _put(e, fn):
                try:
                    rec["scores"][e] = fn()
                except Exception as exc:  # noqa: BLE001
                    rec["scores"][e] = None
                    log("切点 %s %s 引擎 %s 失败：%s" % (d, code, e, str(exc)[:50]))

            _put("chan", lambda: chan.analyze(bars_t, "day")["score"])
            _put("dow", lambda: dow.analyze(bars_t, "day")["score"])
            _put("wave", lambda: wave.analyze(bars_t, "day")["score"])
            _put("wyckoff", lambda: wyckoff.analyze(bars_t, "day")["score"])
            _put("sr", lambda: sr.analyze(bars_t, "day")["score"])
            if dset["turnover"]:
                _put("chips", lambda: chips.analyze(bars_t, dset["turnover"][:i + 1], dset["turnover_src"], "day").get("score"))
            else:
                rec["scores"]["chips"] = None
            if dset["lhb"] is not None and rec["market"] != "hk":
                seats_t = [s for s in dset["seats"] if (s.get("date") or "") <= bars_t[-1]["date"]]
                _put("hotmoney", lambda: hotmoney.analyze(code, dset["lhb"], bars_t, seats=seats_t)["score"])
            else:
                rec["scores"]["hotmoney"] = None
            fl = [] if dset["flows"] is None else [x for x in dset["flows"] if x["date"] <= bars[i]["date"]]
            try:
                f = fundflow.analyze(bars_t, code, ds.market_of(code), "day", flows=fl)
                rec["scores"]["fundflow"] = f["score"]
                rec["modes"]["fundflow"] = f.get("mode")
            except Exception as exc:  # noqa: BLE001
                rec["scores"]["fundflow"] = None
                log("切点 %s %s 引擎 fundflow 失败：%s" % (d, code, str(exc)[:50]))
            rec["modes"]["chips"] = dset["turnover_src"] or "none"
            if not any(v is not None for v in rec["scores"].values()):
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


def evaluate_horizon(samples, h, cut_dates, engines=None):
    key = str(h)
    engines = engines or weights.ENGINES
    out = {}
    dates = sorted(set(s["date"] for s in samples))
    for t in engines:
        rows = [(s["scores"].get(t), s["fwd"].get(key)) for s in samples if s["scores"].get(t) is not None and s["fwd"].get(key) is not None]
        xs = [r[0] for r in rows]
        ys = [r[1] for r in rows]
        ic_pool = spearman(xs, ys)
        cs = _cs_ic_list(samples, t, key, dates)
        ic_cs = sum(cs) / len(cs) if cs else None
        if len(cs) >= 4:
            mu = sum(cs) / len(cs)
            sd = math.sqrt(sum((v - mu) ** 2 for v in cs) / (len(cs) - 1))
            ic_ir = (mu / sd) if sd > 0 else None
        else:
            ic_ir = None
        dates_sorted = sorted(dates)
        mid_d = dates_sorted[len(dates_sorted) // 2] if dates_sorted else None
        first = [(s["scores"].get(t), s["fwd"].get(key)) for s in samples if s["date"] < mid_d]
        second = [(s["scores"].get(t), s["fwd"].get(key)) for s in samples if s["date"] >= mid_d]
        ic_h1 = spearman([p[0] for p in first if p[0] is not None and p[1] is not None],
                         [p[1] for p in first if p[0] is not None and p[1] is not None])
        ic_h2 = spearman([p[0] for p in second if p[0] is not None and p[1] is not None],
                         [p[1] for p in second if p[0] is not None and p[1] is not None])
        n_sig, n_hit, bull, bear = _hit_stats(rows)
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
                "ic_pooled": _r4(spearman([r[0] for r in r_rows], [r[1] for r in r_rows])) if len(r_rows) >= 8 else None,
                "ic_cross_section": round(sum(r_cs) / len(r_cs), 4) if r_cs else None,
                "n_signals": r_sig,
                "hit_rate": round(r_hit / r_sig, 4) if r_sig else None,
            }
        out[t] = {
            "n": len(rows),
            "coverage": round(len(rows) / float(len(samples)), 3) if samples else None,
            "mean_score": round(sum(xs) / len(xs), 2) if xs else None,
            "ic_pooled": round(ic_pool, 4) if ic_pool is not None else None,
            "ic_cross_section": round(ic_cs, 4) if ic_cs is not None else None,
            "ic_cs_mean": round(ic_cs, 4) if ic_cs is not None else None,  # 报告别名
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
    """稳健口径的有效 IC：混合 IC 与截面 IC 同时为正才计入，取两者较小值；
    任一为负（口径互相矛盾）或低于 MIN_EFFECTIVE_IC（噪声量级）一律记 0。"""
    m = m or {}
    p = m.get("ic_pooled")
    c = m.get("ic_cross_section")
    if p is None or p <= 0:
        return 0.0
    if c is not None and c <= 0:
        return 0.0
    v = min(p, c) if c is not None else p
    return v if v >= MIN_EFFECTIVE_IC else 0.0


def derive_engine_weights(metrics, n_dates):
    """维度内引擎静态权重：有效 IC → 经验 → 向 ENGINE_PRIOR 收缩 → 限幅 [EFLOOR,ECAP] 归一。"""
    lam = n_dates / float(n_dates + 20)
    out, detail = {}, {}
    for dim, engs in weights.DIMENSIONS:
        ics = {e: effective_ic(metrics.get(e)) for e in engs}
        s = sum(ics.values())
        if s <= 0:
            emp = {e: 1.0 / len(engs) for e in engs}
        else:
            emp = {e: ics[e] / s for e in engs}
        prior = weights.ENGINE_PRIOR[dim]
        blend = {e: lam * emp[e] + (1 - lam) * prior.get(e, 1.0 / len(engs)) for e in engs}
        base = _bounded(blend, weights.EFLOOR, weights.ECAP)
        out[dim] = {e: round(base[e], 4) for e in engs}
        detail[dim] = {"effective_ic": {e: round(ics[e], 4) for e in engs},
                       "empirical": {e: round(emp[e], 4) for e in engs},
                       "blend": {e: round(blend[e], 4) for e in engs},
                       "prior": {e: prior.get(e, 0.0) for e in engs},
                       "base": out[dim]}
    return out, detail, lam


def build_dim_samples(samples, engine_w):
    """用引擎静态权重把每条样本的 8 引擎分合成为 3 个维度分（缺失重归一）。"""
    out = []
    for s in samples:
        d = {"date": s["date"], "code": s["code"], "regime": s.get("regime"),
             "fwd": s["fwd"], "fwd_exec": s.get("fwd_exec", {}), "scores": {}}
        for dim, engs in weights.DIMENSIONS:
            num = tot = 0.0
            for e in engs:
                v = s["scores"].get(e)
                if v is None:
                    continue
                w = (engine_w.get(dim) or {}).get(e, 1.0 / len(engs))
                num += w * v
                tot += w
            d["scores"][dim] = round(num / tot, 4) if tot > 0 else None
        out.append(d)
    return out


def derive_weights(metrics, n_dates, prior=None):
    """维度基础权重：有效 IC → 经验 → 向 DIM_PRIOR 收缩 → 限幅 [FLOOR,CAP] 归一。"""
    prior = prior or weights.DIM_PRIOR
    ics = {d: effective_ic(metrics.get(d)) for d in weights.DIM_KEYS}
    if sum(ics.values()) <= 0:
        emp = {d: 1.0 / len(weights.DIM_KEYS) for d in weights.DIM_KEYS}
    else:
        s = sum(ics.values())
        emp = {d: ics[d] / s for d in weights.DIM_KEYS}
    lam = n_dates / float(n_dates + 20)
    blend = {d: lam * emp[d] + (1 - lam) * prior[d] for d in weights.DIM_KEYS}
    base = _bounded(blend, weights.FLOOR, weights.CAP)
    return {"empirical": {d: round(emp[d], 4) for d in weights.DIM_KEYS},
            "effective_ic": {d: round(ics[d], 4) for d in weights.DIM_KEYS},
            "lambda": round(lam, 4), "blend": {d: round(blend[d], 4) for d in weights.DIM_KEYS},
            "base": {d: round(base[d], 4) for d in weights.DIM_KEYS}}


def derive_regime_weights(metrics, regime_dates, prior=None):
    """按市场状态分别做同一套「有效 IC → 经验 → 收缩 → 限幅」（维度级）。"""
    prior = prior or weights.DIM_PRIOR
    out = {}
    for rg in weights.REGIMES:
        nd = int(regime_dates.get(rg, 0))
        if nd <= 0:
            continue
        ics = {}
        for d in weights.DIM_KEYS:
            rb = (metrics.get(d) or {}).get("regime_breakdown", {}).get(rg)
            ics[d] = effective_ic(rb) if rb else 0.0
        if sum(ics.values()) <= 0:
            emp = {d: 1.0 / len(weights.DIM_KEYS) for d in weights.DIM_KEYS}
        else:
            s = sum(ics.values())
            emp = {d: ics[d] / s for d in weights.DIM_KEYS}
        lam = nd / float(nd + 20)
        blend = {d: lam * emp[d] + (1 - lam) * prior[d] for d in weights.DIM_KEYS}
        base = _bounded(blend, weights.FLOOR, weights.CAP)
        out[rg] = {"dates": nd, "lambda": round(lam, 4),
                   "effective_ic": {d: round(ics[d], 4) for d in weights.DIM_KEYS},
                   "empirical": {d: round(emp[d], 4) for d in weights.DIM_KEYS},
                   "base": {d: round(base[d], 4) for d in weights.DIM_KEYS}}
    return out


def oos_check(samples, horizons=(20,)):
    """时间切分样本外：前 60% 截面训练两层权重，后 40% 只做检验。"""
    dates = sorted(set(s["date"] for s in samples))
    if len(dates) < 6:
        return None
    k = int(len(dates) * 0.6)
    train_d, test_d = set(dates[:k]), set(dates[k:])
    train = [s for s in samples if s["date"] in train_d]
    test = [s for s in samples if s["date"] in test_d]
    if not train or not test:
        return None
    h = 20 if 20 in horizons else horizons[0]
    key = str(h)
    tr_m = evaluate_horizon(train, h, sorted(train_d))
    ew, _, _ = derive_engine_weights(tr_m, len(train_d))
    tr_dm = evaluate_horizon(build_dim_samples(train, ew), h, sorted(train_d), engines=weights.DIM_KEYS)
    dw = derive_weights(tr_dm, len(train_d))
    te_m = evaluate_horizon(test, h, sorted(test_d))

    comp = {}
    for s in test:
        num = tot = 0.0
        for dim, engs in weights.DIMENSIONS:
            v = t = 0.0
            for e in engs:
                sc = s["scores"].get(e)
                if sc is None:
                    continue
                w = ew[dim].get(e, 0.0)
                v += w * sc
                t += w
            if t <= 0:
                continue
            num += dw["base"][dim] * (v / t)
            tot += dw["base"][dim]
        if tot > 0:
            comp[(s["code"], s["date"])] = num / tot
    rows = [(comp.get((s["code"], s["date"])), s["fwd"].get(key)) for s in test]
    rows = [(x, y) for x, y in rows if x is not None and y is not None]
    ic_pool = spearman([r[0] for r in rows], [r[1] for r in rows]) if len(rows) >= 8 else None
    cs_vals = []
    for d in sorted(test_d):
        pr = [(comp.get((s["code"], s["date"])), s["fwd"].get(key)) for s in test if s["date"] == d]
        pr = [(x, y) for x, y in pr if x is not None and y is not None]
        if len(pr) >= 6:
            v = spearman([x for x, _ in pr], [y for _, y in pr])
            if v is not None:
                cs_vals.append(v)
    ic_cs = sum(cs_vals) / len(cs_vals) if cs_vals else None
    n_sig, n_hit, bull, bear = _hit_stats(rows)
    return {
        "horizon": h,
        "train_window": [min(train_d), max(train_d)], "test_window": [min(test_d), max(test_d)],
        "train_samples": len(train), "test_samples": len(test),
        "train_engine_weights": ew, "train_dim_base_weights": dw["base"],
        "engine_ic": {e: {"train_pooled": (tr_m.get(e) or {}).get("ic_pooled"),
                          "train_cs": (tr_m.get(e) or {}).get("ic_cross_section"),
                          "test_pooled": (te_m.get(e) or {}).get("ic_pooled"),
                          "test_cs": (te_m.get(e) or {}).get("ic_cross_section"),
                          "test_hit_rate": (te_m.get(e) or {}).get("hit_rate")}
                      for e in weights.ENGINES},
        "composite_test": {
            "n": len(rows),
            "ic_pooled": round(ic_pool, 4) if ic_pool is not None else None,
            "ic_cross_section": round(ic_cs, 4) if ic_cs is not None else None,
            "ic_cs_dates": len(cs_vals),
            "n_signals": n_sig,
            "hit_rate": round(n_hit / n_sig, 4) if n_sig else None,
            "hit_rate_wilson95": _wilson_ci(n_hit, n_sig),
            "spread_pct": round(sum(bull) / len(bull) - sum(bear) / len(bear), 3) if (bull and bear) else None,
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="三维九引擎历史校准（滚动截面，无未来函数）")
    ap.add_argument("--symbols", nargs="*", default=DEFAULT_SYMBOLS)
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--window", type=int, default=400)
    ap.add_argument("--bars", type=int, default=800, help="每只标的日线根数（--window + 余量）")
    ap.add_argument("--flows", type=int, default=600, help="每只个股资金流历史条数")
    ap.add_argument("--horizons", default="5,20")
    ap.add_argument("--out", default=str(HERE.parent / "references" / "calibration.json"))
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--no-extras", action="store_true", help="不加载东财换手率/龙虎榜（快速基线）")
    args = ap.parse_args(argv)
    horizons = [int(x) for x in args.horizons.split(",") if x.strip()]

    samples, cut_dates = collect(args.symbols, args.step, args.window, horizons,
                                 bars_n=args.bars, flow_n=args.flows, verbose=not args.quiet,
                                 use_extras=not args.no_extras)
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
    chip_modes = {}
    for s in samples:
        md = (s.get("modes") or {}).get("chips") or "none"
        chip_modes[md] = chip_modes.get(md, 0) + 1
    cover = {}
    for e in weights.ENGINES:
        cover[e] = round(sum(1 for s in samples if s["scores"].get(e) is not None) / float(len(samples)), 3)
    regimes = {}
    regime_dates = {}
    for s in samples:
        rg = s.get("regime") or "range"
        regimes[rg] = regimes.get(rg, 0) + 1
    for rg in regimes:
        regime_dates[rg] = len(set(s["date"] for s in samples if (s.get("regime") or "range") == rg))

    res = {
        "version": "1.5",
        "generated": date.today().isoformat(),
        "method": "v1.5 三维九引擎 rolling cross-section; no look-ahead; Spearman IC(score, forward return); "
                  "hit-rate on |score|>=20; effective IC = min(pooled IC, cross-sectional IC) only if BOTH > 0 and >= %.3f; "
                  "layer-1 engine static weights within dimension ∝ effective IC shrunk to ENGINE_PRIOR with λ=N/(N+20), clipped [%.2f,%.2f]; "
                  "layer-2 dimension base weights from IC of engine-weighted dimension score shrunk to DIM_PRIOR, clipped [%.2f,%.2f]; "
                  "regime conditional dimension weights by benchmark regime; robustness: date-block bootstrap (B=300), regime stratification, "
                  "executable return = T+1 open entry (limit-up/suspended excluded) minus %.2f%% round-trip cost; time-split OOS (60%% train / 40%% test)" % (
                      MIN_EFFECTIVE_IC, weights.EFLOOR, weights.ECAP, weights.FLOOR, weights.CAP, risk.COST_ROUND_TRIP_PCT),
        "symbols": sorted(set(s["code"] for s in samples)),
        "sample": {"dates": n_dates, "samples": len(samples), "window": [cut_dates[0], cut_dates[-1]],
                   "cutoff_step_trading_days": args.step, "horizons": horizons,
                   "composition": comp, "fundflow_modes": ff_modes, "chips_modes": chip_modes,
                   "engine_coverage": cover, "regime_composition": regimes,
                   "cost_round_trip_pct": risk.COST_ROUND_TRIP_PCT},
        "prior": weights.DIM_PRIOR,
        "engine_prior": weights.ENGINE_PRIOR,
    }

    # ---------- 引擎层（8 引擎） ----------
    res["engine_metrics"] = {}
    for h in horizons:
        res["engine_metrics"][str(h)] = evaluate_horizon(samples, h, cut_dates)
    res["metrics"] = res["engine_metrics"]["20"]  # 向后兼容别名
    e20 = res["engine_metrics"]["20"]
    ew20, ewd20, elam = derive_engine_weights(e20, n_dates)
    res["engine_weights"] = ew20
    res["engine_details"] = {"lambda": round(elam, 4), "dimensions": ewd20}
    res["engine_effective_ic"] = {e: ewd20[weights.DIM_OF[e]]["effective_ic"][e] for e in weights.ENGINES}
    res["engine_empirical"] = {e: ewd20[weights.DIM_OF[e]]["empirical"][e] for e in weights.ENGINES}
    res["engine_shrinkage_lambda"] = round(elam, 4)

    # ---------- 维度层（3 维度，输入为引擎静态权重合成后的维度分） ----------
    dim_samples20 = build_dim_samples(samples, ew20)
    dim_m20 = evaluate_horizon(dim_samples20, 20, cut_dates, engines=weights.DIM_KEYS)
    res["dim_metrics"] = {"20": dim_m20}
    d20 = derive_weights(dim_m20, n_dates)
    res["effective_ic_20"] = d20["effective_ic"]
    res["empirical_weights_20"] = d20["empirical"]
    res["shrinkage_lambda"] = d20["lambda"]
    res["blend_pre_clip"] = d20["blend"]
    res["dim_base_weights"] = d20["base"]
    res["base_weights"] = d20["base"]
    res["regime_base_weights"] = derive_regime_weights(dim_m20, regime_dates)

    if "5" in res["engine_metrics"]:
        e5 = res["engine_metrics"]["5"]
        ew5, ewd5, elam5 = derive_engine_weights(e5, n_dates)
        res["engine_weights_5"] = ew5
        res["engine_details_5"] = {"lambda": round(elam5, 4), "dimensions": ewd5}
        dim_m5 = evaluate_horizon(build_dim_samples(samples, ew5), 5, cut_dates, engines=weights.DIM_KEYS)
        res["dim_metrics"]["5"] = dim_m5
        d5 = derive_weights(dim_m5, n_dates)
        res["dim_base_weights_5"] = d5["base"]
        res["base_weights_5"] = d5["base"]
        res["effective_ic_5"] = d5["effective_ic"]
        res["empirical_weights_5"] = d5["empirical"]
        res["shrinkage_lambda_5"] = d5["lambda"]

    res["oos"] = oos_check(samples, horizons)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---------- 摘要 ----------
    print("\n样本：%d 个截面 × %d 只标的 = %d 条记录（%s ~ %s）" % (
        n_dates, len(res["symbols"]), len(samples), cut_dates[0], cut_dates[-1]))
    print("构成：", comp)
    print("资金流口径：", ff_modes, "；筹码换手口径：", chip_modes, "；市场状态：", regimes)
    print("引擎覆盖率：", cover)
    for h in horizons:
        print("\n== 前向 %d 日（引擎层） ==" % h)
        print("%-9s %5s %6s %9s %9s %8s %8s %8s %10s %14s" % ("引擎", "n", "覆盖", "IC混合", "IC截面", "ICIR", "命中率", "信号数", "多空差%", "前半/后半IC"))
        for e in weights.ENGINES:
            m = res["engine_metrics"][str(h)][e]
            print("%-9s %5d %6s %9s %9s %8s %8s %8d %10s %14s" % (
                e, m["n"], m.get("coverage"), m["ic_pooled"], m["ic_cross_section"], m["ic_ir"],
                ("%.1f%%" % (m["hit_rate"] * 100)) if m["hit_rate"] is not None else "—",
                m["n_signals"], m["spread_pct"], "%s / %s" % (m["ic_first_half"], m["ic_second_half"])))
            bs = m.get("ic_cs_bootstrap")
            if bs:
                print("          截面IC 95%%CI [%+.3f, %+.3f]，p(≤0)=%.3f；命中率95%%CI %s；可执行 n=%d IC混合=%s IC截面=%s 扣费命中率=%s" % (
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
    print("\n== 维度层（20日） ==")
    print("%-12s %5s %9s %9s %8s %8s %10s" % ("维度", "n", "IC混合", "IC截面", "ICIR", "命中率", "多空差%"))
    for d in weights.DIM_KEYS:
        m = dim_m20[d]
        print("%-12s %5d %9s %9s %8s %8s %10s" % (
            d, m["n"], m["ic_pooled"], m["ic_cross_section"], m["ic_ir"],
            ("%.1f%%" % (m["hit_rate"] * 100)) if m["hit_rate"] is not None else "—", m["spread_pct"]))
    print("\n引擎先验：", weights.ENGINE_PRIOR)
    print("有效IC(20日)：", res["engine_effective_ic"], "；λ=", res["engine_shrinkage_lambda"])
    print("引擎静态权重(20日)：", ew20)
    print("维度先验：", weights.DIM_PRIOR)
    print("维度有效IC(20日)：", d20["effective_ic"], "；经验权重：", d20["empirical"], "；λ=", d20["lambda"])
    print("收缩后维度基础权重(20日)：", res["dim_base_weights"])
    for rg, rw in res.get("regime_base_weights", {}).items():
        print("  状态[%s] 截面 %d，λ=%.2f，有效IC=%s → 条件维度权重=%s" % (
            rg, rw["dates"], rw["lambda"], rw["effective_ic"], rw["base"]))
    if "5" in res["metrics"]:
        print("引擎静态权重(5日)：", res.get("engine_weights_5"))
        print("维度基础权重(5日) ：", res.get("dim_base_weights_5"))
    oos = res.get("oos")
    if oos:
        ct = oos["composite_test"]
        print("\n== 样本外（前60%%训练 %s~%s → 后40%%检验 %s~%s，前向%d日） ==" % (
            oos["train_window"][0], oos["train_window"][1], oos["test_window"][0], oos["test_window"][1], oos["horizon"]))
        print("测试集综合分：n=%d IC混合=%s IC截面=%s 命中率=%s 多空差=%s" % (
            ct["n"], ct["ic_pooled"], ct["ic_cross_section"],
            ("%.1f%%" % (ct["hit_rate"] * 100)) if ct.get("hit_rate") is not None else "—", ct["spread_pct"]))
        for e in weights.ENGINES:
            v = oos["engine_ic"][e]
            print("  %-9s 训练 IC %s/%s → 测试 IC %s/%s" % (
                e, v["train_pooled"], v["train_cs"], v["test_pooled"], v["test_cs"]))
    print("\n已写入：", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
