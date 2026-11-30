from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.application.use_cases import (
    AskRemyCopilotUseCase,
    ControlBotUseCase,
    ExecuteManualOrderUseCase,
    GetDashboardOverviewUseCase,
    ManageAccountsUseCase,
)
from app.domain.ports import BotStateRepositoryPort, BrokerGatewayPort, NeuralInferencePort
from app.infrastructure.config import settings
from app.infrastructure.persistence.mongo_repositories import IdempotencyAndChatStore


class AccountCreateDTO(BaseModel):
    name: str
    broker: str = "ALPACA"
    mode: str = "PAPER"
    api_key: str = ""
    api_secret: str = ""
    initial_balance: float = 1000.0
    default_symbol: str = "AAPL"


class BotToggleDTO(BaseModel):
    is_running: bool
    symbol: Optional[str] = None
    account_id: Optional[str] = None


class ManualOrderDTO(BaseModel):
    symbol: str = "AAPL"
    side: str = "BUY"
    amount_usd: Optional[float] = None


class RiskParamsDTO(BaseModel):
    risk_per_trade_usd: Optional[float] = None
    sl_percent: Optional[float] = None
    tp_percent: Optional[float] = None
    min_ml_confidence: Optional[float] = None


class ChatPromptDTO(BaseModel):
    message: str


def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> bool:
    if not settings.API_SECRET_KEY:
        return True
    if x_api_key in (settings.API_SECRET_KEY, settings.MASTER_RECOVERY_KEY):
        return True
    raise HTTPException(status_code=401, detail="Clave inválida. Usa tu API_SECRET_KEY o clave maestra Remy.")


def build_bff_router(
    overview_uc: GetDashboardOverviewUseCase,
    accounts_uc: ManageAccountsUseCase,
    bot_uc: ControlBotUseCase,
    manual_order_uc: ExecuteManualOrderUseCase,
    remy_uc: AskRemyCopilotUseCase,
    broker_gateway: BrokerGatewayPort,
    neural_engine: NeuralInferencePort,
    state_repo: BotStateRepositoryPort,
    idem_chat_store: IdempotencyAndChatStore,
) -> APIRouter:
    router = APIRouter(prefix="/api/bff/v1", tags=["iPhone 16e BFF v1"])

    @router.post("/auth/verify")
    async def auth_verify(_: bool = Depends(verify_api_key)):
        return {"ok": True}

    @router.get("/home")
    async def get_home(_: bool = Depends(verify_api_key)):
        return await overview_uc.execute()

    @router.post("/accounts")
    async def create_account(
        dto: AccountCreateDTO,
        x_idempotency_key: Optional[str] = Header(default=None),
        _: bool = Depends(verify_api_key),
    ):
        cached = await idem_chat_store.get_cached_response(x_idempotency_key)
        if cached:
            return cached

        saved = await accounts_uc.create_account(
            name=dto.name,
            broker=dto.broker,
            mode=dto.mode,
            api_key=dto.api_key,
            api_secret=dto.api_secret,
            initial_balance=dto.initial_balance,
            default_symbol=dto.default_symbol,
        )
        res = {
            "id": saved.id,
            "name": saved.name,
            "broker": saved.broker,
            "mode": saved.mode.value,
            "is_active": saved.is_active,
            "balance": saved.balance,
            "equity": saved.equity,
            "daily_pnl": saved.daily_pnl,
            "default_symbol": saved.default_symbol,
        }
        await idem_chat_store.save_cached_response(x_idempotency_key, res)
        return res

    @router.post("/accounts/{account_id}/toggle")
    async def toggle_account(
        account_id: str,
        x_idempotency_key: Optional[str] = Header(default=None),
        _: bool = Depends(verify_api_key),
    ):
        cached = await idem_chat_store.get_cached_response(x_idempotency_key)
        if cached:
            return cached

        updated = await accounts_uc.toggle_account(account_id)
        if not updated:
            raise HTTPException(status_code=404, detail="Cuenta no encontrada")
        res = {"id": updated.id, "is_active": updated.is_active}
        await idem_chat_store.save_cached_response(x_idempotency_key, res)
        return res

    @router.delete("/accounts/{account_id}")
    async def delete_account(account_id: str, _: bool = Depends(verify_api_key)):
        return {"deleted": await accounts_uc.delete_account(account_id)}

    @router.post("/bot/toggle")
    async def toggle_bot(
        dto: BotToggleDTO,
        x_idempotency_key: Optional[str] = Header(default=None),
        _: bool = Depends(verify_api_key),
    ):
        cached = await idem_chat_store.get_cached_response(x_idempotency_key)
        if cached:
            return cached

        try:
            state = await bot_uc.set_running(dto.is_running, dto.symbol, dto.account_id)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))

        res = {"is_running": state.is_running, "last_signal_summary": state.last_signal_summary}
        await idem_chat_store.save_cached_response(x_idempotency_key, res)
        return res

    @router.post("/orders/execute")
    async def execute_manual_order(
        dto: ManualOrderDTO,
        x_idempotency_key: Optional[str] = Header(default=None),
        _: bool = Depends(verify_api_key),
    ):
        cached = await idem_chat_store.get_cached_response(x_idempotency_key)
        if cached:
            return cached
        try:
            res = await manual_order_uc.execute(dto.symbol, dto.side, dto.amount_usd)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
        await idem_chat_store.save_cached_response(x_idempotency_key, res)
        return res

    @router.post("/bot/params")
    async def update_params(dto: RiskParamsDTO, _: bool = Depends(verify_api_key)):
        await bot_uc.update_risk_parameters(
            risk_per_trade_usd=dto.risk_per_trade_usd,
            sl_percent=dto.sl_percent,
            tp_percent=dto.tp_percent,
            min_ml_confidence=dto.min_ml_confidence,
        )
        return {"updated": True}

    @router.get("/chart/{symbol:path}")
    async def get_chart(symbol: str, _: bool = Depends(verify_api_key)):
        clean_symbol = symbol.upper().strip() or "AAPL"
        state = await state_repo.get_state()
        candles = await broker_gateway.get_candles(clean_symbol, limit=55)
        signal = neural_engine.analyze_market(clean_symbol, candles, state.risk)
        return {
            "symbol": clean_symbol,
            "last_price": signal.last_price,
            "pattern": signal.pattern,
            "confidence": signal.hybrid_confidence,
            "rsi": signal.rsi,
            "entry": signal.last_price,
            "stop_loss": signal.stop_loss,
            "take_profit": signal.take_profit,
            "candles": [
                {"t": c.timestamp, "o": c.open, "h": c.high, "l": c.low, "c": c.close}
                for c in candles
            ],
        }

    @router.get("/chat/history")
    async def chat_history(_: bool = Depends(verify_api_key)):
        return {"messages": await idem_chat_store.get_history(limit=25)}

    @router.post("/chat/remy")
    async def ask_remy(
        dto: ChatPromptDTO,
        x_idempotency_key: Optional[str] = Header(default=None),
        _: bool = Depends(verify_api_key),
    ):
        cached = await idem_chat_store.get_cached_response(x_idempotency_key)
        if cached:
            return cached

        msg = dto.message.strip()
        if not msg:
            raise HTTPException(status_code=400, detail="Mensaje vacío")

        res = await remy_uc.execute(msg)
        await idem_chat_store.save_cached_response(x_idempotency_key, res)
        return res

    return router
