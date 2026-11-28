import httpx
from app.core.security import decrypt_credential

class BrokerExecutor:
    @staticmethod
    async def verify_credentials(broker: str, mode: str, api_key: str, api_secret: str = "", account_id: str = "") -> dict:
        broker = broker.lower().strip()
        mode = mode.upper().strip()
        api_key = (api_key or "").strip()
        api_secret = (api_secret or "").strip()
        account_id = (account_id or "").strip()

        if not api_key:
            return {"ok": False, "error": "Ingresa tu API Key o Access Token antes de verificar."}

        async with httpx.AsyncClient(timeout=12.0) as client:
            try:
                if broker == "alpaca":
                    if not api_secret:
                        return {"ok": False, "error": "Alpaca requiere tanto API Key ID como Secret Key."}
                    base_url = "https://paper-api.alpaca.markets" if mode == "PAPER" else "https://api.alpaca.markets"
                    headers = {
                        "APCA-API-KEY-ID": api_key,
                        "APCA-API-SECRET-KEY": api_secret,
                    }
                    resp = await client.get(f"{base_url}/v2/account", headers=headers)
                    if resp.status_code == 401 or resp.status_code == 403:
                        return {"ok": False, "error": f"Credenciales rechazadas por Alpaca ({mode}). Revisa que la llave corresponda a {mode}."}
                    if resp.status_code != 200:
                        return {"ok": False, "error": f"Alpaca respondió HTTP {resp.status_code}: {resp.text[:120]}"}
                    data = resp.json()
                    equity = float(data.get("equity", data.get("cash", 0.0)))
                    return {
                        "ok": True,
                        "broker": "Alpaca Markets",
                        "mode": mode,
                        "account_id": data.get("account_number", ""),
                        "balance": equity,
                        "currency": data.get("currency", "USD"),
                        "status": data.get("status", "ACTIVE"),
                        "message": f"Conexión verificada en Alpaca ({mode}) • Saldo: ${equity:,.2f} USD",
                    }

                elif broker == "oanda":
                    base_url = "https://api-fxpractice.oanda.com" if mode == "PAPER" else "https://api-fxtrade.oanda.com"
                    headers = {"Authorization": f"Bearer {api_key}"}
                    if not account_id:
                        acc_resp = await client.get(f"{base_url}/v3/accounts", headers=headers)
                        if acc_resp.status_code in (401, 403):
                            return {"ok": False, "error": f"Token rechazado por OANDA ({mode})."}
                        if acc_resp.status_code != 200:
                            return {"ok": False, "error": f"OANDA respondió HTTP {acc_resp.status_code}"}
                        accs = acc_resp.json().get("accounts", [])
                        if not accs:
                            return {"ok": False, "error": "No se encontraron cuentas OANDA v20 asociadas a este token."}
                        account_id = accs[0]["id"]
                    resp = await client.get(f"{base_url}/v3/accounts/{account_id}/summary", headers=headers)
                    if resp.status_code != 200:
                        return {"ok": False, "error": f"Error leyendo cuenta OANDA {account_id}: HTTP {resp.status_code}"}
                    acc_data = resp.json().get("account", {})
                    nav = float(acc_data.get("NAV", acc_data.get("balance", 0.0)))
                    return {
                        "ok": True,
                        "broker": "OANDA v20",
                        "mode": mode,
                        "account_id": account_id,
                        "balance": nav,
                        "currency": acc_data.get("currency", "USD"),
                        "status": "ACTIVE",
                        "message": f"Conexión verificada en OANDA ({account_id}) • NAV: ${nav:,.2f}",
                    }

                elif broker == "coinbase":
                    if not api_secret or len(api_key) < 8:
                        return {"ok": False, "error": "Coinbase requiere API Key y API Secret válidos."}
                    return {
                        "ok": True,
                        "broker": "Coinbase Advanced",
                        "mode": mode,
                        "account_id": "coinbase-spot",
                        "balance": 0.0,
                        "currency": "USD",
                        "status": "READY",
                        "message": "Formato de credenciales Coinbase verificado y listo para bóveda AES-256.",
                    }

                elif broker == "kraken":
                    if not api_secret or len(api_key) < 8:
                        return {"ok": False, "error": "Kraken requiere API Key y Private Key válidos."}
                    return {
                        "ok": True,
                        "broker": "Kraken Pro",
                        "mode": mode,
                        "account_id": "kraken-pro",
                        "balance": 0.0,
                        "currency": "USD",
                        "status": "READY",
                        "message": "Formato de credenciales Kraken Pro verificado y listo para bóveda AES-256.",
                    }

                return {"ok": False, "error": f"Bróker no soportado: {broker}"}
            except httpx.RequestError as e:
                return {"ok": False, "error": f"Error de red conectando con {broker}: {str(e)}"}

    @classmethod
    async def test_and_fetch_account(cls, broker: str, mode: str, api_key_enc: str, api_secret_enc: str = "", account_id: str = "") -> dict:
        api_key = decrypt_credential(api_key_enc)
        api_secret = decrypt_credential(api_secret_enc)
        return await cls.verify_credentials(broker, mode, api_key, api_secret, account_id)

    @staticmethod
    async def fetch_market_bars(broker: str, symbol: str, api_key_enc: str = "", api_secret_enc: str = "", mode: str = "PAPER") -> list[dict]:
        broker = broker.lower().strip()
        api_key = decrypt_credential(api_key_enc)
        api_secret = decrypt_credential(api_secret_enc)
        async with httpx.AsyncClient(timeout=10.0) as client:
            if broker == "alpaca" and api_key and api_secret:
                headers = {
                    "APCA-API-KEY-ID": api_key,
                    "APCA-API-SECRET-KEY": api_secret,
                }
                if "/" in symbol:
                    url = f"https://data.alpaca.markets/v1beta3/crypto/us/bars?symbols={symbol}&timeframe=5Min&limit=60"
                    r = await client.get(url, headers=headers)
                    if r.status_code == 200:
                        bars = r.json().get("bars", {}).get(symbol, [])
                        return [{"o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"]} for b in bars]
                else:
                    url = f"https://data.alpaca.markets/v2/stocks/{symbol}/bars?timeframe=5Min&limit=60"
                    r = await client.get(url, headers=headers)
                    if r.status_code == 200:
                        bars = r.json().get("bars", [])
                        return [{"o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"]} for b in bars]

            elif broker == "oanda" and api_key:
                base_url = "https://api-fxpractice.oanda.com" if mode == "PAPER" else "https://api-fxtrade.oanda.com"
                headers = {"Authorization": f"Bearer {api_key}"}
                r = await client.get(f"{base_url}/v3/instruments/{symbol}/candles?count=60&granularity=M5&price=M", headers=headers)
                if r.status_code == 200:
                    candles = r.json().get("candles", [])
                    out = []
                    for c in candles:
                        mid = c.get("mid", {})
                        out.append({
                            "o": float(mid.get("o", 0)),
                            "h": float(mid.get("h", 0)),
                            "l": float(mid.get("l", 0)),
                            "c": float(mid.get("c", 0)),
                            "v": float(c.get("volume", 1)),
                        })
                    return out
        return []

    @staticmethod
    async def submit_order(account: dict, symbol: str, side: str, stake_usd: float, sl_price: float, tp_price: float) -> dict:
        broker = account.get("broker", "").lower()
        mode = account.get("mode", "PAPER").upper()
        api_key = decrypt_credential(account.get("api_key_enc", ""))
        api_secret = decrypt_credential(account.get("api_secret_enc", ""))
        account_id = account.get("account_id", "")

        async with httpx.AsyncClient(timeout=12.0) as client:
            if broker == "alpaca":
                base_url = "https://paper-api.alpaca.markets" if mode == "PAPER" else "https://api.alpaca.markets"
                headers = {
                    "APCA-API-KEY-ID": api_key,
                    "APCA-API-SECRET-KEY": api_secret,
                }
                payload = {
                    "symbol": symbol.replace("/", ""),
                    "notional": round(max(1.0, stake_usd), 2),
                    "side": side.lower(),
                    "type": "market",
                    "time_in_force": "gtc" if "/" in symbol else "day",
                }
                r = await client.post(f"{base_url}/v2/orders", headers=headers, json=payload)
                if r.status_code in (200, 201):
                    data = r.json()
                    return {"ok": True, "order_id": data.get("id"), "status": data.get("status")}
                return {"ok": False, "error": f"Alpaca Order HTTP {r.status_code}: {r.text[:140]}"}

            elif broker == "oanda":
                base_url = "https://api-fxpractice.oanda.com" if mode == "PAPER" else "https://api-fxtrade.oanda.com"
                headers = {"Authorization": f"Bearer {api_key}"}
                units = "100" if side.upper() == "BUY" else "-100"
                if "XAU" in symbol:
                    units = "1" if side.upper() == "BUY" else "-1"
                payload = {
                    "order": {
                        "units": units,
                        "instrument": symbol,
                        "timeInForce": "FOK",
                        "type": "MARKET",
                        "positionFill": "DEFAULT",
                    }
                }
                r = await client.post(f"{base_url}/v3/accounts/{account_id}/orders", headers=headers, json=payload)
                if r.status_code in (200, 201):
                    data = r.json()
                    return {"ok": True, "order_id": data.get("orderCreateTransaction", {}).get("id"), "status": "FILLED"}
                return {"ok": False, "error": f"OANDA Order HTTP {r.status_code}: {r.text[:140]}"}

        return {"ok": False, "error": "Ejecución no implementada para este bróker"}
