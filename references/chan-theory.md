# 缠论结构引擎（内置 chanlun-trading-system，规则化实现）

## 1. 内置来源

`references/chan-theory/` 直接内置了现有技能 `chanlun-trading-system` 的 9 篇核心参考（原样保留）：

- `strict-original-system.md`：四层定义口径与降级矩阵（strict_chanlun / structure_proxy / swing_proxy / indicator_proxy）
- `structure-engine.md`：包含处理 → 分型 → 笔 → 线段 → 中枢 → 背驰/买卖点 的顺序与质量检查
- `buy-sell-playbooks.md`：一/二/三类买卖点的结构前提、触发、失效、误判
- `invalidation-risk.md`：失效点写法与风险口径
- `multi-level-recursion.md`：多级别递归与级别门
- `volume-turnover-money.md`：量能/换手/资金只做过滤与仓位，不定义买卖点
- `filters.md`、`concepts.md`、`self-test-cases.md`：过滤器、概念口径、自测用例

本技能的 `scripts/chan.py` 是这些规则的**自动化、可复现实现**，不是重写理念：结构链顺序、买卖点的结构前提、先写失效位、全部候选降级为 `structure_proxy`，均与原规则一致。

## 2. 规则 → 代码映射

| 原规则 | `chan.py` 实现 |
|---|---|
| K 线包含处理（向上取高高、向下取低低） | `merge_bars()`：方向由前两根合并 K 线高低点决定；仅 1 根时用当前 K 收盘相对前一根的方向近似 |
| 分型（合并后三根严格高低点） | `find_fractals()`：顶分型 `high>左/右 high 且 low>左/右 low`；底分型镜像 |
| 笔（顶底交替、足够间隔） | `build_strokes()`：异类分型间隔 ≥ `MIN_STROKE_GAP=4` 根合并 K 线；同向分型更极端时**延伸上一条笔终点**；保证笔连续且方向交替 |
| 线段（高阶结构） | `build_segments()`：笔端点序列上的分型代理（同类更极端延伸，异类间隔 ≥3 笔）；`segment_proxy` 口径 |
| 中枢（至少三个连续次级别走势重叠） | `build_centers()`：三笔重叠，`zg=min(high)`、`zd=max(low)`，要求 `zd<zg`；后续笔与 `[zd,zg]` 有重叠即延伸；记录 `gg/dd`、笔数、是否延伸 |
| 背驰（比较同级别同向两段，新极值+力度减弱） | `find_divergence()`：比较同向笔或同向线段代理；新极值且后段 MACD 同向面积 / 前段 < 0.9；**时间窗**：笔背驰只在最近 8 根 K 线内有效、线段背驰最近 15 根内有效，避免拿陈旧结构当当前信号 |
| 一买 / 一卖 | 最新线段（不足则笔）创新低/新高 + 同向背驰 → `first_buy_candidate` / `first_sell_candidate`，失效位=该段极值 |
| 二买 / 二卖 | 出现底/顶背驰后，第一次回抽不破前低 / 反抽不过前高 → `second_buy_candidate` / `second_sell_candidate`，失效位=一买低点 / 一卖高点 |
| 三买 / 三卖 | 最近中枢后有向上离开笔（`high>zg`）且最近一笔回抽 `low>zg`（三买）；或向下跌破且反抽 `high<zd`（三卖） |
| 中枢上方/下方运行（未回抽确认） | `breakout_watch` / `breakdown_watch`（不算买卖点候选，只给 +12/-12 的轻微方向分） |
| 失效位 | 每个主信号带 `invalidation`；无信号时取中枢边界 |
| 先写失效点、再谈收益 | 报告中失效位与观察点固定输出，无失效位不出结论 |

## 3. 状态标签

| state | 含义 |
|---|---|
| `center_oscillation` | 价格在中枢 [zd, zg] 内震荡 |
| `above_center` / `below_center` | 价格在中枢上方 / 下方，未出现回抽/反抽确认 |
| `center_breakout_hold` | 三买候选：离开中枢后回抽不回中枢 |
| `breakdown_hold` | 三卖候选：跌破中枢后反抽不回中枢 |
| `reversal_attempt` | 出现一买/二买候选 |
| `top_attempt` | 出现一卖/二卖候选 |
| `trend_up_uncentered` / `trend_down_uncentered` | 无中枢时的方向段 |
| `unclear` | 结构不足 |

## 4. 评分与置信度（透明公式）

- `score`（-100..100）：
  - 价格在中枢上沿之上 +10；下沿之下 -10；
  - 有背驰：底背驰 +10，顶背驰 -10；
  - 主信号强度：三买 +45 / 三卖 -45；二买 +35 / 二卖 -35；一买 +25 / 一卖 -25；breakout/breakdown_watch ±12；
  - 多信号累加后截断到 [-100, 100]。
- `bias`：`score ≥ 20` 偏多；`≤ -20` 偏空；其余中性。
- `confidence`（上限 85）：基础 46 + 有中枢 8 + 有背驰 8 + 有非 watch 信号 8 + 有线段 5。
- 置信度上限刻意封顶 85，提醒“规则代理 ≠ 原文确认”。

## 5. 相对原技能的优化

1. **笔终点延伸修复**：同向分型更极端时同步延伸上一条已成立笔的终点，保证“笔首尾相接、方向交替”不变量（自测覆盖）。
2. **背驰时效窗口**：只认最近 8/15 根 K 线内完成的同向对比，杜绝陈旧背驰冒充当前信号。
3. **候选标记化**：所有买卖点统一 `*_candidate`，口径固定 `structure_proxy`，不输出 `strict_chanlun`。
4. **机器可读输出**：返回 dict（含 chart 绘图数据），供合议层融合并直接绘制 HTML。
5. **规则代理显式化**：中枢采用笔中枢、线段采用笔序列分型代理，并在报告与 `notes` 标注近似损失。
6. 量价、换手、资金流只作为独立引擎参与合议与门控，**不进入缠论买卖点定义**（保留原技能“过滤器不定义买卖点”的边界）。

## 6. 局限（必须向用户说明）

- 不是 `strict_chanlun`：缺少递归次级别走势类型与线段划分的严格特征序列处理，线段为代理。
- 30 分钟级别在港股无数据；北交所 30 分钟来自新浪，复权口径与腾讯前复权不同。
- 参数（间隔 4、力度阈值 0.9、窗口 8/15）为固定研究参数，未做全市场参数优化；不得据此宣称胜率。
