"""
市场环境研判器 — 多维度自适应市场状态识别

模拟顶级私募的宏观研判思维：
不是简单看一根均线判牛熊，而是综合趋势、波动、情绪、动量、资金五个维度，
输出连续的市场评分（-1 ~ +1），并据此划分市场状态和子状态。
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Regime(Enum):
    STRONG_BULL = "强势上涨"
    MILD_BULL = "温和上涨"
    HIGH_RANGE = "高位震荡"
    LOW_RANGE = "低位震荡"
    BOX_RANGE = "箱体整理"
    MILD_BEAR = "阴跌下行"
    STRONG_BEAR = "急跌恐慌"


@dataclass
class RegimeState:
    """市场环境状态"""
    regime: Regime = Regime.BOX_RANGE
    score: float = 0.0              # -1(极度看空) ~ +1(极度看多)
    trend_score: float = 0.0
    momentum_score: float = 0.0
    volatility_score: float = 0.0
    volume_score: float = 0.0
    position_score: float = 0.0     # 当前价格在历史中的位置

    @property
    def max_position_ratio(self) -> float:
        """据市场环境建议的最大仓位比例"""
        if self.score >= 0.5:
            return 0.9
        elif self.score >= 0.2:
            return 0.7
        elif self.score >= -0.1:
            return 0.5
        elif self.score >= -0.4:
            return 0.3
        else:
            return 0.1

    @property
    def buy_threshold(self) -> float:
        """据市场环境自适应的个股买入评分阈值（0-100）"""
        if self.score >= 0.3:
            return 55.0
        elif self.score >= 0.0:
            return 65.0
        elif self.score >= -0.3:
            return 75.0
        else:
            return 85.0

    @property
    def is_bull(self) -> bool:
        return self.regime in (Regime.STRONG_BULL, Regime.MILD_BULL)

    @property
    def is_bear(self) -> bool:
        return self.regime in (Regime.MILD_BEAR, Regime.STRONG_BEAR)

    @property
    def is_range(self) -> bool:
        return self.regime in (Regime.HIGH_RANGE, Regime.LOW_RANGE, Regime.BOX_RANGE)

    def to_dict(self) -> dict:
        return {
            "regime": self.regime.value,
            "score": round(self.score, 3),
            "trend": round(self.trend_score, 3),
            "momentum": round(self.momentum_score, 3),
            "volatility": round(self.volatility_score, 3),
            "volume": round(self.volume_score, 3),
            "position": round(self.position_score, 3),
            "max_position": round(self.max_position_ratio, 2),
            "buy_threshold": round(self.buy_threshold, 1),
        }


class MarketRegimeDetector:
    """
    多维度市场环境研判器

    五个维度各自独立评分后加权汇总：
    1. 趋势维度（30%）— 多周期均线排列与斜率
    2. 动量维度（25%）— RSI位置 + MACD变化率 + 涨幅动量
    3. 波动维度（15%）— ATR相对位置 + 布林带宽度
    4. 资金维度（15%）— 成交量趋势
    5. 位置维度（15%）— 当前价格在近一年高低中的位置
    """

    WEIGHTS = {
        "trend": 0.30,
        "momentum": 0.25,
        "volatility": 0.15,
        "volume": 0.15,
        "position": 0.15,
    }

    def __init__(self):
        self._state = RegimeState()
        self._history: list = []

    @property
    def state(self) -> RegimeState:
        return self._state

    def update(self, index_df: pd.DataFrame) -> RegimeState:
        """
        输入大盘指数日线数据，更新市场状态。
        index_df 需包含: date, open, high, low, close, volume 列
        """
        if index_df is None or len(index_df) < 120:
            return self._state

        close = index_df["close"].values.astype(float)
        high = index_df["high"].values.astype(float)
        low = index_df["low"].values.astype(float)
        volume = index_df["volume"].values.astype(float) if "volume" in index_df.columns else None

        t = self._score_trend(close)
        m = self._score_momentum(close)
        v = self._score_volatility(close, high, low)
        vol = self._score_volume(volume) if volume is not None else 0.0
        p = self._score_position(close, high, low)

        total = (
            t * self.WEIGHTS["trend"]
            + m * self.WEIGHTS["momentum"]
            + v * self.WEIGHTS["volatility"]
            + vol * self.WEIGHTS["volume"]
            + p * self.WEIGHTS["position"]
        )

        # 平滑处理：与上一期加权，避免状态频繁跳变
        if self._history:
            total = total * 0.7 + self._history[-1] * 0.3

        total = np.clip(total, -1.0, 1.0)

        self._state = RegimeState(
            regime=self._classify(total, p),
            score=total,
            trend_score=t,
            momentum_score=m,
            volatility_score=v,
            volume_score=vol,
            position_score=p,
        )
        self._history.append(total)
        if len(self._history) > 500:
            self._history = self._history[-250:]

        return self._state

    # ========== 维度评分（均返回 -1 ~ +1） ==========

    def _score_trend(self, close: np.ndarray) -> float:
        """趋势维度：多周期均线排列 + 均线斜率"""
        n = len(close)
        if n < 120:
            return 0.0

        ma20 = self._sma(close, 20)
        ma60 = self._sma(close, 60)
        ma120 = self._sma(close, 120)

        price = close[-1]
        score = 0.0

        # 均线排列（多头/空头/混乱）
        if price > ma20 > ma60 > ma120:
            score += 0.5        # 完美多头排列
        elif price > ma20 > ma60:
            score += 0.3
        elif price > ma20:
            score += 0.1
        elif price < ma20 < ma60 < ma120:
            score -= 0.5        # 完美空头排列
        elif price < ma20 < ma60:
            score -= 0.3
        elif price < ma20:
            score -= 0.1

        # MA20 斜率（用近5日的变化率表示趋势加速度）
        if n >= 25:
            slope_20 = (ma20 - self._sma(close[:-5], 20)) / ma20
            score += np.clip(slope_20 * 30, -0.3, 0.3)

        # MA60 斜率（更稳定的趋势方向）
        if n >= 65:
            slope_60 = (ma60 - self._sma(close[:-5], 60)) / ma60
            score += np.clip(slope_60 * 50, -0.2, 0.2)

        return np.clip(score, -1.0, 1.0)

    def _score_momentum(self, close: np.ndarray) -> float:
        """动量维度：RSI + MACD柱状线变化 + 短期涨幅动量"""
        n = len(close)
        if n < 60:
            return 0.0

        score = 0.0

        # RSI(14) 位置
        rsi = self._rsi(close, 14)
        if rsi > 70:
            score += 0.1        # 偏高但不一定看空（趋势行情中RSI可持续高位）
        elif rsi > 55:
            score += 0.3
        elif rsi > 45:
            score += 0.0
        elif rsi > 30:
            score -= 0.2
        else:
            score -= 0.1        # 超卖可能意味着反弹机会

        # MACD 柱状线及其变化
        dif, dea, macd_hist = self._macd(close)
        if len(macd_hist) >= 5:
            hist_now = macd_hist[-1]
            hist_prev = macd_hist[-5]
            if hist_now > 0 and hist_now > hist_prev:
                score += 0.3    # 红柱放大
            elif hist_now > 0 and hist_now < hist_prev:
                score += 0.1    # 红柱缩小
            elif hist_now < 0 and hist_now > hist_prev:
                score -= 0.1    # 绿柱缩小（可能见底）
            elif hist_now < 0 and hist_now < hist_prev:
                score -= 0.3    # 绿柱放大

        # 短/中期涨幅加速度
        ret5 = (close[-1] / close[-6] - 1) if n >= 6 else 0
        ret20 = (close[-1] / close[-21] - 1) if n >= 21 else 0
        accel = ret5 * 4 - ret20  # ret5年化 vs ret20，正值=加速
        score += np.clip(accel * 5, -0.2, 0.2)

        return np.clip(score, -1.0, 1.0)

    def _score_volatility(self, close: np.ndarray,
                          high: np.ndarray, low: np.ndarray) -> float:
        """
        波动维度：低波动偏多（适合持仓），高波动偏空（风险大）
        但极低波动 = 可能酝酿突破（中性偏多）
        """
        n = len(close)
        if n < 30:
            return 0.0

        # ATR(14) 相对于价格的百分比
        atr = self._atr(close, high, low, 14)
        atr_pct = atr / close[-1] if close[-1] > 0 else 0

        score = 0.0

        # 当前波动率 vs 近60日波动率均值
        if n >= 60:
            daily_ret = np.diff(np.log(close[-61:]))
            recent_vol = np.std(daily_ret[-20:]) * np.sqrt(250)
            longer_vol = np.std(daily_ret) * np.sqrt(250)

            if recent_vol < longer_vol * 0.7:
                score += 0.3    # 波动收缩，可能蓄势突破
            elif recent_vol < longer_vol:
                score += 0.1
            elif recent_vol > longer_vol * 1.5:
                score -= 0.4    # 波动急剧放大，高风险
            elif recent_vol > longer_vol * 1.2:
                score -= 0.2

        # 绝对波动率水平
        if atr_pct > 0.04:
            score -= 0.3
        elif atr_pct > 0.025:
            score -= 0.1
        elif atr_pct < 0.01:
            score += 0.2

        return np.clip(score, -1.0, 1.0)

    def _score_volume(self, volume: Optional[np.ndarray]) -> float:
        """资金维度：成交量趋势 — 放量看趋势方向，缩量看位置"""
        if volume is None or len(volume) < 30:
            return 0.0

        vol = volume[-60:] if len(volume) >= 60 else volume
        n = len(vol)
        score = 0.0

        avg5 = np.mean(vol[-5:])
        avg20 = np.mean(vol[-20:]) if n >= 20 else np.mean(vol)
        avg60 = np.mean(vol) if n >= 60 else avg20

        if avg20 > 0:
            ratio_5_20 = avg5 / avg20
            if ratio_5_20 > 1.5:
                score += 0.3    # 近期量能放大
            elif ratio_5_20 > 1.1:
                score += 0.1
            elif ratio_5_20 < 0.6:
                score -= 0.2    # 量能萎缩

        if avg60 > 0:
            ratio_20_60 = avg20 / avg60
            if ratio_20_60 > 1.3:
                score += 0.2
            elif ratio_20_60 < 0.7:
                score -= 0.2

        return np.clip(score, -1.0, 1.0)

    def _score_position(self, close: np.ndarray,
                        high: np.ndarray, low: np.ndarray) -> float:
        """位置维度：当前价格在近一年高低中的相对位置"""
        n = len(close)
        lookback = min(250, n)

        year_high = np.max(high[-lookback:])
        year_low = np.min(low[-lookback:])

        if year_high <= year_low:
            return 0.0

        pct_pos = (close[-1] - year_low) / (year_high - year_low)  # 0~1

        # 中间位置偏多，极端位置需要谨慎
        if pct_pos > 0.9:
            return 0.1      # 接近年高，可能见顶但趋势还在
        elif pct_pos > 0.7:
            return 0.4      # 强势区域
        elif pct_pos > 0.5:
            return 0.3      # 中等偏强
        elif pct_pos > 0.3:
            return 0.0      # 中性
        elif pct_pos > 0.1:
            return -0.3     # 弱势区域
        else:
            return -0.2     # 接近年低，可能超跌但也可能继续跌

    # ========== 状态分类 ==========

    def _classify(self, score: float, pos_score: float) -> Regime:
        if score >= 0.4:
            return Regime.STRONG_BULL
        elif score >= 0.15:
            return Regime.MILD_BULL
        elif score >= -0.15:
            if pos_score >= 0.3:
                return Regime.HIGH_RANGE
            elif pos_score <= -0.2:
                return Regime.LOW_RANGE
            return Regime.BOX_RANGE
        elif score >= -0.4:
            return Regime.MILD_BEAR
        else:
            return Regime.STRONG_BEAR

    # ========== 技术指标工具函数 ==========

    @staticmethod
    def _sma(arr: np.ndarray, period: int) -> float:
        if len(arr) < period:
            return arr[-1]
        return float(np.mean(arr[-period:]))

    @staticmethod
    def _rsi(close: np.ndarray, period: int = 14) -> float:
        if len(close) < period + 1:
            return 50.0
        deltas = np.diff(close[-(period + 1):])
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)
        if avg_loss < 1e-10:
            return 100.0
        rs = avg_gain / avg_loss
        return float(100 - 100 / (1 + rs))

    @staticmethod
    def _macd(close: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9):
        if len(close) < slow + signal:
            return np.array([0]), np.array([0]), np.array([0])
        ema_fast = pd.Series(close).ewm(span=fast, adjust=False).mean().values
        ema_slow = pd.Series(close).ewm(span=slow, adjust=False).mean().values
        dif = ema_fast - ema_slow
        dea = pd.Series(dif).ewm(span=signal, adjust=False).mean().values
        hist = (dif - dea) * 2
        return dif, dea, hist

    @staticmethod
    def _atr(close: np.ndarray, high: np.ndarray,
             low: np.ndarray, period: int = 14) -> float:
        if len(close) < period + 1:
            return 0.0
        tr = np.maximum(
            high[-period:] - low[-period:],
            np.maximum(
                np.abs(high[-period:] - close[-period - 1:-1]),
                np.abs(low[-period:] - close[-period - 1:-1]),
            ),
        )
        return float(np.mean(tr))
