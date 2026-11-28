from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Apple Trader · Swiss Private Banking"
    app_version: str = "8.0.0"
    mongo_uri: str = ""
    mongo_db_name: str = "apple_trader_v6_7"
    api_secret_key: str = "apple-trader-default-secret-key"
    fernet_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    discord_webhook_url: str = ""
    notion_api_key: str = ""
    notion_database_id: str = ""
    default_sl_percent: float = 1.2
    default_risk_percent: float = 1.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
