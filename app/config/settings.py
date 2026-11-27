import os
from dotenv import load_dotenv

load_dotenv()

API_SECRET_KEY: str = os.getenv("API_SECRET_KEY", "apple-trader-dev-key").strip()
MONGO_URI: str = os.getenv("MONGO_URI", "").strip()
MONGO_DB_NAME: str = os.getenv("MONGO_DB_NAME", "apple_trader_v3").strip()
FERNET_KEY: str = os.getenv("FERNET_KEY", "").strip()
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()

TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "").strip()
DISCORD_WEBHOOK_URL: str = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
NOTION_API_KEY: str = os.getenv("NOTION_API_KEY", "").strip()
NOTION_DATABASE_ID: str = os.getenv("NOTION_DATABASE_ID", "").strip()

DAILY_PROFIT_TARGET_USD: float = float(os.getenv("DAILY_PROFIT_TARGET_USD", "5.00"))
DAILY_MAX_DRAWDOWN_USD: float = float(os.getenv("DAILY_MAX_DRAWDOWN_USD", "15.00"))
AUTO_TRADE_ENABLED: bool = os.getenv("AUTO_TRADE_ENABLED", "false").lower() in ("1", "true", "yes", "on")
SCAN_INTERVAL_SECONDS: int = max(15, int(os.getenv("SCAN_INTERVAL_SECONDS", "60")))

# Parametros del Puente PAPER (Demo) -> LIVE (Real)
PAPER_MIN_ML_PROB: float = float(os.getenv("PAPER_MIN_ML_PROB", "55.0"))
PAPER_EXPLORATION_EPSILON: float = float(os.getenv("PAPER_EXPLORATION_EPSILON", "0.20"))
LIVE_MIN_ML_PROB: float = float(os.getenv("LIVE_MIN_ML_PROB", "78.0"))
LIVE_MIN_PROFIT_FACTOR: float = float(os.getenv("LIVE_MIN_PROFIT_FACTOR", "1.35"))
LIVE_MIN_PAPER_SAMPLES: int = int(os.getenv("LIVE_MIN_PAPER_SAMPLES", "20"))
RETRAIN_EVERY_N_TRADES: int = int(os.getenv("RETRAIN_EVERY_N_TRADES", "10"))
TIME_DECAY_HALF_LIFE_DAYS: float = float(os.getenv("TIME_DECAY_HALF_LIFE_DAYS", "10.0"))
