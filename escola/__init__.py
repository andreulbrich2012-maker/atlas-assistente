"""Escola: portal do aluno GVdasa (notas, agenda, programação de aula), se configurado, e livros.

portal.py      lê o portal pelo Chrome do Atlas (fetch na API JSON dentro da página) + cache;
               só com ESCOLA_PORTAL no .env (sem ele, nada é lido)
memoria_escola grava escola/*.md na memória (professores, períodos, notas, trabalhos)
proativo.py    verificação 1x por dia, itens do resumo da manhã, oferta de começar trabalho
livros.py      sumário dos livros guardado (escola/livros/<matéria>.md) e conteúdo provável
ferramentas.py ferramentas do Haiku
"""
