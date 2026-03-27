"""
策略7: 多因子选股策略
基于基本面因子（PE/PB/ROE/营收增长）打分排名选股
"""

import pandas as pd
import numpy as np
import akshare as ak
from typing import Dict, List
from strategies.base import BaseStrategy, Signal
import os
import time

FACTOR_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache")
os.makedirs(FACTOR_CACHE_DIR, exist_ok=True)


def _get_factor_data(code: str) -> dict:
    """获取个股基本面因子数据"""
    cache_path = os.path.join(FACTOR_CACHE_DIR, f"factor_{code}.json")

    # 缓存1天
    if os.path.exists(cache_path):
        age = time.time() - os.path.getmtime(cache_path)
        if age < 86400:
            import json
            try:
                with open(cache_path, "r") as f:
                    return json.load(f)
            except Exception:
                pass

    try:
        # 从AKShare获取个股基本面指标
        df = ak.stock_financial_abstract_ths(symbol=code)
        if df is None or df.empty:
            return {}

        result = {}
        # 尝试提取关键指标
        for _, row in df.iterrows():
            indicator = str(row.iloc[0]) if len(row) > 0 else ""
            value = row.iloc[1] if len(row) > 1 else None

            if "市盈率" in indicator and "动态" in indicator:
                try:
                    result["pe_ttm"] = float(value)
                except (ValueError, TypeError):
                    pass
            elif "市净率" in indicator:
                try:
                    result["pb"] = float(value)
                except (ValueError, TypeError):
                    pass
            elif "净资产收益率" in indicator:
                try:
                    result["roe"] = float(str(value).replace("%", ""))
                except (ValueError, TypeError):
                    pass

        # 缓存
        if result:
            import json
            with open(cache_path, "w") as f:
                json.dump(result, f)

        return result
    except Exception as e:
        return {}


def _get_stock_fundamentals() -> pd.DataFrame:
    """获取A股全市场基本面数据（用于排名）"""
    cache_path = os.path.join(FACTOR_CACHE_DIR, "fundamentals.parquet")
    if os.path.exists(cache_path):
        age = time.time() - os.path.getmtime(cache_path)
        if age < 86400:
            try:
                return pd.read_parquet(cache_path)
            except Exception:
                pass

    try:
        # 用AKShare获取行情数据（包含PE/PB等）
        df = ak.stock_zh_a_spot_em()
        if df is None or df.empty:
            return pd.DataFrame()

        # 标准化
        col_map = {
            "代码": "code", "名称": "name", "最新价": "price",
            "市盈率-动态": "pe_ttm", "市净率": "pb",
            "总市值": "market_cap", "流通市值": "float_cap",
            "换手率": "turnover", "涨跌幅": "pct_chg",
            "成交量": "volume", "成交额": "amount",
        }
        df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

        # 数值化
        for col in ["pe_ttm", "pb", "market_cap", "float_cap", "turnover", "price"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        # 过滤掉无效数据
        df = df.dropna(subset=["pe_ttm", "pb", "price"])
        df = df[df["price"] > 0]
        df = df[df["pe_ttm"] > 0]  # 去掉亏损股
        df = df[df["pb"] > 0]

        # 缓存
        df.to_parquet(cache_path, index=False)
        return df

    except Exception as e:
        print(f"[Factor] Failed to get fundamentals: {e}")
        return pd.DataFrame()


class FactorScoreStrategy(BaseStrategy):
    """
    多因子选股策略
    因子组合：PE(低好) + PB(低好) + 市值(小盘溢价) + 换手率(适中好)
    选出综合排名靠前的股票发出买入信号
    """

    def __init__(self, rebalance_days: int = 20, top_n: int = 5):
        super().__init__(name=f"多因子选股_{top_n}只")
        self.rebalance_days = rebalance_days
        self.top_n = top_n
        self._last_rebalance = None
        self._selected_stocks = []
        self._fundamental_cache = None
        self._cache_date = None

    def _score_stocks(self, available_codes: list, date: pd.Timestamp = None) -> List[tuple]:
        """对股票池进行因子打分（只在调仓日请求网络）"""
        # 用本地数据计算因子，不请求网络
        try:
            scores = []
            for code in available_codes:
                if code not in self._stock_data_cache:
                    continue
                df = self._stock_data_cache[code]
                if df.empty or len(df) < 20:
                    continue

                # 用价格数据近似因子：
                # 1. 近期动量（反向：跌得多的有均值回归价值）
                recent_ret = (df["close"].iloc[-1] / df["close"].iloc[-20] - 1) if len(df) >= 20 else 0
                momentum_score = max(0, 1 - recent_ret)  # 跌的得分高

                # 2. 波动率（低波动溢价）
                vol = df["close"].pct_change().std() * np.sqrt(250) if len(df) > 5 else 0.3
                vol_score = max(0, 1 - vol / 0.5)  # 波动率越低得分越高

                # 3. 量价配合（缩量下跌 = 好，放量下跌 = 差）
                vol_ratio = df["volume"].iloc[-1] / df["volume"].iloc[-20:].mean() if df["volume"].iloc[-20:].mean() > 0 else 1
                ret_today = (df["close"].iloc[-1] / df["close"].iloc[-2] - 1) if len(df) >= 2 else 0
                if ret_today < 0:
                    vp_score = max(0, 1 - vol_ratio / 3)  # 缩量下跌好
                else:
                    vp_score = min(1, vol_ratio / 2)  # 放量上涨好

                total = momentum_score * 0.4 + vol_score * 0.3 + vp_score * 0.3
                scores.append((code, total))

            scores.sort(key=lambda x: -x[1])
            return scores[:self.top_n]

        except Exception as e:
            print(f"[Factor] Scoring failed: {e}")
            return []

    def set_stock_data(self, stock_data: dict):
        """传入股票数据供因子计算"""
        self._stock_data_cache = stock_data

    def generate_signals(self, data: Dict[str, pd.DataFrame], date: pd.Timestamp) -> List[Signal]:
        signals = []

        # 缓存数据引用
        if not hasattr(self, '_stock_data_cache') or not self._stock_data_cache:
            self._stock_data_cache = data

        # 定期调仓
        if self._last_rebalance is not None:
            days_since = (date - self._last_rebalance).days
            if days_since < self.rebalance_days:
                return signals

        self._last_rebalance = date
        available_codes = list(data.keys())

        # 打分选股
        selected = self._score_stocks(available_codes, date)
        if not selected:
            return signals

        selected_codes = {code for code, _ in selected}
        selected_scores = {code: score for code, score in selected}

        for code in selected_codes:
            if code not in self._selected_stocks:
                score = selected_scores.get(code, 0)
                conf = min(1.0, score)
                signals.append(Signal(
                    code=code, date=date, direction=1,
                    weight=1.0 / len(selected_codes),
                    confidence=max(0.3, conf),
                    reason=f"因子入选(评分={score:.2f})",
                    strategy_type="revert"
                ))

        for code in self._selected_stocks:
            if code not in selected_codes:
                signals.append(Signal(
                    code=code, date=date, direction=-1,
                    confidence=0.5,
                    reason="因子剔除",
                    strategy_type="revert"
                ))

        self._selected_stocks = list(selected_codes)
        return signals
