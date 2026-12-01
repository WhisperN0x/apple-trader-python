from contextlib import asynccontextmanager
from pathlib import Path
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.adapters.http.api_router import create_api_router
from app.application.trading_service import TradingApplicationService
from app.infrastructure.brokers.multi_broker_gateway import MultiBrokerGateway
from app.infrastructure.config.settings import settings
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


def create_app() -> FastAPI:
    conn_manager = MongoConnectionManager(settings.MONGO_URI, settings.MONGO_DB_NAME)
    cipher = FernetCredentialCipher(settings.API_SECRET_KEY)

    accounts_repo = MongoAccountRepository(conn_manager)
    trades_repo = MongoTradeRepository(conn_manager)
    state_repo = MongoBotStateRepository(conn_manager, settings.DEFAULT_SL_PERCENT, settings.DEFAULT_TP_PERCENT)
    idempotency_store = IdempotencyAndChatStore(conn_manager)

    broker_gateway = MultiBrokerGateway(cipher)
    ml_engine = HybridNeuralEngine()
    outbox = TransactionalOutboxDispatcher(
        conn_manager,
        settings.TELEGRAM_BOT_TOKEN,
        settings.TELEGRAM_CHAT_ID,
        settings.DISCORD_WEBHOOK_URL,
    )
    remy_advisor = RemyGeminiAdvisor(settings.GEMINI_API_KEY, settings.GEMINI_MODEL)

    trading_service = TradingApplicationService(
        accounts_repo=accounts_repo,
        trades_repo=trades_repo,
        state_repo=state_repo,
        idempotency_store=idempotency_store,
        broker_gateway=broker_gateway,
        ml_engine=ml_engine,
        outbox=outbox,
        remy_advisor=remy_advisor,
        cipher=cipher,
    )

    scheduler = AsyncIOScheduler(timezone="UTC")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await conn_manager.connect()
        await state_repo.get_state()
        scheduler.add_job(trading_service.run_autonomous_cycle, "interval", seconds=15, id="smc_cycle", replace_existing=True)
        scheduler.add_job(outbox.flush_pending_events, "interval", seconds=5, id="outbox_worker", replace_existing=True)
        scheduler.start()
        yield
        scheduler.shutdown(wait=False)

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.VERSION,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(create_api_router(trading_service))

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def serve_pwa():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/manifest.json")
    async def serve_manifest():
        return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")

    @app.get("/sw.js")
    async def serve_sw():
        return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")

    return app


app = create_app()
