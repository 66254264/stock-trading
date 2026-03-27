"""
多周期数据处理
支持日线、周线、月线数据的统一获取与转换
"""

import pandas as pd
import numpy as np
from typing import Dict, Optional
from data.data_provider import get_stock_daily


def daily_to_weekly(df: pd.DataFrame) -> pd.DataFrame:
    """日线转周线"""
    if df.empty:
        return df

    df = df.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date")

    weekly = df.resample("W-FRI").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
        "amount": "sum",
    }).dropna(subset=["close"])

    weekly = weekly.reset_index()
    return weekly


def daily_to_monthly(df: pd.DataFrame) -> pd.DataFrame:
    """日线转月线"""
    if df.empty:
        return df

    df = df.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date")

    monthly = df.resample("ME").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
        "amount": "sum",
    }).dropna(subset=["close"])

    monthly = monthly.reset_index()
    return monthly


def get_multi_period_data(
    code: str,
    start_date: str,
    end_date: str,
    periods: list = None,
) -> Dict[str, pd.DataFrame]:
    """
    获取多周期数据
    :param periods: ["daily", "weekly", "monthly"]
    :return: {"daily": df, "weekly": df, "monthly": df}
    """
    if periods is None:
        periods = ["daily", "weekly", "monthly"]

    daily_df = get_stock_daily(code, start_date, end_date)
    if daily_df.empty:
        return {}

    result = {}
    if "daily" in periods:
        result["daily"] = daily_df
    if "weekly" in periods:
        result["weekly"] = daily_to_weekly(daily_df)
    if "monthly" in periods:
        result["monthly"] = daily_to_monthly(daily_df)

    return result


def add_multi_period_features(df_daily: pd.DataFrame) -> pd.DataFrame:
    """
    在日线数据上叠加周线/月线级别的特征
    比如：周线趋势方向、月线趋势方向
    """
    df = df_daily.copy()
    df["date"] = pd.to_datetime(df["date"])

    # 生成周线
    weekly = daily_to_weekly(df)
    if not weekly.empty:
        weekly["weekly_ma5"] = weekly["close"].rolling(5).mean()
        weekly["weekly_ma10"] = weekly["close"].rolling(10).mean()
        weekly["weekly_trend"] = np.where(
            weekly["weekly_ma5"] > weekly["weekly_ma10"], 1, -1
        )
        # 合并回日线
        weekly_merge = weekly[["date", "weekly_ma5", "weekly_ma10", "weekly_trend"]].copy()
        weekly_merge["date"] = pd.to_datetime(weekly_merge["date"])
        df = pd.merge_asof(df.sort_values("date"), weekly_merge.sort_values("date"),
                           on="date", direction="backward")

    # 生成月线
    monthly = daily_to_monthly(df_daily)
    if not monthly.empty:
        monthly["monthly_ma5"] = monthly["close"].rolling(3).mean()
        monthly["monthly_trend"] = np.where(
            monthly["close"] > monthly["monthly_ma5"], 1, -1
        )
        monthly_merge = monthly[["date", "monthly_ma5", "monthly_trend"]].copy()
        monthly_merge["date"] = pd.to_datetime(monthly_merge["date"])
        df = pd.merge_asof(df.sort_values("date"), monthly_merge.sort_values("date"),
                           on="date", direction="backward")

    return df
