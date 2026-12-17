# 数据字典与接口说明（2026-12-16 实测）

本技能**仅使用 Python 标准库**（`urllib` / `json`）直连公开免费接口，无第三方包。所有请求带浏览器 UA 与 Referer，失败重试 2 次（线性间隔 0.6s/1.2s），结果写入技能目录 `.cache/`。

## 1. 代码解析规则（`datasource.resolve`）

| 输入形态 | 处理 |
|---|---|
| 指数别名 | `上证指数/上证→sh000001`、`深证成指→sz399001`、`创业板指→sz399006`、`沪深300→sh000300`、`中证500→sh000905`、`中证1000→sh000852`、`北证50→bj899050`、`恒生指数/恒指→hkHSI`、`恒生科技→hkHSTECH` |
| `sh/sz/bj + 6位`、`hk + 数字/字母` | 直接使用（小写化；港股数字补足 5 位） |
| 6 位纯数字 | `6` 开头→sh；`0/3` 开头→sz；`4/8/9` 开头→bj |
| 5 位纯数字 | 港股，补 `hk` 前缀 |
| 其他文本 | 新浪联想接口 `suggest3.sinajs.cn/suggest/type=11,12,13,14,15,31,33`（GBK）；type 31 的 5 位代码转 `hk` 前缀 |

**北交所旧代码映射**：43/83/87/88 段旧代码（如 430047）→ 先腾讯快照拿名称 → 新浪联想取 `bj920xxx` 新代码（430047→bj920047）。腾讯 `fqkline` 对 `bj` 旧代码历史返回空，新浪对新代码 `bj920xxx` 日线/30 分钟均正常。

**基准映射**：sh/sz→沪深300 `sh000300`；bj→北证50 `bj899050`；hk→恒生指数 `hkHSI`。

## 2. 接口清单

| 用途 | 接口 | 关键参数 | 返回/解析 | 缓存 TTL | 备注 |
|---|---|---|---|---|---|
| 沪深/港股/指数 日、周线 | `https://web.ifzq.gtimg.cn/appstock/app/fqkline/get`（被 WAF 拦截时自动切 `https://ifzq.gtimg.cn/...` 同一路径） | `param={code},{day|week},,,{count},qfq` | `data[code]` 下 `day` 或 `qfqday` / `week` 或 `qfqweek`；行 = `[date, open, close, high, low, volume]`（注意顺序：开、收、高、低） | 日/周 2400s | 腾讯 volume 单位：手；返回可能含当日未收盘 K，已剔除；`web.ifzq` 在批量拉取后可能被 WAF 返回 HTML 拦截页，双主机回退可恢复 |
| 沪深/指数 30 分钟 | `https://ifzq.gtimg.cn/appstock/app/kline/mkline` | `param={code},m30,,{count}` | `data[code].m30`；行 = `[YYYYMMDDHHMM, open, close, high, low, volume, {}, amount]` | 1500s | `fqkline` 的 m30 报 `bad params`，不要用；剔除未完成周期（+31 分钟判未收盘） |
| 港股 30 分钟 | — | — | 不可得 | — | `mkline` 对 `hk` 返回 param error；上层降级为「仅日线触发」 |
| 北交所 日线/30 分钟 | `https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData` | `symbol=bj920xxx&scale=240|30&ma=no&datalen=320` | `[{day, open, high, low, close, volume}]` | 1500/2400s | 仅 920 新代码数据新鲜；旧代码返回 2025-09 陈旧数据（因此必须先映射） |
| 实时快照 | `https://qt.gtimg.cn/q={codes}` | 逗号分隔 ≤30 个 | `v_{code}="…~名称~代码~现价~昨收~今开~…"` GBK；A 股：`[1]=名称,[3]=现价,[32]=涨跌%,[33]=高,[34]=低,[37]=成交额(万元),[38]=换手,[44]=总市值(亿),[45]=流通市值(亿)` | 不缓存 | 港股字段位置不同，只取名称/现价/涨跌% |
| 名称联想 | `https://suggest3.sinajs.cn/suggest/type=11,12,13,14,15,31,33&key={q}` | 编码 GBK | `var suggestvalue="名称,类型,代码,全代码,…;…"` | 不缓存 | type 31 为港股 |
| 行业列表（49 个） | `https://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php` | — | GBK JS 对象 → `key,name,count` | 7 天 | 覆盖约 3029 只沪深股，不含北交所与部分新股/次新 |
| 行业成分 | `https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData` | `page=1&num=100&sort=amount&asc=0&node={key}&symbol=&_s_r_a=page` | `symbol,code,name,trade,changepercent→pct,amount(元),mktcap(万元),nmc(万元),turnoverratio` | 行业 top 集合 1 天 | 并发 6 线程抓 49 个行业首页（约 2–4s）；目标不在首页时再扫后续页并缓存 `industry_extra_map`；`pct` 用于行业宽度统计（上涨/下跌家数、中位数涨跌、前 5 成交额占比） |
| F10 行业兜底 | `https://vip.stock.finance.sina.com.cn/corp/go.php/vCI_CorpOtherInfo/stockid/{code6}/menu_num/2.phtml` → `…/corp/view/vCI_CorpInfoLink.php?page=1&stockid={code6}&Type={板块号}` | GBK HTML | 正则解析「所属行业板块」名称与「同行业个股」代码/简称 | 7 天/股 | 应对 49 行业未收录（如 300750 宁德时代→储能设备、688981→集成电路）；同行业个股可能含噪声，报告注明 |
| 个股资金流 | `https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_qsfx_zjlrqs` | `page=1&num=30&sort=opendate&asc=0&daima={code}` | 见 `fundflow.md` 字段表 | 3600s | 港股不可用；北交所 920 新代码可用 |
| 东财日线+换手率（v1.5） | `https://push2his.eastmoney.com/api/qt/stock/kline/get` | `secid`（sh→`1.`、sz/bj→`0.`、hk→`116.`）、`kline? klt=101&fqt=1&lmt=N` | `data.klines` 逗号分隔，`[10]=换手率%`；用于筹码引擎的换手率来源 | 6 小时（`emk_{code}_{count}`） | 覆盖不足 90% 时退回流通股本估算（quality 0.75） |
| 东财龙虎榜记录（v1.5） | `https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_DAILYBILLBOARD_DETAILSNEW` | `filter=(SECURITY_CODE="xxxxxx")`、`pageSize=100`、按 `TRADE_DATE` 倒序 | `TRADE_DATE / BILLBOARD_BUY_AMT / BILLBOARD_SELL_AMT / BILLBOARD_NET_AMT / BILLBOARD_DEAL_AMT（榜单买卖额）/ ACCUM_AMOUNT（当日总成交额）/ EXPLAIN / D1/D5_CLOSE_ADJCHRATE` | 6 小时（`lhb_v3_{code}`） | 港股不适用；`net_ratio` 优先用 `ACCUM_AMOUNT` 为分母（与通达信总成交额抽检一致） |
| 东财龙虎榜买方席位（v1.5） | 同上 `reportName=RPT_BILLBOARD_DAILYDETAILSBUY` | `filter=(SECURITY_CODE="xxxxxx")`、`pageSize=60` | `TRADE_DATE / OPERATEDEPT_NAME / BUY / SELL / RISE_PROBABILITY_3DAY` | 6 小时（`lhbseat_v2_{code}`） | 机构/北向/知名游资为席位名称关键词归类 |
| 东财涨停/炸板/跌停池（v1.5） | `https://push2ex.eastmoney.com/getTopic{ZT,ZB,DT}Pool` | `pagesize=500`、`date=YYYYMMDD` | 池内 `c(代码)/n(名称)/zdp(涨跌幅)/amount(成交额元)/lbc(连板)/zbc(炸板次数)/fund(封单元)/hybk(行业)` 等 | 300 秒（`sent_v1_latest`） | **接口 date 参数回显不稳定，只按最新交易日快照使用，不可历史回溯** |
| 东财限售解禁（v1.5） | `https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_LIFT_STOCK` | `filter=(SECURITY_CODE="xxxxxx")`、按 `FREE_DATE` 升序 | `FREE_DATE（解禁日）/ ADD_LISTING_SHARES（解禁股数，万股）/ LIFT_MARKET_CAP（解禁市值）/ FREE_SHARES_TYPE` | 24 小时（`lift_v1_{code}`） | 未来 90 天窗口；占流通股比按当前流通股本估算 |

### 已确认不可用/不采用

| 来源 | 现象 | 处理 |
|---|---|---|
| 东方财富 `push2.eastmoney.com` / `push2his.eastmoney.com` 的通用行情/资金流/板块列表接口 | 首次调用偶发成功，之后连续空响应（本机限频） | 不作依赖；v1.5 仅使用抽检稳定的 `push2his` kline（换手率）、`push2ex` 涨停池、`datacenter-web` 龙虎榜/解禁 |
| 东财筹码分布接口 `push2his … cyq` | 404 | 不采用，筹码分布改为本地换手衰减模型代理（`chips_proxy`） |
| 东财资金流 `fflow` 接口 | 返回码 rc=100 | 不采用，资金流仍走新浪逐股分档推断 |
| 新浪涨停池 / 腾讯涨跌停排行 | 空响应 / 参数错误 | 不采用，情绪快照只用东财 `push2ex` 三池 |
| 腾讯 `web.ifzq.gtimg.cn/appstock/app/fundflow/get` | 返回控制器错误 | 不采用 |
| 腾讯 `qt.gtimg.cn/q=ff_xxx` | 返回空 | 不采用 |
| 新浪行业指数 K 线（`symbol=new_xxx`） | 返回 `null` | 改用成分等权合成代理指数 |
| 雪球 `stock.xueqiu.com` | 403 IP 封禁 | 不采用 |
| 同花顺 `d.10jqka.com.cn` | 502 | 不采用 |

## 3. K 线清洗与口径

- 统一结构：`{date, open, high, low, close, volume}`（float），按日期升序、按 date 去重，剔除 `open<=0 / high<low / close<=0`。
- **未收盘剔除**：日线在 15:05 前剔除日期=今天的 K；30 分钟剔除 `bar_time + 31min > now` 的最后一根；周线保留当周未完成 K（报告中数据日期为准）。
- 复权：腾讯 `fqkline` 传 `qfq` 为前复权（返回键 `qfqday`/`qfqweek` 或 `day`/`week`）；新浪北交所不复权；周线北交所由日线按 ISO 周聚合。
- 周线来自腾讯 `week`，北交所由日线 1600 根重采样（open=首日开、high=max、low=min、close=末日收、volume=合计）。

## 4. 缓存（`.cache/*.json`）

| 键 | 内容 | TTL |
|---|---|---|
| `k_{code}_{period}_{count}_{adjust}` | K 线完整返回（含 source / fetched_at） | 30 分钟线 1500s；日/周 2400s |
| `industry_list` | 49 行业列表 | 7 天 |
| `industry_top` | 各行业首页成分（≥2427 只，含 `pct`） | 1 天（旧缓存缺 `pct` 时自动重抓一次） |
| `industry_extra_map` | 非首页个股的行业归属补充 | 7 天 |
| `f10_ind_{code6}` | F10 行业名称 + 同行业个股 | 7 天 |
| `ff_{code}_{days}` | 个股资金流 30 天 | 1 小时 |
| `emk_{code}_{count}` | 东财日线+换手率 | 6 小时 |
| `lhb_v3_{code}` / `lhbseat_v2_{code}` | 东财龙虎榜记录 / 买方席位 | 6 小时 |
| `sent_v1_latest` | 涨停/炸板/跌停池最新快照 | 300 秒 |
| `lift_v1_{code}` | 东财限售解禁记录 | 24 小时 |

删除 `.cache/` 即可强制刷新（或在代码中传入不同 count 缩短缓存复用）。

## 5. 已知限制

- 资金流为东财/新浪分档推断口径，非真实席位；港股无逐股资金流，指数无资金流。
- 行业归属：新浪 49 行业覆盖不全（如创业板/科创板新股），F10 兜底的同行业个股可能有噪声；北交所/港股无行业层。
- 港股无 30 分钟线，触发确认只能降级为日线。
- 腾讯/新浪为非官方公开接口，存在字段变动、限频、临时不可用风险；接口失败会走降级（`volume_price_proxy` / skipped）并在报告「数据与口径」中记录 `degraded`。
- 北交所日线来自新浪（不复权、收盘后更新可能滞后 1 天），做前复权历史分析时需注意除权缺口。
- 行业宽度基于新浪首页成分（约前 100 只，按成交额排序），不代表全行业；`top5_amount_share` 为首页前 5 成交额占比，未覆盖小市值长尾。合成代理指数与选龙头前剔除 ST/退市/无成交（停牌）成分，剔除数量写入 `filtered_st_suspended` 并在报告标注。
- 风险标记（`risk.detect`）仅基于日线量价与名称规则（ST/次新/停牌/涨跌停/跳空/放量），不含公告、减持、解禁、监管问询等信息面事件；解禁日历单独由 `events.py` 作提示，不参与 `risk.detect` 等级。
- 情绪周期（`sentiment.py`）为东财三池**最新交易日快照**（`intraday` 标记区分盘中/收盘），接口不支持可靠历史回溯，因此不进入历史校准与综合分。
- 筹码分布（`chips.py`）为换手衰减概率模型，不是交易所持仓账户数据；东财换手率历史不可得时按流通股本估算（quality 0.75）并标注来源。
- 游资龙虎榜（`hotmoney.py`）只覆盖异动上榜标的（多数交易日无记录按中性 0 分、置信 38）；席位名称归类（机构/北向/知名游资/拉萨/营业部）为关键词经验规则，不代表真实操盘主体；港股无龙虎榜。
- 波浪（`wave.py`）与道氏（`dow.py`）为可复现的规则代理（ZigZag/分形枢轴），不宣称等同经典理论原文计数；平滑趋势无分形枢轴时道氏失效位以 MA60/60 日区间高低点兜底。
- 组合层相关性（`portfolio.py`）基于 60 日共同交易日收盘收益率，不含仓位、行业权重与流动性冲击。
