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
from app.infrastructure.notifications.outbox_dispatcher import OutboxDispatcher
from app.infrastructure.notifications.remy_gemini_advisor import RemyGeminiAdvisor
from app.infrastructure.persistence.mongo_repositories import (
    IdempotencyAndChatStore,
    MongoAccountRepository,
    MongoBotStateRepository,
    MongoConnectionManager,
    MongoTradeRepository,
)
from app.infrastructure.security.fernet_cipher import FernetCredentialCipher

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = MongoConnectionManager(mongo_uri=settings.MONGO_URI, db_name=settings.MONGO_DB_NAME)
    await conn.connect()

    cipher = FernetCredentialCipher(secret_key=settings.API_SECRET_KEY)
    accounts_repo = MongoAccountRepository(conn)
    trades_repo = MongoTradeRepository(conn)
    state_repo = MongoBotStateRepository(
        conn, default_sl=settings.DEFAULT_SL_PERCENT, default_tp=settings.DEFAULT_TP_PERCENT
    )
    idempotency_store = IdempotencyAndChatStore(conn)
    broker_gateway = MultiBrokerGateway(cipher=cipher)
    ml_engine = HybridNeuralEngine()
    outbox = OutboxDispatcher(
        telegram_token=settings.TELEGRAM_BOT_TOKEN,
        telegram_chat_id=settings.TELEGRAM_CHAT_ID,
        discord_webhook=settings.DISCORD_WEBHOOK_URL,
    )
    remy_advisor = RemyGeminiAdvisor(api_key=settings.GEMINI_API_KEY, model=settings.GEMINI_MODEL)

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
    app.state.trading_service = trading_service

    # Calibración inicial con el historial almacenado en MongoDB Atlas
    await trading_service.retrain_neural_model_now()

    scheduler = AsyncIOScheduler()
    scheduler.add_job(trading_service.run_autonomous_cycle, "interval", seconds=15, id="autonomous_cycle")
    scheduler.add_job(
        trading_service.retrain_neural_model_now,
        "interval",
        minutes=max(5, settings.ML_RETRAIN_INTERVAL_MINUTES),
        id="ml_retrain_cycle"
    )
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


@app.on_event("startup")
async def mount_dynamic_router():
    app.include_router(create_api_router(app.state.trading_service))


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/manifest.json")
async def serve_manifest():
    return FileResponse(str(STATIC_DIR / "manifest.json"))


@app.get("/sw.js")
async def serve_sw():
    return FileResponse(str(STATIC_DIR / "sw.js"), media_type="application/javascript")
