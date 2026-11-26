from response_validator import (
    build_pf_deterministic_answer,
    validate_pf_interval_reasoning,
)

SOURCE = """
En una planta industrial, un ventilador centrífugo opera de forma continua.
Desde el primer síntoma de desgaste en los rodamientos (Punto P) hasta la
falla catastrófica (Punto F), transcurre un intervalo P-F de 45 días.
La política exige al menos 3 inspecciones dentro de este intervalo.
Calcula cada cuántos días programar la ruta de monitoreo. Si la anomalía
acaba de ser detectada, ¿cuántos días como máximo hay para planificar y
 ejecutar la reparación antes de la falla funcional?
"""

WRONG_15 = """
La ruta se programa cada 15 días. El equipo tiene 15 días para planificar
 y ejecutar la reparación antes de la falla funcional.
"""

WRONG_30 = """
La ruta se programa cada 15 días. Como la última inspección se realiza en
el día 15, el equipo tiene 30 días como máximo para planificar y ejecutar
la reparación antes de la falla funcional.
"""

CORRECT = """
La ruta se programa cada 15 días, asumiendo que la detección en P cuenta
como la primera inspección. Si la anomalía acaba de detectarse en P, la
ventana teórica P-F restante es de 45 días. No se debe confundir la frecuencia
de inspección con el plazo de reparación. Los 45 días son una referencia
histórica, no una garantía para esperar; se debe intervenir con margen de
seguridad.
"""

for label, response in (("15 días", WRONG_15), ("30 días", WRONG_30)):
    issues = validate_pf_interval_reasoning(response, SOURCE)
    assert issues, f"No se detectó la respuesta incorrecta de {label}."

assert not validate_pf_interval_reasoning(CORRECT, SOURCE)

answer = build_pf_deterministic_answer(SOURCE)
assert answer is not None
assert "cada **15 días**" in answer
assert "**45 días**" in answer
assert "30 días" not in answer

assert build_pf_deterministic_answer("Explícame qué es un rodamiento.") is None

print("PRUEBA P-F: PLAZO DE 15 DÍAS INCORRECTO DETECTADO")
print("PRUEBA P-F: PLAZO DE 30 DÍAS INCORRECTO DETECTADO")
print("PRUEBA P-F: RESPUESTA CORRECTA APROBADA")
print("PRUEBA P-F: RESPUESTA DETERMINISTA GENERADA")
