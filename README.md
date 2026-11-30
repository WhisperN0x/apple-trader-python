# Apple Trader • iPhone 16e & Neural Multi-Asset Engine (v10.0)

Sistema unificado de trading algorítmico multi-activo y multi-cuenta construido en **Python (`FastAPI`, `Uvicorn`, `APScheduler`, `Motor MongoDB`, `Scikit-Learn`, `Fernet AES-256`)** con cliente móvil optimizado específicamente para **iPhone 16e** (pantalla **Super Retina XDR OLED de 6.1" — 393×852 pt**, *Safe Areas*, modo oscuro OLED `#000000`, controles táctiles ≥ 44 pt, Face ID / recuperación `Remy` y arquitectura *Offline-First*), desplegable en un único proceso sobre **Render**.

---

## 1. Fundamentación en Ingeniería de Software (8 Pilares Aplicados)

| Obra de Referencia | Aplicación Concreta en el Código de Apple Trader |
| :--- | :--- |
| **1. Clean Code (2008/2009)** | Nombres reveladores de intención (`is_signal_actionable`, `compute_protection_levels`), funciones pequeñas con un único nivel de abstracción y eliminación de números mágicos mediante `RiskParameters`. |
| **2. The Clean Coder (2011)** | Manejo responsable de fallos y degradación elegante (*Graceful Degradation*): respaldo automático a memoria si `MONGO_URI` falla, motor local si `GEMINI_API_KEY` no está presente y arranque seguro en pausa (`AUTO_START_ON_ACCOUNT_SAVE=false`). |
| **3. Clean Architecture (2017)** | Separación estricta en 4 anillos concéntricos con la **Regla de Dependencia** apuntando hacia el centro (`Domain` → `Application` → `Adapters` → `Infrastructure`), replicada también en el frontend móvil de iPhone 16e (`Data Layer` → `MVI Store` → `Dumb Views`). |
| **4. Clean Agile (2019)** | Entregas incrementales verificables, ciclos cortos de retroalimentación mediante `/health`, historias de usuario encapsuladas en Casos de Uso independientes y despliegue continuo en Render (`render.yaml`). |
| **5. Clean Craftsmanship (2021)** | Pruebas automatizadas deterministas en `tests/test_craftsmanship_architecture.py` usando *Test Doubles* (`StubBrokerGateway`, `StubNeuralEngine`) ejecutables sin red externa. |
| **6. Agile Software Development: PPP** | Aplicación práctica de los 5 principios **SOLID**: SRP en cada Caso de Uso, OCP mediante puertos extensibles, LSP en repositorios/gateways, ISP en interfaces segregadas y DIP en el *Composition Root* (`create_application()`). |
| **7. UML for Java Programmers** | Modelado formal del sistema en esta documentación mediante diagramas estándar UML 2.x (Componentes, Clases con estereotipos `«interface»` y `«frozen dataclass»`, Secuencia y Máquina de Estados). |
| **8. Functional Design: PPP** | Núcleo funcional puro en `app/domain/functional_core.py` y entidades inmutables (`@dataclass(frozen=True)`), más flujo de datos unidireccional (`Object.freeze`) en el `IPhone16eViewModel`. |

---

## 2. Diagramas UML de Arquitectura y Comportamiento

### 2.1. Diagrama de Componentes y Regla de Dependencia (Clean Architecture)

```mermaid
flowchart TB
    subgraph iPhone16e["Cliente Móvil iPhone 16e (393x852pt OLED PWA)"]
        VIEW["Dumb Views (SF Pro / Safe Areas / OLED #000)"]
        VM["IPhone16eViewModel (MVI / MVVM State Machine)"]
        REPO_M["OfflineFirstTradingRepository + Idempotency Keys"]
        VIEW -->|dispatch Intent| VM
        VM -->|estado inmutable| VIEW
        VM --> REPO_M
    end

    subgraph Adapters["Capa de Adaptadores HTTP"]
        BFF["bff_router.py (/api/bff/v1/*)"]
    end

    subgraph Application["Capa de Aplicación (Casos de Uso)"]
        UC1["ExecuteAutonomousTradingCycleUseCase"]
        UC2["GetDashboardOverviewUseCase"]
        UC3["ManageAccountsUseCase"]
        UC4["ControlBotUseCase"]
        UC5["AskRemyCopilotUseCase"]
    end

    subgraph Domain["Capa de Dominio (Núcleo Puro e Inmutable)"]
        MODELS["Entidades & Value Objects (@dataclass frozen)"]
        FUNC["functional_core.py (Funciones Puras sin I/O)"]
        PORTS["Puertos Abstractos «interface»"]
    end

    subgraph Infrastructure["Capa de Infraestructura"]
        MONGO["MongoConnectionManager (Motor / Memory Fallback)"]
        BROKER["MultiBrokerGateway (Alpaca / OANDA / Binance)"]
        ML["HybridNeuralEngine (MLPClassifier + RandomForest)"]
        OUTBOX["TransactionalOutboxDispatcher (Telegram / Discord)"]
        REMY["RemyGeminiAdvisor (Gemini + Local Neural Core)"]
    end

    REPO_M -->|HTTPS + X-Idempotency-Key| BFF
    BFF -->|invoca DTOs| Application
    Application --> MODELS
    Application --> FUNC
    Application --> PORTS
    Infrastructure -->|implementa| PORTS
```

### 2.2. Diagrama de Clases UML (Dominio, Puertos y Casos de Uso)

```mermaid
classDiagram
    direction TB

    class TradingAccount {
        <<frozen dataclass>>
        +String id
        +String name
        +String broker
        +AccountMode mode
        +float balance
        +float equity
        +float daily_pnl
        +bool is_active
        +with_updated_balance(pnl_delta: float) TradingAccount
        +with_active_state(active: bool) TradingAccount
    }

    class NeuralSignal {
        <<frozen dataclass>>
        +String symbol
        +float last_price
        +float rsi
        +String pattern
        +TradeSide side
        +float hybrid_confidence
        +float stop_loss
        +float take_profit
    }

    class AccountRepositoryPort {
        <<interface>>
        +list_accounts() List~TradingAccount~
        +get_account(account_id: String) TradingAccount
        +save_account(account: TradingAccount) TradingAccount
        +delete_account(account_id: String) bool
    }

    class BrokerGatewayPort {
        <<interface>>
        +get_candles(symbol: String, limit: int) List~Candle~
        +refresh_account_snapshot(account: TradingAccount) TradingAccount
        +place_order(...) String
    }

    class NeuralInferencePort {
        <<interface>>
        +analyze_market(symbol: String, candles: List~Candle~, risk: RiskParameters) NeuralSignal
    }

    class ExecuteAutonomousTradingCycleUseCase {
        -AccountRepositoryPort _accounts
        -TradeRepositoryPort _trades
        -BotStateRepositoryPort _state
        -BrokerGatewayPort _broker
        -NeuralInferencePort _neural
        -OutboxNotificationPort _outbox
        +execute() BotState
    }

    class MongoAccountRepository {
        -MongoConnectionManager _conn
        +list_accounts() List~TradingAccount~
        +save_account(account: TradingAccount) TradingAccount
    }

    class HybridNeuralEngine {
        -MLPClassifier _mlp
        -RandomForestClassifier _rf
        +analyze_market(...) NeuralSignal
    }

    MongoAccountRepository ..|> AccountRepositoryPort : implements
    HybridNeuralEngine ..|> NeuralInferencePort : implements
    ExecuteAutonomousTradingCycleUseCase --> AccountRepositoryPort : uses
    ExecuteAutonomousTradingCycleUseCase --> BrokerGatewayPort : uses
    ExecuteAutonomousTradingCycleUseCase --> NeuralInferencePort : uses
    ExecuteAutonomousTradingCycleUseCase ..> TradingAccount : transforms
    ExecuteAutonomousTradingCycleUseCase ..> NeuralSignal : evaluates
```

### 2.3. Diagrama de Secuencia UML (Flujo iPhone 16e + Ciclo Autónomo)

```mermaid
sequenceDiagram
    autonumber
    actor User as Operador (iPhone 16e)
    participant App as IPhone16eViewModel
    participant BFF as bff_router.py
    participant BotUC as ControlBotUseCase
    participant CycleUC as ExecuteAutonomousTradingCycleUseCase
    participant Neural as HybridNeuralEngine
    participant Outbox as TransactionalOutboxDispatcher

    User->>App: Toca "Operar" (Haptic + Intent TOGGLE_BOT)
    App->>BFF: POST /api/bff/v1/bot/toggle (X-Idempotency-Key)
    BFF->>BotUC: set_running(true, "AAPL")
    BotUC->>CycleUC: execute()
    CycleUC->>Neural: analyze_market("AAPL", candles, risk)
    Neural-->>CycleUC: NeuralSignal(BUY, confidence=0.82)
    CycleUC->>Outbox: enqueue_event("TRADE_EXECUTED")
    CycleUC-->>BFF: BotState(is_running=true)
    BFF-->>App: 200 OK
    App-->>User: Renderiza KPIs en pantalla OLED 6.1"
```

### 2.4. Diagrama de Máquina de Estados UML (Ciclo de Vida del Bot)

```mermaid
stateDiagram-v2
    [*] --> PausadoInicial : Arranque seguro (AUTO_START=false)
    PausadoInicial --> Escaneando : Operador pulsa "Operar" en iPhone 16e
    Escaneando --> EvaluandoSenal : Velas obtenidas del BrokerGateway
    EvaluandoSenal --> Escaneando : Señal HOLD o confianza < umbral
    EvaluandoSenal --> EjecutandoOrden : Consenso MLP+RF >= umbral
    EjecutandoOrden --> Escaneando : Orden registrada + Outbox encolado
    Escaneando --> PausadoPorProteccion : Sin cuentas activas o Daily Stop Loss alcanzado
    Escaneando --> PausadoManual : Operador pulsa "Detener"
    PausadoPorProteccion --> Escaneando : Reactivación manual
    PausadoManual --> Escaneando : Reactivación manual
```

---

## 3. Despliegue en Render e Instalación en iPhone 16e

1. Sube este repositorio a GitHub.
2. En Render crea un **Web Service** con:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Configura en **Environment**: `API_SECRET_KEY`, `MASTER_RECOVERY_KEY=Remy`, `MONGO_URI` y `GEMINI_API_KEY`.
4. Abre la URL en **Safari** desde tu **iPhone 16e**, desbloquea con `Remy` o tu `API_SECRET_KEY`, activa **Face ID** en la pestaña **Ajustes** y toca **Compartir (□↑) → Añadir a pantalla de inicio**.
