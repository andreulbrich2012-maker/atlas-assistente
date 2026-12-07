# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Amizade (o bichinho, níveis, conquistas).

O motor continua no núcleo (amizade/amizade.py): os pontos, os níveis, as conquistas e a tela da
central (hud/ilha/central.py) não mudam, e o banco de sempre continua valendo. Este plugin é o
DONO da ferramenta que o Haiku usa (como_esta_nossa_amizade), com a mesma descrição de antes:
amizade.ferramentas saiu do Registro do núcleo para não ficar em dobro.

Os acessórios que a amizade libera são escolhidos pelo plugin "visual" (Visual do bonequinho).
"""
from atlas_sdk import Plugin
from amizade import ferramentas as _f

plugin = Plugin()

for _ferr in _f.FERRAMENTAS:
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_ferr.funcao)
