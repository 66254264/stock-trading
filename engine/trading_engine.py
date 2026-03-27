"""
实时交易引擎 — 从回测模式升级为持续运行模式
复用现有策略、风控、A股规则，对接 Broker 抽象层

运行模式：
  paper  — 模拟盘（用实盘数据 + PaperBroker 虚拟撮合）
  live   — 实盘（接 EasyTrader，需人工确认启用）
"""

import json
import os
import sys
import time
import logging
import threading
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from strategies.base import BaseStrategy, Signal, SignalFilter
from selector.strategy_selector import StrategySelector
from engine.risk_manager import DynamicRiskManager, RiskLevel
from engine.a_share_rules import SlippageModel
from strategies.market_timing import MarketTimingStrategy, MarketRegime
from broker.base import BrokerBase, OrderSide, OrderStatus
from broker.paper_broker import PaperBroker
from data.realtime_feed import (
    RealtimeDataFeed, TencentDataSource, FallbackDataSource,
    get_market_state, MarketState, is_trading_time,
)
from data.data_provider import get_stock_daily, get_index_daily
from monitor.trade_logger import TradeLogger
from monitor.alert import AlertManager, AlertType, AlertLevel
from monitor.health_check import HealthChecker, PauseReason

logger = logging.getLogger("quant.engine")


class TradingEngine:
    """
    实时交易引擎

    核心职责：
    1. 管理交易生命周期（启动 → 运行 → 暂停 → 恢复 → 停止）
    2. 协调数据馈送、策略信号、风控、下单等模块
    3. 盘中实时监控，收盘后自动汇总
    """

    def __init__(
        self,
        strategies: List[BaseStrategy],
        stock_codes: List[str],
        broker: BrokerBase = None,
        market_timing: MarketTimingStrategy = None,
        trading_config: dict = None,
        alert_config: dict = None,
    ):
        self._state_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state"
        )
        os.makedirs(self._state_dir, exist_ok=True)

        self.strategies = strategies
        self.stock_codes = list(stock_codes)
        self._strategy_keys: List[str] = []
        self.market_timing = market_timing or MarketTimingStrategy(20, 60, 120)

        # 配置
        t_cfg = trading_config or getattr(config, "TRADING", {})
        a_cfg = alert_config or getattr(config, "ALERT", {})
        self.mode = t_cfg.get("mode", "paper")
        self.poll_interval = t_cfg.get("poll_interval", 30)

        # Broker
        if broker:
            self.broker = broker
        elif self.mode == "live":
            from broker.easytrader_broker import EasyTraderBroker
            self.broker = EasyTraderBroker()
        else:
            self.broker = PaperBroker()

        # 监控模块
        self.trade_logger = TradeLogger()
        self.alert_mgr = AlertManager(a_cfg)
        self.health_checker = HealthChecker(t_cfg)

        # 风控
        self.risk_mgr = DynamicRiskManager()
        self._prev_risk_level = RiskLevel.NORMAL

        # 策略选择器
        sel_cfg = getattr(config, "SELECTOR", {})
        self.selector = StrategySelector(**sel_cfg)
        n = len(strategies) if strategies else 1
        self.current_weights = {s.name: 1.0 / n for s in strategies}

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

        # 数据馈送（腾讯行情为主，AKShare降级备用）
        # 监控列表 = 用户股票池 ∪ 当前持仓，确保持仓股票有实时行情
        feed_codes = list(dict.fromkeys(
            stock_codes + list(self.broker.get_positions().keys())
        ))
        self.data_feed = RealtimeDataFeed(
            codes=feed_codes,
            data_source=FallbackDataSource(),
            poll_interval=self.poll_interval,
            on_data=self._on_realtime_data,
            on_error=self._on_data_error,
        )

        # 历史数据缓存（策略需要）
        self._history_cache: Dict[str, pd.DataFrame] = {}
        self._last_history_update = ""

        # 运行控制
        self._running = False
        self._loop_count = 0
        self._today_str = ""
        self._daily_trades_count = 0
        self._market_closed_handled = False

        # 持仓追踪（用于止损等）
        self._position_highest: Dict[str, float] = {}
        self._position_atr: Dict[str, float] = {}
        self._position_buy_date: Dict[str, str] = {}

    # ======================== 生命周期管理 ========================

    def start(self):
        """启动交易引擎"""
        can_trade, reason = self.health_checker.check_can_trade()
        if not can_trade:
            logger.error(f"引擎无法启动: {reason}")
            self.alert_mgr.alert(
                AlertType.ENGINE_PAUSED, "引擎启动失败", reason, AlertLevel.DANGER
            )
            return False

        logger.info("=" * 60)
        logger.info(f"交易引擎启动 | 模式: {self.mode} | 策略: {len(self.strategies)} | 股票: {len(self.stock_codes)}")
        logger.info(f"Broker: {self.broker.get_broker_name()}")
        logger.info("=" * 60)

        self._load_history_data()
        self._init_daily()

        self._running = True
        self.data_feed.start()

        self.alert_mgr.alert(
            AlertType.ENGINE_RESUMED, "交易引擎已启动",
            f"模式: {self.mode}\n策略数: {len(self.strategies)}\n监控股票: {', '.join(self.stock_codes)}",
            AlertLevel.INFO, force=True,
        )

        self._main_loop()
        return True

    def stop(self):
        """停止交易引擎"""
        logger.info("交易引擎停止中...")
        self._running = False
        self.data_feed.stop()
        self._save_daily_summary()
        logger.info("交易引擎已停止")

    def pause(self, reason: str = "手动暂停"):
        """暂停交易"""
        self.health_checker.pause(reason)
        self.alert_mgr.alert_engine_paused(reason)

    def resume(self, confirm: bool = False):
        """恢复交易"""
        result = self.health_checker.resume(confirm)
        if not result.get("error"):
            self.alert_mgr.alert(
                AlertType.ENGINE_RESUMED, "交易引擎已恢复",
                f"之前暂停原因: {result.get('previous_reason', '')}",
                AlertLevel.INFO, force=True,
            )
        return result

    # ======================== 主循环 ========================

    def _main_loop(self):
        """主循环：轮询检查市场状态并执行交易决策"""
        logger.info("进入主循环")

        while self._running:
            try:
                self._check_new_day()
                state = get_market_state()

                if state == MarketState.CLOSED:
                    if not self._market_closed_handled and self._today_str == date.today().isoformat():
                        self._on_market_close()
                        self._market_closed_handled = True
                    time.sleep(60)
                    continue

                if state == MarketState.LUNCH_BREAK:
                    time.sleep(30)
                    continue

                if state == MarketState.PRE_OPEN:
                    time.sleep(10)
                    continue

                # 交易时段
                time.sleep(self.poll_interval)

            except KeyboardInterrupt:
                logger.info("收到中断信号，停止引擎")
                self.stop()
                break
            except Exception as e:
                logger.error(f"主循环异常: {e}", exc_info=True)
                if self.health_checker.handle_system_error(e):
                    self.alert_mgr.alert_system_error(e)
                    break
                time.sleep(10)

    def _check_new_day(self):
        """检查是否进入新交易日"""
        today = date.today().isoformat()
        if self._today_str != today:
            self._today_str = today
            self._market_closed_handled = False
            self._init_daily()

    def _init_daily(self):
        """每日初始化"""
        balance = self.broker.get_balance()
        equity = balance.get("total", 0)
        self.health_checker.new_trading_day(equity)
        self._daily_trades_count = 0

        self._load_history_data()
        self._update_strategy_weights()

        logger.info(f"每日初始化完成 | 权益: ¥{equity:,.0f}")

    # ======================== 数据回调 ========================

    def _on_realtime_data(self, data: Dict[str, dict]):
        """实时行情数据回调 — 核心决策流程"""
        if not self._running:
            return

        can_trade, reason = self.health_checker.check_can_trade()

        self._loop_count += 1

        try:
            # 1. 更新持仓市值 + 实时行情数据
            if isinstance(self.broker, PaperBroker):
                for code, pos in self.broker.positions.items():
                    rt = data.get(code)
                    if rt:
                        pos.update_realtime(rt)

            # 2. 更新风控状态
            balance = self.broker.get_balance()
            equity = balance.get("total", 0)
            self.risk_mgr.update(equity)

            # 3. 风控等级变化报警
            curr_level = self.risk_mgr.state.level
            if curr_level != self._prev_risk_level:
                self.alert_mgr.alert_risk_change(
                    self._prev_risk_level.value, curr_level.value,
                    f"回撤: {self.risk_mgr.state.current_drawdown*100:.2f}%\n仓位上限: {self.risk_mgr.state.position_limit*100:.0f}%"
                )
                self._prev_risk_level = curr_level

                self.trade_logger.log_risk_event("level_change", {
                    "new_level": curr_level.value,
                    "drawdown": self.risk_mgr.state.current_drawdown,
                    "position_limit": self.risk_mgr.state.position_limit,
                })

            # 4. 风控熔断检查
            if curr_level == RiskLevel.HALT:
                self._handle_meltdown(data)
                self.health_checker.check_risk_meltdown("halt")
                return

            # 5. 日亏损检查
            ok, loss_pct = self.health_checker.check_daily_loss(equity)
            if not ok:
                self.alert_mgr.alert_daily_loss(loss_pct, self.health_checker.max_daily_loss)
                return

            # 6. 暂停状态则只监控不交易
            if not can_trade:
                if self._loop_count % 10 == 0:
                    logger.info(f"监控中(暂停): 权益=¥{equity:,.0f} 回撤={self.risk_mgr.state.current_drawdown*100:.2f}%")
                return

            # 7. 大盘择时
            self._update_market_regime()

            # 8. 止损检查
            self._check_stop_loss(data)

            # 9. 策略信号生成与交易执行
            self._generate_and_execute_signals(data)

            # 10. 定期持仓快照
            if self._loop_count % 20 == 0:
                positions = {code: pos.to_dict() for code, pos in self.broker.get_positions().items()}
                self.trade_logger.log_position_snapshot(positions, balance)

        except Exception as e:
            logger.error(f"交易决策异常: {e}", exc_info=True)
            if self.health_checker.handle_system_error(e):
                self.alert_mgr.alert_system_error(e)

    def _on_data_error(self, error: Exception):
        """数据源错误回调"""
        stats = self.data_feed.stats
        consecutive = stats.get("consecutive_errors", 0)
        self.alert_mgr.alert_data_failure(str(error), consecutive)
        self.health_checker.check_data_health(consecutive)

    # ======================== 核心交易逻辑 ========================

    def _generate_and_execute_signals(self, realtime_data: Dict[str, dict]):
        """策略信号生成 → 聚合 → 过滤 → 下单"""

        today = pd.Timestamp(datetime.now().date())
        available_data = self._build_available_data(realtime_data)

        if not available_data:
            return

        # 生成信号
        all_signals: Dict[str, List[Signal]] = {}
        for s in self.strategies:
            try:
                signals = s.generate_signals(available_data, today)
                all_signals[s.name] = signals
            except Exception as e:
                logger.error(f"策略 {s.name} 信号生成失败: {e}")
                all_signals[s.name] = []

        # 记录信号日志
        signal_records = []
        for s_name, signals in all_signals.items():
            for sig in signals:
                signal_records.append({
                    "strategy": s_name,
                    "code": sig.code,
                    "direction": sig.direction,
                    "weight": sig.weight,
                    "confidence": sig.confidence,
                    "strategy_type": sig.strategy_type,
                    "reason": sig.reason,
                })
        if signal_records:
            self.trade_logger.log_signals_batch(signal_records)

        # 分层信号聚合（复用回测引擎的分层决策逻辑）
        stock_trend: Dict[str, list] = {}
        stock_revert: Dict[str, list] = {}

        for s in self.strategies:
            s_weight = self.current_weights.get(s.name, 0)
            if s_weight < 0.01:
                continue
            for sig in all_signals.get(s.name, []):
                entry = (sig.direction, s_weight, sig.weight,
                         s.name, sig.confidence, sig.strategy_type)
                target = stock_trend if sig.strategy_type == "trend" else stock_revert
                if sig.code not in target:
                    target[sig.code] = []
                target[sig.code].append(entry)

        all_codes = set(stock_trend.keys()) | set(stock_revert.keys())
        positions = self.broker.get_positions()

        for code in all_codes:
            trend_sigs = stock_trend.get(code, [])
            revert_sigs = stock_revert.get(code, [])

            trend_buy = sum(sw * conf for d, sw, sigw, s, conf, st in trend_sigs if d == 1)
            trend_sell = sum(sw * conf for d, sw, sigw, s, conf, st in trend_sigs if d == -1)
            revert_buy = sum(sw * conf for d, sw, sigw, s, conf, st in revert_sigs if d == 1)
            revert_sell = sum(sw * conf for d, sw, sigw, s, conf, st in revert_sigs if d == -1)

            all_sigs = trend_sigs + revert_sigs
            num_buy = sum(1 for d, *_ in all_sigs if d == 1)

            final_direction = 0
            position_scale = 1.0

            if trend_sell > 0 and trend_buy == 0:
                final_direction = -1
            elif trend_buy > 0 and trend_buy > trend_sell and revert_sell == 0:
                final_direction = 1
                position_scale = 1.0
            elif revert_buy > 0 and revert_buy > revert_sell and trend_sell <= trend_buy:
                final_direction = 1
                position_scale = 0.6
            elif (trend_sell + revert_sell) > (trend_buy + revert_buy) and (trend_sell + revert_sell) > 0:
                final_direction = -1
            elif (trend_buy + revert_buy) > (trend_sell + revert_sell) and (trend_buy + revert_buy) > 0:
                final_direction = 1
                position_scale = 0.8

            if final_direction == 0:
                continue

            rt = realtime_data.get(code, {})
            price = rt.get("price", 0)
            if price <= 0:
                continue

            if final_direction == 1 and code not in positions:
                if not self.health_checker.check_duplicate_signal(code):
                    continue

                # 信号过滤
                df_avail = available_data.get(code)
                if df_avail is not None:
                    filter_score = self.signal_filter.score_buy_signal(
                        code, df_avail, today, num_buy_strategies=num_buy)
                    if filter_score < self.min_filter_score:
                        continue
                    position_scale *= min(filter_score, 1.5)

                # 仓位计算
                buy_entries = [(sigw * conf, s) for d, sw, sigw, s, conf, st in all_sigs if d == 1]
                if not buy_entries:
                    continue
                buy_entries.sort(key=lambda x: -x[0])
                best_strategy = buy_entries[0][1]

                balance = self.broker.get_balance()
                available_cash = balance.get("available", 0)

                kelly_weight = self.risk_mgr.get_trade_size(position_scale * 0.25)
                buy_amount = min(
                    balance.get("total", 0) * kelly_weight,
                    available_cash * 0.95,
                )
                if buy_amount < 5000:
                    continue

                shares = int(buy_amount / price / 100) * 100
                if shares <= 0:
                    continue

                stock_name = rt.get("name", "")
                result = self.broker.buy(
                    code, price, shares, strategy=best_strategy,
                    volume=rt.get("volume", 100000),
                    amount=rt.get("amount", 1e8),
                    turnover=rt.get("turnover", 2.0),
                    amplitude=rt.get("amplitude", 3.0),
                )
                result.name = stock_name

                if result.status == OrderStatus.FILLED:
                    if code in self.broker.positions:
                        self.broker.positions[code].name = stock_name
                    self.trade_logger.log_order_result(result)
                    self.alert_mgr.alert_trade(result.to_dict())
                    self._daily_trades_count += 1
                    self._position_highest[code] = price
                    self._position_buy_date[code] = date.today().isoformat()
                    if df_avail is not None:
                        self._position_atr[code] = self._calc_atr(df_avail)
                    logger.info(f"买入成功: {code}({stock_name}) @ {result.executed_price:.2f} x {result.executed_shares}")
                else:
                    logger.info(f"买入被拒: {code} - {result.reject_reason}")

            elif final_direction == -1 and code in positions:
                pos = positions[code]
                stock_name = rt.get("name", "")
                result = self.broker.sell(
                    code, price, pos.shares, strategy=pos.strategy,
                    volume=rt.get("volume", 100000),
                    amount=rt.get("amount", 1e8),
                    turnover=rt.get("turnover", 2.0),
                    amplitude=rt.get("amplitude", 3.0),
                )
                result.name = stock_name

                if result.status == OrderStatus.FILLED:
                    self.trade_logger.log_order_result(result)
                    self.alert_mgr.alert_trade(result.to_dict())
                    self._daily_trades_count += 1
                    self._position_highest.pop(code, None)
                    self._position_atr.pop(code, None)
                    self._position_buy_date.pop(code, None)
                    logger.info(f"卖出成功: {code}({stock_name}) @ {result.executed_price:.2f} x {result.executed_shares}")
                else:
                    logger.info(f"卖出被拒: {code} - {result.reject_reason}")

    # ======================== 止损检查 ========================

    def _check_stop_loss(self, realtime_data: Dict[str, dict]):
        """自适应止损系统"""
        positions = self.broker.get_positions()
        atr_mult = self.stop_cfg.get("atr_multiplier", 2.0)
        trailing_start_atr = self.stop_cfg.get("trailing_start_atr", 1.5)
        trailing_step = self.stop_cfg.get("trailing_step_ratio", 0.5)
        breakeven_thresh = self.stop_cfg.get("breakeven_threshold", 0.06)
        time_stop_days = self.stop_cfg.get("time_stop_days", 20)
        max_stop_pct = self.stop_cfg.get("max_stop_pct", 0.08)

        for code, pos in positions.items():
            rt = realtime_data.get(code, {})
            price = rt.get("price", 0)
            if price <= 0:
                continue

            # 更新最高价
            highest = self._position_highest.get(code, pos.avg_cost)
            if price > highest:
                highest = price
                self._position_highest[code] = highest

            cost = pos.avg_cost
            pnl_pct = (price - cost) / cost if cost > 0 else 0
            atr = self._position_atr.get(code, 0)

            if atr > 0:
                stop_pct = min(atr_mult * atr / cost, max_stop_pct)
            else:
                stop_pct = max_stop_pct

            should_stop = False
            stop_reason = ""

            # 保本止损
            if pnl_pct >= breakeven_thresh and price <= cost * 1.005:
                should_stop = True
                stop_reason = f"保本止损(最高盈利{pnl_pct*100:.1f}%回落至成本)"

            # 移动止盈
            elif atr > 0 and (price - cost) >= trailing_start_atr * atr:
                trailing_stop = highest - trailing_step * atr
                if price <= trailing_stop:
                    should_stop = True
                    stop_reason = f"移动止盈(高点{highest:.2f}回撤至{price:.2f})"

            # ATR止损
            elif pnl_pct <= -stop_pct:
                should_stop = True
                stop_reason = f"ATR止损({stop_pct*100:.1f}%)"

            # 时间止损
            buy_date_str = self._position_buy_date.get(code, pos.buy_date)
            if buy_date_str:
                try:
                    buy_dt = datetime.fromisoformat(buy_date_str)
                    days_held = (datetime.now() - buy_dt).days
                    if days_held >= time_stop_days and pnl_pct <= 0:
                        should_stop = True
                        stop_reason = f"时间止损({days_held}天未盈利)"
                except (ValueError, TypeError):
                    pass

            if should_stop:
                result = self.broker.sell(
                    code, price, pos.shares, strategy=stop_reason,
                    volume=rt.get("volume", 100000),
                    amount=rt.get("amount", 1e8),
                )
                result.name = rt.get("name", "")
                if result.status == OrderStatus.FILLED:
                    self.trade_logger.log_order_result(result)
                    self.alert_mgr.alert_trade(result.to_dict())
                    self._position_highest.pop(code, None)
                    self._position_atr.pop(code, None)
                    self._position_buy_date.pop(code, None)
                    logger.warning(f"止损卖出: {code} - {stop_reason}")

                    self.trade_logger.log_risk_event("stop_loss", {
                        "code": code, "reason": stop_reason,
                        "price": price, "pnl_pct": round(pnl_pct, 4),
                    })

    def _handle_meltdown(self, data: Dict[str, dict]):
        """熔断处理：清仓所有持仓"""
        positions = self.broker.get_positions()
        if not positions:
            return

        summary_lines = []
        for code, pos in positions.items():
            rt = data.get(code, {})
            price = rt.get("price", pos.current_price)
            if price <= 0:
                continue

            result = self.broker.sell(code, price, pos.shares, strategy="风控熔断")
            result.name = rt.get("name", "")
            if result.status == OrderStatus.FILLED:
                self.trade_logger.log_order_result(result)
                summary_lines.append(f"- {code}: 卖出 {result.executed_shares}股 @ {result.executed_price:.2f}")

        reason = self.risk_mgr.state.halt_reason
        self.alert_mgr.alert_meltdown(reason, "\n".join(summary_lines))
        self.trade_logger.log_risk_event("meltdown", {
            "reason": reason,
            "cleared_positions": len(summary_lines),
        })

    # ======================== 辅助方法 ========================

    def _update_strategy_weights(self):
        """基于历史数据回测信号表现，动态计算策略权重

        对每个策略在每只股票上做历史信号回测：
        - 在历史数据的每个采样日生成信号
        - 跟踪买入信号后 N 天的收益作为策略表现
        - 综合信号胜率、平均收益、信号频率来评分
        - 使用 softmax 将评分转化为权重
        """
        if not self._history_cache or len(self._history_cache) < 2:
            logger.info("历史数据不足，使用均分权重")
            return

        try:
            scores: Dict[str, float] = {}
            details: Dict[str, dict] = {}

            for s in self.strategies:
                signal_returns = []
                total_signals = 0

                for code, df in self._history_cache.items():
                    close_col = "close" if "close" in df.columns else "收盘"
                    date_col = "date" if "date" in df.columns else None
                    if close_col not in df.columns or date_col is None or len(df) < 80:
                        continue

                    sample_indices = list(range(60, len(df) - 5, 3))
                    for idx in sample_indices:
                        window = df.iloc[max(0, idx - 120):idx + 1]
                        dt = df[date_col].iloc[idx]
                        try:
                            signals = s.generate_signals({code: window}, dt)
                        except Exception:
                            continue

                        for sig in signals:
                            if sig.code != code:
                                continue
                            total_signals += 1
                            fwd_ret = (df[close_col].iloc[min(idx + 3, len(df) - 1)]
                                       / df[close_col].iloc[idx]) - 1
                            if sig.direction == 1:
                                signal_returns.append(fwd_ret)
                            elif sig.direction == -1:
                                signal_returns.append(-fwd_ret)

                if total_signals < 5:
                    scores[s.name] = 0.5
                    details[s.name] = {"signals": total_signals, "win_rate": 0, "avg_ret": 0}
                    continue

                wins = sum(1 for r in signal_returns if r > 0)
                win_rate = wins / len(signal_returns) if signal_returns else 0
                avg_ret = np.mean(signal_returns) if signal_returns else 0
                freq_score = min(total_signals / 50.0, 1.0)

                score = (win_rate * 40 + (avg_ret * 100 + 5) * 4 + freq_score * 20)
                scores[s.name] = max(score, 0.1)
                details[s.name] = {
                    "signals": total_signals,
                    "win_rate": round(win_rate * 100, 1),
                    "avg_ret": round(avg_ret * 100, 2),
                }

            if len(scores) < 2:
                logger.info("策略评分数据不足，保持均分权重")
                return

            names = list(scores.keys())
            raw = np.array([scores[n] for n in names])

            if raw.max() - raw.min() < 0.01:
                logger.info("策略评分无显著差异，保持均分权重")
                return

            temperature = 15.0
            exp_s = np.exp((raw - raw.max()) / temperature)
            softmax = exp_s / exp_s.sum()

            min_w = self.selector.min_weight
            max_w = self.selector.max_weight
            weights = {}
            for i, n in enumerate(names):
                weights[n] = float(np.clip(softmax[i], min_w, max_w))
            total = sum(weights.values())
            weights = {n: w / total for n, w in weights.items()}

            self.current_weights = weights

            sorted_w = sorted(weights.items(), key=lambda x: -x[1])
            lines = []
            for n, w in sorted_w:
                d = details.get(n, {})
                lines.append(f"  {n}: {w*100:.1f}% (胜率{d.get('win_rate',0)}% 均收{d.get('avg_ret',0)}% 信号{d.get('signals',0)})")
            logger.info(f"策略权重动态更新:\n" + "\n".join(lines))

        except Exception as e:
            logger.warning(f"策略权重计算失败，保持当前权重: {e}")

    def _load_history_data(self):
        """加载历史数据（策略信号生成需要）"""
        today = date.today().isoformat()
        if self._last_history_update == today and self._history_cache:
            return

        logger.info("加载历史数据...")
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")

        for i, code in enumerate(self.stock_codes):
            try:
                if i > 0:
                    time.sleep(0.5)
                df = get_stock_daily(code, start_date, end_date)
                if not df.empty and len(df) >= 60:
                    self._history_cache[code] = df
            except Exception as e:
                logger.error(f"加载 {code} 历史数据失败: {e}")

        self._last_history_update = today
        logger.info(f"历史数据加载完成: {len(self._history_cache)}/{len(self.stock_codes)} 只股票")

    def _build_available_data(self, realtime_data: Dict[str, dict]) -> Dict[str, pd.DataFrame]:
        """构建策略可用数据（历史 + 当日实时行）"""
        result = {}
        today = pd.Timestamp(datetime.now().date())

        for code, hist_df in self._history_cache.items():
            df = hist_df.copy()

            rt = realtime_data.get(code)
            if rt and rt.get("price", 0) > 0:
                if df.empty or df["date"].max() < today:
                    today_row = pd.DataFrame([{
                        "date": today,
                        "open": rt.get("open", rt["price"]),
                        "high": rt.get("high", rt["price"]),
                        "low": rt.get("low", rt["price"]),
                        "close": rt["price"],
                        "volume": rt.get("volume", 0),
                        "amount": rt.get("amount", 0),
                        "turnover": rt.get("turnover", 0),
                        "pct_chg": rt.get("change_pct", 0),
                        "code": code,
                    }])
                    df = pd.concat([df, today_row], ignore_index=True)
                else:
                    mask = df["date"] == today
                    if mask.any():
                        idx = df.index[mask][0]
                        df.loc[idx, "close"] = rt["price"]
                        df.loc[idx, "high"] = max(df.loc[idx, "high"], rt.get("high", rt["price"]))
                        df.loc[idx, "low"] = min(df.loc[idx, "low"], rt.get("low", rt["price"]))
                        df.loc[idx, "volume"] = rt.get("volume", df.loc[idx, "volume"])

            if len(df) >= 60:
                result[code] = df

        return result

    def _update_market_regime(self):
        """更新大盘择时状态"""
        if not self.market_timing:
            return
        try:
            index_data = get_index_daily("000300")
            if index_data is not None and not index_data.empty:
                today = pd.Timestamp(datetime.now().date())
                regime = self.market_timing.judge_regime(index_data, today)
                self.risk_mgr.state.market_regime = regime
                if regime == MarketRegime.BEAR:
                    self.risk_mgr.state.position_limit = min(
                        self.risk_mgr.state.position_limit, 0.2)
                elif regime == MarketRegime.BULL:
                    if self.risk_mgr.state.level == RiskLevel.NORMAL:
                        self.risk_mgr.state.position_limit = max(
                            self.risk_mgr.state.position_limit, 0.7)
        except Exception as e:
            logger.error(f"大盘择时更新失败: {e}")

    @staticmethod
    def _calc_atr(df: pd.DataFrame, period: int = 14) -> float:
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

    def _on_market_close(self):
        """收盘后处理"""
        logger.info("收盘处理...")
        self._save_daily_summary()

    def _save_daily_summary(self):
        """保存每日汇总"""
        balance = self.broker.get_balance()
        positions = self.broker.get_positions()

        summary = {
            "date": date.today().isoformat(),
            "balance": balance,
            "position_count": len(positions),
            "daily_trades": self._daily_trades_count,
            "risk_level": self.risk_mgr.state.level.value,
            "drawdown": round(self.risk_mgr.state.current_drawdown, 4),
            "mode": self.mode,
        }
        self.trade_logger.log_daily_summary(summary)
        today_count = len(self.trade_logger.get_trades())
        logger.info(f"每日汇总: 权益=¥{balance.get('total', 0):,.0f} 持仓={len(positions)} 交易={today_count}")

    # ======================== 状态查询 ========================

    def get_status(self) -> dict:
        """获取引擎完整状态（供 Web API 调用）"""
        balance = self.broker.get_balance()
        positions = self.broker.get_positions()
        risk_report = self.risk_mgr.get_risk_report()

        return {
            "running": self._running,
            "mode": self.mode,
            "broker": self.broker.get_broker_name(),
            "balance": balance,
            "positions": {code: pos.to_dict() for code, pos in positions.items()},
            "position_count": len(positions),
            "risk": risk_report,
            "health": self.health_checker.get_health_report(),
            "data_feed": self.data_feed.stats,
            "strategy_weights": self.current_weights,
            "daily_trades": len(self.trade_logger.get_trades()),
            "loop_count": self._loop_count,
            "stock_codes": self.stock_codes,
            "strategy_names": [s.name for s in self.strategies],
            "strategy_keys": self._strategy_keys,
        }

    def get_today_trades(self) -> List[dict]:
        return self.trade_logger.get_trades()

    def get_alerts_history(self) -> List[dict]:
        return self.alert_mgr.history

    # ======================== 热更新接口 ========================

    def _user_config_path(self) -> str:
        return os.path.join(self._state_dir, "user_config.json")

    def _save_user_config(self):
        """持久化用户自定义的股票池和策略组合"""
        data = {
            "stock_codes": self.stock_codes,
            "strategy_keys": self._strategy_keys,
            "last_update": datetime.now().isoformat(),
        }
        try:
            with open(self._user_config_path(), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"保存用户配置失败: {e}")

    @staticmethod
    def load_user_config(state_dir: str = None) -> dict:
        """加载持久化的用户配置（可在引擎创建前调用）"""
        if state_dir is None:
            state_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state"
            )
        path = os.path.join(state_dir, "user_config.json")
        if not os.path.exists(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def update_stock_codes(self, codes: List[str]):
        """运行时更新监控股票池"""
        self.stock_codes = list(codes)
        feed_codes = list(dict.fromkeys(
            self.stock_codes + list(self.broker.get_positions().keys())
        ))
        self.data_feed.update_codes(feed_codes)
        self._history_cache.clear()
        self._last_history_update = ""
        if self._running:
            self._load_history_data()
        self._save_user_config()
        logger.info(f"股票池已更新: {codes}")

    def update_strategies(self, strategies: List[BaseStrategy], keys: List[str] = None):
        """运行时更新策略组合"""
        self.strategies = strategies
        if keys:
            self._strategy_keys = list(keys)
        n = len(strategies) if strategies else 1
        self.current_weights = {s.name: 1.0 / n for s in strategies}
        self._save_user_config()
        logger.info(f"策略已更新: {[s.name for s in strategies]}")

    def force_sell_all(self) -> List[dict]:
        """手动一键清仓"""
        results = []
        positions = self.broker.get_positions()
        latest = self.data_feed.latest_data

        for code, pos in positions.items():
            rt = latest.get(code, {})
            price = rt.get("price", pos.current_price)
            if price <= 0:
                price = pos.current_price
            if price <= 0:
                continue

            result = self.broker.sell(code, price, pos.shares, strategy="手动清仓")
            if result.status == OrderStatus.FILLED:
                self.trade_logger.log_order_result(result)
                self._position_highest.pop(code, None)
                self._position_atr.pop(code, None)
                self._position_buy_date.pop(code, None)
                results.append(result.to_dict())
                logger.warning(f"手动清仓: {code} @ {result.executed_price:.2f}")

        self.alert_mgr.alert(
            AlertType.TRADE_EXECUTED, "手动清仓执行",
            f"清仓 {len(results)} 只股票",
            AlertLevel.WARNING, force=True,
        )
        return results

    def reset_account(self) -> dict:
        """重置模拟账户（仅 paper 模式可用）"""
        if self.mode != "paper":
            return {"error": "仅模拟盘可重置"}
        if not isinstance(self.broker, PaperBroker):
            return {"error": "当前 Broker 不支持重置"}

        self.broker.reset()
        self.risk_mgr = DynamicRiskManager()
        self._prev_risk_level = RiskLevel.NORMAL
        self._position_highest.clear()
        self._position_atr.clear()
        self._position_buy_date.clear()
        self._daily_trades_count = 0
        self._loop_count = 0

        balance = self.broker.get_balance()
        logger.info(f"账户已重置: {balance}")
        self.alert_mgr.alert(
            AlertType.ENGINE_RESUMED, "模拟账户已重置",
            f"初始资金: {balance.get('total', 0)}",
            AlertLevel.INFO, force=True,
        )
        return {"status": "reset", "balance": balance}

    def update_alert_config(self, alert_cfg: dict) -> dict:
        """运行时更新报警配置"""
        self.alert_mgr = AlertManager(alert_cfg)
        logger.info(f"报警配置已更新")
        return {"status": "updated"}
