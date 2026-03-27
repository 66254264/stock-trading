"""
回测引擎 - 模拟交易执行
支持A股T+1规则、佣金、印花税、滑点
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from strategies.base import BaseStrategy, Signal, StrategyMetrics
from selector.strategy_selector import StrategySelector
import config


@dataclass
class Position:
    """持仓"""
    code: str
    shares: int           # 持有股数
    avg_cost: float       # 均价
    buy_date: pd.Timestamp  # 买入日期
    current_price: float = 0.0

    @property
    def market_value(self) -> float:
        return self.shares * self.current_price

    @property
    def pnl(self) -> float:
        return self.shares * (self.current_price - self.avg_cost)

    @property
    def pnl_pct(self) -> float:
        if self.avg_cost == 0:
            return 0
        return (self.current_price - self.avg_cost) / self.avg_cost


@dataclass
class Trade:
    """一笔交易记录"""
    code: str
    buy_date: pd.Timestamp
    sell_date: pd.Timestamp
    buy_price: float
    sell_price: float
    shares: int
    pnl: float
    pnl_pct: float
    holding_days: int
    strategy: str


class BacktestEngine:
    """回测引擎"""

    def __init__(self, initial_capital: float = None):
        cfg = config.BACKTEST
        self.initial_capital = initial_capital or cfg["initial_capital"]
        self.commission_rate = cfg["commission_rate"]
        self.stamp_tax_rate = cfg["stamp_tax_rate"]
        self.slippage_rate = cfg["slippage_rate"]

        # 状态
        self.cash = self.initial_capital
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.equity_curve = []
        self.daily_log = []

    def _calc_commission(self, amount: float) -> float:
        """计算佣金（最低5元）"""
        comm = amount * self.commission_rate
        return max(comm, 5.0)

    def _calc_stamp_tax(self, amount: float) -> float:
        """计算印花税（仅卖出收取）"""
        return amount * self.stamp_tax_rate

    def _apply_slippage(self, price: float, direction: int) -> float:
        """应用滑点"""
        return price * (1 + self.slippage_rate * direction)

    @property
    def total_value(self) -> float:
        """总资产"""
        pos_value = sum(p.market_value for p in self.positions.values())
        return self.cash + pos_value

    @property
    def position_ratio(self) -> float:
        """仓位比例"""
        if self.total_value == 0:
            return 0
        return sum(p.market_value for p in self.positions.values()) / self.total_value

    def buy(self, code: str, date: pd.Timestamp, price: float,
            weight: float = 1.0, strategy_name: str = "") -> bool:
        """
        执行买入
        A股T+1: 买入当天不能卖出
        """
        if code in self.positions:
            return False  # 已持有，不重复买入

        # 计算可买金额
        max_position = self.total_value * weight * config.RISK_CONTROL["max_single_position"]
        buy_amount = min(max_position, self.cash * 0.95)  # 留5%现金

        if buy_amount < 1000:  # 最少1000元
            return False

        # 计算股数（100股为一手）
        exec_price = self._apply_slippage(price, direction=1)
        shares = int(buy_amount / exec_price / 100) * 100
        if shares <= 0:
            return False

        actual_amount = shares * exec_price
        commission = self._calc_commission(actual_amount)
        total_cost = actual_amount + commission

        if total_cost > self.cash:
            return False

        # 执行买入
        self.cash -= total_cost
        self.positions[code] = Position(
            code=code,
            shares=shares,
            avg_cost=exec_price,
            buy_date=date,
            current_price=exec_price,
        )
        return True

    def sell(self, code: str, date: pd.Timestamp, price: float,
             strategy_name: str = "") -> bool:
        """执行卖出"""
        if code not in self.positions:
            return False

        pos = self.positions[code]

        # T+1检查：当天买入的不能卖
        if pos.buy_date == date:
            return False

        exec_price = self._apply_slippage(price, direction=-1)
        actual_amount = pos.shares * exec_price
        commission = self._calc_commission(actual_amount)
        stamp_tax = self._calc_stamp_tax(actual_amount)
        net_amount = actual_amount - commission - stamp_tax

        # 记录交易
        pnl = net_amount - pos.shares * pos.avg_cost
        holding_days = (date - pos.buy_date).days

        self.trades.append(Trade(
            code=code,
            buy_date=pos.buy_date,
            sell_date=date,
            buy_price=pos.avg_cost,
            sell_price=exec_price,
            shares=pos.shares,
            pnl=pnl,
            pnl_pct=pnl / (pos.shares * pos.avg_cost),
            holding_days=holding_days,
            strategy=strategy_name,
        ))

        # 更新资金
        self.cash += net_amount
        del self.positions[code]
        return True

    def update_prices(self, date: pd.Timestamp, prices: Dict[str, float]):
        """更新持仓价格"""
        for code, pos in self.positions.items():
            if code in prices:
                pos.current_price = prices[code]

    def record_daily(self, date: pd.Timestamp):
        """记录每日状态"""
        self.equity_curve.append({
            "date": date,
            "total_value": self.total_value,
            "cash": self.cash,
            "position_ratio": self.position_ratio,
            "position_count": len(self.positions),
        })

    def get_equity_series(self) -> pd.Series:
        """获取权益曲线"""
        if not self.equity_curve:
            return pd.Series()
        df = pd.DataFrame(self.equity_curve)
        return pd.Series(df["total_value"].values, index=df["date"])

    def get_trades_df(self) -> pd.DataFrame:
        """获取交易记录"""
        if not self.trades:
            return pd.DataFrame()
        return pd.DataFrame([{
            "代码": t.code,
            "买入日期": t.buy_date.strftime("%Y-%m-%d") if hasattr(t.buy_date, 'strftime') else str(t.buy_date),
            "卖出日期": t.sell_date.strftime("%Y-%m-%d") if hasattr(t.sell_date, 'strftime') else str(t.sell_date),
            "买入价": round(t.buy_price, 3),
            "卖出价": round(t.sell_price, 3),
            "股数": t.shares,
            "盈亏": round(t.pnl, 2),
            "收益率": f"{t.pnl_pct * 100:.2f}%",
            "持仓天数": t.holding_days,
            "策略": t.strategy,
        } for t in self.trades])

    def get_summary(self) -> dict:
        """获取回测摘要"""
        equity = self.get_equity_series()
        if equity.empty:
            return {"error": "无数据"}

        total_return = (equity.iloc[-1] / equity.iloc[0]) - 1
        days = len(equity)
        years = days / 250

        daily_ret = equity.pct_change().dropna()
        annual_ret = (1 + total_return) ** (1 / max(years, 0.01)) - 1
        vol = daily_ret.std() * np.sqrt(250) if not daily_ret.empty else 0
        sharpe = (annual_ret - 0.02) / max(vol, 0.001)

        cummax = equity.cummax()
        dd = (equity - cummax) / cummax
        max_dd = abs(dd.min())

        wins = [t for t in self.trades if t.pnl > 0]
        losses = [t for t in self.trades if t.pnl <= 0]
        total_trades = len(self.trades)
        win_rate = len(wins) / max(total_trades, 1)

        return {
            "初始资金": f"¥{self.initial_capital:,.0f}",
            "最终权益": f"¥{equity.iloc[-1]:,.0f}",
            "总收益率": f"{total_return * 100:.2f}%",
            "年化收益率": f"{annual_ret * 100:.2f}%",
            "夏普比率": round(sharpe, 3),
            "最大回撤": f"{max_dd * 100:.2f}%",
            "波动率": f"{vol * 100:.2f}%",
            "总交易次数": total_trades,
            "胜率": f"{win_rate * 100:.1f}%",
            "盈利笔数": len(wins),
            "亏损笔数": len(losses),
            "平均持仓天数": round(np.mean([t.holding_days for t in self.trades]), 1) if self.trades else 0,
            "交易天数": days,
        }


class MultiStrategyBacktest:
    """
    多策略组合回测
    使用StrategySelector动态分配各策略权重
    """

    def __init__(self, strategies: List[BaseStrategy]):
        self.strategies = strategies
        self.selector = StrategySelector(**config.SELECTOR)
        self.engine = BacktestEngine()

        # 每个策略独立的虚拟引擎（用于评估单策略表现）
        self.strategy_engines: Dict[str, BacktestEngine] = {
            s.name: BacktestEngine() for s in strategies
        }
        self.strategy_equity: Dict[str, pd.Series] = {}

        # 组合权重
        self.current_weights: Dict[str, float] = {}
        self.weight_log: List[dict] = []

    def run(
        self,
        stock_data: Dict[str, pd.DataFrame],
        start_date: str = None,
        end_date: str = None,
    ) -> Tuple[pd.Series, dict]:
        """
        运行多策略组合回测
        :param stock_data: {code: DataFrame}
        :return: (权益曲线, 综合报告)
        """
        # 获取所有日期
        all_dates = set()
        for df in stock_data.values():
            all_dates.update(df["date"].unique())
        dates = sorted(all_dates)

        if start_date:
            dates = [d for d in dates if d >= pd.Timestamp(start_date)]
        if end_date:
            dates = [d for d in dates if d <= pd.Timestamp(end_date)]

        if len(dates) < 60:
            return pd.Series(), {"error": "数据不足，至少需要60个交易日"}

        # 预热期（让指标计算出值）
        warmup = 60
        trading_dates = dates[warmup:]

        print(f"回测区间: {trading_dates[0].strftime('%Y-%m-%d')} ~ {trading_dates[-1].strftime('%Y-%m-%d')}")
        print(f"交易日数: {len(trading_dates)}")
        print(f"策略数量: {len(self.strategies)}")

        for i, date in enumerate(trading_dates):
            # 当日价格
            date_prices = {}
            for code, df in stock_data.items():
                row = df[df["date"] == date]
                if not row.empty:
                    date_prices[code] = float(row.iloc[0]["close"])

            # 更新持仓价格
            self.engine.update_prices(date, date_prices)
            for se in self.strategy_engines.values():
                se.update_prices(date, date_prices)

            # 获取可用数据（截止当日）
            available_data = {}
            for code, df in stock_data.items():
                avail = df[df["date"] <= date]
                if len(avail) >= 60:
                    available_data[code] = avail

            # 1. 各策略独立生成信号
            all_signals: Dict[str, List[Signal]] = {}
            for s in self.strategies:
                signals = s.generate_signals(available_data, date)
                all_signals[s.name] = signals

                # 更新策略独立引擎
                se = self.strategy_engines[s.name]
                for sig in signals:
                    price = date_prices.get(sig.code)
                    if price is None:
                        continue
                    if sig.direction == 1:
                        se.buy(sig.code, date, price, sig.weight, s.name)
                    elif sig.direction == -1:
                        se.sell(sig.code, date, price, s.name)
                se.record_daily(date)

            # 2. 策略选择器动态分配权重（定期再平衡）
            if self.selector.should_rebalance(i):
                # 更新策略独立权益曲线
                for name, se in self.strategy_engines.items():
                    self.strategy_equity[name] = se.get_equity_series()

                metrics = self.selector.evaluate_strategies(
                    self.strategies, self.strategy_equity
                )
                self.current_weights = self.selector.calculate_weights(
                    metrics, self.current_weights
                )

                # 生成报告
                report = self.selector.get_selection_report(
                    self.current_weights, metrics
                )
                self.weight_log.append({
                    "date": date,
                    "day": i,
                    "weights": self.current_weights.copy(),
                    "report": report,
                })

                if i % 50 == 0:
                    print(f"\n[{pd.Timestamp(date).strftime('%Y-%m-%d')}] 策略权重更新:")
                    for name, w in sorted(self.current_weights.items(), key=lambda x: -x[1]):
                        if w > 0.01:
                            m = metrics.get(name)
                            sharpe = f"夏普={m.sharpe_ratio:.2f}" if m else ""
                            print(f"  {name}: {w*100:.1f}% {sharpe}")

            # 3. 按权重组合信号执行
            for s in self.strategies:
                weight = self.current_weights.get(s.name, 0)
                if weight < 0.01:
                    continue

                for sig in all_signals[s.name]:
                    price = date_prices.get(sig.code)
                    if price is None:
                        continue

                    # 按策略权重缩放信号
                    effective_weight = sig.direction * weight * sig.weight

                    if sig.direction == 1:
                        self.engine.buy(sig.code, date, price,
                                       weight * sig.weight, s.name)
                    elif sig.direction == -1:
                        self.engine.sell(sig.code, date, price, s.name)

            # 4. 止损检查
            for code, pos in list(self.engine.positions.items()):
                if pos.pnl_pct < -config.RISK_CONTROL["stop_loss_rate"]:
                    price = date_prices.get(code)
                    if price:
                        self.engine.sell(code, date, price, "止损")

            self.engine.record_daily(date)

        # 生成最终报告
        summary = self.engine.get_summary()
        summary["策略权重"] = self.current_weights

        return self.engine.get_equity_series(), summary
