# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Xadrez.

O tabuleiro, o motor, as animações do bonequinho e os comentários continuam no núcleo
(hud/miniapps/xadrez/): o ControleXadrez é criado na thread da tela pelo núcleo. Este plugin é o
DONO das ferramentas do Haiku (abrir_xadrez, jogar_lance, desfazer_lance, dica,
abandonar_partida, mudar_nivel_xadrez, fechar_xadrez), as mesmas de antes:
hud.miniapps.xadrez.ferramentas saiu do Registro do núcleo para não ficar em dobro.
Com o plugin desligado, o xadrez ainda abre pelo Modo festa (escolher_jogo).
"""
from atlas_sdk import Plugin
from hud.miniapps.xadrez import ferramentas as _f

plugin = Plugin()

for _ferr in _f.FERRAMENTAS:
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_ferr.funcao)
