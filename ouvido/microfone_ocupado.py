"""Outro programa está usando o microfone? (ex.: o ditado por voz do Claude, uma chamada)

Quando o usuário dita para outro programa, ele fala "o Atlas", "do Atlas"... e isso parece
"Ei, Atlas": o Atlas acordava sozinho e respondia uma conversa que não era com ele. Então,
enquanto outro programa grava do microfone, o "Ei, Atlas" não vale (a tecla Home vale sempre).

Quem sabe é a camada de plataforma (PipeWire no Linux, a lista de privacidade do microfone
no Windows), lida só na hora em que a palavra dispara: não custa nada no resto do tempo.
"""
import logging

from plataforma import sistema as plat_sistema

log = logging.getLogger("atlas.microfone")


def gravando_agora() -> list:
    """Nomes dos programas (fora o Atlas) com o microfone aberto e rodando."""
    try:
        return plat_sistema.microfone_em_uso()
    except Exception:
        return []


def outro_programa_ouvindo() -> bool:
    nomes = gravando_agora()
    if nomes:
        log.info("\"Ei, Atlas\" ignorado: o microfone está com %s", nomes[0][:60])
    return bool(nomes)
