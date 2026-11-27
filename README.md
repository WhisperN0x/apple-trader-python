# Apple Trader v6.4 — Polymathematical Quantitative Engine + Deep RL (DQN & Actor-Critic) + Trailing Profit Lock

Sistema autónomo multi-activo y multi-cuenta en **Python 3.11+ (FastAPI + Uvicorn + APScheduler + Motor MongoDB + Scikit-Learn + NumPy + Pandas + Google Gemini + Fernet AES-256)** desplegable en Render:

1. **Candado Dinámico de Ganancias (`Trailing Profit Lock` — `app/agents/risk_agent.py`):**
   - Elimina el techo fijo que apagaba el bot al tocar `$5.00 USD`: una vez superada la meta base (`DAILY_PROFIT_TARGET_USD`), activa un piso móvil (*Profit Ratchet*) que asegura el `80%` (`PROFIT_LOCK_RETENTION_RATIO`) del pico máximo de ganancia del día. Si es un día extraordinario (ej. `$500` o `$10,000 USD`), deja correr la racha y solo bloquea la sesión si la ganancia retrocede hasta el piso asegurado o si se toca el límite duro de pérdida diaria.
2. **Sizing Porcentual Conectado al Balance Real (`app/brokers/executor.py` + `app/agents/rl_actor_critic.py`):**
   - Consulta el balance real de la cuenta vía API (`GET /v2/account` en Alpaca / `/v3/accounts` en OANDA) y calcula el riesgo base por operación (`RISK_PER_TRADE_PCT`, por defecto `1.0%`), modulado por el agente **Deep RL (`Dueling DQN + Actor-Critic`)** y por los filtros cuantitativos.
3. **Motor Polimatemático Universitario, Aeroespacial y Empresarial (`app/agents/polymathematical_engine.py`):**
   - **U. Distrital (Matemáticas Discretas, Grafos, Autómatas AFD, Cadenas de Markov):** Lógica proposicional CNF, máquina de estados estricta por orden (`IDLE -> VALIDATED -> SENT -> OPEN_RISK -> TRAILING_ACTIVE -> CLOSED`) y matriz de transición de regímenes.
   - **MIT / Harvard / Yale / MIPT:** Filtro de Kalman 1D sin retraso, Divergencia de Kullback-Leibler ($D_{KL}$), Thompson Sampling Bayesiano, varianza EWMA/GARCH y Exponente de Hurst ($H$).
   - **NASA / CNSA (Aeroespacial) y Ciencias Naturales:** Supervisor FDIR de integridad de telemetría/spreads, Observador ADRC de perturbaciones externas, Energía de Activación química ($E_a$) para validar volumen en rupturas BOS y recuperación fisiológica (*Cooldown* tras 2 pérdidas consecutivas).
   - **Arquitecturas Empresariales Globales (Suiza UBS, Dubái, MELI, Nintendo, Groenlandia):** Bóveda de preservación de ganancias, filtro de anomalías de microestructura (MELI), ranking ELO dinámico por activo/patrón (Nintendo), ventanas de liquidez global (Dubái/Londres/NY) y resiliencia *Store-and-Forward* con respaldo en memoria.
