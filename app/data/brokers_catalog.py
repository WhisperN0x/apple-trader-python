BROKERS_CATALOG = [
    {
        "id": "alpaca",
        "name": "Alpaca Markets",
        "markets": ["Acciones EE. UU.", "ETFs", "Cripto 24/7"],
        "modes": ["PAPER", "LIVE"],
        "auth_fields": ["api_key", "api_secret"],
        "default_symbols": ["AAPL", "NVDA", "SPY", "BTC/USD", "ETH/USD"],
        "guide": "Ingresa a app.alpaca.markets -> Paper Trading o Live -> API Keys -> Generate New Key. Copia el Key ID y Secret Key."
    },
    {
        "id": "oanda",
        "name": "OANDA v20",
        "markets": ["Forex", "Oro (XAU_USD)", "Índices"],
        "modes": ["PAPER", "LIVE"],
        "auth_fields": ["api_key", "account_id"],
        "default_symbols": ["XAU_USD", "EUR_USD", "GBP_USD", "NAS100_USD"],
        "guide": "Entra a tu portal OANDA -> Manage API Access -> Generate Personal Access Token y copia tu Account ID (ej. 101-001-...)."
    },
    {
        "id": "coinbase",
        "name": "Coinbase Advanced",
        "markets": ["Cripto 24/7 Spot & Perps"],
        "modes": ["LIVE"],
        "auth_fields": ["api_key", "api_secret"],
        "default_symbols": ["BTC-USD", "ETH-USD", "SOL-USD"],
        "guide": "En Coinbase Developer Platform (CDP) crea una API Key con permisos de lectura y trading."
    },
    {
        "id": "kraken",
        "name": "Kraken Pro",
        "markets": ["Cripto 24/7"],
        "modes": ["LIVE"],
        "auth_fields": ["api_key", "api_secret"],
        "default_symbols": ["XBTUSD", "ETHUSD", "SOLUSD"],
        "guide": "En Kraken Pro -> Configuración -> API -> Generar clave con permisos de consulta de fondos y órdenes."
    }
]
