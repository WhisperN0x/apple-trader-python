BROKERS_CATALOG = [
    {
        "id": "alpaca",
        "name": "Alpaca Markets",
        "asset_classes": ["Acciones US", "ETFs", "Cripto"],
        "default_symbols": ["AAPL", "NVDA", "VRSN", "QQQ", "BTC/USD"],
        "supports_paper": True,
        "supports_live": True,
        "url": "https://app.alpaca.markets",
        "notes": "API REST nativa en Python para acciones fraccionadas y cripto 24/7."
    },
    {
        "id": "oanda",
        "name": "OANDA v20",
        "asset_classes": ["Forex", "Índices", "Metales"],
        "default_symbols": ["XAU_USD", "EUR_USD", "GBP_USD", "USD_JPY", "NAS100_USD"],
        "supports_paper": True,
        "supports_live": True,
        "url": "https://www.oanda.com",
        "notes": "Ejecución institucional v20 para divisas, oro e índices sin MT5."
    },
    {
        "id": "coinbase",
        "name": "Coinbase Advanced",
        "asset_classes": ["Cripto Spot"],
        "default_symbols": ["BTC-USD", "ETH-USD", "SOL-USD"],
        "supports_paper": True,
        "supports_live": True,
        "url": "https://www.coinbase.com/advanced-trade",
        "notes": "Liquidez institucional 24/7 para criptoactivos principales."
    },
    {
        "id": "kraken",
        "name": "Kraken Pro",
        "asset_classes": ["Cripto Spot", "Futuros"],
        "default_symbols": ["XBTUSD", "ETHUSD", "SOLUSD"],
        "supports_paper": True,
        "supports_live": True,
        "url": "https://pro.kraken.com",
        "notes": "Bajas comisiones maker/taker y libros profundos."
    },
    {
        "id": "ibkr",
        "name": "Interactive Brokers",
        "asset_classes": ["Acciones", "Opciones", "Futuros", "Forex"],
        "default_symbols": ["AAPL", "NVDA", "SPY", "EUR.USD"],
        "supports_paper": True,
        "supports_live": True,
        "url": "https://www.interactivebrokers.com",
        "notes": "Acceso global multi-mercado mediante Client Portal Web API."
    }
]
