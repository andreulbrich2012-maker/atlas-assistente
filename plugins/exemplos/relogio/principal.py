# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Relógio (app Wear OS do Atlas).

O relógio fala com o mesmo servidor do celular (celular/servidor.py, núcleo) e os atalhos de
um toque estão em celular/protocolos.py. Parear e tirar aparelhos são ferramentas do plugin
"celular" (o QR serve para os dois). Este plugin manda recados para o pulso e decide se os
avisos do Atlas vibram no relógio.
"""
from atlas_sdk import Plugin, Resultado

plugin = Plugin()

SEM_SERVIDOR = "O servidor do celular e do relógio não está ligado agora."
SEM_RELOGIO = "O relógio não está conectado ao Atlas agora."


def _servidor():
    from celular.servidor import servidor_atual
    return servidor_atual()


@plugin.ferramenta(
    descricao="Manda um recado curto para o relógio da pessoa (ele vibra e mostra). Use em "
              "'manda pro meu relógio...', 'faz o relógio vibrar', 'me lembra no pulso'.",
    parametros={"texto": {"type": "string", "description": "O recado, curto (até 120 letras)."}})
def mandar_no_relogio(texto: str = "") -> Resultado:
    s = _servidor()
    if s is None:
        return Resultado(False, SEM_SERVIDOR)
    texto = (texto or "").strip()[:120] or "⌚ O Atlas está chamando."
    if not s.aviso(texto, so="relogio"):
        return Resultado(False, SEM_RELOGIO)
    return Resultado(True, "Mandei para o relógio.")


@plugin.ferramenta(descricao="Diz se o relógio da pessoa está conectado ao Atlas agora.")
def relogio_conectado() -> Resultado:
    s = _servidor()
    if s is None:
        return Resultado(False, SEM_SERVIDOR)
    n = s.eventos.conectados_tipo("relogio")
    pareados = [a for a in s.aparelhos.listar() if a.get("aparelho") == "relogio"]
    if n:
        return Resultado(True, "O relógio está conectado.")
    if not pareados:
        return Resultado(True, "Nenhum relógio pareado. Peça para parear o relógio que eu mostro o QR.")
    return Resultado(True, "O relógio está pareado, mas não está conectado agora.",
                     dados={"visto": pareados[0].get("visto")})


def _aplicar(config: dict):
    from celular import servidor
    servidor.AVISOS_NO_RELOGIO = bool(config.get("avisos_no_relogio", True))


@plugin.ao_ligar
def ligar():
    _aplicar(plugin.configuracoes)


@plugin.ao_mudar_configuracoes
def mudou(novas: dict):
    _aplicar(novas)


@plugin.ao_desligar
def desligar():
    _aplicar({})
