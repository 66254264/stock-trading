# A股智能量化交易系统 — 后端技术文档

> 版本: v2.1 | 更新日期: 2026-03-30 | 框架: Python 3.10+ / FastAPI / Uvicorn

---

## 目录

1. [系统概述](#1-系统概述)
2. [目录结构](#2-目录结构)
3. [技术栈与依赖](#3-技术栈与依赖)
4. [启动方式与入口](#4-启动方式与入口)
5. [核心模块详解](#5-核心模块详解)
   - 5.1 [配置中心 config.py](#51-配置中心)
   - 5.2 [数据层 data/](#52-数据层)
   - 5.3 [券商抽象层 broker/](#53-券商抽象层)
   - 5.4 [策略框架 strategies/](#54-策略框架)
   - 5.5 [引擎层 engine/](#55-引擎层)
   - 5.6 [监控与告警 monitor/](#56-监控与告警)
   - 5.7 [策略选择器 selector/](#57-策略选择器)
   - 5.8 [Web API 层 web/](#58-web-api-层)
6. [数据模型定义](#6-数据模型定义)
7. [API 接口文档](#7-api-接口文档)
8. [策略注册表](#8-策略注册表)
9. [关键流程](#9-关键流程)
10. [持久化与状态管理](#10-持久化与状态管理)
11. [部署说明](#11-部署说明)

---

## 1. 系统概述

本系统是一套面向A股市场的智能量化交易系统，支持**模拟盘交易**和**实盘交易**两种模式，同时提供完整的**回测分析**能力。

核心特点：
- **自适应智能策略**：模拟顶级私募基金的多层决策框架，包含市场环境研判、五维评分选股、智能仓位管理、动态出场管理
- **多数据源容灾**：腾讯行情 API 为主，AKShare 为备，自动降级切换
- **实时交易引擎**：支持 T+1 规则、涨跌停限制、动态风控、自动止损止盈
- **决策透明**：实时缓存并暴露策略决策过程，前端可视化查看每只股票的评分与信号
- **智能选股**：全市场多维度扫描，按量价/动量/技术/估值/活跃度综合打分

---

## 2. 目录结构

```
d:\量化交易系统\
├── __init__.py                    # 包标识
├── config.py                      # 全局配置中心
├── main.py                        # 主入口（启动引擎 + Web）
├── requirements.txt               # Python 依赖
├── test_*.py / run_test.py        # 测试脚本
│
├── broker/                        # 券商抽象层
│   ├── base.py                    #   抽象基类、数据类定义
│   ├── paper_broker.py            #   模拟盘券商（撮合 + 持久化）
│   └── easytrader_broker.py       #   实盘券商（EasyTrader 对接）
│
├── data/                          # 数据层
│   ├── data_provider.py           #   多源数据获取（腾讯/AKShare）
│   └── realtime_feed.py           #   实时行情轮询引擎
│
├── engine/                        # 核心引擎层
│   ├── trading_engine.py          #   实时交易引擎（主控）
│   ├── backtest_engine_v3.py      #   回测引擎 V3（多策略 + 风控）
│   ├── backtest_engine_v2.py      #   回测引擎 V2（过渡版本）
│   ├── backtest_engine.py         #   回测引擎 V1（基础版本）
│   ├── risk_manager.py            #   动态风控管理器
│   ├── a_share_rules.py           #   A股交易规则（涨跌停/T+1）
│   ├── walk_forward.py            #   Walk-Forward 过拟合检测
│   └── multi_period.py            #   多周期数据转换工具
│
├── strategies/                    # 策略层
│   ├── base.py                    #   策略基类、Signal 数据类
│   ├── adaptive_strategy.py       #   自适应智能策略（核心）
│   ├── market_regime.py           #   市场环境研判器
│   ├── smart_position.py          #   智能仓位管理
│   ├── exit_manager.py            #   动态出场管理
│   ├── stock_screener.py          #   智能选股系统
│   ├── ma_cross.py                #   均线交叉策略
│   ├── macd_strategy.py           #   MACD 策略
│   ├── bollinger_strategy.py      #   布林带策略
│   ├── rsi_strategy.py            #   RSI 策略
│   ├── kdj_strategy.py            #   KDJ 策略
│   ├── momentum.py                #   动量突破策略
│   ├── factor_strategy.py         #   多因子选股策略
│   ├── event_strategy.py          #   事件驱动策略（放量/缺口/连阳）
│   ├── stat_arb.py                #   统计套利策略（配对/均值回归）
│   ├── market_timing.py           #   大盘择时 + 行业轮动
│   └── capital_flow.py            #   北向资金流策略
│
├── monitor/                       # 监控层
│   ├── alert.py                   #   多渠道告警（控制台/钉钉/微信）
│   ├── health_check.py            #   健康检查与自动暂停
│   └── trade_logger.py            #   交易/信号/风控日志持久化
│
├── selector/                      # 策略选择器
│   └── strategy_selector.py       #   动态权重计算与再平衡
│
├── web/                           # Web 服务层
│   ├── app.py                     #   FastAPI 应用（API + SPA 托管）
│   └── templates/                 #   Jinja2 模板（降级备用）
│
├── state/                         # 运行时状态持久化
│   ├── paper_broker_state.json    #   模拟盘持仓/资金快照
│   ├── user_config.json           #   用户配置（股票池/策略选择）
│   └── screener_cache_*.json      #   选股结果缓存
│
└── logs/                          # 日志输出目录
    ├── trades/                    #   按日交易记录 JSON
    ├── signals/                   #   按日信号记录 JSON
    ├── risk_events/               #   按日风控事件 JSON
    └── positions/                 #   按日持仓快照 JSON
```

---

## 3. 技术栈与依赖

| 依赖包 | 版本要求 | 用途 |
|--------|---------|------|
| `akshare` | ≥1.14.0 | A股数据源（全市场快照、历史日线、基本面） |
| `pandas` | ≥2.0.0 | 数据处理与时间序列 |
| `numpy` | ≥1.24.0 | 数值计算 |
| `pyarrow` | ≥14.0.0 | Parquet 支持 |
| `fastapi` | ≥0.110.0 | Web API 框架 |
| `uvicorn` | ≥0.29.0 | ASGI 服务器 |
| `jinja2` | ≥3.1.0 | HTML 模板（降级备用） |
| `python-multipart` | ≥0.0.9 | 表单解析 |
| `aiofiles` | ≥23.0.0 | 异步文件操作 |
| `apscheduler` | ≥3.10.0 | 任务调度 |
| `easytrader` | ≥0.22.0 | 实盘券商对接 |
| `websockets` | ≥12.0 | WebSocket 支持 |

外部数据 API（无需安装，HTTP 调用）：
- **腾讯行情 API**：`qt.gtimg.cn`（实时行情）、`web.ifzq.gtimg.cn`（K线数据）
- **东方财富 API**：通过 AKShare 封装调用

---

## 4. 启动方式与入口

主入口文件：`main.py`

```bash
# 模拟盘模式（默认，推荐）
python main.py

# 指定模拟盘 + 端口
python main.py --mode paper --port 8550

# 实盘模式（需二次确认）
python main.py --mode live

# 仅启动 Web 服务（回测/查看）
python main.py --web-only

# 不启动 Web 服务
python main.py --no-web
```

**启动流程：**

```
main()
 ├── 解析命令行参数
 ├── 配置日志
 ├── start_trading_engine(mode)
 │   ├── 加载持久化用户配置（股票池、策略键）
 │   ├── build_strategies(strategy_keys)
 │   ├── 创建 TradingEngine 实例
 │   └── 返回 engine
 ├── set_trading_engine(engine)     # 注入到 Web 层
 ├── 启动 Web 服务线程（daemon）
 └── engine.start()                 # 阻塞主线程运行交易循环
```

---

## 5. 核心模块详解

### 5.1 配置中心

**文件**：`config.py`

集中管理所有系统参数，采用模块级字典/常量：

| 配置区块 | 说明 |
|---------|------|
| `DATA_SOURCE` | 数据源标识（`"akshare"`） |
| `DEFAULT_STOCKS` | 默认股票池（5只） |
| `BACKTEST` | 回测参数：初始资金100万、佣金万三、印花税千一、滑点千一、基准沪深300 |
| `SELECTOR` | 策略选择器：评估窗口60日、再平衡15日、权重上限45% |
| `RISK_CONTROL` | 风控：单票25%、行业40%、最大回撤15%、止损8% |
| `STOP_LOSS` | 自适应止损：ATR 14周期 × 2.5倍、阶梯式移动止盈(2.0x起, 0.8x回撤容忍)、保本止损、时间止损30天 |
| `SIGNAL_FILTER` | 信号过滤：趋势MA60/20双重确认、成交量MA20、波动率阈值(0.45)、最低评分0.7、多策略共振 |
| `WEB` | Web 服务：默认 127.0.0.1:8501 |
| `TRADING` | 交易配置：模式、轮询间隔30秒、日亏损3%暂停、数据失败5次暂停 |
| `ALERT` | 告警渠道：控制台/钉钉/企业微信 |
| `EASYTRADER` | 实盘券商：同花顺/通达信 |

### 5.2 数据层

#### `data/data_provider.py` — 多源数据提供器

**设计原则**：腾讯 API 优先，AKShare 降级备用。

核心函数：

| 函数 | 说明 |
|------|------|
| `get_stock_daily(code, start, end)` | 日线数据（腾讯优先 → AKShare 降级） |
| `get_index_daily(code, start, end)` | 指数日线（腾讯优先 → AKShare 降级） |
| `get_stock_realtime(code)` | 实时行情（腾讯优先 → AKShare 降级） |
| `get_stock_minute(code, period)` | 分钟K线（腾讯优先 → AKShare 降级） |
| `get_stock_list()` | A股代码列表 |
| `get_batch_realtime_tencent(codes)` | 批量实时行情（腾讯专用） |

内部腾讯 API 实现：

| 内部函数 | 说明 |
|---------|------|
| `_code_to_tencent(code)` | 股票代码转腾讯格式（`sz`/`sh` 前缀） |
| `_fetch_realtime_tencent(codes)` | 调用 `qt.gtimg.cn` 获取实时行情 |
| `_fetch_daily_tencent(code, start, end)` | 腾讯日K线 |
| `_fetch_index_tencent(code, start, end)` | 腾讯指数日线 |
| `_fetch_minute_tencent(code, period)` | 调用 `ifzq.gtimg.cn` 分钟K线 |

缓存机制：使用磁盘缓存（`_CACHE_DIR`）避免重复请求。

#### `data/realtime_feed.py` — 实时行情引擎

| 类/函数 | 说明 |
|---------|------|
| `MarketState`（Enum） | 市场状态：`PRE_MARKET`、`TRADING`、`LUNCH`、`POST_MARKET`、`CLOSED` |
| `get_market_state()` | 判断当前市场状态 |
| `is_trading_time()` | 是否在交易时段 |
| `is_a_share_trading_day(dt)` | 是否为A股交易日 |
| `DataSourceBase` | 数据源抽象基类 |
| `TencentDataSource` | 腾讯数据源实现 |
| `AKShareDataSource` | AKShare 数据源实现 |
| `FallbackDataSource` | 多源降级数据源（主备切换） |
| `RealtimeDataFeed` | 实时行情轮询管理器 |

`RealtimeDataFeed` 关键方法：
- `start()` / `stop()`：启停轮询线程
- `fetch_once()`：单次数据拉取
- `update_codes(codes)`：运行时更新监控股票池

### 5.3 券商抽象层

#### `broker/base.py` — 抽象定义

```python
class BrokerBase(ABC):
    @abstractmethod
    def buy(self, code, price, amount) -> OrderResult
    def sell(self, code, price, amount) -> OrderResult
    def get_positions() -> Dict[str, BrokerPosition]
    def get_balance() -> Dict
    def get_today_trades() -> List[Dict]
    def cancel_order(order_id) -> bool
    def get_broker_name() -> str
```

关键数据类：
- `OrderSide`（Enum）：`BUY` / `SELL`
- `OrderStatus`（Enum）：`PENDING` / `FILLED` / `REJECTED` / `CANCELLED`
- `OrderResult`（dataclass）：订单结果（单号、状态、成交价/量）
- `BrokerPosition`（dataclass）：持仓信息（代码、名称、数量、成本、实时市价、盈亏等）

#### `broker/paper_broker.py` — 模拟盘

- 内存撮合，即时成交
- 支持 T+1 冻结规则（当日买入股票次日才能卖出）
- 状态持久化到 `state/paper_broker_state.json`
- 支持 `reset()`（重置账户到初始状态）
- 价格更新 `update_prices()`

#### `broker/easytrader_broker.py` — 实盘

- 对接 EasyTrader 库
- 支持同花顺/通达信客户端
- 需配置 `EASYTRADER` 中的 `broker` 和 `exe_path`

### 5.4 策略框架

#### 基类与信号定义（`strategies/base.py`）

```python
@dataclass
class Signal:
    code: str          # 股票代码
    date: Timestamp    # 信号日期
    direction: str     # "buy" / "sell"
    weight: float      # 信号权重 [0, 1]
    confidence: float  # 置信度 [0, 1]
    strategy: str      # 策略名称
    reason: str        # 信号原因
    signal_type: str   # "trend" / "revert"

class BaseStrategy(ABC):
    @abstractmethod
    def generate_signals(self, data: Dict[str, DataFrame], date: Timestamp) -> List[Signal]
    def get_description(self) -> str
    def calculate_metrics(self, equity_series) -> StrategyMetrics
```

`SignalFilter`：买入信号过滤器，基于趋势、成交量、波动率打分。最新改进引入了更严格的过滤机制：
- **多周期趋势确认**：要求收盘价同时站上 MA60 和 MA20。
- **严格量价配合**：量比需达到更高阈值（如 ≥2.0 才有显著加分）。
- **波动率惩罚**：对高波动率（年化 > 0.45）进行严格的非线性惩罚。
- **多策略共振**：当同一天有多个策略（≥2或≥3）同时发出买入信号时给予额外加分。
- **近期走势强弱判断**：过滤掉近期（5日）涨幅过大或跌幅过大的标的。

#### 自适应智能策略框架（核心）

**市场环境研判（`strategies/market_regime.py`）**

`MarketRegimeDetector` 通过五维分析判断市场状态：

| 维度 | 计算方法 |
|------|---------|
| 趋势 (trend) | MA5/MA20/MA60 排列、收盘价与均线关系 |
| 动量 (momentum) | RSI 位置、MACD 柱状体 |
| 波动率 (volatility) | ATR 相对均值、布林带宽度 |
| 成交量 (volume) | 量比（当前 vs MA20）、量价配合 |
| 价格位置 (position) | 收盘价在近期高低范围的位置 |

输出 `RegimeState`：
- `regime`（Enum）：`STRONG_BULL` / `MILD_BULL` / `BOX_RANGE` / `MILD_BEAR` / `STRONG_BEAR`
- `score`：综合得分 [-1, +1]
- 各维度子分

**自适应策略（`strategies/adaptive_strategy.py`）**

`AdaptiveStrategy(BaseStrategy)` 根据市场环境切换三种运行模式：

| 模式 | 触发条件 | 行为特征 |
|------|---------|---------|
| 进攻模式 (bull) | `regime_score > 0.2` | 降低买入门槛、提高仓位、趋势权重加大 |
| 均衡模式 (range) | `-0.2 ≤ score ≤ 0.2` | 平衡配置、均匀权重 |
| 防御模式 (bear) | `regime_score < -0.2` | 提高买入门槛、降低仓位、波动率权重加大 |

五维个股评分：

| 维度 | 评分逻辑 |
|------|---------|
| 趋势 (trend) | 均线排列、价格穿越、MACD 方向 |
| 动量 (momentum) | RSI、涨跌幅、动量指标 |
| 成交量 (volume) | 量比、放量特征、量价背离 |
| 波动率 (volatility) | ATR 稳定性、布林带位置 |
| 形态 (pattern) | K线形态、支撑压力位 |

**智能仓位管理（`strategies/smart_position.py`）**

`SmartPositionManager` 按市场模式配置：

| 参数 | 牛市 | 震荡 | 熊市 |
|------|------|------|------|
| 单票上限 | 20% | 15% | 10% |
| 总仓位上限 | 80% | 60% | 30% |
| 首次建仓比例 | 60% | 50% | 40% |
| 加仓比例 | 30% | 25% | 20% |

关键方法：`calc_initial_buy()`、`calc_add_position()`、`calc_partial_exit()`

**动态出场管理（`strategies/exit_manager.py`）**

`DynamicExitManager` 实现多维度退出机制：

| 退出类型 | 说明 |
|---------|------|
| 固定止损 | 亏损超过阈值立即退出 |
| 移动止盈 | 从最高点回落超过容忍度 |
| 时间衰减止盈 | 持仓时间越长，止盈线越低 |
| 恐慌退出 | 单日跌幅超过阈值 |
| 部分止盈 | 盈利达标后部分减仓 |

**智能选股（`strategies/stock_screener.py`）**

`StockScreener` 全市场扫描，两阶段筛选：

1. **初筛**：排除 ST、停牌、低价、低量；用现货数据快速打分
2. **精选**：对 Top 候选获取历史日线做技术面深度评分

五维评分权重：

| 维度 | 权重 | 评分逻辑 |
|------|------|---------|
| 量价 (volume) | 25% | 成交额、换手率、量比 |
| 动量 (momentum) | 25% | 涨幅、区间涨幅 |
| 技术 (technical) | 20% | MA 排列、MACD、RSI、量趋势 |
| 估值 (valuation) | 15% | PE、市值 |
| 活跃度 (activity) | 15% | 振幅、换手率 |

#### 传统策略（回测兼容）

| 策略类 | 文件 | 原理 |
|--------|------|------|
| `MACrossStrategy` | `ma_cross.py` | 均线金叉/死叉 |
| `TripleMAStrategy` | `ma_cross.py` | 三均线趋势确认 |
| `MACDStrategy` | `macd_strategy.py` | MACD 金叉/死叉 |
| `BollingerBandStrategy` | `bollinger_strategy.py` | 布林带突破/回归 |
| `RSIStrategy` | `rsi_strategy.py` | RSI 超买超卖 |
| `KDJStrategy` | `kdj_strategy.py` | KDJ 金叉/死叉 |
| `MomentumStrategy` | `momentum.py` | N日动量突破 |
| `FactorScoreStrategy` | `factor_strategy.py` | 多因子打分选股 |
| `VolumeBreakoutStrategy` | `event_strategy.py` | 放量突破 |
| `GapStrategy` | `event_strategy.py` | 跳空缺口 |
| `ConsecutivePatternStrategy` | `event_strategy.py` | 连阳/连阴形态 |
| `PairsRelativeStrengthStrategy` | `stat_arb.py` | 配对强弱交易 |
| `MeanReversionStrategy` | `stat_arb.py` | 均值回归 |
| `SectorRotationStrategy` | `market_timing.py` | 行业轮动 |
| `CapitalFlowStrategy` | `capital_flow.py` | 北向资金流 |
| `MarketTimingStrategy` | `market_timing.py` | 大盘择时（风控辅助） |

### 5.5 引擎层

#### `engine/trading_engine.py` — 实时交易引擎（核心）

这是整个系统的中枢，负责协调数据、策略、风控、交易执行的完整生命周期。

**生命周期管理：**

| 方法 | 说明 |
|------|------|
| `start()` | 启动引擎主循环（阻塞） |
| `stop()` | 优雅停止 |
| `pause(reason)` | 暂停交易（保持数据更新） |
| `resume()` | 恢复交易 |

**主循环流程：**

```
_main_loop()
 ├── _check_new_day()              # 检测新交易日
 │   └── _init_daily()             # 每日初始化
 │       ├── _run_screener_if_needed()   # 智能选股（仅筛选，不自动合并）
 │       ├── _load_history_data()        # 加载历史数据
 │       ├── _update_market_environment()# 更新市场环境
 │       └── _update_strategy_weights()  # 动态策略权重
 ├── 检查交易时段
 ├── _on_realtime_data(data)       # 实时数据回调
 │   ├── broker.update_prices()
 │   ├── _generate_and_execute_signals() # 信号生成与执行
 │   └── _check_stop_loss()        # 止损检查
 ├── _on_market_close()            # 收盘处理
 └── 休眠等待下一轮
```

**交易决策核心：**

`_generate_and_execute_signals()` 流程：
1. 合并历史数据与实时数据
2. 调用所有策略 `generate_signals()`
3. **卖出优先**：先处理卖出信号（通过 `DynamicExitManager` 决策）
4. **买入排序**：按置信度排序买入候选
5. **仓位计算**：通过 `SmartPositionManager.calc_initial_buy()` 确定买入量
6. **风控过滤**：检查总仓位、单票仓位限制
7. **执行下单**：调用 `broker.buy()` / `broker.sell()`
8. **缓存决策**：`_cache_decision_data()` 保存评分快照供前端查看

**状态暴露：**

| 方法 | 返回内容 |
|------|---------|
| `get_status()` | 引擎状态、账户信息、持仓、市场环境、选股状态 |
| `get_decisions()` | 最新决策快照（评分、模式、阈值） |
| `get_decision_history()` | 历史决策序列 |
| `get_today_trades()` | 今日成交 |
| `get_alerts_history()` | 告警历史 |
| `get_screener_result()` | 最新选股结果 |

**运行时更新：**

| 方法 | 说明 |
|------|------|
| `update_stock_codes(codes)` | 更新监控股票池 |
| `update_strategies(instances, keys)` | 切换策略组合 |
| `force_sell_all()` | 一键清仓 |
| `reset_account()` | 重置模拟账户 |
| `run_screener_manual(top_n)` | 手动触发智能选股 |

#### `engine/backtest_engine_v3.py` — 回测引擎

`MultiStrategyBacktestV3`：多策略回测框架

关键特性：
- 集成 A股规则（涨跌停、T+1）
- 自适应止损（ATR止损、移动止盈、保本、时间止损）
- 策略权重动态再平衡（基于 `StrategySelector`）
- 分层信号聚合（trend vs revert 投票）
- `SignalFilter` 评分过滤
- 大盘择时风控集成

`BacktestEngineV3`：单次回测执行器
- 买卖撮合、佣金/印花税/滑点计算
- 权益曲线记录
- 绩效统计（收益率、夏普、最大回撤、胜率、盈亏比等）

#### `engine/risk_manager.py` — 动态风控

`DynamicRiskManager`：

| 风控等级 | 触发条件 | 仓位限制 |
|---------|---------|---------|
| NORMAL | 回撤 < 5% | 100% |
| WARNING | 回撤 5%-10% | 50% |
| DANGER | 回撤 10%-15% | 20% |
| MELTDOWN | 回撤 > 15% | 0%（熔断） |

核心方法：`update(equity)`、`get_trade_size(base_size)`

#### 其他引擎模块

- `a_share_rules.py`：涨跌停判断、买卖可行性检查、规则标记
- `walk_forward.py`：滚动窗口过拟合检测
- `multi_period.py`：日线转周线/月线

### 5.6 监控与告警

#### `monitor/alert.py` — 多渠道告警

```
AlertManager
 ├── ConsoleAlertChannel    # 控制台日志（始终开启）
 ├── DingtalkAlertChannel   # 钉钉机器人 Webhook
 └── WechatAlertChannel     # 企业微信 / Server酱
```

告警级别：`INFO` / `WARNING` / `ERROR` / `CRITICAL`
告警类型：`TRADE` / `RISK` / `SYSTEM` / `DATA`

#### `monitor/health_check.py` — 健康检查

`HealthChecker`：
- 日亏损监控
- 连续亏损检测
- 数据源故障计数
- 自动暂停/恢复机制

#### `monitor/trade_logger.py` — 日志持久化

`TradeLogger`：按日期存储 JSON 日志

| 日志类型 | 方法 | 存储路径 |
|---------|------|---------|
| 交易记录 | `log_trade()` | `logs/trades/YYYY-MM-DD.json` |
| 信号记录 | `log_signal()` | `logs/signals/YYYY-MM-DD.json` |
| 风控事件 | `log_risk_event()` | `logs/risk_events/YYYY-MM-DD.json` |
| 持仓快照 | `log_positions()` | `logs/positions/YYYY-MM-DD.json` |

### 5.7 策略选择器

`selector/strategy_selector.py`

`StrategySelector` 与 `StrategyMetrics` 协同工作：
- 基于历史信号表现评估各策略的胜率、收益率、盈亏比、夏普比率。
- **低胜率惩罚与高盈亏比奖励**：对历史胜率低于 35% 的策略施加严厉惩罚，对盈亏比大于 1 的策略给予奖励。
- **自动淘汰机制**：在引擎层（`backtest_engine_v3.py`）中，对历史胜率极低（< 20% 且交易次数 ≥ 10）的策略直接跳过其买入信号。
- Softmax 加温计算动态权重，并结合相关性惩罚。
- 支持定期再平衡（默认 15 日），单策略权重上限默认 45%。

### 5.8 Web API 层

**文件**：`web/app.py`

基于 FastAPI 构建，同时承担：
1. RESTful API 服务
2. Vue SPA 静态文件托管
3. Jinja2 模板降级（当 Vue 未构建时）

**中间件配置：**
- CORS：允许 `localhost:5173`（开发模式）
- 静态文件挂载：`/assets` → `frontend/dist/assets`

---

## 6. 数据模型定义

### 核心数据类

```python
# broker/base.py
@dataclass
class OrderResult:
    order_id: str
    status: OrderStatus
    filled_price: float
    filled_amount: int
    message: str

@dataclass
class BrokerPosition:
    code: str
    name: str
    total_amount: int
    available_amount: int
    frozen_amount: int
    cost_price: float
    current_price: float
    market_value: float
    profit: float
    profit_pct: float

# strategies/base.py
@dataclass
class Signal:
    code: str
    date: Timestamp
    direction: str        # "buy" / "sell"
    weight: float
    confidence: float
    strategy: str
    reason: str
    signal_type: str      # "trend" / "revert"

# strategies/market_regime.py
@dataclass
class RegimeState:
    regime: Regime
    score: float
    trend: float
    momentum: float
    volatility: float
    volume: float
    position: float

# strategies/smart_position.py
@dataclass
class PositionPlan:
    code: str
    mode: str
    initial_ratio: float
    current_ratio: float
    max_ratio: float
    stop_loss_pct: float
    take_profit_pct: float

# strategies/exit_manager.py
@dataclass
class ExitConfig:
    fixed_stop: float
    trailing_start: float
    trailing_step: float
    time_decay_days: int
    panic_threshold: float

@dataclass
class PositionTracker:
    code: str
    entry_price: float
    highest_price: float
    entry_date: Timestamp
    holding_days: int
```

### 枚举类型

| 枚举 | 位置 | 值 |
|------|------|---|
| `OrderSide` | `broker/base.py` | `BUY`, `SELL` |
| `OrderStatus` | `broker/base.py` | `PENDING`, `FILLED`, `REJECTED`, `CANCELLED` |
| `RiskLevel` | `engine/risk_manager.py` | `NORMAL`, `WARNING`, `DANGER`, `MELTDOWN` |
| `Regime` | `strategies/market_regime.py` | `STRONG_BULL`, `MILD_BULL`, `BOX_RANGE`, `MILD_BEAR`, `STRONG_BEAR` |
| `MarketState` | `data/realtime_feed.py` | `PRE_MARKET`, `TRADING`, `LUNCH`, `POST_MARKET`, `CLOSED` |
| `AlertLevel` | `monitor/alert.py` | `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `AlertType` | `monitor/alert.py` | `TRADE`, `RISK`, `SYSTEM`, `DATA` |

---

## 7. API 接口文档

### 交易引擎接口

| 方法 | 路径 | 说明 | 请求 | 响应 |
|------|------|------|------|------|
| GET | `/api/trading/status` | 引擎综合状态 | — | `{running, paused, mode, balance, positions, stock_codes, market_regime, screener, ...}` |
| GET | `/api/trading/today_trades` | 今日成交 | — | `{trades: [...]}` |
| GET | `/api/trading/alerts` | 告警历史 | — | `{alerts: [...]}` |
| GET | `/api/trading/decisions` | 最新策略决策 | — | `{mode, threshold, scores: {code: {...}}, signals: [...], exits: [...]}` |
| GET | `/api/trading/decision_history` | 决策历史 | — | `[{timestamp, decisions}, ...]` |
| GET | `/api/trading/equity_history` | 权益历史 | — | `[{date, total}, ...]` |
| POST | `/api/trading/pause` | 暂停引擎 | Form: `reason` | `{status: "ok"}` |
| POST | `/api/trading/resume` | 恢复引擎 | — | `{status: "ok"}` |
| POST | `/api/trading/force_sell_all` | 一键清仓 | — | `{status: "ok", sold: [...]}` |
| POST | `/api/trading/reset_account` | 重置模拟账户 | — | `{status: "ok"}` |
| POST | `/api/trading/update_stocks` | 更新股票池 | Form: `stocks` | `{status: "ok", stocks: [...]}` |
| POST | `/api/trading/update_strategies` | 切换策略 | Form: `strategies` | `{status: "ok", strategies: [...]}` |
| POST | `/api/trading/update_alert` | 更新告警配置 | Form: 钉钉/微信参数 | `{status: "ok"}` |

### 数据接口

| 方法 | 路径 | 说明 | 参数 | 响应 |
|------|------|------|------|------|
| GET | `/api/data/kline/{code}` | K线数据 | Query: `period`, `start_date`, `end_date` | `{code, name, period, data: [{timestamp, open, high, low, close, volume, amount}, ...]}` |
| GET | `/api/data/stock_names` | 股票名称 | Query: `codes` | `{code: name, ...}` |

### 智能选股接口

| 方法 | 路径 | 说明 | 请求 | 响应 |
|------|------|------|------|------|
| GET | `/api/screener/result` | 最新选股结果 | — | `{date, time, count, stocks: [...], dimensions, weights}` |
| POST | `/api/screener/run` | 手动触发选股 | JSON: `{top_n: 20}` | `{success, count, result: {...}}` |
| POST | `/api/screener/merge` | 合并到股票池 | JSON: `{codes: [...]}` | `{success, added: [...], added_count, total_count}` |

### 回测接口

| 方法 | 路径 | 说明 | 请求 | 响应 |
|------|------|------|------|------|
| POST | `/api/backtest` | 执行回测 | Form: `stocks`, `strategies`, `start_date`, `end_date` | `{equity, benchmark, summary, trades, rule_stats, ...}` |
| POST | `/api/walkforward` | Walk-Forward 检测 | — | `{is_overfit, overfit_ratio, stability_score, ...}` |
| GET | `/api/result` | 最近回测结果 | — | 同回测响应 |

### 日志接口

| 方法 | 路径 | 说明 | 响应 |
|------|------|------|------|
| GET | `/api/logs/trades/{date}` | 指定日交易日志 | `[{...}, ...]` |
| GET | `/api/logs/signals/{date}` | 指定日信号日志 | `[{...}, ...]` |
| GET | `/api/logs/risk/{date}` | 指定日风控事件 | `[{...}, ...]` |
| GET | `/api/logs/dates` | 有日志的日期 | `{dates: [...]}` |

### 其他

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | SPA 入口（Vue `index.html` 或 Jinja 降级） |
| GET | `/api/strategies` | 所有已注册策略列表 |
| GET | `/{path:path}` | SPA 回退路由 |

---

## 8. 策略注册表

### 实时交易策略（`STRATEGY_FACTORY`）

| 注册键 | 类 | 说明 |
|--------|---|------|
| `自适应智能策略` | `AdaptiveStrategy` | 默认且推荐的核心策略 |

### 传统策略（`LEGACY_STRATEGY_FACTORY`）

| 注册键 | 类 | 参数 |
|--------|---|------|
| `MA5_20` | `MACrossStrategy` | 5日/20日均线 |
| `MA10_30` | `MACrossStrategy` | 10日/30日均线 |
| `三均线` | `TripleMAStrategy` | 5/10/20日 |
| `MACD` | `MACDStrategy` | 12/26/9 |
| `布林带` | `BollingerBandStrategy` | 20/2.0 |
| `RSI` | `RSIStrategy` | 14/30/70 |
| `KDJ` | `KDJStrategy` | 9 |
| `动量突破20` | `MomentumStrategy` | 20日 |
| `动量突破55` | `MomentumStrategy` | 55日 |
| `多因子选股` | `FactorScoreStrategy` | 20日/Top5 |
| `放量突破2x` | `VolumeBreakoutStrategy` | 2倍量 |
| `放量突破3x` | `VolumeBreakoutStrategy` | 3倍量 |
| `跳空缺口` | `GapStrategy` | 2%阈值 |
| `连阳连阴` | `ConsecutivePatternStrategy` | 连续3天 |
| `配对强弱` | `PairsRelativeStrengthStrategy` | 60日/1.5σ |
| `均值回归` | `MeanReversionStrategy` | 20日/±2σ |
| `行业轮动` | `SectorRotationStrategy` | 20日 |
| `北向资金流` | `CapitalFlowStrategy` | 5日窗口 |

合并注册表 `ALL_STRATEGY_FACTORY = {**STRATEGY_FACTORY, **LEGACY_STRATEGY_FACTORY}`

---

## 9. 关键流程

### 9.1 实时交易日内流程

```
09:00  引擎启动 → _check_new_day()
       ├── 智能选股（自动筛选，不自动合并）
       ├── 加载历史数据（各股票最近250日日线）
       ├── 更新市场环境（沪深300 + 上证指数）
       └── 计算策略权重

09:30  开盘 → 进入交易循环
       ├── 轮询实时行情（每30秒）
       ├── 更新券商持仓价格
       ├── 策略信号生成
       ├── 止损检查（DynamicExitManager）
       ├── 风控过滤（DynamicRiskManager）
       ├── 执行买卖
       └── 缓存决策数据

11:30  午休 → 暂停轮询

13:00  午盘 → 恢复轮询

15:00  收盘 → _on_market_close()
       ├── 保存持仓快照
       ├── 日终统计
       └── 发送日报告警
```

### 9.2 回测流程

```
POST /api/backtest
 ├── 获取各股票历史数据
 ├── 构建策略实例
 ├── MultiStrategyBacktestV3.run()
 │   ├── 加 A股规则标记
 │   ├── 预热期（skip 前 N 天）
 │   ├── 逐日循环
 │   │   ├── 更新行情
 │   │   ├── 大盘择时 → 风控
 │   │   ├── 各策略 generate_signals()
 │   │   ├── StrategySelector 再平衡权重
 │   │   ├── 止损检查（自适应）
 │   │   ├── 信号聚合与过滤
 │   │   └── 模拟买卖
 │   └── 生成绩效统计
 ├── 获取沪深300基准数据
 └── 返回权益曲线 + 统计 + 交易记录
```

---

## 10. 持久化与状态管理

| 文件 | 格式 | 内容 | 触发时机 |
|------|------|------|---------|
| `state/paper_broker_state.json` | JSON | 模拟盘持仓、资金、冻结份额 | 每笔交易后自动保存 |
| `state/user_config.json` | JSON | 股票池、策略选择 | 用户通过 API 修改后保存 |
| `state/screener_cache_*.json` | JSON | 选股结果（按日缓存） | 选股完成后保存 |
| `logs/trades/*.json` | JSON | 交易记录 | 每笔成交后追加 |
| `logs/signals/*.json` | JSON | 信号记录 | 每个信号生成后追加 |
| `logs/risk_events/*.json` | JSON | 风控事件 | 风控触发后追加 |
| `logs/positions/*.json` | JSON | 持仓快照 | 每日收盘后保存 |

---

## 11. 部署说明

### 环境要求

- Python 3.10+
- Windows（EasyTrader 仅支持 Windows）
- 网络畅通（需访问腾讯/东方财富 API）

### 安装步骤

```bash
# 创建虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 启动系统
python main.py --port 8550
```

### 生产部署注意事项

1. **不要在生产环境使用 `--mode live` 前未经充分模拟验证**
2. 建议通过 `systemd` 或 Windows 服务管理器实现自动重启
3. 日志文件会持续增长，建议配置定期清理（保留最近30天）
4. 模拟盘状态文件 `paper_broker_state.json` 包含持仓快照，重启后自动恢复
5. 前端 Vue SPA 需先执行 `npm run build`，否则降级为 Jinja2 模板
