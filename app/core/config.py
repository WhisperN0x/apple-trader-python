import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    APP_NAME: str = "Apple Trader • Remy Neural Core"
    VERSION: str = "7.2.2"
    API_SECRET_KEY: str = os.getenv("API_SECRET_KEY", "apple-trader-2026")
    MASTER_RECOVERY_KEY: str = os.getenv("MASTER_RECOVERY_KEY", "Remy")
    MONGO_URI: str = os.getenv("MONGO_URI", "")
    MONGO_DB_NAME: str = os.getenv("MONGO_DB_NAME", "apple_trader_remy")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    DISCORD_WEBHOOK_URL: str = os.getenv("DISCORD_WEBHOOK_URL", "")
    NOTION_API_KEY: str = os.getenv("NOTION_API_KEY", "")
    NOTION_DATABASE_ID: str = os.getenv("NOTION_DATABASE_ID", "")
    AUTO_START_ON_ACCOUNT_SAVE: bool = os.getenv("AUTO_START_ON_ACCOUNT_SAVE", "false").lower() == "true"
    DEFAULT_SL_PERCENT: float = float(os.getenv("DEFAULT_SL_PERCENT", "1.25"))
    DEFAULT_TP_PERCENT: float = float(os.getenv("DEFAULT_TP_PERCENT", "2.60"))


settings = Settings()
