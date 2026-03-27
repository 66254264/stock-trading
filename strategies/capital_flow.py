"""
策略11: 资金流策略
基于北向资金、主力资金流向判断买卖
"""

import pandas as pd
import numpy as np
import akshare as ak
import os
import time
from typing import Dict, List, Tuple
from strategies.base import BaseStrategy, Signal

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache")


def _get_northbound_flow() -> pd.DataFrame:
    """
    获取北向资金净买入数据（沪股通+深股通合计）
    使用 stock_hsgt_hist_em 替代已废弃的 stock_hsgt_north_net_flow_in_em
    """
    cache_path = os.path.join(CACHE_DIR, "northbound.parquet")
    if os.path.exists(cache_path):
        age = time.time() - os.path.getmtime(cache_path)
        if age < 3600 * 12:
            try:
                return pd.read_parquet(cache_path)
            except Exception:
                pass

    try:
        df_hu = ak.stock_hsgt_hist_em(symbol="沪股通")
        df_shen = ak.stock_hsgt_hist_em(symbol="深股通")

        if (df_hu is None or df_hu.empty) and (df_shen is None or df_shen.empty):
            return pd.DataFrame()

        dfs = []
        for raw in [df_hu, df_shen]:
            if raw is not None and not raw.empty:
                sub = raw[["日期", "当日成交净买额"]].copy()
                sub.columns = ["date", "net_flow"]
                sub["date"] = pd.to_datetime(sub["date"])
                sub["net_flow"] = pd.to_numeric(sub["net_flow"], errors="coerce")
                dfs.append(sub)

        if not dfs:
            return pd.DataFrame()

        merged = pd.concat(dfs).groupby("date", as_index=False)["net_flow"].sum()
        merged = merged.dropna(subset=["net_flow"])
        merged = merged.sort_values("date").reset_index(drop=True)

        merged.to_parquet(cache_path, index=False)
        return merged

    except Exception as e:
        print(f"[资金流] 获取北向数据失败: {e}")
        # 尝试使用过期缓存
        if os.path.exists(cache_path):
            try:
                print("[资金流] 使用本地缓存降级")
                return pd.read_parquet(cache_path)
            except Exception:
                pass
        return pd.DataFrame()


class CapitalFlowStrategy(BaseStrategy):
    """
    资金流驱动策略
    核心逻辑：
    1. 北向资金连续净流入 → 市场信心强 → 加仓
    2. 北向资金大幅净流出 → 外资撤退 → 减仓
    3. 结合个股成交量变化判断主力资金动向
    """

    def __init__(self, flow_window: int = 5, volume_ma: int = 20):
        super().__init__(name=f"资金流_{flow_window}日")
        self.flow_window = flow_window
        self.volume_ma = volume_ma
        self._northbound_cache = None

    def _get_market_sentiment(self, date: pd.Timestamp) -> Tuple[str, float]:
        """
        获取市场情绪信号
        返回: (信号类型, 强度 0~1)
        """
        if self._northbound_cache is None:
            self._northbound_cache = _get_northbound_flow()

        if self._northbound_cache.empty:
            return "neutral", 0.5

        df = self._northbound_cache
        recent = df[df["date"] <= date].tail(self.flow_window)

        if recent.empty or "net_flow" not in recent.columns:
            return "neutral", 0.5

        total_flow = recent["net_flow"].sum()
        avg_flow = recent["net_flow"].mean()

        # 北向资金连续N天净流入
        positive_days = (recent["net_flow"] > 0).sum()
        negative_days = (recent["net_flow"] < 0).sum()

        if positive_days >= self.flow_window * 0.8 and total_flow > 0:
            return "bullish", min(1.0, total_flow / 100)  # 百亿为满强度
        elif negative_days >= self.flow_window * 0.8 and total_flow < 0:
            return "bearish", min(1.0, abs(total_flow) / 100)
        else:
            return "neutral", 0.5

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []

        sentiment, strength = self._get_market_sentiment(date)

        for code, df in data.items():
            row_idx = df[df["date"] == date].index
            if row_idx.empty:
                continue
            idx = row_idx[0]
            if idx < self.volume_ma:
                continue

            curr = df.loc[idx]

            # 个股资金流判断（用量价关系近似）
            vol_window = df.loc[idx - self.volume_ma: idx - 1, "volume"]
            avg_vol = vol_window.mean()
            if avg_vol <= 0 or pd.isna(curr.get("volume")):
                continue

            vol_ratio = curr["volume"] / avg_vol

            if sentiment == "bullish":
                if curr["close"] > curr["open"] and vol_ratio > 1.5:
                    weight = 0.3 + strength * 0.4
                    conf = min(1.0, strength * 0.6 + (vol_ratio - 1.5) * 0.1)
                    signals.append(Signal(
                        code=code, date=date, direction=1,
                        weight=weight, confidence=max(0.3, conf),
                        reason=f"北向流入+放量阳线(量比={vol_ratio:.1f})",
                        strategy_type="trend"
                    ))

            elif sentiment == "bearish":
                if curr["close"] < curr["open"] and vol_ratio > 1.5:
                    conf = min(1.0, strength * 0.6 + (vol_ratio - 1.5) * 0.1)
                    signals.append(Signal(
                        code=code, date=date, direction=-1,
                        confidence=max(0.3, conf),
                        reason=f"北向流出+放量阴线(量比={vol_ratio:.1f})",
                        strategy_type="trend"
                    ))

                elif vol_ratio < 0.5 and curr["close"] < df.loc[idx - 1, "close"]:
                    signals.append(Signal(
                        code=code, date=date, direction=-1,
                        confidence=0.4,
                        reason=f"北向流出+缩量下跌(量比={vol_ratio:.1f})",
                        strategy_type="trend"
                    ))

        return signals
