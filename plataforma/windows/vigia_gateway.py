"""O mesmo vigia do Linux (script de shell em plataforma/linux/navegador.py), em Python:
desce o gateway do OpenClaw parado há mais de L segundos ou sem o Atlas dono, e fecha o
Chrome escondido junto.

    pythonw -m plataforma.windows.vigia_gateway G D F L M P
      G pid do gateway, D arquivo com o pid do Atlas dono, F arquivo de último uso,
      L segundos parado, M arquivo do modo do Chrome, P pasta do perfil do Chrome
"""
import sys
import time
from pathlib import Path

import psutil

from plataforma.windows.navegador import descer_arvore


def _ler(p: Path) -> str:
    try:
        return p.read_text().strip()
    except OSError:
        return ""


def main(argv: list) -> int:
    g, dono, uso, limite, modo, perfil = argv[:6]
    g, limite = int(g), int(limite)
    while psutil.pid_exists(g):
        time.sleep(20)
        try:
            parado = time.time() - Path(uso).stat().st_mtime
        except OSError:
            parado = time.time()
        a = _ler(Path(dono))
        if not (a.isdigit() and psutil.pid_exists(int(a))) or parado > limite:
            descer_arvore(g)
            break
    if _ler(Path(modo)) != "visivel" and perfil:
        alvo = f"--user-data-dir={perfil}"
        for p in psutil.process_iter(["cmdline"]):
            try:
                cmd = p.info.get("cmdline") or []
                if alvo in cmd and "--no-first-run" in cmd:
                    p.terminate()
            except psutil.Error:
                continue
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
