"""macOS: o ajudante de acessibilidade (AXUIElement) roda com o próprio python do Atlas."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
AJUDANTE = Path(__file__).resolve().with_name("ax_ajudante.py")


def comando_ajudante() -> tuple:
    return [sys.executable, str(AJUDANTE)], str(RAIZ)
