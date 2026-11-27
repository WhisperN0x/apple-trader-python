from datetime import datetime
from zoneinfo import ZoneInfo
from app.agents.smc_agent import SMCStrategyAgent
from app.agents.ml_agent import MachineLearningAgent
from app.agents.gemini_agent import GeminiValidatorAgent
from app.agents.risk_agent import RiskShieldAgent

BOGOTA_TZ = ZoneInfo("America/Bogota")


class MultiAgentOrchestrator:
    """Agente 5: Orquestador de los 5 agentes, ventanas horarias de Bogotá y ciclo autónomo."""

    name = "Agente Orquestador"

    def __init__(self):
        self.smc = SMCStrategyAgent()
        self.ml = MachineLearningAgent()
        self.gemini = GeminiValidatorAgent()
        self.risk = RiskShieldAgent()

    def get_bogota_window(self) -> dict:
        now = datetime.now(BOGOTA_TZ)
        mins = now.hour * 60 + now.minute
        if 8 * 60 + 35 <= mins <= 11 * 60 + 30:
            return {"active": True, "window": "Bloque 1 (8:35 AM - 11:30 AM Bogotá · Apertura Wall Street)"}
        if 14 * 60 <= mins <= 15 * 60 + 50:
            return {"active": True, "window": "Bloque 2 (2:00 PM - 3:50 PM Bogotá · Cierre Wall Street)"}
        if 19 * 60 <= mins <= 23 * 60:
            return {"active": True, "window": "Bloque 3 (7:00 PM - 11:00 PM Bogotá · Cripto 24/7)"}
        return {"active": False, "window": "Fuera de ventana programada (Bot en espera)"}

    def agents_manifest(self) -> list[dict]:
        return [
            {"id": 1, "name": self.smc.name, "role": "Detecta BOS, CHoCH, RSI, ATR y patrones M/N en velas reales."},
            {"id": 2, "name": self.ml.name, "role": "Evalúa probabilidad de acierto (RandomForest) y ajusta tamaño."},
            {"id": 3, "name": self.gemini.name, "role": "Audita señales SMC+ML y asiste en el panel de Brókers."},
            {"id": 4, "name": self.risk.name, "role": "Protege meta $7.00, piso 90% ($6.30), Día Bueno $14.00 y Kill Switch."},
            {"id": 5, "name": self.name, "role": "Orquesta cuentas cifradas en paralelo y ventanas America/Bogota."},
        ]
