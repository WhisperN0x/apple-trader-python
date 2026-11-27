# Apple Trader v4 — Multi-Asset Autonomous AI Bot (Break-Even/Trailing + Microfractalidad 1H/5m + Auto-Backtest Nocturno + Telegram Interactivo + Macro Shield + Apple Stocks PWA)

Sistema autónomo institucional en **Python 3.11 + FastAPI + Motor MongoDB + Scikit-Learn (MLP + RandomForest + HistGradientBoosting) + Google Gemini**.

## Nuevas Capacidades Integradas en v4
1. **Break-Even y Trailing Stop Automático (`app/agents/orchestrator_agent.py`):**
   - Al alcanzar `+0.9x ATR` de beneficio flotante, mueve el Stop Loss al precio de entrada (**Break-Even**).
   - Al superar `+1.2x ATR`, activa **Trailing Stop dinámico** a `0.7x ATR` del precio actual para asegurar ganancias crecientes.
2. **Microfractalidad Multi-Temporal 1H + 5m (`app/agents/smc_agent.py`):**
   - Evalúa primero la dirección institucional macro en velas de **1 hora (`1Hour`)** y solo valida entradas en **5 minutos (`5Min`)** alineadas con esa estructura (`BOS`, `CHoCH`, `Order Block`, `Patrones M/N`).
3. **Auto-Backtest Nocturno + Auto-Pausa de Activos Débiles (`app/agents/backtest_agent.py`, `app/agents/ml_agent.py`):**
   - Cada noche a las **23:30 COT** descarga velas nuevas y reentrena la Red Neuronal MLP + RandomForest + HistGradientBoosting.
   - Si un activo cae por debajo del 40% de acierto en sus últimas 15 operaciones, se pausa automáticamente.
4. **Escudo Anti-Noticias Macro (`app/services/macro_calendar.py`):**
   - Consulta el calendario económico cada 6 horas y pausa aperturas ±15 min alrededor de eventos USD de alto impacto (FOMC, CPI, NFP, PIB).
5. **Bot de Telegram Interactivo (`app/services/telegram_bot.py`):**
   - Comandos directos desde el chat: `/estado`, `/backtest`, `/ciclo`, `/noticias`, `/pausar`, `/reanudar`, `/ayuda`.
6. **Gráficas estilo Apple Stocks + Anillo de Ahorro Acumulado (`app/static/index.html`):**
   - Gráfico SVG interactivo por activo con precio en vivo, Entry, Take Profit y Stop Loss/Trailing, más anillo de ahorro acumulado hacia tu meta.
