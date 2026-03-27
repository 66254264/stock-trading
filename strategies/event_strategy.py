"""
策略8: 事件驱动策略
基于市场异动、放量突破、缺口等事件信号
"""

import pandas as pd
import numpy as np
from typing import Dict, List
from strategies.base import BaseStrategy, Signal


class VolumeBreakoutStrategy(BaseStrategy):
    """
    放量突破策略
    成交量突然放大 + 价格突破关键位 = 强信号
    """

    def __init__(self, volume_mult: float = 2.0, lookback: int = 20):
        super().__init__(name=f"放量突破_{volume_mult}x")
        self.vol_mult = volume_mult
        self.lookback = lookback

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            row_idx = df[df["date"] == date].index
            if row_idx.empty:
                continue
            idx = row_idx[0]
            if idx < max(self.lookback, 5):
                continue

            curr = df.loc[idx]
            prev = df.loc[idx - 1]

            # 量：当日成交量 > N倍均量
            vol_window = df.loc[idx - self.lookback: idx - 1, "volume"]
            avg_vol = vol_window.mean()
            if avg_vol <= 0 or pd.isna(curr.get("volume")):
                continue

            vol_ratio = curr["volume"] / avg_vol

            # 价：突破N日最高
            high_window = df.loc[idx - self.lookback: idx - 1, "high"]
            resistance = high_window.max()

            if vol_ratio >= self.vol_mult and curr["close"] > resistance:
                if curr["close"] > curr["open"]:
                    weight = min(1.0, vol_ratio / 5)
                    conf = min(1.0, 0.4 + (vol_ratio - self.vol_mult) * 0.15)
                    signals.append(Signal(
                        code=code, date=date, direction=1,
                        weight=weight, confidence=max(0.3, conf),
                        reason=f"放量{vol_ratio:.1f}倍突破{self.lookback}日新高",
                        strategy_type="trend"
                    ))

            low_window = df.loc[idx - self.lookback: idx - 1, "low"]
            support = low_window.min()

            if vol_ratio >= self.vol_mult and curr["close"] < support:
                if curr["close"] < curr["open"]:
                    conf = min(1.0, 0.4 + (vol_ratio - self.vol_mult) * 0.15)
                    signals.append(Signal(
                        code=code, date=date, direction=-1,
                        confidence=max(0.3, conf),
                        reason=f"放量{vol_ratio:.1f}倍跌破{self.lookback}日新低",
                        strategy_type="trend"
                    ))

        return signals


class GapStrategy(BaseStrategy):
    """
    跳空缺口策略
    向上跳空缺口 > 2% 且放量 → 强势信号
    回补缺口 → 趋势减弱
    """

    def __init__(self, gap_threshold: float = 0.02):
        super().__init__(name=f"缺口策略_{gap_threshold*100:.0f}%")
        self.gap_threshold = gap_threshold

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            row_idx = df[df["date"] == date].index
            if row_idx.empty:
                continue
            idx = row_idx[0]
            pos = df.index.get_loc(idx)
            if not isinstance(pos, int):
                pos = int(pos)
            if pos < 1:
                continue

            curr = df.iloc[pos]
            prev = df.iloc[pos - 1]

            if pd.isna(prev.get("close")) or pd.isna(curr.get("open")):
                continue
            if prev["close"] <= 0:
                continue

            gap_pct = (curr["open"] - prev["close"]) / prev["close"]
            has_signal = False

            if gap_pct > self.gap_threshold:
                if curr["close"] > curr["open"]:
                    conf = min(1.0, gap_pct * 10)
                    signals.append(Signal(
                        code=code, date=date, direction=1,
                        weight=min(1.0, gap_pct * 10),
                        confidence=max(0.3, conf),
                        reason=f"向上跳空{gap_pct*100:.1f}%",
                        strategy_type="trend"
                    ))
                    has_signal = True

            elif gap_pct < -self.gap_threshold:
                if curr["close"] < curr["open"]:
                    conf = min(1.0, abs(gap_pct) * 10)
                    signals.append(Signal(
                        code=code, date=date, direction=-1,
                        confidence=max(0.3, conf),
                        reason=f"向下跳空{abs(gap_pct)*100:.1f}%",
                        strategy_type="trend"
                    ))
                    has_signal = True

            if not has_signal and pos >= 5:
                for i in range(1, min(10, pos)):
                    past = df.iloc[pos - i]
                    past_prev = df.iloc[pos - i - 1]
                    if pd.isna(past.get("open")) or pd.isna(past_prev.get("close")):
                        continue
                    old_gap = (past["open"] - past_prev["close"]) / past_prev["close"]

                    if old_gap > self.gap_threshold:
                        if curr["close"] < past["open"]:
                            signals.append(Signal(
                                code=code, date=date, direction=-1,
                                reason=f"回补前期跳空缺口"
                            ))
                            break

        return signals


class ConsecutivePatternStrategy(BaseStrategy):
    """
    连续形态策略
    连续N天阳线/阴线 → 趋势加速信号
    """

    def __init__(self, consecutive_n: int = 3):
        super().__init__(name=f"连阳连阴_{consecutive_n}天")
        self.n = consecutive_n

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            row_idx = df[df["date"] == date].index
            if row_idx.empty:
                continue
            idx = row_idx[0]
            if idx < self.n:
                continue

            # 检查连续阳线
            bullish_count = 0
            bearish_count = 0
            for i in range(self.n):
                row = df.loc[idx - i]
                if pd.isna(row.get("close")) or pd.isna(row.get("open")):
                    break
                if row["close"] > row["open"]:
                    bullish_count += 1
                elif row["close"] < row["open"]:
                    bearish_count += 1

            if bullish_count == self.n:
                vols = [df.loc[idx - i, "volume"] for i in range(self.n)]
                vol_increasing = all(vols[i] >= vols[i+1] for i in range(len(vols)-1)) if len(vols) > 1 else False
                weight = 0.8 if vol_increasing else 0.5
                conf = 0.6 if vol_increasing else 0.4
                signals.append(Signal(
                    code=code, date=date, direction=1,
                    weight=weight, confidence=conf,
                    reason=f"连续{self.n}天阳线",
                    strategy_type="trend"
                ))

            elif bearish_count == self.n:
                signals.append(Signal(
                    code=code, date=date, direction=-1,
                    confidence=0.5,
                    reason=f"连续{self.n}天阴线",
                    strategy_type="trend"
                ))

        return signals
