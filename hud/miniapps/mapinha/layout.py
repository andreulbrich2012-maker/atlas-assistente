"""Arruma as telas do modo estudo: o app do Claude (desktop) maximizado no monitor da ESQUERDA,
para o usuário pesquisar; o Ultron (mapinha) fica no da DIREITA (a janela do mapinha cuida dela).

Python puro: as janelas vêm da extensão do GNOME (executor/ferramentas/janelas.py), trocável
nos testes por uma API falsa com listar(), monitores() e chamar(metodo, *args).
Se o Claude não estiver aberto, abre (gtk-launch com.anthropic.Claude) e espera a janela
aparecer. `ainda()` diz se o modo estudo continua ligado: saiu do modo, não mexe mais em nada.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, Optional

log = logging.getLogger("atlas.mapinha")

APP_ID = "com.anthropic.Claude"
ESPERA_ABRIR = 25.0          # s esperando a janela do Claude aparecer depois de abrir
PASSO = 0.5


def e_claude(j: dict) -> bool:
    """A janela é do app do Claude desktop? (pelo app_id; não confunde com aba do navegador)"""
    app_id = (j.get("app_id") or "").removesuffix(".desktop").lower()
    if app_id == APP_ID.lower():
        return True
    return not app_id and (j.get("classe") or "").lower() in ("claude", APP_ID.lower())


def achar_claude(janelas: list) -> Optional[dict]:
    """A janela principal do Claude (a maior que não é diálogo; prefere a não minimizada)."""
    cands = [j for j in janelas or [] if e_claude(j)]
    if not cands:
        return None

    def area(j):
        v = j.get("visivel") or {}
        return (v.get("largura") or 0) * (v.get("altura") or 0)
    return sorted(cands, key=lambda j: (bool(j.get("minimizada")), -area(j)))[0]


def abrir_claude():
    """Abre o app Claude (o atalho dele: .desktop no Linux, Menu Iniciar no Windows)."""
    from executor.ferramentas import apps
    from plataforma import apps as plat_apps
    app = next((a for a in apps.listar_apps() if a["id"] == APP_ID), None) or apps.achar_app("claude")[0]
    if app:
        plat_apps.abrir_app(app)


class _ApiReal:
    def listar(self):
        from executor.ferramentas import janelas
        return janelas.listar()

    def monitores(self):
        from executor.ferramentas import janelas
        return janelas.monitores()

    def chamar(self, metodo, *args):
        from executor.ferramentas import janelas
        return janelas.chamar(metodo, *args)


def organizar_claude(ainda: Callable[[], bool] = lambda: True, api=None,
                     abrir: Callable[[], None] = abrir_claude,
                     dormir: Callable[[float], None] = time.sleep,
                     espera: float = ESPERA_ABRIR) -> str:
    """Põe o Claude maximizado no monitor da esquerda. Devolve o que fez (para o log/testes):
    'pronto', 'abriu', 'sem_monitor', 'sem_janela', 'saiu' ou 'erro'."""
    api = api or _ApiReal()
    try:
        mons = sorted(api.monitores() or [], key=lambda m: (m.get("x", 0), m.get("y", 0)))
        j = achar_claude(api.listar())
        abriu = False
        if j is None:
            if not ainda():
                return "saiu"
            log.info("Modo estudo: abrindo o Claude para pesquisar")
            abrir()
            abriu = True
            t = 0.0
            while j is None and t < espera:
                dormir(PASSO)
                t += PASSO
                if not ainda():
                    return "saiu"
                j = achar_claude(api.listar())
            if j is None:
                return "sem_janela"
        if not ainda():
            return "saiu"
        if j.get("minimizada"):
            api.chamar("Restaurar", j["id"])
        if len(mons) >= 2:
            esquerdo = mons[0]["indice"]
            if j.get("monitor") != esquerdo:
                api.chamar("MoverParaMonitor", j["id"], int(esquerdo))
        if not ainda():
            return "saiu"
        if not j.get("maximizada") or abriu:
            api.chamar("Maximizar", j["id"], True)       # maximiza e foca
        else:
            api.chamar("Focar", j["id"])
        if len(mons) < 2:
            return "sem_monitor"
        return "abriu" if abriu else "pronto"
    except Exception as e:                               # sem extensão, D-Bus fora...
        log.info("Modo estudo: não arrumei o Claude (%s)", e)
        return "erro"
