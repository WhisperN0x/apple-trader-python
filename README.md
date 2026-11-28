# Apple Trader — PWA Multi-Activo & Multi-Cuenta (Python + FastAPI)

Estructura unificada y lista para desplegar en Render:
- `app/main.py`: Backend FastAPI, APScheduler (ciclo cada 20s), endpoints REST y servicio de archivos estáticos PWA desde `app/static/`.
- `app/static/`: `index.html`, `manifest.json`, `sw.js`, `icon-192.png`, `icon-512.png`.
- `app/agents/`: Los 5 agentes autónomos (`smc_agent.py`, `ml_agent.py`, `gemini_agent.py`, `risk_agent.py`, `orchestrator_agent.py`).
- `app/brokers/`: Conectores REST sin MT5 (`executor.py` para Alpaca Markets, OANDA v20, Coinbase y Kraken).
- `app/core/`: Cifrado Fernet AES-256 (`security.py`) y MongoDB Atlas asíncrono (`database.py`).
