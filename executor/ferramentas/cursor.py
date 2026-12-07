"""O "mouse do Atlas": a gotinha branca de olhinhos que vai, com jeito de mão, até onde o Atlas
vai clicar. É SÓ VISUAL: quem desenha é a extensão do GNOME (config/gnome-extensao/
atlas-ilha@atlas/cursor.js), por cima de tudo e sem pegar clique; o ponteiro do usuário nunca
se mexe e nenhum evento de mouse é injetado aqui.

    segundos = cursor.ir(x, y)        # coordenadas globais da tela, em pixels lógicos
    time.sleep(segundos)              # ... e só então o clique de verdade (outra ferramenta)

Fala com a extensão pelo mesmo D-Bus das janelas (com.atlas.Ilha, métodos CursorIr e
CursorEsconder). Se a extensão não está no ar (ou é a versão antiga, de antes do cursor),
devolve 0 e segue a vida: o Atlas clica sem a animação.
"""
import logging

from executor.ferramentas import janelas

log = logging.getLogger("atlas.cursor")

MAXIMO = 0xFFFF_FFFF        # 'u' do D-Bus


def _int32(v) -> int:
    return max(-2**31, min(2**31 - 1, int(round(v))))


def ir(x, y, clicar: bool = True) -> float:
    """Leva a gotinha até (x, y); com clicar, ela faz a apertadinha no fim.

    Devolve quantos segundos a animação leva (movimento + clique) para quem vai clicar de
    verdade esperar; 0.0 se a extensão não respondeu (nunca levanta erro)."""
    try:
        ms = janelas.chamar("CursorIr", _int32(x), _int32(y), bool(clicar))
    except Exception as e:      # sem extensão, sem barramento, sem PySide6...
        log.debug("cursor do Atlas indisponível: %s", e)
        return 0.0
    try:
        ms = int(ms)
    except (TypeError, ValueError):
        return 0.0
    if ms < 0 or ms > MAXIMO:
        return 0.0
    return ms / 1000.0


def esconder() -> None:
    """Some com a gotinha agora (sem esperar os ~2 s parada). Nunca levanta erro."""
    try:
        janelas.chamar("CursorEsconder")
    except Exception as e:
        log.debug("cursor do Atlas indisponível: %s", e)
