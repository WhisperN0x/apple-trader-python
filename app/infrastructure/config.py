import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    APP_NAME: str = "Apple Trader • iPhone 16e & Real Alpaca Execution Edition"
    VERSION: str = "10.1.0-alpaca-real-exec"
    API_SECRET_KEY: str = os.getenv("API_SECRET_KEY", "apple-trader-2026")
    MASTER_RECOVERY_KEY: str = os.getenv("MASTER_RECOVERY_KEY", "Remy")
    MONGO_URI: str = os.getenv("MONGO_URI", "")
    MONGO_DB_NAME: str = os.getenv("MONGO_DB_NAME", "apple_trader_iphone16e")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    DISCORD_WEBHOOK_URL: str = os.getenv("DISCORD_WEBHOOK_URL", "")
    AUTO_START_ON_ACCOUNT_SAVE: bool = os.getenv("AUTO_START_ON_ACCOUNT_SAVE", "false").lower() == "true"
    DEFAULT_SL_PERCENT: float = float(os.getenv("DEFAULT_SL_PERCENT", "1.25"))
    DEFAULT_TP_PERCENT: float = float(os.getenv("DEFAULT_TP_PERCENT", "2.60"))


settings = Settings()
