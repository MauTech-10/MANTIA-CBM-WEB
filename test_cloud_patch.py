from pathlib import Path
import ast

root = Path(__file__).resolve().parent
for item in ["backend/main.py", "backend/response_validator.py"]:
    ast.parse((root / item).read_text(encoding="utf-8"))
print("OK: archivos modificados de MANTIA-CBM con sintaxis válida")
