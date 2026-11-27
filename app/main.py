from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agents.risk_agent import get_daily_pnl_status
from app.agents.smc_ml_agent import evaluate_signal_with_gemini
from app.brokers.executor import execute_broker_order
from app.config.database import connect_db, get_db, memory_accounts, memory_trades
from app.config.settings import API_SECRET_KEY
from app.data.brokers_catalog import BROKERS_CATALOG
from app.services.notifier import send_telegram_alert

app = FastAPI(title="Apple Trader Python Bot API")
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


async def autonomous_tick():
    status = await get_daily_pnl_status()
    if status["locked"]:
        return


@app.on_event("startup")
async def on_startup():
    await connect_db()
    if not scheduler.running:
        scheduler.add_job(autonomous_tick, "interval", seconds=60, id="bot_loop", replace_existing=True)
        scheduler.start()


@app.get("/health")
async def health():
    return {"ok": True, "stack": "Python FastAPI + Scikit-Learn + MongoDB Motor", "status": "ONLINE"}


@app.get("/api/v1/brokers")
async def list_brokers():
    return {"ok": True, "brokers": BROKERS_CATALOG}


@app.get("/api/v1/accounts")
async def get_accounts(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    database = get_db()
    if database is not None:
        docs = []
        async for doc in database.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            docs.append(doc)
        return {"ok": True, "accounts": docs}
    return {"ok": True, "accounts": memory_accounts}


@app.post("/api/v1/accounts")
async def create_account(payload: AccountCreate, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    broker = next((b for b in BROKERS_CATALOG if b["id"] == payload.broker_id), None)
    if not broker:
        raise HTTPException(status_code=400, detail="Broker no encontrado en el catálogo.")

    item = {
        "_id": str(int(datetime.now(timezone.utc).timestamp() * 1000)),
        "broker_id": broker["id"],
        "broker_name": broker["name"],
        "environment": payload.environment.upper(),
        "api_key": payload.api_key,
        "api_secret": payload.api_secret,
        "account_id": payload.account_id,
        "created_at": datetime.now(timezone.utc),
    }

    database = get_db()
    if database is not None:
        res = await database.accounts.insert_one({**item})
        item["_id"] = str(res.inserted_id)
    else:
        memory_accounts.insert(0, item)

    return {"ok": True, "account": {k: v for k, v in item.items() if k != "created_at"}}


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
    pnl_info = await get_daily_pnl_status()
    database = get_db()
    if database is not None:
        docs = []
        async for doc in database.trades.find().sort("created_at", -1).limit(30):
            doc["_id"] = str(doc["_id"])
            docs.append(doc)
        return {"ok": True, "trades": docs, "pnl": pnl_info}
    return {"ok": True, "trades": memory_trades, "pnl": pnl_info}


@app.post("/api/v1/trade/execute")
async def execute_trade(req: TradeExecuteRequest, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    pnl_info = await get_daily_pnl_status()
    if pnl_info["locked"]:
        raise HTTPException(status_code=403, detail=f"Meta diaria de ${pnl_info['daily_target_usd']:.2f} USD alcanzada.")

    database = get_db()
    accounts = []
    if database is not None:
        async for doc in database.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            accounts.append(doc)
    else:
        accounts = memory_accounts

    if not accounts:
        raise HTTPException(status_code=400, detail="Primero anota una cuenta de broker en la app.")

    account = next((a for a in accounts if str(a.get("_id")) == str(req.account_id_ref)), accounts[0])
    ai_eval = await evaluate_signal_with_gemini(account["broker_name"], req.symbol, req.side, req.amount_usd)
    exec_res = await execute_broker_order(account, req.symbol, req.side, req.amount_usd)

    trade_doc = {
        "broker_id": account["broker_id"],
        "broker_name": account["broker_name"],
        "symbol": exec_res["symbol"],
        "side": exec_res["side"],
        "amount_usd": exec_res["amount_usd"],
        "pnl_usd": float(req.pnl_usd or 0.0),
        "status": exec_res["status"],
        "ml_probability": ai_eval["ml_probability"],
        "reason": ai_eval["reason"],
        "created_at": datetime.now(timezone.utc),
    }

    if database is not None:
        await database.trades.insert_one({**trade_doc})
    else:
        memory_trades.insert(0, trade_doc)

    await send_telegram_alert(
        f"Apple Trader · {exec_res['side']} {exec_res['symbol']} ({account['broker_name']})\n"
        f"Monto: ${exec_res['amount_usd']:.2f} USD | ML: {ai_eval['ml_probability']}%"
    )

    return {"ok": True, "execution": exec_res, "ai": ai_eval}


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    return FileResponse(str(static_dir / "index.html"))
