from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import random

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agents.neural_ml_engine import neural_engine
from app.agents.remy_brain import remy_chat
from app.brokers.multi_broker import broker_router
from app.core.config import settings
from app.core.database import db_manager
from app.core.security import encrypt_secret
from app.services.notifications import broadcast_trade_alert

scheduler = AsyncIOScheduler()


async def autonomous_trading_cycle():
    state = await db_manager.get_bot_state()
    if not state.get("is_running"):
        return

    accounts = await db_manager.list_accounts()
    active_accounts = [a for a in accounts if a.get("is_active")]
    if not active_accounts:
        await db_manager.update_bot_state({
            "is_running": False,
            "pause_reason": "Pausado automáticamente: no hay ninguna cuenta con el interruptor 'Operar' encendido.",
        })
        return

    watchlist = state.get("watchlist") or ["AAPL", "BTC/USD", "EUR_USD"]
    symbol = state.get("selected_symbol") or watchlist[0]
    candles = await broker_router.get_candles(symbol, limit=60)
    analysis = neural_engine.extract_features(candles)

    now_iso = datetime.now(timezone.utc).isoformat()
    min_conf = float(state.get("min_ml_confidence", 0.58))

    if analysis["side"] == "HOLD" or analysis["hybrid_confidence"] < min_conf:
        await db_manager.update_bot_state({
            "last_scan_at": now_iso,
            "last_signal_summary": (
                f"Escaneo {symbol}: {analysis['pattern']} | Confianza Neuronal "
                f"{round(analysis['hybrid_confidence']*100, 1)}% (mínimo {round(min_conf*100)}%). Esperando mejor entrada."
            ),
        })
        return

    entry = float(analysis["last_price"])
    sl_pct = float(state.get("sl_percent", settings.DEFAULT_SL_PERCENT)) / 100.0
    tp_pct = float(state.get("tp_percent", settings.DEFAULT_TP_PERCENT)) / 100.0
    risk_usd = float(state.get("risk_per_trade_usd", 2.0))

    if analysis["side"] == "BUY":
        sl_price = round(entry * (1.0 - sl_pct), 4)
        tp_price = round(entry * (1.0 + tp_pct), 4)
    else:
        sl_price = round(entry * (1.0 + sl_pct), 4)
        tp_price = round(entry * (1.0 - tp_pct), 4)

    for acc in active_accounts:
        daily_pnl = float(acc.get("daily_pnl", 0.0))
        if daily_pnl <= float(state.get("daily_stop_loss_usd", -3.5)):
            await db_manager.update_account(acc["id"], {"is_active": False})
            continue

        order = await broker_router.execute_order(
            account=acc,
            symbol=symbol,
            side=analysis["side"],
            amount_usd=risk_usd,
            entry_price=entry,
            stop_loss=sl_price,
            take_profit=tp_price,
        )

        won = random.random() < analysis["hybrid_confidence"]
        pnl_usd = round(risk_usd * (tp_pct / sl_pct) * 0.65, 2) if won else round(-risk_usd * 0.55, 2)
        new_balance = round(float(acc.get("balance", 1000.0)) + pnl_usd, 2)
        new_daily = round(daily_pnl + pnl_usd, 2)

        await db_manager.update_account(acc["id"], {
            "balance": new_balance,
            "equity": new_balance,
            "daily_pnl": new_daily,
            "last_trade_symbol": symbol,
            "last_trade_side": analysis["side"],
        })

        trade_doc = {
            **order,
            "pnl_usd": pnl_usd,
            "result": "WIN" if pnl_usd >= 0 else "LOSS",
            "pattern": analysis["pattern"],
            "neural_confidence": analysis["hybrid_confidence"],
            "rsi": analysis["rsi"],
        }
        await db_manager.add_trade(trade_doc)
        await broadcast_trade_alert(
            f"Apple Trader • {symbol} ({analysis['side']})",
            f"Cuenta: {acc.get('name')} | Patrón: {analysis['pattern']} | Confianza ML: {round(analysis['hybrid_confidence']*100,1)}% | PnL: ${pnl_usd:+.2f}",
        )

    await db_manager.update_bot_state({
        "last_scan_at": now_iso,
        "last_signal_summary": f"Última ejecución en {symbol} ({analysis['side']}) • Confianza {round(analysis['hybrid_confidence']*100, 1)}%",
    })


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db_manager.connect()
    scheduler.add_job(autonomous_trading_cycle, "interval", seconds=15, id="autonomous_cycle", replace_existing=True)
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title=settings.APP_NAME, version=settings.VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")


def verify_auth(x_api_key: Optional[str] = Header(default=None)):
    if not settings.API_SECRET_KEY:
        return True
    if x_api_key in (settings.API_SECRET_KEY, settings.MASTER_RECOVERY_KEY):
        return True
    raise HTTPException(status_code=401, detail="Clave de acceso inválida. Usa tu API_SECRET_KEY o clave maestra Remy.")


class AccountCreate(BaseModel):
    name: str
    broker: str = "ALPACA"
    mode: str = "PAPER"
    api_key: str = ""
    api_secret: str = ""
    initial_balance: float = 1000.0
    currency: str = "USD"
    default_symbol: str = "AAPL"


class BotToggleRequest(BaseModel):
    is_running: bool
    symbol: Optional[str] = None
    account_id: Optional[str] = None


class BotParamsUpdate(BaseModel):
    selected_symbol: Optional[str] = None
    risk_per_trade_usd: Optional[float] = None
    sl_percent: Optional[float] = None
    tp_percent: Optional[float] = None
    daily_target_usd: Optional[float] = None
    daily_stop_loss_usd: Optional[float] = None
    min_ml_confidence: Optional[float] = None


class ChatRequest(BaseModel):
    message: str


@app.get("/")
async def serve_index():
    return FileResponse("static/index.html")


@app.get("/sw.js")
async def serve_service_worker():
    sw_lines = [
        "self.addEventListener('install', (e) => { self.skipWaiting(); });",
        "self.addEventListener('activate', (e) => { e.waitUntil(clients.claim()); });",
        "self.addEventListener('fetch', (e) => { e.respondWith(fetch(e.request).catch(() => caches.match(e.request))); });",
    ]
    return Response(content="\n".join(sw_lines), media_type="application/javascript")


@app.get("/favicon.ico")
async def serve_favicon():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="16" fill="#0f172a"/><text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle" font-size="34">🍏</text></svg>'
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/api/v1/health")
async def health():
    return {"status": "ok", "version": settings.VERSION, "mongo_connected": db_manager.db is not None}


@app.post("/api/v1/auth/verify")
async def auth_verify(_: bool = Depends(verify_auth)):
    return {"authenticated": True, "master_recovery_hint": "Disponible"}


@app.get("/api/v1/dashboard")
async def get_dashboard(_: bool = Depends(verify_auth)):
    raw_accounts = await db_manager.list_accounts()
    trades = await db_manager.list_trades(limit=50)
    bot_state = await db_manager.get_bot_state()

    enriched_accounts: List[Dict[str, Any]] = []
    total_balance = 0.0
    total_equity = 0.0
    total_daily_pnl = 0.0

    for idx, acc in enumerate(raw_accounts):
        acc_id = str(acc.get("id") or f"acc-{idx}")
        summary = await broker_router.fetch_account_summary(acc)
        bal = float(summary.get("balance", acc.get("balance", 0.0)))
        eq = float(summary.get("equity", bal))
        dpnl = float(summary.get("daily_pnl", acc.get("daily_pnl", 0.0)))
        total_balance += bal
        total_equity += eq
        total_daily_pnl += dpnl

        enriched_accounts.append({
            "id": acc_id,
            "name": acc.get("name", f"Cuenta #{idx+1}"),
            "broker": acc.get("broker", "SIMULATOR"),
            "mode": acc.get("mode", "PAPER"),
            "is_active": bool(acc.get("is_active", False)),
            "balance": bal,
            "equity": eq,
            "buying_power": float(summary.get("buying_power", bal)),
            "daily_pnl": dpnl,
            "currency": summary.get("currency", "USD"),
            "status": summary.get("status", "READY"),
            "default_symbol": acc.get("default_symbol", bot_state.get("selected_symbol", "AAPL")),
            "last_trade_symbol": acc.get("last_trade_symbol", "—"),
            "last_trade_side": acc.get("last_trade_side", "—"),
        })

    symbol = bot_state.get("selected_symbol", "AAPL")
    candles = await broker_router.get_candles(symbol, limit=60)
    neural = neural_engine.extract_features(candles)

    wins = [t for t in trades if float(t.get("pnl_usd", 0)) > 0]
    losses = [t for t in trades if float(t.get("pnl_usd", 0)) < 0]
    gross_profit = round(sum(float(t.get("pnl_usd", 0)) for t in wins), 2)
    gross_loss = round(abs(sum(float(t.get("pnl_usd", 0)) for t in losses)), 2)
    win_rate = round((len(wins) / len(trades)) * 100.0, 1) if trades else 0.0
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (gross_profit if gross_profit > 0 else 1.0)

    return {
        "bot_state": bot_state,
        "accounts": enriched_accounts,
        "portfolio": {
            "total_balance": round(total_balance, 2),
            "total_equity": round(total_equity, 2),
            "total_daily_pnl": round(total_daily_pnl, 2),
            "active_accounts_count": len([a for a in enriched_accounts if a["is_active"]]),
            "win_rate": win_rate,
            "profit_factor": profit_factor,
            "total_trades": len(trades),
            "gross_profit": gross_profit,
            "gross_loss": gross_loss,
        },
        "neural": neural,
        "recent_trades": trades[:15],
    }


@app.post("/api/v1/accounts")
async def create_account(payload: AccountCreate, _: bool = Depends(verify_auth)):
    doc = {
        "name": payload.name.strip() or f"{payload.broker} {payload.mode}",
        "broker": payload.broker.upper().strip(),
        "mode": payload.mode.upper().strip(),
        "api_key_enc": encrypt_secret(payload.api_key.strip()),
        "api_secret_enc": encrypt_secret(payload.api_secret.strip()),
        "initial_balance": float(payload.initial_balance),
        "balance": float(payload.initial_balance),
        "equity": float(payload.initial_balance),
        "daily_pnl": 0.0,
        "currency": payload.currency.upper(),
        "default_symbol": payload.default_symbol.upper().strip(),
        "is_active": settings.AUTO_START_ON_ACCOUNT_SAVE,
    }
    saved = await db_manager.save_account(doc)
    await db_manager.update_bot_state({"selected_symbol": saved["default_symbol"]})
    return {"status": "created", "account": saved}


@app.post("/api/v1/accounts/{account_id}/toggle")
async def toggle_account(account_id: str, _: bool = Depends(verify_auth)):
    acc = await db_manager.get_account(account_id)
    if not acc:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")
    new_active = not bool(acc.get("is_active", False))
    updated = await db_manager.update_account(account_id, {"is_active": new_active})
    if new_active:
        await db_manager.update_bot_state({
            "is_running": True,
            "pause_reason": "",
            "selected_symbol": acc.get("default_symbol") or "AAPL",
        })
    return {"status": "ok", "account": updated}


@app.delete("/api/v1/accounts/{account_id}")
async def remove_account(account_id: str, _: bool = Depends(verify_auth)):
    ok = await db_manager.delete_account(account_id)
    return {"deleted": ok}


@app.post("/api/v1/bot/toggle")
async def toggle_bot(payload: BotToggleRequest, _: bool = Depends(verify_auth)):
    accounts = await db_manager.list_accounts()
    if payload.is_running:
        if not accounts:
            raise HTTPException(status_code=400, detail="Primero registra al menos una cuenta en el panel de Cuentas.")
        if not any(a.get("is_active") for a in accounts):
            target_id = payload.account_id or accounts[0]["id"]
            await db_manager.update_account(target_id, {"is_active": True})
        updates: Dict[str, Any] = {"is_running": True, "pause_reason": ""}
        if payload.symbol:
            updates["selected_symbol"] = payload.symbol.upper().strip()
        state = await db_manager.update_bot_state(updates)
        await autonomous_trading_cycle()
        return {"status": "running", "bot_state": state}

    state = await db_manager.update_bot_state({
        "is_running": False,
        "pause_reason": "Detenido manualmente por el usuario desde el panel principal.",
    })
    return {"status": "paused", "bot_state": state}


@app.post("/api/v1/bot/params")
async def update_params(payload: BotParamsUpdate, _: bool = Depends(verify_auth)):
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "selected_symbol" in updates:
        updates["selected_symbol"] = str(updates["selected_symbol"]).upper().strip()
    state = await db_manager.update_bot_state(updates)
    return {"status": "updated", "bot_state": state}


@app.get("/api/v1/chart/{symbol:path}")
async def get_chart_data(symbol: str, _: bool = Depends(verify_auth)):
    clean_symbol = symbol.upper().strip() or "AAPL"
    candles = await broker_router.get_candles(clean_symbol, limit=80)
    analysis = neural_engine.extract_features(candles)
    state = await db_manager.get_bot_state()

    entry = float(analysis["last_price"])
    sl_pct = float(state.get("sl_percent", settings.DEFAULT_SL_PERCENT)) / 100.0
    tp_pct = float(state.get("tp_percent", settings.DEFAULT_TP_PERCENT)) / 100.0

    is_sell = analysis["side"] == "SELL"
    stop_loss = round(entry * (1.0 + sl_pct if is_sell else 1.0 - sl_pct), 4)
    take_profit = round(entry * (1.0 - tp_pct if is_sell else 1.0 + tp_pct), 4)

    return {
        "symbol": clean_symbol,
        "candles": candles,
        "analysis": analysis,
        "levels": {
            "entry": entry,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
        },
    }


@app.get("/api/v1/chat/history")
async def chat_history(_: bool = Depends(verify_auth)):
    return {"messages": await db_manager.get_chat_history(limit=25)}


@app.post("/api/v1/chat/remy")
async def chat_with_remy(payload: ChatRequest, _: bool = Depends(verify_auth)):
    msg = payload.message.strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Escribe un mensaje para Remy.")

    await db_manager.save_chat_message("user", msg)
    accounts = await db_manager.list_accounts()
    trades = await db_manager.list_trades(limit=50)
    bot_state = await db_manager.get_bot_state()
    candles = await broker_router.get_candles(bot_state.get("selected_symbol", "AAPL"), limit=60)
    neural_snap = neural_engine.extract_features(candles)
    history = await db_manager.get_chat_history(limit=12)

    result = await remy_chat.reply(msg, accounts, trades, bot_state, neural_snap, history)
    await db_manager.save_chat_message("assistant", result["reply"], {"engine": result["engine"]})
    return result
