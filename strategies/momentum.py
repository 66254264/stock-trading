"""
策略6: 动量/趋势突破策略
价格突破N日新高买入，跌破N日新低卖出
"""

import pandas as pd
import numpy as np
from typing import Dict, List
from .base import BaseStrategy, Signal


class MomentumStrategy(BaseStrategy):
    """动量突破策略（唐奇安通道）"""

    def __init__(self, lookback: int = 20, exit_period: int = 10):
        super().__init__(name=f"动量突破_{lookback}日")
        self.lookback = lookback
        self.exit_period = exit_period

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            row_idx = df[df["date"] == date].index
            if row_idx.empty:
                continue
            idx = row_idx[0]
            if idx < max(self.lookback, self.exit_period):
                continue

            curr = df.loc[idx]
            prev = df.loc[idx - 1]

            # N日最高价（不含当日）
            prev_window = df.loc[idx - self.lookback: idx - 1]
            high_n = prev_window["high"].max()
            low_n = prev_window["low"].min()

            # N日出场最低价
            exit_window = df.loc[idx - self.exit_period: idx - 1]
            exit_low = exit_window["low"].min()

            if prev["close"] <= high_n and curr["close"] > high_n:
                breakout = (curr["close"] - high_n) / high_n
                atr_est = (high_n - low_n) / max(1, self.lookback)
                conf = min(1.0, 0.4 + breakout / max(atr_est / curr["close"], 0.001) * 0.1)
                signals.append(Signal(code=code, date=date, direction=1,
                                      confidence=max(0.3, conf),
                                      reason=f"突破{self.lookback}日新高",
                                      strategy_type="trend"))

            elif curr["close"] < exit_low:
                signals.append(Signal(code=code, date=date, direction=-1,
                                      confidence=0.6,
                                      reason=f"跌破{self.exit_period}日新低",
                                      strategy_type="trend"))

        return signals
