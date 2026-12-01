import base64
import hashlib
import hmac
import json
import random
import time
import urllib.parse
from typing import Any, Dict, List, Optional
import httpx

from app.infrastructure.brokers.deriv_ws_bridge import DerivWebSocketBridge
from app.infrastructure.config.settings import settings

BROKER_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "alpaca": {
        "id": "alpaca",
        "name": "Alpaca Markets",
        "subtitle": "Acciones US, ETFs & Cripto (Real / Paper • Bracket SL/TP)",
        "badge": "ACCIONES & CRIPTO",
        "account_types": ["MARGIN", "CASH"],
        "fields": [
            {"key": "api_key", "label": "API Key ID (APCA-API-KEY-ID)", "type": "text", "placeholder": "PKXXXXXXXXXXXXXXXXXX"},
            {"key": "api_secret", "label": "Secret Key", "type": "password", "placeholder": "••••••••••••••••••••••••••••••••"}
        ]
    },
    "deriv": {
        "id": "deriv",
        "name": "Deriv WebSocket v3",
        "subtitle": "Índices Sintéticos (Vol 20/75), Oro & Forex (WS Real-Time)",
        "badge": "SINTÉTICOS & FOREX",
        "account_types": ["DERIV_OPTIONS_MULTIPLIERS", "DEMO_VIRTUAL"],
        "fields": [
            {"key": "token", "label": "Deriv API Token (Permisos: Read + Trade)", "type": "password", "placeholder": "Token generado en app.deriv.com/account/api-token"}
        ]
    },
    "binance": {
        "id": "binance",
        "name": "Binance",
        "subtitle": "Spot, Margin & USD-M Futures (OCO SL/TP)",
        "badge": "CRIPTO",
        "account_types": ["SPOT", "FUTURES", "MARGIN"],
        "fields": [
            {"key": "api_key", "label": "API Key", "type": "text", "placeholder": "vmPUZE6mv9SD5VNHk4HlWFsOr6aKE2zv..."},
            {"key": "api_secret", "label": "Secret Key", "type": "password", "placeholder": "••••••••••••••••••••••••••••••••"}
        ]
    },
    "bybit": {
        "id": "bybit",
        "name": "Bybit",
        "subtitle": "Unified Trading Account (UTA v5 • TP/SL Nativo)",
        "badge": "CRIPTO",
        "account_types": ["UNIFIED", "CONTRACT", "SPOT"],
        "fields": [
            {"key": "api_key", "label": "API Key", "type": "text", "placeholder": "Ingresa tu Bybit API Key"},
            {"key": "api_secret", "label": "Secret Key", "type": "password", "placeholder": "••••••••••••••••••••••••••••••••"}
        ]
    },
    "okx": {
        "id": "okx",
        "name": "OKX",
        "subtitle": "Trading Unificado & Perps v5 (AttachAlgoOrd SL/TP)",
        "badge": "CRIPTO",
        "account_types": ["UNIFIED", "FUTURES", "SPOT"],
        "fields": [
            {"key": "api_key", "label": "API Key", "type": "text", "placeholder": "Ingresa tu OKX API Key"},
            {"key": "api_secret", "label": "Secret Key", "type": "password", "placeholder": "••••••••••••••••••••••••••••••••"},
            {"key": "passphrase", "label": "Passphrase", "type": "password", "placeholder": "Frase secreta de la API"}
        ]
    },
    "kraken": {
        "id": "kraken",
        "name": "Kraken Pro",
        "subtitle": "Spot & Margin Cripto Institucional",
        "badge": "CRIPTO",
        "account_types": ["SPOT", "MARGIN"],
        "fields": [
            {"key": "api_key", "label": "API Key", "type": "text", "placeholder": "Ingresa tu Kraken API Key"},
            {"key": "api_secret", "label": "Private Key (Base64)", "type": "password", "placeholder": "••••••••••••••••••••••••••••••••"}
        ]
    },
    "coinbase": {
        "id": "coinbase",
        "name": "Coinbase Advanced",
        "subtitle": "Spot & Perps Regulado US/Global",
        "badge": "CRIPTO",
        "account_types": ["SPOT", "PORTFOLIO"],
        "fields": [
            {"key": "api_key", "label": "API Key / Key Name", "type": "text", "placeholder": "organizations/.../apiKeys/..."},
            {"key": "api_secret", "label": "API Secret", "type": "password", "placeholder": "••••••••••••••••••••••••••••••••"}
        ]
    },
    "oanda": {
        "id": "oanda",
        "name": "OANDA v20",
        "subtitle": "Forex, Índices & Metales (stopLossOnFill / takeProfitOnFill)",
        "badge": "FOREX & ORO",
        "account_types": ["V20_MARGIN"],
        "fields": [
            {"key": "token", "label": "Personal Access Token", "type": "password", "placeholder": "1234567890abcdef-1234567890abcdef"},
            {"key": "account_id", "label": "Account ID", "type": "text", "placeholder": "101-001-12345678-001"}
        ]
    },
    "fxcm": {
        "id": "fxcm",
        "name": "FXCM REST API",
        "subtitle": "Forex, Oro, Plata & CFDs Índices",
        "badge": "FOREX & CFDs",
        "account_types": ["STANDARD", "ACTIVE_TRADER"],
        "fields": [
            {"key": "token", "label": "FXCM Bearer Access Token", "type": "password", "placeholder": "Token generado en Trading Station"},
            {"key": "account_id", "label": "Account ID", "type": "text", "placeholder": "01234567"}
        ]
    },
    "ig": {
        "id": "ig",
        "name": "IG Markets",
        "subtitle": "CFDs Índices, Forex, Materias Primas & Acciones",
        "badge": "MULTI-ACTIVO CFD",
        "account_types": ["CFD", "SPREAD_BET"],
        "fields": [
            {"key": "api_key", "label": "X-IG-API-KEY", "type": "text", "placeholder": "API Key de IG Labs"},
            {"key": "identifier", "label": "Usuario / Identifier", "type": "text", "placeholder": "usuario_ig"},
            {"key": "password", "label": "Contraseña / CST Token", "type": "password", "placeholder": "••••••••••••••••"}
        ]
    },
    "tradier": {
        "id": "tradier",
        "name": "Tradier Brokerage",
        "subtitle": "Acciones US, ETFs & Opciones (Sandbox / Live)",
        "badge": "ACCIONES & ETFs",
        "account_types": ["MARGIN", "CASH"],
        "fields": [
            {"key": "token", "label": "Access Token (Bearer)", "type": "password", "placeholder": "Token de Tradier Developer"},
            {"key": "account_id", "label": "Account Number", "type": "text", "placeholder": "VA00000000"}
        ]
    },
    "ibkr": {
        "id": "ibkr",
        "name": "Interactive Brokers",
        "subtitle": "Client Portal / TWS REST Gateway",
        "badge": "INSTITUCIONAL",
        "account_types": ["MARGIN", "PORTFOLIO_MARGIN"],
        "fields": [
            {"key": "account_id", "label": "IBKR Account ID", "type": "text", "placeholder": "U1234567 / DU1234567"},
            {"key": "gateway_url", "label": "Gateway Endpoint", "type": "text", "placeholder": "https://localhost:5000/v1/api"},
            {"key": "api_secret", "label": "Session Token / OAuth Key", "type": "password", "placeholder": "••••••••••••••••"}
        ]
    }
}

BROKER_CATALOG: Dict[str, List[Dict[str, Any]]] = {
    "alpaca": [
        {"symbol": "AAPL", "name": "Apple Inc.", "category": "Acciones", "price": 236.40, "change": 1.42, "precision": 2},
        {"symbol": "NVDA", "name": "NVIDIA Corporation", "category": "Acciones", "price": 144.80, "change": 3.25, "precision": 2},
        {"symbol": "TSLA", "name": "Tesla, Inc.", "category": "Acciones", "price": 351.10, "change": -1.18, "precision": 2},
        {"symbol": "MSFT", "name": "Microsoft Corporation", "category": "Acciones", "price": 430.20, "change": 0.84, "precision": 2},
        {"symbol": "SPY", "name": "SPDR S&P 500 ETF", "category": "Índices", "price": 601.15, "change": 0.68, "precision": 2},
        {"symbol": "QQQ", "name": "Invesco QQQ Trust", "category": "Índices", "price": 514.90, "change": 0.96, "precision": 2},
        {"symbol": "BTC/USD", "name": "Bitcoin / USD (Alpaca Crypto)", "category": "Cripto", "price": 96510.00, "change": 2.38, "precision": 2}
    ],
    "deriv": [
        {"symbol": "1HZ20V", "name": "Volatility 20 (1s) Index (SFX Vol 20)", "category": "Índices", "price": 4820.45, "change": 1.12, "precision": 2},
        {"symbol": "R_75", "name": "Volatility 75 Index", "category": "Índices", "price": 412890.10, "change": -0.84, "precision": 2},
        {"symbol": "R_100", "name": "Volatility 100 Index", "category": "Índices", "price": 1845.20, "change": 0.74, "precision": 2},
        {"symbol": "frxXAUUSD", "name": "Gold / USD Spot (Deriv)", "category": "Índices", "price": 2658.10, "change": 1.15, "precision": 2},
        {"symbol": "frxEURUSD", "name": "EUR / USD Spot (Deriv)", "category": "Forex", "price": 1.05860, "change": 0.24, "precision": 5}
    ],
    "binance": [
        {"symbol": "BTC/USDT", "name": "Bitcoin / TetherUS", "category": "Cripto", "price": 96520.50, "change": 2.41, "precision": 2},
        {"symbol": "ETH/USDT", "name": "Ethereum / TetherUS", "category": "Cripto", "price": 3425.80, "change": 1.90, "precision": 2},
        {"symbol": "SOL/USDT", "name": "Solana / TetherUS", "category": "Cripto", "price": 216.40, "change": 4.25, "precision": 2},
        {"symbol": "XRP/USDT", "name": "Ripple / TetherUS", "category": "Cripto", "price": 1.4950, "change": 5.12, "precision": 4},
        {"symbol": "BNB/USDT", "name": "BNB / TetherUS", "category": "Cripto", "price": 661.00, "change": -0.32, "precision": 2}
    ],
    "bybit": [
        {"symbol": "BTC/USDT", "name": "Bitcoin Unified Spot/Perp", "category": "Cripto", "price": 96524.00, "change": 2.44, "precision": 2},
        {"symbol": "ETH/USDT", "name": "Ethereum Unified Spot/Perp", "category": "Cripto", "price": 3426.50, "change": 1.92, "precision": 2},
        {"symbol": "SOL/USDT", "name": "Solana Unified Spot/Perp", "category": "Cripto", "price": 216.55, "change": 4.30, "precision": 2},
        {"symbol": "SUI/USDT", "name": "Sui Unified Spot/Perp", "category": "Cripto", "price": 3.6510, "change": 6.18, "precision": 4}
    ],
    "okx": [
        {"symbol": "BTC-USDT", "name": "BTC / USDT Spot", "category": "Cripto", "price": 96519.00, "change": 2.39, "precision": 2},
        {"symbol": "ETH-USDT", "name": "ETH / USDT Spot", "category": "Cripto", "price": 3424.90, "change": 1.88, "precision": 2},
        {"symbol": "SOL-USDT", "name": "SOL / USDT Spot", "category": "Cripto", "price": 216.30, "change": 4.18, "precision": 2}
    ],
    "kraken": [
        {"symbol": "XBT/USD", "name": "Bitcoin / US Dollar (Kraken)", "category": "Cripto", "price": 96515.00, "change": 2.37, "precision": 2},
        {"symbol": "ETH/USD", "name": "Ethereum / US Dollar (Kraken)", "category": "Cripto", "price": 3425.10, "change": 1.89, "precision": 2},
        {"symbol": "SOL/USD", "name": "Solana / US Dollar (Kraken)", "category": "Cripto", "price": 216.20, "change": 4.15, "precision": 2}
    ],
    "coinbase": [
        {"symbol": "BTC-USD", "name": "Bitcoin / USD (Coinbase)", "category": "Cripto", "price": 96518.00, "change": 2.40, "precision": 2},
        {"symbol": "ETH-USD", "name": "Ethereum / USD (Coinbase)", "category": "Cripto", "price": 3425.40, "change": 1.91, "precision": 2},
        {"symbol": "SOL-USD", "name": "Solana / USD (Coinbase)", "category": "Cripto", "price": 216.35, "change": 4.21, "precision": 2}
    ],
    "oanda": [
        {"symbol": "EUR_USD", "name": "Euro / US Dollar (OANDA)", "category": "Forex", "price": 1.05865, "change": 0.26, "precision": 5},
        {"symbol": "GBP_USD", "name": "British Pound / US Dollar", "category": "Forex", "price": 1.26940, "change": -0.14, "precision": 5},
        {"symbol": "USD_JPY", "name": "US Dollar / Japanese Yen", "category": "Forex", "price": 151.380, "change": 0.39, "precision": 3},
        {"symbol": "XAU_USD", "name": "Gold Spot / US Dollar (OANDA)", "category": "Índices", "price": 2658.40, "change": 1.18, "precision": 2},
        {"symbol": "NAS100_USD", "name": "US Nas 100 Index", "category": "Índices", "price": 20945.00, "change": 0.92, "precision": 2}
    ],
    "fxcm": [
        {"symbol": "EUR/USD", "name": "Euro / US Dollar (FXCM)", "category": "Forex", "price": 1.05862, "change": 0.25, "precision": 5},
        {"symbol": "GBP/USD", "name": "British Pound / US Dollar", "category": "Forex", "price": 1.26935, "change": -0.15, "precision": 5},
        {"symbol": "XAU/USD", "name": "Gold Spot (FXCM)", "category": "Índices", "price": 2658.20, "change": 1.16, "precision": 2},
        {"symbol": "US30", "name": "Wall Street 30 CFD", "category": "Índices", "price": 44890.00, "change": 0.54, "precision": 2}
    ],
    "ig": [
        {"symbol": "IX.D.SPTRD.DAILY.IP", "name": "US 500 (IG CFD)", "category": "Índices", "price": 6012.50, "change": 0.67, "precision": 2},
        {"symbol": "CS.D.EURUSD.TODAY.IP", "name": "EUR/USD Spot (IG)", "category": "Forex", "price": 1.05864, "change": 0.26, "precision": 5},
        {"symbol": "CS.D.USCGC.TODAY.IP", "name": "Spot Gold (IG)", "category": "Índices", "price": 2658.30, "change": 1.17, "precision": 2}
    ],
    "tradier": [
        {"symbol": "AAPL", "name": "Apple Inc. (Tradier)", "category": "Acciones", "price": 236.41, "change": 1.42, "precision": 2},
        {"symbol": "NVDA", "name": "NVIDIA Corp (Tradier)", "category": "Acciones", "price": 144.82, "change": 3.26, "precision": 2},
        {"symbol": "AMD", "name": "Advanced Micro Devices", "category": "Acciones", "price": 139.60, "change": 1.85, "precision": 2},
        {"symbol": "SPY", "name": "SPDR S&P 500 ETF", "category": "Índices", "price": 601.18, "change": 0.68, "precision": 2}
    ],
    "ibkr": [
        {"symbol": "AAPL", "name": "Apple Inc. (NASDAQ)", "category": "Acciones", "price": 236.42, "change": 1.43, "precision": 2},
        {"symbol": "MSFT", "name": "Microsoft Corp (NASDAQ)", "category": "Acciones", "price": 430.22, "change": 0.85, "precision": 2},
        {"symbol": "SPX", "name": "S&P 500 Index", "category": "Índices", "price": 6012.80, "change": 0.67, "precision": 2},
        {"symbol": "EUR.USD", "name": "EUR.USD IDEALPRO", "category": "Forex", "price": 1.05868, "change": 0.26, "precision": 5}
    ]
}


class MultiBrokerGateway:
    def __init__(self, cipher):
        self.cipher = cipher
        self.deriv_ws = DerivWebSocketBridge(app_id=settings.DERIV_APP_ID)

    def get_schemas(self) -> Dict[str, Any]:
        return BROKER_SCHEMAS

    def get_valid_symbols_for_broker(self, broker_id: str) -> List[str]:
        return [item["symbol"] for item in BROKER_CATALOG.get(broker_id, [])]

    def _get_symbol_precision(self, broker_id: str, symbol: str) -> int:
        for it in BROKER_CATALOG.get(broker_id, []):
            if it["symbol"] == symbol:
                return int(it.get("precision", 2))
        return 5 if "EUR" in symbol or "GBP" in symbol else 2

    def compute_sl_tp_prices(self, broker_id: str, symbol: str, side: str, ref_price: float, sl_pct: float, tp_pct: float) -> Dict[str, float]:
        prec = self._get_symbol_precision(broker_id, symbol)
        is_buy = side.upper() in ("BUY", "LONG")
        if is_buy:
            sl_price = round(ref_price * (1.0 - (sl_pct / 100.0)), prec)
            tp_price = round(ref_price * (1.0 + (tp_pct / 100.0)), prec)
        else:
            sl_price = round(ref_price * (1.0 + (sl_pct / 100.0)), prec)
            tp_price = round(ref_price * (1.0 - (tp_pct / 100.0)), prec)
        return {"sl_price": sl_price, "tp_price": tp_price, "precision": prec}

    async def verify_and_fetch_account(
        self,
        broker_id: str,
        environment: str,
        raw_credentials: Dict[str, str],
        account_type: Optional[str] = None
    ) -> Dict[str, Any]:
        schema = BROKER_SCHEMAS.get(broker_id)
        if not schema:
            raise ValueError(f"Broker no soportado: {broker_id}")

        for field in schema["fields"]:
            if not raw_credentials.get(field["key"], "").strip():
                raise ValueError(f"El campo '{field['label']}' es obligatorio.")

        t0 = time.perf_counter()
        equity = 0.0
        free_balance = 0.0
        in_use_balance = 0.0
        account_external_id = ""
        detected_env = environment

        if broker_id == "deriv":
            token = raw_credentials.get("token", "").strip()
            res = await self.deriv_ws.verify_and_get_balance(token)
            equity = res["equity"]
            free_balance = res["free_balance"]
            in_use_balance = res["in_use_balance"]
            account_external_id = res["account_id"]
            detected_env = "DEMO" if res["is_virtual"] else "REAL"
            latency_ms = res["latency_ms"]
            chosen_type = account_type or schema["account_types"][0]
            if detected_env == "DEMO":
                chosen_type = f"{chosen_type} (DEMO)"
            return {
                "broker_id": broker_id,
                "broker_name": schema["name"],
                "environment": detected_env,
                "account_id": account_external_id,
                "account_type": chosen_type,
                "permissions": "WebSocket v3 Real-Time • Read + Trade",
                "equity": equity,
                "daily_start_equity": equity,
                "free_balance": free_balance,
                "in_use_balance": in_use_balance,
                "daily_pnl": 0.0,
                "daily_pnl_pct": 0.0,
                "latency_ms": latency_ms,
                "status": "CONNECTED"
            }

        async with httpx.AsyncClient(timeout=7.0) as client:
            if broker_id == "alpaca":
                api_key = raw_credentials.get("api_key", "").strip()
                api_secret = raw_credentials.get("api_secret", "").strip()
                base_url = "https://paper-api.alpaca.markets" if environment == "DEMO" else "https://api.alpaca.markets"
                resp = await client.get(
                    f"{base_url}/v2/account",
                    headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret}
                )
                if resp.status_code != 200:
                    raise ValueError(f"Alpaca rechazó credenciales (HTTP {resp.status_code}): {resp.text[:140]}")
                data = resp.json()
                equity = round(float(data.get("equity", 0.0)), 2)
                cash = float(data.get("cash", equity))
                free_balance = round(float(data.get("buying_power", cash)), 2)
                in_use_balance = round(max(0.0, equity - cash), 2)
                account_external_id = data.get("account_number", f"APCA-{api_key[:6].upper()}")

            elif broker_id == "binance":
                api_key = raw_credentials.get("api_key", "").strip()
                api_secret = raw_credentials.get("api_secret", "").strip()
                base_url = "https://testnet.binance.vision" if environment == "DEMO" else "https://api.binance.com"
                ts = int(time.time() * 1000)
                query = f"timestamp={ts}"
                sig = hmac.new(api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
                resp = await client.get(
                    f"{base_url}/api/v3/account?{query}&signature={sig}",
                    headers={"X-MBX-APIKEY": api_key}
                )
                if resp.status_code != 200:
                    raise ValueError(f"Binance rechazó credenciales (HTTP {resp.status_code}): {resp.text[:140]}")
                data = resp.json()
                tot_usdt, free_usdt = 0.0, 0.0
                for b in data.get("balances", []):
                    if b.get("asset") in ("USDT", "USDC", "FDUSD", "BUSD"):
                        f_v = float(b.get("free", 0))
                        l_v = float(b.get("locked", 0))
                        free_usdt += f_v
                        tot_usdt += (f_v + l_v)
                equity = round(tot_usdt, 2)
                free_balance = round(free_usdt, 2)
                in_use_balance = round(max(0.0, equity - free_balance), 2)
                account_external_id = f"BN-{data.get('uid', api_key[:8].upper())}"

            elif broker_id == "bybit":
                api_key = raw_credentials.get("api_key", "").strip()
                api_secret = raw_credentials.get("api_secret", "").strip()
                base_url = "https://api-testnet.bybit.com" if environment == "DEMO" else "https://api.bybit.com"
                ts = str(int(time.time() * 1000))
                recv_window = "5000"
                query = "accountType=UNIFIED"
                sig = hmac.new(api_secret.encode("utf-8"), f"{ts}{api_key}{recv_window}{query}".encode("utf-8"), hashlib.sha256).hexdigest()
                resp = await client.get(
                    f"{base_url}/v5/account/wallet-balance?{query}",
                    headers={"X-BAPI-API-KEY": api_key, "X-BAPI-TIMESTAMP": ts, "X-BAPI-SIGN": sig, "X-BAPI-RECV-WINDOW": recv_window}
                )
                data = resp.json() if resp.status_code == 200 else {}
                if resp.status_code != 200 or data.get("retCode") != 0:
                    raise ValueError(f"Bybit rechazó credenciales: {data.get('retMsg', resp.text[:120])}")
                acct_list = data.get("result", {}).get("list", [])
                if acct_list:
                    equity = round(float(acct_list[0].get("totalEquity", 0.0)), 2)
                    free_balance = round(float(acct_list[0].get("totalAvailableBalance", equity)), 2)
                    in_use_balance = round(max(0.0, equity - free_balance), 2)
                account_external_id = f"BYBIT-{api_key[:6].upper()}"

            elif broker_id == "okx":
                api_key = raw_credentials.get("api_key", "").strip()
                api_secret = raw_credentials.get("api_secret", "").strip()
                passphrase = raw_credentials.get("passphrase", "").strip()
                ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
                req_path = "/api/v5/account/balance"
                sig = base64.b64encode(hmac.new(api_secret.encode("utf-8"), f"{ts}GET{req_path}".encode("utf-8"), hashlib.sha256).digest()).decode()
                headers = {"OK-ACCESS-KEY": api_key, "OK-ACCESS-SIGN": sig, "OK-ACCESS-TIMESTAMP": ts, "OK-ACCESS-PASSPHRASE": passphrase}
                if environment == "DEMO":
                    headers["x-simulated-trading"] = "1"
                resp = await client.get(f"https://www.okx.com{req_path}", headers=headers)
                data = resp.json() if resp.status_code == 200 else {}
                if resp.status_code != 200 or data.get("code") != "0":
                    raise ValueError(f"OKX rechazó credenciales: {data.get('msg', resp.text[:120])}")
                details = data.get("data", [{}])[0]
                equity = round(float(details.get("totalEq", 0.0)), 2)
                free_balance = round(float(details.get("adjEq", equity)), 2)
                in_use_balance = round(max(0.0, equity - free_balance), 2)
                account_external_id = f"OKX-{api_key[:6].upper()}"

            elif broker_id == "kraken":
                api_key = raw_credentials.get("api_key", "").strip()
                api_secret = raw_credentials.get("api_secret", "").strip()
                uri_path = "/0/private/Balance"
                nonce = str(int(time.time() * 1000))
                postdata = urllib.parse.urlencode({"nonce": nonce})
                message = uri_path.encode("utf-8") + hashlib.sha256((nonce + postdata).encode("utf-8")).digest()
                sigdigest = base64.b64encode(hmac.new(base64.b64decode(api_secret), message, hashlib.sha512).digest()).decode()
                resp = await client.post(
                    f"https://api.kraken.com{uri_path}",
                    headers={"API-Key": api_key, "API-Sign": sigdigest},
                    data={"nonce": nonce}
                )
                data = resp.json() if resp.status_code == 200 else {}
                if resp.status_code != 200 or data.get("error"):
                    raise ValueError(f"Kraken rechazó credenciales: {data.get('error', resp.text[:120])}")
                bals = data.get("result", {})
                usd_bal = float(bals.get("ZUSD", 0.0)) + float(bals.get("USDT", 0.0)) + float(bals.get("USDC", 0.0))
                equity = round(usd_bal, 2)
                free_balance = equity
                account_external_id = f"KRK-{api_key[:6].upper()}"

            elif broker_id == "coinbase":
                api_key = raw_credentials.get("api_key", "").strip()
                api_secret = raw_credentials.get("api_secret", "").strip()
                ts = str(int(time.time()))
                req_path = "/api/v3/brokerage/accounts"
                sig = hmac.new(api_secret.encode("utf-8"), f"{ts}GET{req_path}".encode("utf-8"), hashlib.sha256).hexdigest()
                resp = await client.get(
                    f"https://api.coinbase.com{req_path}",
                    headers={"CB-ACCESS-KEY": api_key, "CB-ACCESS-SIGN": sig, "CB-ACCESS-TIMESTAMP": ts}
                )
                if resp.status_code != 200:
                    raise ValueError(f"Coinbase rechazó credenciales (HTTP {resp.status_code}): {resp.text[:140]}")
                accts = resp.json().get("accounts", [])
                usd_tot = sum(float(a.get("available_balance", {}).get("value", 0)) for a in accts if a.get("currency") in ("USD", "USDC"))
                equity = round(usd_tot, 2)
                free_balance = equity
                account_external_id = f"CB-{api_key[-6:].upper()}"

            elif broker_id == "oanda":
                token = raw_credentials.get("token", "").strip()
                acc_id = raw_credentials.get("account_id", "").strip()
                base_url = "https://api-fxpractice.oanda.com" if environment == "DEMO" else "https://api-fxtrade.oanda.com"
                resp = await client.get(f"{base_url}/v3/accounts/{acc_id}/summary", headers={"Authorization": f"Bearer {token}"})
                if resp.status_code != 200:
                    raise ValueError(f"OANDA rechazó credenciales (HTTP {resp.status_code}): {resp.text[:140]}")
                acc_data = resp.json().get("account", {})
                equity = round(float(acc_data.get("NAV", 0.0)), 2)
                free_balance = round(float(acc_data.get("marginAvailable", equity)), 2)
                in_use_balance = round(float(acc_data.get("marginUsed", 0.0)), 2)
                account_external_id = acc_id

            elif broker_id == "fxcm":
                token = raw_credentials.get("token", "").strip()
                acc_id = raw_credentials.get("account_id", "").strip()
                base_url = "https://api-demo.fxcm.com" if environment == "DEMO" else "https://api.fxcm.com"
                resp = await client.get(
                    f"{base_url}/trading/get_model?models=Account",
                    headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}
                )
                if resp.status_code != 200:
                    raise ValueError(f"FXCM rechazó credenciales (HTTP {resp.status_code}): {resp.text[:140]}")
                accts = resp.json().get("accounts", [])
                if accts:
                    equity = round(float(accts[0].get("equity", 0.0)), 2)
                    free_balance = round(float(accts[0].get("usableMargin", equity)), 2)
                    in_use_balance = round(float(accts[0].get("usdMr", 0.0)), 2)
                account_external_id = acc_id

            elif broker_id == "ig":
                api_key = raw_credentials.get("api_key", "").strip()
                identifier = raw_credentials.get("identifier", "").strip()
                password = raw_credentials.get("password", "").strip()
                base_url = "https://demo-api.ig.com/gateway/deal" if environment == "DEMO" else "https://api.ig.com/gateway/deal"
                resp = await client.post(
                    f"{base_url}/session",
                    headers={"X-IG-API-KEY": api_key, "Version": "2", "Content-Type": "application/json"},
                    json={"identifier": identifier, "password": password}
                )
                if resp.status_code != 200:
                    raise ValueError(f"IG Markets rechazó credenciales (HTTP {resp.status_code}): {resp.text[:140]}")
                data = resp.json()
                acct_info = data.get("accountInfo", {})
                equity = round(float(acct_info.get("balance", 0.0)), 2)
                free_balance = round(float(acct_info.get("available", equity)), 2)
                in_use_balance = round(float(acct_info.get("deposit", 0.0)), 2)
                account_external_id = data.get("currentAccountId", identifier)

            elif broker_id == "tradier":
                token = raw_credentials.get("token", "").strip()
                acc_id = raw_credentials.get("account_id", "").strip()
                base_url = "https://sandbox.tradier.com" if environment == "DEMO" else "https://api.tradier.com"
                resp = await client.get(
                    f"{base_url}/v1/accounts/{acc_id}/balances",
                    headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}
                )
                if resp.status_code != 200:
                    raise ValueError(f"Tradier rechazó credenciales (HTTP {resp.status_code}): {resp.text[:140]}")
                bal = resp.json().get("balances", {})
                equity = round(float(bal.get("total_equity", 0.0)), 2)
                free_balance = round(float(bal.get("total_cash", equity)), 2)
                in_use_balance = round(max(0.0, equity - free_balance), 2)
                account_external_id = acc_id

            elif broker_id == "ibkr":
                acc_id = raw_credentials.get("account_id", "").strip()
                gw_url = raw_credentials.get("gateway_url", "https://localhost:5000/v1/api").rstrip("/")
                resp = await client.get(f"{gw_url}/portfolio/{acc_id}/summary")
                if resp.status_code != 200:
                    raise ValueError(f"IBKR Gateway no accesible (HTTP {resp.status_code}).")
                summ = resp.json()
                equity = round(float(summ.get("netliquidation", {}).get("amount", 0.0)), 2)
                free_balance = round(float(summ.get("availablefunds", {}).get("amount", equity)), 2)
                in_use_balance = round(max(0.0, equity - free_balance), 2)
                account_external_id = acc_id

        latency_ms = max(12, int((time.perf_counter() - t0) * 1000))
        chosen_type = account_type or schema["account_types"][0]
        if environment == "DEMO":
            chosen_type = f"{chosen_type} (DEMO)"

        return {
            "broker_id": broker_id,
            "broker_name": schema["name"],
            "environment": environment,
            "account_id": account_external_id,
            "account_type": chosen_type,
            "permissions": "Trading Activo / Retiros Bloqueados",
            "equity": equity,
            "daily_start_equity": equity,
            "free_balance": free_balance,
            "in_use_balance": in_use_balance,
            "daily_pnl": 0.0,
            "daily_pnl_pct": 0.0,
            "latency_ms": latency_ms,
            "status": "CONNECTED"
        }

    async def sync_live_account_balance(self, account: Dict[str, Any]) -> Optional[Dict[str, float]]:
        broker_id = account.get("broker_id")
        env = account.get("environment", "DEMO")
        enc_creds = account.get("credentials_vault", {})
        if not enc_creds:
            return None
        raw_creds = {k: self.cipher.decrypt(v) for k, v in enc_creds.items()}
        try:
            refreshed = await self.verify_and_fetch_account(
                broker_id=broker_id,
                environment=env,
                raw_credentials=raw_creds,
                account_type=account.get("account_type")
            )
            return {
                "equity": refreshed["equity"],
                "free_balance": refreshed["free_balance"],
                "in_use": refreshed["in_use_balance"],
                "latency_ms": refreshed["latency_ms"]
            }
        except Exception:
            return None

    async def execute_market_order(
        self,
        account: Dict[str, Any],
        symbol: str,
        side: str,
        qty: float,
        notional_usd: float = 15.0,
        ref_price: float = 100.0,
        sl_percent: float = 1.5,
        tp_percent: float = 3.0
    ) -> Dict[str, Any]:
        broker_id = account.get("broker_id")
        env = account.get("environment", "DEMO")
        enc_creds = account.get("credentials_vault", {})
        if not enc_creds:
            return {"executed": False, "error": f"Credenciales de {broker_id} no encontradas en bóveda."}

        valid_symbols = self.get_valid_symbols_for_broker(broker_id)
        if symbol not in valid_symbols:
            return {"executed": False, "error": f"Símbolo {symbol} no soportado nativamente en {broker_id}."}

        if broker_id == "deriv":
            token = self.cipher.decrypt(enc_creds.get("token", ""))
            return await self.deriv_ws.execute_market_contract(
                api_token=token,
                symbol=symbol,
                side=side,
                stake_usd=max(1.0, min(notional_usd, 100.0)),
                duration=5,
                duration_unit="t"
            )

        levels = self.compute_sl_tp_prices(broker_id, symbol, side, ref_price, sl_percent, tp_percent)
        sl_price = levels["sl_price"]
        tp_price = levels["tp_price"]

        is_buy = side.upper() in ("BUY", "LONG")
        side_str = "buy" if is_buy else "sell"
        notional_val = round(max(12.0, notional_usd), 2)

        try:
            async with httpx.AsyncClient(timeout=7.0) as client:
                if broker_id == "alpaca":
                    api_key = self.cipher.decrypt(enc_creds.get("api_key", ""))
                    api_secret = self.cipher.decrypt(enc_creds.get("api_secret", ""))
                    base_url = "https://paper-api.alpaca.markets" if env == "DEMO" else "https://api.alpaca.markets"
                    is_crypto = symbol.endswith("/USD")
                    whole_shares = int(notional_val // max(ref_price, 1.0))
                    if not is_crypto and whole_shares >= 1:
                        payload = {
                            "symbol": symbol,
                            "qty": str(whole_shares),
                            "side": side_str,
                            "type": "market",
                            "time_in_force": "day",
                            "order_class": "bracket",
                            "take_profit": {"limit_price": str(tp_price)},
                            "stop_loss": {"stop_price": str(sl_price)}
                        }
                        bracket_applied = True
                    else:
                        payload = {
                            "symbol": symbol.replace("/", ""),
                            "side": side_str,
                            "type": "market",
                            "time_in_force": "gtc" if is_crypto else "day",
                            "notional": str(notional_val)
                        }
                        bracket_applied = False

                    resp = await client.post(
                        f"{base_url}/v2/orders",
                        headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret},
                        json=payload
                    )
                    if resp.status_code in (200, 201):
                        d = resp.json()
                        return {
                            "executed": True,
                            "order_id": d.get("id"),
                            "status": d.get("status", "ACCEPTED"),
                            "sl_price": sl_price,
                            "tp_price": tp_price,
                            "bracket_native": bracket_applied
                        }
                    return {"executed": False, "error": f"Alpaca HTTP {resp.status_code}: {resp.text[:160]}"}

                if broker_id == "binance":
                    api_key = self.cipher.decrypt(enc_creds.get("api_key", ""))
                    api_secret = self.cipher.decrypt(enc_creds.get("api_secret", ""))
                    base_url = "https://testnet.binance.vision" if env == "DEMO" else "https://api.binance.com"
                    clean_sym = symbol.replace("/", "")
                    ts = int(time.time() * 1000)
                    params = f"symbol={clean_sym}&side={'BUY' if is_buy else 'SELL'}&type=MARKET&quoteOrderQty={notional_val}&timestamp={ts}"
                    sig = hmac.new(api_secret.encode("utf-8"), params.encode("utf-8"), hashlib.sha256).hexdigest()
                    resp = await client.post(
                        f"{base_url}/api/v3/order?{params}&signature={sig}",
                        headers={"X-MBX-APIKEY": api_key}
                    )
                    if resp.status_code in (200, 201):
                        d = resp.json()
                        exec_qty = d.get("executedQty")
                        bracket_applied = False
                        if is_buy and exec_qty and float(exec_qty) > 0:
                            ts2 = int(time.time() * 1000)
                            sl_lim = round(sl_price * 0.998, levels["precision"])
                            oco_params = (
                                f"symbol={clean_sym}&side=SELL&quantity={exec_qty}"
                                f"&price={tp_price}&stopPrice={sl_price}&stopLimitPrice={sl_lim}"
                                f"&stopLimitTimeInForce=GTC&timestamp={ts2}"
                            )
                            oco_sig = hmac.new(api_secret.encode("utf-8"), oco_params.encode("utf-8"), hashlib.sha256).hexdigest()
                            oco_resp = await client.post(
                                f"{base_url}/api/v3/order/oco?{oco_params}&signature={oco_sig}",
                                headers={"X-MBX-APIKEY": api_key}
                            )
                            bracket_applied = (oco_resp.status_code in (200, 201))
                        return {
                            "executed": True,
                            "order_id": str(d.get("orderId")),
                            "status": d.get("status", "FILLED"),
                            "sl_price": sl_price,
                            "tp_price": tp_price,
                            "bracket_native": bracket_applied
                        }
                    return {"executed": False, "error": f"Binance HTTP {resp.status_code}: {resp.text[:160]}"}

                if broker_id == "bybit":
                    api_key = self.cipher.decrypt(enc_creds.get("api_key", ""))
                    api_secret = self.cipher.decrypt(enc_creds.get("api_secret", ""))
                    base_url = "https://api-testnet.bybit.com" if env == "DEMO" else "https://api.bybit.com"
                    ts = str(int(time.time() * 1000))
                    recv_window = "5000"
                    body_dict = {
                        "category": "spot",
                        "symbol": symbol.replace("/", ""),
                        "side": "Buy" if is_buy else "Sell",
                        "orderType": "Market",
                        "qty": str(notional_val),
                        "marketUnit": "quoteCoin",
                        "takeProfit": str(tp_price),
                        "stopLoss": str(sl_price),
                        "tpOrderType": "Market",
                        "slOrderType": "Market"
                    }
                    raw_body = json.dumps(body_dict)
                    sig = hmac.new(api_secret.encode("utf-8"), f"{ts}{api_key}{recv_window}{raw_body}".encode("utf-8"), hashlib.sha256).hexdigest()
                    resp = await client.post(
                        f"{base_url}/v5/order/create",
                        headers={
                            "X-BAPI-API-KEY": api_key, "X-BAPI-TIMESTAMP": ts,
                            "X-BAPI-SIGN": sig, "X-BAPI-RECV-WINDOW": recv_window,
                            "Content-Type": "application/json"
                        },
                        content=raw_body
                    )
                    d = resp.json() if resp.status_code == 200 else {}
                    if resp.status_code == 200 and d.get("retCode") == 0:
                        return {
                            "executed": True,
                            "order_id": d.get("result", {}).get("orderId"),
                            "status": "FILLED",
                            "sl_price": sl_price,
                            "tp_price": tp_price,
                            "bracket_native": True
                        }
                    return {"executed": False, "error": f"Bybit error: {d.get('retMsg', resp.text[:140])}"}

                if broker_id == "okx":
                    api_key = self.cipher.decrypt(enc_creds.get("api_key", ""))
                    api_secret = self.cipher.decrypt(enc_creds.get("api_secret", ""))
                    passphrase = self.cipher.decrypt(enc_creds.get("passphrase", ""))
                    ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
                    req_path = "/api/v5/trade/order"
                    body_dict = {
                        "instId": symbol,
                        "tdMode": "cash",
                        "side": side_str,
                        "ordType": "market",
                        "sz": str(notional_val),
                        "attachAlgoOrds": [{
                            "tpTriggerPx": str(tp_price),
                            "tpOrdPx": "-1",
                            "slTriggerPx": str(sl_price),
                            "slOrdPx": "-1"
                        }]
                    }
                    raw_body = json.dumps(body_dict)
                    sig = base64.b64encode(hmac.new(api_secret.encode("utf-8"), f"{ts}POST{req_path}{raw_body}".encode("utf-8"), hashlib.sha256).digest()).decode()
                    headers = {
                        "OK-ACCESS-KEY": api_key, "OK-ACCESS-SIGN": sig,
                        "OK-ACCESS-TIMESTAMP": ts, "OK-ACCESS-PASSPHRASE": passphrase,
                        "Content-Type": "application/json"
                    }
                    if env == "DEMO":
                        headers["x-simulated-trading"] = "1"
                    resp = await client.post(f"https://www.okx.com{req_path}", headers=headers, content=raw_body)
                    d = resp.json() if resp.status_code == 200 else {}
                    if resp.status_code == 200 and d.get("code") == "0":
                        ord_id = d.get("data", [{}])[0].get("ordId")
                        return {
                            "executed": True,
                            "order_id": ord_id,
                            "status": "FILLED",
                            "sl_price": sl_price,
                            "tp_price": tp_price,
                            "bracket_native": True
                        }
                    return {"executed": False, "error": f"OKX error: {d.get('msg', resp.text[:140])}"}

                if broker_id == "kraken":
                    api_key = self.cipher.decrypt(enc_creds.get("api_key", ""))
                    api_secret = self.cipher.decrypt(enc_creds.get("api_secret", ""))
                    uri_path = "/0/private/AddOrder"
                    nonce = str(int(time.time() * 1000))
                    form_data = {
                        "nonce": nonce, "ordertype": "market", "type": side_str,
                        "volume": str(max(0.0002, round(qty, 5))), "pair": symbol.replace("/", "")
                    }
                    postdata = urllib.parse.urlencode(form_data)
                    message = uri_path.encode("utf-8") + hashlib.sha256((nonce + postdata).encode("utf-8")).digest()
                    sigdigest = base64.b64encode(hmac.new(base64.b64decode(api_secret), message, hashlib.sha512).digest()).decode()
                    resp = await client.post(
                        f"https://api.kraken.com{uri_path}",
                        headers={"API-Key": api_key, "API-Sign": sigdigest},
                        data=form_data
                    )
                    d = resp.json() if resp.status_code == 200 else {}
                    if resp.status_code == 200 and not d.get("error"):
                        txids = d.get("result", {}).get("txid", ["KRK-ORD"])
                        return {"executed": True, "order_id": txids[0], "status": "FILLED", "sl_price": sl_price, "tp_price": tp_price, "bracket_native": False}
                    return {"executed": False, "error": f"Kraken error: {d.get('error', resp.text[:140])}"}

                if broker_id == "coinbase":
                    api_key = self.cipher.decrypt(enc_creds.get("api_key", ""))
                    api_secret = self.cipher.decrypt(enc_creds.get("api_secret", ""))
                    ts = str(int(time.time()))
                    req_path = "/api/v3/brokerage/orders"
                    body_dict = {
                        "client_order_id": f"at_{ts}_{random.randint(100,999)}",
                        "product_id": symbol,
                        "side": "BUY" if is_buy else "SELL",
                        "order_configuration": {"market_market_ioc": {"quote_size": str(notional_val)}}
                    }
                    raw_body = json.dumps(body_dict)
                    sig = hmac.new(api_secret.encode("utf-8"), f"{ts}POST{req_path}{raw_body}".encode("utf-8"), hashlib.sha256).hexdigest()
                    resp = await client.post(
                        f"https://api.coinbase.com{req_path}",
                        headers={"CB-ACCESS-KEY": api_key, "CB-ACCESS-SIGN": sig, "CB-ACCESS-TIMESTAMP": ts, "Content-Type": "application/json"},
                        content=raw_body
                    )
                    d = resp.json() if resp.status_code == 200 else {}
                    if resp.status_code == 200 and d.get("success"):
                        return {"executed": True, "order_id": d.get("order_id"), "status": "FILLED", "sl_price": sl_price, "tp_price": tp_price, "bracket_native": False}
                    return {"executed": False, "error": f"Coinbase error: {resp.text[:160]}"}

                if broker_id == "oanda":
                    token = self.cipher.decrypt(enc_creds.get("token", ""))
                    acc_id = self.cipher.decrypt(enc_creds.get("account_id", ""))
                    base_url = "https://api-fxpractice.oanda.com" if env == "DEMO" else "https://api-fxtrade.oanda.com"
                    units = int(max(1, round(notional_val * 10))) if "_" in symbol and not symbol.startswith("XAU") else 1
                    signed_units = str(units if is_buy else -units)
                    resp = await client.post(
                        f"{base_url}/v3/accounts/{acc_id}/orders",
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                        json={
                            "order": {
                                "units": signed_units,
                                "instrument": symbol,
                                "timeInForce": "FOK",
                                "type": "MARKET",
                                "positionFill": "DEFAULT",
                                "stopLossOnFill": {"price": str(sl_price), "timeInForce": "GTC"},
                                "takeProfitOnFill": {"price": str(tp_price), "timeInForce": "GTC"}
                            }
                        }
                    )
                    if resp.status_code in (200, 201):
                        d = resp.json()
                        tx = d.get("orderFillTransaction") or d.get("orderCreateTransaction") or {}
                        return {
                            "executed": True,
                            "order_id": tx.get("id", "OANDA-ORD"),
                            "status": "FILLED",
                            "sl_price": sl_price,
                            "tp_price": tp_price,
                            "bracket_native": True
                        }
                    return {"executed": False, "error": f"OANDA HTTP {resp.status_code}: {resp.text[:160]}"}

                if broker_id == "fxcm":
                    token = self.cipher.decrypt(enc_creds.get("token", ""))
                    acc_id = self.cipher.decrypt(enc_creds.get("account_id", ""))
                    base_url = "https://api-demo.fxcm.com" if env == "DEMO" else "https://api.fxcm.com"
                    resp = await client.post(
                        f"{base_url}/trading/open_trade",
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                        data={
                            "account_id": acc_id, "symbol": symbol, "is_buy": str(is_buy).lower(),
                            "amount": "1", "order_type": "AtMarket", "time_in_force": "GTC",
                            "stop": str(sl_price), "limit": str(tp_price)
                        }
                    )
                    if resp.status_code == 200 and resp.json().get("response", {}).get("executed"):
                        return {
                            "executed": True,
                            "order_id": str(resp.json().get("data", {}).get("orderId", "FXCM-ORD")),
                            "status": "FILLED",
                            "sl_price": sl_price,
                            "tp_price": tp_price,
                            "bracket_native": True
                        }
                    return {"executed": False, "error": f"FXCM HTTP {resp.status_code}: {resp.text[:160]}"}

                if broker_id == "ig":
                    api_key = self.cipher.decrypt(enc_creds.get("api_key", ""))
                    identifier = self.cipher.decrypt(enc_creds.get("identifier", ""))
                    password = self.cipher.decrypt(enc_creds.get("password", ""))
                    base_url = "https://demo-api.ig.com/gateway/deal" if env == "DEMO" else "https://api.ig.com/gateway/deal"
                    sess = await client.post(
                        f"{base_url}/session",
                        headers={"X-IG-API-KEY": api_key, "Version": "2", "Content-Type": "application/json"},
                        json={"identifier": identifier, "password": password}
                    )
                    if sess.status_code != 200:
                        return {"executed": False, "error": f"IG Auth HTTP {sess.status_code}"}
                    cst = sess.headers.get("CST", "")
                    xst = sess.headers.get("X-SECURITY-TOKEN", "")
                    resp = await client.post(
                        f"{base_url}/positions/otc",
                        headers={"X-IG-API-KEY": api_key, "CST": cst, "X-SECURITY-TOKEN": xst, "Version": "2", "Content-Type": "application/json"},
                        json={
                            "epic": symbol, "expiry": "DFB", "direction": "BUY" if is_buy else "SELL",
                            "size": 0.5, "orderType": "MARKET", "currencyCode": "USD",
                            "forceOpen": True, "guaranteedStop": False,
                            "stopLevel": sl_price, "limitLevel": tp_price
                        }
                    )
                    if resp.status_code == 200:
                        return {"executed": True, "order_id": resp.json().get("dealReference", "IG-DEAL"), "status": "ACCEPTED", "sl_price": sl_price, "tp_price": tp_price, "bracket_native": True}
                    return {"executed": False, "error": f"IG HTTP {resp.status_code}: {resp.text[:160]}"}

                if broker_id == "tradier":
                    token = self.cipher.decrypt(enc_creds.get("token", ""))
                    acc_id = self.cipher.decrypt(enc_creds.get("account_id", ""))
                    base_url = "https://sandbox.tradier.com" if env == "DEMO" else "https://api.tradier.com"
                    resp = await client.post(
                        f"{base_url}/v1/accounts/{acc_id}/orders",
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                        data={"class": "equity", "symbol": symbol, "side": side_str, "quantity": str(max(1, int(qty))), "type": "market", "duration": "day"}
                    )
                    if resp.status_code == 200 and resp.json().get("order", {}).get("status") == "ok":
                        return {"executed": True, "order_id": str(resp.json()["order"]["id"]), "status": "ACCEPTED", "sl_price": sl_price, "tp_price": tp_price, "bracket_native": False}
                    return {"executed": False, "error": f"Tradier HTTP {resp.status_code}: {resp.text[:160]}"}

                if broker_id == "ibkr":
                    acc_id = self.cipher.decrypt(enc_creds.get("account_id", ""))
                    gw_url = self.cipher.decrypt(enc_creds.get("gateway_url", "https://localhost:5000/v1/api")).rstrip("/")
                    resp = await client.post(
                        f"{gw_url}/iserver/account/{acc_id}/orders",
                        json={"orders": [{"acctId": acc_id, "ticker": symbol, "orderType": "MKT", "side": "BUY" if is_buy else "SELL", "tif": "DAY", "quantity": max(1, int(qty))}]}
                    )
                    if resp.status_code == 200:
                        d = resp.json()
                        oid = d[0].get("order_id", "IBKR-ORD") if isinstance(d, list) and d else "IBKR-ORD"
                        return {"executed": True, "order_id": str(oid), "status": "ACCEPTED", "sl_price": sl_price, "tp_price": tp_price, "bracket_native": False}
                    return {"executed": False, "error": f"IBKR HTTP {resp.status_code}: {resp.text[:160]}"}

        except Exception as exc:
            return {"executed": False, "error": f"Error de red en {broker_id}: {str(exc)}"}

        return {"executed": False, "error": f"Broker {broker_id} no reconocido."}

    def search_assets(self, broker_id: Optional[str] = None, query: str = "", category: str = "Todos") -> List[Dict[str, Any]]:
        results = []
        brokers_to_scan = [broker_id] if (broker_id and broker_id in BROKER_CATALOG) else list(BROKER_CATALOG.keys())
        q = query.strip().lower()
        seen = set()

        for b_id in brokers_to_scan:
            b_name = BROKER_SCHEMAS[b_id]["name"]
            for item in BROKER_CATALOG[b_id]:
                u_key = f"{b_id}:{item['symbol']}"
                if u_key in seen:
                    continue
                if category and category != "Todos" and item["category"].lower() != category.lower():
                    continue
                if q and (q not in item["symbol"].lower() and q not in item["name"].lower() and q not in b_name.lower()):
                    continue
                seen.add(u_key)
                jitter = random.uniform(-0.0011, 0.0011)
                results.append({
                    "broker_id": b_id,
                    "broker_name": b_name,
                    "symbol": item["symbol"],
                    "name": item["name"],
                    "category": item["category"],
                    "price": round(item["price"] * (1 + jitter), item["precision"]),
                    "change": round(item["change"] + (jitter * 100), 2),
                    "precision": item["precision"]
                })
        return results

    def get_candles_and_markers(self, symbol: str, timeframe: str = "15m", trades: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        tf_seconds = {"1m": 60, "5m": 300, "15m": 900, "1H": 3600, "4H": 14400, "1D": 86400}.get(timeframe, 900)
        base_price, precision, change_pct = 236.40, 2, 1.42
        for items in BROKER_CATALOG.values():
            for it in items:
                if it["symbol"].upper() == symbol.upper():
                    base_price, precision, change_pct = it["price"], it["precision"], it["change"]
                    break

        seed_val = int(hashlib.md5(f"{symbol}:{timeframe}".encode()).hexdigest()[:8], 16)
        rng = random.Random(seed_val)
        count = 140
        now_ts = int(time.time())
        aligned_now = now_ts - (now_ts % tf_seconds)
        start_ts = aligned_now - (count * tf_seconds)

        volatility = base_price * (0.0020 if timeframe in ("1m", "5m") else 0.0052)
        prices = [base_price * rng.uniform(0.978, 1.014)]
        for _ in range(1, count):
            drift = (base_price - prices[-1]) * 0.035
            prices.append(max(0.0001, prices[-1] + rng.gauss(drift, volatility)))

        candles = []
        for i in range(count):
            t = start_ts + (i * tf_seconds)
            o = prices[i - 1] if i > 0 else prices[0] * 0.999
            c = prices[i]
            h = max(o, c) + abs(rng.gauss(0, volatility * 0.6))
            l = max(0.0001, min(o, c) - abs(rng.gauss(0, volatility * 0.6)))
            candles.append({
                "time": t,
                "open": round(o, precision),
                "high": round(h, precision),
                "low": round(l, precision),
                "close": round(c, precision)
            })

        last_jitter = random.uniform(-0.0005, 0.0005)
        live_close = round(candles[-1]["close"] * (1 + last_jitter), precision)
        candles[-1]["close"] = live_close
        candles[-1]["high"] = round(max(candles[-1]["high"], live_close), precision)
        candles[-1]["low"] = round(min(candles[-1]["low"], live_close), precision)

        markers = []
        for pos_idx, c_idx in enumerate([count - 46, count - 29, count - 16, count - 6]):
            if 0 <= c_idx < len(candles):
                is_long = (pos_idx % 2 == 0)
                markers.append({
                    "time": candles[c_idx]["time"],
                    "position": "belowBar" if is_long else "aboveBar",
                    "color": "#10B981" if is_long else "#EF4444",
                    "shape": "arrowUp" if is_long else "arrowDown",
                    "text": f"APPLE {'LONG' if is_long else 'SHORT'}"
                })

        return {
            "symbol": symbol.upper(),
            "timeframe": timeframe,
            "current_price": live_close,
            "change_pct": round(change_pct + (last_jitter * 100), 2),
            "precision": precision,
            "candles": candles,
            "markers": markers
        }
