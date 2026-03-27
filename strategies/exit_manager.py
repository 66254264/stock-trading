"""
动态出场管理器 — 环境自适应的止损止盈系统

模拟私募的出场思维：
- 牛市中让利润奔跑，止损放宽
- 熊市中快速止损，小赚即走
- 持仓越久止盈越紧（时间衰减）
- 异常行情立即出场（放量长阴）
"""

import numpy as np
from dataclasses import dataclass
from typing import Dict, Optional


@dataclass
class ExitConfig:
    """出场参数配置"""
    stop_loss_pct: float            # 止损比例（负数）
    take_profit_pct: float          # 止盈目标
    trailing_start: float           # 移动止盈启动条件（盈利%）
    trailing_step: float            # 移动止盈回撤容忍
    time_decay_days: int            # 时间衰减开始天数
    time_decay_rate: float          # 每天止盈目标下调的比率
    panic_drop_pct: float           # 异常跌幅阈值
    panic_vol_mult: float           # 异常量能倍数


# 不同模式的出场参数
EXIT_CONFIGS = {
    "bull": ExitConfig(
        stop_loss_pct=-0.08,
        take_profit_pct=0.20,
        trailing_start=0.08,
        trailing_step=0.03,
        time_decay_days=30,
        time_decay_rate=0.005,
        panic_drop_pct=-0.06,
        panic_vol_mult=2.5,
    ),
    "range": ExitConfig(
        stop_loss_pct=-0.05,
        take_profit_pct=0.10,
        trailing_start=0.05,
        trailing_step=0.02,
        time_decay_days=15,
        time_decay_rate=0.008,
        panic_drop_pct=-0.05,
        panic_vol_mult=2.0,
    ),
    "bear": ExitConfig(
        stop_loss_pct=-0.03,
        take_profit_pct=0.05,
        trailing_start=0.03,
        trailing_step=0.015,
        time_decay_days=7,
        time_decay_rate=0.01,
        panic_drop_pct=-0.04,
        panic_vol_mult=1.8,
    ),
}


@dataclass
class PositionTracker:
    """单只股票的出场跟踪状态"""
    code: str
    cost: float
    highest_price: float
    holding_days: int = 0
    trailing_active: bool = False
    trailing_stop: float = 0.0


class DynamicExitManager:
    """
    动态出场管理器

    核心功能：
    1. 环境自适应止损（牛市宽、熊市紧）
    2. 移动止盈（ATR或百分比）
    3. 时间衰减止盈（持仓越久止盈越紧）
    4. 异常退出（放量长阴）
    5. 分批止盈建议
    """

    def __init__(self):
        self._trackers: Dict[str, PositionTracker] = {}
        self._mode = "range"

    def update_mode(self, mode: str):
        self._mode = mode

    @property
    def config(self) -> ExitConfig:
        return EXIT_CONFIGS[self._mode]

    def track_position(self, code: str, cost: float):
        """开始跟踪一只持仓"""
        self._trackers[code] = PositionTracker(
            code=code, cost=cost, highest_price=cost,
        )

    def remove_position(self, code: str):
        self._trackers.pop(code, None)

    def update_and_check(self, code: str, current_price: float,
                         daily_return: float = 0.0,
                         volume_ratio: float = 1.0) -> dict:
        """
        更新跟踪状态并检查出场条件。

        返回 dict:
            action: "hold" / "stop_loss" / "take_profit" / "trailing_stop"
                    / "time_stop" / "panic_exit" / "partial_exit"
            reason: str
            sell_ratio: float (0~1，卖出比例)
        """
        tracker = self._trackers.get(code)
        if not tracker:
            return {"action": "hold", "reason": "", "sell_ratio": 0}

        cfg = self.config
        cost = tracker.cost
        pnl_pct = (current_price - cost) / cost if cost > 0 else 0

        # 更新最高价
        if current_price > tracker.highest_price:
            tracker.highest_price = current_price

        tracker.holding_days += 1

        # 1. 异常退出：放量长阴
        if daily_return < cfg.panic_drop_pct and volume_ratio > cfg.panic_vol_mult:
            return {
                "action": "panic_exit",
                "reason": f"放量长阴({daily_return*100:.1f}%跌幅, {volume_ratio:.1f}倍量)",
                "sell_ratio": 1.0,
            }

        # 2. 固定止损
        if pnl_pct <= cfg.stop_loss_pct:
            return {
                "action": "stop_loss",
                "reason": f"止损({pnl_pct*100:.1f}% ≤ {cfg.stop_loss_pct*100:.0f}%)",
                "sell_ratio": 1.0,
            }

        # 3. 移动止盈
        if pnl_pct >= cfg.trailing_start:
            if not tracker.trailing_active:
                tracker.trailing_active = True
                tracker.trailing_stop = tracker.highest_price * (1 - cfg.trailing_step)

            # 更新移动止盈线
            new_stop = tracker.highest_price * (1 - cfg.trailing_step)
            tracker.trailing_stop = max(tracker.trailing_stop, new_stop)

            if current_price <= tracker.trailing_stop:
                high_pnl = (tracker.highest_price - cost) / cost
                return {
                    "action": "trailing_stop",
                    "reason": f"移动止盈(最高盈{high_pnl*100:.1f}%回撤至{pnl_pct*100:.1f}%)",
                    "sell_ratio": 1.0,
                }

        # 4. 时间衰减止盈
        if tracker.holding_days >= cfg.time_decay_days and pnl_pct > 0:
            extra_days = tracker.holding_days - cfg.time_decay_days
            decayed_tp = cfg.take_profit_pct - extra_days * cfg.time_decay_rate
            decayed_tp = max(decayed_tp, 0.01)  # 最低1%

            if pnl_pct >= decayed_tp:
                return {
                    "action": "time_stop",
                    "reason": f"时间衰减止盈(持{tracker.holding_days}天, 盈{pnl_pct*100:.1f}%)",
                    "sell_ratio": 1.0,
                }

        # 5. 固定止盈（达到目标）
        if pnl_pct >= cfg.take_profit_pct:
            return {
                "action": "take_profit",
                "reason": f"目标止盈({pnl_pct*100:.1f}%)",
                "sell_ratio": 0.5,      # 先卖一半，另一半用移动止盈
            }

        # 6. 分批止盈（盈利达到目标70%）
        if pnl_pct >= cfg.take_profit_pct * 0.7:
            return {
                "action": "partial_exit",
                "reason": f"分批止盈({pnl_pct*100:.1f}%接近目标)",
                "sell_ratio": 0.33,
            }

        # 7. 熊市中长期不盈利则清退
        if self._mode == "bear" and tracker.holding_days >= 10 and pnl_pct <= 0:
            return {
                "action": "time_stop",
                "reason": f"熊市清退(持{tracker.holding_days}天未盈利)",
                "sell_ratio": 1.0,
            }

        return {"action": "hold", "reason": "", "sell_ratio": 0}

    def get_all_trackers(self) -> Dict[str, PositionTracker]:
        return dict(self._trackers)

    def increment_day(self):
        """每日调用：所有持仓天数+1（由引擎在 _init_daily 中调用）"""
        for tracker in self._trackers.values():
            tracker.holding_days += 1
