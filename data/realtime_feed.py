"""
实时数据馈送 — 盘中行情轮询与交易时段管理
架构上抽象数据源接口，当前用 AKShare，未来可换 WebSocket 源
"""

import time
import threading
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Callable, Optional
from enum import Enum

import pandas as pd

logger = logging.getLogger("quant.datafeed")


class MarketState(Enum):
    PRE_OPEN = "pre_open"           # 集合竞价 9:15-9:25
    MORNING_SESSION = "morning"     # 上午盘 9:30-11:30
    LUNCH_BREAK = "lunch"           # 午休 11:30-13:00
    AFTERNOON_SESSION = "afternoon" # 下午盘 13:00-15:00
    CLOSED = "closed"               # 收盘/非交易日


def get_market_state() -> MarketState:
    """判断当前A股市场状态"""
    now = datetime.now()
    weekday = now.weekday()
    if weekday >= 5:
        return MarketState.CLOSED

    t = now.hour * 100 + now.minute
    if 915 <= t < 925:
        return MarketState.PRE_OPEN
    elif 930 <= t < 1130:
        return MarketState.MORNING_SESSION
    elif 1130 <= t < 1300:
        return MarketState.LUNCH_BREAK
    elif 1300 <= t < 1500:
        return MarketState.AFTERNOON_SESSION
    else:
        return MarketState.CLOSED


def is_trading_time() -> bool:
    state = get_market_state()
    return state in (MarketState.MORNING_SESSION, MarketState.AFTERNOON_SESSION)


def is_a_share_trading_day(dt: datetime = None) -> bool:
    """简易交易日判断（排除周末，节假日需额外维护）"""
    dt = dt or datetime.now()
    return dt.weekday() < 5


class DataSourceBase:
    """数据源抽象基类，方便后续替换"""

    def fetch_realtime(self, codes: List[str]) -> Dict[str, dict]:
        """
        获取实时行情，返回 {code: {price, open, high, low, volume, amount, ...}}
        """
        raise NotImplementedError

    def fetch_daily_history(self, code: str, start_date: str, end_date: str) -> pd.DataFrame:
        raise NotImplementedError


class TencentDataSource(DataSourceBase):
    """
    腾讯行情数据源 — 稳定可靠的实时行情接口
    通过 qt.gtimg.cn 获取，无需认证，响应快速
    """

    QT_URL = "https://qt.gtimg.cn/q="

    def __init__(self):
        import requests
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://finance.qq.com",
        })

    @staticmethod
    def _code_to_tencent(code: str) -> str:
        """将纯数字代码转为腾讯格式（sh/sz前缀）"""
        if code.startswith(("sh", "sz")):
            return code
        if code.startswith(("6", "5", "9")):
            return f"sh{code}"
        return f"sz{code}"

    def fetch_realtime(self, codes: List[str]) -> Dict[str, dict]:
        if not codes:
            return {}

        tc_codes = [self._code_to_tencent(c) for c in codes]
        url = self.QT_URL + ",".join(tc_codes)

        try:
            resp = self._session.get(url, timeout=10)
            resp.raise_for_status()
        except Exception as e:
            logger.error(f"腾讯行情请求失败: {e}")
            raise

        result = {}
        text = resp.text
        for i, code in enumerate(codes):
            tc = tc_codes[i]
            try:
                tag = f'v_{tc}="'
                start = text.find(tag)
                if start < 0:
                    continue
                start += len(tag)
                end = text.find('"', start)
                if end < 0:
                    continue
                fields = text[start:end].split("~")
                if len(fields) < 50:
                    continue

                price = float(fields[3] or 0)
                if price <= 0:
                    continue

                prev_close = float(fields[4] or 0)
                open_p = float(fields[5] or 0)
                volume = float(fields[6] or 0)
                amount = float(fields[37] or 0)
                high = float(fields[33] or fields[3])
                low = float(fields[34] or fields[3])
                change_pct = float(fields[32] or 0)
                turnover = float(fields[38] or 0)
                amplitude = float(fields[43] or 0)

                result[code] = {
                    "code": code,
                    "name": fields[1],
                    "price": price,
                    "open": open_p,
                    "high": high,
                    "low": low,
                    "prev_close": prev_close,
                    "volume": volume,
                    "amount": amount * 10000 if amount < 1e8 else amount,
                    "change_pct": change_pct,
                    "turnover": turnover,
                    "amplitude": amplitude,
                    "timestamp": datetime.now().isoformat(),
                }
            except (ValueError, IndexError) as e:
                logger.warning(f"解析 {code} 行情失败: {e}")

        return result

    def fetch_daily_history(self, code: str, start_date: str, end_date: str) -> pd.DataFrame:
        from data.data_provider import get_stock_daily
        return get_stock_daily(code, start_date, end_date)


class AKShareDataSource(DataSourceBase):
    """AKShare 数据源 — 作为降级备用"""

    def __init__(self):
        self._last_fetch_time = 0
        self._min_interval = 3

    def fetch_realtime(self, codes: List[str]) -> Dict[str, dict]:
        import akshare as ak

        elapsed = time.time() - self._last_fetch_time
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)

        result = {}
        try:
            df = ak.stock_zh_a_spot_em()
            self._last_fetch_time = time.time()

            if df is None or df.empty:
                return result

            for code in codes:
                row = df[df["代码"] == code]
                if row.empty:
                    continue
                row = row.iloc[0]
                result[code] = {
                    "code": code,
                    "name": str(row.get("名称", "")),
                    "price": float(row.get("最新价", 0) or 0),
                    "open": float(row.get("今开", 0) or 0),
                    "high": float(row.get("最高", 0) or 0),
                    "low": float(row.get("最低", 0) or 0),
                    "prev_close": float(row.get("昨收", 0) or 0),
                    "volume": float(row.get("成交量", 0) or 0),
                    "amount": float(row.get("成交额", 0) or 0),
                    "change_pct": float(row.get("涨跌幅", 0) or 0),
                    "turnover": float(row.get("换手率", 0) or 0),
                    "amplitude": float(row.get("振幅", 0) or 0),
                    "timestamp": datetime.now().isoformat(),
                }
        except Exception as e:
            logger.error(f"AKShare实时行情获取失败: {e}")

        return result

    def fetch_daily_history(self, code: str, start_date: str, end_date: str) -> pd.DataFrame:
        from data.data_provider import get_stock_daily
        return get_stock_daily(code, start_date, end_date)


class FallbackDataSource(DataSourceBase):
    """多数据源自动降级：主力 → 备用"""

    def __init__(self, primary: DataSourceBase = None, fallback: DataSourceBase = None):
        self._primary = primary or TencentDataSource()
        self._fallback = fallback or AKShareDataSource()
        self._primary_failures = 0
        self._using_fallback = False

    def fetch_realtime(self, codes: List[str]) -> Dict[str, dict]:
        if not self._using_fallback:
            try:
                data = self._primary.fetch_realtime(codes)
                if data:
                    self._primary_failures = 0
                    return data
                self._primary_failures += 1
            except Exception as e:
                self._primary_failures += 1
                logger.warning(f"主数据源失败({self._primary_failures}): {e}")

            if self._primary_failures >= 3:
                logger.warning("主数据源连续失败，切换到备用数据源")
                self._using_fallback = True

        if self._using_fallback:
            try:
                data = self._fallback.fetch_realtime(codes)
                if data:
                    return data
            except Exception:
                pass
            # 备用也失败，切回主数据源重试
            self._using_fallback = False
            self._primary_failures = 0

        return {}

    def fetch_daily_history(self, code: str, start_date: str, end_date: str) -> pd.DataFrame:
        from data.data_provider import get_stock_daily
        return get_stock_daily(code, start_date, end_date)


class RealtimeDataFeed:
    """
    实时数据馈送管理器

    功能：
    - 定时轮询实时行情
    - 智能频率控制（交易时段活跃，非交易时段休眠）
    - 行情数据通过回调通知订阅者
    - 线程安全的启停控制
    """

    def __init__(self, codes: List[str],
                 data_source: DataSourceBase = None,
                 poll_interval: int = 30,
                 on_data: Callable = None,
                 on_error: Callable = None):
        """
        Args:
            codes: 监控的股票代码列表
            data_source: 数据源实例
            poll_interval: 交易时段轮询间隔（秒）
            on_data: 数据回调 fn(data: Dict[str, dict])
            on_error: 错误回调 fn(error: Exception)
        """
        self.codes = list(codes)
        self.data_source = data_source or AKShareDataSource()
        self.poll_interval = poll_interval
        self.on_data = on_data
        self.on_error = on_error

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._latest_data: Dict[str, dict] = {}
        self._consecutive_errors = 0
        self._max_consecutive_errors = 10
        self._total_fetches = 0
        self._total_errors = 0

    def start(self):
        """启动数据馈送（非阻塞，后台线程运行）"""
        with self._lock:
            if self._running:
                logger.warning("数据馈送已在运行中")
                return
            self._running = True

        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="DataFeed")
        self._thread.start()
        logger.info(f"数据馈送已启动: {len(self.codes)}只股票, 间隔{self.poll_interval}秒")

    def stop(self):
        """停止数据馈送"""
        with self._lock:
            self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=10)
        logger.info("数据馈送已停止")

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def latest_data(self) -> Dict[str, dict]:
        return self._latest_data.copy()

    @property
    def stats(self) -> dict:
        return {
            "running": self._running,
            "codes_count": len(self.codes),
            "total_fetches": self._total_fetches,
            "total_errors": self._total_errors,
            "consecutive_errors": self._consecutive_errors,
            "latest_data_count": len(self._latest_data),
        }

    def update_codes(self, codes: List[str]):
        """动态更新监控列表"""
        with self._lock:
            self.codes = list(codes)
        logger.info(f"监控列表已更新: {len(codes)}只股票")

    def _run_loop(self):
        """主循环"""
        logger.info("数据馈送循环启动")

        while self._running:
            try:
                state = get_market_state()

                if state == MarketState.CLOSED:
                    time.sleep(60)
                    continue

                if state == MarketState.LUNCH_BREAK:
                    time.sleep(30)
                    continue

                if state == MarketState.PRE_OPEN:
                    time.sleep(10)
                    continue

                self._fetch_and_notify()

                if self._consecutive_errors >= self._max_consecutive_errors:
                    logger.error(f"连续{self._consecutive_errors}次获取失败，暂停60秒")
                    if self.on_error:
                        self.on_error(RuntimeError(f"连续{self._consecutive_errors}次数据获取失败"))
                    time.sleep(60)
                    self._consecutive_errors = 0
                else:
                    time.sleep(self.poll_interval)

            except Exception as e:
                logger.error(f"数据馈送循环异常: {e}")
                time.sleep(10)

        logger.info("数据馈送循环退出")

    def _fetch_and_notify(self):
        """拉取行情并通知"""
        self._total_fetches += 1

        try:
            data = self.data_source.fetch_realtime(self.codes)

            if data:
                self._latest_data = data
                self._consecutive_errors = 0

                if self.on_data:
                    self.on_data(data)

                logger.debug(f"行情刷新: {len(data)}只股票")
            else:
                self._consecutive_errors += 1
                self._total_errors += 1
                logger.warning(f"行情数据为空 (连续失败: {self._consecutive_errors})")

        except Exception as e:
            self._consecutive_errors += 1
            self._total_errors += 1
            logger.error(f"行情获取异常: {e} (连续失败: {self._consecutive_errors})")
            if self.on_error and self._consecutive_errors >= 3:
                self.on_error(e)

    def fetch_once(self) -> Dict[str, dict]:
        """手动拉取一次（同步，用于初始化或测试）"""
        try:
            data = self.data_source.fetch_realtime(self.codes)
            if data:
                self._latest_data = data
            return data
        except Exception as e:
            logger.error(f"手动拉取失败: {e}")
            return {}
