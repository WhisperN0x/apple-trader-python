from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime
import pytz
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.database import db_manager
from app.core.security import encrypt_credential, get_secret_key
from app.brokers.executor import BrokerExecutor
from app.data.brokers_catalog import BROKERS_CATALOG
from app.agents.gemini_agent import GeminiAgent
from app.agents.orchestrator_agent import OrchestratorAgent
from app.services.notifier import NotifierService

BOGOTA_TZ = pytz.timezone("America/Bogota")
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

scheduler = AsyncIOScheduler(timezone=BOGOTA_TZ)

async def send_daily_summary():
    state = await db_manager.get_state()
    accounts = await db_manager.list_accounts()
    msg = (
        f"📊 *Reporte Diario Apple Trader (23:05 COT)*\n"
        f"• P&L Diario: ${state.get('daily_pnl', 0.0):.2f} USD\n"
        f"• Cuentas Vinculadas: {len(accounts)}\n"
        f"• Modo Día Bueno: {'Activo' if state.get('good_day_mode') else 'Normal'}"
    )
    await NotifierService.broadcast(msg)

@asynccontextmanager
async def lifespan(app: FastAPI):
    await db_manager.connect()
    scheduler.add_job(OrchestratorAgent.run_cycle, "interval", seconds=20, id="trading_cycle", replace_existing=True)
    scheduler.add_job(send_daily_summary, "cron", hour=23, minute=5, id="daily_report", replace_existing=True)
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)

app = FastAPI(title="Apple Trader — Revolut Edition", version="3.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

class AccountVerifyRequest(BaseModel):
    broker: str
    mode: str = "PAPER"
    api_key: str
    api_secret: str = ""
    account_id: str = ""

class AccountCreateRequest(BaseModel):
    label: str
    broker: str
    mode: str = "PAPER"
    api_key: str
    api_secret: str = ""
    account_id: str = ""
    symbols: list[str] = []

class AccountToggleRequest(BaseModel):
    enabled: bool

class BrokerGuideRequest(BaseModel):
    question: str
    broker_name: str = ""

class GoodDayRequest(BaseModel):
    enabled: bool

@app.get("/")
async def serve_pwa():
    return FileResponse(STATIC_DIR / "index.html")

@app.get("/manifest.json")
async def serve_manifest():
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")

@app.get("/sw.js")
async def serve_sw():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")

@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "service": "apple-trader-pwa",
        "bogota_time": datetime.now(BOGOTA_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    }

@app.get("/api/status")
async def public_ios_status():
    state = await db_manager.get_state()
    accounts = await db_manager.list_accounts()
    in_window, session_name = OrchestratorAgent.get_active_session_bogota()
    total_balance = sum(float(a.get("balance", 0.0)) for a in accounts if a.get("enabled"))
    return {
        "app": "Apple Trader",
        "status": "LOCKED" if state.get("kill_switch") else ("ACTIVE" if in_window else "STANDBY"),
        "session": session_name,
        "total_balance": round(total_balance, 2),
        "daily_pnl": round(float(state.get("daily_pnl", 0.0)), 2),
        "daily_target": state.get("good_day_target") if state.get("good_day_mode") else state.get("daily_target"),
        "active_accounts": len([a for a in accounts if a.get("enabled")]),
        "kill_switch": bool(state.get("kill_switch")),
    }

@app.get("/api/v1/dashboard")
async def get_dashboard():
    state = await db_manager.get_state()
    accounts = await db_manager.list_accounts()
    trades = await db_manager.list_trades(limit=30)
    in_window, session_name = OrchestratorAgent.get_active_session_bogota()
    safe_accounts = []
    for a in accounts:
        safe_accounts.append({
            "id": a.get("id"),
            "label": a.get("label"),
            "broker": a.get("broker"),
            "mode": a.get("mode"),
            "account_id": a.get("account_id", ""),
            "balance": round(float(a.get("balance", 0.0)), 2),
            "enabled": bool(a.get("enabled", True)),
            "symbols": a.get("symbols", []),
        })
    return {
        "state": state,
        "session": {"in_window": in_window, "name": session_name},
        "accounts": safe_accounts,
        "trades": trades,
        "logs": db_manager.memory_logs[:30],
        "brokers_catalog": BROKERS_CATALOG,
        "recovery_hint": f"AT-2026-{get_secret_key()[:4].upper()}",
    }

@app.post("/api/v1/accounts/verify")
async def verify_account_api(payload: AccountVerifyRequest):
    """Endpoint directo y funcional para el botón 'Verificar API' antes de guardar."""
    result = await BrokerExecutor.verify_credentials(
        broker=payload.broker,
        mode=payload.mode,
        api_key=payload.api_key,
        api_secret=payload.api_secret,
        account_id=payload.account_id,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "No se pudo verificar la API"))
    return result

@app.post("/api/v1/accounts")
async def add_account(payload: AccountCreateRequest):
    verify_res = await BrokerExecutor.verify_credentials(
        broker=payload.broker,
        mode=payload.mode,
        api_key=payload.api_key,
        api_secret=payload.api_secret,
        account_id=payload.account_id,
    )
    if not verify_res.get("ok"):
        raise HTTPException(status_code=400, detail=verify_res.get("error", "Error conectando con el bróker"))

    api_key_enc = encrypt_credential(payload.api_key.strip())
    api_secret_enc = encrypt_credential(payload.api_secret.strip())
    default_syms = next((b["default_symbols"] for b in BROKERS_CATALOG if b["id"] == payload.broker.lower()), ["AAPL"])

    doc = {
        "label": payload.label.strip(),
        "broker": payload.broker.lower().strip(),
        "mode": payload.mode.upper().strip(),
        "api_key_enc": api_key_enc,
        "api_secret_enc": api_secret_enc,
        "account_id": verify_res.get("account_id") or payload.account_id.strip(),
        "balance": float(verify_res.get("balance", 0.0)),
        "enabled": True,
        "symbols": payload.symbols if payload.symbols else default_syms[:2],
        "created_at": datetime.now(BOGOTA_TZ).isoformat(),
    }
    saved = await db_manager.save_account(doc)
    await db_manager.log_event("ACCOUNT", f"Cuenta '{payload.label}' ({payload.broker.upper()} {payload.mode}) vinculada y cifrada AES-256")
    return {"ok": True, "account": {"id": saved["id"], "label": saved["label"], "balance": saved["balance"]}}

@app.patch("/api/v1/accounts/{account_id}/toggle")
async def toggle_account(account_id: str, payload: AccountToggleRequest):
    await db_manager.toggle_account(account_id, payload.enabled)
    await db_manager.log_event("ACCOUNT", f"Cuenta {'activada (ON)' if payload.enabled else 'pausada (OFF)'}")
    return {"ok": True}

@app.delete("/api/v1/accounts/{account_id}")
async def remove_account(account_id: str):
    await db_manager.delete_account(account_id)
    await db_manager.log_event("ACCOUNT", "Cuenta eliminada de la bóveda")
    return {"ok": True}

@app.post("/api/v1/risk/good-day")
async def toggle_good_day(payload: GoodDayRequest):
    state = await db_manager.get_state()
    pnl = float(state.get("daily_pnl", 0.0))
    floor_lock = round(pnl * 0.90, 2) if payload.enabled and pnl > 0 else 0.0
    await db_manager.update_state({"good_day_mode": payload.enabled, "floor_lock": floor_lock})
    await db_manager.log_event("RISK", f"Modo Día Bueno {'ACTIVADO (Piso 90% = $' + str(floor_lock) + ')' if payload.enabled else 'DESACTIVADO'}")
    return {"ok": True, "floor_lock": floor_lock}

@app.post("/api/v1/risk/kill-switch")
async def trigger_kill_switch():
    await db_manager.update_state({"kill_switch": True})
    await db_manager.log_event("EMERGENCY", "KILL SWITCH ACTIVADO: Operativa detenida")
    await NotifierService.broadcast("🚨 *KILL SWITCH ACTIVADO* en Apple Trader.")
    return {"ok": True, "kill_switch": True}

@app.post("/api/v1/risk/reset-lock")
async def reset_kill_switch():
    await db_manager.update_state({"kill_switch": False})
    await db_manager.log_event("RISK", "Bloqueo Kill Switch levantado")
    return {"ok": True, "kill_switch": False}

@app.post("/api/v1/gemini/broker-guide")
async def gemini_broker_guide(payload: BrokerGuideRequest):
    answer = await GeminiAgent.ask_broker_guide(payload.question, payload.broker_name)
    return {"ok": True, "answer": answer}
