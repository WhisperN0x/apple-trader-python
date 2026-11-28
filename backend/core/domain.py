from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AccountCreateRequest(BaseModel):
    alias: str = Field(..., min_length=2, max_length=60)
    broker: Literal["ALPACA", "OANDA", "COINBASE", "KRAKEN"]
    environment: Literal["DEMO", "REAL"] = "DEMO"
    asset_classes: List[str] = Field(default_factory=lambda: ["ACCIONES", "CRIPTO"])
    credentials: Dict[str, str] = Field(default_factory=dict)
    active: bool = True


class AccountUpdateRequest(BaseModel):
    alias: Optional[str] = None
    active: Optional[bool] = None
    environment: Optional[Literal["DEMO", "REAL"]] = None
    credentials: Optional[Dict[str, str]] = None


class BotSettingsPayload(BaseModel):
    autonomous_enabled: bool = True
    scan_interval_minutes: int = Field(default=5, ge=1, le=240)
    ml_model_type: Literal["RANDOM_FOREST", "MLP_NEURAL", "ENSEMBLE_LSTM_RF"] = "ENSEMBLE_LSTM_RF"
    min_confidence_pct: float = Field(default=72.0, ge=50.0, le=99.0)
    max_risk_per_trade_pct: float = Field(default=1.0, ge=0.1, le=10.0)
    max_daily_loss_pct: float = Field(default=3.0, ge=0.5, le=25.0)
    max_open_trades: int = Field(default=5, ge=1, le=50)
    require_gemini_audit: bool = True
    auto_close_on_sl_tp: bool = True


class WatchlistItemRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=30)
    asset_class: str = "ACCIONES"
    timeframe: Literal["1m", "5m", "15m", "1H", "4H", "1D"] = "15m"
    broker: str = "ALPACA"
    enabled: bool = True


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    attachment_name: Optional[str] = None
    attachment_kind: Optional[str] = None
