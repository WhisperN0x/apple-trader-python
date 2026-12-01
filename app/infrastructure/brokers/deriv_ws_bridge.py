import asyncio
import json
import time
from typing import Any, Dict
import websockets


class DerivWebSocketBridge:
    def __init__(self, app_id: str = "1089"):
        self.app_id = app_id or "1089"
        self.ws_url = f"wss://ws.derivws.com/websockets/v3?app_id={self.app_id}"

    async def _send_and_recv(self, ws, payload: Dict[str, Any], timeout: float = 8.0) -> Dict[str, Any]:
        await ws.send(json.dumps(payload))
        raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
        return json.loads(raw)

    async def verify_and_get_balance(self, api_token: str) -> Dict[str, Any]:
        t0 = time.perf_counter()
        try:
            async with websockets.connect(self.ws_url, open_timeout=8.0, close_timeout=4.0) as ws:
                auth_resp = await self._send_and_recv(ws, {"authorize": api_token})
                if "error" in auth_resp:
                    err = auth_resp["error"].get("message", "Token inválido en Deriv")
                    raise ValueError(f"Deriv rechazó el token: {err}")

                auth_data = auth_resp.get("authorize", {})
                login_id = auth_data.get("loginid", "DRV-UNKNOWN")
                is_virtual = bool(auth_data.get("is_virtual", 1))
                currency = auth_data.get("currency", "USD")
                balance = round(float(auth_data.get("balance", 0.0)), 2)
                latency_ms = max(15, int((time.perf_counter() - t0) * 1000))

                return {
                    "account_id": login_id,
                    "is_virtual": is_virtual,
                    "currency": currency,
                    "equity": balance,
                    "free_balance": balance,
                    "in_use_balance": 0.0,
                    "latency_ms": latency_ms
                }
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Error conectando al WebSocket de Deriv: {str(exc)}")

    async def execute_market_contract(
        self,
        api_token: str,
        symbol: str,
        side: str,
        stake_usd: float = 10.0,
        duration: int = 5,
        duration_unit: str = "t"
    ) -> Dict[str, Any]:
        is_buy = side.upper() in ("BUY", "LONG")
        contract_type = "CALL" if is_buy else "PUT"
        amount = round(max(1.0, stake_usd), 2)

        try:
            async with websockets.connect(self.ws_url, open_timeout=8.0, close_timeout=4.0) as ws:
                auth_resp = await self._send_and_recv(ws, {"authorize": api_token})
                if "error" in auth_resp:
                    return {"executed": False, "error": f"Deriv Auth: {auth_resp['error'].get('message')}"}

                proposal_req = {
                    "proposal": 1,
                    "amount": amount,
                    "basis": "stake",
                    "contract_type": contract_type,
                    "currency": "USD",
                    "duration": duration,
                    "duration_unit": duration_unit,
                    "symbol": symbol
                }
                prop_resp = await self._send_and_recv(ws, proposal_req)
                if "error" in prop_resp:
                    return {"executed": False, "error": f"Deriv Proposal ({symbol}): {prop_resp['error'].get('message')}"}

                proposal_id = prop_resp.get("proposal", {}).get("id")
                ask_price = prop_resp.get("proposal", {}).get("ask_price", amount)
                if not proposal_id:
                    return {"executed": False, "error": "Deriv no devolvió proposal_id válido."}

                buy_resp = await self._send_and_recv(ws, {"buy": proposal_id, "price": ask_price})
                if "error" in buy_resp:
                    return {"executed": False, "error": f"Deriv Buy ({symbol}): {buy_resp['error'].get('message')}"}

                buy_data = buy_resp.get("buy", {})
                contract_id = str(buy_data.get("contract_id", "DRV-CONTRACT"))
                tx_id = str(buy_data.get("transaction_id", contract_id))
                return {
                    "executed": True,
                    "order_id": f"{contract_id} (TX:{tx_id})",
                    "status": "OPEN_WS",
                    "sl_price": None,
                    "tp_price": None,
                    "bracket_native": True
                }
        except Exception as exc:
            return {"executed": False, "error": f"Excepción WebSocket Deriv: {str(exc)}"}
