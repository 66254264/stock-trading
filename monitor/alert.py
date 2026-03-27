"""
多渠道报警系统 — 支持控制台/钉钉/企业微信
报警触发条件可配置，消息格式统一
"""

import json
import logging
import requests
import traceback
from datetime import datetime
from typing import Dict, List, Optional
from enum import Enum

logger = logging.getLogger("quant.alert")


class AlertLevel(Enum):
    INFO = "info"
    WARNING = "warning"
    DANGER = "danger"
    CRITICAL = "critical"


class AlertType(Enum):
    RISK_LEVEL_CHANGE = "风控等级变化"
    MELTDOWN = "熔断触发"
    SINGLE_LOSS = "单笔亏损超限"
    DAILY_LOSS = "日亏损超限"
    DATA_FAILURE = "数据获取失败"
    SYSTEM_ERROR = "系统异常"
    TRADE_EXECUTED = "交易执行"
    ENGINE_PAUSED = "引擎暂停"
    ENGINE_RESUMED = "引擎恢复"
    POSITION_ALERT = "持仓预警"


class AlertChannel:
    """报警渠道基类"""

    def send(self, title: str, content: str, level: AlertLevel) -> bool:
        raise NotImplementedError


class ConsoleAlertChannel(AlertChannel):
    """控制台日志报警"""

    LEVEL_MAP = {
        AlertLevel.INFO: logging.INFO,
        AlertLevel.WARNING: logging.WARNING,
        AlertLevel.DANGER: logging.ERROR,
        AlertLevel.CRITICAL: logging.CRITICAL,
    }

    def send(self, title: str, content: str, level: AlertLevel) -> bool:
        log_level = self.LEVEL_MAP.get(level, logging.WARNING)
        logger.log(log_level, f"[报警] {title}\n{content}")
        return True


class DingTalkAlertChannel(AlertChannel):
    """钉钉机器人报警"""

    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def send(self, title: str, content: str, level: AlertLevel) -> bool:
        if not self.webhook_url:
            return False

        level_emoji = {
            AlertLevel.INFO: "📢",
            AlertLevel.WARNING: "⚠️",
            AlertLevel.DANGER: "🔴",
            AlertLevel.CRITICAL: "🚨",
        }
        emoji = level_emoji.get(level, "📢")

        payload = {
            "msgtype": "markdown",
            "markdown": {
                "title": f"{emoji} {title}",
                "text": f"## {emoji} {title}\n\n{content}\n\n---\n*{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*"
            }
        }

        try:
            resp = requests.post(
                self.webhook_url,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=10,
            )
            if resp.status_code == 200:
                result = resp.json()
                if result.get("errcode") == 0:
                    return True
                logger.error(f"钉钉发送失败: {result}")
            else:
                logger.error(f"钉钉 HTTP 错误: {resp.status_code}")
            return False
        except Exception as e:
            logger.error(f"钉钉发送异常: {e}")
            return False


class WeChatAlertChannel(AlertChannel):
    """企业微信 / Server酱 报警"""

    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def send(self, title: str, content: str, level: AlertLevel) -> bool:
        if not self.webhook_url:
            return False

        if "qyapi.weixin.qq.com" in self.webhook_url:
            return self._send_wecom(title, content, level)
        else:
            return self._send_serverchan(title, content, level)

    def _send_wecom(self, title: str, content: str, level: AlertLevel) -> bool:
        """企业微信群机器人"""
        payload = {
            "msgtype": "markdown",
            "markdown": {
                "content": f"## {title}\n\n{content}\n\n> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            }
        }
        try:
            resp = requests.post(self.webhook_url, json=payload, timeout=10)
            return resp.status_code == 200 and resp.json().get("errcode") == 0
        except Exception as e:
            logger.error(f"企业微信发送异常: {e}")
            return False

    def _send_serverchan(self, title: str, content: str, level: AlertLevel) -> bool:
        """Server酱"""
        try:
            resp = requests.post(
                self.webhook_url,
                data={"title": title, "desp": content},
                timeout=10,
            )
            return resp.status_code == 200
        except Exception as e:
            logger.error(f"Server酱发送异常: {e}")
            return False


class AlertManager:
    """
    报警管理器

    统一管理多个报警渠道，支持：
    - 报警去重（同类型短时间内不重复发）
    - 报警升级（级别越高，渠道越多）
    - 报警历史查询
    """

    def __init__(self, config: dict = None):
        self.channels: List[AlertChannel] = []
        self._history: List[dict] = []
        self._dedup_cache: Dict[str, float] = {}
        self._dedup_interval = 300  # 同类报警最短间隔（秒）

        self._init_channels(config or {})

    def _init_channels(self, cfg: dict):
        self.channels.append(ConsoleAlertChannel())

        if cfg.get("enable_dingtalk") and cfg.get("dingtalk_webhook"):
            self.channels.append(DingTalkAlertChannel(cfg["dingtalk_webhook"]))
            logger.info("钉钉报警渠道已启用")

        if cfg.get("enable_wechat") and cfg.get("wechat_webhook"):
            self.channels.append(WeChatAlertChannel(cfg["wechat_webhook"]))
            logger.info("微信报警渠道已启用")

    def alert(self, alert_type: AlertType, title: str, content: str,
              level: AlertLevel = AlertLevel.WARNING, force: bool = False) -> bool:
        """
        发送报警

        Args:
            alert_type: 报警类型
            title: 标题
            content: 详细内容
            level: 报警等级
            force: 忽略去重限制
        """
        dedup_key = f"{alert_type.value}:{title}"
        now = datetime.now().timestamp()

        if not force and dedup_key in self._dedup_cache:
            last_time = self._dedup_cache[dedup_key]
            if now - last_time < self._dedup_interval:
                logger.debug(f"报警去重: {title}")
                return False

        self._dedup_cache[dedup_key] = now

        record = {
            "timestamp": datetime.now().isoformat(),
            "type": alert_type.value,
            "level": level.value,
            "title": title,
            "content": content,
        }
        self._history.append(record)
        if len(self._history) > 1000:
            self._history = self._history[-500:]

        success = False
        for channel in self.channels:
            try:
                if channel.send(title, content, level):
                    success = True
            except Exception as e:
                logger.error(f"报警渠道发送失败: {type(channel).__name__}: {e}")

        return success

    # ======================== 便捷方法 ========================

    def alert_risk_change(self, old_level: str, new_level: str, details: str = ""):
        """风控等级变化报警"""
        self.alert(
            AlertType.RISK_LEVEL_CHANGE,
            f"风控等级变化: {old_level} → {new_level}",
            f"风控等级已从 **{old_level}** 变更为 **{new_level}**\n\n{details}",
            level=AlertLevel.DANGER if "熔断" in new_level or "HALT" in new_level.upper()
                  else AlertLevel.WARNING,
        )

    def alert_meltdown(self, reason: str, positions_summary: str = ""):
        """熔断报警"""
        self.alert(
            AlertType.MELTDOWN,
            "⚠ 风控熔断触发",
            f"**触发原因**: {reason}\n\n**操作**: 已执行强制清仓\n\n{positions_summary}",
            level=AlertLevel.CRITICAL, force=True,
        )

    def alert_trade(self, trade_info: dict):
        """交易通知（INFO 级别，不去重）"""
        side = trade_info.get("side", "")
        code = trade_info.get("code", "")
        price = trade_info.get("executed_price", 0)
        shares = trade_info.get("executed_shares", 0)
        strategy = trade_info.get("strategy", "")

        self.alert(
            AlertType.TRADE_EXECUTED,
            f"交易执行: {side} {code}",
            f"- **方向**: {side}\n- **代码**: {code}\n- **价格**: {price}\n"
            f"- **数量**: {shares}\n- **策略**: {strategy}",
            level=AlertLevel.INFO, force=True,
        )

    def alert_data_failure(self, error_msg: str, consecutive_count: int):
        """数据获取失败报警"""
        self.alert(
            AlertType.DATA_FAILURE,
            f"数据获取连续失败 ({consecutive_count}次)",
            f"**错误**: {error_msg}\n\n连续失败 **{consecutive_count}** 次",
            level=AlertLevel.DANGER if consecutive_count >= 5 else AlertLevel.WARNING,
        )

    def alert_system_error(self, error: Exception):
        """系统异常报警"""
        tb = traceback.format_exception(type(error), error, error.__traceback__)
        self.alert(
            AlertType.SYSTEM_ERROR,
            f"系统异常: {type(error).__name__}",
            f"**错误**: {str(error)}\n\n```\n{''.join(tb[-3:])}\n```",
            level=AlertLevel.CRITICAL, force=True,
        )

    def alert_engine_paused(self, reason: str):
        """引擎暂停报警"""
        self.alert(
            AlertType.ENGINE_PAUSED,
            "交易引擎已暂停",
            f"**原因**: {reason}\n\n需要人工确认后恢复交易",
            level=AlertLevel.DANGER, force=True,
        )

    def alert_daily_loss(self, loss_pct: float, threshold: float):
        """日亏损超限报警"""
        self.alert(
            AlertType.DAILY_LOSS,
            f"日亏损超限: {loss_pct*100:.2f}%",
            f"当日亏损 **{loss_pct*100:.2f}%**，超过阈值 **{threshold*100:.1f}%**\n\n交易引擎已自动暂停",
            level=AlertLevel.CRITICAL, force=True,
        )

    @property
    def history(self) -> List[dict]:
        return self._history.copy()
