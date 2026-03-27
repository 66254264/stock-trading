"""
自适应主策略 — 模拟顶级私募基金经理的决策思维

核心逻辑：
1. 根据 MarketRegimeDetector 提供的市场环境，动态切换进攻/均衡/防御模式
2. 对每只股票做五维度评分（趋势/动量/量价/波动/形态），生成 0-100 的综合分
3. 综合分超过当前环境的买入阈值才产生信号
4. 信号的 weight/confidence 与评分挂钩，供下游仓位管理使用
"""

import pandas as pd
import numpy as np
from typing import Dict, List
from strategies.base import BaseStrategy, Signal
from strategies.market_regime import MarketRegimeDetector, RegimeState


class AdaptiveStrategy(BaseStrategy):
    """
    自适应多维评分策略

    三种模式自动切换：
    - 进攻模式（牛市）：追趋势，高仓位，宽止损
    - 均衡模式（震荡）：做波段，中仓位，快进出
    - 防御模式（熊市）：严选股，低仓位，紧止损
    """

    # 各维度权重：根据市场环境动态调整
    MODE_WEIGHTS = {
        "bull": {"trend": 0.35, "momentum": 0.25, "volume": 0.15, "volatility": 0.10, "pattern": 0.15},
        "range": {"trend": 0.20, "momentum": 0.15, "volume": 0.20, "volatility": 0.20, "pattern": 0.25},
        "bear": {"trend": 0.15, "momentum": 0.15, "volume": 0.25, "volatility": 0.25, "pattern": 0.20},
    }

    def __init__(self, regime_detector: MarketRegimeDetector = None):
        super().__init__(name="自适应智能策略")
        self.regime_detector = regime_detector or MarketRegimeDetector()
        self._regime_state: RegimeState = RegimeState()
        self._index_data: pd.DataFrame = pd.DataFrame()

    @property
    def regime_state(self) -> RegimeState:
        return self._regime_state

    def set_index_data(self, df: pd.DataFrame):
        """注入大盘指数数据（由引擎在每日初始化时调用）"""
        self._index_data = df
        if df is not None and not df.empty:
            self._regime_state = self.regime_detector.update(df)

    def generate_signals(self, data: Dict[str, pd.DataFrame],
                         date: pd.Timestamp) -> List[Signal]:
        signals = []
        self._last_scores = {}

        rs = self._regime_state
        if rs.is_bull:
            mode = "bull"
        elif rs.is_bear:
            mode = "bear"
        else:
            mode = "range"

        weights = self.MODE_WEIGHTS[mode]
        buy_threshold = rs.buy_threshold
        self._last_mode = mode
        self._last_threshold = buy_threshold

        for code, df in data.items():
            mask = df["date"] == date
            if not mask.any():
                continue
            idx = df.index.get_loc(df[mask].index[0])
            if not isinstance(idx, int):
                idx = int(idx)
            if idx < 60:
                continue

            score_detail = self._score_stock(df, idx, weights)
            total_score = score_detail["total"]

            self._last_scores[code] = {
                "total": round(total_score, 1),
                "trend": round(score_detail.get("trend", 0), 1),
                "momentum": round(score_detail.get("momentum", 0), 1),
                "volume": round(score_detail.get("volume", 0), 1),
                "volatility": round(score_detail.get("volatility", 0), 1),
                "pattern": round(score_detail.get("pattern", 0), 1),
                "pass": total_score >= buy_threshold,
                "threshold": buy_threshold,
            }

            if total_score >= buy_threshold:
                confidence = min(1.0, (total_score - buy_threshold) / 30 + 0.4)
                sig_weight = self._calc_signal_weight(total_score, mode)
                reason = self._build_reason(score_detail, mode, rs)
                signals.append(Signal(
                    code=code, date=date, direction=1,
                    weight=sig_weight, confidence=confidence,
                    reason=reason, strategy_type="trend" if mode == "bull" else "revert",
                ))

            sell_score = self._check_sell(df, idx, mode, rs)
            if sell_score > 0:
                signals.append(Signal(
                    code=code, date=date, direction=-1,
                    weight=sell_score, confidence=min(1.0, sell_score),
                    reason=f"卖出评分{sell_score:.1f}",
                    strategy_type="trend",
                ))

        return signals

    # ==================== 五维度评分系统 ====================

    def _score_stock(self, df: pd.DataFrame, idx: int,
                     weights: dict) -> dict:
        """对个股在当前日做五维度评分，返回各维度分和总分（0-100）"""
        close = df["close"].values[:idx + 1]
        high = df["high"].values[:idx + 1]
        low = df["low"].values[:idx + 1]
        vol = df["volume"].values[:idx + 1] if "volume" in df.columns else None
        open_ = df["open"].values[:idx + 1]

        t = self._dim_trend(close)
        m = self._dim_momentum(close)
        v = self._dim_volume(close, vol)
        vl = self._dim_volatility(close, high, low)
        p = self._dim_pattern(close, high, low, open_)

        total = (
            t * weights["trend"]
            + m * weights["momentum"]
            + v * weights["volume"]
            + vl * weights["volatility"]
            + p * weights["pattern"]
        )

        return {
            "total": round(total, 1),
            "trend": round(t, 1),
            "momentum": round(m, 1),
            "volume": round(v, 1),
            "volatility": round(vl, 1),
            "pattern": round(p, 1),
        }

    def _dim_trend(self, close: np.ndarray) -> float:
        """趋势维度：多周期均线排列 + MACD方向（0-100）"""
        n = len(close)
        if n < 60:
            return 50.0

        price = close[-1]
        ma5 = np.mean(close[-5:])
        ma10 = np.mean(close[-10:])
        ma20 = np.mean(close[-20:])
        ma60 = np.mean(close[-60:])

        score = 50.0

        # 均线排列得分
        if price > ma5 > ma10 > ma20 > ma60:
            score += 25      # 完美多头排列
        elif price > ma5 > ma10 > ma20:
            score += 18
        elif price > ma5 > ma10:
            score += 12
        elif price > ma5:
            score += 5
        elif price < ma5 < ma10 < ma20 < ma60:
            score -= 25      # 完美空头排列
        elif price < ma5 < ma10 < ma20:
            score -= 18
        elif price < ma5 < ma10:
            score -= 12
        elif price < ma5:
            score -= 5

        # 趋势斜率：MA20近5日变化
        if n >= 25:
            ma20_prev = np.mean(close[-25:-5])
            slope = (ma20 - ma20_prev) / ma20_prev if ma20_prev > 0 else 0
            score += np.clip(slope * 500, -15, 15)

        # MACD 方向
        if n >= 35:
            ema12 = pd.Series(close).ewm(span=12, adjust=False).mean().values
            ema26 = pd.Series(close).ewm(span=26, adjust=False).mean().values
            dif = ema12 - ema26
            dea = pd.Series(dif).ewm(span=9, adjust=False).mean().values
            hist = dif[-1] - dea[-1]
            hist_prev = dif[-2] - dea[-2] if n >= 36 else 0
            if hist > 0 and hist > hist_prev:
                score += 10
            elif hist > 0:
                score += 5
            elif hist < 0 and hist < hist_prev:
                score -= 10
            elif hist < 0:
                score -= 5

        return np.clip(score, 0, 100)

    def _dim_momentum(self, close: np.ndarray) -> float:
        """动量维度：多周期涨幅 + 加速度 + RSI（0-100）"""
        n = len(close)
        if n < 30:
            return 50.0

        score = 50.0

        # 多周期收益率
        ret5 = close[-1] / close[-6] - 1 if n >= 6 else 0
        ret10 = close[-1] / close[-11] - 1 if n >= 11 else 0
        ret20 = close[-1] / close[-21] - 1 if n >= 21 else 0

        # 短期动量
        if ret5 > 0.05:
            score += 12
        elif ret5 > 0.02:
            score += 8
        elif ret5 > 0:
            score += 3
        elif ret5 < -0.05:
            score -= 12
        elif ret5 < -0.02:
            score -= 8
        elif ret5 < 0:
            score -= 3

        # 动量加速度：短期年化 vs 中期年化
        accel = ret5 * 50 - ret20 * 12.5  # 各自年化后比较
        score += np.clip(accel * 10, -15, 15)

        # RSI(14) 位置
        rsi = self._rsi(close, 14)
        if 40 < rsi < 60:
            score += 5      # 中性区域，有空间
        elif 55 < rsi < 70:
            score += 10     # 强势但未超买
        elif rsi >= 70:
            score += 2      # 可能超买
        elif 30 < rsi <= 40:
            score -= 5
        elif rsi <= 30:
            score += 5      # 超卖可能反弹

        return np.clip(score, 0, 100)

    def _dim_volume(self, close: np.ndarray,
                    vol: np.ndarray = None) -> float:
        """量价维度：量价配合 + OBV趋势 + 量比（0-100）"""
        if vol is None or len(vol) < 30:
            return 50.0

        n = len(vol)
        score = 50.0

        avg5 = np.mean(vol[-5:])
        avg20 = np.mean(vol[-20:]) if n >= 20 else np.mean(vol)
        avg60 = np.mean(vol[-60:]) if n >= 60 else avg20

        # 量比：近5日均量 / 近20日均量
        if avg20 > 0:
            vol_ratio = avg5 / avg20
            if vol_ratio > 2.0:
                score += 15
            elif vol_ratio > 1.3:
                score += 10
            elif vol_ratio > 0.8:
                score += 0
            elif vol_ratio < 0.5:
                score -= 10

        # 量价配合：上涨放量 or 下跌缩量 → 健康
        if n >= 10:
            recent_close = close[-10:]
            recent_vol = vol[-10:]
            up_days_vol = []
            down_days_vol = []
            for i in range(1, len(recent_close)):
                if recent_close[i] > recent_close[i - 1]:
                    up_days_vol.append(recent_vol[i])
                elif recent_close[i] < recent_close[i - 1]:
                    down_days_vol.append(recent_vol[i])

            if up_days_vol and down_days_vol:
                avg_up_vol = np.mean(up_days_vol)
                avg_down_vol = np.mean(down_days_vol)
                if avg_up_vol > avg_down_vol * 1.3:
                    score += 15     # 上涨放量下跌缩量，健康
                elif avg_up_vol < avg_down_vol * 0.8:
                    score -= 15     # 下跌放量上涨缩量，不健康

        # OBV趋势：近20日 OBV 方向
        if n >= 30:
            obv = np.zeros(n)
            for i in range(1, n):
                if close[i] > close[i - 1]:
                    obv[i] = obv[i - 1] + vol[i]
                elif close[i] < close[i - 1]:
                    obv[i] = obv[i - 1] - vol[i]
                else:
                    obv[i] = obv[i - 1]

            obv20_slope = (obv[-1] - obv[-20]) / max(abs(obv[-20]), 1)
            if obv20_slope > 0.1:
                score += 10
            elif obv20_slope < -0.1:
                score -= 10

        return np.clip(score, 0, 100)

    def _dim_volatility(self, close: np.ndarray,
                        high: np.ndarray, low: np.ndarray) -> float:
        """波动维度：ATR + 布林%B + 波动收缩程度（0-100）"""
        n = len(close)
        if n < 30:
            return 50.0

        score = 50.0

        # 布林带 %B 位置
        ma20 = np.mean(close[-20:])
        std20 = np.std(close[-20:], ddof=1)
        if std20 > 0:
            upper = ma20 + 2 * std20
            lower = ma20 - 2 * std20
            bw = upper - lower
            pct_b = (close[-1] - lower) / bw if bw > 0 else 0.5

            if 0.3 < pct_b < 0.7:
                score += 10     # 中间区域，风险可控
            elif pct_b >= 0.9:
                score -= 5      # 接近上轨
            elif pct_b <= 0.1:
                score += 5      # 接近下轨，可能反弹

        # 波动率收缩（Squeeze）：布林带宽度 vs 近60日平均
        if n >= 60:
            bb_widths = []
            for i in range(max(0, n - 60), n):
                start = max(0, i - 19)
                w_close = close[start:i + 1]
                if len(w_close) >= 10:
                    w_std = np.std(w_close, ddof=1)
                    w_ma = np.mean(w_close)
                    if w_ma > 0:
                        bb_widths.append(4 * w_std / w_ma)

            if bb_widths and bb_widths[-1] > 0:
                avg_bw = np.mean(bb_widths)
                curr_bw = bb_widths[-1]
                squeeze_ratio = curr_bw / avg_bw
                if squeeze_ratio < 0.6:
                    score += 15     # 波动极度收缩 → 蓄势突破
                elif squeeze_ratio < 0.8:
                    score += 8
                elif squeeze_ratio > 1.5:
                    score -= 10     # 波动放大 → 风险高

        # ATR 绝对水平
        atr = self._calc_atr(close, high, low, 14)
        atr_pct = atr / close[-1] if close[-1] > 0 else 0
        if atr_pct > 0.05:
            score -= 10
        elif atr_pct < 0.015:
            score += 5

        return np.clip(score, 0, 100)

    def _dim_pattern(self, close: np.ndarray, high: np.ndarray,
                     low: np.ndarray, open_: np.ndarray) -> float:
        """形态维度：支撑阻力位 + K线形态 + 关键均线位置（0-100）"""
        n = len(close)
        if n < 30:
            return 50.0

        score = 50.0
        price = close[-1]

        # 支撑阻力位距离
        lookback = min(60, n)
        recent_high = np.max(high[-lookback:])
        recent_low = np.min(low[-lookback:])
        rng = recent_high - recent_low
        if rng > 0:
            pos_in_range = (price - recent_low) / rng
            if pos_in_range < 0.2:
                score += 15     # 接近支撑位
            elif pos_in_range > 0.8:
                score -= 5      # 接近阻力位
            elif 0.4 < pos_in_range < 0.6:
                score += 5      # 中间位置

        # K线形态识别（最近3根K线）
        if n >= 3:
            # 锤子线（长下影、小实体、在低位）
            body = abs(close[-1] - open_[-1])
            lower_shadow = min(close[-1], open_[-1]) - low[-1]
            upper_shadow = high[-1] - max(close[-1], open_[-1])
            total_range = high[-1] - low[-1]

            if total_range > 0:
                if lower_shadow > body * 2 and upper_shadow < body * 0.5:
                    if price < np.mean(close[-20:]):
                        score += 12     # 低位锤子线

                # 看涨吞没
                if (close[-2] < open_[-2] and close[-1] > open_[-1]
                        and close[-1] > open_[-2] and open_[-1] < close[-2]):
                    score += 10

                # 看跌吞没
                if (close[-2] > open_[-2] and close[-1] < open_[-1]
                        and close[-1] < open_[-2] and open_[-1] > close[-2]):
                    score -= 10

        # 关键均线（MA20/MA60）附近获得支撑
        ma20 = np.mean(close[-20:])
        ma60 = np.mean(close[-60:]) if n >= 60 else ma20
        dist_ma20 = (price - ma20) / ma20
        dist_ma60 = (price - ma60) / ma60

        if 0 < dist_ma20 < 0.02:
            score += 8      # 刚站上MA20
        elif -0.02 < dist_ma20 < 0:
            score += 5      # 回踩MA20（可能获得支撑）

        if 0 < dist_ma60 < 0.03:
            score += 5

        return np.clip(score, 0, 100)

    # ==================== 卖出检测 ====================

    def _check_sell(self, df: pd.DataFrame, idx: int,
                    mode: str, rs: RegimeState) -> float:
        """检查卖出条件，返回卖出紧迫度（0 = 不卖, >0 = 卖, 越大越紧急）"""
        if idx < 5:
            return 0.0

        close = df["close"].values[:idx + 1]
        high = df["high"].values[:idx + 1]
        vol = df["volume"].values[:idx + 1] if "volume" in df.columns else None

        sell_score = 0.0

        # 均线空头排列且MACD死叉
        if len(close) >= 30:
            ma5 = np.mean(close[-5:])
            ma10 = np.mean(close[-10:])
            ma20 = np.mean(close[-20:])
            if close[-1] < ma5 < ma10 < ma20:
                sell_score += 0.4

        # 放量长阴（单日跌 > 3% 且量放 1.5 倍）
        if len(close) >= 2 and vol is not None and len(vol) >= 21:
            daily_ret = close[-1] / close[-2] - 1
            avg_vol = np.mean(vol[-21:-1])
            if daily_ret < -0.03 and avg_vol > 0 and vol[-1] > avg_vol * 1.5:
                sell_score += 0.5

        # 熊市中条件更严格
        if mode == "bear":
            sell_score *= 1.3

        return sell_score

    # ==================== 辅助函数 ====================

    def _calc_signal_weight(self, score: float, mode: str) -> float:
        """根据评分和模式计算信号权重"""
        if mode == "bull":
            base = 0.8
            max_w = 1.0
        elif mode == "range":
            base = 0.5
            max_w = 0.7
        else:
            base = 0.3
            max_w = 0.5

        w = base + (score - 50) / 100 * 0.5
        return np.clip(w, 0.1, max_w)

    def _build_reason(self, detail: dict, mode: str, rs: RegimeState) -> str:
        mode_cn = {"bull": "进攻", "range": "均衡", "bear": "防御"}.get(mode, mode)
        parts = [f"{mode_cn}模式"]
        parts.append(f"综合{detail['total']}")
        best_dim = max(
            [(detail["trend"], "趋势"), (detail["momentum"], "动量"),
             (detail["volume"], "量价"), (detail["pattern"], "形态")],
            key=lambda x: x[0],
        )
        parts.append(f"{best_dim[1]}突出({best_dim[0]})")
        parts.append(f"市场{rs.regime.value}({rs.score:+.2f})")
        return " | ".join(parts)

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
    def _calc_atr(close: np.ndarray, high: np.ndarray,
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
