# Apple Trader v6.7 · Visión Médica & Psiquiátrica (Python FastAPI)

Sistema de trading algorítmico multi-activo y multi-cuenta en Python (`FastAPI`, `Scikit-Learn`, `Motor MongoDB`, `Fernet AES-256`, `Matplotlib`, `Gemini Multimodal`) con:
- **Visión Médica del Mercado (`diagnose_market_physiology` + ECG Clínico PNG):** Evalúa ritmo cardíaco del precio (sinusal, taquicardia, bradicardia, fibrilación/whipsaw), perfusión de volumen, inflamación (sobreextensión vs EMA20/VWAP) y triage clínico de 0 a 100 antes de operar.
- **Guardia Psiquiátrica y Conductual (`evaluate_trader_psychiatric_state`):** Monitorea telemetría de *revenge trading*, escalada impulsiva de tamaño tras pérdidas, hiperactividad operativa y check-in emocional (sueño, ansiedad, fatiga, impulsividad), ajustando automáticamente la dosis (100%, 50% o bloqueo terapéutico).
