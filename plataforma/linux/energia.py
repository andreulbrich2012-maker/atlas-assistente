"""Linux: loginctl/GNOME ScreenSaver para travar, systemctl para suspender/desligar,
Mutter para apagar os monitores e ver há quanto tempo ninguém mexe."""
import logging
import re
import shutil
import subprocess

log = logging.getLogger("atlas.energia")


def _tem(p: str) -> bool:
    return shutil.which(p) is not None


def _rodar(cmd: list, tempo: float = 5.0) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


def bloquear_tela() -> bool:
    if _tem("loginctl"):
        if _rodar(["loginctl", "lock-session"], 5).returncode == 0:
            return True
    # serviço do systemd às vezes não tem sessão própria: pede direto ao GNOME
    if _tem("gdbus"):
        r = _rodar(["gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
                    "--object-path", "/org/gnome/ScreenSaver",
                    "--method", "org.gnome.ScreenSaver.Lock"], 5)
        if r.returncode == 0:
            return True
    return False


def tela_bloqueada():
    try:
        r = _rodar(["gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
                    "--object-path", "/org/gnome/ScreenSaver",
                    "--method", "org.gnome.ScreenSaver.GetActive"], 3)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return "true" in r.stdout


def desligamento(acao: str) -> str:
    if not _tem("systemctl"):
        return "sem"
    verbo = {"suspender": "suspend", "reiniciar": "reboot", "desligar": "poweroff"}[acao]
    return "ok" if _rodar(["systemctl", verbo], 10).returncode == 0 else "recusou"


def monitores_dormindo(dormir: bool) -> bool:
    try:
        r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.DisplayConfig",
                            "--object-path", "/org/gnome/Mutter/DisplayConfig", "--method",
                            "org.freedesktop.DBus.Properties.Set", "org.gnome.Mutter.DisplayConfig",
                            "PowerSaveMode", f"<int32 {3 if dormir else 0}>"],
                           capture_output=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def segundos_parado():
    try:
        r = _rodar(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
                    "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                    "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"], 3)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+)", (r.stdout or "").replace("uint64", ""))
    return int(m.group(1)) / 1000.0 if r.returncode == 0 and m else None
