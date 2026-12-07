"""Linux: o ajudante AT-SPI roda com o python3 do sistema (tem gi + Atspi 2.0)."""
from pathlib import Path

PYTHON_SISTEMA = "/usr/bin/python3"
AJUDANTE = Path(__file__).resolve().parents[2] / "executor" / "ferramentas" / "_atspi_ajudante.py"


def comando_ajudante() -> tuple:
    return [PYTHON_SISTEMA, "-I", str(AJUDANTE)], None
