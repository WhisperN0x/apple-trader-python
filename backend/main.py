from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from backend.core.config import settings
from backend.core.security import FernetCipherService
from backend.repositories.state_repository import TradingStateRepository
from backend.services.trading_orchestrator import TradingOrchestrator

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

cipher = FernetCipherService(settings.fernet_secret_key)
repo = TradingStateRepository(cipher)
orchestrator = TradingOrchestrator(repo)
scheduler = AsyncIOScheduler()


async def _scheduled_market_sync() -> None:
    orchestrator.tick_background_market()
    await repo.sync_to_mongo_if_configured()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not scheduler.running:
        scheduler.add_job(_scheduled_market_sync, "interval", seconds=15, id="market_sync_job", replace_existing=True)
        scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Apple Trader — Liquid Glass", version="2.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


class GmailRegisterRequest(BaseModel):
    gmail: str
    display_name: Optional[str] = None


class SecurityConfigRequest(BaseModel):
    pin: Optional[str] = None
    face_id_enabled: bool = False
    disable_pin: bool = False


class PinVerifyRequest(BaseModel):
    pin: str


class MasterRecoveryRequest(BaseModel):
    master_key: str
    new_pin: Optional[str] = None


class AccountCreateRequest(BaseModel):
    label: str
    broker: str = "PAPER"
    mode: str = "PAPER"
    balance: float = 10000.0
    api_key: Optional[str] = None


class AssetCreateRequest(BaseModel):
    symbol: str
    account_id: Optional[str] = None
    sl_percent: Optional[float] = None


class AssetStartRequest(BaseModel):
    side: str = "LONG"
    size: float = 1.0


class TradeCloseRequest(BaseModel):
    simulated_pnl_usd: Optional[float] = None


class ChatRequest(BaseModel):
    message: str
    attachment: Optional[Dict[str, Any]] = None


@app.get("/")
async def serve_index() -> FileResponse:
    response = FileResponse(str(FRONTEND_DIR / "index.html"))
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.get("/api/state")
async def get_state() -> JSONResponse:
    return JSONResponse(orchestrator.get_full_snapshot())


@app.post("/api/auth/gmail")
async def register_gmail(req: GmailRegisterRequest) -> JSONResponse:
    try:
        snap = orchestrator.register_gmail(req.gmail, req.display_name)
        await repo.sync_to_mongo_if_configured()
        return JSONResponse(snap)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/security/configure")
async def configure_security(req: SecurityConfigRequest) -> JSONResponse:
    try:
        snap = orchestrator.configure_security(req.pin, req.face_id_enabled, req.disable_pin)
        await repo.sync_to_mongo_if_configured()
        return JSONResponse(snap)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/security/verify-pin")
async def verify_pin(req: PinVerifyRequest) -> JSONResponse:
    try:
        res = orchestrator.verify_pin(req.pin)
        return JSONResponse(res)
    except PermissionError as exc:
        raise HTTPException(status_code=423, detail=str(exc))


@app.post("/api/security/recover-remy")
async def recover_remy(req: MasterRecoveryRequest) -> JSONResponse:
    try:
        snap = orchestrator.recover_with_master_key(req.master_key, req.new_pin)
        await repo.sync_to_mongo_if_configured()
        return JSONResponse(snap)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.post("/api/accounts")
async def create_account(req: AccountCreateRequest) -> JSONResponse:
    snap = orchestrator.save_account(req.label, req.broker, req.mode, req.balance, req.api_key)
    await repo.sync_to_mongo_if_configured()
    return JSONResponse(snap)


@app.post("/api/assets")
async def add_asset(req: AssetCreateRequest) -> JSONResponse:
    try:
        snap = orchestrator.add_asset(req.symbol, req.account_id or "", req.sl_percent)
        await repo.sync_to_mongo_if_configured()
        return JSONResponse(snap)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/assets/{asset_id}/start")
async def start_asset(asset_id: str, req: AssetStartRequest) -> JSONResponse:
    try:
        snap = orchestrator.start_asset_bot(asset_id, req.side, req.size)
        await repo.sync_to_mongo_if_configured()
        return JSONResponse(snap)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/assets/{asset_id}/pause")
async def pause_asset(asset_id: str) -> JSONResponse:
    try:
        snap = orchestrator.pause_asset_bot(asset_id)
        await repo.sync_to_mongo_if_configured()
        return JSONResponse(snap)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/assets/{asset_id}/close-trade")
async def close_trade(asset_id: str, req: TradeCloseRequest) -> JSONResponse:
    try:
        snap = orchestrator.close_and_rank_position(asset_id, req.simulated_pnl_usd)
        await repo.sync_to_mongo_if_configured()
        return JSONResponse(snap)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.delete("/api/assets/{asset_id}")
async def delete_asset(asset_id: str) -> JSONResponse:
    try:
        snap = orchestrator.delete_asset(asset_id)
        await repo.sync_to_mongo_if_configured()
        return JSONResponse(snap)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/chat")
async def chat_endpoint(req: ChatRequest) -> JSONResponse:
    result = await orchestrator.chat_with_gemini(req.message, req.attachment)
    return JSONResponse(result)
