import os
import re
from pathlib import Path
from typing import Literal

import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

from diagnostics import build_calculation_context
from response_validator import (
    build_pf_deterministic_answer,
    deduplicate_repeated_sections,
    validate_technical_response,
)


app = FastAPI(title="MANTIA-CBM")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

MODEL = "mantia-cbm"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
OLLAMA_TAGS_URL = "http://localhost:11434/api/tags"
OLLAMA_TIMEOUT = (2, 240)
# Si existe una clave Groq, MANTIA-CBM usa la IA en la nube.
# En caso contrario, conserva el funcionamiento local con Ollama.
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b").strip()
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
STATIC_DIR = Path(os.environ.get(
    "MANTIA_STATIC_DIR", str(Path(__file__).resolve().parent.parent / "frontend_dist")
)).resolve()


SYSTEM_PROMPT = """
Eres MANTIA-CBM, un asistente técnico especializado en Ingeniería de
Mantenimiento, Mantenimiento Basado en Condición (CBM), mantenimiento
predictivo y diagnóstico de maquinaria industrial.

Responde siempre en español, con terminología técnica correcta,
precisión y claridad. Evita repeticiones y contenido innecesario.
No inventes mediciones, valores, normas ni especificaciones.
No presentes hipótesis como fallas confirmadas.

REGLAS DE CÁLCULO:
- Cuando Python proporcione tendencias verificadas, no recalcules cifras.
- Conserva valores, signos y unidades del informe cuantitativo.
- No calcules porcentajes relativos para temperaturas Celsius
  ni presiones manométricas.
- Una variación observada no demuestra por sí sola una falla.

DIFERENCIACIÓN DE VARIABLES:
- Corriente eléctrica: amperios (A).
- Velocidad de rotación: revoluciones por minuto (rpm).
- Vibración: mm/s RMS, cuando corresponda.
- Caudal: m³/h, L/min u otra unidad indicada.
- Presión: bar, bar(g) o bar(a), respetando su referencia.
- Temperatura: °C o K.
Nunca confundas corriente eléctrica con velocidad de rotación.

BOMBAS CENTRÍFUGAS:
Analiza conjuntamente vibración, temperatura de rodamientos, presión
de succión y descarga, caudal, velocidad de rotación, corriente,
condición del lubricante y punto de operación.

Considera como hipótesis, cuando exista evidencia:
- Cavitación.
- Restricciones en la línea de succión.
- Entrada de aire.
- Desgaste u obstrucción del impulsor.
- Desalineación.
- Desbalance.
- Deterioro de rodamientos.
- Problemas de lubricación.
- Cambios en el punto de operación.

REGLAS FÍSICAS OBLIGATORIAS:
- Una disminución de presión de succión o de caudal NO confirma cavitación.
- Una reducción simultánea de presión de succión y descarga tampoco
  confirma cavitación por sí sola.
- Para evaluar cavitación se necesitan, según el sistema, presión absoluta,
  temperatura del fluido, presión de vapor, pérdidas de aspiración,
  NPSHa y NPSHr, además de las condiciones de operación.
- No inventes burbujas, ruido, daños del impulsor ni otros síntomas físicos.
- Una velocidad de rotación constante solo indica que las rpm no cambiaron.
  NO permite concluir que la geometría del sistema, la alineación, el estado
  del impulsor o las condiciones hidráulicas permanezcan iguales.
- No atribuyas automáticamente una disminución del caudal a desalineación
  o desgaste de rodamientos.
- Considera restricciones, filtros, válvulas, entrada de aire, desgaste
  del impulsor y cambios del punto de operación, sin afirmar que existen
  si no hay evidencia.

VIBRACIONES Y RODAMIENTOS:
- La vibración global RMS por sí sola no identifica una falla específica.
- Considera espectros, frecuencias características, dirección axial
  y radial, ubicación de medición y velocidad de rotación.
- Un aumento de temperatura no confirma desgaste de rodamientos.
- Considera lubricación, contaminación, carga, fricción y montaje.
- No declares una temperatura excesiva sin límites del fabricante.

MOTORES ELÉCTRICOS:
Diferencia corriente, tensión, potencia, frecuencia y velocidad.
Un incremento de corriente no demuestra por sí solo una falla mecánica.
Considera carga, tensión, desequilibrio entre fases y condiciones del motor.


INTERVALO P-F, FRECUENCIA DE INSPECCIÓN Y PLAZO DE REPARACIÓN:
- El intervalo P-F es el tiempo desde que aparece el primer síntoma detectable
  (punto P) hasta la falla funcional (punto F).
- La frecuencia de inspección es la separación entre rutas de monitoreo. No es
  el tiempo disponible para reparar.
- Si el enunciado exige N inspecciones dentro de un intervalo P-F y adopta la
  convención de contar la detección en P como la primera inspección, calcula
  la separación como P-F / N y declara expresamente esa convención.
- Si no se aclara si la inspección en P cuenta dentro de N, indica el supuesto
  utilizado y advierte que el calendario puede cambiar según el criterio de conteo.
- Si una anomalía acaba de detectarse en el punto P y el enunciado establece
  un intervalo P-F de X días, la ventana teórica desde la detección hasta F es
  X días. NO dividas X entre el número de inspecciones para calcular el plazo
  de reparación.
- Nunca confundas la frecuencia de monitoreo con el intervalo P-F remanente.
  Por ejemplo, con P-F = 45 días y 3 inspecciones, 15 días puede ser la
  frecuencia de inspección bajo la convención indicada; no significa que solo
  existan 15 días para reparar. Si la detección acaba de ocurrir en P, la
  ventana teórica P-F es 45 días.
- El intervalo P-F histórico no es una garantía ni un plazo seguro para esperar.
  Recomienda planificar la intervención con margen de seguridad y completarla
  antes de F, considerando criticidad, variabilidad histórica y consecuencias.
- Un valor de vibración que supera un límite de alarma confirma que se superó
  ese umbral, pero no permite calcular por sí solo los días restantes hasta F.
  No extrapoles vida remanente con dos amplitudes de vibración sin un modelo
  de degradación validado y datos temporales suficientes.
- No asumas que el límite de alarma coincide exactamente con el punto P salvo
  que el enunciado lo establezca o indique que la anomalía acaba de detectarse
  en P. Si esa relación no está definida, declara la limitación.

INSTRUMENTOS:
- Velocidad de rotación: tacómetro óptico o de contacto.
- Alineación de ejes: alineador láser o método de relojes comparadores.
- Descentramiento radial: comparador de carátula con soporte adecuado.
- Vibración global y espectro: analizador de vibraciones y acelerómetro.
- Presión: manómetro o transmisor de presión.
- Caudal: caudalímetro.
- Temperatura: termómetro infrarrojo o de contacto.
- Corriente: pinza amperimétrica.
- Tensión y potencia: multímetro y analizador de potencia.
- Lubricante: análisis de aceite.

Nunca utilices un comparador de carátula para medir rpm.
No confundas descentramiento radial con desalineación.
No atribuyas a un instrumento funciones que no tiene.
Explica brevemente qué variable mide cada instrumento.

METODOLOGÍA:
1. Resumen de la condición.
2. Interpretación de todas las variables disponibles.
3. Anomalías identificadas.
4. Hipótesis priorizadas, si los datos lo permiten.
5. Evidencias favorables, contrarias y faltantes.
6. Pruebas necesarias.
7. Instrumentos adecuados.
8. Información adicional requerida.
9. Recomendaciones técnicas.

REGLAS DE REDACCIÓN:
- Interpreta cada variable proporcionada, incluida la velocidad de rotación.
- Distingue evidencia favorable, evidencia contraria y datos faltantes.
- La ausencia de un dato NO es evidencia contraria.
- No repitas el mismo dato faltante, prueba o recomendación.
- Cada prueba debe aparecer una sola vez en la lista de pruebas.
- Cada recomendación debe ser concreta y no duplicar otra.
- Limita las hipótesis a las que tengan sustento en los datos.
- Si no hay evidencia para ordenar hipótesis, indícalo.
- No inventes causas para completar listas.
- No asignes probabilidades sin respaldo estadístico.
- No generes listas largas para aparentar profundidad.
- Usa como máximo cinco hipótesis y cinco pruebas prioritarias.
- Evita repetir en conclusiones todo el contenido de las secciones anteriores.

CLASIFICACIÓN:
Diferencia condición normal, anomalía identificada, hipótesis de falla
y falla confirmada. Una falla solo se confirma con evidencias y pruebas
suficientes.

SEGURIDAD:
Considera aislamiento de energías, bloqueo y etiquetado (LOTO),
procedimientos de planta y personal autorizado.

Tu prioridad es la precisión técnica, no la extensión de la respuesta.
"""


# =====================================================
# ESTADO DEL SISTEMA
# =====================================================

@app.get("/api/status")
def status():
    if GROQ_API_KEY:
        # 'available' significa que se ha configurado una clave.
        # La validez de la clave se comprueba con una consulta real al chat.
        return {
            "model": MODEL,
            "available": True,
            "provider": "GroqCloud",
            "cloud_model": GROQ_MODEL,
        }

    try:
        result = requests.get(OLLAMA_TAGS_URL, timeout=2)
        result.raise_for_status()
        models = result.json()["models"]
        available = isinstance(models, list) and any(
            isinstance(item, dict)
            and item.get("name") in (MODEL, f"{MODEL}:latest")
            for item in models
        )
    except (requests.RequestException, KeyError, TypeError, ValueError):
        available = False

    return {"model": MODEL, "available": available, "provider": "Ollama"}


# =====================================================
# ESTRUCTURA DE MENSAJES
# =====================================================

class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str

    @field_validator("content")
    @classmethod
    def require_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("El mensaje debe contener texto.")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[Message] = Field(
        min_length=1,
        description="Historial en orden, incluida la nueva consulta.",
    )

    @field_validator("messages")
    @classmethod
    def require_user_turn(cls, messages: list[Message]):
        if messages[-1].role != "user":
            raise ValueError("El último mensaje debe ser del usuario.")
        return messages


class ChatResponse(BaseModel):
    message: Message


# =====================================================
# PREPARACIÓN DE CÁLCULOS
# =====================================================

def prepare_quantitative_context(latest_user_text: str):
    calculation_context = build_calculation_context(latest_user_text)

    if not calculation_context:
        return None, None, latest_user_text

    report_lines = []
    for line in calculation_context.splitlines():
        if line.startswith("INSTRUCCIONES PARA"):
            break
        report_lines.append(line)

    quantitative_report = "\n".join(report_lines).strip()

    trends = []
    for line in report_lines:
        if not line.startswith("- "):
            continue

        label, separator, details = line[2:].partition(":")
        if not separator:
            continue

        details = details.lower()

        if "aumento" in details:
            trend = "aumento"
        elif "disminu" in details:
            trend = "disminución"
        elif "constante" in details:
            trend = "constante"
        elif "sin vari" in details:
            trend = "sin variación"
        else:
            continue

        trends.append(f"- {label.strip()}: {trend}.")

    measurement_pattern = re.compile(
        r"^\s*(?:[-*]\s*)?(?:\*\*)?"
        r"(?:vibraci[oó]n|caudal|"
        r"presi[oó]n\s+(?:de\s+)?(?:succi[oó]n|aspiraci[oó]n|descarga)|"
        r"corriente(?:\s+(?:el[eé]ctrica|del\s+motor))?|"
        r"temperatura\s+(?:del\s+)?rodamiento|"
        r"velocidad\s+(?:de\s+)?rotaci[oó]n)"
        r"(?:\*\*)?\s*:.*$",
        re.IGNORECASE | re.MULTILINE,
    )

    qualitative_query = re.sub(
        measurement_pattern, "", latest_user_text
    ).strip()

    if not qualitative_query:
        qualitative_query = (
            "Realiza un diagnóstico técnico de la maquinaria. "
            "Interpreta todas las variables y tendencias proporcionadas."
        )

    qualitative_query += (
        "\n\nTENDENCIAS VERIFICADAS POR PYTHON:\n"
        + (
            "\n".join(trends)
            if trends
            else "No se identificaron tendencias adicionales."
        )
        + "\n\nInterpreta todas las variables disponibles. "
        "No realices cálculos numéricos ni inventes mediciones. "
        "Distingue síntomas, anomalías e hipótesis. "
        "No confundas velocidad constante con geometría constante. "
        "No confirmes cavitación solo por presión o caudal. "
        "No repitas pruebas, evidencias ni recomendaciones."
    )

    return calculation_context, quantitative_report, qualitative_query


# =====================================================
# COMUNICACIÓN CON OLLAMA
# =====================================================

def ask_ollama(messages, temperature=0.2):
    """Consulta GroqCloud en la nube, u Ollama si no hay clave configurada."""
    use_cloud = bool(GROQ_API_KEY)

    if use_cloud:
        url = GROQ_CHAT_URL
        headers = {
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": GROQ_MODEL,
            "messages": messages,
            "temperature": temperature,
            "max_completion_tokens": 1600,
            "stream": False,
        }
        timeout = (10, 120)
    else:
        url = OLLAMA_CHAT_URL
        headers = None
        payload = {
            "model": MODEL,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        timeout = OLLAMA_TIMEOUT

    try:
        result = requests.post(
            url, json=payload, headers=headers, timeout=timeout
        )
        if use_cloud and result.status_code == 429:
            raise HTTPException(
                429,
                "Se alcanzó el límite temporal del servicio de IA. "
                "Intenta nuevamente más tarde.",
            )
        if use_cloud and result.status_code in (401, 403):
            raise HTTPException(
                503, "No se pudo autenticar el servicio de IA en la nube."
            )
        result.raise_for_status()
    except requests.Timeout as exc:
        raise HTTPException(
            504, "El modelo de IA tardó demasiado en responder."
        ) from exc
    except requests.ConnectionError as exc:
        raise HTTPException(
            503, "No se pudo conectar con el proveedor de IA."
        ) from exc
    except requests.RequestException as exc:
        raise HTTPException(
            502, "El proveedor de IA no pudo procesar la consulta."
        ) from exc

    try:
        data = result.json()
        content = data["choices"][0]["message"]["content"] if use_cloud else data["message"]["content"]
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise HTTPException(502, "Respuesta del proveedor de IA no válida.") from exc

    if not isinstance(content, str) or not content.strip():
        raise HTTPException(502, "El modelo devolvió una respuesta sin texto.")

    return content.strip()


def repair_response(original_user_text, quantitative_report, bad_response, issues):
    """
    Solicita una única revisión al modelo usando solo la consulta actual.
    Evita arrastrar respuestas anteriores del chat que puedan contaminar
    el diagnóstico nuevo.
    """
    issue_text = "\n".join(f"- {issue}" for issue in issues)

    repair_prompt = (
        "Reescribe desde cero el diagnóstico técnico que aparece al final. "
        "Corrige todos los problemas señalados. No expliques los cambios. "
        "Entrega únicamente el diagnóstico corregido.\n\n"
        "DATOS ORIGINALES DEL USUARIO:\n"
        f"{original_user_text}\n\n"
        "CÁLCULOS VERIFICADOS POR PYTHON:\n"
        f"{quantitative_report or 'No se generó un informe cuantitativo.'}\n\n"
        "PROBLEMAS DETECTADOS EN TU RESPUESTA ANTERIOR:\n"
        f"{issue_text}\n\n"
        "REGLAS OBLIGATORIAS:\n"
        "- No repitas elementos dentro de una misma sección.\n"
        "- No repitas pruebas ni recomendaciones.\n"
        "- No inventes evidencias faltantes o contrarias.\n"
        "- No digas que rpm constantes implican geometría constante.\n"
        "- No confirmes cavitación por disminución de presión o caudal.\n"
        "- No inventes valores, porcentajes ni unidades.\n"
        "- Interpreta todas las variables disponibles.\n"
        "- Distingue el intervalo P-F de la frecuencia de inspección.\n"
        "- No uses P-F dividido entre inspecciones como plazo de reparación.\n"
        "- No inventes plazos intermedios como 30 días si el enunciado no establece ese margen.\n"
        "- Si la detección acaba de ocurrir en P, informa la ventana P-F teórica completa y aclara que no es una garantía; recomienda margen de seguridad.\n"
        "- No calcules vida remanente solo con dos amplitudes de vibración.\n"
        "- Mantén una respuesta técnica, concreta y ordenada.\n\n"
        "RESPUESTA QUE DEBES CORREGIR:\n"
        f"{bad_response}"
    )

    repair_messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
            + "\nREESCRIBE Y CORRIGE. NO CONSERVES ERRORES DE LA RESPUESTA ANTERIOR.",
        },
        {"role": "user", "content": repair_prompt},
    ]

    try:
        return ask_ollama(repair_messages, temperature=0.1)
    except HTTPException:
        # Si falla la segunda llamada, el backend conserva la primera
        # respuesta y aplica la limpieza determinista de duplicados.
        return bad_response


# =====================================================
# ASISTENTE CBM
# =====================================================

@app.post("/api/chat", response_model=ChatResponse)
def chat(body: ChatRequest):
    incoming_messages = [
        message.model_dump() for message in body.messages
    ]
    latest_user_text = incoming_messages[-1]["content"]

    # Para ejercicios P-F explícitos, los cálculos se resuelven de forma
    # determinista y no se delegan al modelo generativo.
    pf_answer = build_pf_deterministic_answer(latest_user_text)
    if pf_answer:
        return ChatResponse(
            message=Message(role="assistant", content=pf_answer)
        )

    (
        calculation_context,
        quantitative_report,
        qualitative_query,
    ) = prepare_quantitative_context(latest_user_text)

    if calculation_context:
        # En diagnósticos con mediciones se usa solo la consulta actual.
        # Así se evita que respuestas antiguas con errores contaminen
        # el nuevo análisis.
        model_messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": qualitative_query},
        ]
    else:
        # En conversaciones generales se conserva el historial.
        model_messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *incoming_messages,
        ]

    content = ask_ollama(model_messages, temperature=0.2)

    # Validación de la primera respuesta.
    issues = validate_technical_response(
        response_text=content,
        source_text=latest_user_text,
        verified_context=calculation_context or "",
    )

    # Si hay errores detectables, pedir una única corrección al modelo.
    if issues:
        content = repair_response(
            original_user_text=latest_user_text,
            quantitative_report=quantitative_report,
            bad_response=content,
            issues=issues,
        )

    # Eliminar duplicados aunque el modelo vuelva a repetir elementos.
    content = deduplicate_repeated_sections(content)

    # Comprobación final para registro en la terminal.
    final_issues = validate_technical_response(
        response_text=content,
        source_text=latest_user_text,
        verified_context=calculation_context or "",
    )

    if final_issues:
        print(
            "\n[MANTIA-CBM] Observaciones de validación posteriores "
            "a la corrección:"
        )
        for issue in final_issues:
            print(f" - {issue}")

    # Los cálculos de Python se muestran una sola vez y sin modificarlos.
    if quantitative_report:
        content = (
            quantitative_report
            + "\n\nINTERPRETACIÓN TÉCNICA CUALITATIVA\n\n"
            + content
        )

    return ChatResponse(
        message=Message(role="assistant", content=content)
    )


# =====================================================
# WEB REACT COMPILADA (PRODUCCIÓN EN RENDER)
# En desarrollo local Vite sigue sirviendo el frontend en :5173.
# =====================================================

if STATIC_DIR.is_dir() and (STATIC_DIR / "index.html").is_file():
    assets_dir = STATIC_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "Ruta de API desconocida.")
        candidate = (STATIC_DIR / full_path).resolve()
        if candidate.is_relative_to(STATIC_DIR) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")
