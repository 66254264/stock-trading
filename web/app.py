"""
Web界面 v4 - Vue 3 SPA + 回测 + 实时监控 + 决策透明度
"""

import os
import sys
import json
import glob as _glob
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Optional

import asyncio
import logging as _logging

from fastapi import FastAPI, Request, Form, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

_ws_logger = _logging.getLogger("quant.ws")
_api_logger = _logging.getLogger("quant.api")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from data.data_provider import get_stock_daily, get_index_daily, get_stock_minute
from strategies.ma_cross import MACrossStrategy, TripleMAStrategy
from strategies.macd_strategy import MACDStrategy
from strategies.bollinger_strategy import BollingerBandStrategy
from strategies.rsi_strategy import RSIStrategy
from strategies.kdj_strategy import KDJStrategy
from strategies.momentum import MomentumStrategy
from strategies.factor_strategy import FactorScoreStrategy
from strategies.event_strategy import VolumeBreakoutStrategy, GapStrategy, ConsecutivePatternStrategy
from strategies.stat_arb import PairsRelativeStrengthStrategy, MeanReversionStrategy
from strategies.market_timing import MarketTimingStrategy, SectorRotationStrategy
from strategies.capital_flow import CapitalFlowStrategy
from engine.backtest_engine_v3 import MultiStrategyBacktestV3
from engine.walk_forward import WalkForwardAnalyzer
from monitor.trade_logger import TradeLogger

app = FastAPI(title="A股智能量化交易系统", version="4.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "web", "templates"))

FRONTEND_DIST = os.path.join(BASE_DIR, "frontend", "dist")
if os.path.isdir(os.path.join(FRONTEND_DIST, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="frontend-assets")

backtest_results = {}

# 交易引擎引用（由 main.py 设置）
_trading_engine = None

def set_trading_engine(engine):
    """供 main.py 调用，注入交易引擎实例"""
    global _trading_engine
    _trading_engine = engine
    engine._ws_broadcast_fn = _trigger_ws_broadcast


# ====================== WebSocket 实时推送 ======================

_ws_clients: list = []

@app.websocket("/ws/trading")
async def ws_trading_endpoint(websocket: WebSocket):
    await websocket.accept()
    _ws_clients.append(websocket)
    _ws_logger.info(f"WebSocket 客户端连接 | 当前 {len(_ws_clients)} 个")
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        if websocket in _ws_clients:
            _ws_clients.remove(websocket)
        _ws_logger.info(f"WebSocket 客户端断开 | 剩余 {len(_ws_clients)} 个")


async def broadcast_trading_status():
    """向所有 WebSocket 客户端广播最新交易状态（由引擎回调触发）"""
    if not _ws_clients or not _trading_engine:
        return
    try:
        payload = json.dumps({
            "type": "status_update",
            "status": _trading_engine.get_status(),
            "trades": _trading_engine.get_today_trades(),
            "alerts": _trading_engine.get_alerts_history(),
        }, default=str, ensure_ascii=False)
    except Exception as e:
        _ws_logger.error(f"WebSocket 序列化失败: {e}")
        return

    stale = []
    for ws in _ws_clients[:]:
        try:
            await ws.send_text(payload)
        except Exception:
            stale.append(ws)
    for ws in stale:
        if ws in _ws_clients:
            _ws_clients.remove(ws)


def _trigger_ws_broadcast():
    """同步上下文中触发异步广播（供引擎线程调用）"""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.ensure_future(broadcast_trading_status())
        else:
            loop.run_until_complete(broadcast_trading_status())
    except RuntimeError:
        try:
            loop = asyncio.new_event_loop()
            loop.run_until_complete(broadcast_trading_status())
        except Exception:
            pass

from strategies.adaptive_strategy import AdaptiveStrategy
from strategies.market_regime import MarketRegimeDetector

# ===== 新策略（实时交易用） =====
LIVE_STRATEGY_REGISTRY = {
    "自适应智能策略": lambda: AdaptiveStrategy(regime_detector=MarketRegimeDetector()),
}

# ===== 旧策略（回测兼容） =====
LEGACY_STRATEGY_REGISTRY = {
    "MA5_20": lambda: MACrossStrategy(5, 20),
    "MA10_30": lambda: MACrossStrategy(10, 30),
    "三均线": lambda: TripleMAStrategy(5, 10, 20),
    "MACD": lambda: MACDStrategy(12, 26, 9),
    "布林带": lambda: BollingerBandStrategy(20, 2.0),
    "RSI": lambda: RSIStrategy(14, 30, 70),
    "KDJ": lambda: KDJStrategy(9),
    "动量突破20": lambda: MomentumStrategy(20),
    "动量突破55": lambda: MomentumStrategy(55),
    "多因子选股": lambda: FactorScoreStrategy(rebalance_days=20, top_n=5),
    "放量突破2x": lambda: VolumeBreakoutStrategy(volume_mult=2.0),
    "放量突破3x": lambda: VolumeBreakoutStrategy(volume_mult=3.0),
    "跳空缺口": lambda: GapStrategy(gap_threshold=0.02),
    "连阳连阴": lambda: ConsecutivePatternStrategy(consecutive_n=3),
    "配对强弱": lambda: PairsRelativeStrengthStrategy(lookback=60, z_threshold=1.5),
    "均值回归": lambda: MeanReversionStrategy(lookback=20, z_buy=-2.0, z_sell=2.0),
    "行业轮动": lambda: SectorRotationStrategy(lookback=20),
    "北向资金流": lambda: CapitalFlowStrategy(flow_window=5),
}

STRATEGY_REGISTRY = {**LIVE_STRATEGY_REGISTRY, **LEGACY_STRATEGY_REGISTRY}


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    vue_index = os.path.join(FRONTEND_DIST, "index.html")
    if os.path.exists(vue_index):
        return FileResponse(vue_index, media_type="text/html")
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "strategies": list(STRATEGY_REGISTRY.keys()),
            "default_stocks": config.DEFAULT_STOCKS[:5],
        },
    )


@app.post("/api/backtest")
async def run_backtest(
    stocks: str = Form(...),
    strategies: str = Form(...),
    start_date: str = Form("20230101"),
    end_date: str = Form(""),
):
    stock_list = [s.strip() for s in stocks.split(",") if s.strip()]
    strategy_list = [s.strip() for s in strategies.split(",") if s.strip()]

    if not stock_list:
        stock_list = config.DEFAULT_STOCKS[:5]
    if not strategy_list:
        strategy_list = ["MA5_20", "MACD", "RSI", "KDJ", "布林带"]
    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")

    try:
        import time as _time
        stock_data = {}
        for i, code in enumerate(stock_list):
            print(f"Fetching {code}...")
            if i > 0:
                _time.sleep(0.5)
            try:
                df = get_stock_daily(code, start_date, end_date)
                if not df.empty and len(df) >= 100:
                    stock_data[code] = df
                    print(f"  {code}: {len(df)} rows")
                else:
                    print(f"  {code}: insufficient data ({len(df)} rows)")
            except Exception as e:
                print(f"  {code}: failed - {e}")

        if not stock_data:
            return JSONResponse({"error": "所有股票数据获取失败"}, status_code=400)

        strategies_list = []
        for name in strategy_list:
            if name in STRATEGY_REGISTRY:
                strategies_list.append(STRATEGY_REGISTRY[name]())

        # 自动加入大盘择时策略（用于风控）
        market_timing = MarketTimingStrategy(20, 60, 120)

        print(f"Running backtest v3: {len(strategies_list)} strategies, {len(stock_data)} stocks...")
        bt = MultiStrategyBacktestV3(strategies_list, enable_risk=True, market_timing=market_timing)
        equity, summary = bt.run(stock_data, start_date, end_date)

        benchmark = get_index_daily("000300", start_date, end_date)

        result = {
            "equity": {
                "dates": [d.strftime("%Y-%m-%d") for d in equity.index],
                "values": equity.values.tolist(),
            },
            "benchmark": {
                "dates": [d.strftime("%Y-%m-%d") for d in benchmark["date"]] if not benchmark.empty else [],
                "values": benchmark["close"].tolist() if not benchmark.empty else [],
            },
            "summary": {k: v for k, v in summary.items() if k not in ["策略权重"]},
            "strategy_weights": summary.get("策略权重", {}),
            "trades": bt.engine.get_trades_df().to_dict("records") if bt.engine.trades else [],
            "weight_history": [
                {"date": w["date"].strftime("%Y-%m-%d"), "weights": w["weights"]}
                for w in bt.weight_log
            ],
            "rule_stats": {
                "rejected_buys": bt.engine.rejected_buys,
                "rejected_sells": bt.engine.rejected_sells,
                "stop_loss_count": bt.engine.stop_loss_count,
                "风控阻止交易": bt.engine.risk_block_count,
                "熔断触发次数": bt.engine.melt_down_count,
                "风控等级": summary.get("风控等级", "正常 / Normal"),
                "仓位上限": summary.get("仓位上限", "100%"),
                "当前回撤": summary.get("当前回撤", "0%"),
                "年化波动率": summary.get("波动率", "0%"),
            },
        }

        backtest_results["latest"] = result
        backtest_results["engine"] = bt
        backtest_results["stock_data"] = stock_data

        return JSONResponse(result)

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/walkforward")
async def run_walkforward():
    """Walk-Forward过拟合检测"""
    stock_data = backtest_results.get("stock_data", {})
    if not stock_data:
        return JSONResponse({"error": "请先运行回测"}, status_code=400)

    try:
        strategies_list = []
        for name, factory in STRATEGY_REGISTRY.items():
            if name in ["MA5_20", "MACD", "RSI", "KDJ", "放量突破2x",
                        "配对强弱", "均值回归", "北向资金流"]:
                strategies_list.append(factory())

        def backtest_wrapper(data, start, end):
            mt = MarketTimingStrategy(20, 60, 120)
            bt = MultiStrategyBacktestV3(strategies_list, enable_risk=True, market_timing=mt)
            equity, summary = bt.run(data, start, end)
            return equity, summary

        # 确定回测区间
        earliest = min(df["date"].min() for df in stock_data.values())
        latest = max(df["date"].max() for df in stock_data.values())
        start_str = earliest.strftime("%Y%m%d")
        end_str = latest.strftime("%Y%m%d")

        wf = WalkForwardAnalyzer(train_window=200, test_window=80, step_size=80)
        report = wf.analyze(backtest_wrapper, stock_data, start_str, end_str)

        return JSONResponse({
            "overall_score": round(report.overall_score, 1),
            "overfit_ratio": round(report.overfit_ratio, 3),
            "is_overfit": report.is_overfit,
            "stability_score": round(report.stability_score, 1),
            "oos_sharpe": round(report.oos_sharpe, 3),
            "is_sharpe": round(report.is_sharpe, 3),
            "degradation": round(report.degradation, 3),
            "details": report.details,
            "windows": [
                {
                    "train": f"{w.train_start.strftime('%Y-%m-%d')} ~ {w.train_end.strftime('%Y-%m-%d')}",
                    "test": f"{w.test_start.strftime('%Y-%m-%d')} ~ {w.test_end.strftime('%Y-%m-%d')}",
                    "train_sharpe": round(w.train_sharpe, 2),
                    "test_sharpe": round(w.test_sharpe, 2),
                    "train_return": f"{w.train_return*100:.1f}%",
                    "test_return": f"{w.test_return*100:.1f}%",
                    "is_overfit": w.is_overfit,
                }
                for w in report.windows
            ],
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/result")
async def get_result():
    if "latest" not in backtest_results:
        return JSONResponse({"error": "请先运行回测"}, status_code=404)
    return JSONResponse(backtest_results["latest"])


@app.get("/api/strategies")
async def list_strategies():
    return JSONResponse({
        name: {"name": factory().name, "description": factory().get_description()}
        for name, factory in STRATEGY_REGISTRY.items()
    })


# ====================== 实时监控 API ======================

@app.get("/api/trading/status")
async def trading_status():
    """获取交易引擎状态"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动", "running": False})
    try:
        return JSONResponse(_trading_engine.get_status())
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/trading/today_trades")
async def today_trades():
    """获取今日交易"""
    if _trading_engine is None:
        return JSONResponse({"trades": []})
    try:
        return JSONResponse({"trades": _trading_engine.get_today_trades()})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/trading/alerts")
async def alerts_history():
    """获取报警历史"""
    if _trading_engine is None:
        return JSONResponse({"alerts": []})
    try:
        return JSONResponse({"alerts": _trading_engine.get_alerts_history()})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/trading/pause")
async def pause_engine(reason: str = Form("Web手动暂停")):
    """暂停交易引擎"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动"}, status_code=400)
    try:
        _trading_engine.pause(reason)
        return JSONResponse({"status": "paused", "reason": reason})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/trading/resume")
async def resume_engine():
    """恢复交易引擎"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动"}, status_code=400)
    try:
        result = _trading_engine.resume(confirm=True)
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/logs/trades/{date_str}")
async def get_trade_logs(date_str: str):
    """查看指定日期的交易日志"""
    trade_logger = TradeLogger()
    return JSONResponse({"trades": trade_logger.get_trades(date_str)})


@app.get("/api/logs/signals/{date_str}")
async def get_signal_logs(date_str: str):
    """查看指定日期的信号日志"""
    trade_logger = TradeLogger()
    return JSONResponse({"signals": trade_logger.get_signals(date_str)})


@app.get("/api/logs/risk/{date_str}")
async def get_risk_logs(date_str: str):
    """查看指定日期的风控事件"""
    trade_logger = TradeLogger()
    return JSONResponse({"events": trade_logger.get_risk_events(date_str)})


@app.get("/api/logs/dates")
async def get_log_dates():
    """获取有日志的日期列表"""
    trade_logger = TradeLogger()
    return JSONResponse({
        "trade_dates": trade_logger.get_available_dates("trades"),
        "signal_dates": trade_logger.get_available_dates("signals"),
        "risk_dates": trade_logger.get_available_dates("risk"),
    })


# ====================== 高级操控 API ======================

@app.post("/api/trading/update_stocks")
async def update_stocks(stocks: str = Form(...)):
    """运行时修改股票池"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动"}, status_code=400)
    codes = [s.strip() for s in stocks.split(",") if s.strip()]
    if not codes:
        return JSONResponse({"error": "股票池不能为空"}, status_code=400)
    _trading_engine.update_stock_codes(codes)
    return JSONResponse({"status": "ok", "stocks": codes})


@app.post("/api/trading/update_strategies")
async def update_strategies(strategies: str = Form(...)):
    """运行时切换策略组合"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动"}, status_code=400)
    names = [s.strip() for s in strategies.split(",") if s.strip()]
    if not names:
        return JSONResponse({"error": "策略列表不能为空"}, status_code=400)
    instances = []
    unknown = []
    for name in names:
        factory = STRATEGY_REGISTRY.get(name)
        if factory:
            instances.append(factory())
        else:
            unknown.append(name)
    if not instances:
        return JSONResponse({"error": f"未知策略: {unknown}"}, status_code=400)
    matched_keys = [n for n in names if STRATEGY_REGISTRY.get(n)]
    _trading_engine.update_strategies(instances, keys=matched_keys)
    return JSONResponse({"status": "ok", "strategies": [s.name for s in instances], "unknown": unknown})


@app.post("/api/trading/force_sell_all")
async def force_sell_all():
    """手动一键清仓"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动"}, status_code=400)
    results = _trading_engine.force_sell_all()
    return JSONResponse({"status": "ok", "sold": len(results), "details": results})


@app.post("/api/trading/reset_account")
async def reset_account():
    """重置模拟账户"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动"}, status_code=400)
    result = _trading_engine.reset_account()
    return JSONResponse(result)


@app.post("/api/trading/update_alert")
async def update_alert_config(
    enable_dingtalk: str = Form("false"),
    dingtalk_webhook: str = Form(""),
    enable_wechat: str = Form("false"),
    wechat_webhook: str = Form(""),
):
    """更新报警渠道配置"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动"}, status_code=400)
    cfg = {
        "enable_console": True,
        "enable_dingtalk": enable_dingtalk.lower() == "true",
        "dingtalk_webhook": dingtalk_webhook,
        "enable_wechat": enable_wechat.lower() == "true",
        "wechat_webhook": wechat_webhook,
    }
    _trading_engine.update_alert_config(cfg)
    return JSONResponse({"status": "ok", "config": cfg})


# ====================== 决策透明度 API ======================

@app.get("/api/trading/decisions")
async def trading_decisions():
    """获取最近决策数据（含每只股票五维评分）"""
    if _trading_engine is None:
        return JSONResponse({"error": "交易引擎未启动"}, status_code=400)
    try:
        return JSONResponse(_trading_engine.get_decisions())
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/trading/decision_history")
async def decision_history():
    """获取最近N条决策历史"""
    if _trading_engine is None:
        return JSONResponse({"history": []})
    try:
        return JSONResponse({"history": _trading_engine.get_decision_history()})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# ====================== 智能选股 API ======================

@app.get("/api/screener/result")
async def screener_result():
    """获取最新智能选股结果"""
    if _trading_engine is None:
        return JSONResponse({"stocks": [], "date": "", "count": 0})
    try:
        return JSONResponse(_trading_engine.get_screener_result())
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/screener/run")
async def screener_run(request: Request):
    """手动触发智能选股（支持 top_n 参数）"""
    if _trading_engine is None:
        return JSONResponse({"error": "引擎未启动"}, status_code=400)
    try:
        body = {}
        try:
            body = await request.json()
        except Exception:
            pass
        top_n = int(body.get("top_n", 20))
        _api_logger.info(f"[screener_run] 收到请求 | top_n={top_n} | raw body={body}")
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, lambda: _trading_engine.run_screener_manual(top_n=top_n))
        _api_logger.info(f"[screener_run] 选股完成 | top_n={top_n} | 返回数量={result.get('count', '?')}")
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/screener/merge")
async def screener_merge(request: Request):
    """将选中的股票合并到监控股票池"""
    if _trading_engine is None:
        return JSONResponse({"error": "引擎未启动"}, status_code=400)
    try:
        body = await request.json()
        codes = body.get("codes", [])
        if not codes:
            return JSONResponse({"error": "未选择股票"}, status_code=400)
        old_pool = list(_trading_engine.stock_codes)
        old_set = set(old_pool)
        added = [c for c in codes if c not in old_set]
        if added:
            merged = old_pool + added
            _trading_engine.update_stock_codes(merged)
        return JSONResponse({
            "success": True,
            "added": added,
            "added_count": len(added),
            "total_count": len(_trading_engine.stock_codes),
        })
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# ====================== 股票名称缓存（腾讯优先）======================

import akshare as ak
from data.data_provider import _fetch_realtime_tencent

_stock_name_cache: dict = {}
_stock_name_cache_ts: float = 0

def _ensure_name_cache():
    """懒加载并缓存 A 股代码→名称映射（腾讯优先，AKShare降级），每天刷新一次"""
    global _stock_name_cache, _stock_name_cache_ts
    import time
    if _stock_name_cache and (time.time() - _stock_name_cache_ts < 86400):
        return
    try:
        df = ak.stock_info_a_code_name()
        _stock_name_cache = dict(zip(df["code"].astype(str), df["name"]))
        _stock_name_cache_ts = time.time()
    except Exception:
        pass

def _get_stock_name(code: str) -> str:
    """获取股票名称：缓存 → 腾讯实时 → 空"""
    _ensure_name_cache()
    name = _stock_name_cache.get(code, "")
    if name:
        return name
    try:
        data = _fetch_realtime_tencent([code])
        if code in data and data[code].get("name"):
            _stock_name_cache[code] = data[code]["name"]
            return data[code]["name"]
    except Exception:
        pass
    return ""


@app.get("/api/data/stock_names")
async def stock_names(codes: str = Query("", description="逗号分隔的股票代码")):
    """批量查询股票代码→中文名称（腾讯补全缺失的名称）"""
    _ensure_name_cache()
    if codes:
        code_list = [c.strip() for c in codes.split(",") if c.strip()]
    else:
        code_list = list(_stock_name_cache.keys())[:50]
    result = {c: _stock_name_cache.get(c, "") for c in code_list}

    missing = [c for c, n in result.items() if not n]
    if missing:
        try:
            tc_data = _fetch_realtime_tencent(missing)
            for c in missing:
                if c in tc_data and tc_data[c].get("name"):
                    result[c] = tc_data[c]["name"]
                    _stock_name_cache[c] = tc_data[c]["name"]
        except Exception:
            pass
    return JSONResponse(result)


# ====================== K线数据 API ======================

_CN_TZ = pd.Timestamp.now(tz="Asia/Shanghai").tzinfo

def _to_china_ms(dt) -> int:
    """将 naive datetime 当作中国时间转为正确的 POSIX 毫秒时间戳"""
    ts = pd.Timestamp(dt)
    if ts.tzinfo is None:
        ts = ts.tz_localize("Asia/Shanghai")
    return int(ts.timestamp() * 1000)


@app.get("/api/data/kline/{code}")
async def get_kline(
    code: str,
    period: str = Query("daily", description="daily/1/5/15/30/60"),
    start_date: str = Query("", description="起始日期"),
    end_date: str = Query("", description="结束日期"),
):
    """获取K线数据（日线 + 分钟线）"""
    try:
        name = _get_stock_name(code)
        if period == "daily":
            sd = start_date if start_date else None
            ed = end_date if end_date else None
            df = get_stock_daily(code, sd, ed)
            if df.empty:
                return JSONResponse({"data": [], "code": code, "name": name, "period": period})
            records = []
            for _, row in df.iterrows():
                records.append({
                    "timestamp": _to_china_ms(row["date"]),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row.get("volume", 0)),
                })
            return JSONResponse({"data": records, "code": code, "name": name, "period": period})
        else:
            sd = start_date or None
            ed = end_date or None
            df = get_stock_minute(code, period, sd, ed)
            if df.empty:
                return JSONResponse({"data": [], "code": code, "name": name, "period": period})
            records = []
            for _, row in df.iterrows():
                ts = row.get("timestamp", row.get("date"))
                records.append({
                    "timestamp": _to_china_ms(ts),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row.get("volume", 0)),
                })
            return JSONResponse({"data": records, "code": code, "name": name, "period": period})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


# ====================== 权益历史 API ======================

@app.get("/api/trading/equity_history")
async def equity_history():
    """从持仓快照日志中提取权益历史"""
    try:
        logs_dir = os.path.join(BASE_DIR, "logs", "positions")
        if not os.path.isdir(logs_dir):
            return JSONResponse({"history": []})
        files = sorted(_glob.glob(os.path.join(logs_dir, "*_summary.json")))
        history = []
        for fp in files[-90:]:
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    d = json.load(f)
                bal = d.get("balance", {})
                history.append({
                    "date": d.get("timestamp", "")[:10],
                    "total": bal.get("total", 0),
                    "market_value": bal.get("market_value", 0),
                    "available": bal.get("available", 0),
                })
            except Exception:
                continue
        return JSONResponse({"history": history})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# Vue SPA 路由回退：所有非 /api 路径都返回 index.html
@app.get("/{full_path:path}", response_class=HTMLResponse)
async def spa_fallback(full_path: str):
    vue_index = os.path.join(FRONTEND_DIST, "index.html")
    if os.path.exists(vue_index) and not full_path.startswith("api"):
        return FileResponse(vue_index, media_type="text/html")
    return JSONResponse({"error": "Not found"}, status_code=404)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("web.app:app", host=config.WEB["host"], port=config.WEB["port"],
                reload=config.WEB["debug"])
