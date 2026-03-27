"""
Walk-Forward / 滚动回测 过拟合检测 v2
正确方法：每个窗口用完整历史数据回测，但只对比测试窗口内的表现
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Callable
from dataclasses import dataclass


@dataclass
class WFWindow:
    train_start: pd.Timestamp
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    train_sharpe: float = 0.0
    test_sharpe: float = 0.0
    train_return: float = 0.0
    test_return: float = 0.0
    train_drawdown: float = 0.0
    test_drawdown: float = 0.0
    is_overfit: bool = False


@dataclass
class WFReport:
    windows: List[WFWindow]
    overall_score: float
    overfit_ratio: float
    is_overfit: bool
    stability_score: float
    oos_sharpe: float
    is_sharpe: float
    degradation: float
    details: str = ""


class WalkForwardAnalyzer:
    """
    正确的Walk-Forward分析：
    每个窗口传入完整数据，回测引擎自然会产生热身期
    然后从权益曲线中提取训练期和测试期各自的表现进行对比
    """

    def __init__(
        self,
        train_window: int = 250,   # 训练期 ~1年交易日
        test_window: int = 60,     # 测试期 ~3月交易日
        step_size: int = None,
        min_windows: int = 2,
    ):
        self.train_window = train_window
        self.test_window = test_window
        self.step_size = step_size or test_window
        self.min_windows = min_windows

    def analyze(
        self,
        backtest_func: Callable,
        stock_data: Dict[str, pd.DataFrame],
        start_date: str,
        end_date: str,
    ) -> WFReport:
        """
        执行分析。
        backtest_func(data, start, end) -> (equity_series, summary_dict)
        equity_series的index是日期，values是权益
        """

        start = pd.Timestamp(start_date)
        end = pd.Timestamp(end_date)

        # 生成窗口边界
        windows = []
        cursor = start + pd.Timedelta(days=int(self.train_window * 1.5))
        while True:
            train_start = start
            train_end = cursor
            test_start = cursor
            test_end = cursor + pd.Timedelta(days=int(self.test_window * 1.5))
            if test_end > end:
                break
            windows.append((train_start, train_end, test_start, test_end))
            cursor += pd.Timedelta(days=int(self.step_size * 1.5))

        if len(windows) < self.min_windows:
            return WFReport(
                windows=[], overall_score=0, overfit_ratio=1.0,
                is_overfit=True, stability_score=0,
                oos_sharpe=0, is_sharpe=0, degradation=1.0,
                details=f"Data insufficient: need {self.min_windows} windows, got {len(windows)}",
            )

        results = []

        # 也跑一次全局回测，拿到完整权益曲线做对比
        print("Running global backtest for WF analysis...")
        try:
            full_equity, full_summary = backtest_func(stock_data, start_date, end_date)
        except Exception as e:
            return WFReport(
                windows=[], overall_score=0, overfit_ratio=1.0,
                is_overfit=True, stability_score=0,
                oos_sharpe=0, is_sharpe=0, degradation=1.0,
                details=f"Global backtest failed: {e}",
            )

        for i, (ts, te, vs, ve) in enumerate(windows):
            te_ts = pd.Timestamp(te)
            vs_ts = pd.Timestamp(vs)
            ve_ts = pd.Timestamp(ve)

            # 从完整权益曲线中截取训练期和测试期
            train_eq = full_equity[(full_equity.index >= ts) & (full_equity.index <= te_ts)]
            test_eq = full_equity[(full_equity.index >= vs_ts) & (full_equity.index <= ve_ts)]

            train_sharpe = self._calc_sharpe(train_eq)
            test_sharpe = self._calc_sharpe(test_eq)
            train_ret = self._calc_return(train_eq)
            test_ret = self._calc_return(test_eq)
            train_dd = self._calc_drawdown(train_eq)
            test_dd = self._calc_drawdown(test_eq)

            # 判断过拟合
            is_overfit = False
            if train_sharpe > 0.5 and test_sharpe < 0:
                is_overfit = True
            elif train_sharpe > 0 and test_sharpe < -0.5:
                is_overfit = True

            w = WFWindow(
                train_start=ts, train_end=te_ts,
                test_start=vs_ts, test_end=ve_ts,
                train_sharpe=train_sharpe, test_sharpe=test_sharpe,
                train_return=train_ret, test_return=test_ret,
                train_drawdown=train_dd, test_drawdown=test_dd,
                is_overfit=is_overfit,
            )
            results.append(w)

            ts_str = ts.strftime('%Y-%m-%d')
            te_str = te_ts.strftime('%Y-%m-%d')
            vs_str = vs_ts.strftime('%Y-%m-%d')
            ve_str = ve_ts.strftime('%Y-%m-%d')
            flag = " [OVERFIT]" if is_overfit else ""
            print(f"  WF {i+1}/{len(windows)}: "
                  f"Train {ts_str}~{te_str} Sharpe={train_sharpe:.2f} Ret={train_ret*100:.1f}% | "
                  f"Test {vs_str}~{ve_str} Sharpe={test_sharpe:.2f} Ret={test_ret*100:.1f}%{flag}")

        # 汇总
        valid = [r for r in results if len(train_eq) > 10 and len(test_eq) > 10]
        if not valid:
            return WFReport(
                windows=results, overall_score=0, overfit_ratio=1.0,
                is_overfit=True, stability_score=0,
                oos_sharpe=0, is_sharpe=0, degradation=1.0,
                details="No valid windows",
            )

        is_sharpes = [r.train_sharpe for r in valid]
        oos_sharpes = [r.test_sharpe for r in valid]
        overfit_count = sum(1 for r in valid if r.is_overfit)
        overfit_ratio = overfit_count / len(valid)

        avg_is = np.mean(is_sharpes)
        avg_oos = np.mean(oos_sharpes)
        degradation = (avg_is - avg_oos) / max(abs(avg_is), 0.01) if avg_is != 0 else 0

        oos_std = np.std(oos_sharpes) if len(oos_sharpes) > 1 else 1.0
        stability = max(0, 100 - oos_std * 40)

        oos_score = max(0, avg_oos * 25)
        overfit_penalty = overfit_ratio * 50
        overall = max(0, min(100, oos_score + stability * 0.3 - overfit_penalty))

        is_overfit = overfit_ratio > 0.5

        details = (
            f"Walk-Forward Analysis Report / Walk-Forward分析报告\n"
            f"{'='*50}\n"
            f"Windows analyzed / 分析窗口数: {len(valid)}\n"
            f"Avg In-Sample Sharpe / 平均样本内夏普:  {avg_is:.3f}\n"
            f"Avg Out-of-Sample Sharpe / 平均样本外夏普: {avg_oos:.3f}\n"
            f"Performance degradation / 表现衰减: {degradation*100:.1f}%\n"
            f"Overfit windows / 过拟合窗口: {overfit_count}/{len(valid)} ({overfit_ratio*100:.0f}%)\n"
            f"Stability score / 稳定性评分: {stability:.1f}/100\n"
            f"Overall score / 综合评分: {overall:.1f}/100\n"
            f"\n"
            f"Verdict / 结论:\n"
            + ("  严重过拟合 - 策略不可用\n  Severe overfitting - Strategy is unusable\n  Recommendation: Abandon this strategy set. Try fundamentally different approaches."
               if is_overfit and overfit_ratio > 0.7
               else "  中度过拟合 - 谨慎使用\n  Moderate overfitting - Use with caution\n  Recommendation: Reduce strategy complexity, add more diverse alpha sources."
               if is_overfit
               else "  策略相对稳健\n  Strategy looks robust\n  Recommendation: Proceed with paper trading and gradual capital allocation.")
        )

        return WFReport(
            windows=results,
            overall_score=overall,
            overfit_ratio=overfit_ratio,
            is_overfit=is_overfit,
            stability_score=stability,
            oos_sharpe=avg_oos,
            is_sharpe=avg_is,
            degradation=degradation,
            details=details,
        )

    @staticmethod
    def _calc_sharpe(equity: pd.Series, rf: float = 0.02) -> float:
        if equity.empty or len(equity) < 5:
            return 0.0
        daily_ret = equity.pct_change().dropna()
        if daily_ret.empty or daily_ret.std() == 0:
            return 0.0
        annual_ret = (1 + daily_ret.mean()) ** 250 - 1
        annual_vol = daily_ret.std() * np.sqrt(250)
        return (annual_ret - rf) / annual_vol

    @staticmethod
    def _calc_return(equity: pd.Series) -> float:
        if equity.empty or len(equity) < 2:
            return 0.0
        return (equity.iloc[-1] / equity.iloc[0]) - 1

    @staticmethod
    def _calc_drawdown(equity: pd.Series) -> float:
        if equity.empty or len(equity) < 2:
            return 0.0
        cummax = equity.cummax()
        dd = (equity - cummax) / cummax
        return abs(dd.min())
