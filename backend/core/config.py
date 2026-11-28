import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class AppSettings:
    app_env: str = os.getenv("APP_ENV", "production")
    app_port: int = int(os.getenv("APP_PORT", "8000"))
    mongodb_uri: str = os.getenv("MONGODB_URI", "")
    mongodb_db_name: str = os.getenv("MONGODB_DB_NAME", "apple_trader_db")
    fernet_secret_key: str = os.getenv("FERNET_SECRET_KEY", "")
    master_recovery_key: str = os.getenv("MASTER_RECOVERY_KEY", "Remy")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    max_pin_attempts: int = int(os.getenv("MAX_PIN_ATTEMPTS", "10"))
    default_sl_percent: float = float(os.getenv("DEFAULT_SL_PERCENT", "1.25"))
    default_tp_percent: float = float(os.getenv("DEFAULT_TP_PERCENT", "2.60"))
    auto_start_on_account_save: bool = (
        os.getenv("AUTO_START_ON_ACCOUNT_SAVE", "false").lower() == "true"
    )


settings = AppSettings()
