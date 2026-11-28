# Apple Trader — Liquid Glass Edition

Aplicación profesional de trading multi-activo y multi-cuenta con estética **Liquid Glass** oscura, construida con **FastAPI** en el backend y **Vanilla JS** modular en el frontend, aplicando patrones de diseño y principios de **Clean Code**.

## Características principales

1. **Registro inicial con Gmail:** Al entrar sin un perfil creado, solicita registrar o vincular tu cuenta de Gmail antes de habilitar el resto de la aplicación.
2. **Seguridad opcional (PIN / Face ID / `Remy`):**
   - Abre con normalidad en el primer acceso sin bloqueos previos.
   - Permite activar **PIN** y **Face ID / Biometría** cuando lo desees.
   - Tras **10 intentos fallidos** de PIN, bloquea el acceso y permite recuperarlo mediante la clave maestra **`Remy`** (configurable en `MASTER_RECOVERY_KEY`).
3. **Cuentas guardadas sin arranque automático:**
   - Al registrar una cuenta aparece en el panel de **Cuentas** como guardada, pero **no inicia operaciones sola** hasta que pulses **Operar**.
4. **Panel de Activos y Panel de Gráficos separados:**
   - **Panel de Activos:** Estado en tiempo real, posición abierta con **Stop Loss** y Take Profit, **Pausar / Reanudar** independiente por activo y **Eliminar activo**.
   - **Panel de Gráficos:** Espacio dedicado exclusivamente a la gráfica generada para el activo seleccionado, con seguimiento en vivo.
5. **Operaciones con NFT de Terror, Títulos Temáticos y Doble Ranking estilo LoL:**
   - Escalera de rangos inspirada en League of Legends (**Hierro / Basura** → **Bronce** → **Plata** → **Oro** → **Platino** → **Esmeralda** → **Diamante** → **Maestro / Gran Maestro** → **Challenger**).
   - Cada operación muestra su información (entrada, precio actual, **Stop Loss**, PnL), su referencia visual e insignia **NFT de Terror** propia, su título de terror con humor/roast, su lugar en el **Ranking de Operaciones** (ordenado según cuánto ganó o perdió) y su impacto en el **Ranking de Usuarios**.
6. **Chat Profesional Multimodal + Notificaciones Ligeras con Gemini y ML:**
   - Notificaciones breves y claras filtradas con **ML** y redactadas con **Gemini**.
   - Chat profesional con soporte para texto, voz (dictado/lectura), imágenes y análisis/replay de gráficos.

## Despliegue en Render

1. Sube los archivos del proyecto a tu repositorio conectado a Render.
2. Configura las variables de entorno tomando `.env.example` como referencia (mantén siempre la misma `FERNET_SECRET_KEY` y `MONGODB_URI` para conservar datos cifrados).
3. Comando de inicio sugerido:
   `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
4. Si ves una versión antigua en el navegador tras desplegar, realiza una recarga forzada (`Ctrl+Shift+R` / `Cmd+Shift+R`) o limpia el caché de la PWA.
