# 复盘记录与跟踪统计（`journal.py`）

解决问题：此前的结论没有胜负记录，权重校准只是静态快照。现在每次运行研究都会把结论卡存成一条可机器核验的 JSON 记录，
到期后用真实行情回填前向收益、方向命中与失效位击穿情况，形成可累积的“研究账本”。

## 1. 什么时候写记录

`run_research.py` 每次运行自动写入 `journal.record()`：

- 默认路径：`out/journal.json`（与报告同目录）；可用 `--journal PATH` 指定，或 `--no-journal` 关闭。
- 幂等键：`id = <code>@<as_of>`（如 `sh600519@2026-12-15`）。同一天重跑只覆盖、不重复；已有 `review` 会保留。
- 数据缺失的失败运行（`as_of` 为空，如数据源全部不可用）**不写记录**，避免污染统计。
- `journal.py review` 拉取行情时按标的顺序限速 0.3s，避免触发腾讯接口 WAF；拉取失败该条跳过，下次再试。
- 基准价 `baseline_close` 取 **as_of 当日收盘价**（来自日线最后一根），不使用实时快照，避免盘中运行造成漂移。

单条记录字段：

| 字段 | 含义 |
|---|---|
| `id / code / name / market / is_index / as_of / horizon` | 标识与视界（默认 20 交易日） |
| `baseline_close` | 基准收盘价（前复权口径，与回测一致） |
| `composite` | `score / bias / grade / label / stance` |
| `weights` | 各理论 `pct / score / bias / confidence / quality` |
| `headlines` | 三段分项结论短句 |
| `invalidation` | 可机器核验的失效位 `{engine, price, direction, basis}`（`direction`: below/above） |
| `invalidation_conditions` | 条件型失效（如资金流“连续3日净流出”） |
| `key_levels` | 中枢 zd/zg、威科夫箱体上下沿、UTAD/Spring 价位 |
| `data_quality` | `fundflow_mode`（真实/板块合计/量价代理） |
| `review` | 复盘回填结果，未到期为 `null`（含 v1.3 可执行口径字段，见下） |

## 2. 复盘口径（`journal.py review`）

到 `as_of` 之后满 `horizon` 个交易日才回填；不足则跳过，下次再查。

- `forward_return_pct` =（第 horizon 个交易日收盘 / baseline_close − 1）×100
- `direction_hit`：综合偏多 → 收益 > 0 为命中；综合偏空 → 收益 < 0 为命中；中性不判方向（`null`，只记录波动）
- `engine_hits`：单引擎 |score| ≥ 20 才判方向（≥+20 看涨、≤−20 看跌），否则 `null`
- `invalidation_breaches`：窗口内最高价/最低价是否触及失效位（`above` 看最高价、`below` 看最低价），附击穿日期；
  `any_invalidation_breached` 为汇总
- `max_gain_pct / max_drawdown_pct`：窗口内最大浮盈/最大浮亏，用于看“方向对但过程被打穿”
- `end_date`：回填所用最后一根 K 线日期，便于复核
- **可执行口径（v1.3）**：
  - `entry_tradable`：信号日次一交易日开盘能否成交（`risk.can_enter_next_open`：开盘价 ≥ 涨停价×0.998 判开盘涨停、或成交量≤0 判停牌/无成交 → `false`）；
  - `entry_price`：可成交时的次日开盘价；`entry_note`：判定说明；
  - `forward_return_next_open_pct` =（第 horizon 个交易日收盘 / 次日开盘价 − 1）×100；
  - `cost_pct` = 0.15%（双边）；`net_return_pct` = `forward_return_next_open_pct` − 0.15。
  - 注意：该口径不改变原有 `forward_return_pct`（as_of 收盘 → horizon 收盘），两套口径并存便于对比。

去重与覆盖：已复盘记录默认不再回填；`--refresh` 强制重算（例如补数据后）。

## 3. 统计口径（`journal.py stats`）

- 总体：已复盘条数；综合方向命中率（只统计有方向的偏多/偏空）；平均前向收益
- 分引擎：信号条数、命中率、信号期平均收益
- 分评级：A/B/C/D 各组条数与方向命中率
- `ic_spearman`：综合分与前向收益的秩相关（n ≥ 6 才计算）
- `invalidation_breach_rate`：失效位被击穿的比例（衡量失效位设置是否过紧）
- `executable`（v1.3）：`n`（已复盘条数）、`tradable_records` 可成交条数、`untradable_records` 不可成交条数、
  `avg_next_open_return_pct`（次日开盘起平均收益）、`avg_net_return_pct`（扣费后平均收益）、`net_hit_rate`（扣费后方向命中率）、`cost_pct`

## 4. CLI

```bash
python journal.py list                      # 列出记录与复盘状态
python journal.py review                    # 回填到期记录并打印统计
python journal.py stats                     # 只看统计
python journal.py review --journal D:/x/journal.json --refresh
```

## 5. 使用纪律

- 复盘记录只做“结果记账”，不改变当日已输出的结论；修改结论权重需要重跑 `calibrate.py` 并形成新版本。
- 样本少于 30 条时不据此调权重；命中率只描述已发生样本，不构成未来收益承诺。
- 记录只存结论卡与研究要素，不含账户、持仓或任何个人信息。
- 复盘统计与可执行口径只用于校验「研究结论在真实入场约束下是否仍然站得住」，不作为调权重的唯一依据；调权重需重跑 `calibrate.py`。

## 6. 与风险/可交易性的衔接

- 记录时 `run_research` 会把 `risk.detect` 的结果写入报告；`review` 时用 `risk.can_enter_next_open` 判定开盘可成交性。
- 不可成交记录仍保留在 `journal.json` 中（`entry_tradable=false`），但在 `executable` 统计中单列，不混入平均收益。
- 港股的涨跌停幅度按 `limit_pct=0` 处理（无涨跌停制度约束），其 `entry_tradable` 只受停牌/无成交量约束。
