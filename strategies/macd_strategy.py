"""
策略2: MACD策略
MACD金叉/死叉 + 零轴上方/下方判断
"""

import pandas as pd
import numpy as np
from typing import Dict, List
from .base import BaseStrategy, Signal


class MACDStrategy(BaseStrategy):
    """MACD趋势策略"""

    def __init__(self, fast: int = 12, slow: int = 26, signal_period: int = 9):
        super().__init__(name=f"MACD_{fast}_{slow}_{signal_period}")
        self.fast = fast
        self.slow = slow
        self.signal_period = signal_period
        self._indicator_cache: Dict[str, pd.DataFrame] = {}

    def _calc_macd(self, code: str, df: pd.DataFrame) -> pd.DataFrame:
        cached = self._indicator_cache.get(code)
        if cached is not None and len(cached) == len(df) and "dif" in cached.columns:
            return cached
        df = df.copy()
        ema_fast = df["close"].ewm(span=self.fast, adjust=False).mean()
        ema_slow = df["close"].ewm(span=self.slow, adjust=False).mean()
        df["dif"] = ema_fast - ema_slow
        df["dea"] = df["dif"].ewm(span=self.signal_period, adjust=False).mean()
        df["macd"] = (df["dif"] - df["dea"]) * 2
        self._indicator_cache[code] = df
        return df

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            df = self._calc_macd(code, df)
            mask = df["date"] == date
            if not mask.any():
                continue
            pos = df.index.get_loc(df[mask].index[0])
            if not isinstance(pos, int):
                pos = int(pos)
            if pos < self.slow + self.signal_period:
                continue

            curr = df.iloc[pos]
            prev = df.iloc[pos - 1]

            if pd.isna(curr["dif"]) or pd.isna(curr["dea"]):
                continue
            if pd.isna(prev["dif"]) or pd.isna(prev["dea"]):
                continue

            if prev["dif"] <= prev["dea"] and curr["dif"] > curr["dea"]:
                weight = 1.0 if curr["dif"] > 0 else 0.6
                dif_gap = abs(curr["dif"] - curr["dea"])
                price = curr["close"] if curr["close"] > 0 else 1
                conf = min(1.0, (dif_gap / price) * 100)
                signals.append(Signal(code=code, date=date, direction=1,
                                      weight=weight, confidence=max(0.3, conf),
                                      reason="MACD金叉", strategy_type="trend"))

            elif prev["dif"] >= prev["dea"] and curr["dif"] < curr["dea"]:
                weight = 1.0 if curr["dif"] < 0 else 0.6
                dif_gap = abs(curr["dif"] - curr["dea"])
                price = curr["close"] if curr["close"] > 0 else 1
                conf = min(1.0, (dif_gap / price) * 100)
                signals.append(Signal(code=code, date=date, direction=-1,
                                      weight=weight, confidence=max(0.3, conf),
                                      reason="MACD死叉", strategy_type="trend"))

        return signals
