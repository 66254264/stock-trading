"""
量化交易系统 — 主入口

启动方式：
    python main.py                   # 模拟盘模式（默认）
    python main.py --mode paper      # 模拟盘
    python main.py --mode live       # 实盘（需配置 easytrader）
    python main.py --web-only        # 仅启动 Web 服务
    python main.py --backtest        # 传统回测模式
"""

import os
import sys
import argparse
import threading
import logging
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from strategies.market_timing import MarketTimingStrategy
from strategies.market_regime import MarketRegimeDetector
from strategies.adaptive_strategy import AdaptiveStrategy

# 保留旧策略导入（回测仍可使用）
from strategies.ma_cross import MACrossStrategy, TripleMAStrategy
from strategies.macd_strategy import MACDStrategy
from strategies.bollinger_strategy import BollingerBandStrategy
from strategies.rsi_strategy import RSIStrategy
from strategies.kdj_strategy import KDJStrategy
from strategies.momentum import MomentumStrategy
from strategies.factor_strategy import FactorScoreStrategy
from strategies.event_strategy import VolumeBreakoutStrategy, GapStrategy, ConsecutivePatternStrategy
from strategies.stat_arb import PairsRelativeStrengthStrategy, MeanReversionStrategy
from strategies.market_timing import SectorRotationStrategy
from strategies.capital_flow import CapitalFlowStrategy

logger = logging.getLogger("quant")

# 共享的市场环境研判器（自适应策略和引擎共用）
_shared_regime_detector = MarketRegimeDetector()


# ===== 新策略注册表（自适应框架） =====
STRATEGY_FACTORY = {
    "自适应智能策略": lambda: AdaptiveStrategy(regime_detector=_shared_regime_detector),
}

# ===== 旧策略注册表（供回测使用） =====
LEGACY_STRATEGY_FACTORY = {
    "MA5_20": lambda: MACrossStrategy(5, 20),
    "MA10_30": lambda: MACrossStrategy(10, 30),
    "三均线": lambda: TripleMAStrategy(5, 10, 20),
    "MACD": lambda: MACDStrategy(12, 26, 9),
    "布林带": lambda: BollingerBandStrategy(20, 2.0),
    "RSI": lambda: RSIStrategy(14, 30, 70),
    "KDJ": lambda: KDJStrategy(9),
    "动量突破20": lambda: MomentumStrategy(20),
    "动量突破55": lambda: MomentumStrategy(55),
    "多因子选股": lambda: FactorScoreStrategy(rebalance_days=20, top_n=5),
    "放量突破2x": lambda: VolumeBreakoutStrategy(volume_mult=2.0),
    "放量突破3x": lambda: VolumeBreakoutStrategy(volume_mult=3.0),
    "跳空缺口": lambda: GapStrategy(gap_threshold=0.02),
    "连阳连阴": lambda: ConsecutivePatternStrategy(consecutive_n=3),
    "配对强弱": lambda: PairsRelativeStrengthStrategy(lookback=60, z_threshold=1.5),
    "均值回归": lambda: MeanReversionStrategy(lookback=20, z_buy=-2.0, z_sell=2.0),
    "行业轮动": lambda: SectorRotationStrategy(lookback=20),
    "北向资金流": lambda: CapitalFlowStrategy(flow_window=5),
}

ALL_STRATEGY_FACTORY = {**STRATEGY_FACTORY, **LEGACY_STRATEGY_FACTORY}


def build_strategies(names: list = None) -> list:
    """根据名称列表构建策略实例"""
    names = names or ["自适应智能策略"]
    strategies = []
    for name in names:
        factory = ALL_STRATEGY_FACTORY.get(name)
        if factory:
            strategies.append(factory())
        else:
            logger.warning(f"未知策略: {name}")
    return strategies


def start_web_server(host: str = None, port: int = None):
    """启动 Web 服务"""
    import uvicorn
    host = host or config.WEB["host"]
    port = port or config.WEB["port"]
    logger.info(f"Web 服务启动: http://{host}:{port}")
    uvicorn.run("web.app:app", host=host, port=port, reload=False, log_level="warning")


def start_trading_engine(mode: str = "paper"):
    """启动交易引擎"""
    from engine.trading_engine import TradingEngine

    saved = TradingEngine.load_user_config()

    stock_codes = saved.get("stock_codes") or getattr(config, "TRADE_STOCKS", config.DEFAULT_STOCKS)

    # 多策略共振：自适应为主，MACD+动量为辅助共振信号源
    DEFAULT_STRATEGY_COMBO = ["自适应智能策略", "MACD", "动量突破20"]
    strategy_keys = saved.get("strategy_keys") or DEFAULT_STRATEGY_COMBO
    valid_keys = [k for k in strategy_keys if k in ALL_STRATEGY_FACTORY]
    if not valid_keys:
        valid_keys = DEFAULT_STRATEGY_COMBO
    strategies = build_strategies(valid_keys)

    if saved:
        logger.info(f"从持久化配置加载 — 股票: {stock_codes}, 策略: {valid_keys}")

    market_timing = MarketTimingStrategy(20, 60, 120)

    t_cfg = getattr(config, "TRADING", {})
    t_cfg["mode"] = mode
    a_cfg = getattr(config, "ALERT", {})

    engine = TradingEngine(
        strategies=strategies,
        stock_codes=stock_codes,
        market_timing=market_timing,
        trading_config=t_cfg,
        alert_config=a_cfg,
    )
    engine._strategy_keys = list(valid_keys)

    return engine


def main():
    parser = argparse.ArgumentParser(description="量化交易系统")
    parser.add_argument("--mode", choices=["paper", "live"], default="paper",
                        help="交易模式: paper=模拟盘, live=实盘")
    parser.add_argument("--web-only", action="store_true",
                        help="仅启动 Web 服务（回测/查看模式）")
    parser.add_argument("--backtest", action="store_true",
                        help="传统回测模式")
    parser.add_argument("--no-web", action="store_true",
                        help="不启动 Web 服务")
    parser.add_argument("--host", default=None, help="Web 服务地址")
    parser.add_argument("--port", type=int, default=None, help="Web 服务端口")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    print("=" * 60)
    print("       A股量化交易系统")
    print("=" * 60)

    if args.web_only or args.backtest:
        print(f"模式: {'Web服务' if args.web_only else '回测'}")
        start_web_server(args.host, args.port)
        return

    if args.mode == "live":
        print("\n⚠ 警告: 实盘模式涉及真实资金!")
        confirm = input("确认启用实盘模式? (输入 YES 确认): ")
        if confirm != "YES":
            print("已取消")
            return

    print(f"模式: {args.mode}")

    engine = start_trading_engine(args.mode)

    print(f"策略: {[s.name for s in engine.strategies]}")
    print(f"股票: {engine.stock_codes}")
    print("=" * 60)

    if not args.no_web:
        from web.app import set_trading_engine
        set_trading_engine(engine)
        web_thread = threading.Thread(
            target=start_web_server,
            args=(args.host, args.port),
            daemon=True,
        )
        web_thread.start()
        time.sleep(1)

    try:
        engine.start()
    except KeyboardInterrupt:
        print("\n正在停止...")
        engine.stop()


if __name__ == "__main__":
    main()
