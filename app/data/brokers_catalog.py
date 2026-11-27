from typing import Any, Dict, List

BROKERS_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "alpaca",
        "name": "Alpaca Markets",
        "category": "Acciones EE. UU., ETFs y Cripto 24/7",
        "portal_url": "https://app.alpaca.markets",
        "website_url": "https://alpaca.markets",
        "description": "API REST moderna con soporte Paper y Live, acciones fraccionables desde $1 USD y criptomonedas operables 24/7.",
        "assets": [
            {"symbol": "VRSN", "name": "VeriSign Inc.", "note": "Infraestructura digital; fraccionable desde $1 USD."},
            {"symbol": "AAPL", "name": "Apple Inc.", "note": "Alta liquidez y estructura técnica limpia; fraccionable desde $1 USD."},
            {"symbol": "NVDA", "name": "NVIDIA Corp.", "note": "Impulsos direccionales claros y alta liquidez."},
            {"symbol": "QQQ", "name": "Invesco QQQ Trust", "note": "ETF del índice Nasdaq 100 con gran profundidad."},
            {"symbol": "BTC/USD", "name": "Bitcoin / USD", "note": "Cripto 24/7 operable incluso fines de semana."},
        ],
    },
    {
        "id": "oanda",
        "name": "OANDA",
        "category": "Forex, Índices y Metales",
        "portal_url": "https://hub.oanda.com",
        "website_url": "https://www.oanda.com",
        "description": "Ejecución por REST API en FX y metales spot con cuentas práctica y real.",
        "assets": [
            {"symbol": "XAU_USD", "name": "Oro Spot / USD", "note": "Reacciona con fuerza a zonas de liquidez y Order Blocks."},
            {"symbol": "EUR_USD", "name": "Euro / Dólar", "note": "Spreads competitivos y estructura intradía clara."},
            {"symbol": "GBP_USD", "name": "Libra Esterlina / Dólar", "note": "Buen rango intradía en sesiones de Londres y Nueva York."},
            {"symbol": "USD_JPY", "name": "Dólar / Yen Japonés", "note": "Tendencias sostenidas y respuesta a niveles institucionales."},
        ],
    },
    {
        "id": "coinbase",
        "name": "Coinbase Advanced",
        "category": "Cripto Spot 24/7",
        "portal_url": "https://www.coinbase.com/advanced-trade",
        "website_url": "https://www.coinbase.com",
        "description": "Mercado cripto spot continuo con alta liquidez en pares principales USD/USDC.",
        "assets": [
            {"symbol": "BTC-USD", "name": "Bitcoin Spot", "note": "Liquidez profunda y volatilidad estructurada 24/7."},
            {"symbol": "ETH-USD", "name": "Ethereum Spot", "note": "Movimientos técnicos claros y buena profundidad."},
            {"symbol": "SOL-USD", "name": "Solana Spot", "note": "Mayor amplitud porcentual en impulsos y retrocesos."},
        ],
    },
    {
        "id": "kraken",
        "name": "Kraken",
        "category": "Cripto Spot 24/7",
        "portal_url": "https://pro.kraken.com",
        "website_url": "https://www.kraken.com",
        "description": "Exchange cripto con API robusta y operación continua 24/7.",
        "assets": [
            {"symbol": "XBT/USD", "name": "Bitcoin / USD", "note": "Par principal con alta liquidez."},
            {"symbol": "ETH/USD", "name": "Ethereum / USD", "note": "Estructura limpia en marcos intradía."},
            {"symbol": "LINK/USD", "name": "Chainlink / USD", "note": "Reacciones técnicas definidas en zonas de oferta/demanda."},
        ],
    },
    {
        "id": "ibkr",
        "name": "Interactive Brokers (IBKR)",
        "category": "Multi-Activo Global",
        "portal_url": "https://portal.interactivebrokers.com",
        "website_url": "https://www.ibkr.com",
        "description": "Acceso institucional multi-mercado a acciones, ETFs y divisas.",
        "assets": [
            {"symbol": "AAPL", "name": "Apple Inc.", "note": "Liquidez institucional en mercado estadounidense."},
            {"symbol": "SPY", "name": "SPDR S&P 500 ETF", "note": "Referencia del S&P 500 con alta liquidez."},
            {"symbol": "EUR.USD", "name": "EUR/USD FX", "note": "Par mayor con estructura técnica clásica."},
        ],
    },
]
