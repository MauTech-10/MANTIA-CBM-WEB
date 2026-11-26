
from response_validator import validate_technical_response

source = """
Vibración: 2,0 -> 5,5 mm/s RMS
Caudal: 40 -> 28 m³/h
Temperatura del rodamiento: 55 -> 67 °C
Velocidad de rotación: constante
"""

verified_context = """
Variación de vibración: +3,5 mm/s RMS.
Variación relativa: 175 %.
Variación de caudal: -12 m³/h.
Variación relativa: -30 %.
Variación de temperatura: +12 °C.
"""

# Prueba 1: respuesta con errores intencionales
response_bad = """
La vibración actual es 5,5 mm/s RMS y aumentó 175 %.

Para medir velocidad de rotación utiliza un comparador
de carátula. El eje gira a 1200 rpm.

La temperatura del roqueto es 67 °C.

- Realizar análisis de vibraciones para identificar la fuente.
- Realizar análisis de vibraciones para identificar la fuente.
"""

issues = validate_technical_response(
    response_bad,
    source,
    verified_context
)

print("=== PRUEBA CON ERRORES ===")

for issue in issues:
    print("[DETECTADO]", issue)

# Prueba 2: respuesta técnicamente correcta
response_good = """
La vibración actual es 5,5 mm/s RMS.
El caudal actual es 28 m³/h.
La temperatura del rodamiento es 67 °C.
Para medir la velocidad de rotación se recomienda
utilizar un tacómetro.
"""

issues_good = validate_technical_response(
    response_good,
    source,
    verified_context
)

print("\n=== PRUEBA SIN ERRORES ===")

if not issues_good:
    print("Respuesta validada sin inconsistencias detectadas.")
else:
    for issue in issues_good:
        print("[REVISAR]", issue)
