"""Ferramenta "vou_sair" para o Haiku (LIVRE).

Pausa a música/vídeo (plataforma.audio), minimiza as janelas MENOS as do Atlas (as dele já ficam
de fora na extensão, e o Duet no Chrome do Atlas é poupado aqui), apaga a tela (janela preta em todos os monitores,
sem animação) e liga as 3 palmas: quando o usuário voltar e bater 3 palmas, roda a
animação da chegada. Tecla Home ou "Ei, Atlas" desfazem a tela preta sem animação.
O ControleChegada é criado pelo núcleo na thread da tela.
"""
import logging
import threading

from executor.contrato import Ferramenta, Nivel, Resultado
from plataforma import audio as plat_audio

log = logging.getLogger("atlas.chegada")

# Configurações do plugin obrigatório "rotinas" (plugins/exemplos/rotinas), que é o dono
# destas ferramentas. Os padrões são o jeito de sempre.
AJUSTES = {"minimizar_ao_sair": True, "pausar_tv_ao_dormir": True}


def definir(**novos) -> None:
    for chave, valor in novos.items():
        if chave in AJUSTES and isinstance(valor, bool):
            AJUSTES[chave] = valor


def pausar_midia():
    if plat_audio.tem_midia():
        try:
            plat_audio.midia("pause", todos=True)
        except Exception:
            pass


def _do_atlas(j: dict) -> bool:
    """O Duet (Claude no Chrome do Atlas) é o Atlas também: não minimiza."""
    return "duet" in (j.get("titulo") or "").lower()


def minimizar_janelas() -> int:
    """Minimiza tudo menos o Atlas. Sem a extensão, só segue."""
    try:
        from executor.ferramentas.janelas import guardar_e_minimizar
        return len(guardar_e_minimizar(poupar=_do_atlas))
    except Exception as e:      # noqa: BLE001 — sem extensão a saída continua igual
        log.info("Não minimizei as janelas na saída: %s", e)
        return 0


def vou_sair() -> Resultado:
    from hud.chegada.controle import controle
    c = controle()
    if c is None:
        return Resultado(False, "A rotina de saída não está ligada agora.")
    if c.fora_de_casa:
        return Resultado(True, "A tela já está apagada, esperando as palmas.", verificado=True)
    pausar_midia()
    if AJUSTES["minimizar_ao_sair"]:
        minimizar_janelas()
    c.sair()
    return Resultado(True, "Tela apagada e palmas ligadas. Responda só: "
                           "'Até mais. Bate três palmas quando voltar.'",
                     verificado=c.fora_de_casa)


def _pausar_tv_quieto():
    """TV tocando: pausa (como o protocolo do relógio). TV desligada: só desiste."""
    try:
        from types import SimpleNamespace
        from celular import protocolos
        from executor import registro
        if registro._atual is not None:
            protocolos._pausar_tv(SimpleNamespace(haiku=SimpleNamespace(registro=registro._atual)))
    except Exception as e:      # noqa: BLE001
        log.info("Não pausei a TV no vou_dormir: %s", e)


def vou_dormir() -> Resultado:
    """A mesma rotina do Dormir do relógio, para quando ele pede de outro jeito por voz."""
    from hud.chegada.controle import controle
    c = controle()
    if c is None:
        return Resultado(False, "A rotina de dormir não está ligada agora.")
    if c.fora_de_casa:
        return Resultado(True, "As telas já estão apagadas.", verificado=True)
    pausar_midia()
    # a TV desligada faz a pausa esperar ~10 s: vai em paralelo, as telas apagam já
    if AJUSTES["pausar_tv_ao_dormir"]:
        threading.Thread(target=_pausar_tv_quieto, daemon=True, name="dormir-tv").start()
    c.dormir_tela()
    from config import ajustes
    return Resultado(True, f"Telas apagadas. Responda só: 'Boa noite{ajustes.vocativo()}. Dorme bem.'",
                     verificado=c.fora_de_casa)


def cheguei_em_casa() -> Resultado:
    from hud.chegada.controle import controle
    c = controle()
    if c is None:
        return Resultado(False, "A chegada não está ligada agora.")
    if c.animando:
        return Resultado(True, "A chegada já está rodando. Não diga nada.", verificado=True)
    ok = c.acordar_da_noite() if c.de_noite else c.chegar_agora()
    return Resultado(ok, "Animação da chegada rodando; ela mesma dá as boas-vindas. Não diga nada."
                     if ok else "Não consegui começar a chegada.", verificado=ok)


FERRAMENTAS = [
    Ferramenta(
        nome="cheguei_em_casa",
        descricao="Use quando o usuário disser que chegou ou voltou ('cheguei', 'voltei', 'tô em "
                  "casa', 'bom dia' quando as telas estão apagadas): roda a animação da chegada "
                  "com a música no PC (a mesma das 3 palmas).",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=cheguei_em_casa, tempo_maximo=6, tags=["rotina"]),
    Ferramenta(
        nome="vou_dormir",
        descricao="Use quando o usuário disser que vai dormir ou deitar, a QUALQUER hora e de qualquer "
                  "jeito ('boa noite', 'boa noite, Atlas', 'tô indo capotar', 'vou tirar um cochilo'): "
                  "pausa música e TV e apaga as telas; 3 palmas fortes acordam com a animação. "
                  "Não use só quando o 'boa noite' vem com outra conversa ('boa noite, tudo bem?').",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=vou_dormir, tempo_maximo=8, tags=["rotina"]),
    Ferramenta(
        nome="vou_sair",
        descricao="Use SÓ quando o usuário disser claramente que vai sair (de casa, do quarto: "
                  "'vou sair', 'tô saindo', 'já volto', 'fui'): pausa a música, apaga a tela e "
                  "espera 3 palmas na volta. Um 'tchau', 'até mais' ou 'valeu' sozinho NÃO é sair "
                  "(é só fim de conversa: responda curto e pronto). Na dúvida, não chame.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=vou_sair, tempo_maximo=6, tags=["rotina"]),
]
