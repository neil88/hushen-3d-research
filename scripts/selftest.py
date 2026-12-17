#!/usr/bin/env python3
"""离线自测 + 可选联网自测：python selftest.py [--live 600519 300750]"""
from __future__ import annotations

import argparse
import math
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import assemble  # noqa: E402
import calibrate  # noqa: E402
import chan  # noqa: E402
import fundflow  # noqa: E402
import indicators as ind  # noqa: E402
import journal  # noqa: E402
import risk  # noqa: E402
import verdicts  # noqa: E402
import weights  # noqa: E402
import wyckoff  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print("  [PASS]", name)
    else:
        FAIL.append(name)
        print("  [FAIL]", name, detail)


def make_bars(closes, vol=100000.0, start="2025-01-02", wobble=0.01):
    bars = []
    d = date.fromisoformat(start)
    for i, c in enumerate(closes):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        o = closes[i - 1] if i > 0 else c
        h = max(o, c) * (1 + wobble)
        l = min(o, c) * (1 - wobble)
        v = vol * (1 + 0.4 * math.sin(i / 3.0) + (0.5 if i % 7 == 0 else 0))
        bars.append({"date": d.isoformat(), "open": round(o, 3), "high": round(h, 3), "low": round(l, 3),
                     "close": round(c, 3), "volume": v})
        d += timedelta(days=1)
    return bars


def test_indicators():
    print("\n[1] 指标库")
    closes = [10 + i * 0.2 + math.sin(i / 4.0) for i in range(80)]
    bars = make_bars(closes)
    s5 = ind.sma([1, 2, 3, 4, 5, 6], 5)
    check("sma 数值", abs(s5[-1] - 4.0) < 1e-9 and s5[3] is None)
    dif, dea, hist = ind.macd(closes)
    check("macd 对齐", len(dif) == len(closes) and len(hist) == len(closes))
    check("macd hist 定义", all(abs(h - 2 * (a - b)) < 1e-9 for h, a, b in zip(hist[-5:], dif[-5:], dea[-5:])))
    r = ind.rsi(closes)[-1]
    m = ind.mfi(bars, 14)[-1]
    c = ind.cmf(bars, 20)[-1]
    check("rsi/mfi 范围", 0 <= r <= 100 and 0 <= m <= 100)
    check("cmf 范围", -1 <= c <= 1)
    check("obv 长度", len(ind.obv(bars)) == len(bars))
    check("vol_ratio 正数", ind.vol_ratio(bars, 5) > 0)


def test_chan_merge():
    print("\n[2] 缠论包含处理")
    bars = [
        {"date": "2025-01-02", "open": 9, "high": 10, "low": 8, "close": 9, "volume": 1},
        {"date": "2025-01-03", "open": 10, "high": 12, "low": 9, "close": 11, "volume": 1},
        {"date": "2025-01-06", "open": 10.5, "high": 11, "low": 9.5, "close": 10.8, "volume": 1},
        {"date": "2025-01-07", "open": 9, "high": 9.2, "low": 7, "close": 7.5, "volume": 1},
    ]
    merged = chan.merge_bars(bars)
    check("向上包含合并：高点取高、低点取高", len(merged) == 3 and abs(merged[1]["high"] - 12) < 1e-9 and abs(merged[1]["low"] - 9.5) < 1e-9,
          str(merged))


def test_chan_structure():
    print("\n[3] 缠论结构引擎（合成数据）")
    # 构造：下跌 40 根 → 箱体震荡 80 根 → 向上突破 50 根
    seq = []
    p = 100.0
    for i in range(40):
        p *= 0.994
        seq.append(p)
    for i in range(80):
        p = seq[-1] * (1 + 0.018 * math.sin(i / 2.2))
        seq.append(p)
    for i in range(60):
        p *= 1.006
        seq.append(p)
    bars = make_bars(seq)
    r = chan.analyze(bars, "day")
    check("返回口径 structure_proxy", r["mode"] == "structure_proxy")
    check("产生笔", r["strokes_count"] >= 4, "strokes=%d" % r["strokes_count"])
    st = r["strokes"]
    ok_conn = all(st[i]["end_date"] == st[i + 1]["start_date"] for i in range(len(st) - 1)) if len(st) > 1 else True
    ok_alt = all(st[i]["dir"] != st[i + 1]["dir"] for i in range(len(st) - 1)) if len(st) > 1 else True
    check("笔连续且方向交替", ok_conn and ok_alt)
    check("产生中枢且 zd<zg", r["centers_count"] >= 1 and all(c["zd"] < c["zg"] for c in r["centers"]),
          "centers=%d" % r["centers_count"])
    check("bias 合法", r["bias"] in ("bullish", "bearish", "neutral") and -100 <= r["score"] <= 100)
    check("主信号字段为字符串", isinstance(r["primary_signal"], str) and len(r["primary_signal"]) > 0)
    ch = r["chart"]
    check("图表数据不超过120根", len(ch["bars"]) <= 120 and len(ch["bars"]) == 120)
    _bd0, _bd1 = ch["bars"][0]["date"], ch["bars"][-1]["date"]
    check("图表笔均为窗内完整笔（无跨窗伪端点）",
          all(s0["start_date"] >= _bd0 and s0["end_date"] <= _bd1 for s0 in ch["strokes"]))
    check("图表中枢均为窗内完整中枢",
          all(c0["start_date"] >= _bd0 and c0["end_date"] <= _bd1 for c0 in ch["centers"]))
    # 包含合并后不应存在相邻包含关系
    merged = chan.merge_bars(bars)
    inc = any((merged[i]["high"] >= merged[i + 1]["high"] and merged[i]["low"] <= merged[i + 1]["low"]) or
              (merged[i]["high"] <= merged[i + 1]["high"] and merged[i]["low"] >= merged[i + 1]["low"])
              for i in range(len(merged) - 1))
    check("合并后无相邻包含", not inc)


def test_wyckoff():
    print("\n[4] 威科夫引擎")
    # 下跌 → 箱体 → 放量突破
    seq = [100 * (0.995 ** i) for i in range(70)]
    base = seq[-1]
    for i in range(50):
        seq.append(base * (1 + 0.03 * math.sin(i / 2.0)))
    for i in range(8):
        seq.append(seq[-1] * 1.012)
    bars = make_bars(seq)
    bars[-1]["volume"] *= 2.5
    w = wyckoff.analyze(bars)
    check("mode=wyckoff_proxy", w["mode"] == "wyckoff_proxy")
    check("箱体合法", w["box"]["low"] < w["box"]["high"])
    check("bias/score 合法", w["bias"] in ("bullish", "bearish", "neutral") and -100 <= w["score"] <= 100)
    check("给出失效位", w["invalidation"] and w["invalidation"]["price"] is not None)
    check("事件为列表", isinstance(w["events"], list))


def test_fundflow_proxy():
    print("\n[5] 资金流降级代理")
    bars = make_bars([50 + 3 * math.sin(i / 5.0) + i * 0.05 for i in range(120)])
    f = fundflow.analyze(bars, "hk00700", "hk")
    check("港股降级为量价代理", f["mode"] == "volume_price_proxy" and f["degraded"] is True)
    check("代理评分范围", -100 <= f["score"] <= 100)
    check("代理指标存在", f["indicators"]["mfi14"] is not None and f["indicators"]["cmf20"] is not None)


def _layer(cb, wb, fb, cs=30, ws=30, fs=30, phase="accumulation_D", state="center_breakout_hold", sig="third_buy_candidate"):
    return {"engines": {
        "chan": {"bias": cb, "score": cs, "state": state, "primary_signal": sig, "confidence": 70,
                 "invalidation": {"price": 10.0, "basis": "zg"}, "next_observation": "观察回抽"},
        "wyckoff": {"bias": wb, "score": ws, "phase": phase, "confidence": 65,
                    "invalidation": {"price": 9.0, "basis": "箱底"}, "next_observation": "观察箱体"},
        "fundflow": {"bias": fb, "score": fs, "mode": "sina_fundflow", "net5": 1.2, "confidence": 60,
                     "invalidation": {"basis": "连续3日净流出"}, "next_observation": "观察资金"},
    }}


def _ctx(idx=None, ind=None, ldr=None, tgt=None, ind_meta=None):
    return {"name": "测试标的", "code": "sh600000", "is_index": False,
            "industry": ind_meta or {"name": "测试行业", "source": "sina49", "rs_20": 3.0, "rs_60": 5.0},
            "layers": {"index": idx, "industry": ind, "leader": ldr, "target": tgt}}


def test_assemble():
    print("\n[6] 合议与背景参考")
    neutral = _layer("neutral", "neutral", "neutral", 5, 5, 5, phase="accumulation_B", state="center_oscillation", sig="none")
    bull = _layer("bullish", "bullish", "bullish", 40, 40, 40)
    mixed = _layer("bullish", "bullish", "bearish", 35, 30, -35, phase="accumulation_C_spring")
    bear_idx = _layer("bearish", "bearish", "bearish", -40, -40, -40, phase="distribution_D", state="below_center", sig="third_sell_candidate")

    r1 = assemble.evaluate(_ctx(idx=neutral, ind=neutral, ldr=neutral, tgt=bull))
    check("强共振但无30分钟数据 → 待触发确认", r1["conclusion"]["label"] == "偏多共振·待触发确认", r1["conclusion"]["label"])
    bull30 = _layer("bullish", "bullish", "bullish", 40, 40, 40)
    bull30["engines"]["chan_30m"] = {"bias": "bullish", "score": 30, "state": "center_breakout_hold",
                                     "primary_signal": "third_buy_candidate", "confidence": 70}
    r1b = assemble.evaluate(_ctx(idx=neutral, ind=neutral, ldr=neutral, tgt=bull30))
    check("强共振+30分钟确认 → 可跟踪", r1b["conclusion"]["label"] == "强共振·可跟踪", r1b["conclusion"]["label"])

    r2 = assemble.evaluate(_ctx(idx=bear_idx, ind=neutral, ldr=neutral, tgt=bull))
    check("环境门未通过仅作参考，不改变评级", r2["gates"][0]["status"] == "fail" and r2["conclusion"]["label"] == "偏多共振·待触发确认", r2["conclusion"]["label"])

    r3 = assemble.evaluate(_ctx(idx=neutral, ind=bull, ldr=neutral, tgt=mixed))
    check("两多一空 → 分歧观察", r3["resonance"]["verdict"].startswith("分歧") and "观察" in r3["conclusion"]["label"],
          r3["resonance"]["verdict"] + "/" + r3["conclusion"]["label"])

    r4 = assemble.evaluate(_ctx(idx=neutral, ind=None, ldr=None, tgt=bear_idx))
    check("行业缺失不阻断；空头共振", r4["gates"][1]["status"] == "skipped" and "空头" in r4["conclusion"]["label"], r4["conclusion"]["label"])

    # 行业门：20日超额为负 → fail
    r5 = assemble.evaluate(_ctx(idx=neutral, ind=bull, ldr=neutral, tgt=bull,
                                ind_meta={"name": "测试行业", "source": "sina49", "rs_20": -2.0, "rs_60": 1.0}))
    check("行业门相对强度为负 → fail 但仅作参考", r5["gates"][1]["status"] == "fail" and r5["conclusion"]["label"] == "偏多共振·待触发确认", r5["conclusion"]["label"])

    r7 = assemble.evaluate(_ctx(idx=neutral, ind=bull, ldr=bear_idx, tgt=bull30))
    check("龙头门 warn 仅作风向参考，不降档", r7["gates"][2]["status"] == "warn" and r7["conclusion"]["label"] == "强共振·可跟踪", r7["conclusion"]["label"])

    # 指数输入
    r6 = assemble.evaluate({"is_index": True, "layers": {"index": _layer("bullish", "bullish", "bullish", 40, 40, 40)}})
    check("指数输入结论", "指数" in r6["conclusion"]["label"] and r6["conclusion"]["stance"].startswith("偏多"), r6["conclusion"]["label"])

    # 加权综合与评级
    check("合议结果含加权综合分", r1["composite"]["score"] == 40.0 and r1["composite"]["bias"] == "bullish", str(r1["composite"].get("score")))
    check("评级：待确认=B / 可跟踪=A", r1["conclusion"].get("grade") == "B" and r1b["conclusion"].get("grade") == "A",
          "%s/%s" % (r1["conclusion"].get("grade"), r1b["conclusion"].get("grade")))
    check("评级：空头共振=D", r4["conclusion"].get("grade") == "D", str(r4["conclusion"].get("grade")))
    check("合议结果含三段分项结论", all(r1["verdicts"]["target"][t]["available"] for t in ("chan", "wyckoff", "fundflow")))
    check("一句话结论含权重贡献", "权重贡献" in r1["conclusion"].get("summary", ""))

    # 真实资金流质量=1.0，量价代理=0.75（防止 mode 在层级聚合中丢失）
    real_layer = _layer("bullish", "bullish", "bullish", 40, 40, 40)
    real_agg = assemble.layer_aggregate(real_layer, "target")
    check("真实个股资金流质量=1.00", real_agg["weights"]["fundflow"]["quality"] == 1.0, str(real_agg["weights"]["fundflow"]))
    proxy_layer = _layer("bullish", "bullish", "bullish", 40, 40, 40)
    proxy_layer["engines"]["fundflow"]["mode"] = "volume_price_proxy"
    proxy_agg = assemble.layer_aggregate(proxy_layer, "target")
    check("量价代理资金流质量=0.75", proxy_agg["weights"]["fundflow"]["quality"] == 0.75
          and proxy_agg["weights"]["fundflow"]["weight"] < real_agg["weights"]["fundflow"]["weight"])


def test_weights():
    print("\n[7] 权重体系")
    bw = weights.base_weights()
    check("基础权重合计为1且限幅[0.20,0.50]", abs(sum(bw.values()) - 1.0) < 1e-6 and all(0.20 <= v <= 0.50 for v in bw.values()), str(bw))
    bw5 = weights.base_weights(5)
    check("5日基础权重合法", abs(sum(bw5.values()) - 1.0) < 1e-6 and all(0.20 <= v <= 0.50 for v in bw5.values()), str(bw5))

    sc = {
        "chan": {"score": 40, "confidence": 70, "bias": "bullish"},
        "wyckoff": {"score": 20, "confidence": 60, "bias": "bullish"},
        "fundflow": {"score": -30, "confidence": 65, "bias": "bearish"},
    }
    c = weights.compute("target", sc)
    check("动态权重合计100%", abs(sum(w["weight"] for w in c["weights"].values()) - 1.0) < 1e-3)
    check("综合分=Σ权重×评分", abs(c["score"] - sum(w["contrib"] for w in c["weights"].values())) < 0.1, str(c["score"]))
    # 校准权重下资金行为维度基础权重 50%：-30 分的空头维度权重更高，两多一空仍可为中性（权重非等权）
    check("权重非等权：空头维度权重更高→两多一空为中性", c["bias"] == "neutral", "%s/%s" % (c["score"], c["bias"]))
    sc_bull = {**sc, "chan": {**sc["chan"], "score": 60}, "wyckoff": {**sc["wyckoff"], "score": 30},
               "fundflow": {**sc["fundflow"], "score": -10}}
    cb = weights.compute("target", sc_bull)
    check("多头维度占优→加权综合偏多", cb["bias"] == "bullish", "%s/%s" % (cb["score"], cb["bias"]))

    # 置信度更高者权重更高
    lo = weights.compute("target", {**sc, "chan": {**sc["chan"], "confidence": 40}})
    check("置信度上调→动态权重上调", c["weights"]["chan"]["weight"] > lo["weights"]["chan"]["weight"])

    # 缺失引擎重归一
    m = weights.compute("target", {"chan": sc["chan"], "wyckoff": sc["wyckoff"]})
    check("缺失引擎重归一", "fundflow" not in m["weights"] and abs(sum(w["weight"] for w in m["weights"].values()) - 1.0) < 1e-3)

    # 数据质量：代理 < 真实；行业 < 标的
    sc_proxy = {**sc, "fundflow": {**sc["fundflow"], "mode": "volume_price_proxy"}}
    sc_real = {**sc, "fundflow": {**sc["fundflow"], "mode": "sina_fundflow"}}
    cp = weights.compute("target", sc_proxy)
    cr = weights.compute("target", sc_real)
    check("量价代理资金流权重更低", cp["weights"]["fundflow"]["weight"] < cr["weights"]["fundflow"]["weight"])
    ci = weights.compute("industry", sc_real)
    check("行业合成指数质量折价", ci["weights"]["chan"]["quality"] < cr["weights"]["chan"]["quality"])

    # 市场状态条件权重
    up = make_bars([10 + i * 0.05 for i in range(130)])
    down = make_bars([10 - i * 0.03 for i in range(130)])
    flat = make_bars([10 + (0.08 if i % 2 else -0.08) for i in range(130)])
    check("市场状态：上行/下行/震荡", weights.regime_from_bars(up) == "trend_up"
          and weights.regime_from_bars(down) == "trend_down" and weights.regime_from_bars(flat) == "range",
          str((weights.regime_from_bars(up), weights.regime_from_bars(down), weights.regime_from_bars(flat))))
    rw_all = weights.load_calibration().get("regime_base_weights") or {}
    check("校准含三种状态条件权重", all(k in rw_all for k in ("trend_up", "range", "trend_down")), str(list(rw_all)))
    bt = weights.base_weights(20, "trend_up")
    check("条件基础权重合法且合计为1", abs(sum(bt.values()) - 1.0) < 1e-6 and all(0.20 <= v <= 0.50 for v in bt.values()), str(bt))
    cu = weights.compute("target", sc, regime="trend_up")
    check("条件权重随市场状态变化", abs(cu["weights"]["fundflow"]["base"] - bt["behavior"]) < 1e-9
          and cu.get("regime") == "trend_up")


def test_verdicts():
    print("\n[8] 分项结论文本")
    layer = _layer("bullish", "bearish", "bullish", 35, -40, 30)
    v = verdicts.for_layer(layer, "target")
    check("三段均可用且文本完整", all(v[t]["available"] and len(v[t]["text"]) > 50 for t in ("chan", "wyckoff", "fundflow")))
    check("缠论结论含关键位", "关键位" in v["chan"]["text"] and "structure_proxy" in v["chan"]["text"])
    check("威科夫结论含箱体与阶段", "威科夫" in v["wyckoff"]["text"] and "箱体" in v["wyckoff"]["text"])
    check("资金流结论含口径提示", "新浪个股资金流" in v["fundflow"]["text"] and "分档推断" in v["fundflow"]["caveat"])
    check("headline 为短句", all(len(v[t]["headline"]) < 60 for t in ("chan", "wyckoff", "fundflow")))

    proxy = {"engines": {"fundflow": {"bias": "neutral", "score": 5, "confidence": 55, "mode": "volume_price_proxy",
                                      "indicators": {"mfi14": 48.0, "cmf20": 0.02, "obv_slope20": 0.01, "vol_ratio5": 1.1},
                                      "next_observation": "观察"}}}
    vp = verdicts.for_layer(proxy, "target")["fundflow"]
    check("资金流代理结论明确降级", vp["available"] and "量价代理" in vp["text"] and "volume_price_proxy" in vp["caveat"])

    vn = verdicts.for_layer({"engines": {}}, "target")
    check("缺失引擎输出数据缺失", all(not vn[t]["available"] and "数据缺失" in vn[t]["text"] for t in ("chan", "wyckoff", "fundflow")))


def test_risk():
    print("\n[10] 风险标记与可交易性")
    check("涨跌幅限制分板块", risk.limit_pct("sh600519") == 10.0 and risk.limit_pct("sz300750") == 20.0
          and risk.limit_pct("sh688981") == 20.0 and risk.limit_pct("bj920047") == 30.0
          and risk.limit_pct("sh600519", "*ST测试") == 5.0 and risk.limit_pct("hk00700") == 0.0,
          str([risk.limit_pct(c) for c in ("sh600519", "sz300750", "sh688981", "bj920047", "hk00700")]))
    ok, reason, px = risk.can_enter_next_open("sh600519", "", 10.0, {"open": 10.2, "volume": 100.0})
    check("正常开盘可成交", ok and px == 10.2 and not reason)
    bad, reason, _ = risk.can_enter_next_open("sh600519", "", 10.0, {"open": 11.0, "volume": 100.0})
    check("涨停开盘不可成交", (not bad) and "涨停" in reason, reason)
    sus, reason, _ = risk.can_enter_next_open("sh600519", "", 10.0, {"open": 10.0, "volume": 0})
    check("无成交量不可成交", (not sus) and "成交量" in reason, reason)
    bars_r = make_bars([10 + 0.1 * i for i in range(130)])
    bars_r[-1] = dict(bars_r[-1], open=bars_r[-2]["close"] * 1.06)
    d = risk.detect("sh600519", "测试股", bars_r, bars_r)
    codes = {f["code"] for f in d["flags"]}
    check("风险标记：跳空/放量可触发", "GAP" in codes and d["max_level"] in ("medium", "high", "low"), str(codes))
    st = risk.detect("sh600519", "*ST测试", bars_r, bars_r)
    check("风险标记：ST 为 high", any(f["code"] == "ST" and f["level"] == "high" for f in st["flags"]))
    lag = risk.detect("sh600519", "测试股", bars_r, make_bars([10 + 0.05 * i for i in range(140)]))
    check("风险标记：停牌/数据滞后", any(f["code"] == "SUSPEND" for f in lag["flags"]), str(lag["flags"]))


def test_calibration_helpers():
    print("\n[11] 校准稳健性工具")
    bs = calibrate._bootstrap_mean_ci([0.10, 0.05, 0.12, 0.08, 0.15, -0.02, 0.09, 0.11])
    check("bootstrap 返回区间与 p", bs is not None and bs["lo"] <= bs["hi"] and 0.0 <= bs["p_le0"] <= 1.0, str(bs))
    bs0 = calibrate._bootstrap_mean_ci([-0.1, -0.05, -0.12, -0.08, -0.15, -0.02, -0.09, -0.11])
    check("全负样本 p(≤0)=1", bs0 is not None and bs0["p_le0"] == 1.0)
    ci = calibrate._wilson_ci(30, 50)
    check("命中率 Wilson 区间合法", ci is not None and 0 <= ci[0] < ci[1] <= 1 and abs(ci[0] - 0.461) < 0.05, str(ci))
    n_sig, n_hit, bull, bear = calibrate._hit_stats([(25, 2.0), (-22, -1.0), (5, 3.0), (-30, 1.0)])
    check("命中统计按 ±20 阈值", n_sig == 3 and n_hit == 2 and len(bull) == 1 and len(bear) == 2)


def test_journal():
    print("\n[9] 复盘记录与统计")
    import tempfile
    tmp = Path(tempfile.gettempdir()) / "hushen_journal_selftest.json"
    if tmp.exists():
        tmp.unlink()
    ctx = {"code": "sh600000", "name": "测试股", "market": "sh", "is_index": False,
           "last_date": "2025-06-30", "quote": {"price": 99.9},
           "layers": {"target": {"last_close": 10.0, "engines": {
               "chan": {"invalidation": {"price": 9.5, "basis": "跌破中枢下沿"}},
               "wyckoff": {"invalidation": {"price": 11.0, "basis": "箱顶/UTAD高点（升破则派发逻辑失效）"},
                           "box": {"low": 9.6, "high": 10.8}},
               "fundflow": {"mode": "sina_fundflow"}}}}}
    res = {"composite": {"score": 30.0, "bias": "bullish",
                         "weights": {"chan": {"pct": 40.0, "score": 30, "bias": "bullish", "confidence": 60, "quality": 1.0},
                                     "fundflow": {"pct": 60.0, "score": 15, "bias": "neutral", "confidence": 55, "quality": 1.0}}},
           "conclusion": {"grade": "B", "label": "偏多共振·待触发确认", "stance": "偏多（研究）",
                          "invalidation": ["结构失效位 9.5：跌破中枢下沿", "资金流：连续3日净流出转弱"]},
           "verdicts": {"target": {t: {"headline": t + "-h"} for t in ("chan", "wyckoff", "fundflow")}}}
    rec = journal.record(ctx, res, path=tmp)
    check("记录写入并取截至日收盘（非实时快照）", rec["baseline_close"] == 10.0 and rec["id"] == "sh600000@2025-06-30",
          str(rec.get("baseline_close")))
    check("记录含综合分与权重", rec["composite"]["score"] == 30.0 and rec["weights"]["chan"]["pct"] == 40.0)
    check("记录区分失效位与条件",
          len(rec["invalidation"]) == 2 and rec["invalidation"][1]["direction"] == "above"
          and len(rec["invalidation_conditions"]) == 1)
    journal.record(ctx, res, path=tmp)
    check("同 id 记录覆盖不重复", len(journal.load(tmp)["records"]) == 1)

    from datetime import datetime as _dt, timedelta as _td
    d0 = _dt(2025, 6, 30)
    bars = [{"date": "2025-06-30", "high": 10.1, "low": 9.9, "close": 10.0}]
    for i in range(1, 27):
        c = 10.0 + i * 0.05
        bars.append({"date": (d0 + _td(days=i)).strftime("%Y-%m-%d"), "high": c + 0.05, "low": c - 0.05, "close": c})
    check("未满 horizon 不回填", journal.review_one(rec, bars[:10]) is None)
    rv = journal.review_one(rec, bars)
    check("回填前向收益与方向命中",
          rv is not None and abs(rv["forward_return_pct"] - 10.0) < 0.05 and rv["direction_hit"] is True,
          str(rv and rv["forward_return_pct"]))
    check("引擎命中按 ±20 阈值", rv["engine_hits"]["chan"] is True and rv["engine_hits"]["fundflow"] is None)
    br = {x["engine"]: x for x in rv["invalidation_breaches"]}
    check("失效位击穿判定（上破/未下破）", br["wyckoff"]["breached"] is True and br["chan"]["breached"] is False)

    bear = dict(rec)
    bear["record_id"] = "x"
    bear["composite"] = dict(rec["composite"], bias="bearish")
    bear["horizon"] = 5
    bear["id"] = "sh600000@bear"
    falling = [{"date": "2025-06-30", "high": 10.1, "low": 9.9, "close": 10.0}]
    for i in range(1, 8):
        c = 10.0 - i * 0.08
        falling.append({"date": (d0 + _td(days=i)).strftime("%Y-%m-%d"), "high": c + 0.05, "low": c - 0.05, "close": c})
    rvb = journal.review_one(bear, falling)
    check("偏空命中判定（下跌为命中）", rvb is not None and rvb["direction_hit"] is True and rvb["forward_return_pct"] < 0)

    journal.review(tmp, fetcher=lambda code: bars)
    st = journal.stats(tmp)
    check("统计：综合命中率与引擎统计",
          st["reviewed"] == 1 and st["composite"]["hit_rate"] == 1.0 and st["engines"]["chan"]["hit_rate"] == 1.0,
          str(st.get("composite")))
    check("统计文本可读", "复盘统计" in journal.format_stats(st) and "命中率" in journal.format_stats(st))
    txt = journal.format_stats({"total_records": 3, "reviewed": 0})
    check("无到期记录提示", "暂无已到期记录" in txt)
    tmp.unlink()

    # 可执行口径：T+1 开盘买入、扣费、涨停过滤
    tmp2 = Path(tempfile.gettempdir()) / "hushen_journal_exec_selftest.json"
    if tmp2.exists():
        tmp2.unlink()
    rec2 = journal.record(ctx, res, path=tmp2)
    rec2 = dict(rec2, horizon=5)
    bars_open = [{"date": "2025-06-30", "open": 10.0, "high": 10.1, "low": 9.9, "close": 10.0, "volume": 1000.0}]
    for i in range(1, 8):
        c = 10.0 + i * 0.1
        bars_open.append({"date": (d0 + _td(days=i)).strftime("%Y-%m-%d"), "open": c - 0.05, "high": c + 0.05,
                          "low": c - 0.08, "close": c, "volume": 1000.0})
    rv2 = journal.review_one(rec2, bars_open)
    check("可执行口径可成交且扣费", rv2 and rv2["entry_tradable"] is True and rv2["cost_pct"] == 0.15
          and rv2["forward_return_next_open_pct"] is not None and rv2["net_return_pct"] is not None
          and abs(rv2["forward_return_next_open_pct"] - rv2["net_return_pct"] - 0.15) < 0.01, str(rv2))
    limit_bars = [dict(b) for b in bars_open]
    limit_bars[1] = dict(limit_bars[1], open=11.0)  # 次日开盘涨停（10%）
    rv3 = journal.review_one(rec2, limit_bars)
    check("可执行口径涨停不可成交", rv3 and rv3["entry_tradable"] is False and rv3["net_return_pct"] is None
          and "涨停" in rv3["entry_note"], str(rv3 and rv3.get("entry_note")))
    d = journal.load(tmp2)
    d["records"][0]["horizon"] = 5
    journal.save(d, tmp2)
    journal.review(tmp2, fetcher=lambda code: bars_open)
    st2 = journal.stats(tmp2)
    ex = st2.get("executable") or {}
    check("可执行统计输出", ex.get("tradable_records") == 1 and ex.get("avg_net_return_pct") is not None
          and ex.get("net_hit_rate") == 1.0, str(ex))
    check("可执行统计文本", "可执行口径" in journal.format_stats(st2) and "扣费后" in journal.format_stats(st2))
    tmp2.unlink()


def test_v15_engines():
    print("\n[12] v1.5 新引擎（道氏/波浪/支撑压力/筹码/游资/情绪/事件）")
    import chips
    import datasource as ds
    import dow
    import events
    import hotmoney
    import sentiment
    import sr
    import wave

    # 分形枢轴：先涨后跌再涨的合成序列应产生交替 H/L
    seq = ([10 + i * 0.1 for i in range(30)] + [13 - i * 0.1 for i in range(30)]
           + [10 + i * 0.1 for i in range(30)] + [13 - i * 0.1 for i in range(30)]
           + [10 + i * 0.1 for i in range(30)])
    bars = make_bars(seq)
    pts = ind.fractal_pivots(bars, k=4)
    check("fractal_pivots 交替且有序", len(pts) >= 3 and all(pts[i]["kind"] != pts[i + 1]["kind"] for i in range(len(pts) - 1))
          and all(pts[i]["i"] < pts[i + 1]["i"] for i in range(len(pts) - 1)), str([(p["kind"], p["i"]) for p in pts[:6]]))

    # 道氏
    bars_up = make_bars([10 * (1.004 ** i) + 0.15 * math.sin(i / 5.0) for i in range(170)])
    d = dow.analyze(bars_up, "day")
    check("道氏：mode=dow_proxy 且字段完整",
          d["mode"] == "dow_proxy" and d["bias"] in ("bullish", "bearish", "neutral") and -100 <= d["score"] <= 100
          and d.get("invalidation") is not None and d.get("chart") and "pivots" in d and "primary_week" in d,
          str({k: d.get(k) for k in ("bias", "score", "trend")}))

    # 波浪
    w = wave.analyze(make_bars([10 + 0.9 * math.sin(i / 6.0) + i * 0.02 for i in range(170)]), "day")
    check("波浪：mode=wave_proxy 且 ZigZag/斐波那契完整",
          w["mode"] == "wave_proxy" and 3.0 <= w["zigzag_pct"] <= 8.0 and isinstance(w.get("fib"), dict)
          and "points" in (w.get("chart") or {}) and w["bias"] in ("bullish", "bearish", "neutral"),
          str({k: w.get(k) for k in ("bias", "score", "zigzag_pct")}))

    # 支撑压力
    s = sr.analyze(bars_up, "day")
    check("支撑压力：层级/空间/赔率字段完整",
          s["mode"] == "sr_proxy" and isinstance(s.get("supports"), list) and isinstance(s.get("resistances"), list)
          and s.get("nearest_support") is not None and s.get("range_position") is not None
          and -100 <= s["score"] <= 100 and s.get("chart") is not None,
          str({k: s.get(k) for k in ("bias", "score", "rr")}))
    check("支撑压力：最近支撑低于现价、最近压力高于现价",
          s["nearest_support"]["price"] < bars_up[-1]["close"] < s["nearest_resistance"]["price"],
          str((s["nearest_support"]["price"], bars_up[-1]["close"], s["nearest_resistance"]["price"])))

    # 筹码
    turnover = [2.5] * len(bars_up)
    c = chips.analyze(bars_up, turnover, "eastmoney_history", "day")
    check("筹码：分布/获利盘/成本/峰值完整",
          c["mode"] == "chips_proxy" and 0.0 <= c["profit_ratio"] <= 1.0 and c["avg_cost"] > 0
          and len(c["chart"]["hist"]) == 50 and c["turnover_source"] == "eastmoney_history"
          and "peak_price" in c and -100 <= c["score"] <= 100,
          str({k: c.get(k) for k in ("profit_ratio", "avg_cost", "score")}))
    ser = chips.series(bars_up, turnover)
    check("筹码 series 与 bars 等长且逐日有值", len(ser) == len(bars_up) and ser[0] is not None and ser[-1] is not None)
    c_none = chips.analyze(bars_up, None, "", "day")
    check("筹码：缺换手率时输出不可得而不是报错", c_none["score"] is None and c_none["mode"] == "insufficient_data")

    # 游资
    h_bars = make_bars([10 + 0.05 * i for i in range(120)])
    as_of = h_bars[-1]["date"]
    rec = {"date": as_of, "buy_yi": 2.0, "sell_yi": 0.5, "net_yi": 1.5, "deal_yi": 10.0,
           "amount_yi": 40.0, "explain": "机构专用买入", "change_pct": 9.9, "d1": None, "d5": None, "turnover": 5.0}
    seats = [{"date": as_of, "name": "机构专用", "buy_yi": 1.5, "sell_yi": 0.0, "prob3": 60.0},
             {"date": as_of, "name": "中信证券股份有限公司上海溧阳路证券营业部", "buy_yi": 0.5, "sell_yi": 0.1, "prob3": 55.0}]
    h = hotmoney.analyze("sz300115", [rec], h_bars, seats=seats)
    check("游资：机构+知名游资净买→偏多",
          h["mode"] == "hotmoney_proxy" and h["score"] >= 20 and h["bias"] == "bullish"
          and h["inst"] is True and len(h["famous_seats"]) >= 1 and h["lhb_count_60"] == 1
          and abs(h["net_ratio_pct"] - 3.8) < 0.1 and h.get("net_ratio_base") == "当日总成交额",
          str({k: h.get(k) for k in ("score", "bias", "inst", "seat_kinds")}))
    h0 = hotmoney.analyze("sz300115", [], h_bars)
    check("游资：近60日未上榜按中性低置信", h0["score"] == 0 and h0["bias"] == "neutral" and h0["confidence"] == 38)
    check("游资：席位分类", hotmoney._classify_seat("机构专用") == "机构"
          and hotmoney._classify_seat("深股通专用") == "北向"
          and hotmoney._classify_seat("东方财富证券拉萨团结路") == "拉萨（散户/量化）"
          and hotmoney._classify_seat("中信证券上海溧阳路") == "知名游资")

    # 情绪
    raw = {"date": "2026-12-17", "intraday": False,
           "zt": {"tc": 80, "pool": [{"code": "300115", "lbc": 5, "hybk": "电子", "amount_yi": 12.0},
                                      {"code": "000001", "lbc": 2, "hybk": "银行", "amount_yi": 5.0}]},
           "zb": {"tc": 10, "pool": []}, "dt": {"tc": 3, "pool": []}}
    st = sentiment.analyze(raw, "sz300115")
    check("情绪：阶段判定与标的池状态",
          st["available"] and st["stage"] == "发酵" and st["zt"] == 80 and st["max_lianban"] == 5
          and abs(st["zb_rate"] - 11.1) < 0.2 and (st.get("target") or {}).get("status") == "涨停",
          str({k: st.get(k) for k in ("stage", "zt", "zb_rate", "max_lianban")}))
    st2 = sentiment.analyze({"date": "2026-12-17", "intraday": True,
                             "zt": {"tc": 25, "pool": [{"code": "000002", "lbc": 2, "hybk": "地产"}]},
                             "zb": {"tc": 20, "pool": []}, "dt": {"tc": 5, "pool": []}}, None)
    check("情绪：低位+高炸板率→退潮", st2["available"] and st2["stage"] == "退潮", st2.get("stage"))

    # 事件（解禁）：用桩替换网络调用
    old = ds.get_lockups
    ds.get_lockups = lambda code: [{"date": "2026-12-25", "shares_wan": 1000.0, "ftype": "首发原股东限售股份"},
                                   {"date": "2027-06-01", "shares_wan": 500.0, "ftype": "其他"}]
    try:
        ev = events.lockup_events("sh600519", quote={"nmc_yi": 100.0, "price": 50.0}, as_of="2026-12-17")
    finally:
        ds.get_lockups = old
    up = (ev.get("upcoming") or [])
    check("解禁事件：窗口过滤与占流通股比例",
          ev.get("available") and len(up) == 1 and up[0]["date"] == "2026-12-25" and abs(up[0]["ratio_pct"] - 5.0) < 0.01,
          str(ev))


def test_v15_weights_and_verdicts():
    print("\n[13] v1.5 三维两层权重 / 结论 / 风险计划 / 校准推导")
    check("三维引擎表完整（8 个计分引擎）",
          len(weights.ENGINES) == 8 and sum(len(v) for _, v in weights.DIMENSIONS) == 8
          and set(weights.ENGINE_PRIOR) == set(weights.DIM_KEYS))
    sc8 = {"chan": {"score": 30, "confidence": 70, "bias": "bullish"},
           "dow": {"score": 20, "confidence": 65, "bias": "bullish"},
           "wave": {"score": 0, "confidence": 50, "bias": "neutral"},
           "wyckoff": {"score": 15, "confidence": 60, "bias": "neutral"},
           "sr": {"score": -10, "confidence": 60, "bias": "neutral"},
           "chips": {"score": 10, "confidence": 60, "bias": "neutral", "turnover_source": "eastmoney_history"},
           "fundflow": {"score": 25, "confidence": 60, "bias": "bullish", "mode": "sina_fundflow"},
           "hotmoney": {"score": 30, "confidence": 55, "bias": "bullish", "seats": [{"name": "x"}]}}
    c8 = weights.compute("target", sc8)
    check("8 引擎全部进入权重且合计100%",
          set(c8["weights"]) == set(weights.ENGINES)
          and abs(sum(v["weight"] for v in c8["weights"].values()) - 1.0) < 1e-3
          and abs(sum(v["weight"] for v in c8["dimensions"].values()) - 1.0) < 1e-6)
    check("综合分=Σ维度贡献", abs(c8["score"] - sum(v["contrib"] for v in c8["dimensions"].values())) < 0.15,
          str((c8["score"], sum(v["contrib"] for v in c8["dimensions"].values()))))
    check("三维计数：n_bull/n_bear/n_neutral", c8["n_avail"] == 3 and c8["n_bull"] + c8["n_bear"] + c8["n_neutral"] == 3)
    check("维度基础权重限幅[0.20,0.50]", all(0.20 <= v <= 0.50 for v in weights.base_weights().values()),
          str(weights.base_weights()))
    for dim, engs in weights.DIMENSIONS:
        ew = weights.engine_weights(dim)
        check("引擎静态权重合法[%s]" % dim,
              abs(sum(ew.values()) - 1.0) < 1e-6 and set(ew) == set(engs)
              and all(0.10 - 1e-9 <= v <= 0.70 + 1e-9 for v in ew.values()), str(ew))
    # 筹码质量：真实换手 > 估算
    q_real = weights.compute("target", sc8)["weights"]["chips"]["weight"]
    q_est = weights.compute("target", {**sc8, "chips": {**sc8["chips"], "turnover_source": "estimated_float_shares"}})["weights"]["chips"]["weight"]
    check("筹码：估算换手率权重更低（quality 0.75）", q_est < q_real)

    cal = weights.load_calibration()
    check("校准 v1.5 含引擎权重/维度权重/两层指标",
          cal.get("version") == "1.5"
          and set((cal.get("engine_weights") or {}).keys()) == set(weights.DIM_KEYS)
          and set(cal.get("dim_base_weights") or {}) == set(weights.DIM_KEYS)
          and set(((cal.get("engine_metrics") or {}).get("20") or {}).keys()) == set(weights.ENGINES)
          and set(((cal.get("dim_metrics") or {}).get("20") or {}).keys()) == set(weights.DIM_KEYS))
    oos = cal.get("oos") or {}
    check("样本外检验已写入", bool(oos) and (oos.get("composite_test") or {}).get("ic_pooled") is not None,
          str((oos.get("composite_test") or {}).get("ic_pooled")))
    check("校准含 bootstrap CI 与可执行口径",
          all(k in ((cal.get("engine_metrics") or {}).get("20") or {}).get("chan", {})
              for k in ("ic_cs_bootstrap", "hit_rate_wilson95", "exec_ic_pooled", "regime_breakdown")))

    # 引擎权重推导与有效 IC 规则
    fm = {e: {"ic_pooled": 0.05, "ic_cross_section": 0.04} for e in weights.ENGINES}
    ew, det, lam = calibrate.derive_engine_weights(fm, 41)
    check("引擎权重推导：全正IC→限幅归一",
          all(abs(sum(v.values()) - 1.0) < 1e-6 and all(0.10 - 1e-9 <= x <= 0.70 + 1e-9 for x in v.values())
              for v in ew.values()), str(ew))
    check("有效 IC：方向矛盾/低于阈值记 0",
          calibrate.effective_ic({"ic_pooled": 0.04, "ic_cross_section": -0.01}) == 0.0
          and calibrate.effective_ic({"ic_pooled": 0.005, "ic_cross_section": 0.02}) == 0.0
          and calibrate.effective_ic({"ic_pooled": 0.03, "ic_cross_section": 0.02}) == 0.02)
    dsamp = calibrate.build_dim_samples(
        [{"date": "2025-01-02", "code": "x", "fwd": {"20": 1.0}, "fwd_exec": {},
          "scores": {"chan": 20, "dow": 10, "wave": 0, "wyckoff": None, "sr": None, "chips": None,
                     "fundflow": 30, "hotmoney": None}}], ew)
    check("维度分合成：缺失引擎重归一", dsamp and dsamp[0]["scores"]["structure"] is not None
          and dsamp[0]["scores"]["behavior"] == 30 and dsamp[0]["scores"]["pricevol"] is None, str(dsamp[0]["scores"]))

    # 分项结论：9/8 引擎全覆盖；缺失给数据缺失
    vds = verdicts.for_layer({"engines": {}}, "target")
    check("分项结论覆盖 8 引擎且缺失输出数据缺失",
          set(vds) == set(weights.ENGINES) and all(not vds[e]["available"] and "数据缺失" in vds[e]["text"] for e in weights.ENGINES))
    check("新引擎中文名映射", all(e in verdicts._ENGINE_CN for e in weights.ENGINES))

    # 风险计划
    bars_p = make_bars([10 + 0.05 * i for i in range(120)])
    price = bars_p[-1]["close"]
    pl = risk.plan(bars_p, {"chan": {"invalidation": {"price": price * 0.95, "basis": "测试失效"}},
                            "sr": {"nearest_support": {"price": price * 0.93},
                                   "nearest_resistance": {"price": price * 1.10}}}, price)
    check("风险计划：ATR/最近失效位/赔率/仓位算例",
          pl is not None and pl["atr14"] and abs(pl["stop"]["price"] - price * 0.95) < 0.02
          and pl["stop"]["engine"] == "chan" and abs(pl["rr"] - 2.0) < 0.15
          and pl["risk1_pos_pct"] is not None and abs(pl["risk1_pos_pct"] - 20.0) < 0.3,
          str(pl))


def test_live(codes):
    print("\n[9] 联网端到端（写入 out/）")
    import run_research
    for c in codes:
        try:
            r = run_research.run(c, verbose=False)
            md = Path(r["md"]).read_text(encoding="utf-8")
            hp = Path(r["html"])
            html = hp.read_text(encoding="utf-8") if hp.exists() else ""
            check("live %s 报告生成" % c, len(md) > 4000 and "## 结论速览" in md and "免责声明" in md, r["md"])
            check("live %s 含九引擎分项结论与维度权重" % c,
                  "九引擎分项结论（三维）" in md and "综合结论与权重计算" in md and "加权综合分" in md
                  and "三维共振" in md and "情绪周期" in md)
            check("live %s HTML 生成" % c, len(html) > 10000 and "<svg" in html and "<!DOCTYPE html>" in html
                  and "九引擎分项结论（三维）" in html and "综合结论与权重计算" in html
                  and "共振矩阵（三维九引擎 × 四级）" in html and "筹码分布" in html)
            vds = r["res"]["verdicts"][("index" if r["ctx"].get("is_index") else "target")]
            core = ("chan", "dow", "wave", "wyckoff", "sr", "fundflow")
            check("live %s 六个核心引擎分项结论可用" % c, all(vds[t]["available"] for t in core))
            c0 = r["ctx"]["code"]
            if (c0.startswith("sh6") or c0.startswith("sz0") or c0.startswith("sz3") or c0.startswith("bj")) and not r["ctx"].get("is_index"):
                check("live %s 筹码/游资分项结论可用" % c,
                      vds["chips"]["available"] and vds["hotmoney"]["available"])
        except Exception as e:  # noqa: BLE001
            check("live %s" % c, False, repr(e))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", nargs="*", default=[], help="额外跑联网端到端：如 --live 600519 300750")
    args = ap.parse_args()
    print("== 沪深三维研究 离线自测 ==")
    test_indicators()
    test_chan_merge()
    test_chan_structure()
    test_wyckoff()
    test_fundflow_proxy()
    test_assemble()
    test_weights()
    test_verdicts()
    test_journal()
    test_risk()
    test_calibration_helpers()
    test_v15_engines()
    test_v15_weights_and_verdicts()
    if args.live:
        test_live(args.live)
    print("\n结果：%d 通过，%d 失败" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：" + "；".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
