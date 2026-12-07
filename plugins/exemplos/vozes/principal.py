# SPDX-License-Identifier: MIT
"""Plugin Vozes: troca a voz do Atlas na hora, sem reiniciar.

As vozes vêm do Edge (grátis, a mesma da Thalita). As "multilíngues" de outros países falam
português com o sotaque delas. A Piper roda no PC, sem internet.

Como troca: a voz em uso fica na Thalita (voz/thalita.py, ._nuvem). O plugin cria a voz nova
pelo mesmo caminho do núcleo (voz/provedores.py, com a Piper de reserva quando ela está
instalada) e põe no lugar. As vozes do Brasil também vão para as preferências (continuam
depois de desligar o plugin); as de fora só valem com o plugin ligado: ao desligar, o Atlas
volta para a voz das preferências.
"""
from __future__ import annotations

import gc
import logging
import threading

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
log = logging.getLogger("atlas.plugin.vozes")

# apelido: (voz do Edge ou "piper", nome falado, de onde)
VOZES = {
    "thalita": ("pt-BR-ThalitaMultilingualNeural", "Thalita", "do Brasil"),
    "francisca": ("pt-BR-FranciscaNeural", "Francisca", "do Brasil"),
    "antonio": ("pt-BR-AntonioNeural", "Antônio", "do Brasil"),
    "raquel": ("pt-PT-RaquelNeural", "Raquel", "de Portugal"),
    "duarte": ("pt-PT-DuarteNeural", "Duarte", "de Portugal"),
    "ava": ("en-US-AvaMultilingualNeural", "Ava", "com sotaque americano"),
    "andrew": ("en-US-AndrewMultilingualNeural", "Andrew", "com sotaque americano"),
    "emma": ("en-US-EmmaMultilingualNeural", "Emma", "com sotaque americano"),
    "brian": ("en-US-BrianMultilingualNeural", "Brian", "com sotaque americano"),
    "william": ("en-AU-WilliamMultilingualNeural", "William", "com sotaque australiano"),
    "giuseppe": ("it-IT-GiuseppeMultilingualNeural", "Giuseppe", "com sotaque italiano"),
    "hyunsu": ("ko-KR-HyunsuMultilingualNeural", "Hyunsu", "com sotaque coreano"),
    "piper": ("piper", "Piper", "do próprio PC, sem internet"),
}


# ------------------------------------------------------------------ ligação com o núcleo
# (os testes trocam estas três funções)

def thalitas() -> list:
    """As Thalitas vivas no processo (o núcleo cria uma só)."""
    try:
        from voz.thalita import Thalita
    except Exception:
        return []
    return [o for o in gc.get_objects() if isinstance(o, Thalita)]


def criar_voz(edge: str):
    """A voz pronta para falar, com a Piper de reserva quando ela está instalada."""
    from voz import provedores
    if edge == "piper":
        if not provedores.piper_pronta():
            raise RuntimeError("piper")
        return provedores.criar("piper")
    from voz.nuvem_edge import NuvemEdge
    principal = NuvemEdge(edge)
    principal.id_cache = edge                    # cache de frases separado por voz
    if provedores.piper_pronta():
        return provedores.VozComReserva(principal, provedores.VozPiper())
    return principal


def salvar_preferencia(edge: str):
    """Vozes do Brasil e a Piper ficam nas preferências do Atlas (valem sem o plugin)."""
    from config import primeiro_uso
    if edge == "piper":
        primeiro_uso.definir_voz("piper")
    elif edge in primeiro_uso.VOZES:
        primeiro_uso.definir_voz("edge", edge)


def _encerrar(velha):
    """Para o laço da voz do Edge que saiu (depois de 30 s, se uma frase ainda estiver saindo)."""
    for v in (velha, getattr(velha, "principal", None)):
        laco = getattr(v, "_laco", None)
        if laco is not None:
            t = threading.Timer(30, lambda laco=laco: laco.call_soon_threadsafe(laco.stop))
            t.daemon = True
            t.start()


def _por_no_lugar(nova, id_cache):
    import voz.thalita as mod
    for t in thalitas():
        velha, t._nuvem = getattr(t, "_nuvem", None), nova
        if velha is not None and velha is not nova:
            _encerrar(velha)
    mod._ID_VOZ = id_cache


def aplicar(apelido: str) -> bool:
    edge = VOZES[apelido][0]
    nova = criar_voz(edge)
    try:
        nova.aquecer()
    except Exception:
        pass
    _por_no_lugar(nova, getattr(nova, "id_cache", None) or edge)
    return True


# ------------------------------------------------------------------ eventos

@plugin.ao_ligar
def _ligar():
    escolhida = plugin.config.ler("voz") or plugin.configuracao("voz", "")
    if escolhida in VOZES and escolhida != "thalita":
        try:
            aplicar(escolhida)
        except Exception:
            log.warning("Vozes: não deu para pôr a voz %s ao ligar", escolhida)


@plugin.ao_mudar_configuracoes
def _mudou(novas: dict):
    v = novas.get("voz")
    if v in VOZES and v != plugin.config.ler("voz"):
        trocar_voz(v)


@plugin.ao_desligar
def _desligar():
    v = plugin.config.ler("voz")
    if v in VOZES and not VOZES[v][0].startswith(("pt-BR-", "piper")):
        try:
            _por_no_lugar(None, None)            # a Thalita recria a voz das preferências
        except Exception:
            pass


# ------------------------------------------------------------------ ferramentas

@plugin.ferramenta(
    descricao=("Troca a voz do Atlas na hora. Vozes: thalita, francisca (femininas do Brasil), "
               "antonio (masculina do Brasil), raquel e duarte (Portugal), e sotaques falando "
               "português: ava, emma, andrew e brian (americano), william (australiano), giuseppe "
               "(italiano), hyunsu (coreano); piper funciona sem internet. 'voltar para a voz "
               "normal' = thalita."),
    parametros={"voz": {"type": "string", "enum": list(VOZES)}},
    obrigatorios=["voz"], nivel="avisa", tempo_maximo=15)
def trocar_voz(voz: str) -> Resultado:
    if voz not in VOZES:
        return Resultado(False, "Essa voz eu não tenho. Quer ouvir a lista?")
    edge, nome, de_onde = VOZES[voz]
    try:
        aplicar(voz)
    except RuntimeError:
        return Resultado(False, "A Piper não está instalada. O ./instalar.sh baixa ela.")
    except Exception as e:
        log.warning("Vozes: falhou ao trocar para %s: %s", voz, e)
        return Resultado(False, "Não consegui trocar a voz agora.")
    plugin.config.salvar(voz=voz)
    try:
        salvar_preferencia(edge)
    except Exception:
        pass
    plugin.mostrar(f"🗣️ {nome}")
    return Resultado(True, f"Pronto, agora eu sou a voz {nome}, {de_onde}." if voz != "piper"
                     else "Pronto, agora uso a voz do próprio PC, que funciona sem internet.",
                     verificado=True)


@plugin.ferramenta(
    descricao="Diz quais vozes e sotaques o Atlas pode usar e qual está em uso.",
    nivel="livre")
def listar_vozes() -> Resultado:
    atual = plugin.config.ler("voz") or "thalita"
    brasil = ", ".join(VOZES[v][1] for v in ("thalita", "francisca", "antonio"))
    return Resultado(True, f"Do Brasil: {brasil}. De Portugal: Raquel e Duarte. Com sotaque: "
                           "americano, australiano, italiano e coreano. E a Piper, sem internet. "
                           f"Agora estou com a voz {VOZES.get(atual, VOZES['thalita'])[1]}.")
