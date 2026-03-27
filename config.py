"""
配置文件 - 量化交易系统
"""

# ============ 数据源配置 ============
# AKShare 免费数据源，无需API Key
DATA_SOURCE = "akshare"

# 默认回测股票池（精简到5只，避免等待太久）
DEFAULT_STOCKS = [
    "000001", "600519", "000858",
    "600036", "000333",
]

# ============ 回测配置 ============
BACKTEST = {
    "initial_capital": 1_000_000,    # 初始资金 100万
    "commission_rate": 0.0003,        # 佣金万分之三
    "stamp_tax_rate": 0.001,          # 印花税千分之一（卖出时收取）
    "slippage_rate": 0.001,           # 滑点千分之一
    "benchmark": "000300",            # 基准指数：沪深300
}

# ============ 策略选择器配置 ============
SELECTOR = {
    "evaluation_window": 60,          # 评估窗口（交易日）
    "rebalance_interval": 20,         # 再平衡间隔（交易日）
    "min_weight": 0.0,                # 单策略最小权重
    "max_weight": 0.6,                # 单策略最大权重
    "risk_free_rate": 0.02,           # 无风险利率（年化）
}

# ============ 风控配置 ============
RISK_CONTROL = {
    "max_single_position": 0.25,      # 单只股票最大仓位25%
    "max_sector_position": 0.40,      # 单行业最大仓位40%
    "max_drawdown_limit": 0.15,       # 最大回撤限制15%
    "stop_loss_rate": 0.08,           # 个股止损线8%（ATR止损的备用上限）
}

# ============ 自适应止损配置 ============
STOP_LOSS = {
    "atr_period": 14,                 # ATR计算周期
    "atr_multiplier": 2.0,            # 止损距离 = N x ATR
    "trailing_start_atr": 1.5,        # 盈利超过 1.5xATR 后启动移动止盈
    "trailing_step_ratio": 0.5,       # 移动止盈回撤容忍度（ATR的倍数）
    "breakeven_threshold": 0.06,      # 盈利超过6%后止损线上移到成本价
    "time_stop_days": 20,             # 持仓超过N天未盈利则平仓
    "max_stop_pct": 0.08,             # ATR止损的最大百分比上限
}

# ============ 信号过滤器配置 ============
SIGNAL_FILTER = {
    "trend_ma": 60,                   # 趋势判断均线周期
    "vol_ma": 20,                     # 成交量均线周期
    "vol_threshold": 0.50,            # 年化波动率过高阈值
    "min_score": 0.5,                 # 低于此分数的买入信号被过滤
}

# ============ Web服务配置 ============
WEB = {
    "host": "127.0.0.1",
    "port": 8501,
    "debug": True,
}

# ============ 实盘/模拟盘交易配置 ============
TRADING = {
    "mode": "paper",                  # "paper" = 模拟盘 | "live" = 实盘
    "poll_interval": 30,              # 行情轮询间隔（秒）
    "max_daily_loss": 0.03,           # 日最大亏损3%触发暂停
    "max_single_loss": 0.05,          # 单笔最大亏损5%触发报警
    "auto_pause_on_halt": True,       # 风控熔断后自动暂停
    "data_fail_threshold": 5,         # 数据获取连续失败N次暂停
}

# ============ 报警渠道配置 ============
ALERT = {
    "enable_console": True,           # 控制台日志（始终开启）
    "enable_dingtalk": False,         # 钉钉机器人
    "dingtalk_webhook": "",           # 钉钉 Webhook URL
    "enable_wechat": False,           # 企业微信 / Server酱
    "wechat_webhook": "",             # 微信 Webhook URL
}

# ============ EasyTrader 实盘配置 ============
EASYTRADER = {
    "broker": "ths",                  # "ths" = 同花顺 | "tdx" = 通达信
    "exe_path": "",                   # 客户端安装路径
}

# ============ 交易股票池 ============
TRADE_STOCKS = DEFAULT_STOCKS         # 实时交易监控的股票池（可独立配置）

# ============ 实时交易策略组合 ============
TRADE_STRATEGIES = [
    "MA5_20", "MACD", "RSI", "KDJ", "布林带",
    "动量突破20", "放量突破2x", "均值回归",
]
