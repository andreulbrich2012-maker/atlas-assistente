# SPDX-License-Identifier: GPL-3.0-or-later
"""Mensagens: o que é só do Linux (Flatpak, wl-copy/xclip)."""
import shutil
import subprocess

from atlas_sdk import sistema

_CANDIDATOS = {"discord": [["discord"], ["flatpak", "run", "com.discordapp.Discord"]],
              "telegram": [["telegram-desktop"], ["flatpak", "run", "org.telegram.desktop"]],
              "whatsapp": []}


def _tem_flatpak(app_id: str) -> bool:
    try:
        r = subprocess.run(["flatpak", "info", app_id], capture_output=True, timeout=5)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def abrir_app(app: str) -> bool:
    for cmd in _CANDIDATOS[app]:
        if shutil.which(cmd[0]) and (cmd[0] != "flatpak" or _tem_flatpak(cmd[2])):
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, **sistema.destacado())
            return True
    return False


def copiar(texto: str) -> bool:
    """Área de transferência sem a extensão do GNOME (Wayland ou X)."""
    for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=texto, text=True, timeout=5)
                return True
            except (OSError, subprocess.TimeoutExpired):
                pass
    return False
