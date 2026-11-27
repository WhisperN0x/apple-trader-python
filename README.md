# Apple Trader — Plataforma Autónoma Python (5 Agentes + Gemini AI + Bóveda Fernet AES-256)

## Arquitectura Clara: Servidor vs. Cuentas de Brokers
- **Variables de Entorno en Render (solo infraestructura):** `MONGO_URI`, `API_SECRET_KEY`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (y opcionales `DISCORD_WEBHOOK_URL`, `NOTION_API_KEY`, `NOTION_DATABASE_ID`).
- **Cuentas de Brokers (se agregan desde tu celular en la pestaña Cuentas):** El servidor cifra cada `API Key` y `API Secret` con **Fernet AES-256** y los almacena en **MongoDB Atlas** para operar múltiples cuentas en paralelo.

## Ecosistema Completo Incluido
1. **5 Agentes Autónomos (`app/agents/`):**
   - `smc_agent.py`: Análisis SMC (BOS, CHoCH, RSI, ATR, patrones M/N).
   - `ml_agent.py`: Modelo `RandomForestClassifier` (Scikit-Learn) con reentrenamiento incremental.
   - `gemini_agent.py`: Auditoría de señales SMC+ML y asistente interactivo en el panel de Brókers.
   - `risk_agent.py`: Meta base **$7.00 USD**, piso blindado **90% ($6.30 USD)**, **Modo Día Bueno ($14.00 USD)**, stop diario **-$3.50 USD** y **Kill Switch (`CLOSE_ALL_AND_LOCK`)**.
   - `orchestrator_agent.py`: Orquestador multi-cuenta con las **3 ventanas de Bogotá** (`8:35-11:30`, `14:00-15:50`, `19:00-23:00`) y reporte diario automático a las `23:05 Bogotá`.
2. **Integraciones (`app/services/`):** Telegram, Discord y Notion.
3. **PWA Instalable en iOS/Android (`app/static/`):** `manifest.json`, `sw.js`, estética Apple dark mode, Face ID (WebAuthn) + PIN de 4-6 dígitos + Modo Recuperación activables en `⚙️ Config`.
