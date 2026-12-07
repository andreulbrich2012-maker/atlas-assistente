"""Windows: o ajudante de UI Automation roda com o próprio python do Atlas."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def comando_ajudante() -> tuple:
    return [sys.executable, "-m", "plataforma.windows.uia_ajudante"], str(RAIZ)
