"""
策略9: 大盘择时策略（市场状态判断）
根据大盘指数判断牛熊市，决定整体仓位
这是风控的核心 — 熊市空仓本身就是最大的alpha
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Tuple
from strategies.base import BaseStrategy, Signal


class MarketRegime:
    """市场状态"""
    BULL = "牛市"
    BEAR = "熊市"
    NEUTRAL = "震荡"


class MarketTimingStrategy(BaseStrategy):
    """
    大盘择时策略
    用沪深300的均线系统判断市场状态
    牛市：积极做多
    熊市：清仓/空仓
    震荡：谨慎参与
    """

    def __init__(self, short_ma: int = 20, long_ma: int = 60, trend_ma: int = 120):
        super().__init__(name=f"大盘择时_{short_ma}_{long_ma}_{trend_ma}")
        self.short_ma = short_ma
        self.long_ma = long_ma
        self.trend_ma = trend_ma

        self._current_regime = MarketRegime.NEUTRAL
        self._regime_history = []

    @property
    def current_regime(self) -> str:
        return self._current_regime

    @property
    def max_position_ratio(self) -> float:
        """根据市场状态返回最大仓位"""
        if self._current_regime == MarketRegime.BULL:
            return 0.9
        elif self._current_regime == MarketRegime.NEUTRAL:
            return 0.5
        else:  # BEAR
            return 0.1

    def judge_regime(self, index_df: pd.DataFrame, date: pd.Timestamp) -> str:
        """
        判断当前市场状态
        基于：均线排列 + 均线斜率 + 价格位置
        """
        if index_df.empty:
            return MarketRegime.NEUTRAL

        row_idx = index_df[index_df["date"] == date].index
        if row_idx.empty:
            return self._current_regime

        idx = row_idx[0]
        if idx < self.trend_ma:
            return MarketRegime.NEUTRAL

        df = index_df.copy()
        df["ma_short"] = df["close"].rolling(self.short_ma).mean()
        df["ma_long"] = df["close"].rolling(self.long_ma).mean()
        df["ma_trend"] = df["close"].rolling(self.trend_ma).mean()

        curr = df.loc[idx]
        if pd.isna(curr.get("ma_short")) or pd.isna(curr.get("ma_long")):
            return MarketRegime.NEUTRAL

        # 均线斜率（近5天变化率）
        if idx >= 5:
            ma_trend_5ago = df.loc[idx - 5, "ma_trend"] if pd.notna(df.loc[idx - 5].get("ma_trend")) else curr["ma_trend"]
            trend_slope = (curr["ma_trend"] - ma_trend_5ago) / max(ma_trend_5ago, 1)
        else:
            trend_slope = 0

        price = curr["close"]
        ma_short = curr["ma_short"]
        ma_long = curr["ma_long"]
        ma_trend = curr["ma_trend"]

        # 牛市判断：短均 > 长均 > 趋势均线，且趋势向上
        if ma_short > ma_long > ma_trend and trend_slope > 0.001:
            regime = MarketRegime.BULL
        # 熊市判断：短均 < 长均 < 趋势均线，且趋势向下
        elif ma_short < ma_long < ma_trend and trend_slope < -0.001:
            regime = MarketRegime.BEAR
        else:
            regime = MarketRegime.NEUTRAL

        self._current_regime = regime
        self._regime_history.append({"date": date, "regime": regime})
        return regime

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        """
        大盘择时不直接产生个股信号
        而是通过 max_position_ratio 影响整体仓位
        """
        return []

    def get_regime_history_df(self) -> pd.DataFrame:
        if not self._regime_history:
            return pd.DataFrame()
        return pd.DataFrame(self._regime_history)


class SectorRotationStrategy(BaseStrategy):
    """
    行业轮动策略
    根据近期动量选择强势行业中的个股
    """

    # 简化的行业分类（按代码前缀粗略分）
    SECTOR_MAP = {
        # 银行
        "600036": "银行", "601398": "银行", "601288": "银行",
        # 消费
        "600519": "消费", "000858": "消费", "000333": "消费",
        "600887": "消费",
        # 科技
        "002415": "科技", "002594": "科技",
        # 医药
        "600276": "医药",
        # 金融
        "601318": "金融", "600030": "金融",
        # 地产
        "000002": "地产",
        # 能源
        "601888": "消费",
    }

    def __init__(self, lookback: int = 20):
        super().__init__(name=f"行业轮动_{lookback}日")
        self.lookback = lookback

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        # 计算每只股票近期动量
        momentum = {}
        for code, df in data.items():
            row_idx = df[df["date"] == date].index
            if row_idx.empty:
                continue
            idx = row_idx[0]
            if idx < self.lookback:
                continue

            curr_close = df.loc[idx, "close"]
            past_close = df.loc[idx - self.lookback, "close"]
            if past_close > 0:
                momentum[code] = (curr_close - past_close) / past_close

        if not momentum:
            return []

        # 按行业聚合动量
        sector_momentum = {}
        sector_stocks = {}
        for code, mom in momentum.items():
            sector = self.SECTOR_MAP.get(code, "其他")
            if sector not in sector_momentum:
                sector_momentum[sector] = []
                sector_stocks[sector] = []
            sector_momentum[sector].append(mom)
            sector_stocks[sector].append(code)

        # 计算行业平均动量
        sector_avg = {s: np.mean(moms) for s, moms in sector_momentum.items()}

        if not sector_avg:
            return []

        # 选择动量最强的行业
        best_sector = max(sector_avg, key=sector_avg.get)
        worst_sector = min(sector_avg, key=sector_avg.get)

        signals = []
        # 买入强势行业中的股票
        if sector_avg[best_sector] > 0.03:  # 至少涨3%才值得追
            for code in sector_stocks.get(best_sector, []):
                if code in momentum and momentum[code] > 0:
                    signals.append(Signal(
                        code=code, date=date, direction=1,
                        weight=0.5,
                        reason=f"行业轮动: {best_sector}(动量={sector_avg[best_sector]*100:.1f}%)"
                    ))

        # 卖出弱势行业中的持仓
        if sector_avg[worst_sector] < -0.03:
            for code in sector_stocks.get(worst_sector, []):
                signals.append(Signal(
                    code=code, date=date, direction=-1,
                    reason=f"行业轮动: {worst_sector}(动量={sector_avg[worst_sector]*100:.1f}%)"
                ))

        return signals
