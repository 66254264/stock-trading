"""
模拟券商 — 使用实盘数据做虚拟撮合
不动真金白银，完整模拟 A 股交易规则
"""

import json
import os
import uuid
from datetime import datetime, date
from typing import Dict, List, Optional
from .base import (
    BrokerBase, BrokerPosition, OrderResult,
    OrderSide, OrderStatus,
)

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.a_share_rules import AShareRules, SlippageModel
import config


class PaperBroker(BrokerBase):
    """
    模拟券商
    - 用实盘行情数据做虚拟撮合
    - 完整模拟佣金/印花税/滑点/T+1
    - 持仓和资金持久化到 JSON
    """

    def __init__(self, initial_capital: float = None, state_dir: str = None):
        cfg = config.BACKTEST
        self.initial_capital = initial_capital or cfg["initial_capital"]
        self.commission_rate = cfg["commission_rate"]
        self.stamp_tax_rate = cfg["stamp_tax_rate"]

        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.state_dir = state_dir or os.path.join(base_dir, "state")
        os.makedirs(self.state_dir, exist_ok=True)

        self.cash: float = self.initial_capital
        self.positions: Dict[str, BrokerPosition] = {}
        self.today_trades: List[OrderResult] = []
        self._order_counter = 0
        self._today: str = ""

        self._load_state()

    def _state_file(self) -> str:
        return os.path.join(self.state_dir, "paper_broker_state.json")

    def _load_state(self):
        path = self._state_file()
        if not os.path.exists(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                state = json.load(f)
            self.cash = state.get("cash", self.initial_capital)
            self._order_counter = state.get("order_counter", 0)
            self._today = state.get("today", "")
            for code, pos_data in state.get("positions", {}).items():
                self.positions[code] = BrokerPosition(
                    code=pos_data["code"],
                    shares=pos_data["shares"],
                    avg_cost=pos_data["avg_cost"],
                    current_price=pos_data.get("current_price", pos_data["avg_cost"]),
                    market_value=pos_data.get("market_value", 0),
                    pnl=pos_data.get("pnl", 0),
                    pnl_pct=pos_data.get("pnl_pct", 0),
                    buy_date=pos_data.get("buy_date", ""),
                    strategy=pos_data.get("strategy", ""),
                    frozen_shares=pos_data.get("frozen_shares", 0),
                    name=pos_data.get("name", ""),
                )
        except Exception as e:
            print(f"[PaperBroker] 加载状态失败: {e}")

    def _save_state(self):
        state = {
            "cash": self.cash,
            "order_counter": self._order_counter,
            "initial_capital": self.initial_capital,
            "today": self._today,
            "positions": {code: pos.to_dict() for code, pos in self.positions.items()},
            "last_update": datetime.now().isoformat(),
        }
        try:
            with open(self._state_file(), "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[PaperBroker] 保存状态失败: {e}")

    def _next_order_id(self) -> str:
        self._order_counter += 1
        return f"PAPER-{datetime.now().strftime('%Y%m%d')}-{self._order_counter:06d}"

    def _calc_commission(self, amount: float) -> float:
        return max(amount * self.commission_rate, 5.0)

    def _calc_stamp_tax(self, amount: float) -> float:
        return amount * self.stamp_tax_rate

    def _check_new_day(self):
        """新交易日重置：解冻 T+1 股份、清空当日成交"""
        today = date.today().isoformat()
        if self._today != today:
            old_today = self._today
            self._today = today
            self.today_trades.clear()
            if old_today:
                for pos in self.positions.values():
                    pos.frozen_shares = 0
            self._save_state()

    def buy(self, code: str, price: float, shares: int,
            strategy: str = "", **kwargs) -> OrderResult:
        self._check_new_day()

        order_id = self._next_order_id()
        now = datetime.now().isoformat()

        if shares <= 0 or shares % 100 != 0:
            return OrderResult(
                order_id=order_id, code=code, side=OrderSide.BUY,
                status=OrderStatus.REJECTED, requested_price=price,
                requested_shares=shares, reject_reason="股数必须为100的整数倍",
                timestamp=now, strategy=strategy,
            )

        volume = kwargs.get("volume", 100000)
        amount_hint = kwargs.get("amount", 1e8)
        turnover = kwargs.get("turnover", 2.0)
        amplitude = kwargs.get("amplitude", 3.0)
        slippage = SlippageModel.estimate_slippage(
            volume=volume, amount=amount_hint,
            turnover=turnover, amplitude=amplitude, is_buy=True,
        )
        exec_price = price * (1 + slippage)

        total_amount = exec_price * shares
        commission = self._calc_commission(total_amount)
        total_cost = total_amount + commission

        if total_cost > self.cash:
            return OrderResult(
                order_id=order_id, code=code, side=OrderSide.BUY,
                status=OrderStatus.REJECTED, requested_price=price,
                requested_shares=shares, reject_reason=f"资金不足(需{total_cost:.0f},可用{self.cash:.0f})",
                timestamp=now, strategy=strategy,
            )

        self.cash -= total_cost

        if code in self.positions:
            pos = self.positions[code]
            old_cost_total = pos.avg_cost * pos.shares
            new_cost_total = exec_price * shares
            pos.avg_cost = (old_cost_total + new_cost_total) / (pos.shares + shares)
            pos.shares += shares
            pos.frozen_shares += shares
            pos.update_price(exec_price)
        else:
            self.positions[code] = BrokerPosition(
                code=code, shares=shares, avg_cost=exec_price,
                current_price=exec_price, market_value=total_amount,
                buy_date=date.today().isoformat(), strategy=strategy,
                frozen_shares=shares,
            )

        result = OrderResult(
            order_id=order_id, code=code, side=OrderSide.BUY,
            status=OrderStatus.FILLED, requested_price=price,
            executed_price=exec_price, requested_shares=shares,
            executed_shares=shares, commission=commission,
            slippage_cost=slippage, timestamp=now, strategy=strategy,
        )
        self.today_trades.append(result)
        self._save_state()
        return result

    def sell(self, code: str, price: float, shares: int,
             strategy: str = "", **kwargs) -> OrderResult:
        self._check_new_day()

        order_id = self._next_order_id()
        now = datetime.now().isoformat()

        if code not in self.positions:
            return OrderResult(
                order_id=order_id, code=code, side=OrderSide.SELL,
                status=OrderStatus.REJECTED, requested_price=price,
                requested_shares=shares, reject_reason="未持有该股票",
                timestamp=now, strategy=strategy,
            )

        pos = self.positions[code]
        available = pos.shares - pos.frozen_shares
        if available <= 0:
            return OrderResult(
                order_id=order_id, code=code, side=OrderSide.SELL,
                status=OrderStatus.REJECTED, requested_price=price,
                requested_shares=shares, reject_reason="T+1限制:当日买入不可卖出",
                timestamp=now, strategy=strategy,
            )

        sell_shares = min(shares, available)

        volume = kwargs.get("volume", 100000)
        amount_hint = kwargs.get("amount", 1e8)
        turnover = kwargs.get("turnover", 2.0)
        amplitude = kwargs.get("amplitude", 3.0)
        slippage = SlippageModel.estimate_slippage(
            volume=volume, amount=amount_hint,
            turnover=turnover, amplitude=amplitude, is_buy=False,
        )
        exec_price = price * (1 - slippage)

        total_amount = exec_price * sell_shares
        commission = self._calc_commission(total_amount)
        stamp_tax = self._calc_stamp_tax(total_amount)
        net_proceeds = total_amount - commission - stamp_tax

        self.cash += net_proceeds

        if sell_shares >= pos.shares:
            del self.positions[code]
        else:
            pos.shares -= sell_shares
            pos.update_price(exec_price)

        result = OrderResult(
            order_id=order_id, code=code, side=OrderSide.SELL,
            status=OrderStatus.FILLED, requested_price=price,
            executed_price=exec_price, requested_shares=shares,
            executed_shares=sell_shares, commission=commission,
            tax=stamp_tax, slippage_cost=slippage,
            timestamp=now, strategy=strategy,
        )
        self.today_trades.append(result)
        self._save_state()
        return result

    def get_positions(self) -> Dict[str, BrokerPosition]:
        return self.positions.copy()

    def get_balance(self) -> dict:
        market_value = sum(p.market_value for p in self.positions.values())
        total = self.cash + market_value
        return {
            "total": round(total, 2),
            "available": round(self.cash, 2),
            "market_value": round(market_value, 2),
            "frozen": 0,
            "initial_capital": self.initial_capital,
            "total_pnl": round(total - self.initial_capital, 2),
            "total_pnl_pct": round((total / self.initial_capital - 1) * 100, 2),
        }

    def get_today_trades(self) -> List[OrderResult]:
        return self.today_trades.copy()

    def cancel_order(self, order_id: str) -> bool:
        return False

    def get_broker_name(self) -> str:
        return "paper"

    def update_prices(self, prices: Dict[str, float]):
        """批量更新持仓市值（每次行情刷新时调用）"""
        for code, pos in self.positions.items():
            if code in prices:
                pos.update_price(prices[code])
        self._save_state()

    def reset(self):
        """重置账户（用于测试）"""
        self.cash = self.initial_capital
        self.positions.clear()
        self.today_trades.clear()
        self._order_counter = 0
        self._save_state()
