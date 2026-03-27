"""
数据获取层 — 腾讯优先，AKShare 降级
支持日线/分钟级/实时行情数据，自动缓存，带指数退避重试
"""

import pandas as pd
import numpy as np
import akshare as ak
import os
import json
import time
import requests
from datetime import datetime, timedelta
from functools import lru_cache

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

# 全局设置 requests 超时，避免 AKShare 底层请求无限挂起
_ORIGINAL_GET = requests.Session.get
_ORIGINAL_POST = requests.Session.post

def _patched_get(self, url, **kwargs):
    kwargs.setdefault('timeout', 15)
    return _ORIGINAL_GET(self, url, **kwargs)

def _patched_post(self, url, **kwargs):
    kwargs.setdefault('timeout', 15)
    return _ORIGINAL_POST(self, url, **kwargs)

requests.Session.get = _patched_get
requests.Session.post = _patched_post


def _cache_path(key: str) -> str:
    safe = key.replace("/", "_").replace("\\", "_").replace(":", "_")
    return os.path.join(CACHE_DIR, f"{safe}.parquet")


def _read_cache(key: str, max_age_hours: int = 12):
    """读取缓存，默认 12 小时有效"""
    path = _cache_path(key)
    if os.path.exists(path):
        age = time.time() - os.path.getmtime(path)
        if age < max_age_hours * 3600:
            try:
                return pd.read_parquet(path)
            except Exception:
                return None
    return None


def _read_stale_cache(key: str):
    """网络失败时的备选：读取过期缓存（只要文件存在就用）"""
    path = _cache_path(key)
    if os.path.exists(path):
        try:
            return pd.read_parquet(path)
        except Exception:
            return None
    return None


def _write_cache(key: str, df: pd.DataFrame):
    try:
        df.to_parquet(_cache_path(key), index=False)
    except Exception:
        pass


def _code_to_tencent(code: str) -> str:
    """纯数字股票代码转腾讯格式 (sh/sz 前缀)"""
    if code.startswith(("sh", "sz")):
        return code
    if code.startswith(("6", "5", "9")):
        return f"sh{code}"
    return f"sz{code}"


_tencent_session = requests.Session()
_tencent_session.headers.update({
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://stockapp.finance.qq.com",
})


def _fetch_realtime_tencent(codes: list) -> dict:
    """通过腾讯 qt.gtimg.cn 批量获取实时行情（支持多只）"""
    if not codes:
        return {}
    tc_codes = [_code_to_tencent(c) for c in codes]
    url = f"https://qt.gtimg.cn/q={','.join(tc_codes)}"
    resp = _tencent_session.get(url, timeout=10)
    resp.raise_for_status()
    text = resp.text

    result = {}
    for raw_code, tc in zip(codes, tc_codes):
        tag = f'v_{tc}="'
        start = text.find(tag)
        if start < 0:
            continue
        end = text.find('"', start + len(tag))
        if end < 0:
            continue
        fields = text[start + len(tag):end].split("~")
        if len(fields) < 45:
            continue
        try:
            price = float(fields[3]) if fields[3] else 0
            if price <= 0:
                continue
            result[raw_code] = {
                "code": raw_code,
                "name": fields[1],
                "price": price,
                "open": float(fields[5] or 0),
                "high": float(fields[33] or 0),
                "low": float(fields[34] or 0),
                "prev_close": float(fields[4] or 0),
                "volume": float(fields[6] or 0),
                "amount": float(fields[37] or 0) * 10000 if float(fields[37] or 0) < 1e8 else float(fields[37] or 0),
                "change_pct": float(fields[32] or 0),
                "turnover": float(fields[38] or 0),
                "amplitude": float(fields[43] or 0),
                "pe": float(fields[39] or 0),
                "pb": float(fields[46] or 0) if len(fields) > 46 else 0,
                "total_mv": float(fields[45] or 0) * 10000 if len(fields) > 45 and fields[45] else 0,
                "float_mv": float(fields[44] or 0) * 10000 if len(fields) > 44 and fields[44] else 0,
                "timestamp": datetime.now().isoformat(),
            }
        except (ValueError, IndexError):
            continue
    return result


def _fetch_minute_tencent(code: str, period: str = "5", count: int = 300) -> pd.DataFrame:
    """通过腾讯接口获取分钟K线数据"""
    tc_code = _code_to_tencent(code)
    period_map = {"1": "m1", "5": "m5", "15": "m15", "30": "m30", "60": "m60"}
    tc_period = period_map.get(period, "m5")

    url = (
        f"https://ifzq.gtimg.cn/appstock/app/kline/mkline"
        f"?param={tc_code},{tc_period},,,{count}"
    )
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    stock_data = data.get("data", {}).get(tc_code, {})
    rows = stock_data.get(tc_period, [])
    if not rows:
        return pd.DataFrame()

    records = []
    for r in rows:
        if len(r) < 6:
            continue
        # 格式: [时间, open, close, high, low, volume, {}, amount]
        amount = float(r[7]) * 10000 if len(r) > 7 and not isinstance(r[7], dict) else 0
        records.append({
            "timestamp": r[0],
            "open": float(r[1]),
            "close": float(r[2]),
            "high": float(r[3]),
            "low": float(r[4]),
            "volume": float(r[5]),
            "amount": amount,
        })
    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    df["timestamp"] = pd.to_datetime(df["timestamp"], format="%Y%m%d%H%M")
    df["code"] = code
    df = df.sort_values("timestamp").reset_index(drop=True)
    return df


def _fetch_daily_tencent(code: str, start_date: str, end_date: str) -> pd.DataFrame:
    """通过腾讯接口获取日线数据（AKShare 挂掉时的降级方案）"""
    if code.startswith(("6", "5", "9")):
        tc_code = f"sh{code}"
    else:
        tc_code = f"sz{code}"

    sd = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:]}"
    ed = f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:]}"
    url = (
        f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        f"?param={tc_code},day,{sd},{ed},800,qfq"
    )

    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    stock_data = data.get("data", {}).get(tc_code, {})
    rows = stock_data.get("qfqday") or stock_data.get("day", [])
    if not rows:
        return pd.DataFrame()

    records = []
    for r in rows:
        if len(r) < 6:
            continue
        records.append({
            "date": r[0],
            "open": float(r[1]),
            "close": float(r[2]),
            "high": float(r[3]),
            "low": float(r[4]),
            "volume": float(r[5]),
        })
    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    df["date"] = pd.to_datetime(df["date"])
    df["amount"] = 0.0
    df["turnover"] = 0.0
    df["code"] = code
    df = df.sort_values("date").reset_index(drop=True)
    return df


def get_stock_daily(code: str, start_date: str = None, end_date: str = None, retries: int = 2) -> pd.DataFrame:
    """
    获取个股日线数据
    优先级：缓存 → 腾讯日线（主力）→ AKShare（降级）→ 过期缓存
    """
    if start_date is None:
        start_date = (datetime.now() - timedelta(days=365 * 3)).strftime("%Y%m%d")
    if end_date is None:
        end_date = datetime.now().strftime("%Y%m%d")

    cache_key = f"daily_{code}_{start_date}_{end_date}"
    cached = _read_cache(cache_key)
    if cached is not None:
        return cached

    # 主力：腾讯日线
    try:
        df = _fetch_daily_tencent(code, start_date, end_date)
        if not df.empty and len(df) >= 10:
            _write_cache(cache_key, df)
            return df
    except Exception as e:
        print(f"[腾讯日线] {code} 失败: {e}")

    # 降级：AKShare
    last_err = None
    for attempt in range(retries + 1):
        try:
            if attempt > 0:
                wait = min(2 ** attempt, 8)
                time.sleep(wait)

            df = ak.stock_zh_a_hist(
                symbol=code,
                period="daily",
                start_date=start_date,
                end_date=end_date,
                adjust="qfq"
            )
            if df is None or df.empty:
                break

            col_map = {
                "日期": "date", "开盘": "open", "最高": "high",
                "最低": "low", "收盘": "close", "成交量": "volume",
                "成交额": "amount", "换手率": "turnover",
                "振幅": "amplitude", "涨跌幅": "pct_chg",
                "涨跌额": "change", "股票代码": "stock_code",
            }
            df = df.rename(columns=col_map)

            keep_cols = ["date", "open", "high", "low", "close", "volume", "amount", "turnover"]
            df = df[[c for c in keep_cols if c in df.columns] + [c for c in df.columns if c in ["pct_chg", "change", "amplitude"]]]

            for col in ["date"]:
                if col in df.columns:
                    df[col] = pd.to_datetime(df[col])

            for col in ["open", "high", "low", "close", "volume", "amount"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            df = df.sort_values("date").reset_index(drop=True)
            df["code"] = code

            _write_cache(cache_key, df)
            return df

        except Exception as e:
            last_err = e
            if attempt < retries:
                print(f"[AKShare] {code} 第{attempt+1}次失败: {type(e).__name__}")

    # 所有接口失败，尝试使用过期缓存
    stale = _read_stale_cache(cache_key)
    if stale is not None:
        print(f"[数据降级] {code}: 使用本地缓存")
        return stale

    print(f"[数据获取失败] {code}: {last_err}")
    return pd.DataFrame()


def _fetch_index_tencent(code: str, start_date: str, end_date: str) -> pd.DataFrame:
    """通过腾讯接口获取指数日线数据"""
    idx_map = {
        "000300": "sh000300", "000001": "sh000001", "399001": "sz399001",
        "399006": "sz399006", "000016": "sh000016", "000905": "sh000905",
    }
    tc_code = idx_map.get(code, f"sh{code}")

    sd = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:]}"
    ed = f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:]}"
    url = (
        f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        f"?param={tc_code},day,{sd},{ed},800,"
    )

    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    stock_data = data.get("data", {}).get(tc_code, {})
    rows = stock_data.get("day", stock_data.get("qfqday", []))
    if not rows:
        return pd.DataFrame()

    records = []
    for r in rows:
        if len(r) < 6:
            continue
        records.append({
            "date": r[0],
            "open": float(r[1]),
            "close": float(r[2]),
            "high": float(r[3]),
            "low": float(r[4]),
            "volume": float(r[5]),
        })

    df = pd.DataFrame(records)
    df["date"] = pd.to_datetime(df["date"])
    df["amount"] = 0.0
    df["code"] = code
    df = df.sort_values("date").reset_index(drop=True)
    return df


def get_index_daily(code: str = "000300", start_date: str = None, end_date: str = None,
                    retries: int = 2) -> pd.DataFrame:
    """
    获取指数日线数据
    优先级：缓存 → 腾讯（主力）→ AKShare（降级）→ 过期缓存
    """
    if start_date is None:
        start_date = (datetime.now() - timedelta(days=365 * 3)).strftime("%Y%m%d")
    if end_date is None:
        end_date = datetime.now().strftime("%Y%m%d")

    cache_key = f"index_{code}_{start_date}_{end_date}"
    cached = _read_cache(cache_key)
    if cached is not None:
        return cached

    # 主力：腾讯指数
    try:
        df = _fetch_index_tencent(code, start_date, end_date)
        if not df.empty and len(df) >= 10:
            _write_cache(cache_key, df)
            return df
    except Exception as e:
        print(f"[腾讯指数] {code} 失败: {e}")

    # 降级：AKShare
    last_err = None
    for attempt in range(retries + 1):
        try:
            if attempt > 0:
                wait = min(2 ** attempt, 8)
                time.sleep(wait)

            df = ak.index_zh_a_hist(
                symbol=code,
                period="daily",
                start_date=start_date,
                end_date=end_date
            )
            if df is None or df.empty:
                break

            col_map = {
                "日期": "date", "开盘": "open", "最高": "high",
                "最低": "low", "收盘": "close", "成交量": "volume",
                "成交额": "amount", "换手率": "turnover",
                "振幅": "amplitude", "涨跌幅": "pct_chg",
                "涨跌额": "change"
            }
            df = df.rename(columns=col_map)
            df["date"] = pd.to_datetime(df["date"])
            for col in ["open", "high", "low", "close", "volume"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.sort_values("date").reset_index(drop=True)
            df["code"] = code

            _write_cache(cache_key, df)
            return df

        except Exception as e:
            last_err = e
            if attempt < retries:
                print(f"[AKShare指数] {code} 第{attempt+1}次失败: {type(e).__name__}")

    stale = _read_stale_cache(cache_key)
    if stale is not None:
        print(f"[指数降级] {code}: 使用本地缓存")
        return stale

    print(f"[指数数据获取失败] {code}: {last_err}")
    return pd.DataFrame()


def get_stock_realtime(code: str) -> dict:
    """获取个股实时行情（腾讯优先 → AKShare降级）"""
    # 腾讯优先
    try:
        result = _fetch_realtime_tencent([code])
        if code in result:
            return result[code]
    except Exception as e:
        print(f"[腾讯实时] {code} 失败: {e}")

    # AKShare 降级
    try:
        df = ak.stock_zh_a_spot_em()
        row = df[df["代码"] == code]
        if row.empty:
            return {}
        row = row.iloc[0]
        return {
            "code": code,
            "name": row.get("名称", ""),
            "price": float(row.get("最新价", 0)),
            "change_pct": float(row.get("涨跌幅", 0)),
            "volume": float(row.get("成交量", 0)),
            "amount": float(row.get("成交额", 0)),
            "high": float(row.get("最高", 0)),
            "low": float(row.get("最低", 0)),
            "open": float(row.get("今开", 0)),
            "prev_close": float(row.get("昨收", 0)),
        }
    except Exception as e:
        print(f"[实时行情获取失败] {code}: {e}")
        return {}


def get_batch_realtime_tencent(codes: list) -> dict:
    """批量获取实时行情（纯腾讯接口，供选股等模块调用）"""
    all_result = {}
    batch_size = 50
    for i in range(0, len(codes), batch_size):
        batch = codes[i:i+batch_size]
        try:
            data = _fetch_realtime_tencent(batch)
            all_result.update(data)
        except Exception as e:
            print(f"[腾讯批量行情] 批次{i//batch_size+1}失败: {e}")
    return all_result


def get_stock_list() -> list:
    """获取A股股票列表"""
    try:
        df = ak.stock_info_a_code_name()
        return df["code"].tolist()
    except Exception:
        return []


def get_stock_minute(code: str, period: str = "5",
                     start_date: str = None, end_date: str = None,
                     retries: int = 2) -> pd.DataFrame:
    """
    获取个股分钟级K线数据（腾讯优先 → AKShare降级）
    period: "1", "5", "15", "30", "60"
    """
    if start_date is None:
        start_date = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d 09:30:00")
    if end_date is None:
        end_date = datetime.now().strftime("%Y-%m-%d 15:00:00")

    cache_key = f"min_{code}_{period}_{start_date[:10]}_{end_date[:10]}"
    cached = _read_cache(cache_key, max_age_hours=0.5)
    if cached is not None:
        return cached

    # 主力：腾讯分钟K线
    try:
        df = _fetch_minute_tencent(code, period, 300)
        if not df.empty and len(df) >= 5:
            _write_cache(cache_key, df)
            return df
    except Exception as e:
        print(f"[腾讯分钟K线] {code} 失败: {e}")

    # 降级：AKShare
    last_err = None
    for attempt in range(retries + 1):
        try:
            if attempt > 0:
                time.sleep(min(2 ** attempt, 8))

            df = ak.stock_zh_a_hist_min_em(
                symbol=code,
                period=period,
                start_date=start_date,
                end_date=end_date,
            )
            if df is None or df.empty:
                break

            col_map = {
                "时间": "timestamp", "开盘": "open", "最高": "high",
                "最低": "low", "收盘": "close", "成交量": "volume",
                "成交额": "amount", "最新价": "avg_price",
            }
            df = df.rename(columns=col_map)

            keep = ["timestamp", "open", "high", "low", "close", "volume", "amount"]
            df = df[[c for c in keep if c in df.columns]]

            if "timestamp" in df.columns:
                df["timestamp"] = pd.to_datetime(df["timestamp"])
            for col in ["open", "high", "low", "close", "volume", "amount"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            df = df.sort_values("timestamp").reset_index(drop=True)
            df["code"] = code

            _write_cache(cache_key, df)
            return df

        except Exception as e:
            last_err = e
            if attempt < retries:
                print(f"[AKShare分钟K线] {code} 第{attempt+1}次失败: {type(e).__name__}")

    stale = _read_stale_cache(cache_key)
    if stale is not None:
        print(f"[分钟K线降级] {code}: 使用本地缓存")
        return stale

    print(f"[分钟K线获取失败] {code}: {last_err}")
    return pd.DataFrame()


# ============ 测试用 ============
if __name__ == "__main__":
    print("测试数据获取...")
    df = get_stock_daily("000001", "20250101", "20251231")
    print(f"平安银行 日线数据: {len(df)} 条")
    if not df.empty:
        print(df.head())
        print(df.columns.tolist())
