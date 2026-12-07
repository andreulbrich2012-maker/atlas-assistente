# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Modo estudo (Ultron, flashcards, quiz no jogo, revisão espaçada).

A tela (o mapinha em hud/miniapps/mapinha) continua no núcleo: o ControleModos nasce na thread
da interface e o modo conversa livre ("vamos conversar") usa a mesma janela. Este plugin é o
DONO das ferramentas do estudo (FERRAMENTAS_ESTUDO: vamos_estudar, sair_modo_estudo,
criar_flashcards, revisar_flashcards, marcar_card, virar_card, proximo_card,
responder_questao, modo_jogo_estudo, mostrar_cards, listar_flashcards), com as mesmas
descrições e parâmetros de antes. Os baralhos continuam em <DADOS>/estudo.
"""
from atlas_sdk import Plugin
from hud.miniapps.mapinha import ferramentas as f

plugin = Plugin()

for _ferr in f.FERRAMENTAS_ESTUDO:
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_ferr.funcao)


@plugin.ao_desligar
def desligar():
    """Desligou no meio do estudo: fecha o Ultron para não ficar uma tela sem ferramentas."""
    controle = f._controle
    if controle is not None and controle.modo.nome == "estudo":
        controle.sair("pediu")
