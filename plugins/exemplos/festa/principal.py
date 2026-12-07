# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Festa (modo festa e joguinhos).

A tela, os jogos e o comentarista continuam no núcleo (hud/miniapps/festa/): o ControleFesta é
criado na thread da tela pelo núcleo. Este plugin é o DONO das ferramentas do Haiku
(abrir_modo_festa, escolher_jogo, jogar_na_festa, revanche_festa, mudar_nivel_festa,
voltar_ao_hub, conferir_stop, sair_modo_festa), as mesmas de antes:
hud.miniapps.festa.ferramentas saiu do Registro do núcleo para não ficar em dobro.
"""
from atlas_sdk import Plugin
from hud.miniapps.festa import ferramentas as _f

plugin = Plugin()

for _ferr in _f.FERRAMENTAS:
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_ferr.funcao)
