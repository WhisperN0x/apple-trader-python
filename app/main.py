from datetime import datetime
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agents.orchestrator_agent import MultiAgentOrchestrator
from app.brokers.executor import execute_broker_order, fetch_market_candles, verify_broker_credentials
from app.config.database import connect_db, get_db, memory_accounts, memory_logs, memory_trades
from app.config.security import encrypt_secret
from app.config.settings import API_SECRET_KEY, GEMINI_API_KEY
from app.data.brokers_catalog import BROKERS_CATALOG, SERVER_ENV_NOTICE
from app.services.notifier import broadcast_event, log_trade_to_notion

BOGOTA_TZ = ZoneInfo("America/Bogota")
app = FastAPI(title="Apple Trader Python 5-Agents + Gemini AI")
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

scheduler = AsyncIOScheduler(timezone=BOGOTA_TZ)
orchestrator = MultiAgentOrchestrator()


def verify_key(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    token = x_api_key or key
    if not token or token != API_SECRET_KEY:
        raise HTTPException(status_code=401, detail="X-API-Key inválida o faltante.")


class AccountCreate(BaseModel):
    label: str = "Cuenta Principal"
    broker_id: str
    environment: str = "PAPER"
    api_key: str
    api_secret: str = ""
    account_id: str = ""
    risk_usd: float = 10.0
    auto_enabled: bool = True


class AccountVerifyRequest(BaseModel):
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


class GeminiBrokerQuestion(BaseModel):
    question: str
    broker_id: str = ""


class RecoverRequest(BaseModel):
    master_secret: str


async def _load_all_accounts() -> list[dict]:
    database = get_db()
    if database is not None:
        docs = []
        async for doc in database.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            docs.append(doc)
        return docs
    return memory_accounts


async def autonomous_cycle():
    risk_status = await orchestrator.risk.evaluate_status()
    win_info = orchestrator.get_bogota_window()
    now_str = datetime.now(BOGOTA_TZ).strftime("%H:%M:%S")
    memory_logs.insert(0, f"[{now_str} Bogotá] Ciclo 5 agentes · {win_info['window']} · PnL ${risk_status['today_pnl_usd']}")
    del memory_logs[30:]

    if risk_status["locked"] or not win_info["active"]:
        return

    accounts = await _load_all_accounts()
    for acc in accounts:
        if not acc.get("auto_enabled", True):
            continue
        broker_meta = next((b for b in BROKERS_CATALOG if b["id"] == acc.get("broker_id")), None)
        if not broker_meta or not broker_meta.get("assets"):
            continue
        symbol = broker_meta["assets"][0]["symbol"]
        candles = await fetch_market_candles(acc, symbol)
        smc_res = orchestrator.smc.analyze_candles(candles)
        if smc_res["signal"] == "HOLD":
            continue
        ml_res = orchestrator.ml.predict(float(acc.get("risk_usd", 10.0)), smc_res["signal"], smc_res["rsi"], smc_res["confidence"])
        if not ml_res["approved"]:
            continue
        gem_res = await orchestrator.gemini.validate(acc["broker_name"], symbol, smc_res["signal"], float(acc.get("risk_usd", 10.0)), smc_res, ml_res)
        if not gem_res["approved"]:
            continue
        try:
            final_usd = round(float(acc.get("risk_usd", 10.0)) * ml_res["size_multiplier"], 2)
            exec_res = await execute_broker_order(acc, symbol, smc_res["signal"], final_usd)
            bogota_now = datetime.now(BOGOTA_TZ)
            trade_doc = {
                "broker_id": acc["broker_id"],
                "broker_name": acc["broker_name"],
                "account_label": acc.get("label", "Cuenta"),
                "symbol": exec_res["symbol"],
                "side": exec_res["side"],
                "amount_usd": exec_res["amount_usd"],
                "pnl_usd": 0.0,
                "status": exec_res["status"],
                "ml_probability": ml_res["win_probability"],
                "pattern": smc_res["pattern"],
                "reason": gem_res["reason"],
                "created_at": bogota_now,
            }
            database = get_db()
            if database is not None:
                await database.trades.insert_one({**trade_doc})
            else:
                memory_trades.insert(0, trade_doc)
            await broadcast_event(
                f"Apple Trader · {exec_res['side']} {exec_res['symbol']}",
                f"Broker: {acc['broker_name']} ({acc.get('label', 'Cuenta')}) | ML: {ml_res['win_probability']}%",
            )
            await log_trade_to_notion(acc["broker_name"], exec_res["symbol"], exec_res["side"], exec_res["amount_usd"], 0.0, bogota_now.isoformat())
        except Exception:
            pass


async def daily_pnl_summary_job():
    risk_status = await orchestrator.risk.evaluate_status()
    await broadcast_event(
        "Apple Trader · Cierre Diario Bogotá",
        f"Fecha/Hora: {risk_status['bogota_time']} | PnL Neto: ${risk_status['today_pnl_usd']:.2f} USD | "
        f"Operaciones: {risk_status['trades_today']} | Estado: {risk_status['status']}",
    )


@app.on_event("startup")
async def on_startup():
    await connect_db()
    if not scheduler.running:
        scheduler.add_job(autonomous_cycle, "interval", seconds=20, id="five_agents_loop", replace_existing=True)
        scheduler.add_job(daily_pnl_summary_job, "cron", hour=23, minute=5, id="daily_bogota_report", replace_existing=True)
        scheduler.start()


@app.get("/manifest.json")
async def pwa_manifest():
    return JSONResponse({
        "short_name": "Apple Trader",
        "name": "Apple Trader · 5 Agentes AI",
        "icons": [
            {"src": "https://cdn-icons-png.flaticon.com/512/2534/2534183.png", "type": "image/png", "sizes": "512x512"}
        ],
        "start_url": "/",
        "background_color": "#000000",
        "theme_color": "#000000",
        "display": "standalone",
        "orientation": "portrait",
    })


@app.get("/sw.js")
async def pwa_service_worker():
    return FileResponse(str(static_dir / "sw.js"), media_type="application/javascript")


@app.get("/health")
async def health():
    return {
        "ok": True,
        "stack": "Python FastAPI + 5 Agentes + Gemini AI + Fernet AES-256 + Scikit-Learn",
        "gemini_configured": bool(GEMINI_API_KEY),
        "bogota_time": datetime.now(BOGOTA_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "agents": orchestrator.agents_manifest(),
    }


@app.get("/api/status")
async def public_telemetry_status():
    risk_info = await orchestrator.risk.evaluate_status()
    win_info = orchestrator.get_bogota_window()
    accounts = await _load_all_accounts()
    return {
        "ok": True,
        "bogotaTime": risk_info["bogota_time"],
        "status": risk_info["status"],
        "finalPnL": risk_info["today_pnl_usd"],
        "targetUSD": risk_info["base_target_usd"],
        "goodDayTargetUSD": risk_info["good_day_target_usd"],
        "shieldFloorUSD": risk_info["shield_floor_usd"],
        "locked": risk_info["locked"],
        "activeAccountsCount": len(accounts),
        "window": win_info["window"],
    }


@app.get("/api/v1/agents/status")
async def agents_status(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    return {
        "ok": True,
        "gemini_configured": bool(GEMINI_API_KEY),
        "agents": orchestrator.agents_manifest(),
        "window": orchestrator.get_bogota_window(),
        "risk": await orchestrator.risk.evaluate_status(),
        "logs": memory_logs[:12],
    }


@app.get("/api/v1/brokers")
async def list_brokers():
    return {
        "ok": True,
        "notice": SERVER_ENV_NOTICE,
        "gemini_configured": bool(GEMINI_API_KEY),
        "brokers": BROKERS_CATALOG,
    }


@app.post("/api/v1/gemini/broker-guide")
async def gemini_broker_guide(payload: GeminiBrokerQuestion, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    win = orchestrator.get_bogota_window()["window"]
    res = await orchestrator.gemini.ask_broker_advisor(payload.question, payload.broker_id, win)
    return {"ok": True, **res}


@app.post("/api/v1/accounts/verify")
async def verify_account_endpoint(payload: AccountVerifyRequest, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    res = await verify_broker_credentials(
        payload.broker_id, payload.environment, payload.api_key.strip(), payload.api_secret.strip(), payload.account_id.strip()
    )
    return {"ok": True, **res}


@app.get("/api/v1/accounts")
async def get_accounts(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    docs = await _load_all_accounts()
    safe_docs = []
    for d in docs:
        safe_docs.append({
            "_id": str(d.get("_id")),
            "label": d.get("label", "Cuenta"),
            "broker_id": d.get("broker_id"),
            "broker_name": d.get("broker_name"),
            "environment": d.get("environment", "PAPER"),
            "account_id": d.get("account_id", ""),
            "risk_usd": d.get("risk_usd", 10.0),
            "auto_enabled": d.get("auto_enabled", True),
            "encrypted": True,
        })
    return {"ok": True, "accounts": safe_docs}


@app.post("/api/v1/accounts")
async def create_account(payload: AccountCreate, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    broker = next((b for b in BROKERS_CATALOG if b["id"] == payload.broker_id), None)
    if not broker:
        raise HTTPException(status_code=400, detail="Broker no encontrado.")

    item = {
        "_id": str(int(datetime.now(BOGOTA_TZ).timestamp() * 1000)),
        "label": payload.label.strip() or f"Cuenta {broker['name']}",
        "broker_id": broker["id"],
        "broker_name": broker["name"],
        "environment": payload.environment.upper(),
        "api_key": encrypt_secret(payload.api_key.strip()),
        "api_secret": encrypt_secret(payload.api_secret.strip()),
        "account_id": payload.account_id.strip(),
        "risk_usd": max(1.0, float(payload.risk_usd or 10.0)),
        "auto_enabled": bool(payload.auto_enabled),
        "created_at": datetime.now(BOGOTA_TZ),
    }

    database = get_db()
    if database is not None:
        res = await database.accounts.insert_one({**item})
        item["_id"] = str(res.inserted_id)
    else:
        memory_accounts.insert(0, item)

    return {"ok": True, "account_id": item["_id"], "encrypted": True}


@app.patch("/api/v1/accounts/{acc_id}/toggle")
async def toggle_account(acc_id: str, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    database = get_db()
    if database is not None:
        from bson import ObjectId
        query = {"_id": ObjectId(acc_id)} if ObjectId.is_valid(acc_id) else {"_id": acc_id}
        doc = await database.accounts.find_one(query)
        if doc:
            new_state = not bool(doc.get("auto_enabled", True))
            await database.accounts.update_one(query, {"$set": {"auto_enabled": new_state}})
            return {"ok": True, "auto_enabled": new_state}
    else:
        for a in memory_accounts:
            if str(a.get("_id")) == acc_id:
                a["auto_enabled"] = not bool(a.get("auto_enabled", True))
                return {"ok": True, "auto_enabled": a["auto_enabled"]}
    raise HTTPException(status_code=404, detail="Cuenta no encontrada.")


@app.delete("/api/v1/accounts/{acc_id}")
async def delete_account(acc_id: str, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    database = get_db()
    if database is not None:
        from bson import ObjectId
        try:
            await database.accounts.delete_one({"_id": ObjectId(acc_id)})
        except Exception:
            await database.accounts.delete_one({"_id": acc_id})
    else:
        memory_accounts[:] = [a for a in memory_accounts if str(a.get("_id")) != acc_id]
    return {"ok": True}


@app.get("/api/v1/trades")
async def get_trades(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    risk_info = await orchestrator.risk.evaluate_status()
    database = get_db()
    if database is not None:
        docs = []
        async for doc in database.trades.find().sort("created_at", -1).limit(30):
            doc["_id"] = str(doc["_id"])
            docs.append(doc)
        return {"ok": True, "trades": docs, "risk": risk_info}
    return {"ok": True, "trades": memory_trades, "risk": risk_info}


@app.post("/api/v1/trade/execute")
async def execute_trade(req: TradeExecuteRequest, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    risk_info = await orchestrator.risk.evaluate_status()
    if risk_info["locked"]:
        raise HTTPException(status_code=403, detail=f"Bloqueo activo ({risk_info['status']}).")

    accounts = await _load_all_accounts()
    if not accounts:
        raise HTTPException(status_code=400, detail="Primero agrega una cuenta de broker en la pestaña Cuentas.")

    account = next((a for a in accounts if str(a.get("_id")) == str(req.account_id_ref)), accounts[0])
    candles = await fetch_market_candles(account, req.symbol)
    smc_res = orchestrator.smc.analyze_candles(candles, requested_side=req.side)
    ml_res = orchestrator.ml.predict(req.amount_usd, req.side, smc_res["rsi"], smc_res["confidence"])
    gem_res = await orchestrator.gemini.validate(account["broker_name"], req.symbol, req.side, req.amount_usd, smc_res, ml_res)
    exec_res = await execute_broker_order(account, req.symbol, req.side, req.amount_usd)

    if req.pnl_usd != 0.0:
        orchestrator.ml.record_outcome(req.amount_usd, req.side, smc_res["rsi"], smc_res["confidence"], req.pnl_usd > 0)

    bogota_now = datetime.now(BOGOTA_TZ)
    trade_doc = {
        "broker_id": account["broker_id"],
        "broker_name": account["broker_name"],
        "account_label": account.get("label", "Cuenta"),
        "symbol": exec_res["symbol"],
        "side": exec_res["side"],
        "amount_usd": exec_res["amount_usd"],
        "pnl_usd": float(req.pnl_usd or 0.0),
        "status": exec_res["status"],
        "ml_probability": ml_res["win_probability"],
        "pattern": smc_res["pattern"],
        "reason": gem_res["reason"],
        "created_at": bogota_now,
    }

    database = get_db()
    if database is not None:
        await database.trades.insert_one({**trade_doc})
    else:
        memory_trades.insert(0, trade_doc)

    await broadcast_event(
        f"Apple Trader · {exec_res['side']} {exec_res['symbol']}",
        f"Broker: {account['broker_name']} | SMC: {smc_res['pattern']} | ML: {ml_res['win_probability']}%",
    )
    await log_trade_to_notion(account["broker_name"], exec_res["symbol"], exec_res["side"], exec_res["amount_usd"], req.pnl_usd, bogota_now.isoformat())

    return {"ok": True, "execution": exec_res, "agents": {"smc": smc_res, "ml": ml_res, "gemini": gem_res}}


@app.post("/api/v1/kill-switch")
async def trigger_kill_switch(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    orchestrator.risk.trigger_kill_switch("Parada de emergencia activada desde PWA / Widget iOS")
    await broadcast_event("KILL SWITCH ACTIVADO", "CLOSE_ALL_AND_LOCK ejecutado. Nuevas operaciones bloqueadas.")
    return {"ok": True, "directive": "CLOSE_ALL_AND_LOCK", "risk": await orchestrator.risk.evaluate_status()}


@app.post("/api/v1/kill-switch/reset")
async def reset_kill_switch(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    orchestrator.risk.reset_kill_switch()
    return {"ok": True, "risk": await orchestrator.risk.evaluate_status()}


@app.post("/api/v1/auth/recover")
async def recover_access(payload: RecoverRequest):
    if payload.master_secret.strip() != API_SECRET_KEY:
        raise HTTPException(status_code=401, detail="Clave maestra del servidor incorrecta.")
    return {"ok": True, "message": "Identidad verificada contra el servidor. Bloqueos locales restablecidos."}


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    return FileResponse(str(static_dir / "index.html"))
