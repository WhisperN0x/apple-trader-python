from contextlib import asynccontextmanager
from pathlib import Path
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.adapters.http.bff_router import build_bff_router
from app.monitoring.daily_tracker import DailyAccountTracker
from app.monitoring.server_ui import build_observer_ui_router
from app.application.use_cases import (
    AskRemyCopilotUseCase,
    ControlBotUseCase,
    ExecuteAutonomousTradingCycleUseCase,
    ExecuteManualOrderUseCase,
    GetDashboardOverviewUseCase,
    ManageAccountsUseCase,
)
from app.infrastructure.brokers.multi_broker_gateway import MultiBrokerGateway
from app.infrastructure.config import settings
from app.infrastructure.ml.hybrid_neural_engine import HybridNeuralEngine
from app.infrastructure.notifications.outbox_dispatcher import TransactionalOutboxDispatcher
from app.infrastructure.notifications.remy_gemini_advisor import RemyGeminiAdvisor
from app.infrastructure.persistence.mongo_repositories import (
    IdempotencyAndChatStore,
    MongoAccountRepository,
    MongoBotStateRepository,
    MongoConnectionManager,
    MongoTradeRepository,
)
from app.infrastructure.security.fernet_cipher import FernetCredentialCipher

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_application() -> FastAPI:
    conn_manager = MongoConnectionManager(settings.MONGO_URI, settings.MONGO_DB_NAME)
    cipher = FernetCredentialCipher(settings.API_SECRET_KEY)

    account_repo = MongoAccountRepository(conn_manager)
    trade_repo = MongoTradeRepository(conn_manager)
    state_repo = MongoBotStateRepository(
        conn_manager,
        default_sl=settings.DEFAULT_SL_PERCENT,
        default_tp=settings.DEFAULT_TP_PERCENT,
    )
    idem_chat_store = IdempotencyAndChatStore(conn_manager)

    broker_gateway = MultiBrokerGateway(cipher)
    neural_engine = HybridNeuralEngine()
    outbox = TransactionalOutboxDispatcher(
        conn_manager,
        tg_token=settings.TELEGRAM_BOT_TOKEN,
        tg_chat=settings.TELEGRAM_CHAT_ID,
        discord_url=settings.DISCORD_WEBHOOK_URL,
    )
    advisor = RemyGeminiAdvisor(settings.GEMINI_API_KEY, settings.GEMINI_MODEL)

    cycle_uc = ExecuteAutonomousTradingCycleUseCase(
        account_repo=account_repo,
        trade_repo=trade_repo,
        state_repo=state_repo,
        broker_gateway=broker_gateway,
        neural_engine=neural_engine,
        outbox=outbox,
    )
    manual_order_uc = ExecuteManualOrderUseCase(
        account_repo=account_repo,
        trade_repo=trade_repo,
        state_repo=state_repo,
        broker_gateway=broker_gateway,
        outbox=outbox,
    )
    overview_uc = GetDashboardOverviewUseCase(
        account_repo=account_repo,
        trade_repo=trade_repo,
        state_repo=state_repo,
        broker_gateway=broker_gateway,
        neural_engine=neural_engine,
    )
    accounts_uc = ManageAccountsUseCase(
        account_repo=account_repo,
        state_repo=state_repo,
        outbox=outbox,
        encrypt_fn=cipher.encrypt,
        auto_start_default=settings.AUTO_START_ON_ACCOUNT_SAVE,
    )
    bot_uc = ControlBotUseCase(account_repo=account_repo, state_repo=state_repo, cycle_use_case=cycle_uc)
    remy_uc = AskRemyCopilotUseCase(
        account_repo=account_repo,
        trade_repo=trade_repo,
        state_repo=state_repo,
        broker_gateway=broker_gateway,
        neural_engine=neural_engine,
        advisor=advisor,
        chat_store=idem_chat_store,
    )

    scheduler = AsyncIOScheduler()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await conn_manager.connect()
        scheduler.add_job(cycle_uc.execute, "interval", seconds=15, id="autonomous_cycle", replace_existing=True)
        scheduler.add_job(outbox.flush_pending_events, "interval", seconds=5, id="outbox_worker", replace_existing=True)
        scheduler.start()
        yield
        scheduler.shutdown(wait=False)

    application = FastAPI(title=settings.APP_NAME, version=settings.VERSION, lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(
        build_bff_router(
            overview_uc=overview_uc,
            accounts_uc=accounts_uc,
            bot_uc=bot_uc,
            manual_order_uc=manual_order_uc,
            remy_uc=remy_uc,
            broker_gateway=broker_gateway,
            neural_engine=neural_engine,
            state_repo=state_repo,
            idem_chat_store=idem_chat_store,
        )
    )
    daily_tracker = DailyAccountTracker(account_repo=account_repo, trade_repo=trade_repo, broker_gateway=broker_gateway)
    scheduler.add_job(daily_tracker.rollover_daily_snapshots, "cron", hour=0, minute=0, timezone="UTC", id="daily_00utc_reset", replace_existing=True)
    application.include_router(
        build_observer_ui_router(
            account_repo=account_repo,
            trade_repo=trade_repo,
            state_repo=state_repo,
            broker_gateway=broker_gateway,
            daily_tracker=daily_tracker,
            encrypt_fn=cipher.encrypt,
        )
    )
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.get("/")
    async def iphone_16e_app():
        return FileResponse(str(STATIC_DIR / "index.html"))

    @application.get("/health")
    async def health():
        return {
            "status": "ok",
            "version": settings.VERSION,
            "alpaca_real_orders": True,
            "mongo_connected": conn_manager.db is not None,
        }

    return application


app = create_application()
