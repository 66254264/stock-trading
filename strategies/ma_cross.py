"""
策略1: 均线交叉策略
金叉买入、死叉卖出，支持多周期组合
"""

import pandas as pd
import numpy as np
from typing import Dict, List
from .base import BaseStrategy, Signal


class MACrossStrategy(BaseStrategy):
    """双均线交叉策略"""

    def __init__(self, fast_period: int = 5, slow_period: int = 20):
        super().__init__(name=f"MA{fast_period}_{slow_period}交叉")
        self.fast = fast_period
        self.slow = slow_period
        self._indicator_cache: Dict[str, pd.DataFrame] = {}

    def _add_indicators(self, code: str, df: pd.DataFrame) -> pd.DataFrame:
        fast_col = f"ma_{self.fast}"
        cached = self._indicator_cache.get(code)
        if cached is not None and len(cached) == len(df) and fast_col in cached.columns:
            return cached
        df = df.copy()
        df[fast_col] = df["close"].rolling(self.fast).mean()
        df[f"ma_{self.slow}"] = df["close"].rolling(self.slow).mean()
        self._indicator_cache[code] = df
        return df

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            df = self._add_indicators(code, df)
            mask = df["date"] == date
            if not mask.any():
                continue
            pos = df.index.get_loc(df[mask].index[0])
            if not isinstance(pos, int):
                pos = int(pos)
            if pos < self.slow:
                continue

            curr = df.iloc[pos]
            prev = df.iloc[pos - 1]

            fast_col = f"ma_{self.fast}"
            slow_col = f"ma_{self.slow}"

            if pd.notna(curr[fast_col]) and pd.notna(curr[slow_col]):
                if pd.notna(prev[fast_col]) and pd.notna(prev[slow_col]):
                    if prev[fast_col] <= prev[slow_col] and curr[fast_col] > curr[slow_col]:
                        gap = (curr[fast_col] - curr[slow_col]) / curr[slow_col]
                        conf = min(1.0, 0.3 + gap * 20)
                        signals.append(Signal(code=code, date=date, direction=1,
                                              confidence=max(0.3, conf),
                                              reason=f"MA{self.fast}金叉MA{self.slow}",
                                              strategy_type="trend"))
                    elif prev[fast_col] >= prev[slow_col] and curr[fast_col] < curr[slow_col]:
                        gap = (curr[slow_col] - curr[fast_col]) / curr[slow_col]
                        conf = min(1.0, 0.3 + gap * 20)
                        signals.append(Signal(code=code, date=date, direction=-1,
                                              confidence=max(0.3, conf),
                                              reason=f"MA{self.fast}死叉MA{self.slow}",
                                              strategy_type="trend"))
        return signals


class TripleMAStrategy(BaseStrategy):
    """三均线策略 — 多头排列买入、排列破坏卖出"""

    def __init__(self, p1: int = 5, p2: int = 10, p3: int = 20):
        super().__init__(name=f"三均线_{p1}_{p2}_{p3}")
        self.p1, self.p2, self.p3 = p1, p2, p3

    def _add_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        for p in [self.p1, self.p2, self.p3]:
            df[f"ma_{p}"] = df["close"].rolling(p).mean()
        return df

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            df = self._add_indicators(df)
            mask = df["date"] == date
            if not mask.any():
                continue
            pos = df.index.get_loc(df[mask].index[0])
            if not isinstance(pos, int):
                pos = int(pos)
            if pos < self.p3:
                continue

            curr = df.iloc[pos]
            prev = df.iloc[pos - 1]
            ma1, ma2, ma3 = f"ma_{self.p1}", f"ma_{self.p2}", f"ma_{self.p3}"

            if any(pd.isna(curr[c]) for c in [ma1, ma2, ma3]):
                continue
            if any(pd.isna(prev[c]) for c in [ma1, ma2, ma3]):
                continue

            # 多头排列：MA5 > MA10 > MA20
            curr_bullish = curr[ma1] > curr[ma2] > curr[ma3]
            prev_bullish = prev[ma1] > prev[ma2] > prev[ma3]

            if curr_bullish and not prev_bullish:
                spread = (curr[ma1] - curr[ma3]) / curr[ma3]
                conf = min(1.0, 0.4 + spread * 15)
                signals.append(Signal(code=code, date=date, direction=1,
                                      confidence=max(0.3, conf),
                                      reason="多头排列形成", strategy_type="trend"))
            elif prev_bullish and not curr_bullish:
                signals.append(Signal(code=code, date=date, direction=-1,
                                      confidence=0.6,
                                      reason="多头排列破坏", strategy_type="trend"))
        return signals
