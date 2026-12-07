"""Mapinha do Atlas: "vamos conversar" (conversa livre) e "vamos estudar" (modo Ultron).

Uma janela só, em pixel art estilo 16-bit (quadro de 640x360 esticado no monitor; o mundo e a
física continuam em 320x180), tudo desenhado por código, com a gotinha andando sozinha.
  boneco.py      máquina de estados do bonequinho (Python puro, sem Qt)
  fase.py        fases procedurais (tilemap, semente): 8 mundos por bioma, 3 fases cada,
                 molas, slimes, lobos, morcegos e um mini-chefe com portão no fim do mundo
  jogo.py        física, IA que joga sozinha, vidas/fases e progresso em <DADOS>/mapinha.json
  arte.py        arte procedural com semente (numpy): céu, nuvens, montanhas, morros, terreno,
                 árvores, sprites; paleta fechada por tema; tudo pré-renderizado em cache
  biomas.py      parallax, enfeites e líquido dos biomas novos (deserto, praia, cogumelos,
                 vulcão, céu, pântano, castelo)
  criaturas.py   sprites dos bichos: slime, slime grande, rei slime, lobo, lobo alfa, morcego
  itens.py       espadinha (madeira/ferro/ouro) e rastro do golpe, mola, portão, partículas
  cena_jogo.py   desenho do joguinho (11 temas, parallax 4 camadas, bichos, espada, placar)
  acessorios.py  acessórios da gotinha desbloqueados pela amizade (Tamagotchi)
  cena.py        quadro 640x360: fonte 3x5, gotinha sombreada, HUD com moldura, cenário fixo
  janela.py      QWidget que escala o quadro sem suavização; timer só com a janela à vista
  posicao.py     em qual monitor abrir (foge do jogo/tela cheia do monitor direito)
  modo.py        o modo ativo (conversa/estudo), saída por frase e por 3 min de silêncio
  estudo.py      baralhos de flashcards com repetição espaçada em <DADOS>/estudos/
  quiz.py        ponte jogo <-> flashcards: pede questão, entende a resposta falada, placar
  cena_questao.py a questão A–D grande por cima do jogo (alta resolução, moldura pixel art)
  layout.py      modo estudo: o app do Claude maximizado no monitor esquerdo (Ultron no direito)
  ferramentas.py ControleModos + ferramentas do Haiku
"""
