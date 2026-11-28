BROKERS_CATALOG = [
    {
        "id": "alpaca",
        "name": "Alpaca Markets",
        "tag": "Acciones & Cripto",
        "markets": ["Acciones EE. UU.", "ETFs", "Cripto 24/7"],
        "modes": ["PAPER", "LIVE"],
        "default_symbols": ["AAPL", "NVDA", "SPY", "BTC/USD", "ETH/USD"],
        "guide": "Entra a app.alpaca.markets -> Paper Trading o Live -> API Keys -> Generate New Key. Copia Key ID y Secret Key."
    },
    {
        "id": "oanda",
        "name": "OANDA v20",
        "tag": "Forex & Oro",
        "markets": ["Forex", "Oro (XAU_USD)", "Índices"],
        "modes": ["PAPER", "LIVE"],
        "default_symbols": ["XAU_USD", "EUR_USD", "GBP_USD", "NAS100_USD"],
        "guide": "Entra a tu portal OANDA -> Manage API Access -> Generate Personal Access Token y copia tu Account ID."
    },
    {
        "id": "coinbase",
        "name": "Coinbase Advanced",
        "tag": "Cripto 24/7",
        "markets": ["Cripto 24/7 Spot & Perps"],
        "modes": ["LIVE"],
        "default_symbols": ["BTC-USD", "ETH-USD", "SOL-USD"],
        "guide": "En Coinbase Developer Platform (CDP) genera una API Key con permisos de lectura y trading."
    },
    {
        "id": "kraken",
        "name": "Kraken Pro",
        "tag": "Cripto Pro",
        "markets": ["Cripto 24/7"],
        "modes": ["LIVE"],
        "default_symbols": ["XBTUSD", "ETHUSD", "SOLUSD"],
        "guide": "En Kraken Pro -> Configuración -> API -> Generar clave con permisos de consulta y órdenes."
    }
]
