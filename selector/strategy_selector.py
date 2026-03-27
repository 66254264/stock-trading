"""
策略选择器 - 核心模块
指数衰减评估 + 触发式再平衡 + 策略相关性惩罚
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Tuple
from strategies.base import BaseStrategy, StrategyMetrics


class StrategySelector:
    """
    自适应策略选择器 v2

    改进：
    1. 指数衰减加权评估 — 近期表现权重更高（半衰期10天）
    2. 触发式再平衡 — 策略表现偏离阈值时立即触发，而非固定周期
    3. 策略相关性惩罚 — 高相关策略共享权重上限
    """

    def __init__(
        self,
        evaluation_window: int = 60,
        rebalance_interval: int = 20,
        min_weight: float = 0.0,
        max_weight: float = 0.6,
        risk_free_rate: float = 0.02,
    ):
        self.eval_window = evaluation_window
        self.rebalance_interval = rebalance_interval
        self.min_weight = min_weight
        self.max_weight = max_weight
        self.risk_free_rate = risk_free_rate
        self.half_life = 10
        self.drift_threshold = 0.15

        self.weight_history: List[dict] = []
        self.score_history: List[dict] = []
        self._last_rebalance_day: int = -999

    def _exponential_decay_weights(self, n: int) -> np.ndarray:
        """生成指数衰减权重序列，最新的数据权重最大"""
        decay = np.log(2) / self.half_life
        w = np.exp(-decay * np.arange(n)[::-1])
        return w / w.sum()

    def evaluate_strategies(
        self,
        strategies: List[BaseStrategy],
        equity_curves: Dict[str, pd.Series],
    ) -> Dict[str, StrategyMetrics]:
        """评估所有策略的绩效（指数衰减加权）"""
        metrics = {}
        for s in strategies:
            name = s.name
            if name in equity_curves and not equity_curves[name].empty:
                curve = equity_curves[name].iloc[-self.eval_window:]
                if len(curve) >= 10:
                    m = s.calculate_metrics(curve, risk_free_rate=self.risk_free_rate)

                    # 指数衰减加权 Sharpe
                    daily_ret = curve.pct_change().dropna()
                    if len(daily_ret) >= 5:
                        decay_w = self._exponential_decay_weights(len(daily_ret))
                        weighted_mean = np.average(daily_ret.values, weights=decay_w)
                        weighted_var = np.average((daily_ret.values - weighted_mean) ** 2, weights=decay_w)
                        weighted_std = np.sqrt(weighted_var) * np.sqrt(250)
                        if weighted_std > 0.001:
                            m.sharpe_ratio = (weighted_mean * 250 - self.risk_free_rate) / weighted_std

                    metrics[name] = m
        return metrics

    def _calc_correlation_penalty(
        self,
        equity_curves: Dict[str, pd.Series],
        names: List[str],
    ) -> Dict[str, float]:
        """
        计算策略间相关性惩罚
        高相关的策略权重被惩罚（乘以 < 1 的系数）
        """
        penalties = {n: 1.0 for n in names}
        if len(names) < 2:
            return penalties

        returns = {}
        for name in names:
            if name in equity_curves and not equity_curves[name].empty:
                ret = equity_curves[name].pct_change().dropna()
                if len(ret) >= 10:
                    returns[name] = ret.iloc[-self.eval_window:]

        if len(returns) < 2:
            return penalties

        ret_df = pd.DataFrame(returns)
        corr_matrix = ret_df.corr()

        for name in names:
            if name not in corr_matrix.columns:
                continue
            high_corr_count = 0
            for other in names:
                if other == name or other not in corr_matrix.columns:
                    continue
                c = abs(corr_matrix.loc[name, other])
                if c > 0.7:
                    high_corr_count += 1
            if high_corr_count > 0:
                penalties[name] = max(0.3, 1.0 - high_corr_count * 0.15)

        return penalties

    def calculate_weights(
        self,
        metrics: Dict[str, StrategyMetrics],
        prev_weights: Dict[str, float] = None,
        equity_curves: Dict[str, pd.Series] = None,
    ) -> Dict[str, float]:
        """
        指数衰减评分 + 相关性惩罚 + softmax 权重分配
        """
        if not metrics:
            return {}

        names = list(metrics.keys())

        raw_scores = {}
        for name, m in metrics.items():
            base = m.score
            vol_penalty = max(0, m.volatility - 0.3) * 10
            raw_scores[name] = max(0, base - vol_penalty)

        momentum_bonus = {}
        if prev_weights and self.score_history:
            last_scores = self.score_history[-1] if self.score_history else {}
            for name in raw_scores:
                prev_score = last_scores.get(name, raw_scores[name])
                delta = raw_scores[name] - prev_score
                momentum_bonus[name] = max(0, delta) * 5

        # 相关性惩罚
        corr_penalties = {n: 1.0 for n in names}
        if equity_curves:
            corr_penalties = self._calc_correlation_penalty(equity_curves, names)

        scores = np.array([
            (raw_scores.get(n, 0) + momentum_bonus.get(n, 0)) * corr_penalties.get(n, 1.0)
            for n in names
        ])

        if scores.max() == scores.min():
            weights = {n: 1.0 / len(names) for n in names}
        else:
            temperature = 1.5
            exp_scores = np.exp((scores - scores.max()) / temperature)
            softmax = exp_scores / exp_scores.sum()
            weights = {names[i]: float(softmax[i]) for i in range(len(names))}

        constrained = {}
        for name, w in weights.items():
            constrained[name] = np.clip(w, self.min_weight, self.max_weight)

        total = sum(constrained.values())
        if total > 0:
            constrained = {n: w / total for n, w in constrained.items()}

        self.score_history.append(raw_scores)
        self.weight_history.append(constrained.copy())

        return constrained

    def should_rebalance(self, current_day: int) -> bool:
        """
        触发式再平衡：
        1. 固定周期（每 N 天）必定再平衡
        2. 策略评分漂移超过阈值时提前触发
        """
        if current_day - self._last_rebalance_day >= self.rebalance_interval:
            self._last_rebalance_day = current_day
            return True

        if len(self.score_history) >= 2:
            curr = self.score_history[-1]
            prev = self.score_history[-2]
            for name in curr:
                if name in prev and prev[name] > 0:
                    drift = abs(curr[name] - prev[name]) / max(prev[name], 1)
                    if drift > self.drift_threshold:
                        self._last_rebalance_day = current_day
                        return True

        return False

    def get_weight_history_df(self) -> pd.DataFrame:
        if not self.weight_history:
            return pd.DataFrame()
        return pd.DataFrame(self.weight_history)

    def get_selection_report(self, weights: Dict[str, float],
                              metrics: Dict[str, StrategyMetrics]) -> dict:
        report = {
            "selected_strategies": [],
            "excluded_strategies": [],
            "total_strategies": len(metrics),
        }
        for name, w in sorted(weights.items(), key=lambda x: -x[1]):
            m = metrics.get(name)
            entry = {
                "name": name,
                "weight": round(w, 4),
                "weight_pct": f"{w * 100:.1f}%",
            }
            if m:
                entry.update({
                    "sharpe": round(m.sharpe_ratio, 3),
                    "annual_return": f"{m.annual_return * 100:.2f}%",
                    "max_drawdown": f"{m.max_drawdown * 100:.2f}%",
                    "score": round(m.score, 2),
                })
            if w > 0.01:
                report["selected_strategies"].append(entry)
            else:
                report["excluded_strategies"].append(entry)
        return report
