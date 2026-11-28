# Apple Trader v7.0 — Multi-Activo & Multi-Cuenta (Python + FastAPI + MongoDB Atlas)

Sistema cuantitativo y autónomo en Python para operar múltiples activos (Acciones, Cripto, Forex, Índices y Metales) y múltiples cuentas (`DEMO/PAPER` y `REAL/LIVE`) mediante API directa de brókers (Alpaca, OANDA, Coinbase, Kraken) sin depender de MetaTrader 5.

## Características Principales
- **Hidratación Real con MongoDB Atlas (`motor`)**: Recupera automáticamente tus cuentas guardadas (incluyendo consolidación de colecciones previas `broker_accounts` / `accounts`), configuraciones de riesgo, lista de vigilancia (`watchlist`) e historial de operaciones.
- **Cifrado Fernet AES-256**: Todas las credenciales de brókers agregadas desde la PWA se cifran con AES-256 antes de guardarse en MongoDB Atlas.
- **Motor Cuantitativo SMC + ML / Redes Neuronales + Gemini**:
  - Detección de estructura SMC (BOS/CHoCH, Order Blocks, FVG, patrones M/N y ATR) con `Pandas` y `NumPy`.
  - Modelos predictivos con `Scikit-Learn` (`RandomForestClassifier`, `MLPClassifier` neuronal y ensamble secuencial) reentrenables con tu historial en MongoDB Atlas.
  - Auditoría contextual con Gemini antes de ejecutar órdenes.
- **Gestor de Riesgo y Asignación Multi-Cuenta**:
  - Stop Loss obligatorio, cálculo matemático exacto del tamaño de posición por `%` de capital o monto fijo en USD, réplica proporcional multicuenta y cortafuegos de pérdida máxima diaria.
- **PWA Móvil con Seguridad Biométrica y Recuperación**:
  - Bloqueo con `API_SECRET_KEY`, PIN numérico, Face ID / Touch ID (`WebAuthn`) y modo recuperación con clave maestra.

## Despliegue en Render
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
