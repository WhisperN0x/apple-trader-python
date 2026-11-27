# Apple Trader v3 — Puente PAPER (Demo) -> LIVE (Real) en Python

Sistema autónomo de trading multi-activo y multi-cuenta en **Python 3.11+ (FastAPI + Uvicorn + APScheduler + Motor MongoDB + Scikit-Learn + NumPy + Pandas + Google Gemini + Cifrado Fernet AES-256)** con pipeline completo de aprendizaje **PAPER -> LIVE**.

## Arquitectura del Puente PAPER -> LIVE
1. **Capa de Exploración en `PAPER` (Laboratorio 24/7):**
   - Opera con umbrales amplios (`>= 55%`) + exploración epsilon-Greedy (`PAPER_EXPLORATION_EPSILON=0.20`), pruebas A/B de ratios Riesgo/Beneficio (`1:1.5`, `1:2.0`, `1:2.5`), mapeo de horarios/sesiones y escalado fraccional de lote.
   - Guarda cada experimento en MongoDB (`trades` con `environment="PAPER"` y `learning_source=True`) incluyendo patrón SMC, volatilidad, spread, hora UTC, probabilidad previa, ratio R:B y resultado neto penalizado por slippage/comisiones reales.
2. **Entrenamiento y Validación Estadística (`app/agents/ml_trainer.py`):**
   - Reentrena un ensamble **RandomForestClassifier + MLPClassifier** con `sample_weight` exponencial (*Time Decay* de 10 días) y penalización por *slippage* y comisiones.
   - Calcula *Win Rate*, *Profit Factor*, esperanza matemática, lista blanca de horas rentables y detección de *Concept Drift* en las últimas 15 operaciones `PAPER`.
3. **Filtro de Promoción a `LIVE` (Explotación Conservadora):**
   - La cuenta `LIVE` nunca mezcla su PnL diario (`$5.00 USD` meta / `$15.00 USD` drawdown) con `PAPER` y solo ejecuta señales cuando cumplen:
     - Probabilidad ML reentrenada `>= 78.0%`.
     - Patrón + activo promovidos con *Profit Factor* `> 1.35` y muestras suficientes en `PAPER`, sin *Concept Drift* activo.
