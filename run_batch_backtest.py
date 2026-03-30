"""
批量回测脚本 - 分析指定股票从2024-01-01至今的表现
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import warnings
warnings.filterwarnings('ignore')

import pandas as pd
import numpy as np
import time
import json
from datetime import datetime

from data.data_provider import get_stock_daily, get_index_daily
from engine.backtest_engine_v3 import MultiStrategyBacktestV3
from strategies.market_timing import MarketTimingStrategy
from strategies.ma_cross import MACrossStrategy, TripleMAStrategy
from strategies.macd_strategy import MACDStrategy
from strategies.bollinger_strategy import BollingerBandStrategy
from strategies.rsi_strategy import RSIStrategy
from strategies.kdj_strategy import KDJStrategy
from strategies.momentum import MomentumStrategy
from strategies.factor_strategy import FactorScoreStrategy
from strategies.event_strategy import VolumeBreakoutStrategy, GapStrategy, ConsecutivePatternStrategy
from strategies.stat_arb import PairsRelativeStrengthStrategy, MeanReversionStrategy
from strategies.capital_flow import CapitalFlowStrategy
from strategies.adaptive_strategy import AdaptiveStrategy
from strategies.market_regime import MarketRegimeDetector


STOCKS = [
    # 原始11只
    "000019", "603387", "603876", "002246",
    "002181", "000155", "600428", "000338",
    "600110", "000933", "603601",
    # 扩展测试: 大盘蓝筹
    "600519", "000858", "600036", "000333",
    "601318", "000001",
    # 扩展测试: 科技成长
    "002475", "300750", "002230", "300059",
    # 扩展测试: 中小盘
    "002594", "600438", "000725", "603501",
]

START_DATE = "20240101"
END_DATE = datetime.now().strftime("%Y%m%d")

regime_detector = MarketRegimeDetector()

STRATEGY_COMBOS = {
    "默认组合(MA+MACD+RSI+KDJ+布林带)": [
        MACrossStrategy(5, 20),
        MACDStrategy(12, 26, 9),
        RSIStrategy(14, 30, 70),
        KDJStrategy(9),
        BollingerBandStrategy(20, 2.0),
    ],
    "自适应智能策略": [
        AdaptiveStrategy(regime_detector=regime_detector),
    ],
    "趋势+动量组合": [
        MACrossStrategy(10, 30),
        TripleMAStrategy(5, 10, 20),
        MomentumStrategy(20),
        MACDStrategy(12, 26, 9),
    ],
    "均值回归+事件驱动": [
        MeanReversionStrategy(lookback=20, z_buy=-2.0, z_sell=2.0),
        VolumeBreakoutStrategy(volume_mult=2.0),
        GapStrategy(gap_threshold=0.02),
        ConsecutivePatternStrategy(consecutive_n=3),
    ],
}


def run_single_backtest(stock_data, combo_name, strategies):
    """运行单次回测"""
    market_timing = MarketTimingStrategy(20, 60, 120)
    bt = MultiStrategyBacktestV3(strategies, enable_risk=True, market_timing=market_timing)
    equity, summary = bt.run(stock_data, START_DATE, END_DATE)
    trades_df = bt.engine.get_trades_df()
    return equity, summary, trades_df, bt


def analyze_trades(trades_df, combo_name):
    """分析交易细节"""
    if trades_df.empty:
        return {"总交易": 0, "信息": "无交易记录"}

    result = {}
    result["总交易笔数"] = len(trades_df)

    pnl_values = []
    for _, row in trades_df.iterrows():
        pnl_str = str(row.get("收益率", "0%")).replace("%", "")
        try:
            pnl_values.append(float(pnl_str))
        except:
            pnl_values.append(0)

    trades_df["收益率_数值"] = pnl_values
    wins = trades_df[trades_df["收益率_数值"] > 0]
    losses = trades_df[trades_df["收益率_数值"] <= 0]

    result["盈利笔数"] = len(wins)
    result["亏损笔数"] = len(losses)
    result["胜率"] = f"{len(wins)/max(len(trades_df),1)*100:.1f}%"
    result["平均盈利"] = f"{wins['收益率_数值'].mean():.2f}%" if len(wins) > 0 else "N/A"
    result["平均亏损"] = f"{losses['收益率_数值'].mean():.2f}%" if len(losses) > 0 else "N/A"
    result["最大单笔盈利"] = f"{trades_df['收益率_数值'].max():.2f}%"
    result["最大单笔亏损"] = f"{trades_df['收益率_数值'].min():.2f}%"

    if "策略" in trades_df.columns:
        strategy_stats = trades_df.groupby("策略").agg(
            笔数=("收益率_数值", "count"),
            平均收益=("收益率_数值", "mean"),
            胜率=("收益率_数值", lambda x: (x > 0).sum() / len(x) * 100),
        ).round(2)
        result["策略分布"] = strategy_stats.to_dict("index")

    if "代码" in trades_df.columns:
        stock_stats = trades_df.groupby("代码").agg(
            笔数=("收益率_数值", "count"),
            平均收益=("收益率_数值", "mean"),
            胜率=("收益率_数值", lambda x: (x > 0).sum() / len(x) * 100),
            总收益=("收益率_数值", "sum"),
        ).round(2)
        result["个股分布"] = stock_stats.to_dict("index")

    if "持仓天数" in trades_df.columns:
        result["平均持仓天数"] = round(trades_df["持仓天数"].mean(), 1)
        result["中位持仓天数"] = round(trades_df["持仓天数"].median(), 1)

    return result


def main():
    print("=" * 80)
    print(f"  批量回测分析: {len(STOCKS)}只股票")
    print(f"  回测区间: {START_DATE} ~ {END_DATE}")
    print("=" * 80)

    # 获取数据
    print("\n[1/3] 获取股票数据...")
    stock_data = {}
    for i, code in enumerate(STOCKS):
        print(f"  ({i+1}/{len(STOCKS)}) 获取 {code}...", end=" ")
        if i > 0:
            time.sleep(0.3)
        try:
            df = get_stock_daily(code, START_DATE, END_DATE)
            if not df.empty and len(df) >= 60:
                stock_data[code] = df
                print(f"OK ({len(df)}条)")
            else:
                print(f"数据不足 ({len(df)}条)")
        except Exception as e:
            print(f"失败: {e}")

    if not stock_data:
        print("\n所有股票数据获取失败!")
        return

    print(f"\n成功获取 {len(stock_data)}/{len(STOCKS)} 只股票数据")

    # 运行回测
    print("\n[2/3] 运行多策略组合回测...")
    all_results = {}

    for combo_name, strategies in STRATEGY_COMBOS.items():
        print(f"\n{'='*60}")
        print(f"  策略组合: {combo_name}")
        print(f"{'='*60}")

        try:
            strategy_instances = []
            for s in strategies:
                factory_map = {
                    "MA_5_20": lambda: MACrossStrategy(5, 20),
                    "MA_10_30": lambda: MACrossStrategy(10, 30),
                    "三均线_5_10_20": lambda: TripleMAStrategy(5, 10, 20),
                    "MACD_12_26_9": lambda: MACDStrategy(12, 26, 9),
                    "布林带_20_2.0": lambda: BollingerBandStrategy(20, 2.0),
                    "RSI_14": lambda: RSIStrategy(14, 30, 70),
                    "KDJ_9": lambda: KDJStrategy(9),
                    "动量突破_20": lambda: MomentumStrategy(20),
                    "放量突破": lambda: VolumeBreakoutStrategy(volume_mult=2.0),
                    "跳空缺口": lambda: GapStrategy(gap_threshold=0.02),
                    "连阳连阴": lambda: ConsecutivePatternStrategy(consecutive_n=3),
                    "均值回归_20": lambda: MeanReversionStrategy(lookback=20, z_buy=-2.0, z_sell=2.0),
                    "自适应智能策略": lambda: AdaptiveStrategy(regime_detector=regime_detector),
                }
                strategy_instances.append(s)

            equity, summary, trades_df, bt = run_single_backtest(
                stock_data, combo_name, strategies
            )

            trade_analysis = analyze_trades(trades_df, combo_name)
            all_results[combo_name] = {
                "summary": summary,
                "trade_analysis": trade_analysis,
                "trades_df": trades_df,
            }

            print(f"\n  --- 回测摘要 ---")
            key_metrics = [
                "初始资金", "最终权益", "总收益率", "年化收益率",
                "夏普比率", "Calmar比率", "最大回撤", "波动率",
                "总交易次数", "胜率", "盈亏比", "平均持仓天数",
                "止损触发", "风控阻止交易", "熔断触发次数",
            ]
            for k in key_metrics:
                if k in summary:
                    print(f"    {k}: {summary[k]}")

            print(f"\n  --- 交易分析 ---")
            for k, v in trade_analysis.items():
                if k not in ["策略分布", "个股分布"]:
                    print(f"    {k}: {v}")

            if "策略分布" in trade_analysis:
                print(f"\n  --- 各策略表现 ---")
                for s_name, s_stats in trade_analysis["策略分布"].items():
                    print(f"    {s_name}: 笔数={s_stats.get('笔数',0)}, "
                          f"平均收益={s_stats.get('平均收益',0):.2f}%, "
                          f"胜率={s_stats.get('胜率',0):.1f}%")

            if "个股分布" in trade_analysis:
                print(f"\n  --- 各股票表现 ---")
                for s_code, s_stats in trade_analysis["个股分布"].items():
                    print(f"    {s_code}: 笔数={s_stats.get('笔数',0)}, "
                          f"平均收益={s_stats.get('平均收益',0):.2f}%, "
                          f"胜率={s_stats.get('胜率',0):.1f}%, "
                          f"总收益={s_stats.get('总收益',0):.2f}%")

        except Exception as e:
            import traceback
            print(f"  回测失败: {e}")
            traceback.print_exc()

    # 综合分析
    print("\n" + "=" * 80)
    print("  [3/3] 综合对比分析")
    print("=" * 80)

    print(f"\n{'策略组合':<30} {'总收益率':>10} {'年化收益':>10} {'夏普比率':>10} {'最大回撤':>10} {'胜率':>8} {'交易次数':>8}")
    print("-" * 96)

    for name, res in all_results.items():
        s = res["summary"]
        print(f"{name:<28} {s.get('总收益率','N/A'):>10} {s.get('年化收益率','N/A'):>10} "
              f"{s.get('夏普比率','N/A'):>10} {s.get('最大回撤','N/A'):>10} "
              f"{s.get('胜率','N/A'):>8} {s.get('总交易次数','N/A'):>8}")

    # 输出详细交易记录到文件
    output_file = os.path.join(os.path.dirname(__file__), "backtest_analysis_result_v3_extended.json")
    serializable = {}
    for name, res in all_results.items():
        s_result = {
            "summary": {k: str(v) for k, v in res["summary"].items()},
            "trade_analysis": {},
        }
        for k, v in res["trade_analysis"].items():
            if isinstance(v, dict):
                s_result["trade_analysis"][k] = {
                    sk: {kk: str(vv) for kk, vv in sv.items()} if isinstance(sv, dict) else str(sv)
                    for sk, sv in v.items()
                }
            else:
                s_result["trade_analysis"][k] = str(v)
        serializable[name] = s_result

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(serializable, f, ensure_ascii=False, indent=2)

    print(f"\n详细结果已保存到: {output_file}")
    print("\n回测完成！")


if __name__ == "__main__":
    main()
