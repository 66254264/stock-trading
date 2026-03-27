"""
策略5: KDJ随机指标策略
J值超卖买入、超买卖出
"""

import pandas as pd
import numpy as np
from typing import Dict, List
from .base import BaseStrategy, Signal


class KDJStrategy(BaseStrategy):
    """KDJ策略"""

    def __init__(self, n: int = 9, m1: int = 3, m2: int = 3):
        super().__init__(name=f"KDJ_{n}")
        self.n = n
        self.m1 = m1
        self.m2 = m2

    def _calc_kdj(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        low_n = df["low"].rolling(self.n).min()
        high_n = df["high"].rolling(self.n).max()
        rsv = (df["close"] - low_n) / (high_n - low_n).replace(0, np.nan) * 100

        # 用EMA方式计算K、D
        df["k"] = rsv.ewm(com=self.m1 - 1, adjust=False).mean()
        df["d"] = df["k"].ewm(com=self.m2 - 1, adjust=False).mean()
        df["j"] = 3 * df["k"] - 2 * df["d"]
        return df

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            df = self._calc_kdj(df)
            mask = df["date"] == date
            if not mask.any():
                continue
            pos = df.index.get_loc(df[mask].index[0])
            if not isinstance(pos, int):
                pos = int(pos)
            if pos < self.n:
                continue

            curr = df.iloc[pos]
            prev = df.iloc[pos - 1]

            if pd.isna(curr["j"]) or pd.isna(prev["j"]):
                continue
            if pd.isna(curr["k"]) or pd.isna(curr["d"]):
                continue

            if prev["j"] < 20 and curr["j"] >= 20:
                depth = (20 - prev["j"]) / 20
                conf = min(1.0, 0.4 + depth)
                signals.append(Signal(code=code, date=date, direction=1,
                                      confidence=max(0.3, conf),
                                      reason=f"KDJ超卖回升(J={curr['j']:.1f})",
                                      strategy_type="revert"))

            elif prev["j"] > 80 and curr["j"] <= 80:
                height = (prev["j"] - 80) / 20
                conf = min(1.0, 0.4 + height)
                signals.append(Signal(code=code, date=date, direction=-1,
                                      confidence=max(0.3, conf),
                                      reason=f"KDJ超买回落(J={curr['j']:.1f})",
                                      strategy_type="revert"))

            elif (prev["k"] <= prev["d"] and curr["k"] > curr["d"] and
                  curr["k"] < 50):
                conf = 0.4 + (50 - curr["k"]) / 100
                signals.append(Signal(code=code, date=date, direction=1,
                                      confidence=max(0.3, min(1.0, conf)),
                                      reason=f"KDJ低位金叉",
                                      strategy_type="revert"))

        return signals
