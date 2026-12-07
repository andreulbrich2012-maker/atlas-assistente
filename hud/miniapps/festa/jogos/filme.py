"""Qual é o filme (ou a música)? Só com dicas em texto escritas aqui (nada de áudio, trecho de
letra ou fala copiada).

Corrida de 8 rodadas: as dicas aparecem uma a uma (o usuário pede "próxima dica" ou o tempo
corre: o Atlas também avança a dica quando ainda não sabe). Quatro opções na tela; o Atlas
responde depois de N dicas (fácil 4, médio 3, difícil 2) e pode errar. Quem acerta primeiro
pontua; quem erra fica fora da rodada. jogo.rodada muda a cada rodada: resposta velha do
Atlas (calculada antes do usuário acertar) não vale.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo
from hud.miniapps.festa.ia import sem_acento

# (tipo, título, dicas da mais difícil para a mais fácil)
ITENS = [
    ("filme", "O Rei Leão", ["Animação de 1994", "Savana africana", "Um filhote perde o pai e foge",
                             "Um leãozinho chamado Simba"]),
    ("filme", "Titanic", ["Ganhou 11 Oscars", "Romance entre classes sociais", "Um navio em 1912",
                          "Um iceberg no caminho"]),
    ("filme", "Toy Story", ["Primeiro longa todo feito em computador", "Os brinquedos ganham vida",
                            "Um cowboy com ciúme", "Woody e Buzz"]),
    ("filme", "Procurando Nemo", ["Animação no oceano", "Um pai muito preocupado",
                                  "Uma peixinha esquecida ajuda", "Um peixe-palhaço perdido"]),
    ("filme", "Cidade de Deus", ["Filme brasileiro de 2002", "Uma comunidade no Rio de Janeiro",
                                 "Um garoto que quer ser fotógrafo", "Buscapé narra a história"]),
    ("filme", "Central do Brasil", ["Fernanda Montenegro indicada ao Oscar",
                                    "Uma mulher escreve cartas na estação", "Viagem ao sertão",
                                    "Um menino procura o pai"]),
    ("filme", "Matrix", ["Ficção de 1999", "Câmera lenta em volta dos tiros",
                         "Pílula azul ou vermelha", "Neo descobre que vive numa simulação"]),
    ("filme", "Jurassic Park", ["Baseado em livro de Michael Crichton", "Uma ilha com um parque",
                                "DNA tirado de um mosquito no âmbar", "Dinossauros soltos"]),
    ("filme", "De Volta para o Futuro", ["Anos 80", "Um cientista maluco e um adolescente",
                                         "Um carro esportivo vira máquina", "Marty McFly viaja no tempo"]),
    ("filme", "Frozen", ["Animação musical da Disney", "Duas irmãs princesas",
                         "Um boneco de neve que adora o verão", "Elsa congela o reino"]),
    ("filme", "Harry Potter e a Pedra Filosofal", ["Baseado em livro britânico",
                                                    "Uma carta chega por coruja",
                                                    "Uma escola de magia", "Um menino com cicatriz de raio"]),
    ("filme", "O Senhor dos Anéis", ["Filmado na Nova Zelândia", "Uma sociedade de nove",
                                     "Um vulcão é o destino", "Um hobbit precisa destruir um anel"]),
    ("filme", "Star Wars", ["Muito tempo atrás numa galáxia distante", "Um fazendeiro de Tatooine",
                            "Sabres de luz", "Darth Vader"]),
    ("filme", "Shrek", ["Animação que zoa os contos de fadas", "Um burro falante",
                        "Uma princesa com um segredo à noite", "Um ogro verde do pântano"]),
    ("filme", "Divertida Mente", ["Animação da Pixar de 2015", "Tudo se passa dentro da cabeça",
                                  "Uma menina muda de cidade", "Alegria, Tristeza, Raiva, Medo e Nojinho"]),
    ("filme", "Tubarão", ["Spielberg em 1975", "Uma cidade de praia no verão",
                          "Uma música de duas notas famosa", "Um tubarão-branco gigante"]),
    ("filme", "E.T. – O Extraterrestre", ["Spielberg de 1982", "Um menino esconde um visitante",
                                          "Bicicleta voando na frente da lua", "Ele só quer voltar para casa"]),
    ("filme", "Os Vingadores", ["Reúne heróis de vários filmes", "Nova York é atacada",
                                "Um deus nórdico e seu irmão", "Homem de Ferro, Thor e Hulk juntos"]),
    ("filme", "Pantera Negra", ["Marvel de 2018", "Um país africano escondido e tecnológico",
                                "Vibranium", "O rei T'Challa"]),
    ("filme", "Up – Altas Aventuras", ["Pixar de 2009", "Um velhinho rabugento e um escoteiro",
                                       "Uma cachoeira na América do Sul", "Uma casa voa com balões"]),
    ("filme", "Carros", ["Pixar de 2006", "Rota 66", "Uma cidadezinha esquecida",
                         "Relâmpago McQueen"]),
    ("filme", "O Auto da Compadecida", ["Comédia brasileira do ano 2000", "Sertão nordestino",
                                        "Um julgamento no céu", "João Grilo e Chicó"]),
    ("filme", "Tropa de Elite", ["Filme brasileiro de 2007", "Polícia no Rio de Janeiro",
                                 "Uniforme preto e caveira", "Capitão Nascimento"]),
    ("filme", "Interestelar", ["Christopher Nolan, 2014", "A Terra está ficando sem comida",
                               "Um buraco de minhoca perto de Saturno",
                               "Um pai astronauta e o tempo passando diferente"]),
    ("filme", "Rocky", ["Filme de 1976", "Um azarão da Filadélfia", "Treino subindo escadarias",
                        "Um boxeador chamado Balboa"]),
    ("filme", "A Bela e a Fera", ["Conto de fadas francês", "Um castelo encantado",
                                  "Um relógio e um candelabro falantes", "Uma rosa e uma maldição"]),
    ("filme", "Mad Max: Estrada da Fúria", ["Deserto pós-apocalíptico", "Perseguição quase o filme todo",
                                            "Guitarra que solta fogo", "Imperatriz Furiosa"]),
    ("filme", "Coco: A Vida é uma Festa", ["Pixar de 2017", "Tradição mexicana",
                                           "Dia dos Mortos", "Um menino que quer tocar violão"]),
    ("musica", "Garota de Ipanema", ["Bossa nova dos anos 60", "Tom Jobim e Vinicius de Moraes",
                                     "Uma das músicas mais gravadas do mundo",
                                     "Uma moça passando na praia do Rio"]),
    ("musica", "Aquarela do Brasil", ["Composta em 1939", "Ary Barroso",
                                      "Samba-exaltação", "Fala da terra do samba e do pandeiro"]),
    ("musica", "Asa Branca", ["Baião de 1947", "Luiz Gonzaga", "A seca no sertão",
                              "O nome de um pássaro que vai embora"]),
    ("musica", "Evidências", ["Lançada nos anos 90", "Dupla sertaneja de irmãos",
                              "Hino de karaokê no Brasil", "Chitãozinho e Xororó"]),
    ("musica", "Bohemian Rhapsody", ["Rock britânico de 1975", "Quase seis minutos com ópera no meio",
                                     "Freddie Mercury", "Queen"]),
    ("musica", "Imagine", ["Lançada em 1971", "Ex-integrante de uma banda famosa de Liverpool",
                           "Fala de um mundo sem fronteiras", "John Lennon ao piano"]),
    ("musica", "Thriller", ["Clipe de quase 14 minutos", "Lançada em 1982",
                            "Zumbis dançando", "Michael Jackson"]),
    ("musica", "País Tropical", ["Composta por Jorge Ben", "Sucesso de 1969",
                                 "Fala de morar num país abençoado", "Flamengo e uma nega chamada Teresa"]),
    ("musica", "Mas Que Nada", ["Samba-rock de Jorge Ben", "Ficou famosa com Sergio Mendes",
                                "Usada em comercial de futebol", "O título quer dizer 'de jeito nenhum'"]),
    ("musica", "Construção", ["Chico Buarque, 1971", "Versos terminam em palavras proparoxítonas",
                              "Um operário", "Um andaime e um acidente"]),
    ("musica", "Trem das Onze", ["Samba paulista de 1964", "Adoniran Barbosa",
                                 "O último trem para o Jaçanã", "Um filho único que não pode ficar"]),
    ("musica", "Ai Se Eu Te Pego", ["Sertanejo universitário de 2011", "Michel Teló",
                                    "Virou febre no mundo com jogadores de futebol",
                                    "Uma dancinha com as mãos"]),
    ("musica", "Despacito", ["Reggaeton de 2017", "Luis Fonsi e Daddy Yankee",
                             "Clipe recordista de visualizações", "Nome quer dizer 'devagarinho'"]),
    ("musica", "Billie Jean", ["Lançada em 1983", "Calçada que acende a cada passo no clipe",
                               "A primeira vez do moonwalk na TV", "Michael Jackson"]),
    ("musica", "Smells Like Teen Spirit", ["Grunge de 1991", "Seattle", "Ginásio de escola no clipe",
                                           "Nirvana"]),
    ("musica", "Hey Jude", ["Lançada em 1968", "Mais de sete minutos com um 'na na na' no fim",
                            "Paul McCartney fez para o filho de John", "The Beatles"]),
    ("musica", "Chega de Saudade", ["Lançada em 1958", "Considerada o marco inicial da bossa nova",
                                    "Voz e violão de João Gilberto", "Tom Jobim e Vinicius"]),
    ("musica", "Tempo Perdido", ["Rock brasileiro de 1986", "Brasília",
                                 "Renato Russo", "Legião Urbana"]),
    ("musica", "Shape of You", ["Pop de 2017", "Cantor britânico ruivo",
                                "Um romance que começa na academia e no bar", "Ed Sheeran"]),
    ("musica", "Macarena", ["Dança de 1996", "Dupla espanhola Los del Río",
                            "Coreografia com as mãos na cabeça e no quadril",
                            "Nome de uma moça"]),
    ("musica", "Rap da Felicidade", ["Funk carioca dos anos 90", "Cidinho e Doca",
                                     "Pede paz na favela onde nasceu", "O título já diz o que ele quer"]),
    ("musica", "Pelados em Santos", ["Banda de Guarulhos dos anos 90",
                                              "Um carro Brasília amarela", "Rock humorístico",
                                              "Mamonas Assassinas"]),
]
RODADAS = 8
DICAS_PARA_RESPONDER = {"facil": 4, "medio": 3, "dificil": 2}
ACERTO = {"facil": 0.6, "medio": 0.8, "dificil": 0.92}
REACAO = {"facil": (4.0, 6.0), "medio": (3.0, 4.5), "dificil": (2.2, 3.5)}


class Filme(Jogo):
    id = "filme"
    titulo = "Qual é o filme?"
    subtitulo = "Filmes e músicas por dicas"
    voz = "o nome do filme/música, a letra da opção ('letra C') ou 'próxima dica'"
    corrida = True
    atraso_limpar = 2.8

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.vez = HUMANO
        self.fila = self.rng.sample(ITENS, RODADAS)
        self.n = 0
        self.pontos = {HUMANO: 0, ATLAS: 0}
        self._abrir()

    def _abrir(self):
        tipo, titulo, dicas = self.fila[self.n]
        self.tipo, self.resposta, self.dicas = tipo, titulo, dicas
        outros = [t for (tp, t, _d) in ITENS if tp == tipo and t != titulo]
        self.opcoes = self.rng.sample(outros, 3) + [titulo]
        self.rng.shuffle(self.opcoes)
        self.certa = self.opcoes.index(titulo)
        self.vistas = 1
        self.fora: set = set()
        self.erros: dict = {}
        self.ganhou_rodada = None
        self.aberta = True
        self.rodada += 1

    def _fechar(self, quem):
        self.aberta = False
        self.ganhou_rodada = quem
        if quem in self.pontos:
            self.pontos[quem] += 1
        self.n += 1
        self.rodada += 1                        # resposta velha do Atlas não vale mais
        if self.n >= RODADAS:
            a, b = self.pontos[HUMANO], self.pontos[ATLAS]
            self.vencedor = HUMANO if a > b else ATLAS if b > a else EMPATE
        else:
            self.precisa_limpar = True

    def limpar(self):
        self.precisa_limpar = False
        if not self.terminou and self.n < RODADAS:
            self._abrir()

    def atlas_age(self) -> bool:
        return (not self.terminou and not self.precisa_limpar and self.aberta
                and ATLAS not in self.fora)

    def atraso_atlas(self) -> float:
        return self.rng.uniform(*REACAO[self.nivel])

    def _responder(self, quem, i) -> Evento:
        if i == self.certa:
            self._fechar(quem)
            qual = "boa" if quem == HUMANO and self.vistas <= 2 else ""
            return self._registrar(Evento(quem, f"acertou: era {self.resposta}", qual, [i]))
        self.fora.add(quem)
        self.erros[quem] = i
        txt = f"chutou {self.opcoes[i]} e errou"
        if self.fora >= {HUMANO, ATLAS}:
            self._fechar(None)
            txt += f"; ninguém acertou, era {self.resposta}"
        return self._registrar(Evento(quem, txt, "ruim" if quem == HUMANO else "", [i]))

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        if not self.aberta:
            raise Invalido("Calma, já vem a próxima.")
        if HUMANO in self.fora:
            raise Invalido("Você já chutou nessa rodada.")
        if acao == ("dica",):
            if self.vistas >= len(self.dicas):
                raise Invalido("Acabaram as dicas.")
            self.vistas += 1
            return self._registrar(Evento(HUMANO, "pediu mais uma dica", "", ["dica"]))
        i = acao[1] if isinstance(acao, tuple) else acao
        if not isinstance(i, int) or not 0 <= i < 4:
            raise Invalido("Escolhe uma das quatro.")
        return self._responder(HUMANO, i)

    def lance_atlas(self):
        if self.vistas < min(DICAS_PARA_RESPONDER[self.nivel], len(self.dicas)):
            return ("dica", self.vistas, self.rodada)
        if self.rng.random() < ACERTO[self.nivel] + 0.03 * (self.vistas - DICAS_PARA_RESPONDER[self.nivel]):
            i = self.certa
        else:
            i = self.rng.choice([k for k in range(4) if k != self.certa and k != self.erros.get(HUMANO)])
        return ("resposta", i, self.rodada)

    def aplicar_atlas(self, lance) -> Evento:
        if lance[-1] != self.rodada or not self.aberta or ATLAS in self.fora:
            return self._registrar(Evento(ATLAS, "ia responder, mas a rodada já tinha acabado"))
        if lance[0] == "dica":
            if self.vistas == lance[1] and self.vistas < len(self.dicas):
                self.vistas += 1
            return self._registrar(Evento(ATLAS, "deixou sair mais uma dica", "", ["dica"]))
        return self._responder(ATLAS, lance[1])

    def acao_falada(self, texto: str):
        t = sem_acento(texto).strip(" .!?")
        if "dica" in t:
            return ("dica",)
        ws = t.split()
        for k, w in enumerate(ws):
            if w in ("letra", "opcao") and k + 1 < len(ws) and ws[k + 1][:1] in "abcd":
                return ("opcao", "abcd".index(ws[k + 1][:1]))
        melhor, nota = None, 0
        for i, o in enumerate(self.opcoes):
            palavras = [w for w in sem_acento(o).replace(":", " ").replace("–", " ").split() if len(w) > 2]
            acertos = sum(1 for w in palavras if w in ws)
            if acertos and acertos / max(1, len(palavras)) > nota:
                melhor, nota = i, acertos / len(palavras)
        if melhor is not None and nota >= 0.5:
            return ("opcao", melhor)
        raise Invalido("Fala o nome igual está na tela, ou 'letra B'.")

    def placar_jogo(self) -> str:
        return f"rodada {min(self.n + 1, RODADAS)} de {RODADAS}; pontos: usuário {self.pontos[HUMANO]}, você {self.pontos[ATLAS]}"

    def estado_texto(self) -> str:
        if not self.aberta:
            return f"a resposta era {self.resposta}"
        dicas = " / ".join(self.dicas[:self.vistas])
        return (f"adivinhar {'o filme' if self.tipo == 'filme' else 'a música'}; dicas na tela: "
                f"{dicas}; quem já errou: {', '.join('usuário' if q == HUMANO else 'você' for q in self.fora) or 'ninguém'}. "
                "Não sopre a resposta: quem responde por você é a tela")

    def status(self) -> str:
        if self.terminou:
            return super().status()
        if not self.aberta:
            return {HUMANO: "Ponto seu!", ATLAS: "Ponto meu!", None: "Ninguém levou"}[self.ganhou_rodada]
        if HUMANO in self.fora:
            return "Você tá fora dessa"
        return "Qual é?"

    # ------------------------------------------------------------ tela
    def _rets(self, ret):
        larg = (ret.width() - 60) / 2
        topo = ret.top() + 470
        return [QRectF(ret.left() + 20 + (i % 2) * (larg + 20), topo + (i // 2) * 120, larg, 100)
                for i in range(4)]

    def _ret_dica(self, ret):
        return QRectF(ret.right() - 270, ret.top() + 14, 250, 50)

    def centro_alvo(self, alvo, ret):
        if alvo == "dica":
            return QPointF(ret.center().x(), ret.top() + 120 + 80 * (self.vistas - 1))
        if isinstance(alvo, int):
            r = self._rets(ret)[alvo]
            return QPointF(r.right() - 40, r.top() + 10)
        return None

    def desenhar(self, p, ret, anim=None):
        rot = "QUAL É O FILME?" if self.tipo == "filme" else "QUAL É A MÚSICA?"
        pt.texto(p, QRectF(ret.left() + 20, ret.top() + 14, 600, 50),
                 f"{rot}  ·  {min(self.n + 1, RODADAS)}/{RODADAS}", 24, "pessego",
                 Qt.AlignLeft | Qt.AlignVCenter, 800)
        if self.aberta and HUMANO not in self.fora and self.vistas < len(self.dicas):
            pt.botao(p, self._ret_dica(ret), "Próxima dica", "lilas")
        for k in range(len(self.dicas)):
            r = QRectF(ret.left() + 60, ret.top() + 84 + 80 * k, ret.width() - 120, 68)
            if k < self.vistas or not self.aberta:
                esc = pt.pop(anim) if (k == self.vistas - 1 and self.ultimo and "dica" in self.ultimo.alvos) else 1.0
                pt.caixa(p, r, pt.cor("pessego", 40), raio=22, borda=pt.cor("pessego", 150))
                pt.texto(p, r.adjusted(70, 0, -10, 0), self.dicas[k], 28 * max(0.05, esc), "texto",
                         Qt.AlignLeft | Qt.AlignVCenter, 600)
                pt.texto(p, QRectF(r.left() + 10, r.top(), 50, r.height()), str(k + 1), 26, "pessego", peso=900)
            else:
                pt.caixa(p, r, "card", raio=22)
                pt.texto(p, r, "• • •", 24, "apagado")
        for i, r in enumerate(self._rets(ret)):
            cor_b, fundo = "linha", "card"
            if not self.aberta and i == self.certa:
                cor_b, fundo = "verde", pt.cor("verde", 80)
            elif i in self.erros.values():
                cor_b, fundo = "vermelho", pt.cor("vermelho", 50)
            pt.caixa(p, r, fundo, raio=24, borda=cor_b, largura_borda=3)
            pt.texto(p, QRectF(r.left() + 14, r.top(), 50, r.height()), "ABCD"[i], 26, "lilas", peso=900)
            pt.texto(p, r.adjusted(64, 4, -14, -4), self.opcoes[i], 26, "texto", Qt.AlignLeft | Qt.AlignVCenter)
            for quem, j in self.erros.items():
                if j == i:
                    pt.texto(p, QRectF(r.right() - 110, r.bottom() - 30, 100, 26),
                             "você" if quem == HUMANO else "Atlas", 15, "texto2")
        if self.ultimo and self.ultimo.quem == ATLAS and self.ultimo.alvos:
            c = self.centro_alvo(self.ultimo.alvos[0], ret)
            if c is not None:
                pt.mini_gotinha(p, c, anim)

    def clique(self, x, y, ret):
        if not self.aberta or HUMANO in self.fora:
            return None
        ponto = QPointF(x, y)
        if self.vistas < len(self.dicas) and self._ret_dica(ret).contains(ponto):
            return ("dica",)
        for i, r in enumerate(self._rets(ret)):
            if r.contains(ponto):
                return ("opcao", i)
        return None
