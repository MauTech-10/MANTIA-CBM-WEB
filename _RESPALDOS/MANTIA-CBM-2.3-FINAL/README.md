# MANTIA-CBM Web

Plataforma local de mantenimiento basado en condición. Incluye Inicio, Asistente CBM, Especialidades e Historial. React envía las peticiones de estado y conversación a FastAPI mediante el proxy de Vite. FastAPI utiliza el modelo local `mantia-cbm` en Ollama.

## Servicios e historial

- `GET /api/status` devuelve el modelo configurado y su disponibilidad en Ollama.
- `POST /api/chat` recibe `messages` con el historial ordenado, incluida la nueva pregunta, y devuelve `message` con el rol y el contenido de la respuesta. Las consultas se envían a Ollama sin streaming.
- El navegador guarda las conversaciones en el almacenamiento de sesión de la pestaña. «Nueva conversación» inicia otro hilo. El historial permite volver a los hilos de esa sesión.
- Para consultar el contrato interactivo, abre [Swagger de FastAPI](http://127.0.0.1:8000/docs) con el backend en ejecución.

## Backend (PowerShell)

Desde D:\MANTIA-CBM-WEB:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

## Frontend (segunda terminal)

Esta máquina utiliza Node y npm portátiles en .tools, instalados mediante nodejs-wheel. En otro equipo con Node 22.12 o superior y npm disponibles, omitir la línea que ajusta Path. Desde D:\MANTIA-CBM-WEB:

```powershell
$env:Path = "D:\MANTIA-CBM-WEB\.tools\Scripts;" + $env:Path
cd frontend
npm ci
npm run dev
```

Abrir http://127.0.0.1:5173. Para compilar, ejecutar `npm run build`. El proxy está configurado para desarrollo.

## Referencia del original

La app Streamlit consulta GET /api/tags con timeout de 2 s y envía POST http://localhost:11434/api/chat con timeout de 240 s. El JSON contiene model (mantia-cbm), messages (historial completo con role y content) y stream (false). Lee message.content de la respuesta. La sesión guarda preguntas y respuestas en orden, incluida una respuesta textual ante error de conexión, timeout, error HTTP o respuesta ilegible. Nueva conversación vacía messages y pending_prompt. Las preguntas sugeridas y escritas comparten el flujo de envío.

El prompt de sistema reside en el modelo. El apartado SYSTEM de references/Modelfile conserva el texto completo. El archivo es una exportación de Ollama y FROM apunta al blob local. La configuración visual original está en references/streamlit-config.toml.

Los modelos locales mantia-cbm:latest y qwen2.5:3b comparten el mismo blob de pesos según Ollama. El Modelfile conserva num_ctx 8192 y temperature 0.3.
