BROKERS_CATALOG = [
    {
        "id": "alpaca",
        "name": "Alpaca Markets",
        "category": "Acciones EE.UU. y Cripto 24/7",
        "portal_url": "https://app.alpaca.markets",
        "website_url": "https://alpaca.markets",
        "description": "API directa para acciones fraccionadas desde $1 USD y criptomonedas 24/7. Cuenta Paper o Live desde el celular sin PC ni MT5.",
        "assets": [
            {"symbol": "VRSN", "type": "Acción EE.UU.", "action_rule": "BUY / SELL", "detail": "VeriSign Inc. — fraccionable desde $1 USD."},
            {"symbol": "AAPL", "type": "Acción EE.UU.", "action_rule": "BUY / SELL", "detail": "Apple Inc. — alta liquidez y estructura clara."},
            {"symbol": "NVDA", "type": "Acción EE.UU.", "action_rule": "BUY / SELL", "detail": "NVIDIA Corp. — alta volatilidad direccional."},
            {"symbol": "QQQ", "type": "ETF Nasdaq 100", "action_rule": "BUY / SELL", "detail": "Exposición al índice tecnológico Nasdaq 100."},
            {"symbol": "BTC/USD", "type": "Cripto 24/7", "action_rule": "BUY / SELL", "detail": "Bitcoin vs USD operable todos los días."}
        ]
    },
    {
        "id": "oanda",
        "name": "OANDA",
        "category": "Forex y Oro (XAU/USD)",
        "portal_url": "https://hub.oanda.com",
        "website_url": "https://www.oanda.com",
        "description": "API REST v20 para operar divisas y oro anotando solo tu Bearer Token y Account ID desde el navegador del celular.",
        "assets": [
            {"symbol": "XAU_USD", "type": "Oro Spot", "action_rule": "BUY / SELL", "detail": "Oro vs USD — zonas de liquidez y estructura."},
            {"symbol": "EUR_USD", "type": "Forex Mayor", "action_rule": "BUY / SELL", "detail": "Euro vs Dólar — spreads competitivos."},
            {"symbol": "GBP_USD", "type": "Forex Mayor", "action_rule": "BUY / SELL", "detail": "Libra vs Dólar — buen rango intradía."},
            {"symbol": "USD_JPY", "type": "Forex Mayor", "action_rule": "BUY / SELL", "detail": "Dólar vs Yen — tendencias en sesiones activas."}
        ]
    },
    {
        "id": "coinbase",
        "name": "Coinbase Advanced",
        "category": "Criptomonedas Spot 24/7",
        "portal_url": "https://www.coinbase.com/advanced-trade",
        "website_url": "https://www.coinbase.com",
        "description": "Trading algorítmico spot 24/7 en criptomonedas mediante API Key y Secret desde el celular.",
        "assets": [
            {"symbol": "BTC-USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Bitcoin / USD con alta liquidez."},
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
        "description": "Exchange cripto con API REST para ejecución autónoma 24/7 en pares spot en USD.",
        "assets": [
            {"symbol": "XBT/USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Bitcoin (XBT) / USD en Kraken."},
            {"symbol": "ETH/USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Ethereum / USD en Kraken."},
            {"symbol": "LINK/USD", "type": "Cripto Spot", "action_rule": "BUY / SELL", "detail": "Chainlink / USD."}
        ]
    },
    {
        "id": "ibkr",
        "name": "Interactive Brokers (IBKR)",
        "category": "Multi-Activo (Acciones, ETFs, Futuros, Forex)",
        "portal_url": "https://portal.interactivebrokers.com",
        "website_url": "https://www.ibkr.com",
        "description": "Acceso global a mercados de acciones, ETFs y divisas mediante Client Portal / REST API.",
        "assets": [
            {"symbol": "AAPL", "type": "Acción Global", "action_rule": "BUY / SELL", "detail": "Apple Inc. en mercados globales."},
            {"symbol": "SPY", "type": "ETF S&P 500", "action_rule": "BUY / SELL", "detail": "Índice S&P 500."},
            {"symbol": "EUR.USD", "type": "Forex", "action_rule": "BUY / SELL", "detail": "Par Euro / Dólar vía IBKR."}
        ]
    }
]
