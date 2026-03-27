"""
Broker 抽象基类 — 定义统一的券商接口
PaperBroker（模拟）和 EasyTraderBroker（实盘）都实现此接口
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum
import pandas as pd


class OrderSide(Enum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(Enum):
    PENDING = "pending"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass
class OrderResult:
    """下单结果"""
    order_id: str
    code: str
    side: OrderSide
    status: OrderStatus
    requested_price: float
    executed_price: float = 0.0
    requested_shares: int = 0
    executed_shares: int = 0
    commission: float = 0.0
    tax: float = 0.0
    slippage_cost: float = 0.0
    reject_reason: str = ""
    timestamp: str = ""
    strategy: str = ""
    name: str = ""

    @property
    def total_cost(self) -> float:
        return self.executed_price * self.executed_shares + self.commission + self.tax

    @property
    def net_proceeds(self) -> float:
        return self.executed_price * self.executed_shares - self.commission - self.tax

    _STATUS_CN = {
        "pending": "待成交",
        "filled": "已成交",
        "partially_filled": "部分成交",
        "rejected": "已拒绝",
        "cancelled": "已撤销",
    }
    _SIDE_CN = {"buy": "买入", "sell": "卖出"}

    def to_dict(self) -> dict:
        side_val = self.side.value
        status_val = self.status.value
        return {
            "order_id": self.order_id,
            "code": self.code,
            "name": self.name,
            "side": side_val,
            "side_cn": self._SIDE_CN.get(side_val, side_val),
            "status": status_val,
            "status_cn": self._STATUS_CN.get(status_val, status_val),
            "requested_price": self.requested_price,
            "executed_price": self.executed_price,
            "requested_shares": self.requested_shares,
            "executed_shares": self.executed_shares,
            "commission": round(self.commission, 2),
            "tax": round(self.tax, 2),
            "slippage_cost": round(self.slippage_cost, 4),
            "reject_reason": self.reject_reason,
            "timestamp": self.timestamp,
            "strategy": self.strategy,
        }


@dataclass
class BrokerPosition:
    """券商持仓"""
    code: str
    shares: int
    avg_cost: float
    current_price: float
    market_value: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    buy_date: str = ""
    strategy: str = ""
    frozen_shares: int = 0  # T+1 冻结股数
    name: str = ""
    today_change_pct: float = 0.0
    today_high: float = 0.0
    today_low: float = 0.0
    today_open: float = 0.0
    today_volume: int = 0
    today_amount: float = 0.0
    today_turnover: float = 0.0
    today_amplitude: float = 0.0

    def update_price(self, price: float):
        self.current_price = price
        self.market_value = self.shares * price
        if self.avg_cost > 0:
            self.pnl = (price - self.avg_cost) * self.shares
            self.pnl_pct = (price - self.avg_cost) / self.avg_cost

    def update_realtime(self, rt: dict):
        """用实时行情数据更新持仓信息"""
        price = rt.get("price", 0)
        if price > 0:
            self.update_price(price)
        if rt.get("name"):
            self.name = rt["name"]
        self.today_change_pct = rt.get("change_pct", 0.0)
        self.today_high = rt.get("high", 0.0)
        self.today_low = rt.get("low", 0.0)
        self.today_open = rt.get("open", 0.0)
        self.today_volume = int(rt.get("volume", 0))
        self.today_amount = rt.get("amount", 0.0)
        self.today_turnover = rt.get("turnover", 0.0)
        self.today_amplitude = rt.get("amplitude", 0.0)

    @property
    def holding_days(self) -> int:
        if not self.buy_date:
            return 0
        try:
            from datetime import date
            bd = date.fromisoformat(self.buy_date)
            return (date.today() - bd).days
        except (ValueError, TypeError):
            return 0

    @property
    def available_shares(self) -> int:
        return max(0, self.shares - self.frozen_shares)

    @property
    def cost_amount(self) -> float:
        return self.avg_cost * self.shares

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "shares": self.shares,
            "available_shares": self.available_shares,
            "frozen_shares": self.frozen_shares,
            "avg_cost": round(self.avg_cost, 3),
            "current_price": round(self.current_price, 3),
            "cost_amount": round(self.cost_amount, 2),
            "market_value": round(self.market_value, 2),
            "pnl": round(self.pnl, 2),
            "pnl_pct": round(self.pnl_pct, 4),
            "today_change_pct": round(self.today_change_pct, 2),
            "today_high": round(self.today_high, 3),
            "today_low": round(self.today_low, 3),
            "today_open": round(self.today_open, 3),
            "today_turnover": round(self.today_turnover, 2),
            "today_amplitude": round(self.today_amplitude, 2),
            "buy_date": self.buy_date,
            "holding_days": self.holding_days,
            "strategy": self.strategy,
        }


class BrokerBase(ABC):
    """
    券商抽象基类

    所有 Broker 实现必须提供以下能力：
    - 买入/卖出
    - 查询持仓、余额
    - 撤单
    """

    @abstractmethod
    def buy(self, code: str, price: float, shares: int,
            strategy: str = "", **kwargs) -> OrderResult:
        """买入"""
        pass

    @abstractmethod
    def sell(self, code: str, price: float, shares: int,
             strategy: str = "", **kwargs) -> OrderResult:
        """卖出"""
        pass

    @abstractmethod
    def get_positions(self) -> Dict[str, BrokerPosition]:
        """获取当前持仓"""
        pass

    @abstractmethod
    def get_balance(self) -> dict:
        """获取账户资金信息: {"total": ..., "available": ..., "frozen": ...}"""
        pass

    @abstractmethod
    def get_today_trades(self) -> List[OrderResult]:
        """获取当日成交"""
        pass

    @abstractmethod
    def cancel_order(self, order_id: str) -> bool:
        """撤单"""
        pass

    @abstractmethod
    def get_broker_name(self) -> str:
        """返回券商标识"""
        pass
