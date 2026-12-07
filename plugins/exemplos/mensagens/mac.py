# SPDX-License-Identifier: GPL-3.0-or-later
"""Mensagens: o que é só do Mac (o app em /Applications e o pbcopy)."""
import subprocess

_NOMES = {"discord": "discord", "telegram": "telegram", "whatsapp": "whatsapp"}


def abrir_app(app: str) -> bool:
    from plataforma import apps
    alvo = _NOMES[app]
    for a in apps.listar_apps():
        if alvo in (a.get("nome") or "").lower():
            return apps.abrir_app(a)
    return False


def copiar(texto: str) -> bool:
    try:
        return subprocess.run(["pbcopy"], input=texto, text=True, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
