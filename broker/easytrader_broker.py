"""
EasyTrader 实盘券商接口（预留框架）
通过 easytrader 库连接同花顺/通达信客户端进行真实交易

警告：实盘交易涉及真实资金，请在模拟盘充分验证后再启用
"""

import os
import sys
from datetime import datetime
from typing import Dict, List

from .base import (
    BrokerBase, BrokerPosition, OrderResult,
    OrderSide, OrderStatus,
)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


class EasyTraderBroker(BrokerBase):
    """
    EasyTrader 实盘券商

    需要先安装 easytrader 并启动对应客户端：
        pip install easytrader
        同花顺/通达信客户端需在本机运行

    配置项在 config.py 的 EASYTRADER 段
    """

    def __init__(self):
        et_cfg = getattr(config, "EASYTRADER", {})
        self.broker_type = et_cfg.get("broker", "ths")
        self.exe_path = et_cfg.get("exe_path", "")
        self._user = None
        self._connected = False

    def connect(self):
        """连接券商客户端"""
        try:
            import easytrader
        except ImportError:
            raise RuntimeError(
                "easytrader 未安装，请运行: pip install easytrader\n"
                "同时需要在本机运行同花顺或通达信客户端"
            )

        self._user = easytrader.use(self.broker_type)
        if self.exe_path:
            self._user.connect(self.exe_path)
        self._connected = True
        print(f"[EasyTrader] 已连接 {self.broker_type} 客户端")

    def _ensure_connected(self):
        if not self._connected or self._user is None:
            raise RuntimeError("EasyTrader 未连接，请先调用 connect()")

    def buy(self, code: str, price: float, shares: int,
            strategy: str = "", **kwargs) -> OrderResult:
        self._ensure_connected()
        order_id = f"LIVE-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        now = datetime.now().isoformat()

        try:
            result = self._user.buy(code, price=price, amount=shares)
            return OrderResult(
                order_id=str(result.get("entrust_no", order_id)),
                code=code, side=OrderSide.BUY, status=OrderStatus.PENDING,
                requested_price=price, requested_shares=shares,
                timestamp=now, strategy=strategy,
            )
        except Exception as e:
            return OrderResult(
                order_id=order_id, code=code, side=OrderSide.BUY,
                status=OrderStatus.REJECTED, requested_price=price,
                requested_shares=shares, reject_reason=str(e),
                timestamp=now, strategy=strategy,
            )

    def sell(self, code: str, price: float, shares: int,
             strategy: str = "", **kwargs) -> OrderResult:
        self._ensure_connected()
        order_id = f"LIVE-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        now = datetime.now().isoformat()

        try:
            result = self._user.sell(code, price=price, amount=shares)
            return OrderResult(
                order_id=str(result.get("entrust_no", order_id)),
                code=code, side=OrderSide.SELL, status=OrderStatus.PENDING,
                requested_price=price, requested_shares=shares,
                timestamp=now, strategy=strategy,
            )
        except Exception as e:
            return OrderResult(
                order_id=order_id, code=code, side=OrderSide.SELL,
                status=OrderStatus.REJECTED, requested_price=price,
                requested_shares=shares, reject_reason=str(e),
                timestamp=now, strategy=strategy,
            )

    def get_positions(self) -> Dict[str, BrokerPosition]:
        self._ensure_connected()
        positions = {}
        try:
            raw = self._user.position
            for item in raw:
                code = str(item.get("证券代码", ""))
                if not code:
                    continue
                positions[code] = BrokerPosition(
                    code=code,
                    shares=int(item.get("股票余额", 0)),
                    avg_cost=float(item.get("成本价", 0)),
                    current_price=float(item.get("市价", 0)),
                    market_value=float(item.get("市值", 0)),
                    pnl=float(item.get("盈亏", 0)),
                    frozen_shares=int(item.get("冻结数量", 0)),
                )
        except Exception as e:
            print(f"[EasyTrader] 获取持仓失败: {e}")
        return positions

    def get_balance(self) -> dict:
        self._ensure_connected()
        try:
            bal = self._user.balance
            if isinstance(bal, list) and bal:
                bal = bal[0]
            return {
                "total": float(bal.get("总资产", 0)),
                "available": float(bal.get("可用金额", 0)),
                "market_value": float(bal.get("股票市值", 0)),
                "frozen": float(bal.get("冻结金额", 0)),
            }
        except Exception as e:
            print(f"[EasyTrader] 获取余额失败: {e}")
            return {"total": 0, "available": 0, "market_value": 0, "frozen": 0}

    def get_today_trades(self) -> List[OrderResult]:
        self._ensure_connected()
        trades = []
        try:
            raw = self._user.today_trades
            for item in raw:
                trades.append(OrderResult(
                    order_id=str(item.get("成交编号", "")),
                    code=str(item.get("证券代码", "")),
                    side=OrderSide.BUY if item.get("操作") == "买入" else OrderSide.SELL,
                    status=OrderStatus.FILLED,
                    requested_price=float(item.get("成交价格", 0)),
                    executed_price=float(item.get("成交价格", 0)),
                    executed_shares=int(item.get("成交数量", 0)),
                    timestamp=str(item.get("成交时间", "")),
                ))
        except Exception as e:
            print(f"[EasyTrader] 获取当日成交失败: {e}")
        return trades

    def cancel_order(self, order_id: str) -> bool:
        self._ensure_connected()
        try:
            self._user.cancel_entrust(order_id)
            return True
        except Exception as e:
            print(f"[EasyTrader] 撤单失败: {e}")
            return False

    def get_broker_name(self) -> str:
        return f"easytrader_{self.broker_type}"
