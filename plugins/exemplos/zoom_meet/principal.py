# SPDX-License-Identifier: GPL-3.0-or-later
"""Zoom e Meet: entrar na reunião pelo link/código (sem login) e, com o Zoom conectado, os
resumos e gravações pelo servidor MCP oficial do Zoom ([mcp] do plugin.toml, opcional).

Só abre links de reunião (Meet, Zoom, Teams): nunca um endereço qualquer.
"""
from __future__ import annotations

import re
import time
import urllib.parse

from atlas_sdk import Plugin

plugin = Plugin()

HOSTS = ("meet.google.com", "zoom.us", "zoom.com", "teams.microsoft.com", "teams.live.com")
_LINK = re.compile(r"https://[^\s<>\"')]+", re.I)
_MEET = re.compile(r"\b([a-z]{3}-[a-z]{4}-[a-z]{3})\b", re.I)
_ZOOM_ID = re.compile(r"^\D*(\d[\d\s-]{7,13}\d)\D*$")


def _abrir(url: str):
    import webbrowser
    webbrowser.open(url)


abrir = _abrir          # os testes trocam


def _de_reuniao(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return url.lower().startswith("https://") and any(
        host == h or host.endswith("." + h) for h in HOSTS)


def link_de(texto: str) -> str:
    """O link de reunião dentro de um texto: link, código do Meet ou número do Zoom."""
    texto = (texto or "").strip()
    for achado in _LINK.findall(texto):
        achado = achado.rstrip(".,;")
        if _de_reuniao(achado):
            return achado
    m = _MEET.search(texto)
    if m:
        return f"https://meet.google.com/{m.group(1).lower()}"
    m = _ZOOM_ID.match(texto)
    if m:
        return f"https://zoom.us/j/{re.sub(r'\D', '', m.group(1))}"
    return ""


def _proxima_com_link(agora: float) -> tuple:
    """(texto, link) do compromisso de agora (de 15 min atrás até 1 h) que tem link."""
    try:
        from tempo import banco
        eventos = banco.pendentes(desde=agora - 15 * 60, ate=agora + 60 * 60)
    except Exception:       # noqa: BLE001 — sem banco, sem agenda
        return "", ""
    for e in eventos:
        if e.get("tipo") != "compromisso":
            continue
        link = link_de(str(e.get("texto") or ""))
        if link:
            return str(e.get("texto") or ""), link
    return "", ""


@plugin.ferramenta(
    descricao="Entra numa reunião do Google Meet, Zoom ou Teams: abre o link no navegador ou "
              "no app. Aceita o link, o código do Meet (abc-defg-hij) ou o número do Zoom. "
              "Sem nada, procura na agenda uma reunião com link começando agora.",
    parametros={"endereco": {"type": "string",
                             "description": "link, código do Meet ou número da reunião do Zoom"}},
    nivel="avisa")
def entrar_na_reuniao(endereco: str = ""):
    if endereco and endereco.strip():
        link = link_de(endereco)
        if not link:
            return ("Não reconheci esse link. Eu abro links do Meet, do Zoom e do Teams, "
                    "o código do Meet ou o número do Zoom.")
        abrir(link)
        return "Abrindo a reunião."
    texto, link = _proxima_com_link(time.time())
    if not link:
        return "Não achei reunião com link na agenda agora. Me fala o link ou o código."
    abrir(link)
    return f"Abrindo a reunião {texto}".strip() + "."


@plugin.ferramenta(
    descricao="Cria uma reunião nova do Google Meet agora (abre o Meet no navegador para "
              "começar e copiar o link).",
    nivel="avisa")
def nova_reuniao_meet():
    abrir("https://meet.google.com/new")
    return "Abri uma reunião nova do Meet no navegador."
