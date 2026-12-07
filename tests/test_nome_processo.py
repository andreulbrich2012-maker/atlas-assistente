"""O serviço sobe por nucleo.atlas, que dá ao processo o nome "atlas" (Recursos/top)."""
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def test_nomear_processo():
    codigo = ("from nucleo.atlas import _nomear; _nomear(); "
              "print(open('/proc/self/comm').read().strip())")
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True)
    assert r.stdout.strip() == "atlas", r.stderr


def test_atlas_sh_usa_nucleo_atlas():
    assert '-m nucleo.atlas "$@"' in (RAIZ / "atlas.sh").read_text()
