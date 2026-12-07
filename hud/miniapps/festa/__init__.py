"""Modo festa: tela de joguinhos contra o Atlas num monitor + o mapinha da conversa no outro.

  base.py        Jogo (regras + desenho), Evento, HUMANO/ATLAS/EMPATE, Invalido
  ia.py          níveis (fácil erra de propósito), pausa do lance, alfa-beta genérico com prazo
  pintura.py     cores, fontes (Fredoka em fontes/ + Inter), peças com volume, sombras, textura, curvas
  cartas.py      cartas desenhadas (naipes, cartas coloridas, baralho do truco, verso com a gotinha) e o feltro
  icones.py      a ilustração de cada jogo no card do hub (QPainter, com animaçãozinha no hover)
  jogos/         um módulo por jogo (regras + IA local + desenho + clique)
  catalogo.py    lista dos jogos, categorias do hub e apelidos falados ("vamos de damas")
  hub.py         a tela inicial com categorias, cards e rolagem
  janela.py      QWidget sem borda no monitor da DIREITA; timer de 60 fps só enquanto anima
  frases.py      comentários curtos locais (o Haiku comenta quando o usuário fala)
  ferramentas.py ControleFesta + ferramentas do Haiku (abrir_modo_festa, escolher_jogo...)

O Atlas nunca chama o Haiku para decidir lance: a IA de cada jogo é local e barata.
O xadrez não mora aqui: o card do hub só chama o miniapp hud/miniapps/xadrez.
"""
