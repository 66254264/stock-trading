"""
策略4: RSI超买超卖策略
RSI超卖买入、超买卖出
"""

import pandas as pd
import numpy as np
from typing import Dict, List
from .base import BaseStrategy, Signal


class RSIStrategy(BaseStrategy):
    """RSI超买超卖策略"""

    def __init__(self, period: int = 14, oversold: int = 30, overbought: int = 70):
        super().__init__(name=f"RSI_{period}")
        self.period = period
        self.oversold = oversold
        self.overbought = overbought

    def _calc_rsi(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0.0)
        loss = (-delta).where(delta < 0, 0.0)
        avg_gain = gain.ewm(alpha=1.0 / self.period, min_periods=self.period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1.0 / self.period, min_periods=self.period, adjust=False).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        df["rsi"] = 100 - (100 / (1 + rs))
        return df

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            df = self._calc_rsi(df)
            mask = df["date"] == date
            if not mask.any():
                continue
            pos = df.index.get_loc(df[mask].index[0])
            if not isinstance(pos, int):
                pos = int(pos)
            if pos < self.period:
                continue

            curr = df.iloc[pos]
            prev = df.iloc[pos - 1]

            if pd.isna(curr["rsi"]) or pd.isna(prev["rsi"]):
                continue

            if prev["rsi"] < self.oversold and curr["rsi"] >= self.oversold:
                depth = (self.oversold - prev["rsi"]) / self.oversold
                conf = min(1.0, 0.4 + depth * 2)
                signals.append(Signal(code=code, date=date, direction=1,
                                      confidence=conf,
                                      reason=f"RSI超卖回升({curr['rsi']:.1f})",
                                      strategy_type="revert"))

            elif prev["rsi"] > self.overbought and curr["rsi"] <= self.overbought:
                height = (prev["rsi"] - self.overbought) / (100 - self.overbought)
                conf = min(1.0, 0.4 + height * 2)
                signals.append(Signal(code=code, date=date, direction=-1,
                                      confidence=conf,
                                      reason=f"RSI超买回落({curr['rsi']:.1f})",
                                      strategy_type="revert"))

        return signals
