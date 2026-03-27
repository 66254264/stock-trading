"""
健康检查与自动暂停 — 交易引擎的安全网
监控系统状态，异常时自动暂停交易
"""

import os
import json
import time
import logging
from datetime import datetime, date
from typing import Optional, Dict, Any

logger = logging.getLogger("quant.health")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(BASE_DIR, "state")


class PauseReason:
    MELTDOWN = "risk_meltdown"
    DAILY_LOSS = "daily_loss_exceeded"
    DATA_FAILURE = "data_source_failure"
    SYSTEM_ERROR = "system_error"
    MANUAL = "manual_pause"
    DUPLICATE_SIGNAL = "duplicate_signal_detected"


class HealthChecker:
    """
    健康检查与自动暂停管理器

    职责：
    1. 监控交易引擎运行状态
    2. 检测异常条件并自动暂停
    3. 持久化暂停状态（重启后保持）
    4. 提供人工恢复接口
    5. 防重复下单保护
    """

    def __init__(self, config: dict = None):
        cfg = config or {}
        self.max_daily_loss = cfg.get("max_daily_loss", 0.03)
        self.max_single_loss = cfg.get("max_single_loss", 0.05)
        self.auto_pause_on_halt = cfg.get("auto_pause_on_halt", True)
        self.data_fail_threshold = cfg.get("data_fail_threshold", 5)

        self._paused = False
        self._pause_reason = ""
        self._pause_time = ""
        self._daily_pnl = 0.0
        self._daily_start_equity = 0.0
        self._last_signals: Dict[str, float] = {}  # code -> timestamp
        self._signal_dedup_seconds = 300  # 同一股票信号最短间隔

        os.makedirs(STATE_DIR, exist_ok=True)
        self._load_state()

    def _state_file(self) -> str:
        return os.path.join(STATE_DIR, "engine_state.json")

    def _load_state(self):
        path = self._state_file()
        if not os.path.exists(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                state = json.load(f)
            self._paused = state.get("paused", False)
            self._pause_reason = state.get("pause_reason", "")
            self._pause_time = state.get("pause_time", "")
            if self._paused:
                logger.warning(f"引擎处于暂停状态: {self._pause_reason} (自 {self._pause_time})")
        except Exception as e:
            logger.error(f"加载引擎状态失败: {e}")

    def _save_state(self):
        state = {
            "paused": self._paused,
            "pause_reason": self._pause_reason,
            "pause_time": self._pause_time,
            "last_update": datetime.now().isoformat(),
        }
        try:
            with open(self._state_file(), "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存引擎状态失败: {e}")

    # ======================== 暂停控制 ========================

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def pause_info(self) -> dict:
        return {
            "paused": self._paused,
            "reason": self._pause_reason,
            "pause_time": self._pause_time,
        }

    def pause(self, reason: str) -> dict:
        """暂停交易引擎"""
        self._paused = True
        self._pause_reason = reason
        self._pause_time = datetime.now().isoformat()
        self._save_state()
        logger.warning(f"交易引擎已暂停: {reason}")
        return self.pause_info

    def resume(self, confirm: bool = False) -> dict:
        """
        恢复交易引擎

        Args:
            confirm: 必须显式传入 True 才能恢复（防误操作）
        """
        if not confirm:
            return {"error": "需要显式确认恢复 (confirm=True)"}

        old_reason = self._pause_reason
        self._paused = False
        self._pause_reason = ""
        self._pause_time = ""
        self._save_state()
        logger.info(f"交易引擎已恢复 (之前暂停原因: {old_reason})")
        return {"status": "resumed", "previous_reason": old_reason}

    # ======================== 检查方法 ========================

    def check_can_trade(self) -> tuple:
        """
        综合检查是否可以交易
        Returns: (can_trade: bool, reason: str)
        """
        if self._paused:
            return False, f"引擎暂停中: {self._pause_reason}"
        return True, "ok"

    def check_daily_loss(self, current_equity: float, initial_equity: float = None) -> tuple:
        """
        检查日亏损是否超限
        Returns: (ok: bool, loss_pct: float)
        """
        if initial_equity and initial_equity > 0:
            if self._daily_start_equity == 0:
                self._daily_start_equity = initial_equity

        if self._daily_start_equity <= 0:
            return True, 0.0

        loss_pct = (self._daily_start_equity - current_equity) / self._daily_start_equity

        if loss_pct >= self.max_daily_loss:
            self.pause(PauseReason.DAILY_LOSS)
            return False, loss_pct

        return True, loss_pct

    def check_single_trade_loss(self, pnl_pct: float) -> bool:
        """检查单笔交易亏损是否超限"""
        if abs(pnl_pct) >= self.max_single_loss:
            logger.warning(f"单笔亏损超限: {pnl_pct*100:.2f}%")
            return False
        return True

    def check_data_health(self, consecutive_errors: int) -> bool:
        """检查数据源健康状态"""
        if consecutive_errors >= self.data_fail_threshold:
            self.pause(PauseReason.DATA_FAILURE)
            return False
        return True

    def check_risk_meltdown(self, risk_level: str) -> bool:
        """检查风控熔断"""
        if risk_level in ("halt", "HALT") and self.auto_pause_on_halt:
            self.pause(PauseReason.MELTDOWN)
            return False
        return True

    def check_duplicate_signal(self, code: str) -> bool:
        """
        检查是否重复信号（防止短时间内对同一股票重复下单）
        Returns: True = 信号有效, False = 重复信号应忽略
        """
        now = time.time()
        last_time = self._last_signals.get(code, 0)

        if now - last_time < self._signal_dedup_seconds:
            logger.debug(f"重复信号过滤: {code} (距上次 {now - last_time:.0f}秒)")
            return False

        self._last_signals[code] = now

        if len(self._last_signals) > 200:
            cutoff = now - self._signal_dedup_seconds * 2
            self._last_signals = {
                k: v for k, v in self._last_signals.items() if v > cutoff
            }

        return True

    def new_trading_day(self, equity: float):
        """新交易日初始化"""
        self._daily_start_equity = equity
        self._daily_pnl = 0.0
        self._last_signals.clear()
        logger.info(f"新交易日初始化: 起始权益 ¥{equity:,.0f}")

    def handle_system_error(self, error: Exception) -> bool:
        """处理系统错误，决定是否需要暂停"""
        logger.error(f"系统错误: {error}", exc_info=True)
        critical_types = (MemoryError, SystemError, OSError)
        if isinstance(error, critical_types):
            self.pause(PauseReason.SYSTEM_ERROR)
            return True
        return False

    # ======================== 状态报告 ========================

    def get_health_report(self) -> dict:
        """生成健康报告"""
        return {
            "paused": self._paused,
            "pause_reason": self._pause_reason,
            "pause_time": self._pause_time,
            "daily_start_equity": self._daily_start_equity,
            "signal_dedup_count": len(self._last_signals),
            "config": {
                "max_daily_loss": f"{self.max_daily_loss*100:.1f}%",
                "max_single_loss": f"{self.max_single_loss*100:.1f}%",
                "data_fail_threshold": self.data_fail_threshold,
                "auto_pause_on_halt": self.auto_pause_on_halt,
            },
        }
