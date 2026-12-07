"""Teclas do Atlas: acordar (Home) e modo privado (Super+Shift+M), ou as que a pessoa escolheu
nos Ajustes (preferencias.json "teclas").

Quem cadastra as teclas e o canal local (~/.atlas/atlas.sock no Linux) é a camada de
plataforma (plataforma/atalhos.py). No Linux (Wayland) quem escuta a tecla é o GNOME, que
roda `atlas.sh acordar`, que avisa o Atlas pelo canal; no Windows o próprio Atlas escuta.
"""
import logging

from config import ajustes
from plataforma import atalhos

log = logging.getLogger("atlas.atalho")

TECLA = atalhos.TECLA
TECLA_PRIVADO = atalhos.TECLA_PRIVADO


def teclas() -> dict:
    """As teclas de agora: {"acordar": "Home", "privado": "<Super><Shift>m"}."""
    return atalhos.teclas_escolhidas()


def nome_tecla(comando: str = "acordar") -> str:
    """"tecla Home", "Super+Shift+M"... para falar e mostrar."""
    t = atalhos.texto_tecla(teclas()[comando])
    return f"tecla {t}" if "+" not in t else t


class ServidorAtalho:
    """Escuta o canal e chama `ao_receber(comando)` para cada mensagem."""

    def __init__(self, ao_receber):
        self._servidor = atalhos.ServidorCanal(ajustes.SOQUETE, ao_receber)
        self.sock = self._servidor.sock


def enviar(comando="acordar") -> bool:
    return atalhos.enviar(ajustes.SOQUETE, comando)


def instalar_atalhos(ao_receber=None) -> str:
    """Cadastra (ou troca) as teclas do Atlas. Nunca levanta erro: o Atlas liga do mesmo jeito."""
    try:
        return atalhos.instalar_atalhos(ajustes.RAIZ, ao_receber, teclas())
    except Exception as e:
        log.warning("Teclas do Atlas não cadastradas (%s): use `atlas acordar`.", e)
        return "falhou"
