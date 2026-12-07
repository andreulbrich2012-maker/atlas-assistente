"""Coisas do sistema para plugins, iguais no Linux, no Windows e no Mac (licença MIT, como o SDK).

Use isto em vez de chamar xdg-open, xdg-user-dir, gio trash ou nice direto: assim o plugin
funciona nos três sistemas sem mudar nada.

    from atlas_sdk import sistema
    sistema.abrir("https://...")              # navegador, arquivo ou pasta no programa padrão
    sistema.pasta("PICTURES", "Imagens")       # ~/Imagens (ou a pasta de imagens do Windows)
    sistema.lixeira(caminho)                   # manda para a lixeira (dá para voltar)
    sistema.fila_pesada(["ffmpeg", ...])       # um pesado por vez, prioridade baixa
    subprocess.Popen(cmd, **sistema.destacado())   # programa que segue vivo sozinho
    sistema.gsettings("get", "org.gnome.desktop.interface", "color-scheme")
                                               # tema, fundo, acessibilidade (no Windows também)

Por baixo chama a camada plataforma/ do Atlas (plataforma/linux, plataforma/windows e
plataforma/mac).
"""
from __future__ import annotations

import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")
MAC = sys.platform == "darwin"

__all__ = ["WINDOWS", "LINUX", "MAC", "abrir", "pasta", "lixeira", "esvaziar_lixeira",
           "prioridade_baixa", "fila_pesada", "destacado", "gsettings", "travar_tela", "tela_travada",
           "segundos_parado"]


def _sis():
    from plataforma import sistema
    return sistema


def abrir(alvo) -> bool:
    """Abre um site, arquivo ou pasta no programa padrão, sem prender o Atlas."""
    return _sis().abrir(str(alvo))


def pasta(chave: str, padrao: str) -> Path:
    """Pasta do usuário pela chave do XDG (DESKTOP, DOCUMENTS, DOWNLOAD, MUSIC, PICTURES,
    VIDEOS...). Se o sistema não souber, ~/<padrao>."""
    try:
        p = _sis().pasta_usuario(chave)
    except Exception:          # noqa: BLE001
        p = None
    p = Path(p) if p else None
    if p and p.is_absolute() and p != Path.home():
        return p
    return Path.home() / padrao


def lixeira(caminho) -> bool:
    """Manda para a lixeira (dá para voltar). True se foi."""
    return _sis().lixeira_mover(Path(caminho))


def esvaziar_lixeira(tempo: float = 60) -> bool:
    """Esvazia a lixeira de vez (só com a pessoa pedindo)."""
    return _sis().lixeira_esvaziar(tempo)


def prioridade_baixa(cmd: list, nivel: int = 19) -> list:
    """O comando rodando com prioridade baixa (no Linux, nice; no Windows, junte
    **destacado() ou as opções do Popen da plataforma)."""
    return _sis().prioridade_baixa(list(cmd), nivel)


def fila_pesada(cmd: list) -> list:
    """Coisa pesada (ffmpeg, IA local) passa pela fila do PC: uma por vez, prioridade baixa."""
    return _sis().fila_pesada(list(cmd))


def destacado() -> dict:
    """Opções do subprocess.Popen para um programa que segue vivo sozinho (sem janela preta
    no Windows, sessão própria no Linux)."""
    return _sis().opcoes_destacado()


def gsettings(*args: str) -> tuple:
    """Configurações da área de trabalho no formato do gsettings: (ok, saída). No Linux é o
    gsettings de verdade; no Windows as chaves de tema, papel de parede, acessibilidade e
    notificações viram as do Windows (plataforma/windows/configuracoes.py)."""
    from plataforma import configuracoes
    return configuracoes.gsettings(*args)


def travar_tela() -> bool:
    """Trava a tela (precisa da senha para voltar). True se travou."""
    from plataforma import energia
    return energia.bloquear_tela()


def tela_travada():
    """True/False, ou None se não dá para saber."""
    from plataforma import energia
    return energia.tela_bloqueada()


def segundos_parado():
    """Há quantos segundos ninguém mexe no mouse/teclado (None se não dá para saber)."""
    from plataforma import energia
    return energia.segundos_parado()
