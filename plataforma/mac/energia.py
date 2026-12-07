"""macOS: travar a tela, suspender/reiniciar/desligar pelo System Events, apagar os
monitores pelo pmset e o tempo parado pelo IOHIDSystem (ioreg)."""
import logging
import re
import shutil
import subprocess
from pathlib import Path

from plataforma.mac import osascript

log = logging.getLogger("atlas.energia")

# existia até o macOS 10.15; nos novos o jeito é o atalho Control+Command+Q
CGSESSION = Path("/System/Library/CoreServices/Menu Extras/User.menu/Contents/Resources/CGSession")


def _rodar(cmd: list, tempo: float = 5.0) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


def bloquear_tela() -> bool:
    try:
        if CGSESSION.exists() and _rodar([str(CGSESSION), "-suspend"]).returncode == 0:
            return True
        # Control+Command+Q (precisa da permissão de Acessibilidade para o Atlas)
        r = osascript('tell application "System Events" to keystroke "q" using '
                      "{control down, command down}", tempo=5)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def tela_bloqueada():
    try:
        import Quartz                       # pyobjc-framework-Quartz (requirements-mac.txt)
    except ImportError:
        return None
    sessao = Quartz.CGSessionCopyCurrentDictionary() or {}
    return bool(sessao.get("CGSSessionScreenIsLocked", False))


def desligamento(acao: str) -> str:
    if shutil.which("osascript") is None:
        return "sem"
    verbo = {"suspender": "sleep", "reiniciar": "restart", "desligar": "shut down"}[acao]
    try:
        r = osascript(f'tell application "System Events" to {verbo}', tempo=15)
    except (OSError, subprocess.SubprocessError):
        return "recusou"
    return "ok" if r.returncode == 0 else "recusou"


def monitores_dormindo(dormir: bool) -> bool:
    try:
        if dormir:
            return _rodar(["pmset", "displaysleepnow"]).returncode == 0
        # "acordar" a tela: o caffeinate -u finge que alguém mexeu
        return _rodar(["caffeinate", "-u", "-t", "1"], 5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def segundos_parado():
    try:
        r = _rodar(["ioreg", "-c", "IOHIDSystem", "-d", "4"], 4)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', r.stdout or "")
    return int(m.group(1)) / 1e9 if m else None
