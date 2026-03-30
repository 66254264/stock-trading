"""
智能仓位管理策略 — 分批建仓/加仓/减仓

模拟私募的仓位思维：
- 永远不要一次性 All-in
- 首次试探性建仓 → 确认趋势后加仓 → 强势时满仓
- 浮盈加仓按金字塔递减
- 分批止盈锁定利润
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Dict, Optional
from strategies.market_regime import RegimeState


@dataclass
class PositionPlan:
    """单只股票的仓位计划"""
    code: str
    target_ratio: float = 0.0       # 目标仓位占总资产比例 (0~1)
    current_ratio: float = 0.0      # 当前实际仓位比例
    entry_score: float = 0.0        # 入场时的评分
    add_count: int = 0              # 已加仓次数
    max_adds: int = 2               # 最大加仓次数
    partial_exits: int = 0          # 已分批止盈次数
    stop_loss_pct: float = -0.05    # 止损比例
    take_profit_pct: float = 0.10   # 止盈目标

    @property
    def can_add(self) -> bool:
        return self.add_count < self.max_adds


class SmartPositionManager:
    """
    智能仓位管理器

    核心职责：
    1. 根据市场环境和个股评分计算目标仓位
    2. 管理分批建仓/加仓的节奏
    3. 计算每次操作的具体金额
    4. 确保组合级别的仓位约束
    """

    # 各模式下的仓位参数
    MODE_PARAMS = {
        "bull": {
            "max_single": 0.30,     # 单只最大仓位（牛市放大）
            "max_total": 0.95,      # 总仓位上限（牛市几乎满仓）
            "init_ratio": 0.6,      # 首次建仓占目标的比例（更果断）
            "add_ratio": 0.3,       # 第一次加仓占目标的比例
            "max_adds": 2,
            "stop_loss": -0.08,
            "take_profit": 0.20,    # 牛市止盈放宽
        },
        "range": {
            "max_single": 0.15,
            "max_total": 0.60,
            "init_ratio": 0.6,
            "add_ratio": 0.25,
            "max_adds": 1,
            "stop_loss": -0.05,
            "take_profit": 0.08,
        },
        "bear": {
            "max_single": 0.08,
            "max_total": 0.30,
            "init_ratio": 0.7,
            "add_ratio": 0.2,
            "max_adds": 1,
            "stop_loss": -0.03,
            "take_profit": 0.05,
        },
    }

    def __init__(self):
        self.plans: Dict[str, PositionPlan] = {}
        self._mode = "range"

    def update_mode(self, regime: RegimeState):
        """更新模式"""
        if regime.is_bull:
            self._mode = "bull"
        elif regime.is_bear:
            self._mode = "bear"
        else:
            self._mode = "range"

    @property
    def params(self) -> dict:
        return self.MODE_PARAMS[self._mode]

    def calc_initial_buy(self, code: str, score: float,
                         total_equity: float,
                         current_positions: int) -> tuple:
        """
        计算首次建仓金额。

        返回: (buy_amount, PositionPlan) 或 (0, None)
        """
        p = self.params
        max_positions = self._max_positions()

        if current_positions >= max_positions:
            return 0, None

        # 目标仓位 = 基础上限 × 评分系数
        score_factor = min(1.0, max(0.3, (score - 40) / 60))
        target_ratio = p["max_single"] * score_factor

        init_amount = total_equity * target_ratio * p["init_ratio"]
        cap_ratio = 0.75 if self._mode == "bull" else 0.6
        init_amount = min(init_amount, total_equity * p["max_single"] * cap_ratio)

        if init_amount < 3000:
            return 0, None

        plan = PositionPlan(
            code=code,
            target_ratio=target_ratio,
            entry_score=score,
            max_adds=p["max_adds"],
            stop_loss_pct=p["stop_loss"],
            take_profit_pct=p["take_profit"],
        )
        self.plans[code] = plan

        return init_amount, plan

    def calc_add_position(self, code: str, current_pnl_pct: float,
                          current_score: float,
                          total_equity: float) -> float:
        """
        判断是否应该加仓，返回加仓金额（0 = 不加仓）。

        加仓条件：
        1. 浮盈 > 3%（趋势确认）
        2. 当前评分仍然高
        3. 未超过最大加仓次数
        """
        plan = self.plans.get(code)
        if not plan or not plan.can_add:
            return 0

        p = self.params
        min_pnl_for_add = 0.03 if self._mode == "bull" else 0.04

        if current_pnl_pct < min_pnl_for_add:
            return 0

        # 评分仍然达标
        threshold = 50 if self._mode == "bull" else 60
        if current_score < threshold:
            return 0

        # 金字塔递减：每次加仓减半
        decay = 0.5 ** plan.add_count
        add_ratio = p["add_ratio"] * decay
        add_amount = total_equity * plan.target_ratio * add_ratio

        if add_amount < 2000:
            return 0

        plan.add_count += 1
        return add_amount

    def calc_partial_exit(self, code: str, current_pnl_pct: float) -> float:
        """
        判断是否应该分批止盈，返回卖出比例（0 = 不卖, 0~1）。

        分批止盈逻辑：
        - 第一档：盈利达到目标的 70% → 卖出 1/3
        - 第二档：盈利达到目标 → 再卖 1/3
        - 余下 1/3 用移动止盈跟踪
        """
        plan = self.plans.get(code)
        if not plan:
            return 0.0

        tp = plan.take_profit_pct
        if tp <= 0:
            return 0.0

        if plan.partial_exits == 0 and current_pnl_pct >= tp * 0.7:
            plan.partial_exits = 1
            return 0.33

        if plan.partial_exits == 1 and current_pnl_pct >= tp:
            plan.partial_exits = 2
            return 0.33

        return 0.0

    def should_stop_loss(self, code: str, current_pnl_pct: float) -> bool:
        plan = self.plans.get(code)
        if not plan:
            return current_pnl_pct <= -0.05
        return current_pnl_pct <= plan.stop_loss_pct

    def remove_plan(self, code: str):
        self.plans.pop(code, None)

    def get_total_target_ratio(self) -> float:
        return sum(p.target_ratio for p in self.plans.values())

    def check_total_position_limit(self, current_total_ratio: float) -> bool:
        """检查是否还有仓位余量可以新建仓"""
        return current_total_ratio < self.params["max_total"]

    def _max_positions(self) -> int:
        if self._mode == "bull":
            return 8
        elif self._mode == "range":
            return 5
        else:
            return 3
