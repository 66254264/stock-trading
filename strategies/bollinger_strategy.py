"""
策略3: 布林带策略
下轨突破买入、上轨突破卖出（均值回归）
"""

import pandas as pd
import numpy as np
from typing import Dict, List
from .base import BaseStrategy, Signal


class BollingerBandStrategy(BaseStrategy):
    """布林带均值回归策略"""

    def __init__(self, period: int = 20, std_multiplier: float = 2.0):
        super().__init__(name=f"布林带_{period}_{std_multiplier}")
        self.period = period
        self.std_mult = std_multiplier
        self._indicator_cache: Dict[str, pd.DataFrame] = {}

    def _calc_bb(self, code: str, df: pd.DataFrame) -> pd.DataFrame:
        cached = self._indicator_cache.get(code)
        if cached is not None and len(cached) == len(df) and "bb_mid" in cached.columns:
            return cached
        df = df.copy()
        df["bb_mid"] = df["close"].rolling(self.period).mean()
        df["bb_std"] = df["close"].rolling(self.period).std()
        df["bb_upper"] = df["bb_mid"] + self.std_mult * df["bb_std"]
        df["bb_lower"] = df["bb_mid"] - self.std_mult * df["bb_std"]
        df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_mid"]
        self._indicator_cache[code] = df
        return df

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            df = self._calc_bb(code, df)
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

            if pd.isna(curr["bb_lower"]) or pd.isna(curr["bb_upper"]):
                continue

            if (prev["close"] <= prev["bb_lower"]) and (curr["close"] > curr["bb_lower"]):
                bb_std = curr.get("bb_std", 1)
                deviation = (curr["bb_mid"] - curr["close"]) / bb_std if bb_std > 0 else 0
                conf = min(1.0, 0.4 + abs(deviation) * 0.3)
                signals.append(Signal(code=code, date=date, direction=1,
                                      confidence=max(0.3, conf),
                                      reason="布林带下轨突破回归",
                                      strategy_type="revert"))

            elif (prev["close"] >= prev["bb_upper"]) and (curr["close"] < curr["bb_upper"]):
                bb_std = curr.get("bb_std", 1)
                deviation = (curr["close"] - curr["bb_mid"]) / bb_std if bb_std > 0 else 0
                conf = min(1.0, 0.4 + abs(deviation) * 0.3)
                signals.append(Signal(code=code, date=date, direction=-1,
                                      confidence=max(0.3, conf),
                                      reason="布林带上轨突破回归",
                                      strategy_type="revert"))

            elif prev["close"] > prev["bb_mid"] and curr["close"] <= curr["bb_mid"]:
                if curr["close"] > curr["bb_lower"]:
                    signals.append(Signal(code=code, date=date, direction=1,
                                          weight=0.5, confidence=0.35,
                                          reason="回踩中轨", strategy_type="revert"))

        return signals
