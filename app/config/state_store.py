from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from app.config.database import (
    get_db,
    memory_copilot_history,
    memory_daily_peak,
    memory_system_state,
)
from app.config.settings import AUTO_TRADE_ENABLED


async def save_system_doc(doc_id: str, payload: Dict[str, Any]) -> None:
    record = {"_id": doc_id, **payload, "updated_at": datetime.now(timezone.utc).isoformat()}
    db = get_db()
    if db is not None:
        try:
            await db.system_state.replace_one({"_id": doc_id}, record, upsert=True)
            return
        except Exception as exc:
            print(f"[STATE] Error guardando {doc_id} en MongoDB: {exc}")
    memory_system_state[doc_id] = record


async def load_system_doc(doc_id: str) -> Optional[Dict[str, Any]]:
    db = get_db()
    if db is not None:
        try:
            doc = await db.system_state.find_one({"_id": doc_id})
            if doc:
                return doc
        except Exception as exc:
            print(f"[STATE] Error leyendo {doc_id} de MongoDB: {exc}")
    return memory_system_state.get(doc_id)


async def persist_auto_trade_state(enabled: bool, source: str = "PWA") -> None:
    await save_system_doc("runtime_control", {"auto_trade_enabled": bool(enabled), "changed_by": source})


async def restore_auto_trade_state() -> bool:
    doc = await load_system_doc("runtime_control")
    if doc and "auto_trade_enabled" in doc:
        return bool(doc["auto_trade_enabled"])
    return bool(AUTO_TRADE_ENABLED)


async def persist_asset_elo_map(elo_map: Dict[str, float]) -> None:
    await save_system_doc("asset_elo_ratings", {"ratings": dict(elo_map)})


async def restore_asset_elo_map() -> Dict[str, float]:
    doc = await load_system_doc("asset_elo_ratings")
    if doc and isinstance(doc.get("ratings"), dict):
        return {str(k): float(v) for k, v in doc["ratings"].items()}
    return {}


async def persist_daily_peak(day_key: str, peak_usd: float, floor_usd: float) -> None:
    memory_daily_peak[day_key] = float(peak_usd)
    await save_system_doc(
        f"daily_profit_lock_{day_key}",
        {"day_key": day_key, "peak_live_pnl_usd": round(float(peak_usd), 2), "locked_floor_usd": round(float(floor_usd), 2)},
    )


async def restore_daily_peak(day_key: str) -> float:
    mem_val = float(memory_daily_peak.get(day_key, 0.0))
    doc = await load_system_doc(f"daily_profit_lock_{day_key}")
    db_val = float(doc.get("peak_live_pnl_usd", 0.0)) if doc else 0.0
    best = max(mem_val, db_val)
    memory_daily_peak[day_key] = best
    return best


async def persist_symbol_cooldowns(cooldowns: Dict[str, float]) -> None:
    await save_system_doc("symbol_cooldowns", {"timestamps": dict(cooldowns)})


async def restore_symbol_cooldowns() -> Dict[str, float]:
    doc = await load_system_doc("symbol_cooldowns")
    if doc and isinstance(doc.get("timestamps"), dict):
        return {str(k): float(v) for k, v in doc["timestamps"].items()}
    return {}


async def append_copilot_turn(user_msg: str, assistant_msg: str) -> None:
    turn = {
        "user": user_msg[:400],
        "assistant": assistant_msg[:700],
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    doc = await load_system_doc("copilot_memory")
    history: List[Dict[str, str]] = list(doc.get("turns", [])) if doc else list(memory_copilot_history)
    history.append(turn)
    history = history[-8:]
    memory_copilot_history[:] = history
    await save_system_doc("copilot_memory", {"turns": history})


async def get_copilot_history() -> List[Dict[str, str]]:
    doc = await load_system_doc("copilot_memory")
    if doc and isinstance(doc.get("turns"), list):
        return list(doc["turns"])
    return list(memory_copilot_history)
