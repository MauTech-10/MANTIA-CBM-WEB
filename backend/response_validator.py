import re
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip()


def _normalize_item(text):
    text = normalize(text)
    text = re.sub(r"\*\*|__|[*_`]", "", text)
    text = re.sub(r"[^\w%]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def number_key(value):
    try:
        return format(Decimal(value.replace(",", ".")).normalize(), "f")
    except (InvalidOperation, ValueError):
        return value


def canonical_unit(unit):
    unit = normalize(unit).replace(" ", "")
    unit = unit.replace("³", "3").replace("μm", "um").replace("µm", "um")
    unit = unit.replace("rms", "")
    return unit


def extract_numeric_claims(text):
    units = (
        r"mm\s*/\s*s(?:\s*rms)?|m(?:³|3)\s*/\s*h|l\s*/\s*min|"
        r"bar(?:\s*\([ga]\))?|kpa|mpa|°\s*c|º\s*c|rpm|r/min|"
        r"hz|kw|w|v|a|mm|um|μm|µm"
    )
    pattern = re.compile(
        rf"(?P<value>[-+]?\d+(?:[.,]\d+)?)\s*(?P<unit>(?i:{units}))\b",
        re.IGNORECASE,
    )
    claims = {
        (number_key(match.group("value")), canonical_unit(match.group("unit")))
        for match in pattern.finditer(text)
    }
    for match in re.finditer(r"([-+]?\d+(?:[.,]\d+)?)\s*%", text):
        claims.add((number_key(match.group(1)), "%"))
    return claims


def validate_numeric_claims(response, source):
    generated = extract_numeric_claims(response)
    verified = extract_numeric_claims(source)
    return [
        f"Valor no respaldado por los datos: {value} {unit}. Requiere verificación."
        for value, unit in sorted(generated - verified)
    ]


def validate_instruments(response):
    issues = []
    sentences = re.split(r"(?<=[.!?])\s+|\n+", response)
    for sentence in sentences:
        text = normalize(sentence)

        if re.search(
            r"\bno\s+(?:usar|utilizar|emplear|mide|sirve)\b|"
            r"\bno debe\b|\bincorrect[oa]\b|\bno es adecuado\b",
            text,
        ):
            continue

        if (
            re.search(r"\bcomparador\b", text)
            and re.search(r"\b(?:rpm|velocidad de rotacion)\b", text)
        ):
            issues.append(
                "El comparador de carátula no mide rpm. "
                "Para medir velocidad de rotación utiliza un tacómetro."
            )

        if (
            re.search(r"\btacometro\b", text)
            and re.search(r"\b(?:vibracion|caudal|presion)\b", text)
            and re.search(r"\b(?:medir|mide|medicion)\b", text)
        ):
            issues.append(
                "El tacómetro mide velocidad de rotación, "
                "no vibración, caudal ni presión."
            )

        if (
            re.search(r"\banalizador de vibraciones\b", text)
            and re.search(r"\b(?:corriente electrica|amperios)\b", text)
            and re.search(r"\b(?:medir|mide|medicion)\b", text)
        ):
            issues.append(
                "El analizador de vibraciones no mide corriente eléctrica. "
                "Utiliza una pinza amperimétrica o analizador eléctrico."
            )

        if (
            re.search(r"\btermometro\b", text)
            and re.search(r"\b(?:corriente|presion|caudal)\b", text)
            and re.search(r"\b(?:medir|mide|medicion)\b", text)
        ):
            issues.append(
                "El termómetro mide temperatura, no corriente, presión ni caudal."
            )

    return list(dict.fromkeys(issues))


def validate_terminology(response):
    issues = []
    text = normalize(response)
    if re.search(r"\broqueto\b", text):
        issues.append(
            "Terminología incorrecta: utiliza 'rodamiento' en lugar de 'roqueto'."
        )
    if re.search(r"\bcomparador de caratula\b.{0,100}\bvelocidad de rotacion\b", text):
        issues.append(
            "No utilices el comparador de carátula para medir velocidad de rotación."
        )
    return issues


def validate_physical_reasoning(response):
    text = normalize(response)
    issues = []

    constant_speed_claim = (
        re.search(r"\bvelocidad\b.{0,70}\bconstante\b", text)
        or re.search(r"\bconstante\b.{0,70}\bvelocidad\b", text)
    )
    if constant_speed_claim and re.search(r"\bgeometria\b", text):
        issues.append(
            "La velocidad de rotación constante no permite concluir que "
            "la geometría del sistema no haya cambiado."
        )

    if re.search(
        r"\b(?:confirm\w*|demuestr\w*|comprueb\w*)\b.{0,80}\bcavitacion\b",
        text,
    ):
        issues.append(
            "Las tendencias de presión y caudal por sí solas no confirman "
            "cavitación; se requiere evaluar NPSHa, NPSHr y condiciones de aspiración."
        )

    if (
        re.search(r"\bpresion\b.{0,90}\b(?:succion|descarga)\b", text)
        and re.search(r"\b(?:presiones|presion)\b.{0,90}\bconfirm\w*\b.{0,40}\bcavitacion\b", text)
    ):
        issues.append(
            "Una disminución de presión no confirma cavitación por sí sola."
        )

    if (
        re.search(r"\btemperatura\b.{0,80}\brodamientos?\b", text)
        and re.search(r"\bconfirma\b.{0,80}\bdesgaste\b", text)
    ):
        issues.append(
            "El aumento de temperatura del rodamiento no confirma desgaste por sí solo."
        )

    return list(dict.fromkeys(issues))


def _is_heading(line):
    stripped = line.strip()
    return (
        (stripped.startswith("#") and len(stripped) > 1)
        or (stripped.startswith("**") and stripped.endswith("**") and len(stripped) > 4)
    )


def _split_list_prefix(line):
    match = re.match(r"^(\s*)([-*•]|\d+[.)])\s+(.*)$", line)
    if not match:
        return None
    return match.group(1), match.group(2), match.group(3)


def deduplicate_repeated_sections(response):
    """
    Elimina elementos idénticos repetidos dentro de una misma sección.
    Conserva el primer elemento y vuelve a numerar listas numeradas.
    No elimina una prueba que aparezca legítimamente en otra sección.
    """
    output = []
    seen_in_section = set()
    number_index = 0

    for line in response.splitlines():
        stripped = line.strip()

        if _is_heading(line):
            seen_in_section.clear()
            number_index = 0
            output.append(line)
            continue

        if not stripped:
            number_index = 0
            output.append(line)
            continue

        list_item = _split_list_prefix(line)
        if list_item:
            indent, marker, body = list_item
            key = _normalize_item(body)

            if key and key in seen_in_section:
                continue

            if key:
                seen_in_section.add(key)

            if marker[0].isdigit():
                number_index += 1
                output.append(f"{indent}{number_index}. {body}")
            else:
                number_index = 0
                output.append(line)
            continue

        number_index = 0
        key = _normalize_item(stripped)
        if len(key) >= 45 and key in seen_in_section:
            continue
        if len(key) >= 45:
            seen_in_section.add(key)
        output.append(line)

    cleaned = "\n".join(output)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


def validate_repetitions(response):
    section_seen = set()
    issues = []
    for line in response.splitlines():
        if _is_heading(line):
            section_seen.clear()
            continue
        item = _split_list_prefix(line)
        if not item:
            continue
        key = _normalize_item(item[2])
        if not key:
            continue
        if key in section_seen:
            issues.append(
                "Se detectaron elementos repetidos dentro de una misma sección."
            )
            break
        section_seen.add(key)
    return issues


def validate_variable_coverage(response_text, source_text):
    source = normalize(source_text)
    sentences = [
        normalize(sentence)
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", response_text)
        if sentence.strip()
    ]

    variables = [
        ("vibración", r"\bvibracion\s*:", r"\bvibracion\b"),
        ("caudal", r"\bcaudal\s*:", r"\bcaudal\b"),
        (
            "presión de succión",
            r"\bpresion\s+(?:de\s+)?(?:succion|aspiracion)\s*:",
            r"\bpresion\b.{0,55}\b(?:succion|aspiracion)\b",
        ),
        (
            "presión de descarga",
            r"\bpresion\s+(?:de\s+)?descarga\s*:",
            r"\bpresion\b.{0,55}\bdescarga\b",
        ),
        (
            "corriente eléctrica",
            r"\bcorriente(?:\s+(?:electrica|del\s+motor))?\s*:",
            r"\bcorriente\b",
        ),
        (
            "temperatura del rodamiento",
            r"\btemperatura\s+(?:del\s+)?rodamiento\s*:",
            r"\btemperatura\b.{0,55}\brodamientos?\b",
        ),
        (
            "velocidad de rotación",
            r"\bvelocidad\s+(?:de\s+)?rotacion\s*:",
            r"\bvelocidad\b.{0,55}\b(?:rotacion|rpm)\b",
        ),
    ]

    cues = re.compile(
        r"\baument\w*|\bdisminu\w*|\bincrement\w*|\breduc\w*|"
        r"\bvariaci\w*|\bconstante\b|\bestable\b|\bsin cambios?\b|"
        r"\bno cambia\b|\bse mantiene\b|\bpermanece\b|\belevad\w*|"
        r"\bdescend\w*|\bcaid\w*|\bsubid\w*|\bbaj\w*|\bposible\b|"
        r"\bpodria\b|\bpuede\b|\bsugiere\b|\bindica\b|\bmantiene\b",
    )

    issues = []
    for label, source_pattern, response_pattern in variables:
        if not re.search(source_pattern, source):
            continue
        covered = any(
            re.search(response_pattern, sentence) and cues.search(sentence)
            for sentence in sentences
        )
        if not covered:
            issues.append(
                f"La variable '{label}' aparece en los datos, pero no recibió "
                "una interpretación cualitativa suficiente."
            )
    return issues



def _extract_pf_parameters(source_text):
    """Extrae el intervalo P-F y la cantidad de inspecciones del enunciado."""
    source = normalize(source_text or "")
    pf_patterns = (
        r"\b(?:intervalo\s*)?p\s*[-–]?\s*f\b.{0,80}?\b(\d+(?:[.,]\d+)?)\s*dias?\b",
        r"\b(\d+(?:[.,]\d+)?)\s*dias?\b.{0,80}?\b(?:intervalo\s*)?p\s*[-–]?\s*f\b",
    )
    pf_days = None
    for pattern in pf_patterns:
        match = re.search(pattern, source)
        if match:
            try:
                pf_days = Decimal(match.group(1).replace(",", "."))
                break
            except InvalidOperation:
                pass

    inspection_match = re.search(r"\b(\d+)\s+inspecciones?\b", source)
    inspection_count = int(inspection_match.group(1)) if inspection_match else None
    return source, pf_days, inspection_count


def _format_decimal(value):
    rendered = format(value.normalize(), "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


def build_pf_deterministic_answer(source_text):
    """Devuelve una respuesta determinista para preguntas P-F bien definidas.

    Solo se activa cuando el usuario proporciona P-F, número de inspecciones,
    y pregunta tanto por frecuencia de monitoreo como por reparación.
    """
    source, pf_days, inspection_count = _extract_pf_parameters(source_text)
    if pf_days is None or not inspection_count or inspection_count <= 0:
        return None

    asks_frequency = bool(
        re.search(r"\b(?:cada cuantos dias|frecuencia|ruta de monitoreo|intervalo de inspeccion)\b", source)
    )
    asks_repair = bool(
        re.search(r"\b(?:repar\w*|planific\w*|ejecut\w*|interven\w*|falla funcional)\b", source)
    )
    says_just_detected = bool(
        re.search(
            r"\b(?:acaba de ser detectad\w*|acaba de detectars\w*|"
            r"recien detectad\w*|reci[eé]n identificad\w*|"
            r"se acaba de identificar)\b",
            source,
        )
    )
    if not (asks_frequency and asks_repair and says_just_detected):
        return None

    inspection_interval = pf_days / Decimal(inspection_count)
    pf_text = _format_decimal(pf_days)
    interval_text = _format_decimal(inspection_interval)

    # La convención usada debe ser explícita: la detección en P cuenta como
    # la primera inspección. Si la planta cuenta solo inspecciones posteriores,
    # deberá recalcularse el calendario con esa convención.
    alarm_note = ""
    if re.search(r"\bvibracion\b", source) and re.search(r"\blimite de alarma\b", source):
        alarm_note = (
            "La lectura de vibración indicada supera el límite de alarma del enunciado, "
            "por lo que corresponde gestionar la anomalía. Sin embargo, una lectura "
            "puntual no permite estimar por sí sola la vida remanente. "
        )

    return (
        "**1. Frecuencia de la ruta de monitoreo**\n\n"
        f"El intervalo P-F es de **{pf_text} días** y se requieren al menos "
        f"**{inspection_count} inspecciones**. Asumiendo que la medición que "
        "detecta el síntoma en el punto P cuenta como la primera inspección, "
        "la separación máxima entre rutas se calcula así:\n\n"
        f"**Cálculo:** {pf_text} días ÷ {inspection_count} inspecciones "
        f"= **{interval_text} días por inspección**.\n\n"
        f"Por tanto, programa la ruta de monitoreo cada **{interval_text} días**.\n\n"
        "**2. Tiempo teórico hasta la falla funcional**\n\n"
        "Si la anomalía acaba de detectarse en el punto P, el tiempo teórico "
        f"hasta alcanzar el punto F es el intervalo P-F completo: **{pf_text} días**. "
        "No se debe dividir este plazo entre el número de inspecciones ni "
        "confundirlo con la frecuencia de monitoreo.\n\n"
        + alarm_note
        + "Los "
        + f"**{pf_text} días son una ventana histórica teórica, no un plazo seguro "
        "para esperar**. Planifica y ejecuta la reparación lo antes posible, "
        "con un margen de seguridad definido por la criticidad del equipo, "
        "la variabilidad del historial y las consecuencias de la falla.\n\n"
        "**Resultado:** frecuencia de monitoreo cada "
        f"**{interval_text} días**; ventana teórica P-F desde la detección en P: "
        f"**{pf_text} días**."
    )


def validate_pf_interval_reasoning(response_text, source_text):
    """Detecta confusiones entre frecuencia de inspección y ventana P-F."""
    source, pf_days, inspection_count = _extract_pf_parameters(source_text)
    response = normalize(response_text or "")

    if pf_days is None:
        return []

    repair_requested = bool(
        re.search(
            r"\b(?:repar\w*|planific\w*|ejecut\w*|interven\w*|falla funcional)\b",
            source,
        )
    )
    if not repair_requested:
        return []

    def day_pattern(value):
        rendered = _format_decimal(value)
        if "." in rendered:
            integer, fraction = rendered.split(".", 1)
            number = rf"{re.escape(integer)}[.,]{re.escape(fraction)}"
        else:
            number = re.escape(rendered) + r"(?:[.,]0+)?"
        return rf"\b{number}\s*dias?\b"

    issues = []
    pf_days_pattern = day_pattern(pf_days)
    sentences = [
        normalize(sentence)
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", response)
        if sentence.strip()
    ]

    has_pf_window = any(
        re.search(pf_days_pattern, sentence)
        and re.search(
            r"\b(?:p\s*[-–]?\s*f|intervalo|ventana|disponible|remanente|"
            r"repar\w*|interven\w*|falla funcional|punto f)\b",
            sentence,
        )
        for sentence in sentences
    )
    if not has_pf_window:
        issues.append(
            "No se identificó claramente la ventana teórica completa del intervalo P-F "
            f"de {_format_decimal(pf_days)} días desde el punto P."
        )

    if inspection_count:
        inspection_interval = pf_days / Decimal(inspection_count)
        inspection_days_pattern = day_pattern(inspection_interval)
        repair_terms = r"\b(?:repar\w*|planific\w*|ejecut\w*|interven\w*)\b"

        for sentence in sentences:
            if not re.search(inspection_days_pattern, sentence):
                continue
            if not re.search(repair_terms, sentence):
                continue
            # Permite explicar expresamente que la frecuencia de inspección
            # NO equivale al plazo de reparación.
            explicit_distinction = bool(
                re.search(
                    r"\b(?:no\s+es|no\s+equivale|no\s+corresponde|"
                    r"no\s+debe\s+confundirse|no\s+debe\s+interpretarse\s+como)\b"
                    r".{0,100}\b(?:plazo|tiempo|ventana)?\s*(?:de\s*)?repar\w*\b",
                    sentence,
                )
                or re.search(
                    inspection_days_pattern
                    + r".{0,80}\bno\b.{0,40}\b(?:plazo|tiempo)?\s*(?:de\s*)?repar\w*\b",
                    sentence,
                )
            )
            if not explicit_distinction:
                issues.append(
                    "Se confundió la frecuencia de inspección con el plazo de reparación. "
                    f"Los {_format_decimal(inspection_interval)} días corresponden al "
                    "monitoreo bajo el supuesto de conteo indicado; no sustituyen el "
                    "intervalo P-F completo."
                )
                break

    # Rechaza plazos numéricos alternativos (por ejemplo, 30 días) atribuidos
    # a reparación cuando el usuario indicó detección recién ocurrida en P y
    # no proporcionó un margen de seguridad numérico.
    repair_terms = r"\b(?:repar\w*|planific\w*|ejecut\w*|interven\w*)\b"
    for sentence in sentences:
        if not re.search(repair_terms, sentence):
            continue
        day_values = re.findall(r"\b(\d+(?:[.,]\d+)?)\s*dias?\b", sentence)
        for raw_value in day_values:
            try:
                claimed_days = Decimal(raw_value.replace(",", "."))
            except InvalidOperation:
                continue
            if claimed_days == pf_days:
                continue
            # No marcar una explicación que niega explícitamente que ese valor
            # sea un plazo de reparación.
            negated = bool(
                re.search(
                    rf"\b(?:no\s+es|no\s+equivale|no\s+corresponde|"
                    rf"no\s+debe\s+confundirse|no\s+debe\s+interpretarse\s+como)\b"
                    rf".{{0,100}}\b(?:plazo|tiempo)?\s*(?:de\s*)?repar\w*\b",
                    sentence,
                )
                or re.search(
                    rf"\b{re.escape(raw_value)}\s*dias?\b.{{0,80}}\bno\b.{{0,40}}"
                    rf"\b(?:plazo|tiempo)?\s*(?:de\s*)?repar\w*\b",
                    sentence,
                )
            )
            if not negated:
                issues.append(
                    f"El plazo de reparación de {raw_value} días no está respaldado. "
                    f"Con detección recién ocurrida en P, la ventana P-F teórica es "
                    f"de {_format_decimal(pf_days)} días; no inventes un plazo "
                    "intermedio ni lo derives de la frecuencia de inspección."
                )
                break
        if issues and any("plazo de reparación de" in item for item in issues):
            break

    has_safety_qualification = bool(
        re.search(
            r"\b(?:teoric\w*|histor\w*|margen de seguridad|no es una garantia|"
            r"no constituye una garantia|no debe esperarse|antes de alcanzar f|"
            r"intervenir antes|lo antes posible|cuanto antes)\b",
            response,
        )
    )
    if not has_safety_qualification:
        issues.append(
            "Aclara que el intervalo P-F histórico es una ventana teórica, no una garantía "
            "para esperar hasta la falla; recomienda intervenir con margen de seguridad."
        )

    return list(dict.fromkeys(issues))

def validate_technical_response(response_text, source_text, verified_context=""):
    verified_source = (source_text or "") + "\n" + (verified_context or "")
    issues = []
    issues.extend(validate_numeric_claims(response_text, verified_source))
    issues.extend(validate_instruments(response_text))
    issues.extend(validate_terminology(response_text))
    issues.extend(validate_physical_reasoning(response_text))
    issues.extend(validate_repetitions(response_text))
    issues.extend(validate_variable_coverage(response_text, source_text or ""))
    issues.extend(validate_pf_interval_reasoning(response_text, source_text or ""))
    return list(dict.fromkeys(issues))
