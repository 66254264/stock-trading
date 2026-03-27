# -*- coding: utf-8 -*-
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from data.data_provider import get_stock_daily
from strategies.ma_cross import MACrossStrategy, TripleMAStrategy
from strategies.macd_strategy import MACDStrategy
from strategies.bollinger_strategy import BollingerBandStrategy
from strategies.rsi_strategy import RSIStrategy
from strategies.kdj_strategy import KDJStrategy
from strategies.momentum import MomentumStrategy
from engine.backtest_engine import MultiStrategyBacktest

stocks = ["000001", "600519", "000858"]
stock_data = {}
for code in stocks:
    print(f"Fetching {code}...")
    df = get_stock_daily(code, "20230101", "20251231")
    if not df.empty:
        stock_data[code] = df
        print(f"  {code}: {len(df)} rows")

strategies = [
    MACrossStrategy(5, 20),
    TripleMAStrategy(5, 10, 20),
    MACDStrategy(12, 26, 9),
    BollingerBandStrategy(20, 2.0),
    RSIStrategy(14, 30, 70),
    KDJStrategy(9),
    MomentumStrategy(20),
]

print(f"\nRunning backtest with {len(strategies)} strategies on {len(stock_data)} stocks...")
bt = MultiStrategyBacktest(strategies)
equity, summary = bt.run(stock_data, "20230101", "20251231")

print("\n" + "=" * 50)
print("BACKTEST SUMMARY")
print("=" * 50)
safe_keys = ["总收益率", "年化收益率", "夏普比率", "最大回撤", "波动率",
             "胜率", "总交易次数", "盈利笔数", "亏损笔数", "平均持仓天数", "交易天数"]
for k in safe_keys:
    if k in summary:
        print(f"  {k}: {summary[k]}")

print(f"\nStrategy Weights:")
if "策略权重" in summary:
    for name, w in sorted(summary["策略权重"].items(), key=lambda x: -x[1]):
        if w > 0.01:
            print(f"  {name}: {w*100:.1f}%")

print(f"\nTotal Trades: {len(bt.engine.trades)}")
if bt.engine.trades:
    wins = [t for t in bt.engine.trades if t.pnl > 0]
    print(f"  Wins: {len(wins)}, Losses: {len(bt.engine.trades) - len(wins)}")
    print(f"\nLast 5 trades:")
    for t in bt.engine.trades[-5:]:
        result = "WIN" if t.pnl > 0 else "LOSS"
        print(f"  {t.code} {t.buy_date.strftime('%Y-%m-%d')} -> {t.sell_date.strftime('%Y-%m-%d')} "
              f"PnL: {t.pnl:.2f} ({t.pnl_pct*100:.1f}%) [{result}] via {t.strategy}")
