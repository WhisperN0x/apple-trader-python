SERVER_ENV_NOTICE = {
    "title": "Cómo funciona tu bóveda de brokers (Sin variables en Render)",
    "message": (
        "Tus cuentas de brokers NO van en las variables de entorno de Render. "
        "Las variables de entorno en Render son únicamente para la infraestructura del servidor "
        "(MONGO_URI, API_SECRET_KEY, GEMINI_API_KEY, TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID). "
        "Las credenciales que sacas en Alpaca, OANDA, Coinbase o Kraken son para agregar tus cuentas "
        "directamente desde tu celular dentro de la pestaña Cuentas de la app, donde el servidor las cifra "
        "con Fernet AES-256 y las guarda en MongoDB Atlas para operar varias cuentas en paralelo."
    ),
    "render_infra_vars": [
        "MONGO_URI",
        "API_SECRET_KEY",
        "GEMINI_API_KEY",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
    ],
}

BROKERS_CATALOG = [
    {
        "id": "alpaca",
        "name": "Alpaca Markets",
        "category": "Acciones EE.UU. y Cripto 24/7",
        "portal_url": "https://app.alpaca.markets",
        "website_url": "https://alpaca.markets",
        "api_steps": "Inicia sesión en app.alpaca.markets → elige Paper Trading o Live → módulo API Keys → Generate New Key → copia API Key y API Secret Key y pégalos en la pestaña Cuentas.",
        "description": "API directa para acciones fraccionadas desde $1 USD y criptomonedas 24/7. Cuenta Paper o Live desde el celular sin PC ni MT5.",
        "assets": [
            {"symbol": "VRSN", "type": "Acción EE.UU.", "action_rule": "BUY / SELL", "detail": "VeriSign Inc. — fraccionable desde $1 USD."},
            {"symbol": "AAPL", "type": "Acción EE.UU.", "action_rule": "BUY / SELL", "detail": "Apple Inc. — alta liquidez y estructura clara."},
            {"symbol": "NVDA", "type": "Acción EE.UU.", "action_rule": "BUY / SELL", "detail": "NVIDIA Corp. — alta volatilidad direccional."},
            {"symbol": "QQQ", "type": "ETF Nasdaq 100", "action_rule": "BUY / SELL", "detail": "Exposición al índice tecnológico Nasdaq 100."},
            {"symbol": "BTC/USD", "type": "Cripto 24/7", "action_rule": "BUY / SELL", "detail": "Bitcoin vs USD operable 24/7."}
        ]
    },
    {
        "id": "oanda",
        "name": "OANDA",
        "category": "Forex y Oro (XAU/USD)",
        "portal_url": "https://hub.oanda.com",
        "website_url": "https://www.oanda.com",
        "api_steps": "Entra a hub.oanda.com → My Account → My Services → Manage API Access → Generate → copia tu Personal Access Token (en API Key) y tu Account ID (XXX-XXX-XXXXXXX-XXX) en la pestaña Cuentas.",
        "description": "API REST v20 para operar divisas y oro anotando tu Personal Access Token y Account ID desde el celular.",
        "assets": [
            {"symbol": "XAU_USD", "type": "Oro Spot", "action_rule": "BUY / SELL", "detail": "Oro vs USD — zonas de liquidez y estructura SMC."},
            {"symbol": "EUR_USD", "type": "Forex Mayor", "action_rule": "BUY / SELL", "detail": "Euro vs Dólar — spreads competitivos."},
            {"symbol": "GBP_USD", "type": "Forex Mayor", "action_rule": "BUY / SELL", "detail": "Libra vs Dólar — rango intradía."},
            {"symbol": "USD_JPY", "type": "Forex Mayor", "action_rule": "BUY / SELL", "detail": "Dólar vs Yen — sesiones activas."}
        ]
    },
    {
        "id": "coinbase",
        "name": "Coinbase Advanced",
        "category": "Criptomonedas Spot 24/7",
        "portal_url": "https://www.coinbase.com/developer-platform/products/advanced-trade-api",
        "website_url": "https://www.coinbase.com",
        "api_steps": "Abre Coinbase Developer Platform → menú API → + New API Key → activa permiso Trade → copia API Key y API Secret en la pestaña Cuentas.",
        "description": "Trading algorítmico spot 24/7 en criptomonedas mediante API Key y Secret desde el celular.",
        "assets": [
            {"symbol": "BTC-USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Bitcoin / USD."},
            {"symbol": "ETH-USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Ethereum / USD."},
            {"symbol": "SOL-USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Solana / USD."}
        ]
    },
    {
        "id": "kraken",
        "name": "Kraken",
        "category": "Criptomonedas Spot 24/7",
        "portal_url": "https://pro.kraken.com",
        "website_url": "https://www.kraken.com",
        "api_steps": "Entra a pro.kraken.com → Perfil → Settings/Security → pestaña API → Create API key (permisos Query Funds y Modify Orders) → copia API Key y Private Key en la pestaña Cuentas.",
        "description": "Exchange cripto con API REST para ejecución autónoma 24/7 en pares spot en USD.",
        "assets": [
            {"symbol": "XBT/USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Bitcoin (XBT) / USD."},
            {"symbol": "ETH/USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Ethereum / USD."},
            {"symbol": "LINK/USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Chainlink / USD."}
        ]
    },
    {
        "id": "ibkr",
        "name": "Interactive Brokers (IBKR)",
        "category": "Multi-Activo",
        "portal_url": "https://portal.interactivebrokers.com",
        "website_url": "https://www.ibkr.com",
        "api_steps": "Para cuenta IBKR Pro con Client Portal Gateway activo: anota tu Account ID y token de sesión en la pestaña Cuentas.",
        "description": "Acceso global a acciones, ETFs y divisas mediante Client Portal / REST API.",
        "assets": [
            {"symbol": "AAPL", "type": "Acción Global", "action_rule": "BUY / SELL", "detail": "Apple Inc."},
            {"symbol": "SPY", "type": "ETF S&P 500", "action_rule": "BUY / SELL", "detail": "Índice S&P 500."},
            {"symbol": "EUR.USD", "type": "Forex", "action_rule": "BUY / SELL", "detail": "Par Euro / Dólar."}
        ]
    }
]
