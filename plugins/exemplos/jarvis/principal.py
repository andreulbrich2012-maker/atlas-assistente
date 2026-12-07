# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: tema Jarvis. Liga e o Atlas vira o Jarvis inteiro; desliga e volta.

- Chamado: "Ei, Jarvis" (modelos/ei_jarvis.onnx, treinado aqui; até existir, o "Hey Jarvis"
  que vem no openWakeWord, só com pronúncia em inglês) no lugar do "Ei, Atlas".
- Visual: a esfera animada do começo do Atlas (o orbe) aparece na conversa; a ilha some.
  Isso fica no núcleo (config/tema.py); aqui só se pede o tema.
- Nome: "Atlas" vira "Jarvis" no prompt e nos textos.
- Jeito: mordomo educado, calmo e com humor seco (dá para desligar).
- Voz: masculina, escolhida na configuração (volta a de antes ao desligar).
"""
import gc
import logging
import re
import threading

from atlas_sdk import Plugin

plugin = Plugin()
log = logging.getLogger("atlas.plugin.jarvis")

_ATLAS = re.compile(r"\bAtlas\b")
VOZES = {
    "antonio": "pt-BR-AntonioNeural",
    "duarte": "pt-PT-DuarteNeural",
    "brian": "en-US-BrianMultilingualNeural",
    "william": "en-AU-WilliamMultilingualNeural",
}
MORDOMO = (
    "\n\nVocê é o Jarvis: um mordomo digital educado, calmo e eficiente, com humor seco e "
    "discreto. Chame a pessoa de \"senhor\" ou \"senhora\" de vez em quando (não em toda frase). "
    "Continue curto: uma ou duas frases.")


# ---------------------------------------------------------------- tema (núcleo)

def mudar_tema(nome: str) -> bool:
    """O núcleo troca chamado, orbe e ilha (os testes trocam esta função)."""
    from config import tema
    return tema.mudar(nome)


# ---------------------------------------------------------------- voz

def thalitas() -> list:
    try:
        from voz.thalita import Thalita
    except Exception:
        return []
    return [o for o in gc.get_objects() if isinstance(o, Thalita)]


def _encerrar(velha):
    for v in (velha, getattr(velha, "principal", None)):
        laco = getattr(v, "_laco", None)
        if laco is not None:
            t = threading.Timer(30, lambda laco=laco: laco.call_soon_threadsafe(laco.stop))
            t.daemon = True
            t.start()


def por_voz(edge):
    """Põe a voz do Edge `edge` na Thalita; None = a Thalita recria a voz das preferências."""
    import voz.thalita as mod
    nova = None
    if edge:
        from voz import provedores
        from voz.nuvem_edge import NuvemEdge
        nova = NuvemEdge(edge)
        nova.id_cache = edge
        if provedores.piper_pronta():
            nova = provedores.VozComReserva(nova, provedores.VozPiper())
        try:
            nova.aquecer()
        except Exception:
            pass
    for t in thalitas():
        velha, t._nuvem = getattr(t, "_nuvem", None), nova
        if velha is not None and velha is not nova:
            _encerrar(velha)
    mod._ID_VOZ = edge


def _voz_escolhida():
    return VOZES.get(plugin.configuracao("voz", "antonio"))


def _aplicar_voz():
    edge = _voz_escolhida()
    if edge:
        try:
            por_voz(edge)
        except Exception:
            log.warning("Jarvis: não deu para pôr a voz %s", edge)


# ---------------------------------------------------------------- eventos

@plugin.ao_ligar
def ligou():
    mudar_tema("jarvis")
    _aplicar_voz()


@plugin.ao_desligar
def desligou():
    mudar_tema("atlas")
    if _voz_escolhida():
        try:
            por_voz(None)
        except Exception:
            pass


@plugin.ao_mudar_configuracoes
def mudou(novas: dict):
    if "voz" in novas:
        if _voz_escolhida():
            _aplicar_voz()
        else:
            try:
                por_voz(None)
            except Exception:
                pass


# ---------------------------------------------------------------- nome e jeito

@plugin.filtro("prompt")
def no_prompt(texto: str) -> str:
    texto = _ATLAS.sub("Jarvis", texto)
    if plugin.configuracao("mordomo", True):
        texto += MORDOMO
    return texto


@plugin.filtro("texto")
def nos_textos(texto: str) -> str:
    return _ATLAS.sub("Jarvis", texto)
