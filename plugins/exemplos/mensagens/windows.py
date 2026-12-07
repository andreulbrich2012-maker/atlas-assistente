# SPDX-License-Identifier: GPL-3.0-or-later
"""Mensagens: o que é só do Windows (o app instalado pelo Menu Iniciar)."""
_NOMES = {"discord": "discord", "telegram": "telegram", "whatsapp": "whatsapp"}


def abrir_app(app: str) -> bool:
    from plataforma import apps
    alvo = _NOMES[app]
    for a in apps.listar_apps():
        if alvo in (a.get("nome") or "").lower():
            return apps.abrir_app(a)
    return False


def copiar(texto: str) -> bool:
    return False          # o principal já copiou pelo plataforma.janelas (CopiarArea)
