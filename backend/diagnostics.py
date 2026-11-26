"""Motor determinista de cálculo para MANTIA-CBM.

Extrae pares de mediciones escritos como:
    Vibración: 2,0 -> 5,5 mm/s RMS
    Caudal: 40 -> 28 m³/h

No diagnostica fallas ni asigna criticidad. Calcula únicamente variaciones
matemáticas y genera contexto para que el modelo realice la interpretación.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Optional


_NUMBER = r"[-+]?\d+(?:[.,]\d+)?"

_LINE_PATTERN = re.compile(
    rf"^\s*(?:[-*]\s*)?(?P<label>[^:\n|]+?)\s*:\s*"
    rf"(?P<initial>{_NUMBER})\s*(?:\u2192|->|\u21d2|\ba\b|\bhasta\b)\s*"
    rf"(?P<current>{_NUMBER})\s*(?P<unit>[^\n]*)$",
    re.IGNORECASE | re.MULTILINE,
)

# Solo se calcula porcentaje relativo para magnitudes de escala de razón
# habituales en monitoreo de maquinaria. Presiones manométricas y °C quedan
# excluidas deliberadamente.
_PERCENTAGE_VARIABLES = {"vibracion", "caudal", "corriente", "velocidad"}

_VARIABLE_PATTERNS = (
    ("presion_succion", re.compile(r"\bpresion\s+(?:de\s+)?succion\b")),
    ("presion_descarga", re.compile(r"\bpresion\s+(?:de\s+)?descarga\b")),
    ("temperatura_rodamiento", re.compile(r"\btemperatura\b.*\brodamiento")),
    ("vibracion", re.compile(r"\bvibracion\b")),
    ("caudal", re.compile(r"\bcaudal\b")),
    ("corriente", re.compile(r"\bcorriente\b")),
    ("velocidad", re.compile(r"\bvelocidad\b")),
)

_DISPLAY_NAMES = {
    "presion_succion": "Presión de succión",
    "presion_descarga": "Presión de descarga",
    "temperatura_rodamiento": "Temperatura del rodamiento",
    "vibracion": "Vibración",
    "caudal": "Caudal",
    "corriente": "Corriente eléctrica",
    "velocidad": "Velocidad de rotación",
}


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.lower())
    value = "".join(char for char in value if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", value).strip()


def _identify_variable(label: str) -> Optional[str]:
    normalized = _normalize(label)
    for key, pattern in _VARIABLE_PATTERNS:
        if pattern.search(normalized):
            return key
    return None


def _to_decimal(value: str) -> Decimal:
    return Decimal(value.replace(",", "."))


def _format_decimal(value: Decimal, places: Optional[int] = None) -> str:
    if places is None:
        rendered = format(value.normalize(), "f")
    else:
        quantum = Decimal("1").scaleb(-places)
        rendered = format(value.quantize(quantum), "f")
    return rendered.replace(".", ",")


def _clean_unit(unit: str) -> str:
    return unit.strip().rstrip(" .;,")


def _percentage_places(value: Decimal) -> str:
    return _format_decimal(value.quantize(Decimal("0.1")))


def build_calculation_context(user_text: str) -> Optional[str]:
    """Devuelve cálculos verificables extraídos del último mensaje del usuario.

    Devuelve None si no encuentra pares de mediciones reconocibles.
    """
    if not isinstance(user_text, str) or not user_text.strip():
        return None

    calculations = []
    seen = set()

    for match in _LINE_PATTERN.finditer(user_text):
        variable = _identify_variable(match.group("label"))
        if variable is None or variable in seen:
            continue

        try:
            initial = _to_decimal(match.group("initial"))
            current = _to_decimal(match.group("current"))
        except InvalidOperation:
            continue

        unit = _clean_unit(match.group("unit"))
        delta = current - initial
        seen.add(variable)

        if delta > 0:
            direction = "aumento"
            sign = "+"
        elif delta < 0:
            direction = "disminución"
            sign = ""
        else:
            direction = "sin variación"
            sign = ""

        # Presiones y temperaturas se expresan como diferencias absolutas.
        # No se calcula porcentaje para bar(g), bar(a) ni grados Celsius.
        delta_places = 2 if variable.startswith("presion_") else None
        delta_text = _format_decimal(abs(delta), delta_places)
        signed_delta = f"{sign}{delta_text}" if sign else (
            f"-{delta_text}" if delta < 0 else "0"
        )

        line = (
            f"- {_DISPLAY_NAMES[variable]}: "
            f"{_format_decimal(initial)} → {_format_decimal(current)} {unit}; "
            f"variación: {signed_delta} {unit} ({direction})."
        )

        if (
            variable in _PERCENTAGE_VARIABLES
            and initial > 0
            and delta != 0
        ):
            percentage = (delta / initial) * Decimal("100")
            line += f" Variación relativa: {_percentage_places(percentage)} %."

        calculations.append(line)

    # Registra una velocidad declarada constante aunque no se proporcione
    # un par numérico.
    normalized_text = _normalize(user_text)
    if (
        "velocidad" in normalized_text
        and "constante" in normalized_text
        and "velocidad" not in seen
    ):
        calculations.append(
            "- Velocidad de rotación: indicada como constante por el usuario; "
            "no se calculó una variación numérica."
        )

    if not calculations:
        return None

    return (
        "RESULTADOS DE CÁLCULO DETERMINISTA DE MANTIA-CBM\n"
        "Los siguientes resultados se calcularon a partir de los pares "
        "de mediciones escritos por el usuario:\n"
        + "\n".join(calculations)
        + "\n\n"
        "INSTRUCCIONES PARA LA INTERPRETACIÓN:\n"
        "- Conserva exactamente estos resultados y sus unidades.\n"
        "- No vuelvas a calcular ni alteres las variaciones indicadas.\n"
        "- No calcules porcentajes relativos para temperaturas Celsius "
        "ni presiones manométricas.\n"
        "- Una variación observada no demuestra por sí sola una anomalía "
        "crítica ni confirma una falla.\n"
        "- Interpreta las mediciones junto con las condiciones de operación "
        "y señala qué evidencia adicional hace falta."
    )
