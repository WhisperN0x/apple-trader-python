# Apple Trader v6.6 — Zero-Loss Production Edition (Persistencia Total en MongoDB Atlas + Telegram Webhook + Gemini Multimodal CIO + Meta-ML + Deep RL)

Arquitectura completa en **Python 3.11+ (FastAPI + Uvicorn + APScheduler + Motor MongoDB + Scikit-Learn + NumPy + Pandas + Matplotlib + Google Gemini Multimodal + Fernet AES-256)** diseñada para sobrevivir reinicios, redeploys y *spin-downs* en Render sin perder ni un solo estado operativo:

1. **Persistencia Total en MongoDB Atlas (`app/config/state_store.py`):**
   - Guarda y restaura en cada arranque: Rankings **ELO** por activo, Pico Diario y Piso del **Trailing Profit Lock**, estado persistente de **`auto_trade_enabled` (Kill-Switch)**, pesos de la **Red Neuronal Online + Meta-ML**, pesos del **Deep RL (`Dueling DQN + Actor-Critic`)**, promociones `PAPER -> LIVE`, posiciones abiertas y cooldown anti-duplicados.
2. **Webhook Bidireccional de Telegram + Copiloto Gemini (`app/services/telegram_bot.py`):**
   - Control total desde el chat de Telegram (`/estado`, `/pausar`, `/reanudar`, `/postmortem`, `/elo`, `/ayuda` o cualquier pregunta en lenguaje natural respondida por Gemini con telemetría real).
   - Auto-registro del webhook en Telegram al arrancar si `PUBLIC_BASE_URL` está configurada en Render.
3. **Motor de Reconciliación de Posiciones Abiertas + Anti-Duplicados (`app/brokers/executor.py` y `app/main.py`):**
   - Impide abrir dos posiciones simultáneas idénticas sobre el mismo activo y cuenta, y sincroniza órdenes/posiciones abiertas en Alpaca/OANDA con registro exacto de PnL realizado.
