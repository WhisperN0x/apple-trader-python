from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "Apple Trader Multi-Broker Engine"
    VERSION: str = "10.8.0"
    MONGO_URI: str = ""
    MONGO_DB_NAME: str = "apple_trader_prod"
    API_SECRET_KEY: str = "AppleTraderDefaultMasterKey2026"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    DISCORD_WEBHOOK_URL: str = ""
    DERIV_APP_ID: str = "1089"
    DERIV_FIXED_STAKE_USD: float = 10.0
    EQUITY_RISK_PCT: float = 2.0
    MAX_DAILY_LOSS_PCT: float = 4.0
    DEFAULT_SL_PERCENT: float = 1.5
    DEFAULT_TP_PERCENT: float = 3.0
    ML_RETRAIN_INTERVAL_MINUTES: int = 30
    AUTO_START_ON_ACCOUNT_SAVE: bool = True

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
