"""
回测引擎 v3 - 集成动态风控
凯利公式 + 回撤熔断 + 波动率自适应 + 大盘择时
ATR自适应止损 + 移动止盈 + 分层信号决策 + 信号过滤
"""

import warnings
import numpy as np
warnings.filterwarnings('ignore', category=RuntimeWarning)
np.seterr(all='ignore')

import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Tuple
from strategies.base import BaseStrategy, Signal, SignalFilter
from selector.strategy_selector import StrategySelector
from engine.a_share_rules import AShareRules, SlippageModel
from engine.risk_manager import DynamicRiskManager, RiskLevel
from strategies.market_timing import MarketTimingStrategy, MarketRegime
import config


@dataclass
class Position:
    code: str
    shares: int
    avg_cost: float
    buy_date: pd.Timestamp
    buy_price: float = 0.0
    current_price: float = 0.0
    strategy: str = ""
    highest_price: float = 0.0
    atr_at_entry: float = 0.0
    trailing_active: bool = False

    def __post_init__(self):
        if self.highest_price == 0:
            self.highest_price = self.buy_price

    @property
    def market_value(self) -> float:
        return self.shares * self.current_price

    @property
    def pnl_pct(self) -> float:
        if self.avg_cost == 0:
            return 0
        return (self.current_price - self.avg_cost) / self.avg_cost


@dataclass
class Trade:
    code: str
    buy_date: pd.Timestamp
    sell_date: pd.Timestamp
    buy_price: float
    sell_price: float
    shares: int
    pnl: float
    pnl_pct: float
    holding_days: int
    strategy: str


class BacktestEngineV3:
    """回测引擎 v3 - 全功能版"""

    def __init__(self, initial_capital: float = None, enable_risk: bool = True):
        cfg = config.BACKTEST
        self.initial_capital = initial_capital or cfg["initial_capital"]
        self.commission_rate = cfg["commission_rate"]
        self.stamp_tax_rate = cfg["stamp_tax_rate"]

        self.cash = self.initial_capital
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.equity_curve = []
        self.risk_log = []

        # 风控系统
        self.enable_risk = enable_risk
        self.risk_mgr = DynamicRiskManager() if enable_risk else None

        # 统计
        self.rejected_buys = 0
        self.rejected_sells = 0
        self.stop_loss_count = 0
        self.risk_block_count = 0     # 风控阻止的交易
        self.melt_down_count = 0      # 熔断触发次数

    def _commission(self, amt: float) -> float:
        return max(amt * self.commission_rate, 5.0)

    def _stamp_tax(self, amt: float) -> float:
        return amt * self.stamp_tax_rate

    @property
    def total_value(self) -> float:
        return self.cash + sum(p.market_value for p in self.positions.values())

    @property
    def position_ratio(self) -> float:
        if self.total_value == 0:
            return 0
        return sum(p.market_value for p in self.positions.values()) / self.total_value

    def buy(self, code, date, row, prev_row=None, weight=1.0, strategy_name="",
            win_rate=0.4, avg_win=0.03, avg_loss=0.02,
            atr_value: float = 0.0) -> Tuple[bool, str]:
        """买入（集成风控 + 记录ATR用于自适应止损）"""
        can_buy, reason = AShareRules.can_buy(row, prev_row, code)
        if not can_buy:
            self.rejected_buys += 1
            return False, reason

        if code in self.positions:
            return False, "已持有"

        if self.enable_risk and self.risk_mgr:
            effective_weight = self.risk_mgr.get_trade_size(weight, win_rate, avg_win, avg_loss)

            if self.risk_mgr.state.level == RiskLevel.HALT:
                self.risk_block_count += 1
                return False, f"风控熔断: {self.risk_mgr.state.halt_reason}"

            if self.position_ratio >= self.risk_mgr.state.position_limit:
                self.risk_block_count += 1
                return False, f"风控: 仓位已达上限({self.risk_mgr.state.position_limit*100:.0f}%)"
        else:
            effective_weight = weight

        slippage = SlippageModel.estimate_slippage(
            volume=row.get("volume", 100000),
            amount=row.get("amount", 1e8),
            turnover=row.get("turnover", 2.0),
            amplitude=row.get("amplitude", 3.0),
            is_buy=True,
        )
        exec_price = row["close"] * (1 + slippage)

        max_pos = self.total_value * effective_weight
        buy_amount = min(max_pos, self.cash * 0.95)
        if buy_amount < 1000:
            return False, "资金不足"

        shares = int(buy_amount / exec_price / 100) * 100
        if shares <= 0:
            return False, "股数为0"

        actual = shares * exec_price
        comm = self._commission(actual)
        total = actual + comm
        if total > self.cash:
            return False, "余额不足"

        self.cash -= total
        self.positions[code] = Position(
            code=code, shares=shares, avg_cost=exec_price,
            buy_date=date, buy_price=exec_price,
            current_price=exec_price, strategy=strategy_name,
            highest_price=exec_price,
            atr_at_entry=atr_value,
        )
        return True, "买入成功"

    def sell(self, code, date, row, prev_row=None, strategy_name="") -> Tuple[bool, str]:
        """卖出"""
        if code not in self.positions:
            return False, "未持有"

        pos = self.positions[code]
        can_sell, reason = AShareRules.can_sell(row, prev_row, pos.buy_date, date, code)
        if not can_sell:
            self.rejected_sells += 1
            return False, reason

        slippage = SlippageModel.estimate_slippage(
            volume=row.get("volume", 100000),
            amount=row.get("amount", 1e8),
            turnover=row.get("turnover", 2.0),
            amplitude=row.get("amplitude", 3.0),
            is_buy=False,
        )
        exec_price = row["close"] * (1 - slippage)
        actual = pos.shares * exec_price
        comm = self._commission(actual)
        tax = self._stamp_tax(actual)
        net = actual - comm - tax

        pnl = net - pos.shares * pos.avg_cost
        days = (date - pos.buy_date).days

        self.trades.append(Trade(
            code=code, buy_date=pos.buy_date, sell_date=date,
            buy_price=pos.avg_cost, sell_price=exec_price,
            shares=pos.shares, pnl=pnl,
            pnl_pct=pnl / (pos.shares * pos.avg_cost),
            holding_days=days, strategy=strategy_name or pos.strategy,
        ))

        self.cash += net
        del self.positions[code]
        return True, "卖出成功"

    def force_sell_all(self, date, date_rows, prev_rows, reason="风控熔断"):
        """强制清仓"""
        for code in list(self.positions.keys()):
            row = date_rows.get(code)
            prev = prev_rows.get(code)
            if row is not None:
                ok, _ = self.sell(code, date, row, prev, reason)
                if ok:
                    self.melt_down_count += 1

    def update_prices(self, date, prices):
        for code, pos in self.positions.items():
            if code in prices:
                pos.current_price = prices[code]

    def record_daily(self, date):
        # 更新风控状态
        risk_info = {}
        if self.enable_risk and self.risk_mgr:
            risk_state = self.risk_mgr.update(self.total_value, date)
            risk_info = {
                "level": risk_state.level.value,
                "drawdown": risk_state.current_drawdown,
                "position_limit": risk_state.position_limit,
            }

        self.equity_curve.append({
            "date": date,
            "total_value": self.total_value,
            "cash": self.cash,
            "position_ratio": self.position_ratio,
            "position_count": len(self.positions),
            **risk_info,
        })

    def get_equity_series(self) -> pd.Series:
        if not self.equity_curve:
            return pd.Series()
        df = pd.DataFrame(self.equity_curve)
        return pd.Series(df["total_value"].values, index=df["date"])

    def get_trades_df(self) -> pd.DataFrame:
        if not self.trades:
            return pd.DataFrame()
        return pd.DataFrame([{
            "代码": t.code,
            "买入日期": t.buy_date.strftime("%Y-%m-%d"),
            "卖出日期": t.sell_date.strftime("%Y-%m-%d"),
            "买入价": round(t.buy_price, 3),
            "卖出价": round(t.sell_price, 3),
            "股数": t.shares,
            "盈亏": round(t.pnl, 2),
            "收益率": f"{t.pnl_pct * 100:.2f}%",
            "持仓天数": t.holding_days,
            "策略": t.strategy,
        } for t in self.trades])

    def get_summary(self) -> dict:
        equity = self.get_equity_series()
        if equity.empty:
            return {"error": "无数据"}

        total_ret = (equity.iloc[-1] / equity.iloc[0]) - 1
        days = len(equity)
        years = days / 250
        daily_ret = equity.pct_change().dropna()
        annual_ret = (1 + total_ret) ** (1 / max(years, 0.01)) - 1
        vol = daily_ret.std() * np.sqrt(250) if not daily_ret.empty else 0
        sharpe = (annual_ret - 0.02) / max(vol, 0.001)
        cummax = equity.cummax()
        dd = (equity - cummax) / cummax
        max_dd = abs(dd.min())
        calmar = annual_ret / max(max_dd, 0.001)

        wins = [t for t in self.trades if t.pnl > 0]
        losses = [t for t in self.trades if t.pnl <= 0]
        n = len(self.trades)
        wr = len(wins) / max(n, 1)
        avg_win = np.mean([t.pnl for t in wins]) if wins else 0
        avg_loss = abs(np.mean([t.pnl for t in losses])) if losses else 0.001

        result = {
            "初始资金": f"¥{self.initial_capital:,.0f}",
            "最终权益": f"¥{equity.iloc[-1]:,.0f}",
            "总收益率": f"{total_ret * 100:.2f}%",
            "年化收益率": f"{annual_ret * 100:.2f}%",
            "夏普比率": round(sharpe, 3),
            "Calmar比率": round(calmar, 3),
            "最大回撤": f"{max_dd * 100:.2f}%",
            "波动率": f"{vol * 100:.2f}%",
            "总交易次数": n,
            "胜率": f"{wr * 100:.1f}%",
            "盈亏比": round(avg_win / avg_loss, 2),
            "盈利笔数": len(wins),
            "亏损笔数": len(losses),
            "平均持仓天数": round(np.mean([t.holding_days for t in self.trades]), 1) if self.trades else 0,
            "交易天数": days,
            "涨跌停拒绝买入": self.rejected_buys,
            "跌停拒绝卖出": self.rejected_sells,
            "止损触发": self.stop_loss_count,
        }

        if self.enable_risk:
            result["风控阻止交易"] = self.risk_block_count
            result["熔断触发次数"] = self.melt_down_count
            if self.risk_mgr:
                risk_report = self.risk_mgr.get_risk_report()
                result.update(risk_report)

        return result


class MultiStrategyBacktestV3:
    """多策略组合回测 v3 — 集成信号过滤 + ATR止损 + 分层决策"""

    def __init__(self, strategies: List[BaseStrategy], enable_risk: bool = True,
                 market_timing: MarketTimingStrategy = None):
        self.strategies = strategies
        self.enable_risk = enable_risk
        self.market_timing = market_timing

        self.selector = StrategySelector(**config.SELECTOR)
        self.engine = BacktestEngineV3(enable_risk=enable_risk)

        self.strategy_engines: Dict[str, BacktestEngineV3] = {
            s.name: BacktestEngineV3(enable_risk=False) for s in strategies
        }
        self.strategy_equity: Dict[str, pd.Series] = {}
        n = len(strategies) if strategies else 1
        self.current_weights: Dict[str, float] = {s.name: 1.0 / n for s in strategies}
        self.weight_log: List[dict] = []
        self.risk_events: List[dict] = []

        # 信号过滤器
        filter_cfg = getattr(config, "SIGNAL_FILTER", {})
        self.signal_filter = SignalFilter(
            trend_ma=filter_cfg.get("trend_ma", 60),
            vol_ma=filter_cfg.get("vol_ma", 20),
            vol_threshold=filter_cfg.get("vol_threshold", 0.50),
        )
        self.min_filter_score = filter_cfg.get("min_score", 0.5)

        # 止损配置
        self.stop_cfg = getattr(config, "STOP_LOSS", {})

    @staticmethod
    def _calc_atr(df: pd.DataFrame, period: int = 14) -> float:
        """计算当前ATR"""
        if len(df) < period + 1:
            return 0.0
        high = df["high"].iloc[-period:]
        low = df["low"].iloc[-period:]
        prev_close = df["close"].iloc[-period - 1:-1]
        tr_vals = np.maximum(
            high.values - low.values,
            np.maximum(
                np.abs(high.values - prev_close.values),
                np.abs(low.values - prev_close.values)
            )
        )
        return float(np.mean(tr_vals))

    def _adaptive_stop_check(self, pos: Position, row, date: pd.Timestamp) -> Tuple[bool, str]:
        """
        自适应止损系统 v2 — ATR动态止损 + 阶梯式移动止盈 + 时间止损 + 保本止损
        改进：ATR止损根据持仓时间动态收紧，移动止盈根据盈利幅度调整回撤容忍度
        """
        atr = pos.atr_at_entry
        price = pos.current_price
        cost = pos.avg_cost
        days_held = (date - pos.buy_date).days

        atr_mult = self.stop_cfg.get("atr_multiplier", 2.5)
        trailing_start_atr = self.stop_cfg.get("trailing_start_atr", 2.0)
        trailing_step = self.stop_cfg.get("trailing_step_ratio", 0.8)
        breakeven_thresh = self.stop_cfg.get("breakeven_threshold", 0.08)
        time_stop_days = self.stop_cfg.get("time_stop_days", 30)
        max_stop_pct = self.stop_cfg.get("max_stop_pct", 0.10)

        # ATR 止损（持仓前3天给予额外缓冲，避免入场波动导致误止损）
        if atr > 0:
            if days_held <= 3:
                effective_mult = atr_mult * 1.3
            else:
                effective_mult = atr_mult
            atr_stop_distance = effective_mult * atr
            atr_stop_pct = atr_stop_distance / cost
            stop_pct = min(atr_stop_pct, max_stop_pct)
        else:
            stop_pct = max_stop_pct

        # 1. 保本止损：盈利超过阈值后止损线上移到成本价+1%
        if pos.pnl_pct >= breakeven_thresh:
            if price <= cost * 1.01:
                return True, f"保本止损(最高盈利{pos.pnl_pct*100:.1f}%回落至成本)"

        # 2. 阶梯式移动止盈（盈利越多，容忍回撤越少）
        if atr > 0 and (price - cost) >= trailing_start_atr * atr:
            pos.trailing_active = True
        if pos.trailing_active and atr > 0:
            gain_from_high = (pos.highest_price - cost) / cost if cost > 0 else 0
            if gain_from_high > 0.20:
                effective_step = trailing_step * 0.6
            elif gain_from_high > 0.10:
                effective_step = trailing_step * 0.8
            else:
                effective_step = trailing_step
            trailing_stop_price = pos.highest_price - effective_step * atr
            if price <= trailing_stop_price:
                return True, f"移动止盈(高点{pos.highest_price:.2f}回撤至{price:.2f})"

        # 3. ATR 动态止损
        if pos.pnl_pct <= -stop_pct:
            return True, f"ATR止损({stop_pct*100:.1f}%)"

        # 4. 时间止损：持仓超过N天且亏损超过2%才触发（轻微亏损继续持有）
        if days_held >= time_stop_days and pos.pnl_pct <= -0.02:
            return True, f"时间止损({days_held}天,亏损{pos.pnl_pct*100:.1f}%)"

        return False, ""

    def run(self, stock_data: Dict[str, pd.DataFrame],
            start_date: str = None, end_date: str = None) -> Tuple[pd.Series, dict]:

        enriched_data = {}
        for code, df in stock_data.items():
            enriched_data[code] = AShareRules.add_rule_flags(df, code)

        all_dates = set()
        for df in enriched_data.values():
            all_dates.update(df["date"].unique())
        dates = sorted(all_dates)

        if start_date:
            dates = [d for d in dates if d >= pd.Timestamp(start_date)]
        if end_date:
            dates = [d for d in dates if d <= pd.Timestamp(end_date)]

        warmup = 60
        trading_dates = dates[warmup:]

        index_data = None
        if self.market_timing:
            from data.data_provider import get_index_daily
            idx_start = dates[0].strftime("%Y%m%d") if dates else start_date
            idx_end = dates[-1].strftime("%Y%m%d") if dates else end_date
            index_data = get_index_daily("000300", idx_start, idx_end)

        print(f"回测 v3: {trading_dates[0].strftime('%Y-%m-%d')} ~ {trading_dates[-1].strftime('%Y-%m-%d')}")
        print(f"交易日: {len(trading_dates)} | 策略: {len(self.strategies)} | 风控: {'开启' if self.enable_risk else '关闭'}")

        atr_period = self.stop_cfg.get("atr_period", 14)

        for i, date in enumerate(trading_dates):
            date_rows = {}
            date_prices = {}
            for code, df in enriched_data.items():
                row = df[df["date"] == date]
                if not row.empty:
                    date_rows[code] = row.iloc[0]
                    date_prices[code] = float(row.iloc[0]["close"])

            prev_rows = {}
            for code, df in enriched_data.items():
                prev = df[df["date"] < date]
                if not prev.empty:
                    prev_rows[code] = prev.iloc[-1]

            self.engine.update_prices(date, date_prices)
            for se in self.strategy_engines.values():
                se.update_prices(date, date_prices)

            # 更新持仓最高价
            for code, pos in self.engine.positions.items():
                if pos.current_price > pos.highest_price:
                    pos.highest_price = pos.current_price

            # 大盘择时
            if self.market_timing and index_data is not None and not index_data.empty:
                regime = self.market_timing.judge_regime(index_data, date)
                if self.engine.risk_mgr:
                    self.engine.risk_mgr.state.market_regime = regime
                    if regime == MarketRegime.BEAR:
                        self.engine.risk_mgr.state.position_limit = min(
                            self.engine.risk_mgr.state.position_limit, 0.2)
                    elif regime == MarketRegime.BULL:
                        if self.engine.risk_mgr.state.level == RiskLevel.NORMAL:
                            self.engine.risk_mgr.state.position_limit = max(
                                self.engine.risk_mgr.state.position_limit, 0.7)

            # 风控熔断检查
            if self.enable_risk and self.engine.risk_mgr:
                if self.engine.risk_mgr.state.level == RiskLevel.HALT:
                    self.engine.force_sell_all(date, date_rows, prev_rows)
                    self.risk_events.append({
                        "date": date, "event": "熔断",
                        "reason": self.engine.risk_mgr.state.halt_reason,
                    })

            available_data = {}
            for code, df in enriched_data.items():
                avail = df[df["date"] <= date]
                if len(avail) >= 60:
                    available_data[code] = avail

            # 策略信号
            all_signals = {}
            for s in self.strategies:
                signals = s.generate_signals(available_data, date)
                all_signals[s.name] = signals

                se = self.strategy_engines[s.name]
                for sig in signals:
                    row = date_rows.get(sig.code)
                    prev = prev_rows.get(sig.code)
                    if row is None:
                        continue
                    if sig.direction == 1:
                        se.buy(sig.code, date, row, prev, sig.weight, s.name)
                    elif sig.direction == -1:
                        se.sell(sig.code, date, row, prev, s.name)
                se.record_daily(date)

            # 策略选择器（触发式再平衡）
            if self.selector.should_rebalance(i):
                for name, se in self.strategy_engines.items():
                    self.strategy_equity[name] = se.get_equity_series()
                metrics = self.selector.evaluate_strategies(self.strategies, self.strategy_equity)
                self.current_weights = self.selector.calculate_weights(
                    metrics, self.current_weights, self.strategy_equity)
                self.weight_log.append({"date": date, "day": i, "weights": self.current_weights.copy()})

            # ===== 模块B: 自适应止损 =====
            stopped_codes = set()
            for code in list(self.engine.positions.keys()):
                row = date_rows.get(code)
                prev = prev_rows.get(code)
                if row is None or prev is None:
                    continue
                pos = self.engine.positions[code]
                should_stop, stop_reason = self._adaptive_stop_check(pos, row, date)
                if should_stop:
                    ok, _ = self.engine.sell(code, date, row, prev, stop_reason)
                    if ok:
                        self.engine.stop_loss_count += 1
                        stopped_codes.add(code)

            # ===== 模块C: 分层信号决策 + 模块A: 信号过滤 =====
            # 收集所有信号，按 strategy_type 分组
            stock_trend_signals: Dict[str, List[tuple]] = {}
            stock_revert_signals: Dict[str, List[tuple]] = {}

            for s in self.strategies:
                s_weight = self.current_weights.get(s.name, 0)
                if s_weight < 0.01:
                    continue
                for sig in all_signals.get(s.name, []):
                    entry = (sig.direction, s_weight, sig.weight,
                             s.name, sig.confidence, sig.strategy_type)
                    target = stock_trend_signals if sig.strategy_type == "trend" else stock_revert_signals
                    if sig.code not in target:
                        target[sig.code] = []
                    target[sig.code].append(entry)

            all_codes = set(stock_trend_signals.keys()) | set(stock_revert_signals.keys())
            for code in all_codes:
                if code in stopped_codes:
                    continue
                row = date_rows.get(code)
                prev = prev_rows.get(code)
                if row is None:
                    continue

                trend_sigs = stock_trend_signals.get(code, [])
                revert_sigs = stock_revert_signals.get(code, [])

                # 趋势策略加权投票 (confidence * strategy_weight)
                trend_buy = sum(sw * conf for d, sw, sigw, s, conf, st in trend_sigs if d == 1)
                trend_sell = sum(sw * conf for d, sw, sigw, s, conf, st in trend_sigs if d == -1)

                # 反转策略加权投票
                revert_buy = sum(sw * conf for d, sw, sigw, s, conf, st in revert_sigs if d == 1)
                revert_sell = sum(sw * conf for d, sw, sigw, s, conf, st in revert_sigs if d == -1)

                all_sigs = trend_sigs + revert_sigs
                num_buy = sum(1 for d, *_ in all_sigs if d == 1)

                # 分层决策逻辑
                final_direction = 0
                position_scale = 1.0

                # 趋势策略一致看空 → 立即卖出（最高优先级）
                if trend_sell > 0 and trend_buy == 0:
                    final_direction = -1
                    position_scale = 1.0
                # 趋势看多 + 反转不看空 → 强买入
                elif trend_buy > 0 and trend_buy > trend_sell and revert_sell == 0:
                    final_direction = 1
                    position_scale = 1.0
                # 趋势分歧 + 反转看多 → 弱买入
                elif revert_buy > 0 and revert_buy > revert_sell and trend_sell <= trend_buy:
                    final_direction = 1
                    position_scale = 0.6
                # 卖出投票总体大于买入
                elif (trend_sell + revert_sell) > (trend_buy + revert_buy) and (trend_sell + revert_sell) > 0:
                    final_direction = -1
                    position_scale = 1.0
                # 买入投票占优
                elif (trend_buy + revert_buy) > (trend_sell + revert_sell) and (trend_buy + revert_buy) > 0:
                    final_direction = 1
                    position_scale = 0.8

                if final_direction == 0:
                    continue

                if final_direction == 1:
                    # 信号过滤器评分
                    df_avail = available_data.get(code)
                    if df_avail is not None:
                        filter_score = self.signal_filter.score_buy_signal(
                            code, df_avail, date, num_buy_strategies=num_buy)
                        if filter_score < self.min_filter_score:
                            continue
                        position_scale *= min(filter_score, 1.5)

                    # 选择最佳信号的权重和策略
                    buy_entries = [(sigw * conf, s, conf) for d, sw, sigw, s, conf, st in all_sigs if d == 1]
                    if not buy_entries:
                        continue
                    buy_entries.sort(key=lambda x: -x[0])
                    best_sig_weight = buy_entries[0][0]
                    best_strategy = buy_entries[0][1]
                    final_weight = min(1.0, best_sig_weight * position_scale)

                    se = self.strategy_engines.get(best_strategy)
                    if se and se.trades and len(se.trades) >= 5:
                        wins = [t for t in se.trades if t.pnl > 0]
                        wr = len(wins) / len(se.trades)
                        avg_w = np.mean([t.pnl_pct for t in wins]) if wins else 0.03
                        avg_l = abs(np.mean([t.pnl_pct for t in se.trades if t.pnl <= 0])) if se.trades else 0.02
                        if wr < 0.2 and len(se.trades) >= 10:
                            continue
                    else:
                        wr, avg_w, avg_l = 0.4, 0.03, 0.02

                    # 计算ATR用于止损
                    atr_val = 0.0
                    df_avail = available_data.get(code)
                    if df_avail is not None:
                        atr_val = self._calc_atr(df_avail, atr_period)

                    self.engine.buy(code, date, row, prev, final_weight,
                                    best_strategy, wr, avg_w, avg_l, atr_val)

                elif final_direction == -1:
                    sell_entries = [s for d, sw, sigw, s, conf, st in all_sigs if d == -1]
                    best_strategy = sell_entries[0] if sell_entries else ""
                    self.engine.sell(code, date, row, prev, best_strategy)

            self.engine.record_daily(date)

        summary = self.engine.get_summary()
        summary["策略权重"] = self.current_weights
        if self.risk_events:
            summary["风控事件数"] = len(self.risk_events)
        return self.engine.get_equity_series(), summary
