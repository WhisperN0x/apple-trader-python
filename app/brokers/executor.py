from typing import Any, Dict
import httpx
from app.config.crypto_vault import decrypt_secret


async def execute_broker_order(account: Dict[str, Any], symbol: str, side: str, amount_usd: float) -> Dict[str, Any]:
    broker_id = account.get("broker_id", "").lower()
    env = account.get("environment", "PAPER").upper()
    api_key = decrypt_secret(account.get("api_key_enc", "")) or account.get("api_key", "")
    api_secret = decrypt_secret(account.get("api_secret_enc", "")) or account.get("api_secret", "")

    if broker_id == "alpaca" and env == "PAPER" and api_key and api_secret and not api_key.startswith("test"):
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    "https://paper-api.alpaca.markets/v2/orders",
                    headers={
                        "APCA-API-KEY-ID": api_key,
                        "APCA-API-SECRET-KEY": api_secret,
                    },
                    json={
                        "symbol": symbol.replace("/", ""),
                        "notional": round(amount_usd, 2),
                        "side": side.lower(),
                        "type": "market",
                        "time_in_force": "day",
                    },
                )
                if resp.status_code in (200, 201):
                    data = resp.json()
                    return {
                        "status": "EXECUTED_ALPACA_PAPER",
                        "order_id": data.get("id", ""),
                        "symbol": symbol.upper(),
                        "side": side.upper(),
                        "amount_usd": round(amount_usd, 2),
                    }
        except Exception:
            pass

    return {
        "status": f"SIMULATED_{env}_FILLED",
        "order_id": f"sim_{broker_id}_{symbol}_{side}".lower(),
        "symbol": symbol.upper(),
        "side": side.upper(),
        "amount_usd": round(amount_usd, 2),
    }
