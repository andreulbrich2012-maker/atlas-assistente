"""Windows: Chrome nas pastas de sempre, gateway com prioridade abaixo do normal e o vigia
em Python (plataforma.windows.vigia_gateway) no lugar do script de shell."""
import os
import subprocess
import sys
from pathlib import Path

import psutil

from plataforma.windows.sistema import DESTACADO, SEM_JANELA

ABAIXO_DO_NORMAL = 0x00004000          # BELOW_NORMAL_PRIORITY_CLASS


def caminho_chrome() -> str:
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"),
                 os.environ.get("LOCALAPPDATA")):
        if base:
            c = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if c.exists():
                return str(c)
    return r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def sistema_no_agente() -> str:
    return "Windows NT 10.0; Win64; x64"


def caminhos_openclaw() -> list:
    npm = Path(os.environ.get("APPDATA", "")) / "npm"
    return [str(npm / "openclaw.cmd"), str(npm / "openclaw")]


def subir_gateway(cmd: list, env: dict, cwd: Path, saida):
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=saida,
                            stderr=subprocess.STDOUT, close_fds=True, env=env, cwd=str(cwd),
                            creationflags=DESTACADO | SEM_JANELA | ABAIXO_DO_NORMAL)


def subir_vigia_gateway(pid, dono, ultimo_uso, limite_s, modo, perfil) -> None:
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    raiz = Path(__file__).resolve().parents[2]
    subprocess.Popen([str(pythonw if pythonw.exists() else sys.executable), "-m",
                      "plataforma.windows.vigia_gateway", str(pid), str(dono), str(ultimo_uso),
                      str(int(limite_s)), str(modo), str(perfil)],
                     cwd=str(raiz), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True,
                     creationflags=DESTACADO | SEM_JANELA)


def descer_arvore(pid: int, esperar: float = 15.0) -> None:
    try:
        pai = psutil.Process(int(pid))
    except (psutil.Error, ValueError):
        return
    todos = [pai] + pai.children(recursive=True)
    for p in todos:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, vivos = psutil.wait_procs(todos, timeout=esperar)
    for p in vivos:
        try:
            p.kill()
        except psutil.Error:
            pass


def descer_gateway(pid: int) -> None:
    descer_arvore(pid, esperar=0.1)
