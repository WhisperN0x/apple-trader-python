from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "Apple Trader Multi-Broker Engine"
    VERSION: str = "10.2.0"
    MONGO_URI: str = ""
    MONGO_DB_NAME: str = "apple_trader_prod"
    API_SECRET_KEY: str = "AppleTraderDefaultMasterKey2026"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    DISCORD_WEBHOOK_URL: str = ""
    DEFAULT_SL_PERCENT: float = 1.5
    DEFAULT_TP_PERCENT: float = 3.0
    AUTO_START_ON_ACCOUNT_SAVE: bool = True

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
