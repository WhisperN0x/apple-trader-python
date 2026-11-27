import os
from dotenv import load_dotenv

load_dotenv()

API_SECRET_KEY: str = os.getenv("API_SECRET_KEY", "apple-trader-dev-key").strip()
MONGO_URI: str = os.getenv("MONGO_URI", "").strip()
MONGO_DB_NAME: str = os.getenv("MONGO_DB_NAME", "apple_trader_v6_6").strip()
FERNET_KEY: str = os.getenv("FERNET_KEY", "").strip()
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_FAST_MODEL: str = os.getenv("GEMINI_FAST_MODEL", "gemini-2.5-flash").strip()
GEMINI_DEEP_MODEL: str = os.getenv("GEMINI_DEEP_MODEL", "gemini-2.5-pro").strip()

TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_WEBHOOK_SECRET: str = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
PUBLIC_BASE_URL: str = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
DISCORD_WEBHOOK_URL: str = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
NOTION_API_KEY: str = os.getenv("NOTION_API_KEY", "").strip()
NOTION_DATABASE_ID: str = os.getenv("NOTION_DATABASE_ID", "").strip()

# Gestion de Riesgo Controlada + Candado Dinamico de Ganancias (Trailing Profit Lock)
DAILY_PROFIT_TARGET_USD: float = float(os.getenv("DAILY_PROFIT_TARGET_USD", "5.00"))
PROFIT_LOCK_RETENTION_RATIO: float = float(os.getenv("PROFIT_LOCK_RETENTION_RATIO", "0.80"))
DAILY_MAX_DRAWDOWN_PCT: float = float(os.getenv("DAILY_MAX_DRAWDOWN_PCT", "2.50"))
DAILY_MAX_DRAWDOWN_USD: float = float(os.getenv("DAILY_MAX_DRAWDOWN_USD", "15.00"))
RISK_PER_TRADE_PCT: float = float(os.getenv("RISK_PER_TRADE_PCT", "1.00"))
DEFAULT_ACCOUNT_EQUITY_USD: float = float(os.getenv("DEFAULT_ACCOUNT_EQUITY_USD", "1000.00"))

AUTO_TRADE_ENABLED: bool = os.getenv("AUTO_TRADE_ENABLED", "false").lower() in ("1", "true", "yes", "on")
SCAN_INTERVAL_SECONDS: int = max(15, int(os.getenv("SCAN_INTERVAL_SECONDS", "60")))
SYMBOL_COOLDOWN_SECONDS: int = max(60, int(os.getenv("SYMBOL_COOLDOWN_SECONDS", "300")))

# Meta-ML + Red Neuronal Sin Limites + Puente PAPER -> LIVE
PAPER_MIN_ML_PROB: float = float(os.getenv("PAPER_MIN_ML_PROB", "52.0"))
PAPER_EXPLORATION_EPSILON: float = float(os.getenv("PAPER_EXPLORATION_EPSILON", "0.25"))
LIVE_MIN_ML_PROB: float = float(os.getenv("LIVE_MIN_ML_PROB", "78.0"))
LIVE_MIN_PROFIT_FACTOR: float = float(os.getenv("LIVE_MIN_PROFIT_FACTOR", "1.35"))
LIVE_MIN_PAPER_SAMPLES: int = int(os.getenv("LIVE_MIN_PAPER_SAMPLES", "20"))
RETRAIN_EVERY_N_TRADES: int = int(os.getenv("RETRAIN_EVERY_N_TRADES", "5"))
TIME_DECAY_HALF_LIFE_DAYS: float = float(os.getenv("TIME_DECAY_HALF_LIFE_DAYS", "12.0"))

# Deep RL (Dueling DQN + Advantage Actor-Critic)
RL_LEARNING_RATE: float = float(os.getenv("RL_LEARNING_RATE", "0.015"))
RL_DISCOUNT_GAMMA: float = float(os.getenv("RL_DISCOUNT_GAMMA", "0.95"))
BASE_STAKE_USD: float = float(os.getenv("BASE_STAKE_USD", "10.00"))
MAX_STAKE_USD: float = float(os.getenv("MAX_STAKE_USD", "2500.00"))
