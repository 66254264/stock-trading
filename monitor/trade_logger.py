"""
交易日志系统 — 全面记录交易、信号、风控、系统事件
持久化为 JSON/CSV 双格式，支持按日期查询
"""

import os
import json
import csv
import logging
from datetime import datetime, date
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict

logger = logging.getLogger("quant.trade_logger")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS_DIR = os.path.join(BASE_DIR, "logs")


def _ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)


class LogType:
    TRADE = "trades"
    SIGNAL = "signals"
    RISK = "risk"
    POSITION = "positions"
    SYSTEM = "system"


class TradeLogger:
    """
    交易日志记录器

    日志目录结构：
        logs/
        ├── trades/         交易记录（每日一个文件）
        ├── signals/        策略信号
        ├── risk/           风控事件
        ├── positions/      持仓快照
        └── system.log      系统运行日志
    """

    def __init__(self, logs_dir: str = None):
        self.logs_dir = logs_dir or LOGS_DIR
        self._init_dirs()
        self._init_system_logger()

    def _init_dirs(self):
        for subdir in [LogType.TRADE, LogType.SIGNAL, LogType.RISK, LogType.POSITION]:
            _ensure_dir(os.path.join(self.logs_dir, subdir))

    def _init_system_logger(self):
        """配置 Python logging 系统日志"""
        sys_log_path = os.path.join(self.logs_dir, "system.log")
        handler = logging.FileHandler(sys_log_path, encoding="utf-8")
        handler.setLevel(logging.INFO)
        handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        ))
        root = logging.getLogger("quant")
        if not root.handlers:
            root.addHandler(handler)
            root.setLevel(logging.INFO)

            console = logging.StreamHandler()
            console.setLevel(logging.INFO)
            console.setFormatter(logging.Formatter(
                "%(asctime)s [%(levelname)s] %(message)s",
                datefmt="%H:%M:%S"
            ))
            root.addHandler(console)

    def _today_str(self) -> str:
        return date.today().isoformat()

    def _json_path(self, log_type: str, suffix: str = "") -> str:
        filename = f"{self._today_str()}{suffix}.json"
        return os.path.join(self.logs_dir, log_type, filename)

    def _append_json(self, filepath: str, record: dict):
        """向 JSON 文件追加记录（文件为 JSON 数组格式）"""
        records = []
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    records = json.load(f)
            except (json.JSONDecodeError, Exception):
                records = []

        records.append(record)
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(records, f, ensure_ascii=False, indent=2, default=str)
        except Exception as e:
            logger.error(f"写入日志失败 {filepath}: {e}")

    def _append_csv(self, filepath: str, record: dict):
        """向 CSV 文件追加记录"""
        file_exists = os.path.exists(filepath)
        try:
            with open(filepath, "a", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(record.keys()))
                if not file_exists:
                    writer.writeheader()
                writer.writerow(record)
        except Exception as e:
            logger.error(f"写入CSV失败 {filepath}: {e}")

    # ======================== 交易日志 ========================

    def log_trade(self, trade_data: dict):
        """记录交易（买入/卖出）"""
        record = {
            "timestamp": datetime.now().isoformat(),
            **trade_data,
        }

        json_path = self._json_path(LogType.TRADE)
        self._append_json(json_path, record)

        csv_path = json_path.replace(".json", ".csv")
        self._append_csv(csv_path, record)

        side = trade_data.get("side", "unknown")
        code = trade_data.get("code", "")
        price = trade_data.get("executed_price", 0)
        shares = trade_data.get("executed_shares", 0)
        logger.info(f"交易记录: {side} {code} @ {price} x {shares}")

    def log_order_result(self, order_result):
        """从 OrderResult 对象记录交易"""
        self.log_trade(order_result.to_dict())

    # ======================== 信号日志 ========================

    def log_signal(self, signal_data: dict):
        """记录策略信号"""
        record = {
            "timestamp": datetime.now().isoformat(),
            **signal_data,
        }
        self._append_json(self._json_path(LogType.SIGNAL), record)

    def log_signals_batch(self, signals: List[dict]):
        """批量记录信号"""
        filepath = self._json_path(LogType.SIGNAL)
        records = []
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    records = json.load(f)
            except Exception:
                records = []

        now = datetime.now().isoformat()
        for sig in signals:
            records.append({"timestamp": now, **sig})

        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(records, f, ensure_ascii=False, indent=2, default=str)
        except Exception as e:
            logger.error(f"批量写入信号日志失败: {e}")

    # ======================== 风控日志 ========================

    def log_risk_event(self, event_type: str, details: dict):
        """记录风控事件"""
        record = {
            "timestamp": datetime.now().isoformat(),
            "event_type": event_type,
            **details,
        }
        self._append_json(self._json_path(LogType.RISK), record)
        logger.warning(f"风控事件: {event_type} - {details}")

    # ======================== 持仓快照 ========================

    def log_position_snapshot(self, positions: dict, balance: dict):
        """记录持仓快照"""
        now = datetime.now()
        suffix = f"_{now.strftime('%H%M%S')}"
        record = {
            "timestamp": now.isoformat(),
            "balance": balance,
            "positions": positions,
            "position_count": len(positions),
        }
        self._append_json(self._json_path(LogType.POSITION, suffix), record)

    def log_daily_summary(self, summary: dict):
        """记录每日汇总"""
        record = {
            "timestamp": datetime.now().isoformat(),
            "type": "daily_summary",
            **summary,
        }
        self._append_json(self._json_path(LogType.POSITION, "_summary"), record)

    # ======================== 查询接口 ========================

    def get_trades(self, date_str: str = None) -> List[dict]:
        """获取指定日期的交易记录"""
        date_str = date_str or self._today_str()
        filepath = os.path.join(self.logs_dir, LogType.TRADE, f"{date_str}.json")
        if not os.path.exists(filepath):
            return []
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def get_signals(self, date_str: str = None) -> List[dict]:
        """获取指定日期的信号记录"""
        date_str = date_str or self._today_str()
        filepath = os.path.join(self.logs_dir, LogType.SIGNAL, f"{date_str}.json")
        if not os.path.exists(filepath):
            return []
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def get_risk_events(self, date_str: str = None) -> List[dict]:
        """获取指定日期的风控事件"""
        date_str = date_str or self._today_str()
        filepath = os.path.join(self.logs_dir, LogType.RISK, f"{date_str}.json")
        if not os.path.exists(filepath):
            return []
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def get_available_dates(self, log_type: str = LogType.TRADE) -> List[str]:
        """获取有日志记录的日期列表"""
        dir_path = os.path.join(self.logs_dir, log_type)
        if not os.path.exists(dir_path):
            return []
        dates = set()
        for f in os.listdir(dir_path):
            if f.endswith(".json"):
                date_part = f.split(".")[0].split("_")[0]
                if len(date_part) == 10:  # YYYY-MM-DD
                    dates.add(date_part)
        return sorted(dates, reverse=True)
