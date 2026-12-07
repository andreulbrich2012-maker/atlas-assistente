# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Escola (notas, agenda, provas, trabalhos, conteúdo do livro).

A leitura do portal da escola e do livro digital continua no núcleo (escola/), porque o aviso proativo
"quer que eu comece o trabalho X?" e a conferência depois da aula (escola/proativo.py) rodam
no agendador do Atlas. Este plugin é o DONO das ferramentas que o Haiku usa:
como_estao_minhas_notas, o_que_tem_na_escola, trabalhos_pendentes, comecar_trabalho,
conteudo_do_livro e provavel_conteudo. Mesmas descrições e parâmetros de antes (nada muda
para o Haiku); o núcleo não registra mais estas ferramentas (executor/registro.py).
"""
from atlas_sdk import Plugin
from escola import ferramentas as f

plugin = Plugin()

for _ferr in f.FERRAMENTAS:
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_ferr.funcao)
