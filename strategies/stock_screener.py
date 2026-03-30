"""
智能选股系统 —— 多维度综合评分筛选
每日自动从全A股中筛选出高质量候选股票

评分维度:
  1. 量价活跃度 (25%) — 成交额、换手率、量比
  2. 趋势动量   (25%) — 近期涨幅、60日趋势、年初至今表现
  3. 技术形态   (25%) — 均线多头排列、MACD状态、RSI适中
  4. 估值质量   (15%) — 市盈率合理、市净率、市值适中
  5. 资金关注度 (10%) — 振幅、涨速、盘中活跃度
"""

import logging
import time
import json
import subprocess
import sys
import tempfile
import os
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger("quant.screener")


class StockScreener:
    """多维度智能选股器"""

    DIMENSION_WEIGHTS = {
        "volume":    0.25,
        "momentum":  0.25,
        "technical": 0.25,
        "valuation": 0.15,
        "activity":  0.10,
    }

    DIMENSION_CN = {
        "volume": "量价活跃",
        "momentum": "趋势动量",
        "technical": "技术形态",
        "valuation": "估值质量",
        "activity": "资金关注",
    }

    def __init__(self, top_n: int = 20, cache_dir: str = "state"):
        self.top_n = top_n
        self.cache_dir = cache_dir
        self._last_result: List[Dict] = []
        self._last_run_date: str = ""
        self._last_run_time: str = ""
        self._load_cache()

    def _fetch_market_data(self, ak) -> "pd.DataFrame":
        """获取全市场行情，先尝试直接调用，失败则用子进程隔离"""
        import pandas as pd

        try:
            return ak.stock_zh_a_spot_em()
        except Exception as e:
            logger.warning(f"直接获取行情失败({e})，启用子进程模式")

        with tempfile.NamedTemporaryFile(suffix=".parquet", delete=False) as f:
            tmp_path = f.name

        script = (
            "import akshare as ak; "
            f"ak.stock_zh_a_spot_em().to_parquet(r'{tmp_path}')"
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True, text=True, timeout=180,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"子进程选股失败: {proc.stderr[-500:]}")
            df = pd.read_parquet(tmp_path)
            logger.info(f"子进程获取行情成功: {len(df)} 只")
            return df
        except subprocess.TimeoutExpired:
            raise RuntimeError("子进程获取行情超时(180s)")
        finally:
            import os
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    def run(self) -> List[Dict]:
        """执行全A股智能筛选，返回 top_n 只推荐股票"""
        import akshare as ak

        logger.info(f"智能选股开始 | 目标: {self.top_n} 只")
        t0 = time.time()

        # ===== Step 1: 获取全市场实时行情 =====
        df = self._fetch_market_data(ak)

        raw_count = len(df)
        logger.info(f"获取全A股行情(东方财富): {raw_count} 只")

        # 统一列名
        col_map = {
            "序号": "idx", "代码": "code", "名称": "name",
            "最新价": "price", "涨跌幅": "change_pct", "涨跌额": "change",
            "成交量": "volume", "成交额": "amount", "振幅": "amplitude",
            "最高": "high", "最低": "low", "今开": "open", "昨收": "prev_close",
            "量比": "vol_ratio", "换手率": "turnover_rate",
            "市盈率-动态": "pe", "市净率": "pb",
            "总市值": "total_mv", "流通市值": "float_mv",
            "涨速": "speed", "5分钟涨跌": "change_5min",
            "60日涨跌幅": "change_60d", "年初至今涨跌幅": "change_ytd",
        }
        df = df.rename(columns=col_map)

        for c in ["price", "change_pct", "volume", "amount", "amplitude",
                   "turnover_rate", "vol_ratio", "pe", "pb",
                   "total_mv", "float_mv", "speed", "change_5min",
                   "change_60d", "change_ytd"]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")

        # ===== Step 2: 基础过滤 =====
        df = self._basic_filter(df)
        logger.info(f"基础过滤后: {len(df)} 只")

        if df.empty:
            logger.warning("过滤后无候选股票")
            return self._last_result

        # ===== Step 3: 第一轮快速评分（基于实时行情） =====
        df = self._score_volume(df)
        df = self._score_momentum(df)
        df = self._score_valuation(df)
        df = self._score_activity(df)

        # 第一轮总分（不含技术维度）
        pre_weights = {k: v for k, v in self.DIMENSION_WEIGHTS.items() if k != "technical"}
        total_w = sum(pre_weights.values())
        df["pre_score"] = sum(
            df[f"{dim}_score"] * (w / total_w) for dim, w in pre_weights.items()
        )

        # 取 top 60 进入第二轮技术分析
        top_candidates = df.nlargest(min(60, len(df)), "pre_score").copy()

        # ===== Step 4: 第二轮技术分析（需要历史数据） =====
        top_candidates = self._score_technical(top_candidates)

        # ===== Step 5: 综合评分 =====
        top_candidates["total_score"] = sum(
            top_candidates[f"{dim}_score"] * w
            for dim, w in self.DIMENSION_WEIGHTS.items()
        )

        # 取 top_n
        result_df = top_candidates.nlargest(self.top_n, "total_score").copy()

        elapsed = time.time() - t0
        self._last_result = self._format_result(result_df)
        self._last_run_date = datetime.now().strftime("%Y-%m-%d")
        self._last_run_time = datetime.now().strftime("%H:%M:%S")
        self._save_cache()

        logger.info(
            f"智能选股完成 | 耗时: {elapsed:.1f}s | "
            f"筛选: {raw_count} → {len(df)} → {len(self._last_result)}"
        )
        for i, s in enumerate(self._last_result[:5], 1):
            logger.info(
                f"  Top{i}: {s['code']} {s['name']} "
                f"总分:{s['total_score']:.1f} "
                f"量价:{s['volume_score']:.0f} 动量:{s['momentum_score']:.0f} "
                f"技术:{s['technical_score']:.0f} 估值:{s['valuation_score']:.0f}"
            )

        return self._last_result

    # ==================== 基础过滤 ====================

    def _basic_filter(self, df: pd.DataFrame) -> pd.DataFrame:
        """过滤不适合交易的股票"""
        before = len(df)
        conditions = pd.Series(True, index=df.index)

        # 排除ST/*ST/退市
        if "name" in df.columns:
            conditions &= ~df["name"].str.contains(r"ST|退|N[A-Z]", case=False, na=False)

        # 排除停牌（成交额为0）
        conditions &= df["amount"].fillna(0) > 0

        # 排除价格异常
        conditions &= df["price"].fillna(0) >= 3     # 排除低价股
        conditions &= df["price"].fillna(9999) <= 200  # 排除超高价股

        # 排除涨跌停（流动性差）
        conditions &= df["change_pct"].fillna(0).abs() < 9.8

        # 排除新股（涨幅>15%的可能是新股）
        conditions &= df["change_pct"].fillna(0) < 15

        # 排除成交额过低（日成交额 < 5000万）
        conditions &= df["amount"].fillna(0) >= 5e7

        # 排除换手率过低
        conditions &= df["turnover_rate"].fillna(0) >= 0.5

        # 排除市值过小（< 30亿）
        conditions &= df["total_mv"].fillna(0) >= 3e9

        df = df[conditions].copy()
        logger.debug(f"基础过滤: {before} → {len(df)}")
        return df

    # ==================== 量价活跃度评分 ====================

    def _score_volume(self, df: pd.DataFrame) -> pd.DataFrame:
        """量价维度: 成交额排名、换手率、量比"""
        # 成交额排名百分位 (0~100)
        amount_pct = df["amount"].rank(pct=True) * 100

        # 换手率得分: 2%~8% 最佳，太高太低都扣分
        turnover = df["turnover_rate"].fillna(0)
        turnover_score = np.where(
            turnover.between(2, 8), 80 + (turnover - 2) / 6 * 20,
            np.where(turnover.between(1, 2), turnover * 40,
                     np.where(turnover.between(8, 15), 100 - (turnover - 8) * 5,
                              np.where(turnover > 15, 65 - (turnover - 15) * 2, 20)))
        )
        turnover_score = np.clip(turnover_score, 0, 100)

        # 量比得分: 1.5~3.0 最佳
        vol_ratio = df["vol_ratio"].fillna(1)
        vr_score = np.where(
            vol_ratio.between(1.5, 3.0), 80 + (vol_ratio - 1.5) / 1.5 * 20,
            np.where(vol_ratio.between(1.0, 1.5), 50 + (vol_ratio - 1.0) * 60,
                     np.where(vol_ratio.between(3.0, 5.0), 100 - (vol_ratio - 3.0) * 10,
                              np.where(vol_ratio < 1.0, vol_ratio * 50, 30)))
        )
        vr_score = np.clip(vr_score, 0, 100)

        df["volume_score"] = (amount_pct * 0.4 + turnover_score * 0.35 + vr_score * 0.25)
        return df

    # ==================== 趋势动量评分 ====================

    def _score_momentum(self, df: pd.DataFrame) -> pd.DataFrame:
        """动量维度: 日涨幅、60日趋势、年初至今"""

        # 日涨幅得分: 1%~5% 适度上涨最好
        chg = df["change_pct"].fillna(0)
        day_score = np.where(
            chg.between(1, 5), 70 + chg * 6,
            np.where(chg.between(0, 1), 50 + chg * 20,
                     np.where(chg.between(5, 9), 100 - (chg - 5) * 5,
                              np.where(chg.between(-2, 0), 40 + chg * 5, 20)))
        )
        day_score = np.clip(day_score, 0, 100)

        # 60日涨幅得分: 正趋势但不过热
        chg60 = df["change_60d"].fillna(0)
        m60_score = np.where(
            chg60.between(5, 30), 70 + (chg60 - 5) / 25 * 30,
            np.where(chg60.between(0, 5), 50 + chg60 * 4,
                     np.where(chg60.between(30, 60), 100 - (chg60 - 30) / 30 * 30,
                              np.where(chg60.between(-10, 0), 35 + chg60 * 1.5,
                                       np.where(chg60 > 60, 40, 20))))
        )
        m60_score = np.clip(m60_score, 0, 100)

        # 年初至今涨幅得分
        ytd = df["change_ytd"].fillna(0)
        ytd_score = np.where(
            ytd.between(0, 50), 60 + ytd * 0.8,
            np.where(ytd.between(-15, 0), 45 + ytd,
                     np.where(ytd > 50, 80 - (ytd - 50) * 0.3, 25))
        )
        ytd_score = np.clip(ytd_score, 0, 100)

        df["momentum_score"] = (day_score * 0.40 + m60_score * 0.35 + ytd_score * 0.25)
        return df

    # ==================== 技术形态评分（需要历史数据）====================

    def _score_technical(self, df: pd.DataFrame) -> pd.DataFrame:
        """技术维度: 均线排列、MACD、RSI（对候选股批量获取历史数据）"""
        from data.data_provider import get_stock_daily

        scores = []
        for _, row in df.iterrows():
            code = row["code"]
            try:
                hist = get_stock_daily(code)
                if hist.empty or len(hist) < 30:
                    scores.append(50)
                    continue
                score = self._calc_tech_score(hist)
                scores.append(score)
            except Exception:
                scores.append(50)

        df["technical_score"] = scores
        return df

    def _calc_tech_score(self, hist: pd.DataFrame) -> float:
        """基于历史数据计算技术评分"""
        close = hist["close"].values
        volume = hist["volume"].values if "volume" in hist.columns else None

        score = 0
        n = len(close)

        # 1) 均线多头排列 (MA5 > MA10 > MA20 > MA60) — 最高35分
        ma5 = close[-5:].mean() if n >= 5 else close[-1]
        ma10 = close[-10:].mean() if n >= 10 else close[-1]
        ma20 = close[-20:].mean() if n >= 20 else close[-1]
        ma60 = close[-60:].mean() if n >= 60 else close[-1]

        ma_order = 0
        if ma5 > ma10: ma_order += 1
        if ma10 > ma20: ma_order += 1
        if ma20 > ma60: ma_order += 1

        score += ma_order / 3 * 30

        # 价格在MA5上方加分
        if close[-1] > ma5:
            score += 5

        # 2) MACD 状态 — 最高30分
        if n >= 26:
            ema12 = pd.Series(close).ewm(span=12).mean().values
            ema26 = pd.Series(close).ewm(span=26).mean().values
            dif = ema12 - ema26
            dea = pd.Series(dif).ewm(span=9).mean().values
            macd = (dif - dea) * 2

            # MACD柱正转（金叉附近）
            if macd[-1] > 0 and macd[-2] <= 0:
                score += 30  # 刚金叉
            elif macd[-1] > 0 and dif[-1] > 0:
                score += 25  # MACD正且DIF正
            elif macd[-1] > 0:
                score += 20  # MACD正
            elif dif[-1] > dea[-1]:
                score += 15  # DIF在DEA上方（即将金叉）
            else:
                score += 5

        # 3) RSI 适中 — 最高20分
        if n >= 14:
            delta = pd.Series(close).diff()
            gain = delta.clip(lower=0).rolling(14).mean().iloc[-1]
            loss = (-delta.clip(upper=0)).rolling(14).mean().iloc[-1]
            rsi = 100 * gain / (gain + loss) if (gain + loss) > 0 else 50

            if 40 <= rsi <= 65:
                score += 20   # 最佳区间：不超买不超卖
            elif 30 <= rsi < 40:
                score += 15   # 偏低但有反弹可能
            elif 65 < rsi <= 75:
                score += 12   # 偏高但趋势强
            else:
                score += 5

        # 4) 成交量趋势 — 最高15分
        if volume is not None and n >= 10:
            recent_vol = volume[-5:].mean()
            prev_vol = volume[-10:-5].mean() if n >= 10 else volume[-5:].mean()
            if prev_vol > 0:
                vol_change = recent_vol / prev_vol
                if 1.2 <= vol_change <= 2.5:
                    score += 15  # 温和放量
                elif 1.0 <= vol_change < 1.2:
                    score += 10  # 量能持平
                elif vol_change > 2.5:
                    score += 8   # 放量过大
                else:
                    score += 5   # 缩量

        return min(score, 100)

    # ==================== 估值质量评分 ====================

    def _score_valuation(self, df: pd.DataFrame) -> pd.DataFrame:
        """估值维度: PE合理、PB合理、市值适中"""

        # PE得分: 10~30合理
        pe = df["pe"].fillna(999)
        pe_score = np.where(
            pe.between(10, 30), 80 + (30 - pe) / 20 * 20,
            np.where(pe.between(5, 10), 60 + (pe - 5) * 4,
                     np.where(pe.between(30, 60), 80 - (pe - 30) / 30 * 40,
                              np.where(pe.between(0, 5), 40 + pe * 4,
                                       np.where(pe < 0, 30, 20))))
        )
        pe_score = np.clip(pe_score, 0, 100)

        # PB得分: 1~5合理
        pb = df["pb"].fillna(999)
        pb_score = np.where(
            pb.between(1, 3), 85 + (3 - pb) / 2 * 15,
            np.where(pb.between(3, 5), 70 - (pb - 3) * 10,
                     np.where(pb.between(0.5, 1), 60 + (pb - 0.5) * 50,
                              np.where(pb > 5, 50 - (pb - 5) * 3, 30)))
        )
        pb_score = np.clip(pb_score, 0, 100)

        # 市值得分: 50亿~500亿最佳
        mv = df["float_mv"].fillna(0) / 1e8  # 转为亿
        mv_score = np.where(
            mv.between(50, 500), 80 + (mv - 50) / 450 * 20,
            np.where(mv.between(30, 50), 60 + (mv - 30) * 1,
                     np.where(mv.between(500, 2000), 80 - (mv - 500) / 1500 * 30,
                              np.where(mv > 2000, 50, 40)))
        )
        mv_score = np.clip(mv_score, 0, 100)

        df["valuation_score"] = (pe_score * 0.40 + pb_score * 0.30 + mv_score * 0.30)
        return df

    # ==================== 资金关注度评分 ====================

    def _score_activity(self, df: pd.DataFrame) -> pd.DataFrame:
        """资金关注度: 振幅、涨速"""

        # 振幅得分: 3%~8% 适中活跃
        amp = df["amplitude"].fillna(0)
        amp_score = np.where(
            amp.between(3, 8), 70 + (amp - 3) / 5 * 30,
            np.where(amp.between(1, 3), 40 + (amp - 1) * 15,
                     np.where(amp.between(8, 12), 90 - (amp - 8) * 10,
                              np.where(amp > 12, 40, 20)))
        )
        amp_score = np.clip(amp_score, 0, 100)

        # 涨速得分: 正涨速说明资金正在流入
        spd = df["speed"].fillna(0)
        spd_score = np.where(
            spd > 0, np.minimum(60 + spd * 20, 100),
            np.maximum(50 + spd * 10, 0)
        )
        spd_score = np.clip(spd_score, 0, 100)

        df["activity_score"] = (amp_score * 0.6 + spd_score * 0.4)
        return df

    # ==================== 结果格式化 ====================

    def _format_result(self, df: pd.DataFrame) -> List[Dict]:
        result = []
        for rank, (_, row) in enumerate(df.iterrows(), 1):
            result.append({
                "rank": rank,
                "code": str(row["code"]),
                "name": str(row.get("name", "")),
                "price": round(float(row.get("price", 0)), 2),
                "change_pct": round(float(row.get("change_pct", 0)), 2),
                "amount": round(float(row.get("amount", 0)) / 1e8, 2),  # 亿
                "turnover_rate": round(float(row.get("turnover_rate", 0)), 2),
                "pe": round(float(row.get("pe", 0)), 1),
                "float_mv": round(float(row.get("float_mv", 0)) / 1e8, 1),  # 亿
                "total_score": round(float(row.get("total_score", 0)), 1),
                "volume_score": round(float(row.get("volume_score", 0)), 1),
                "momentum_score": round(float(row.get("momentum_score", 0)), 1),
                "technical_score": round(float(row.get("technical_score", 0)), 1),
                "valuation_score": round(float(row.get("valuation_score", 0)), 1),
                "activity_score": round(float(row.get("activity_score", 0)), 1),
            })
        return result

    # ==================== 缓存管理 ====================

    def _cache_path(self) -> str:
        return os.path.join(self.cache_dir, "screener_result.json")

    def _save_cache(self):
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            data = {
                "date": self._last_run_date,
                "time": self._last_run_time,
                "top_n": self.top_n,
                "result": self._last_result,
            }
            with open(self._cache_path(), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.debug(f"保存选股缓存失败: {e}")

    def _load_cache(self):
        try:
            path = self._cache_path()
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._last_result = data.get("result", [])
                self._last_run_date = data.get("date", "")
                self._last_run_time = data.get("time", "")
                logger.info(f"加载选股缓存: {self._last_run_date} {self._last_run_time}, {len(self._last_result)} 只")
        except Exception:
            pass

    # ==================== 公共接口 ====================

    def get_result(self) -> Dict:
        return {
            "date": self._last_run_date,
            "time": self._last_run_time,
            "count": len(self._last_result),
            "stocks": self._last_result,
            "dimensions": self.DIMENSION_CN,
            "weights": self.DIMENSION_WEIGHTS,
        }

    def get_recommended_codes(self) -> List[str]:
        """获取推荐的股票代码列表"""
        return [s["code"] for s in self._last_result]

    @property
    def last_run_date(self) -> str:
        return self._last_run_date
