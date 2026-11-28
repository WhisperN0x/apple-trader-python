import os
from dotenv import load_dotenv

load_dotenv()

API_SECRET_KEY = os.getenv("API_SECRET_KEY", "apple_trader_dev_secret_key")
FERNET_KEY = os.getenv("FERNET_KEY", "")
MONGO_URI = os.getenv("MONGO_URI", "")
MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "apple_trader_v6_7")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_FAST_MODEL = os.getenv("GEMINI_FAST_MODEL", "gemini-2.5-flash")
GEMINI_DEEP_MODEL = os.getenv("GEMINI_DEEP_MODEL", "gemini-2.5-pro")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")

DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")
NOTION_API_KEY = os.getenv("NOTION_API_KEY", "")
NOTION_DATABASE_ID = os.getenv("NOTION_DATABASE_ID", "")

AUTO_TRADE_ENABLED = os.getenv("AUTO_TRADE_ENABLED", "false").lower() == "true"
DAILY_PROFIT_TARGET_USD = float(os.getenv("DAILY_PROFIT_TARGET_USD", "5.00"))
PROFIT_LOCK_RETENTION_RATIO = float(os.getenv("PROFIT_LOCK_RETENTION_RATIO", "0.80"))
DAILY_MAX_DRAWDOWN_PCT = float(os.getenv("DAILY_MAX_DRAWDOWN_PCT", "2.50"))
DAILY_MAX_DRAWDOWN_USD = float(os.getenv("DAILY_MAX_DRAWDOWN_USD", "15.00"))
RISK_PER_TRADE_PCT = float(os.getenv("RISK_PER_TRADE_PCT", "1.00"))
DEFAULT_ACCOUNT_EQUITY_USD = float(os.getenv("DEFAULT_ACCOUNT_EQUITY_USD", "1000.00"))
SCAN_INTERVAL_SECONDS = max(15, int(os.getenv("SCAN_INTERVAL_SECONDS", "60")))
SYMBOL_COOLDOWN_SECONDS = int(os.getenv("SYMBOL_COOLDOWN_SECONDS", "300"))

PAPER_MIN_ML_PROB = float(os.getenv("PAPER_MIN_ML_PROB", "52.0"))
PAPER_EXPLORATION_EPSILON = float(os.getenv("PAPER_EXPLORATION_EPSILON", "0.25"))
LIVE_MIN_ML_PROB = float(os.getenv("LIVE_MIN_ML_PROB", "78.0"))
LIVE_MIN_PROFIT_FACTOR = float(os.getenv("LIVE_MIN_PROFIT_FACTOR", "1.35"))
LIVE_MIN_PAPER_SAMPLES = int(os.getenv("LIVE_MIN_PAPER_SAMPLES", "20"))
RETRAIN_EVERY_N_TRADES = int(os.getenv("RETRAIN_EVERY_N_TRADES", "5"))
TIME_DECAY_HALF_LIFE_DAYS = float(os.getenv("TIME_DECAY_HALF_LIFE_DAYS", "12.0"))
RL_LEARNING_RATE = float(os.getenv("RL_LEARNING_RATE", "0.015"))
RL_DISCOUNT_GAMMA = float(os.getenv("RL_DISCOUNT_GAMMA", "0.95"))
BASE_STAKE_USD = float(os.getenv("BASE_STAKE_USD", "10.00"))
MAX_STAKE_USD = float(os.getenv("MAX_STAKE_USD", "2500.00"))

MED_PSYCH_GUARD_ENABLED = os.getenv("MED_PSYCH_GUARD_ENABLED", "true").lower() == "true"
MAX_PSYCH_DISTRESS_SCORE = float(os.getenv("MAX_PSYCH_DISTRESS_SCORE", "65.0"))
MIN_CLINICAL_TRIAGE_SCORE = float(os.getenv("MIN_CLINICAL_TRIAGE_SCORE", "60.0"))
