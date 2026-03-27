"""
动态风控系统 v3
凯利公式 | 回撤熔断 | 波动率自适应 | 相关性监控 | 大盘择时
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum


class RiskLevel(Enum):
    NORMAL = "normal"        # 正常
    CAUTION = "caution"      # 警戒
    DANGER = "danger"        # 危险
    HALT = "halt"            # 熔断


@dataclass
class RiskState:
    """当前风控状态"""
    level: RiskLevel = RiskLevel.NORMAL
    current_drawdown: float = 0.0        # 当前回撤
    peak_equity: float = 0.0             # 历史最高权益
    daily_volatility: float = 0.0        # 近期波动率
    position_limit: float = 0.9          # 当前仓位上限
    market_regime: str = "neutral"       # 市场状态
    halt_reason: str = ""                # 熔断原因


class DynamicRiskManager:
    """
    动态风控管理器

    职责：
    1. 根据凯利公式计算最优仓位
    2. 监控回撤，触发熔断
    3. 根据波动率调整仓位
    4. 监控持仓相关性
    5. 根据大盘状态调整整体仓位
    """

    def __init__(
        self,
        # 回撤熔断
        drawdown_caution: float = 0.08,    # 8%回撤进入警戒
        drawdown_danger: float = 0.12,     # 12%回撤进入危险
        drawdown_halt: float = 0.15,       # 15%回撤触发熔断
        # 波动率
        vol_lookback: int = 20,            # 波动率计算窗口
        vol_target: float = 0.15,          # 目标年化波动率 15%
        # 凯利
        kelly_fraction: float = 0.25,      # 凯利系数缩减（保守用1/4 Kelly）
        kelly_lookback: int = 60,          # 凯利计算窗口
        # 相关性
        corr_lookback: int = 60,           # 相关性计算窗口
        max_corr_exposure: float = 0.6,    # 高相关持仓占比上限
    ):
        self.dd_caution = drawdown_caution
        self.dd_danger = drawdown_danger
        self.dd_halt = drawdown_halt
        self.vol_lookback = vol_lookback
        self.vol_target = vol_target
        self.kelly_fraction = kelly_fraction
        self.kelly_lookback = kelly_lookback
        self.corr_lookback = corr_lookback
        self.max_corr_exposure = max_corr_exposure

        self.state = RiskState()
        self._equity_history: List[float] = []
        self._daily_returns: List[float] = []

    def update(self, current_equity: float, date: pd.Timestamp = None) -> RiskState:
        """更新风控状态（每日调用）"""
        self._equity_history.append(current_equity)

        # 更新峰值
        if current_equity > self.state.peak_equity:
            self.state.peak_equity = current_equity

        # 计算当前回撤
        if self.state.peak_equity > 0:
            self.state.current_drawdown = (self.state.peak_equity - current_equity) / self.state.peak_equity

        # 计算日收益率
        if len(self._equity_history) >= 2:
            prev = self._equity_history[-2]
            curr = self._equity_history[-1]
            if prev > 0:
                daily_ret = (curr / prev) - 1
                self._daily_returns.append(daily_ret)

        # 计算波动率（用全部日收益，空仓零收益也是真实波动）
        if len(self._daily_returns) >= self.vol_lookback:
            recent = self._daily_returns[-self.vol_lookback:]
            self.state.daily_volatility = float(np.std(recent, ddof=1) * np.sqrt(250))
        elif len(self._daily_returns) >= 10:
            self.state.daily_volatility = float(np.std(self._daily_returns, ddof=1) * np.sqrt(250))
        else:
            self.state.daily_volatility = 0.0

        if np.isnan(self.state.daily_volatility) or np.isinf(self.state.daily_volatility):
            self.state.daily_volatility = 0.0

        # 判断风控等级（含自动恢复）
        dd = self.state.current_drawdown
        prev_level = self.state.level

        if dd >= self.dd_halt:
            self.state.level = RiskLevel.HALT
            self.state.halt_reason = f"回撤{dd*100:.1f}%触发熔断"
            self.state.position_limit = 0.0
        elif dd >= self.dd_danger:
            self.state.level = RiskLevel.DANGER
            self.state.position_limit = 0.2
        elif dd >= self.dd_caution:
            self.state.level = RiskLevel.CAUTION
            self.state.position_limit = 0.5
        else:
            self.state.level = RiskLevel.NORMAL
            self.state.halt_reason = ""

            # 回撤恢复后，逐步恢复仓位
            if prev_level in (RiskLevel.HALT, RiskLevel.DANGER, RiskLevel.CAUTION):
                # 刚从限制状态恢复，先给50%
                self.state.position_limit = 0.5
            else:
                # 正常状态：用波动率计算
                self.state.position_limit = self._calc_position_limit()

        return self.state

    def _calc_position_limit(self) -> float:
        """根据波动率计算仓位上限"""
        if self.state.daily_volatility <= 0.01:
            # 波动率太低（基本空仓），不限制
            return 0.9

        # 波动率越高，仓位越低
        vol_ratio = self.vol_target / self.state.daily_volatility
        limit = np.clip(vol_ratio, 0.3, 0.95)
        return limit

    def kelly_position(
        self,
        win_rate: float,
        avg_win: float,
        avg_loss: float,
    ) -> float:
        """
        凯利公式计算最优仓位
        f* = (p * b - q) / b
        其中 p = 胜率, q = 败率, b = 盈亏比
        """
        if avg_loss <= 0 or win_rate <= 0 or win_rate >= 1:
            return 0.1  # 默认最小仓位

        b = avg_win / abs(avg_loss)  # 盈亏比
        p = win_rate
        q = 1 - win_rate

        kelly = (p * b - q) / b

        # 应用缩减系数（保守）
        kelly = kelly * self.kelly_fraction

        # 约束在合理范围
        kelly = np.clip(kelly, 0.0, 0.5)

        return kelly

    def get_trade_size(
        self,
        signal_weight: float,
        win_rate: float = 0.45,
        avg_win: float = 0.04,
        avg_loss: float = 0.02,
    ) -> float:
        """
        综合计算单笔交易仓位
        各约束独立取最小值，而非连乘（连乘会导致仓位极低）
        """
        kelly = self.kelly_position(win_rate, avg_win, avg_loss)
        kelly = max(kelly, 0.05)

        # 各约束独立，取最小值作为最终仓位
        candidates = [
            signal_weight,
            kelly,
            self.state.position_limit,
        ]
        size = min(candidates)

        size = np.clip(size, 0.0, 0.25)

        return size

    def correlation_check(
        self,
        positions: Dict[str, pd.Series],
    ) -> Dict[str, float]:
        """
        检查持仓相关性，返回建议调整因子
        高相关的持仓组合在一起会被削减
        """
        if len(positions) < 2:
            return {code: 1.0 for code in positions}

        codes = list(positions.keys())
        returns = {}
        for code in codes:
            series = positions[code]
            if len(series) >= self.corr_lookback:
                returns[code] = series.pct_change().dropna().iloc[-self.corr_lookback:]
            else:
                returns[code] = pd.Series()

        # 构建收益率矩阵
        ret_df = pd.DataFrame(returns)
        if ret_df.empty or ret_df.shape[1] < 2:
            return {code: 1.0 for code in codes}

        corr_matrix = ret_df.corr()

        # 计算每只股票的平均相关性
        adjustments = {}
        for code in codes:
            if code in corr_matrix.columns:
                # 去掉自身后的平均相关性
                other_corrs = corr_matrix[code].drop(code, errors="ignore")
                avg_corr = other_corrs.mean() if not other_corrs.empty else 0

                # 高相关性 → 削减权重
                if avg_corr > 0.7:
                    adjustments[code] = 0.5
                elif avg_corr > 0.5:
                    adjustments[code] = 0.7
                else:
                    adjustments[code] = 1.0
            else:
                adjustments[code] = 1.0

        return adjustments

    def get_risk_report(self) -> dict:
        """生成风控报告"""
        level_names = {
            RiskLevel.NORMAL: "正常 / Normal",
            RiskLevel.CAUTION: "警戒 / Caution",
            RiskLevel.DANGER: "危险 / Danger",
            RiskLevel.HALT: "熔断 / Halt",
        }

        return {
            "风控等级": level_names.get(self.state.level, "未知"),
            "当前回撤": f"{self.state.current_drawdown*100:.2f}%",
            "历史峰值": f"{self.state.peak_equity:,.0f}",
            "年化波动率": f"{self.state.daily_volatility*100:.2f}%",
            "仓位上限": f"{self.state.position_limit*100:.1f}%",
            "市场状态": self.state.market_regime,
            "熔断原因": self.state.halt_reason or "无",
        }
