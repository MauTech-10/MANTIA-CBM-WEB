MANTIA-CBM: DESPLIEGUE ACADÉMICO EN LA NUBE (Render + Groq)
==========================================================

OBJETIVO
Un solo enlace HTTPS que funcione aunque tu PC esté apagada.
En la nube NO se ejecuta el Ollama local. Se utiliza el modelo remoto
configurado en GROQ_MODEL (por defecto openai/gpt-oss-20b).

PASO 1 - RESPALDO
Haz una copia de D:\MANTIA-CBM-WEB antes de sustituir archivos.

PASO 2 - INSTALAR EL PAQUETE
Descomprime los archivos de este ZIP en D:\MANTIA-CBM-WEB.
Sustituye backend/main.py y backend/response_validator.py; conserva
backend/diagnostics.py y el frontend ORIGINAL (carpeta frontend completa).
La carpeta backend debe contener diagnostics.py, main.py, response_validator.py.

PASO 3 - COMPROBACIÓN LOCAL (OPCIONAL)
cd D:\MANTIA-CBM-WEB\backend
.\.venv\Scripts\python.exe -m py_compile .\main.py .\diagnostics.py .\response_validator.py
Si no hay GROQ_API_KEY, los endpoints siguen usando Ollama local.

PASO 4 - GITHUB
Crea repositorio PRIVADO. Sube Dockerfile, requirements.txt, .gitignore,
.dockerignore, backend/ (sin .venv, modelos ni copias) y frontend/
(sin node_modules, dist ni secretos).
Puedes usar GitHub Desktop para subir el proyecto.
No publiques claves API o archivos .env.

PASO 5 - GROQ
Inicia sesión en https://console.groq.com/keys y crea una API key.
NO compartas la clave por chat, capturas, GitHub ni el frontend.
Conserva la clave para pegarla SOLO en Environment de Render.

PASO 6 - RENDER
Abre https://dashboard.render.com/ , New > Web Service.
Conecta tu repositorio privado de GitHub.
Runtime/Language: Docker. Dockerfile Path: ./Dockerfile
Instance Type: Free para una prueba académica inicial.
En Environment agrega:
    GROQ_API_KEY = [tu clave, como secreto]
    GROQ_MODEL   = openai/gpt-oss-20b
Pulsa Deploy Web Service y aguarda 'Live'.
La URL real será mostrada por Render con el dominio onrender.com.

PASO 7 - VERIFICACIÓN
1. Abre https://<url-real>.onrender.com/api/status.
2. Debe indicar provider GroqCloud, available true (clave configurada).
3. Abre la raíz https://<url-real>.onrender.com/
4. Ejecuta una consulta simple CBM y luego el ejercicio P-F.
5. Prueba en celular con datos móviles; apaga la computadora después.

IMPORTANTE
* En Free, Render suspende el servicio tras 15 minutos sin visitas;
  la primera carga puede tardar alrededor de 1 minuto.
* El proveedor Groq tiene límites gratuitos. Si se exceden, retorna 429.
* El diagnóstico y las pruebas deben ser evaluados con criterio técnico.
* El historial local (si el frontend lo usa) no se guarda en Render.
* El servicio publicado queda accesible para quien conozca el enlace.
* Si la interfaz dice 'Modelo Ollama', esa etiqueta del frontend local
  requiere adaptarse para decir 'Modelo de IA' en el despliegue.
* NO estamos alojando el mismo modelo Qwen2 local: Groq usa otro modelo.
