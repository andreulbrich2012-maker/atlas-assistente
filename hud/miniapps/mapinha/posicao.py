"""Em qual monitor abrir o mapinha (Python puro; as janelas vêm da extensão do GNOME).

Regra (supõe que os jogos ficam no monitor direito):
  1. janela em tela cheia ou jogo no monitor direito  -> esquerdo
  2. senão, o monitor que NÃO tem a janela em foco
  3. sem dica nenhuma                                  -> esquerdo
"""
from __future__ import annotations

import re

from typing import Optional

# pedaços do nome do app/título que indicam jogo
JOGOS = re.compile(r"\b(steam|steam_app_\d+|minecraft|roblox|sober|lutris|heroic|gamescope|retroarch|"
                   r"epic games|battle\.net|riot client|valorant|league of legends|fortnite|"
                   r"counter-strike|cs2|dota 2|genshin|osu!?)\b", re.I)


def ordem_dos_monitores(monitores: list) -> list:
    """Índices dos monitores da esquerda para a direita."""
    return [m["indice"] for m in sorted(monitores, key=lambda m: (m.get("x", 0), m.get("y", 0)))]


def e_jogo(janela: dict) -> bool:
    texto = " ".join(str(janela.get(k, "")) for k in ("app", "app_id", "classe", "titulo")).lower()
    return bool(JOGOS.search(texto))


def _retangulo(j: dict) -> Optional[tuple]:
    """(x, y, largura, altura) da janela sem a sombra ("visivel" da extensão), se veio."""
    v = j.get("visivel")
    if isinstance(v, dict) and v.get("largura") and v.get("altura"):
        return (v.get("x", 0), v.get("y", 0), v["largura"], v["altura"])
    return None


def monitor_da_janela(j: dict, monitores: list):
    """Monitor pelo centro da janela (x/y da extensão); sem retângulo, o campo monitor."""
    r = _retangulo(j)
    if r is not None:
        cx, cy = r[0] + r[2] / 2, r[1] + r[3] / 2
        for m in monitores:
            if m.get("largura") and m.get("altura") and \
                    m.get("x", 0) <= cx < m["x"] + m["largura"] and m.get("y", 0) <= cy < m.get("y", 0) + m["altura"]:
                return m["indice"]
    return j.get("monitor")


def cobre_o_monitor(j: dict, m: dict) -> bool:
    """Janela sem borda do tamanho do monitor (jogo em "tela cheia sem bordas"; maximizada não conta)."""
    r = _retangulo(j)
    if r is None or j.get("maximizada") or not m.get("largura") or not m.get("altura"):
        return False
    return r[2] * r[3] >= 0.9 * m["largura"] * m["altura"]


def escolher_lado(janelas: list, monitores: list) -> str:
    """'esquerdo' ou 'direito' (com um monitor só, sempre 'esquerdo' = o único)."""
    ordem = ordem_dos_monitores(monitores or [])
    if len(ordem) < 2:
        return "esquerdo"
    esquerdo, direito = ordem[0], ordem[-1]
    m_direito = next(m for m in monitores if m["indice"] == direito)
    visiveis = [j for j in janelas or [] if not j.get("minimizada")]
    onde = {id(j): monitor_da_janela(j, monitores) for j in visiveis}
    no_direito = [j for j in visiveis if onde[id(j)] == direito]
    if any(j.get("tela_cheia") or e_jogo(j) or cobre_o_monitor(j, m_direito) for j in no_direito):
        return "esquerdo"
    if m_direito.get("tela_cheia"):            # monitor inteiro marcado como em tela cheia
        return "esquerdo"
    foco = next((j for j in visiveis if j.get("em_foco")), None)
    if foco is not None:
        if onde[id(foco)] == esquerdo:
            return "direito"
        if onde[id(foco)] == direito:
            return "esquerdo"
    return "esquerdo"


def tela_do_lado(telas: list, lado: str) -> Optional[object]:
    """Das telas do Qt (QScreen), a da esquerda ou a da direita pela posição x."""
    if not telas:
        return None
    ordem = sorted(telas, key=lambda t: (t.geometry().x(), t.geometry().y()))
    return ordem[-1] if lado == "direito" else ordem[0]


def lado_agora() -> str:
    """Pergunta à extensão do GNOME (bloqueia pouco). Sem extensão: esquerdo."""
    try:
        from executor.ferramentas import janelas
        return escolher_lado(janelas.listar(), janelas.monitores())
    except Exception:
        return "esquerdo"


def ocupar_monitor(janela, g, fixo: bool = False, tela_cheia: bool = False):
    """Faz a janela ocupar o monitor da área g (QRect); tela_cheia: tela cheia de verdade
    (some a barra do GNOME).

    No GNOME (XWayland), uma janela do tamanho do monitor que nasce ou é movida para outro
    monitor é jogada para o da esquerda, ignorando a posição pedida. Então ela vai primeiro
    com metade do tamanho para o lugar certo e só cresce (ou entra em tela cheia) depois."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication

    def cheio():
        if tela_cheia:
            janela.showFullScreen()
            return
        if fixo:
            janela.setFixedSize(g.width(), g.height())
        janela.setGeometry(g)

    no_lugar = janela.isVisible() and janela.geometry() == g and \
        (janela.isFullScreen() == tela_cheia)
    if QGuiApplication.platformName() != "xcb":
        if tela_cheia:
            janela.setGeometry(g)          # testes (offscreen): o tamanho final direto
        else:
            cheio()
        return
    if no_lugar:
        return
    if janela.isFullScreen():
        janela.showNormal()
    janela.setMinimumSize(0, 0)
    janela.setMaximumSize(16777215, 16777215)
    janela.setGeometry(g.x(), g.y(), g.width() // 2, g.height() // 2)
    # se ainda não apareceu, quem chamou dá show() agora; cresce logo depois
    QTimer.singleShot(300, lambda: janela.isVisible() and cheio())
