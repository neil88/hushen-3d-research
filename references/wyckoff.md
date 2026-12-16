# 威科夫量价引擎（wyckoff_proxy）

> 威科夫阶段（吸筹/派发 A–E）与 Spring/UTAD 高度依赖主观判读。本引擎用**可复现规则**做代理，所有输出标注 `mode=wyckoff_proxy`，不宣称等同经典原文判读。

## 1. 输入与箱体定义

- 输入：日线 OHLCV（前复权），至少 60 根。
- 箱体观察窗 `W=40`：取 `bars[-46:-6]` 作为箱体（最近 6 根用于识别突破/Spring/UTAD 等事件，避免事件污染箱体）。
- `box_high / box_low`：箱体内最高价 / 最低价；`box_mid` 为中轴；`box_width_pct = (box_high-box_low)/box_low*100`。
- 前序趋势 `prior_trend_pct`：箱体之前 40 根收盘涨跌幅。`≤ -4%` 记为下跌前序（`prior_down`），`≥ +4%` 记为上涨前序（`prior_up`）。
- 量能基准 `vol_ma20`：最近 30 根至 10 根前区间的均量（近似 20 日均量）。

## 2. 量价事件（最近 6 根，逐根识别）

令 `vr = 当日量 / vol_ma20`，`ret = (close/open - 1)*100`，`close_pos = (close-low)/(high-low)`：

| 事件 | 条件 | 释义 | 权重 |
|---|---|---|---|
| `spring` | `low < box_low*0.998` 且 `close > box_low` 且 `close_pos ≥ 0.5` | 下破箱底后收回上半区，测试供给 | +14 |
| `utad` | `high > box_high*1.002` 且 `close < box_high` 且 `close_pos ≤ 0.5` | 上破箱顶后收回下半区，测试需求 | -14 |
| `effort_no_result` | `vr ≥ 1.5` 且 `-0.6 ≤ ret ≤ 1.0` 且 `close_pos ≤ 0.5` | 放量滞涨，努力无结果 | -7 |
| `absorption` | `vr ≥ 1.5` 且 `ret ≤ -1.0` 且 `close_pos ≥ 0.6` | 放量下探后收回，吸筹迹象 | +9 |
| `heavy_selling` | `vr ≥ 1.5` 且 `ret ≤ -1.0` 且 `close_pos < 0.6` | 放量下跌收低位，供给压力 | -9 |
| `no_supply` | `vr ≤ 0.8` 且 `ret < 0` 且 `close > box_low` | 缩量回调，抛压收敛 | +6 |

事件权重合计后截断到 ±25，作为 `effort` 分。

## 3. 阶段判定（按优先级）

1. **跌破箱底** `close < box_low*0.997`：
   - 前序上涨 → `distribution_D`（派发D，-30）；否则 → `markdown`（下跌延续，-28）。
2. **突破箱顶** `close > box_high*1.003`：
   - 前序上涨 → `markup`（上涨延续，+28）；
   - 收盘在当日上半区（≥0.55）→ `accumulation_D`（吸筹D，+32）；
   - 否则 `breakout_weak`（突破待确认，+14）。
3. **出现 Spring 且收回箱内** → `accumulation_C_spring`（吸筹C，+35）。
4. **出现 UTAD 且压回箱内** → `distribution_C_utad`（派发C，-35）。
5. **箱体内**：
   - 前序下跌：箱体宽度 > `max(2.2*ATR%*3, 14%)` → `accumulation_A`（+10），否则 `accumulation_B`（+16）；
   - 前序上涨：宽箱 → `distribution_A`（-10），否则 `distribution_B`（-16）；
   - 无趋势 → `range_unclear`（0）。

代码实现中第 3/4 条优先于第 5 条箱体内判定（Spring/UTAD 事件在最近 6 根内即按 C 阶段处理）。

## 4. 评分

- `score = phase_score + effort + vp_score`，截断 [-100, 100]。
- `vp_score`：近 10 日上涨日均量 / 下跌日均量 ≥ 1.3 → +8；≤ 0.8 → -8；其余 0。
- `bias`：`score ≥ 20` 偏多；`≤ -20` 偏空；其余中性。
- `confidence = 46 + 8（有箱体）+ 6（有事件）+ 6（有量价比）`，上限 85。

## 5. 失效位

| 阶段 | 失效位 | 逻辑 |
|---|---|---|
| 吸筹系 / markup | `spring_low`（若有）否则 `box_low` | 跌破 Spring 低点/箱底 → 吸筹逻辑失效 |
| 派发系 / markdown | `utad_high`（若有）否则 `box_high` | 升破 UTAD 高点/箱顶 → 派发逻辑失效 |
| 其他 | `box_low` | 跌破箱底转弱 |

## 6. 局限

- 阶段判定是阈值规则的代理，不同参数会改变阶段标签；不构成对威科夫原文的权威解读。
- 箱体窗口固定 40 根（剔除最近 6 根），对长期横盘或快速 V 型反转可能滞后。
- 量能使用原始成交量（腾讯为手、新浪北交所为股），仅做窗口内相对比较；跨市场不直接比较绝对量。
- 事件识别只看最近 6 根，更早的 Spring/UTAD 不会体现在当前 `phase`，但会反映在箱体与量价结构中。
