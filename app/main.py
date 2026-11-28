from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agents.medical_psych_agent import (
    diagnose_market_physiology,
    evaluate_trader_psychiatric_state,
    save_psych_checkin,
)
from app.agents.risk_agent import get_daily_pnl_status
from app.agents.smc_ml_agent import evaluate_signal_multimodal_clinical
from app.brokers.executor import execute_broker_order
from app.config.crypto_vault import encrypt_secret
from app.config.database import connect_db, get_db, memory_accounts, memory_state, memory_trades
from app.config.settings import (
    API_SECRET_KEY,
    AUTO_TRADE_ENABLED,
    BASE_STAKE_USD,
    MAX_STAKE_USD,
    PUBLIC_BASE_URL,
    SCAN_INTERVAL_SECONDS,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_WEBHOOK_SECRET,
)
from app.data.brokers_catalog import BROKERS_CATALOG
from app.services.chart_vision import generate_synthetic_ohlcv
from app.services.notifier import log_trade_to_notion, send_discord_alert, send_telegram_alert

app = FastAPI(title="Apple Trader v6.7 · Visión Médica & Psiquiátrica API")
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
scheduler = AsyncIOScheduler()


def verify_key(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    token = x_api_key or key
    if not token or token != API_SECRET_KEY:
        raise HTTPException(status_code=401, detail="X-API-Key inválida o faltante.")


class AccountCreate(BaseModel):
    broker_id: str
    environment: str = "PAPER"
    api_key: str
    api_secret: str = ""
    account_id: str = ""


class TradeExecuteRequest(BaseModel):
    account_id_ref: Optional[str] = None
    symbol: str
    side: str = "BUY"
    amount_usd: float = 10.0
    pnl_usd: float = 0.0
    bypass_clinical_warning: bool = False


class PsychCheckinRequest(BaseModel):
    mood: str = "SERENO"
    anxiety_level: float = 2.0
    fatigue_level: float = 2.0
    impulsivity_level: float = 2.0
    sleep_hours: float = 7.5
    notes: str = ""


class BotControlRequest(BaseModel):
    auto_trade_enabled: bool


async def _get_recent_trades(limit: int = 30):
    db = get_db()
    if db is not None:
        docs = []
        async for doc in db.trades.find().sort("created_at", -1).limit(limit):
            doc["_id"] = str(doc["_id"])
            if isinstance(doc.get("created_at"), datetime):
                doc["created_at"] = doc["created_at"].isoformat()
            docs.append(doc)
        return docs
    return [
        {**t, "created_at": t["created_at"].isoformat() if isinstance(t.get("created_at"), datetime) else t.get("created_at")}
        for t in memory_trades[:limit]
    ]


async def _get_auto_trade_flag() -> bool:
    db = get_db()
    if db is not None:
        st = await db.system_state.find_one({"_id": "global"})
        if st and "auto_trade_enabled" in st:
            return bool(st["auto_trade_enabled"])
    if "auto_trade_enabled" in memory_state:
        return bool(memory_state["auto_trade_enabled"])
    return AUTO_TRADE_ENABLED


async def autonomous_tick():
    if not await _get_auto_trade_flag():
        return
    pnl_status = await get_daily_pnl_status()
    if pnl_status["locked"]:
        return
    recent = await _get_recent_trades(20)
    psych = await evaluate_trader_psychiatric_state(recent)
    if psych["blocked"]:
        return


@app.on_event("startup")
async def on_startup():
    await connect_db()
    if not scheduler.running:
        scheduler.add_job(autonomous_tick, "interval", seconds=SCAN_INTERVAL_SECONDS, id="bot_loop", replace_existing=True)
        scheduler.start()


@app.get("/health")
async def health():
    return {
        "ok": True,
        "version": "6.7-med-psych",
        "stack": "Python FastAPI + Scikit-Learn + MongoDB Motor + Fernet + Gemini Multimodal Med-Psych",
        "status": "ONLINE",
    }


@app.get("/api/v1/status")
async def get_system_status(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    pnl = await get_daily_pnl_status()
    recent = await _get_recent_trades(20)
    psych = await evaluate_trader_psychiatric_state(recent)
    auto_enabled = await _get_auto_trade_flag()
    return {
        "ok": True,
        "auto_trade_enabled": auto_enabled,
        "pnl": pnl,
        "psychiatric_guard": psych,
    }


@app.post("/api/v1/bot/control")
async def control_bot(payload: BotControlRequest, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    db = get_db()
    if db is not None:
        await db.system_state.update_one(
            {"_id": "global"},
            {"$set": {"auto_trade_enabled": payload.auto_trade_enabled, "updated_at": datetime.now(timezone.utc)}},
            upsert=True,
        )
    memory_state["auto_trade_enabled"] = payload.auto_trade_enabled
    return {"ok": True, "auto_trade_enabled": payload.auto_trade_enabled}


@app.get("/api/v1/clinical/diagnostics")
async def clinical_diagnostics(
    symbol: str = Query(default="AAPL"),
    side: str = Query(default="BUY"),
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    df = generate_synthetic_ohlcv(symbol, bars=60)
    vitals = diagnose_market_physiology(df, symbol, side)
    recent = await _get_recent_trades(20)
    psych = await evaluate_trader_psychiatric_state(recent)
    return {
        "ok": True,
        "medical_vitals": vitals,
        "psychiatric_guard": psych,
    }


@app.post("/api/v1/clinical/psych-checkin")
async def post_psych_checkin(
    payload: PsychCheckinRequest,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    saved = await save_psych_checkin(payload.model_dump())
    recent = await _get_recent_trades(20)
    psych = await evaluate_trader_psychiatric_state(recent, self_report=saved)
    if psych["blocked"]:
        await send_telegram_alert(
            f"🧠 GUARDIA PSIQUIÁTRICA APPLE TRADER · BLOQUEO TERAPÉUTICO\n"
            f"Índice Distress: {psych['distress_score']}/100\n"
            f"Protocolo: {psych['protocol']}"
        )
    return {"ok": True, "checkin": saved, "psychiatric_guard": psych}


@app.get("/api/v1/brokers")
async def list_brokers():
    return {"ok": True, "brokers": BROKERS_CATALOG}


@app.get("/api/v1/accounts")
async def get_accounts(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    db = get_db()
    if db is not None:
        docs = []
        async for doc in db.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            doc.pop("api_key_enc", None)
            doc.pop("api_secret_enc", None)
            docs.append(doc)
        return {"ok": True, "accounts": docs}
    return {
        "ok": True,
        "accounts": [{k: v for k, v in a.items() if not k.endswith("_enc") and k != "created_at"} for a in memory_accounts],
    }


@app.post("/api/v1/accounts")
async def create_account(payload: AccountCreate, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    broker = next((b for b in BROKERS_CATALOG if b["id"] == payload.broker_id), None)
    if not broker:
        raise HTTPException(status_code=400, detail="Broker no encontrado en el catálogo.")

    masked = f"{payload.api_key[:4]}••••{payload.api_key[-3:]}" if len(payload.api_key) >= 7 else "••••"
    item = {
        "_id": str(int(datetime.now(timezone.utc).timestamp() * 1000)),
        "broker_id": broker["id"],
        "broker_name": broker["name"],
        "environment": payload.environment.upper(),
        "api_key_masked": masked,
        "api_key_enc": encrypt_secret(payload.api_key),
        "api_secret_enc": encrypt_secret(payload.api_secret),
        "account_id": payload.account_id,
        "created_at": datetime.now(timezone.utc),
    }

    db = get_db()
    if db is not None:
        res = await db.accounts.insert_one({**item})
        item["_id"] = str(res.inserted_id)
    else:
        memory_accounts.insert(0, item)

    return {"ok": True, "account": {k: v for k, v in item.items() if not k.endswith("_enc") and k != "created_at"}}


@app.delete("/api/v1/accounts/{acc_id}")
async def delete_account(acc_id: str, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    db = get_db()
    if db is not None:
        from bson import ObjectId
        try:
            await db.accounts.delete_one({"_id": ObjectId(acc_id)})
        except Exception:
            await db.accounts.delete_one({"_id": acc_id})
    else:
        memory_accounts[:] = [a for a in memory_accounts if str(a.get("_id")) != acc_id]
    return {"ok": True}


@app.get("/api/v1/trades")
async def get_trades(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    pnl_info = await get_daily_pnl_status()
    docs = await _get_recent_trades(30)
    return {"ok": True, "trades": docs, "pnl": pnl_info}


@app.post("/api/v1/trade/execute")
async def execute_trade(req: TradeExecuteRequest, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    pnl_info = await get_daily_pnl_status()
    if pnl_info["locked"]:
        raise HTTPException(status_code=403, detail=pnl_info["lock_reason"])

    recent_trades = await _get_recent_trades(20)
    psych_state = await evaluate_trader_psychiatric_state(recent_trades)
    if psych_state["blocked"]:
        raise HTTPException(
            status_code=423,
            detail=f"Bloqueo Psiquiátrico Preventivo ({psych_state['distress_score']}/100): {psych_state['protocol']}",
        )

    db = get_db()
    accounts = []
    if db is not None:
        async for doc in db.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            accounts.append(doc)
    else:
        accounts = memory_accounts

    if not accounts:
        raise HTTPException(status_code=400, detail="Primero registra una cuenta de bróker en Cuentas (Fernet).")

    account = next((a for a in accounts if str(a.get("_id")) == str(req.account_id_ref)), accounts[0])
    env = account.get("environment", "PAPER").upper()

    effective_amount = min(MAX_STAKE_USD, max(BASE_STAKE_USD * 0.5, req.amount_usd * psych_state["risk_multiplier"]))

    ai_eval = await evaluate_signal_multimodal_clinical(
        broker_name=account["broker_name"],
        symbol=req.symbol,
        side=req.side,
        amount_usd=effective_amount,
        environment=env,
        psych_state=psych_state,
    )

    vitals = ai_eval["medical_vitals"]
    if not vitals["approved"] and not req.bypass_clinical_warning:
        raise HTTPException(
            status_code=422,
            detail=f"Contraindicación Clínica ({vitals['clinical_score']}/100 · {vitals['cardiac_rhythm']}): {vitals['triage_level']}",
        )

    exec_res = await execute_broker_order(account, req.symbol, req.side, effective_amount)

    trade_doc = {
        "broker_id": account["broker_id"],
        "broker_name": account["broker_name"],
        "environment": env,
        "symbol": exec_res["symbol"],
        "side": exec_res["side"],
        "amount_usd": exec_res["amount_usd"],
        "pnl_usd": float(req.pnl_usd or 0.0),
        "status": exec_res["status"],
        "ml_probability": ai_eval["ml_probability"],
        "clinical_score": vitals["clinical_score"],
        "cardiac_rhythm": vitals["cardiac_rhythm"],
        "psych_distress": psych_state["distress_score"],
        "psych_status": psych_state["status"],
        "reason": ai_eval["reason"],
        "created_at": datetime.now(timezone.utc),
    }

    if db is not None:
        await db.trades.insert_one({**trade_doc})
    else:
        memory_trades.insert(0, trade_doc)

    alert_msg = (
        f"🍏 Apple Trader v6.7 · {exec_res['side']} {exec_res['symbol']} ({account['broker_name']} · {env})\n"
        f"💵 Dosis: ${exec_res['amount_usd']:.2f} USD | ML: {ai_eval['ml_probability']}%\n"
        f"🩺 Triage Médico: {vitals['clinical_score']}/100 ({vitals['cardiac_rhythm']})\n"
        f"🧠 Guardia Psiquiátrica: {psych_state['distress_score']}/100 ({psych_state['status']})\n"
        f"📋 Dictamen: {ai_eval['reason']}"
    )
    await send_telegram_alert(alert_msg)
    await send_discord_alert(alert_msg)
    await log_trade_to_notion(trade_doc)

    return {
        "ok": True,
        "execution": exec_res,
        "ai": {k: v for k, v in ai_eval.items() if k != "chart_preview_b64"},
        "chart_preview_b64": ai_eval["chart_preview_b64"],
        "psychiatric_guard": psych_state,
    }


@app.post("/api/v1/telegram/setup-webhook")
async def setup_telegram_webhook(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    if not TELEGRAM_BOT_TOKEN or not PUBLIC_BASE_URL:
        raise HTTPException(status_code=400, detail="Falta TELEGRAM_BOT_TOKEN o PUBLIC_BASE_URL en variables de entorno.")
    import httpx
    webhook_url = f"{PUBLIC_BASE_URL}/api/v1/telegram/webhook"
    body: Dict[str, Any] = {"url": webhook_url}
    if TELEGRAM_WEBHOOK_SECRET:
        body["secret_token"] = TELEGRAM_WEBHOOK_SECRET
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook", json=body)
        return {"ok": resp.status_code == 200, "webhook_url": webhook_url, "telegram": resp.json()}


@app.post("/api/v1/telegram/webhook")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: Optional[str] = Header(default=None)):
    if TELEGRAM_WEBHOOK_SECRET and x_telegram_bot_api_secret_token != TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="Secret token inválido.")
    update = await request.json()
    msg = update.get("message", {})
    text = str(msg.get("text", "")).strip()
    chat_id = str(msg.get("chat", {}).get("id", ""))

    if text.startswith("/clinica") or text.startswith("/salud"):
        parts = text.split()
        sym = parts[1].upper() if len(parts) > 1 else "AAPL"
        df = generate_synthetic_ohlcv(sym, bars=60)
        vitals = diagnose_market_physiology(df, sym, "BUY")
        recent = await _get_recent_trades(20)
        psych = await evaluate_trader_psychiatric_state(recent)
        await send_telegram_alert(
            f"🩺 Diagnóstico Médico {sym}: {vitals['clinical_score']}/100\n"
            f"Ritmo: {vitals['cardiac_rhythm']} | Inflamación: {vitals['inflammation_status']}\n"
            f"🧠 Estado Psiquiátrico: {psych['distress_score']}/100 ({psych['status']})\n"
            f"Protocolo: {psych['protocol']}",
            chat_id=chat_id,
        )
    elif text.startswith("/status"):
        pnl = await get_daily_pnl_status()
        await send_telegram_alert(
            f"🍏 Apple Trader v6.7 ONLINE\nPnL Hoy: ${pnl['daily_pnl_usd']:.2f} / Meta: ${pnl['daily_target_usd']:.2f}",
            chat_id=chat_id,
        )
    return {"ok": True}


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    return FileResponse(str(static_dir / "index.html"))
