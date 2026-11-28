from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional


class BotAssetStatus(str, Enum):
    STANDBY = "STANDBY"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    IN_POSITION = "IN_POSITION"


class TradeSide(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


@dataclass
class LolRankTier:
    name: str
    division_label: str
    min_lp: int
    max_lp: Optional[int]
    badge_color: str


LOL_RANK_LADDER: List[LolRankTier] = [
    LolRankTier("Hierro / Basura", "Sótano Tóxico", 0, 99, "#64748b"),
    LolRankTier("Bronce", "Cazador de Sombras", 100, 249, "#b45309"),
    LolRankTier("Plata", "Filo de Acero", 250, 449, "#94a3b8"),
    LolRankTier("Oro", "Pulso Dorado", 450, 699, "#eab308"),
    LolRankTier("Platino", "Cuchilla Nocturna", 700, 999, "#22d3ee"),
    LolRankTier("Esmeralda", "Velo Esmeralda", 1000, 1399, "#10b981"),
    LolRankTier("Diamante", "Cristal Letal", 1400, 1899, "#60a5fa"),
    LolRankTier("Maestro / Gran Maestro", "Soberano del Abismo", 1900, 2499, "#c084fc"),
    LolRankTier("Challenger", "Leyenda Absoluta", 2500, None, "#f43f5e"),
]


WIN_TERROR_TITLES = [
    "El Exorcista de tu Saldo Rojo",
    "La Motosierra del Spread",
    "Drácula Chupándole el Pip al Mercado",
    "El Fantasma que Nadie Vio Entrar (Pero Todos Vieron Cobrar)",
]

LOSS_TERROR_TITLES = [
    "La Masacre de tu Sentido Común",
    "El Zombie que Revivió Solo para Perder",
    "La Maldición del 'A mí No Me Toca el Stop Loss'",
    "El Payaso Asesino del Apalancamiento",
]


@dataclass
class TradeRecord:
    trade_id: str
    symbol: str
    account_id: str
    side: TradeSide
    entry_price: float
    exit_or_current_price: float
    stop_loss: float
    take_profit: float
    size: float
    pnl_usd: float
    pnl_percent: float
    lp_delta: int
    roast_title: str
    terror_nft_code: str
    terror_nft_name: str
    status: str = "CLOSED"
    ml_confidence: float = 0.75
    gemini_note: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
