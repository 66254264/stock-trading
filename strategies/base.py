"""
策略基类 - 所有策略必须继承此基类
"""

import pandas as pd
import numpy as np
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Signal:
    """交易信号"""
    code: str           # 股票代码
    date: pd.Timestamp  # 信号日期
    direction: int      # 1=买入, -1=卖出, 0=持有
    weight: float = 1.0 # 仓位权重 0~1
    confidence: float = 0.5  # 信号置信度 0~1，由策略根据指标强度设置
    reason: str = ""    # 信号原因
    strategy_type: str = "trend"  # "trend" 或 "revert"，用于分层决策


class SignalFilter:
    """
    多维度信号过滤器
    在信号聚合阶段对买入信号进行质量评估，过滤假信号
    """

    def __init__(self, trend_ma: int = 60, vol_ma: int = 20,
                 vol_threshold: float = 0.50, vol_lookback: int = 10):
        self.trend_ma = trend_ma
        self.vol_ma = vol_ma
        self.vol_threshold = vol_threshold
        self.vol_lookback = vol_lookback

    def score_buy_signal(self, code: str, df: pd.DataFrame,
                         date: pd.Timestamp, num_buy_strategies: int = 1) -> float:
        """
        对买入信号打分，返回 0~2 的乘数
        > 1 表示加强信号，< 1 表示削弱信号，0 表示过滤掉
        """
        mask = df["date"] == date
        if not mask.any():
            return 0.5
        pos = df.index.get_loc(df[mask].index[0])
        if not isinstance(pos, int):
            pos = int(pos)

        score = 1.0

        # 1. 趋势一致性：多周期均线确认
        if pos >= self.trend_ma:
            ma60 = df["close"].iloc[pos - self.trend_ma: pos + 1].mean()
            ma20 = df["close"].iloc[max(0, pos - 20): pos + 1].mean()
            close = df.iloc[pos]["close"]
            if close > ma60 and close > ma20:
                score *= 1.4
            elif close > ma60:
                score *= 1.15
            elif close < ma60 * 0.95:
                score *= 0.3
            elif close < ma60:
                score *= 0.5

        # 2. 成交量确认：当日成交量 vs 20日均量
        if pos >= self.vol_ma and "volume" in df.columns:
            avg_vol = df["volume"].iloc[pos - self.vol_ma: pos].mean()
            curr_vol = df.iloc[pos].get("volume", 0)
            if avg_vol > 0 and curr_vol > 0:
                vol_ratio = curr_vol / avg_vol
                if vol_ratio >= 2.0:
                    score *= 1.4
                elif vol_ratio >= 1.2:
                    score *= 1.15
                elif vol_ratio >= 0.7:
                    score *= 0.9
                else:
                    score *= 0.5

        # 3. 波动率过滤：近期波动率过高时削弱信号
        if pos >= self.vol_lookback:
            recent_ret = df["close"].iloc[pos - self.vol_lookback: pos + 1].pct_change().dropna()
            if len(recent_ret) > 2:
                ann_vol = float(recent_ret.std() * np.sqrt(250))
                if ann_vol > self.vol_threshold:
                    score *= max(0.2, 1.0 - (ann_vol - self.vol_threshold) * 2.5)

        # 4. 多策略共振加成（要求更高共振才加成）
        if num_buy_strategies >= 3:
            score *= 1.6
        elif num_buy_strategies >= 2:
            score *= 1.15

        # 5. 近期走势强弱判断：近5日涨幅
        if pos >= 6:
            ret5 = df["close"].iloc[pos] / df["close"].iloc[pos - 5] - 1
            if ret5 > 0.08:
                score *= 0.7
            elif ret5 < -0.08:
                score *= 0.6

        return np.clip(score, 0.0, 2.0)

    def score_sell_signal(self, code: str, df: pd.DataFrame,
                          date: pd.Timestamp) -> float:
        """卖出信号不过滤，但严重超卖时降低卖出紧迫度"""
        return 1.0


@dataclass
class StrategyMetrics:
    """策略绩效指标"""
    total_return: float = 0.0       # 总收益率
    annual_return: float = 0.0      # 年化收益率
    sharpe_ratio: float = 0.0       # 夏普比率
    max_drawdown: float = 0.0       # 最大回撤
    win_rate: float = 0.0           # 胜率
    profit_loss_ratio: float = 0.0  # 盈亏比
    trade_count: int = 0            # 交易次数
    avg_holding_days: float = 0.0   # 平均持仓天数
    volatility: float = 0.0         # 波动率

    @property
    def score(self) -> float:
        """综合评分（用于策略选择器）"""
        if self.trade_count == 0:
            return 0.5

        sharpe_part = max(0, self.sharpe_ratio) * 30
        return_part = max(0, self.annual_return) * 20
        drawdown_penalty = self.max_drawdown * 40
        winrate_part = self.win_rate * 20

        low_winrate_penalty = max(0, 0.35 - self.win_rate) * 60 if self.win_rate < 0.35 else 0

        plr_bonus = min(self.profit_loss_ratio, 3.0) * 5 if self.profit_loss_ratio > 1.0 else 0

        raw = sharpe_part + return_part - drawdown_penalty + winrate_part - low_winrate_penalty + plr_bonus

        return max(1.0, raw + 10)


class BaseStrategy(ABC):
    """策略基类"""

    def __init__(self, name: str = "BaseStrategy"):
        self.name = name
        self._signals: List[Signal] = []

    @abstractmethod
    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        """
        生成交易信号
        :param data: {code: DataFrame} 每只股票的历史数据
        :param date: 当前日期
        :return: 信号列表
        """
        pass

    def get_description(self) -> str:
        return self.name

    def calculate_metrics(self, equity_curve: pd.Series, trades: list = None,
                          risk_free_rate: float = 0.02) -> StrategyMetrics:
        """计算策略绩效指标"""
        if equity_curve.empty or len(equity_curve) < 2:
            return StrategyMetrics()

        # 日收益率
        daily_returns = equity_curve.pct_change().dropna()
        daily_returns = daily_returns.replace([np.inf, -np.inf], np.nan).dropna()
        if daily_returns.empty or daily_returns.std() == 0:
            return StrategyMetrics()

        # 总收益
        total_return = (equity_curve.iloc[-1] / equity_curve.iloc[0]) - 1

        # 年化收益（假设250个交易日）
        trading_days = len(daily_returns)
        years = trading_days / 250
        annual_return = (1 + total_return) ** (1 / max(years, 0.01)) - 1

        # 波动率
        volatility = daily_returns.std() * np.sqrt(250)

        # 夏普比率
        excess_return = annual_return - risk_free_rate
        sharpe_ratio = excess_return / max(volatility, 0.001)

        # 最大回撤
        cummax = equity_curve.cummax()
        drawdown = (equity_curve - cummax) / cummax
        max_drawdown = abs(drawdown.min())

        # 交易统计
        win_rate = 0.0
        profit_loss_ratio = 0.0
        trade_count = 0
        avg_holding_days = 0.0

        if trades:
            trade_count = len(trades)
            wins = [t for t in trades if t.get("pnl", 0) > 0]
            losses = [t for t in trades if t.get("pnl", 0) < 0]
            win_rate = len(wins) / max(trade_count, 1)
            avg_win = np.mean([t["pnl"] for t in wins]) if wins else 0
            avg_loss = abs(np.mean([t["pnl"] for t in losses])) if losses else 0.001
            profit_loss_ratio = avg_win / avg_loss
            if trades and "holding_days" in trades[0]:
                avg_holding_days = np.mean([t["holding_days"] for t in trades])

        return StrategyMetrics(
            total_return=total_return,
            annual_return=annual_return,
            sharpe_ratio=sharpe_ratio,
            max_drawdown=max_drawdown,
            win_rate=win_rate,
            profit_loss_ratio=profit_loss_ratio,
            trade_count=trade_count,
            avg_holding_days=avg_holding_days,
            volatility=volatility,
        )
