"""
A股特殊规则处理
涨跌停限制、停牌检测、T+1规则
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple


class AShareRules:
    """A股交易规则引擎"""

    # 涨跌停幅度（默认主板10%）
    LIMIT_UP_RATE = 0.10
    LIMIT_DOWN_RATE = 0.10
    # 创业板/科创板 20%
    GEM_STAR_RATE = 0.20
    # 北交所 30%
    BSE_RATE = 0.30
    # ST股 5%
    ST_RATE = 0.05
    # 新股前5天无涨跌停
    NEW_STOCK_FREE_DAYS = 5

    # 涨停板最少封单量（万股），低于此视为"烂板"
    WEAK_SEAL_THRESHOLD = 50

    @staticmethod
    def _get_limit_rate(code: str) -> float:
        """根据股票代码返回涨跌停幅度"""
        if code.startswith(("300", "301")):
            return AShareRules.GEM_STAR_RATE
        if code.startswith("688"):
            return AShareRules.GEM_STAR_RATE
        if code.startswith(("8", "43", "83", "87", "92")):
            return AShareRules.BSE_RATE
        return AShareRules.LIMIT_UP_RATE

    @staticmethod
    def is_limit_up(row: pd.Series, prev_close: float = None, code: str = None) -> bool:
        """判断是否涨停"""
        if prev_close is None or prev_close <= 0:
            return False
        rate = AShareRules._get_limit_rate(code) if code else AShareRules.LIMIT_UP_RATE
        limit_price = round(prev_close * (1 + rate), 2)
        if pd.isna(row.get("high")) or pd.isna(row.get("close")):
            return False
        return abs(row["close"] - limit_price) < 0.01 and row["high"] >= limit_price

    @staticmethod
    def is_limit_down(row: pd.Series, prev_close: float = None, code: str = None) -> bool:
        """判断是否跌停"""
        if prev_close is None or prev_close <= 0:
            return False
        rate = AShareRules._get_limit_rate(code) if code else AShareRules.LIMIT_UP_RATE
        limit_price = round(prev_close * (1 - rate), 2)
        if pd.isna(row.get("low")) or pd.isna(row.get("close")):
            return False
        return abs(row["close"] - limit_price) < 0.01 and row["low"] <= limit_price

    @staticmethod
    def is_suspended(row: pd.Series) -> bool:
        """判断是否停牌（成交量为0）"""
        return row.get("volume", 0) == 0 or pd.isna(row.get("volume"))

    @staticmethod
    def can_buy(row: pd.Series, prev_row: pd.Series = None, code: str = None) -> Tuple[bool, str]:
        """
        判断当日是否可以买入
        返回: (是否可买, 原因)
        """
        if AShareRules.is_suspended(row):
            return False, "停牌"

        if prev_row is not None and not pd.isna(prev_row.get("close")):
            prev_close = prev_row["close"]

            if AShareRules.is_limit_up(row, prev_close, code):
                return False, "涨停封板"

            if AShareRules.is_limit_down(row, prev_close, code):
                return False, "跌停不买"

        return True, "可买"

    @staticmethod
    def can_sell(row: pd.Series, prev_row: pd.Series = None,
                 buy_date: pd.Timestamp = None, current_date: pd.Timestamp = None,
                 code: str = None) -> Tuple[bool, str]:
        """
        判断当日是否可以卖出
        返回: (是否可卖, 原因)
        """
        if buy_date is not None and current_date is not None:
            if buy_date == current_date:
                return False, "T+1当日不可卖"

        if AShareRules.is_suspended(row):
            return False, "停牌"

        if prev_row is not None and not pd.isna(prev_row.get("close")):
            prev_close = prev_row["close"]
            if AShareRules.is_limit_down(row, prev_close, code):
                return False, "跌停封板"

        return True, "可卖"

    @staticmethod
    def add_rule_flags(df: pd.DataFrame, code: str = None) -> pd.DataFrame:
        """为DataFrame添加涨跌停/停牌标记列"""
        df = df.copy()
        df["prev_close"] = df["close"].shift(1)

        df["is_limit_up"] = df.apply(
            lambda r: AShareRules.is_limit_up(r, r.get("prev_close"), code), axis=1)
        df["is_limit_down"] = df.apply(
            lambda r: AShareRules.is_limit_down(r, r.get("prev_close"), code), axis=1)
        df["is_suspended"] = df.apply(AShareRules.is_suspended, axis=1)

        # 换手率异常低也可能停牌
        if "turnover" in df.columns:
            df.loc[df["turnover"] < 0.01, "is_suspended"] = True

        return df


class SlippageModel:
    """
    动态滑点模型
    根据市值、换手率、波动率动态调整滑点
    """

    # 基础滑点（万分之几）
    BASE_SLIPPAGE_BPS = 10  # 0.1%

    @staticmethod
    def estimate_slippage(
        volume: float,
        amount: float,
        turnover: float,
        amplitude: float,
        is_buy: bool = True,
    ) -> float:
        """
        估算滑点比例
        :param volume: 成交量（手）
        :param amount: 成交额（元）
        :param turnover: 换手率(%)
        :param amplitude: 振幅(%)
        :param is_buy: 是否买入
        :return: 滑点比例 (如 0.002 = 0.2%)
        """
        base = SlippageModel.BASE_SLIPPAGE_BPS / 10000

        # 流动性调整：成交量越小，滑点越大
        if volume < 10000:  # 日成交量 < 1万手
            liquidity_mult = 3.0
        elif volume < 50000:
            liquidity_mult = 2.0
        elif volume < 200000:
            liquidity_mult = 1.5
        else:
            liquidity_mult = 1.0

        # 波动率调整：振幅越大，滑点越大
        if amplitude > 8:
            vol_mult = 2.0
        elif amplitude > 5:
            vol_mult = 1.5
        elif amplitude > 3:
            vol_mult = 1.2
        else:
            vol_mult = 1.0

        # 换手率调整：换手率极低 = 流动性差
        if turnover is not None and turnover > 0:
            if turnover < 0.5:
                turnover_mult = 2.5
            elif turnover < 1.0:
                turnover_mult = 1.5
            else:
                turnover_mult = 1.0
        else:
            turnover_mult = 2.0

        slippage = base * liquidity_mult * vol_mult * turnover_mult

        # 买入滑点稍大（主动性买单容易推高价格）
        if is_buy:
            slippage *= 1.2

        # 上下限
        slippage = max(slippage, base * 0.5)   # 最低5bps
        slippage = min(slippage, 0.005)         # 最高0.5%

        return slippage
