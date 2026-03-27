# A股智能量化交易系统 — 前端技术文档

> 版本: v2.0 | 更新日期: 2026-03-27 | 框架: Vue 3.5.31 / Vite 8 / Ant Design Vue 4

---

## 目录

1. [系统概述](#1-系统概述)
2. [技术栈与依赖](#2-技术栈与依赖)
3. [目录结构](#3-目录结构)
4. [构建与开发](#4-构建与开发)
5. [应用入口与全局配置](#5-应用入口与全局配置)
6. [路由系统](#6-路由系统)
7. [状态管理 (Pinia)](#7-状态管理-pinia)
8. [API 层](#8-api-层)
9. [页面视图详解](#9-页面视图详解)
10. [组件库详解](#10-组件库详解)
11. [图表库集成](#11-图表库集成)
12. [样式与主题系统](#12-样式与主题系统)
13. [与后端集成](#13-与后端集成)
14. [性能优化](#14-性能优化)

---

## 1. 系统概述

前端采用 Vue 3 单页应用（SPA）架构，提供专业级量化交易监控与管理界面。

核心能力：
- **实时监控大盘**：市场环境、持仓盈亏、引擎状态、权益曲线
- **策略决策透明**：五维评分矩阵、买卖信号时间线、出场监控、雷达图
- **智能选股系统**：全市场扫描结果展示、手动勾选合并到监控池
- **K线分析**：日线/分钟线蜡烛图、技术指标叠加（MA/VOL/MACD）
- **回测分析**：策略收益 vs 沪深300 对比曲线、绩效KPI、交易记录
- **日志查询**：按日期查看交易/信号/风控日志

UI 设计风格：
- 暗色主题（深色背景 + 高对比文字）
- 专业量化终端风格
- A股惯例配色（红涨绿跌）
- 响应式布局

---

## 2. 技术栈与依赖

### 运行时依赖

| 包名 | 版本 | 用途 |
|------|------|------|
| `vue` | ^3.5.31 | 核心框架（Composition API） |
| `vue-router` | ^4.6.4 | SPA 路由（History 模式） |
| `pinia` | ^2.3.1 | 状态管理 |
| `ant-design-vue` | ^4.2.6 | UI 组件库 |
| `@ant-design/icons-vue` | ^7.0.1 | 图标库 |
| `@antv/g2plot` | ^2.4.35 | 统计图表（折线图、面积图、雷达图） |
| `klinecharts` | ^9.8.12 | 专业 K线蜡烛图 |
| `dayjs` | ^1.11.20 | 日期处理 |

### 开发依赖

| 包名 | 版本 | 用途 |
|------|------|------|
| `vite` | ^8.0.1 | 构建工具 |
| `@vitejs/plugin-vue` | ^6.0.5 | Vue SFC 编译 |

---

## 3. 目录结构

```
frontend/
├── index.html                          # HTML 入口（标题: A股智能量化交易系统）
├── package.json                        # 依赖与脚本
├── vite.config.js                      # Vite 配置
│
├── public/                             # 静态资源（不经构建处理）
│   ├── favicon.svg
│   └── icons.svg
│
├── src/
│   ├── main.js                         # Vue 应用入口
│   ├── App.vue                         # 根组件（布局 + 暗色主题）
│   │
│   ├── router/
│   │   └── index.js                    # 路由定义（6个页面）
│   │
│   ├── stores/
│   │   └── trading.js                  # Pinia Store（集中状态）
│   │
│   ├── api/                            # API 请求层
│   │   ├── trading.js                  #   交易引擎 API
│   │   ├── data.js                     #   数据/选股 API
│   │   ├── backtest.js                 #   回测 API
│   │   └── logs.js                     #   日志 API
│   │
│   ├── views/                          # 页面视图（6个）
│   │   ├── MonitorView.vue             #   实时监控（默认首页）
│   │   ├── DecisionView.vue            #   决策透明
│   │   ├── ScreenerView.vue            #   智能选股
│   │   ├── KLineView.vue               #   K线分析
│   │   ├── BacktestView.vue            #   回测分析
│   │   └── LogView.vue                 #   交易日志
│   │
│   ├── components/                     # 可复用组件
│   │   ├── layout/                     #   布局组件
│   │   │   ├── AppSidebar.vue          #     侧栏导航
│   │   │   └── AppHeader.vue           #     顶栏状态
│   │   ├── charts/                     #   图表组件
│   │   │   ├── EquityCurve.vue         #     权益面积图
│   │   │   ├── KLinePanel.vue          #     K线蜡烛图
│   │   │   └── RadarScore.vue          #     五维雷达图
│   │   ├── decision/                   #   决策组件
│   │   │   ├── StockScorePanel.vue     #     评分矩阵表
│   │   │   └── SignalTimeline.vue      #     信号时间线
│   │   ├── trading/                    #   交易组件
│   │   │   ├── EngineControl.vue       #     引擎控制面板
│   │   │   ├── KpiGrid.vue             #     KPI 指标网格
│   │   │   ├── PositionTable.vue       #     持仓表格
│   │   │   └── TradeTable.vue          #     成交表格
│   │   ├── market/                     #   市场组件
│   │   │   ├── RegimeCard.vue          #     市场环境卡片
│   │   │   └── DimensionBar.vue        #     维度评分条
│   │   └── config/                     #   配置组件
│   │       ├── StockPoolEditor.vue     #     股票池编辑器
│   │       └── AlertConfig.vue         #     告警渠道配置
│   │
│   ├── styles/
│   │   └── main.css                    # 全局样式 + CSS 变量
│   │
│   └── assets/
│       └── vite.svg                    # Vite 默认资源
│
└── dist/                               # 构建输出（vite build）
    ├── index.html
    └── assets/                         # 哈希命名的 JS/CSS
```

---

## 4. 构建与开发

### Vite 配置

```javascript
// vite.config.js
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,                          // 开发服务器端口
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8550', // 代理到后端
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',                      // 构建输出目录
    assetsDir: 'assets',                 // 静态资源子目录
  },
})
```

### 开发命令

```bash
# 安装依赖
npm install

# 开发模式（热更新，端口 5173）
npm run dev

# 生产构建（输出到 dist/）
npm run build

# 预览构建结果
npm run preview
```

### 开发模式 vs 生产模式

| 特性 | 开发模式 | 生产模式 |
|------|---------|---------|
| 地址 | `http://localhost:5173` | `http://127.0.0.1:8550` |
| API 调用 | Vite proxy → 后端 8550 | 同源直接请求 |
| 热更新 | 支持 | — |
| 文件来源 | Vite dev server | FastAPI 静态文件托管 |

---

## 5. 应用入口与全局配置

### `main.js` — 应用初始化

```javascript
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import router from './router'
import Antd from 'ant-design-vue'
import App from './App.vue'
import './styles/main.css'

const app = createApp(App)
app.use(createPinia())      // 状态管理
app.use(router)              // 路由
app.use(Antd)                // UI 组件库（全量引入）
app.mount('#app')
```

### `App.vue` — 根组件

负责全局布局和暗色主题配置：

```
┌─────────────────────────────────────────┐
│  a-config-provider (暗色主题)            │
│  ┌──────────┬──────────────────────────┐ │
│  │          │  AppHeader               │ │
│  │  App     ├──────────────────────────┤ │
│  │  Sidebar │                          │ │
│  │          │  router-view             │ │
│  │          │  (fade 过渡)              │ │
│  │          │                          │ │
│  └──────────┴──────────────────────────┘ │
└─────────────────────────────────────────┘
```

**Ant Design Vue 主题 Token：**

| Token | 值 | 说明 |
|-------|---|------|
| `algorithm` | `theme.darkAlgorithm` | 暗色算法 |
| `colorPrimary` | `#6c63ff` | 主色调（紫色） |
| `colorBgContainer` | `#16213e` | 容器背景 |
| `colorBgLayout` | `#0a0f1e` | 布局背景 |
| `borderRadius` | `8` | 全局圆角 |
| `fontSize` | `13` | 全局字号 |

---

## 6. 路由系统

**文件**：`src/router/index.js`

采用 `createWebHistory()` 模式（HTML5 History API）。

| 路径 | 路由名 | 组件 | 标题 | 图标 | 加载方式 |
|------|--------|------|------|------|---------|
| `/` | — | — | — | — | 重定向到 `/monitor` |
| `/monitor` | `Monitor` | `MonitorView.vue` | 实时监控 | `DashboardOutlined` | 懒加载 |
| `/decision` | `Decision` | `DecisionView.vue` | 决策透明 | `AimOutlined` | 懒加载 |
| `/screener` | `Screener` | `ScreenerView.vue` | 智能选股 | `ThunderboltOutlined` | 懒加载 |
| `/kline` | `KLine` | `KLineView.vue` | K线分析 | `StockOutlined` | 懒加载 |
| `/backtest` | `Backtest` | `BacktestView.vue` | 回测分析 | `ExperimentOutlined` | 懒加载 |
| `/logs` | `Logs` | `LogView.vue` | 交易日志 | `FileTextOutlined` | 懒加载 |

**路由元信息 (`meta`)**：
- `title`：页面标题（显示在顶栏）
- `icon`：侧栏菜单图标名

---

## 7. 状态管理 (Pinia)

**文件**：`src/stores/trading.js`

采用 **Composition API 风格**（Setup Store）。

### State

| 状态 | 类型 | 说明 |
|------|------|------|
| `status` | `ref({})` | 引擎综合状态（账户/持仓/风控/引擎信息） |
| `todayTrades` | `ref([])` | 今日成交记录 |
| `alerts` | `ref([])` | 告警历史列表 |
| `decisions` | `ref({})` | 当前策略决策快照 |
| `decisionHistory` | `ref([])` | 决策历史序列 |
| `equityHistory` | `ref([])` | 权益历史（`[{date, total}, ...]`） |
| `autoRefresh` | `ref(false)` | 自动刷新开关 |
| `loading` | `ref(false)` | 全局加载状态 |

### Computed

| 属性 | 来源 | 说明 |
|------|------|------|
| `regime` | `status.market_regime` | 市场环境对象 |
| `positions` | `status.positions` | 当前持仓 |
| `balance` | `status.balance` | 账户余额 |
| `stockCodes` | `status.stock_codes` | 监控股票池 |

### Actions

| 方法 | 说明 |
|------|------|
| `fetchAll()` | 并行拉取状态 + 成交 + 告警 |
| `fetchDecisionsData()` | 拉取最新决策 |
| `fetchDecisionHistoryData()` | 拉取决策历史 |
| `fetchEquity()` | 拉取权益历史 |
| `startAutoRefresh(interval)` | 开启定时刷新（默认8秒） |
| `stopAutoRefresh()` | 停止定时刷新 |
| `toggleAutoRefresh(interval)` | 切换自动刷新 |

### 数据流

```
Component 挂载
 └── onMounted()
      ├── store.fetchAll()          → status / todayTrades / alerts
      ├── store.fetchDecisionsData() → decisions
      └── store.fetchEquity()        → equityHistory

自动刷新（8秒间隔）
 └── setInterval
      └── store.fetchAll()
```

---

## 8. API 层

所有 API 请求封装在 `src/api/` 目录下，使用原生 `fetch` API。

### `api/trading.js` — 交易引擎

| 函数 | HTTP | 路径 | 参数 | 返回 |
|------|------|------|------|------|
| `fetchStatus()` | GET | `/api/trading/status` | — | 引擎状态对象 |
| `fetchTodayTrades()` | GET | `/api/trading/today_trades` | — | 成交列表 |
| `fetchAlerts()` | GET | `/api/trading/alerts` | — | 告警列表 |
| `fetchDecisions()` | GET | `/api/trading/decisions` | — | 决策快照 |
| `fetchDecisionHistory()` | GET | `/api/trading/decision_history` | — | 决策历史 |
| `fetchEquityHistory()` | GET | `/api/trading/equity_history` | — | 权益序列 |
| `pauseEngine(reason)` | POST | `/api/trading/pause` | FormData: `reason` | 结果 |
| `resumeEngine()` | POST | `/api/trading/resume` | — | 结果 |
| `forceSellAll()` | POST | `/api/trading/force_sell_all` | — | 结果 |
| `resetAccount()` | POST | `/api/trading/reset_account` | — | 结果 |
| `updateStocks(stocks)` | POST | `/api/trading/update_stocks` | FormData: `stocks` | 结果 |
| `updateAlertConfig(cfg)` | POST | `/api/trading/update_alert` | FormData | 结果 |

### `api/data.js` — 数据与选股

| 函数 | HTTP | 路径 | 参数 | 返回 |
|------|------|------|------|------|
| `fetchKLine(code, period, start, end)` | GET | `/api/data/kline/{code}` | Query | K线数据 |
| `fetchStockNames(codes)` | GET | `/api/data/stock_names` | Query: `codes` | 名称映射 |
| `fetchScreenerResult()` | GET | `/api/screener/result` | — | 选股结果 |
| `runScreener(topN)` | POST | `/api/screener/run` | JSON: `{top_n}` | 选股结果 |
| `mergeToPool(codes)` | POST | `/api/screener/merge` | JSON: `{codes}` | 合并结果 |

### `api/backtest.js` — 回测

| 函数 | HTTP | 路径 | 参数 | 返回 |
|------|------|------|------|------|
| `runBacktest(stocks, strategies, start, end)` | POST | `/api/backtest` | FormData | 回测结果 |
| `runWalkForward()` | POST | `/api/walkforward` | — | 过拟合报告 |

### `api/logs.js` — 日志

| 函数 | HTTP | 路径 | 参数 | 返回 |
|------|------|------|------|------|
| `fetchTradeLogs(dateStr)` | GET | `/api/logs/trades/{date}` | — | 交易日志 |
| `fetchSignalLogs(dateStr)` | GET | `/api/logs/signals/{date}` | — | 信号日志 |
| `fetchRiskLogs(dateStr)` | GET | `/api/logs/risk/{date}` | — | 风控日志 |
| `fetchLogDates()` | GET | `/api/logs/dates` | — | 日期列表 |

---

## 9. 页面视图详解

### 9.1 MonitorView — 实时监控（默认首页）

**文件**：`src/views/MonitorView.vue`

页面布局：

```
┌─────────────────────────────────────────┐
│  RegimeCard（市场环境 + 五维评分）        │
├─────────────────────────────────────────┤
│  EngineControl（引擎控制按钮组）          │
├─────────────────────────────────────────┤
│  KpiGrid（KPI 指标网格）                 │
├─────────────────────────────────────────┤
│  PositionTable（当前持仓）               │
├──────────────────┬──────────────────────┤
│  TradeTable      │  Alerts               │
│  (今日成交)       │  (告警历史)            │
├──────────────────┴──────────────────────┤
│  StockPoolEditor  │  AlertConfig          │
│  (股票池编辑)      │  (告警渠道)            │
├─────────────────────────────────────────┤
│  EquityCurve（权益走势）                  │
└─────────────────────────────────────────┘
```

**数据流**：
- `onMounted`：调用 `store.fetchAll()` + `store.fetchEquity()`
- 自动刷新：通过 `EngineControl` 组件触发 `store.toggleAutoRefresh()`

### 9.2 DecisionView — 决策透明

**文件**：`src/views/DecisionView.vue`

展示自适应策略的完整决策过程：

| 区块 | 组件 | 数据源 |
|------|------|--------|
| 策略评分矩阵 | `StockScorePanel` | `decisions.scores` |
| 买卖信号流 | `SignalTimeline` | `decisions.signals` |
| 五维雷达图 | `RadarScore` | 选中股票的评分 |
| 出场监控表 | 内联 `a-table` | `decisions.exits` |
| 历史决策时间线 | 内联展示 | `decisionHistory` |

**交互**：点击评分矩阵中的股票 → 右侧雷达图联动显示。

### 9.3 ScreenerView — 智能选股

**文件**：`src/views/ScreenerView.vue`

功能要点：
- **选股数量选择器**：`a-segmented` 组件，选项 5/10/20/30 只，默认 20
- **评分体系说明**：五维度卡片（量价/动量/技术/估值/关注度）+ 权重
- **结果表格**：`a-table` 带多选 `row-selection`
  - 排名徽章（金银铜前三）
  - 各维度评分条 + 综合进度条
  - 涨跌幅红绿配色
  - 操作列：跳转K线分析
- **合并操作栏**：全选/反选 + "加入监控股票池"按钮
- **手动触发**："立即选股"按钮，带全屏 loading 提示

### 9.4 KLineView — K线分析

**文件**：`src/views/KLineView.vue`

功能要点：
- **股票选择**：下拉框（显示代码 + 中文名）
- **周期切换**：日线 / 1分钟 / 5分钟 / 15分钟 / 30分钟 / 60分钟
- **K线图表**：`KLinePanel` 组件，支持 MA/VOL/MACD 叠加
- **侧栏信息**：当前股票的五维评分（来自决策数据）
- **URL 参数支持**：通过 `route.query.code` 自动加载指定股票
- **时区处理**：后端返回 UTC+8 时间戳

### 9.5 BacktestView — 回测分析

**文件**：`src/views/BacktestView.vue`

功能要点：
- **回测配置表单**：股票池、起止日期
- **固定策略**：自适应智能策略（不可切换）
- **KPI 网格**：总收益率、年化收益、夏普比率、最大回撤、胜率、盈亏比等
- **A股规则统计**：涨停拒买、跌停拒卖、止损触发、风控阻止
- **权益曲线**：G2Plot `Line` 多折线图（策略收益 vs 沪深300）
- **交易记录表**：最近50条，显示买卖价格/盈亏/收益率/持仓天数
- **Walk-Forward 检测**：过拟合分析报告

**图表注意事项**：
- Y轴 formatter 接收字符串参数，需用 `parseFloat()` 转换
- 策略数据与基准数据日期可能不完全对齐，使用 `bmMap` 做日期映射

### 9.6 LogView — 交易日志

**文件**：`src/views/LogView.vue`

功能要点：
- 日期选择器
- 日志类型切换：交易 / 信号 / 风控
- JSON 格式展示日志记录

---

## 10. 组件库详解

### 布局组件

#### `AppSidebar.vue` — 侧栏导航

| Props | 类型 | 说明 |
|-------|------|------|
| `collapsed` | `Boolean` | 是否折叠 |

| Emits | 说明 |
|-------|------|
| `toggle` | 切换折叠状态 |

路由映射机制：
- `menuKeyMap`：路由名 → 菜单键（如 `KLine` → `kline`）
- `routeNameMap`：菜单键 → 路由名（如 `kline` → `KLine`）
- 点击菜单项 → `router.push({ name: routeNameMap[key] })`

#### `AppHeader.vue` — 顶栏

| Props | 类型 | 说明 |
|-------|------|------|
| `collapsed` | `Boolean` | 侧栏折叠状态 |

| Emits | 说明 |
|-------|------|
| `toggle` | 切换折叠 |

显示内容：折叠按钮、当前页标题、引擎状态标签、交易模式标签、实时时钟。

### 图表组件

#### `KLinePanel.vue` — K线蜡烛图

| Props | 类型 | 默认值 | 说明 |
|-------|------|--------|------|
| `data` | `Array` | `[]` | K线数据 `[{timestamp, open, high, low, close, volume}, ...]` |
| `trades` | `Array` | `[]` | 成交标注（预留，当前未使用） |

基于 `klinecharts` v9.8.12 构建：
- 主图：蜡烛图 + MA 均线
- 副图1：VOL 成交量
- 副图2：MACD 指标
- A股配色：红涨(`#f44336`)、绿跌(`#4caf50`)
- 网格/十字线/分隔线自定义样式

生命周期：
- `onMounted`：`nextTick` 后初始化图表
- `watch(data)`：数据变化时 `applyNewData()` 或重新初始化
- `onUnmounted`：`dispose()` 释放资源

#### `EquityCurve.vue` — 权益面积图

| Props | 类型 | 默认值 | 说明 |
|-------|------|--------|------|
| `data` | `Array` | `[]` | `[{date, total}, ...]` |

基于 G2Plot `Area` 组件：
- 渐变填充（紫色系透明度渐变）
- Y轴万元单位格式化
- 空数据时显示 `a-empty`

#### `RadarScore.vue` — 五维雷达图

| Props | 类型 | 说明 |
|-------|------|------|
| `scores` | `Object` | `{trend, momentum, volume, volatility, pattern}` |
| `code` | `String` | 股票代码 |

基于 G2Plot `Radar` 组件（动态 import）。

### 决策组件

#### `StockScorePanel.vue` — 评分矩阵

| Props | 类型 | 说明 |
|-------|------|------|
| `scores` | `Object` | `{code: {total, trend, momentum, volume, volatility, pattern, pass, threshold}}` |
| `mode` | `String` | 当前策略模式（bull/range/bear） |
| `threshold` | `Number` | 买入阈值分数 |

表格展示所有监控股票的五维评分，达标行高亮。

#### `SignalTimeline.vue` — 信号时间线

| Props | 类型 | 说明 |
|-------|------|------|
| `signals` | `Array` | `[{code, direction, confidence, reason, strategy, ...}]` |

按时间倒序展示买卖信号，买入绿色、卖出红色标记。支持 ALL/BUY/SELL 分段筛选。

### 交易组件

#### `EngineControl.vue` — 引擎控制

| Emits | 说明 |
|-------|------|
| `refresh` | 手动刷新数据 |
| `toggleAutoRefresh` | 切换自动刷新 |

按钮组：刷新 / 暂停 / 恢复 / 一键清仓 / 重置账户 / 自动刷新开关

清仓和重置操作需二次确认（`Modal.confirm`）。

#### `KpiGrid.vue` — KPI 指标网格

| Props | 类型 | 说明 |
|-------|------|------|
| `status` | `Object` | 完整引擎状态 |

KPI 分组：
- 账户类：总资产、可用资金、持仓市值、今日盈亏、总收益率、今日交易数
- 运行类：风控等级、引擎状态、数据馈送状态

盈利红色、亏损绿色（A股惯例）。

#### `PositionTable.vue` — 持仓表格

| Props | 类型 | 说明 |
|-------|------|------|
| `positions` | `Object` | `{code: {name, total_amount, cost_price, current_price, profit_pct, ...}}` |

列：代码/名称、数量（总/可用/冻结）、成本价、现价、盈亏额、盈亏率、市值。

盈亏配色：正值红色、负值绿色。

#### `TradeTable.vue` — 成交表格

| Props | 类型 | 默认值 | 说明 |
|-------|------|--------|------|
| `trades` | `Array` | `[]` | 成交记录列表 |
| `title` | `String` | `'今日交易记录'` | 表格标题 |

列：时间、代码、名称、方向、价格、数量、金额、策略。

### 市场组件

#### `RegimeCard.vue` — 市场环境卡片

| Props | 类型 | 说明 |
|-------|------|------|
| `regime` | `Object` | `{regime, score, trend, momentum, volatility, volume, position}` |
| `status` | `Object` | 引擎状态（用于页脚信息） |

显示：市场状态标签（带颜色）、综合得分、五维 `DimensionBar` 条形图。

#### `DimensionBar.vue` — 维度评分条

| Props | 类型 | 默认值 | 说明 |
|-------|------|--------|------|
| `label` | `String` | — | 维度名称 |
| `value` | `Number` | `0` | 评分值 [-1, +1] |

归一化可视化条，正值偏右（红色系）、负值偏左（绿色系）。

### 配置组件

#### `StockPoolEditor.vue` — 股票池编辑器

| Props | 类型 | 说明 |
|-------|------|------|
| `stockCodes` | `Array` | 当前股票代码列表 |

| Emits | 说明 |
|-------|------|
| `updated` | 更新完成后触发（父组件刷新数据） |

用户输入逗号分隔的股票代码 → 调用 `updateStocks()` API → 触发 `updated` 事件。

#### `AlertConfig.vue` — 告警渠道配置

表单字段：
- 钉钉推送开关 + Webhook URL
- 微信推送开关 + Webhook URL（企业微信 或 Server酱）

提交调用 `updateAlertConfig()` API。

---

## 11. 图表库集成

### AntV G2Plot（统计图表）

**版本**：v2.4.35

使用方式：**动态 import**（按需加载，减小首屏体积）

```javascript
const { Line } = await import('@antv/g2plot')
const chart = new Line(containerElement, { ... })
chart.render()
```

使用场景：

| 组件 | 图表类型 | 用途 |
|------|---------|------|
| `EquityCurve.vue` | `Area` | 权益走势面积图 |
| `BacktestView.vue` | `Line` | 策略收益 vs 沪深300 对比线 |
| `RadarScore.vue` | `Radar` | 五维评分雷达图 |

**注意事项**：
- `yAxis.label.formatter` 回调的参数 `v` 是**字符串**类型，需用 `parseFloat(v)` 转换
- 使用 `destroy()` 清理旧图表实例，避免内存泄漏
- 主题设置 `{ background: 'transparent' }` 以适配暗色背景

### KLineChart（K线蜡烛图）

**版本**：v9.8.12

使用方式：直接 import

```javascript
import { init, dispose } from 'klinecharts'
const chart = init(containerElement, { styles: { ... } })
chart.createIndicator('MA', false, { id: 'candle_pane' })
chart.createIndicator('VOL')
chart.createIndicator('MACD')
chart.applyNewData(data)
```

**数据格式要求**：

```javascript
{
  timestamp: 1711008000000,  // POSIX 毫秒时间戳（UTC+8）
  open: 10.5,
  high: 11.2,
  low: 10.3,
  close: 10.8,
  volume: 12345678,
  amount: 134567890          // 可选：成交额
}
```

**注意事项**：
- 必须使用 v9.x API，v10.x (beta) 有破坏性变更
- 使用 `nextTick` 确保 DOM 就绪后再初始化
- A股配色需手动配置（红涨绿跌，与国际惯例相反）
- `onUnmounted` 中调用 `dispose()` 释放资源

---

## 12. 样式与主题系统

### 全局 CSS 变量

**文件**：`src/styles/main.css`

```css
:root {
  --bg-primary: #0a0f1e;        /* 页面背景 */
  --bg-card: #16213e;           /* 卡片背景 */
  --bg-card-hover: #1a2744;     /* 卡片悬停 */
  --border-color: #1e3a5f;      /* 边框色 */
  --text-primary: #e0e0e0;      /* 主文字 */
  --text-secondary: #8888aa;    /* 次要文字 */
  --accent: #6c63ff;            /* 强调色（紫色） */
  --up-color: #f44336;          /* 涨 — 红色（A股惯例） */
  --down-color: #4caf50;        /* 跌 — 绿色（A股惯例） */
  --sidebar-width: 200px;       /* 侧栏宽度 */
  --sidebar-collapsed: 64px;    /* 折叠宽度 */
  --header-height: 48px;        /* 顶栏高度 */
}
```

### 工具类

| 类名 | 用途 |
|------|------|
| `.panel` | 卡片面板（圆角 + 边框 + 背景 + 间距） |
| `.panel-title` | 面板标题（粗体 + 左边紫色边框） |
| `.kpi-card` | KPI 指标卡（小圆角 + 居中） |
| `.btn-sm` | 小按钮 |
| `.profit` | 盈利文字（红色） |
| `.loss` | 亏损文字（绿色） |

### 路由过渡动画

```css
.fade-enter-active { transition: opacity 0.2s ease; }
.fade-leave-active { transition: opacity 0.15s ease; }
.fade-enter-from,
.fade-leave-to { opacity: 0; }
```

### 自定义滚动条

```css
::-webkit-scrollbar { width: 6px; }
::-webkit-scrollbar-track { background: var(--bg-primary); }
::-webkit-scrollbar-thumb { background: #334; border-radius: 3px; }
```

### 组件级样式

各 `.vue` 文件使用 `<style scoped>` 隔离样式，常见模式：
- 排名徽章：金(`#ffd700`)/银(`#c0c0c0`)/铜(`#cd7f32`) 渐变
- 表格行高亮：`.top-row td { background: rgba(108, 99, 255, 0.04) }`
- 评分条：动态宽度 + 颜色映射

---

## 13. 与后端集成

### 开发模式

```
Browser → localhost:5173 (Vite Dev Server)
                │
                ├── /src/**  → HMR 热更新
                └── /api/**  → Proxy → 127.0.0.1:8550 (FastAPI)
```

Vite 配置 proxy 将 `/api` 请求转发到后端。

### 生产模式

```
Browser → 127.0.0.1:8550 (FastAPI)
                │
                ├── /assets/**  → StaticFiles(frontend/dist/assets)
                ├── /api/**     → FastAPI 路由处理
                └── /*          → frontend/dist/index.html (SPA 回退)
```

后端 `web/app.py` 负责：
1. 挂载 `frontend/dist/assets` 为静态资源
2. 根路由 `/` 返回 `index.html`
3. 非 `/api` 路径全部回退到 `index.html`（支持 History 路由）
4. CORS 中间件允许开发端口 `5173`

### API 请求约定

- 所有请求以 `/api` 为前缀
- GET 请求用 Query 参数
- POST 请求混用 FormData（旧接口）和 JSON（新接口）
- 响应统一为 JSON
- 错误时返回 `{error: "message"}` + 对应 HTTP 状态码

---

## 14. 性能优化

### 已实施

| 优化项 | 说明 |
|--------|------|
| **路由懒加载** | 所有页面视图使用 `() => import(...)` 动态加载 |
| **图表动态引入** | G2Plot 使用 `await import('@antv/g2plot')` 按需加载 |
| **图表实例复用** | `destroy()` + 重建，避免内存泄漏 |
| **定时刷新控制** | 自动刷新可开关，默认8秒间隔，减少不必要请求 |
| **Pinia 集中管理** | 避免组件间重复请求相同数据 |
| **CSS 变量系统** | 主题一致性，减少重复样式声明 |

### 建议优化

| 优化项 | 说明 |
|--------|------|
| **Ant Design Vue 按需引入** | 当前全量引入，可改用 `unplugin-vue-components` 自动按需加载 |
| **代码分割** | 当前单 chunk 超过 500KB，建议配置 `build.rolldownOptions.output.codeSplitting` |
| **WebSocket 实时推送** | 替代轮询，减少延迟与请求数 |
| **虚拟滚动** | 选股结果 / 日志列表数据量大时使用虚拟滚动 |
| **图表数据缓存** | K线数据可在前端做本地缓存，避免切换时段重复请求 |
