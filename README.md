# Apple Trader — Liquid Glass Edition (v2)

Aplicación profesional de trading multi-activo y multi-cuenta con estética **Liquid Glass** oscura, construida con **FastAPI** + **APScheduler** + **Motor (MongoDB)** + **Fernet (AES-256)** + **Scikit-Learn / Pandas / Gemini** en el backend y **Vanilla JS** modular en el frontend.

## Novedades de la versión v2

- **Dependencias completas en `requirements.txt`:** Incluye `pandas>=2.2.0` junto con `fastapi`, `uvicorn[standard]`, `pydantic`, `python-dotenv`, `cryptography`, `apscheduler`, `httpx`, `scikit-learn`, `numpy` y `motor`.
- **Sincronización en segundo plano con APScheduler:** Refresca precios, evaluaciones ML y posiciones en segundo plano respetando la pausa individual por activo.
- **Persistencia en MongoDB con fallback local:** Conecta con MongoDB (`motor` / `MONGODB_URI`) cuando está configurada y mantiene respaldo persistente local si no hay URI activa.
- **Flujo completo de usuario y trading:**
  1. Registro inicial obligatorio con **Gmail** cuando no existe perfil.
  2. Seguridad opcional con **PIN** y **Face ID**, bloqueo tras **10 intentos fallidos** y recuperación con clave maestra **`Remy`**.
  3. **Cuentas** guardadas sin arrancar automáticamente hasta pulsar **Operar**.
  4. **Panel de Activos** (estado en vivo, posición con **Stop Loss**, **Operar**, **Pausar** por activo y **Eliminar activo**) y **Panel de Gráficos** separado.
  5. **Escalera de rangos LoL** (**Hierro / Basura** → **Challenger**), **NFT de Terror**, títulos de terror con humor/roast, **Ranking de Operaciones** por ganancia/pérdida y **Ranking de Usuarios**.
  6. **Chat profesional multimodal** (texto, voz, imágenes/gráficos) + **notificaciones ligeras** con **Gemini + ML**.

## Despliegue en Render

- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
