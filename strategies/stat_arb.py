"""
策略10: 统计套利策略（配对交易）
基于价差的均值回归
同一行业/相关性高的股票对，价差偏离时做多一做空另一
A股不能做空，所以简化为：相对强弱判断，买强卖弱
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Tuple
from strategies.base import BaseStrategy, Signal


class PairsRelativeStrengthStrategy(BaseStrategy):
    """
    配对相对强弱策略
    找到相关性高的股票对，当价差偏离时买入相对强势的、卖出相对弱势的

    A股限制：不能做空，所以策略简化为：
    - 当A/B比值回归均值时，买入前期弱势的（均值回归）
    - 当A/B比值偏离均值时，卖出前期强势的
    """

    DEFAULT_PAIRS = [
        ("600519", "000858"),
        ("600036", "601398"),
        ("000001", "600036"),
        ("000333", "000651"),
        ("002415", "002594"),
    ]

    def __init__(self, lookback: int = 60, z_threshold: float = 1.5,
                 min_corr: float = 0.6):
        super().__init__(name=f"配对强弱_{z_threshold}σ")
        self.lookback = lookback
        self.z_threshold = z_threshold
        self.min_corr = min_corr
        self._dynamic_pairs = None

    def _calc_zscore(self, ratio_series: pd.Series) -> float:
        """计算价差比的Z-Score"""
        if len(ratio_series) < 20:
            return 0
        mean = ratio_series.mean()
        std = ratio_series.std()
        if std <= 0:
            return 0
        return (ratio_series.iloc[-1] - mean) / std

    def _find_pairs(self, data: Dict[str, pd.DataFrame]) -> List[Tuple[str, str]]:
        """从可用数据中筛选预定义配对 + 动态发现高相关配对"""
        pairs = [(a, b) for a, b in self.DEFAULT_PAIRS if a in data and b in data]
        if len(data) >= 2 and len(pairs) < 3:
            codes = list(data.keys())
            returns = {}
            for code in codes:
                df = data[code]
                if len(df) >= self.lookback:
                    returns[code] = df["close"].pct_change().dropna().iloc[-self.lookback:]
            if len(returns) >= 2:
                ret_df = pd.DataFrame(returns)
                corr = ret_df.corr()
                seen = {(a, b) for a, b in pairs}
                for i, c1 in enumerate(corr.columns):
                    for c2 in corr.columns[i + 1:]:
                        if corr.loc[c1, c2] >= self.min_corr and (c1, c2) not in seen:
                            pairs.append((c1, c2))
                            seen.add((c1, c2))
        return pairs

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []

        if self._dynamic_pairs is None:
            self._dynamic_pairs = self._find_pairs(data)

        for code_a, code_b in self._dynamic_pairs:
            if code_a not in data or code_b not in data:
                continue

            df_a = data[code_a]
            df_b = data[code_b]

            # 获取截至当日的数据
            row_a = df_a[df_a["date"] == date]
            row_b = df_b[df_b["date"] == date]
            if row_a.empty or row_b.empty:
                continue

            idx_a = row_a.index[0]
            idx_b = row_b.index[0]

            if idx_a < self.lookback or idx_b < self.lookback:
                continue

            # 计算价格比序列
            closes_a = df_a.loc[idx_a - self.lookback: idx_a, "close"].values
            closes_b = df_b.loc[idx_b - self.lookback: idx_b, "close"].values

            if len(closes_a) != len(closes_b):
                min_len = min(len(closes_a), len(closes_b))
                closes_a = closes_a[-min_len:]
                closes_b = closes_b[-min_len:]

            if len(closes_a) < 20:
                continue

            # 避免除以零
            if any(b <= 0 for b in closes_b):
                continue

            ratio = pd.Series(closes_a / closes_b)
            z = self._calc_zscore(ratio)

            if z > self.z_threshold:
                conf = min(1.0, abs(z) / (self.z_threshold * 2))
                signals.append(Signal(
                    code=code_b, date=date, direction=1,
                    weight=0.5, confidence=max(0.3, conf),
                    reason=f"配对均值回归: {code_b}/{code_a} Z={z:.1f} 买入弱势方",
                    strategy_type="revert"
                ))
                signals.append(Signal(
                    code=code_a, date=date, direction=-1,
                    confidence=max(0.3, conf),
                    reason=f"配对均值回归: {code_b}/{code_a} Z={z:.1f} 卖出强势方",
                    strategy_type="revert"
                ))

            elif z < -self.z_threshold:
                conf = min(1.0, abs(z) / (self.z_threshold * 2))
                signals.append(Signal(
                    code=code_a, date=date, direction=1,
                    weight=0.5, confidence=max(0.3, conf),
                    reason=f"配对均值回归: {code_a}/{code_b} Z={z:.1f} 买入弱势方",
                    strategy_type="revert"
                ))
                signals.append(Signal(
                    code=code_b, date=date, direction=-1,
                    confidence=max(0.3, conf),
                    reason=f"配对均值回归: {code_a}/{code_b} Z={z:.1f} 卖出强势方",
                    strategy_type="revert"
                ))

        return signals


class MeanReversionStrategy(BaseStrategy):
    """
    个股均值回归策略
    价格偏离均线过远 → 反向交易
    与布林带不同，这里用Z-Score衡量偏离程度
    """

    def __init__(self, lookback: int = 20, z_buy: float = -2.0, z_sell: float = 2.0):
        super().__init__(name=f"均值回归_{lookback}日")
        self.lookback = lookback
        self.z_buy = z_buy
        self.z_sell = z_sell

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []
        for code, df in data.items():
            row_idx = df[df["date"] == date].index
            if row_idx.empty:
                continue
            idx = row_idx[0]
            if idx < self.lookback:
                continue

            closes = df.loc[idx - self.lookback: idx, "close"]
            if len(closes) < self.lookback:
                continue

            mean = closes.mean()
            std = closes.std()
            if std <= 0:
                continue

            z = (closes.iloc[-1] - mean) / std

            if z <= self.z_buy:
                conf = min(1.0, abs(z) / 3)
                signals.append(Signal(
                    code=code, date=date, direction=1,
                    weight=min(1.0, abs(z) / 3),
                    confidence=max(0.3, conf),
                    reason=f"均值回归: Z={z:.2f} 超跌",
                    strategy_type="revert"
                ))

            elif z >= self.z_sell:
                conf = min(1.0, abs(z) / 3)
                signals.append(Signal(
                    code=code, date=date, direction=-1,
                    confidence=max(0.3, conf),
                    reason=f"均值回归: Z={z:.2f} 超涨",
                    strategy_type="revert"
                ))

        return signals
