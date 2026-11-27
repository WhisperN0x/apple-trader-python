from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
import httpx

_cached_events: List[Dict[str, Any]] = []
_last_fetched_utc: datetime | None = None


async def refresh_macro_calendar() -> List[Dict[str, Any]]:
    """
    Descarga eventos macroeconomicos gratuitos (ForexFactory / Faireconomy JSON feed)
    y filtra eventos de alto impacto ('High') en USD que pueden provocar mechazos violentos.
    """
    global _cached_events, _last_fetched_utc
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json")
            if res.status_code == 200:
                raw = res.json()
                high_usd = []
                for ev in raw:
                    if str(ev.get("impact", "")).lower() == "high" and str(ev.get("country", "")).upper() in ("USD", "EUR"):
                        dt_str = ev.get("date", "")
                        try:
                            dt_parsed = datetime.fromisoformat(dt_str)
                            if dt_parsed.tzinfo is None:
                                dt_parsed = dt_parsed.replace(tzinfo=timezone.utc)
                            high_usd.append(
                                {
                                    "title": str(ev.get("title", "Noticia Alto Impacto")),
                                    "country": str(ev.get("country", "USD")),
                                    "date_utc": dt_parsed.astimezone(timezone.utc).isoformat(),
                                    "timestamp": dt_parsed.astimezone(timezone.utc).timestamp(),
                                }
                            )
                        except Exception:
                            continue
                _cached_events = high_usd
                _last_fetched_utc = datetime.now(timezone.utc)
    except Exception:
        pass
    return _cached_events


async def get_macro_shield_status(window_minutes: int = 15) -> Dict[str, Any]:
    """
    Verifica si estamos dentro de +/- 15 minutos de una noticia macro de alto impacto.
    """
    now_utc = datetime.now(timezone.utc)
    if _last_fetched_utc is None or (now_utc - _last_fetched_utc) > timedelta(hours=6):
        await refresh_macro_calendar()

    now_ts = now_utc.timestamp()
    radius_sec = window_minutes * 60
    upcoming = []

    for ev in _cached_events:
        diff = ev["timestamp"] - now_ts
        if abs(diff) <= radius_sec:
            return {
                "blocked": True,
                "active_event": f"{ev['country']}: {ev['title']}",
                "minutes_to_event": round(diff / 60.0, 1),
                "upcoming_count": len(_cached_events),
            }
        if 0 < diff <= 86400:
            upcoming.append(
                {
                    "title": f"{ev['country']}: {ev['title']}",
                    "in_hours": round(diff / 3600.0, 1),
                }
            )

    return {
        "blocked": False,
        "active_event": None,
        "minutes_to_event": None,
        "upcoming_24h": upcoming[:3],
    }
