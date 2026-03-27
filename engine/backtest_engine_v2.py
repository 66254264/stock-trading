"""
回测引擎 v2 - 集成A股规则
涨跌停/停牌处理 + 动态滑点 + 严格T+1
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from strategies.base import BaseStrategy, Signal, StrategyMetrics
from selector.strategy_selector import StrategySelector
from engine.a_share_rules import AShareRules, SlippageModel
import config


@dataclass
class Position:
    """持仓"""
    code: str
    shares: int
    avg_cost: float
    buy_date: pd.Timestamp
    buy_price: float = 0.0
    current_price: float = 0.0
    strategy: str = ""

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
    """交易记录"""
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
    buy_slippage: float = 0.0
    sell_slippage: float = 0.0
    commission: float = 0.0
    stamp_tax: float = 0.0


class BacktestEngineV2:
    """回测引擎 v2 - A股规则完整版"""

    def __init__(self, initial_capital: float = None):
        cfg = config.BACKTEST
        self.initial_capital = initial_capital or cfg["initial_capital"]
        self.commission_rate = cfg["commission_rate"]
        self.stamp_tax_rate = cfg["stamp_tax_rate"]

        self.cash = self.initial_capital
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.equity_curve = []

        # 统计
        self.rejected_buys = 0   # 因涨跌停被拒绝的买入
        self.rejected_sells = 0  # 因跌停被拒绝的卖出
        self.stop_loss_count = 0

    def _calc_commission(self, amount: float) -> float:
        return max(amount * self.commission_rate, 5.0)

    def _calc_stamp_tax(self, amount: float) -> float:
        return amount * self.stamp_tax_rate

    @property
    def total_value(self) -> float:
        return self.cash + sum(p.market_value for p in self.positions.values())

    @property
    def position_ratio(self) -> float:
        if self.total_value == 0:
            return 0
        return sum(p.market_value for p in self.positions.values()) / self.total_value

    def buy(
        self, code: str, date: pd.Timestamp, row: pd.Series,
        prev_row: pd.Series = None, weight: float = 1.0,
        strategy_name: str = "",
    ) -> Tuple[bool, str]:
        """
        执行买入（含涨跌停检查和动态滑点）
        """
        # 检查是否可买
        can_buy, reason = AShareRules.can_buy(row, prev_row)
        if not can_buy:
            self.rejected_buys += 1
            return False, reason

        if code in self.positions:
            return False, "已持有"

        # 动态滑点
        slippage = SlippageModel.estimate_slippage(
            volume=row.get("volume", 100000),
            amount=row.get("amount", 1e8),
            turnover=row.get("turnover", 2.0),
            amplitude=row.get("amplitude", 3.0),
            is_buy=True,
        )

        exec_price = row["close"] * (1 + slippage)

        # 仓位计算
        max_pos = self.total_value * weight * config.RISK_CONTROL["max_single_position"]
        buy_amount = min(max_pos, self.cash * 0.95)
        if buy_amount < 1000:
            return False, "资金不足"

        shares = int(buy_amount / exec_price / 100) * 100
        if shares <= 0:
            return False, "计算股数为0"

        actual_amount = shares * exec_price
        commission = self._calc_commission(actual_amount)
        total_cost = actual_amount + commission
        if total_cost > self.cash:
            return False, "余额不足"

        self.cash -= total_cost
        self.positions[code] = Position(
            code=code, shares=shares, avg_cost=exec_price,
            buy_date=date, buy_price=exec_price,
            current_price=exec_price, strategy=strategy_name,
        )
        return True, "买入成功"

    def sell(
        self, code: str, date: pd.Timestamp, row: pd.Series,
        prev_row: pd.Series = None, strategy_name: str = "",
    ) -> Tuple[bool, str]:
        """执行卖出（含跌停检查和动态滑点）"""
        if code not in self.positions:
            return False, "未持有"

        pos = self.positions[code]

        # T+1检查
        can_sell, reason = AShareRules.can_sell(row, prev_row, pos.buy_date, date)
        if not can_sell:
            self.rejected_sells += 1
            return False, reason

        # 动态滑点（卖出滑点）
        slippage = SlippageModel.estimate_slippage(
            volume=row.get("volume", 100000),
            amount=row.get("amount", 1e8),
            turnover=row.get("turnover", 2.0),
            amplitude=row.get("amplitude", 3.0),
            is_buy=False,
        )

        exec_price = row["close"] * (1 - slippage)
        actual_amount = pos.shares * exec_price
        commission = self._calc_commission(actual_amount)
        stamp_tax = self._calc_stamp_tax(actual_amount)
        net_amount = actual_amount - commission - stamp_tax

        pnl = net_amount - pos.shares * pos.avg_cost
        holding_days = (date - pos.buy_date).days

        self.trades.append(Trade(
            code=code, buy_date=pos.buy_date, sell_date=date,
            buy_price=pos.avg_cost, sell_price=exec_price,
            shares=pos.shares, pnl=pnl,
            pnl_pct=pnl / (pos.shares * pos.avg_cost),
            holding_days=holding_days,
            strategy=strategy_name or pos.strategy,
            buy_slippage=0, sell_slippage=slippage,
            commission=commission, stamp_tax=stamp_tax,
        ))

        self.cash += net_amount
        del self.positions[code]
        return True, "卖出成功"

    def check_stop_loss(self, code: str, date: pd.Timestamp, row: pd.Series,
                         prev_row: pd.Series = None) -> bool:
        """止损检查"""
        if code not in self.positions:
            return False

        pos = self.positions[code]
        if pos.pnl_pct <= -config.RISK_CONTROL["stop_loss_rate"]:
            ok, reason = self.sell(code, date, row, prev_row, "止损")
            if ok:
                self.stop_loss_count += 1
                return True
        return False

    def update_prices(self, date: pd.Timestamp, prices: Dict[str, float]):
        for code, pos in self.positions.items():
            if code in prices:
                pos.current_price = prices[code]

    def record_daily(self, date: pd.Timestamp):
        self.equity_curve.append({
            "date": date,
            "total_value": self.total_value,
            "cash": self.cash,
            "position_ratio": self.position_ratio,
            "position_count": len(self.positions),
        })

    def get_equity_series(self) -> pd.Series:
        if not self.equity_curve:
            return pd.Series()
        df = pd.DataFrame(self.equity_curve)
        return pd.Series(df["total_value"].values, index=df["date"])

    def get_trades_df(self) -> pd.DataFrame:
        if not self.trades:
            return pd.DataFrame()
        return pd.DataFrame([{
            "代码": t.code,
            "买入日期": t.buy_date.strftime("%Y-%m-%d"),
            "卖出日期": t.sell_date.strftime("%Y-%m-%d"),
            "买入价": round(t.buy_price, 3),
            "卖出价": round(t.sell_price, 3),
            "股数": t.shares,
            "盈亏": round(t.pnl, 2),
            "收益率": f"{t.pnl_pct * 100:.2f}%",
            "持仓天数": t.holding_days,
            "策略": t.strategy,
            "滑点": f"{t.sell_slippage*100:.3f}%",
            "佣金": round(t.commission, 2),
            "印花税": round(t.stamp_tax, 2),
        } for t in self.trades])

    def get_summary(self) -> dict:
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

        # 盈亏比
        avg_win = np.mean([t.pnl for t in wins]) if wins else 0
        avg_loss = abs(np.mean([t.pnl for t in losses])) if losses else 0.001
        pl_ratio = avg_win / avg_loss

        # Calmar比率
        calmar = annual_ret / max(max_dd, 0.001)

        return {
            "初始资金": f"¥{self.initial_capital:,.0f}",
            "最终权益": f"¥{equity.iloc[-1]:,.0f}",
            "总收益率": f"{total_return * 100:.2f}%",
            "年化收益率": f"{annual_ret * 100:.2f}%",
            "夏普比率": round(sharpe, 3),
            "Calmar比率": round(calmar, 3),
            "最大回撤": f"{max_dd * 100:.2f}%",
            "波动率": f"{vol * 100:.2f}%",
            "总交易次数": total_trades,
            "胜率": f"{win_rate * 100:.1f}%",
            "盈亏比": round(pl_ratio, 2),
            "盈利笔数": len(wins),
            "亏损笔数": len(losses),
            "平均持仓天数": round(np.mean([t.holding_days for t in self.trades]), 1) if self.trades else 0,
            "交易天数": days,
            "涨跌停拒绝买入": self.rejected_buys,
            "跌停拒绝卖出": self.rejected_sells,
            "止损触发次数": self.stop_loss_count,
            "总佣金": round(sum(t.commission for t in self.trades), 2),
            "总印花税": round(sum(t.stamp_tax for t in self.trades), 2),
            "总滑点成本": round(sum(
                t.shares * t.buy_price * 0.001 + t.shares * t.sell_price * t.sell_slippage
                for t in self.trades
            ), 2),
        }


class MultiStrategyBacktestV2:
    """多策略组合回测 v2 - 集成A股规则"""

    def __init__(self, strategies: List[BaseStrategy]):
        self.strategies = strategies
        self.selector = StrategySelector(**config.SELECTOR)
        self.engine = BacktestEngineV2()

        self.strategy_engines: Dict[str, BacktestEngineV2] = {
            s.name: BacktestEngineV2() for s in strategies
        }
        self.strategy_equity: Dict[str, pd.Series] = {}
        self.current_weights: Dict[str, float] = {}
        self.weight_log: List[dict] = []

    def run(
        self,
        stock_data: Dict[str, pd.DataFrame],
        start_date: str = None,
        end_date: str = None,
    ) -> Tuple[pd.Series, dict]:

        # 为每只股票添加涨跌停标记
        enriched_data = {}
        for code, df in stock_data.items():
            enriched_data[code] = AShareRules.add_rule_flags(df)

        # 获取所有日期
        all_dates = set()
        for df in enriched_data.values():
            all_dates.update(df["date"].unique())
        dates = sorted(all_dates)

        if start_date:
            dates = [d for d in dates if d >= pd.Timestamp(start_date)]
        if end_date:
            dates = [d for d in dates if d <= pd.Timestamp(end_date)]

        warmup = 60
        trading_dates = dates[warmup:]

        print(f"回测: {trading_dates[0].strftime('%Y-%m-%d')} ~ {trading_dates[-1].strftime('%Y-%m-%d')}")
        print(f"交易日: {len(trading_dates)} | 策略: {len(self.strategies)} | 股票: {len(enriched_data)}")

        for i, date in enumerate(trading_dates):
            # 当日数据行
            date_rows = {}
            date_prices = {}
            for code, df in enriched_data.items():
                row = df[df["date"] == date]
                if not row.empty:
                    date_rows[code] = row.iloc[0]
                    date_prices[code] = float(row.iloc[0]["close"])

            # 前一日数据（用于涨跌停判断）
            prev_rows = {}
            for code, df in enriched_data.items():
                prev = df[df["date"] < date]
                if not prev.empty:
                    prev_rows[code] = prev.iloc[-1]

            self.engine.update_prices(date, date_prices)
            for se in self.strategy_engines.values():
                se.update_prices(date, date_prices)

            # 获取可用数据
            available_data = {}
            for code, df in enriched_data.items():
                avail = df[df["date"] <= date]
                if len(avail) >= 60:
                    available_data[code] = avail

            # 各策略生成信号
            all_signals: Dict[str, List[Signal]] = {}
            for s in self.strategies:
                signals = s.generate_signals(available_data, date)
                all_signals[s.name] = signals

                se = self.strategy_engines[s.name]
                for sig in signals:
                    row = date_rows.get(sig.code)
                    prev = prev_rows.get(sig.code)
                    if row is None:
                        continue
                    if sig.direction == 1:
                        se.buy(sig.code, date, row, prev, sig.weight, s.name)
                    elif sig.direction == -1:
                        se.sell(sig.code, date, row, prev, s.name)
                se.record_daily(date)

            # 策略选择器再平衡
            if self.selector.should_rebalance(i):
                for name, se in self.strategy_engines.items():
                    self.strategy_equity[name] = se.get_equity_series()

                metrics = self.selector.evaluate_strategies(
                    self.strategies, self.strategy_equity)
                self.current_weights = self.selector.calculate_weights(
                    metrics, self.current_weights)

                self.weight_log.append({
                    "date": date, "day": i,
                    "weights": self.current_weights.copy(),
                })

            # 按权重执行组合信号
            for s in self.strategies:
                weight = self.current_weights.get(s.name, 0)
                if weight < 0.01:
                    continue

                for sig in all_signals[s.name]:
                    row = date_rows.get(sig.code)
                    prev = prev_rows.get(sig.code)
                    if row is None:
                        continue

                    if sig.direction == 1:
                        self.engine.buy(sig.code, date, row, prev,
                                       weight * sig.weight, s.name)
                    elif sig.direction == -1:
                        self.engine.sell(sig.code, date, row, prev, s.name)

            # 止损
            for code in list(self.engine.positions.keys()):
                row = date_rows.get(code)
                prev = prev_rows.get(code)
                if row is not None:
                    self.engine.check_stop_loss(code, date, row, prev)

            self.engine.record_daily(date)

        summary = self.engine.get_summary()
        summary["策略权重"] = self.current_weights
        return self.engine.get_equity_series(), summary
