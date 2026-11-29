# Apple Trader Neural Pro v9.0 (Full Autonomous Python Multi-Asset & Multi-Account)

Sistema autónomo completo en **Python (`FastAPI` + `APScheduler` + `Motor` MongoDB + `Fernet` AES-256)** para Render:
- Velas OHLCV reales por bróker (`Binance`, `Coinbase`, `OANDA`, `Alpaca`) y *timeframe* (`5m`, `15m`, `1h`, `4h`).
- Conectores HMAC-SHA256 (`Binance`, `Coinbase Advanced`) y ejecución directa *Bracket* (`Alpaca`, `OANDA`).
- Apertura autónoma con 4 candados + filtro anti-correlación + vigilante de cierre TP/SL y *Break-Even* cada 10s + *Backtest 300 velas* con pre-entrenamiento neuronal.
