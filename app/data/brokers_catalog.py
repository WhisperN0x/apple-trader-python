BROKERS_CATALOG = [
    {
        "id": "alpaca",
        "name": "Alpaca Markets",
        "asset_classes": ["Acciones EE. UU.", "ETFs", "Cripto 24/7"],
        "default_symbols": ["BTC/USD", "ETH/USD", "SOL/USD", "AAPL", "NVDA", "SPY"],
        "paper_url": "https://paper-api.alpaca.markets",
        "live_url": "https://api.alpaca.markets",
        "docs_url": "https://app.alpaca.markets/",
        "requires_account_id": False,
        "notes": "Soporta Cripto 24/7 y Acciones EE. UU. con API Key + API Secret."
    },
    {
        "id": "oanda",
        "name": "OANDA v20",
        "asset_classes": ["Forex", "Oro (XAU_USD)", "Indices"],
        "default_symbols": ["EUR_USD", "GBP_USD", "USD_JPY", "XAU_USD", "NAS100_USD"],
        "paper_url": "https://api-fxpractice.oanda.com",
        "live_url": "https://api-fxtrade.oanda.com",
        "docs_url": "https://www.oanda.com/",
        "requires_account_id": True,
        "notes": "Requiere Personal Access Token (API Key) y Account ID v20."
    },
    {
        "id": "coinbase",
        "name": "Coinbase Advanced",
        "asset_classes": ["Cripto 24/7"],
        "default_symbols": ["BTC-USD", "ETH-USD", "SOL-USD"],
        "paper_url": "https://api.coinbase.com",
        "live_url": "https://api.coinbase.com",
        "docs_url": "https://portal.cdp.coinbase.com/",
        "requires_account_id": False,
        "notes": "Ideal para pares spot cripto de alta liquidez."
    },
    {
        "id": "kraken",
        "name": "Kraken Pro",
        "asset_classes": ["Cripto 24/7"],
        "default_symbols": ["XBTUSD", "ETHUSD", "SOLUSD"],
        "paper_url": "https://api.kraken.com",
        "live_url": "https://api.kraken.com",
        "docs_url": "https://www.kraken.com/",
        "requires_account_id": False,
        "notes": "Ejecucion spot y pares mayores 24/7."
    }
]
