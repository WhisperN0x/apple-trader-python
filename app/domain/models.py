from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class TradeSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class AccountMode(str, Enum):
    PAPER = "PAPER"
    LIVE = "LIVE"


@dataclass(frozen=True)
class Candle:
    timestamp: int
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class RiskParameters:
    risk_per_trade_usd: float = 2.0
    sl_percent: float = 1.25
    tp_percent: float = 2.60
    min_ml_confidence: float = 0.58
    daily_target_usd: float = 7.0
    daily_stop_loss_usd: float = -3.5


@dataclass(frozen=True)
class NeuralSignal:
    symbol: str
    last_price: float
    rsi: float
    pattern: str
    side: TradeSide
    hybrid_confidence: float
    trend_label: str
    stop_loss: float
    take_profit: float


@dataclass(frozen=True)
class BrokerOrderReceipt:
    order_id: str
    status: str
    submitted_to_broker: bool
    broker_message: str
    filled_avg_price: float = 0.0


@dataclass(frozen=True)
class TradingAccount:
    id: str
    name: str
    broker: str
    mode: AccountMode
    initial_balance: float
    balance: float
    equity: float
    daily_pnl: float
    default_symbol: str
    is_active: bool
    api_key_enc: str = ""
    api_secret_enc: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def with_updated_balance(self, pnl_delta: float) -> "TradingAccount":
        new_bal = round(self.balance + pnl_delta, 2)
        new_daily = round(self.daily_pnl + pnl_delta, 2)
        return replace(self, balance=new_bal, equity=new_bal, daily_pnl=new_daily)

    def with_active_state(self, active: bool) -> "TradingAccount":
        return replace(self, is_active=active)


@dataclass(frozen=True)
class TradeExecution:
    id: str
    order_id: str
    account_id: str
    account_name: str
    broker: str
    mode: str
    symbol: str
    side: str
    amount_usd: float
    entry_price: float
    stop_loss: float
    take_profit: float
    pnl_usd: float
    pattern: str
    neural_confidence: float
    status: str = "FILLED"
    broker_sync_note: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass(frozen=True)
class BotState:
    is_running: bool = False
    pause_reason: str = "En espera: pulsa 'Operar Bot' para iniciar el escaneo."
    selected_symbol: str = "AAPL"
    last_scan_at: Optional[str] = None
    last_signal_summary: str = "Sin escaneos ejecutados aún."
    risk: RiskParameters = field(default_factory=RiskParameters)
