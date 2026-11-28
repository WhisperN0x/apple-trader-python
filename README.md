# Apple Trader — Liquid Glass Edition (v3)

Aplicación profesional de trading multi-activo y multi-cuenta con estética **Liquid Glass** oscura, construida con **FastAPI** + **APScheduler** + **Motor (MongoDB)** + **Fernet (AES-256)** + **Scikit-Learn / Pandas / Matplotlib / Gemini** en el backend y **Vanilla JS** modular en el frontend.

## Novedades de la versión v3

- **`matplotlib>=3.8.0` y `pandas>=2.2.0` incluidos en `requirements.txt`:** Resuelve los errores `ModuleNotFoundError` en Render durante el arranque de `uvicorn`.
- **Compatibilidad con `app.main:app` y `backend.main:app`:** Incluye `app/services/chart_vision.py`, `app/agents/smc_ml_agent.py` y `app/main.py` reexportando `app` desde `backend.main`, para que funcione sin importar cuál comando de inicio tenga configurado tu servicio en Render.

## Despliegue en Render

- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn backend.main:app --host 0.0.0.0 --port $PORT` (o `uvicorn app.main:app --host 0.0.0.0 --port $PORT`)
