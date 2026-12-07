"""Stop (adedonha) falado, melhor de 3 rodadas.

Sorteia uma letra; categorias: nome, animal, comida, cor, lugar (cidade ou país) e objeto.
O usuário fala as palavras ("animal: abelha", ou só "abelha" para a próxima categoria vazia) e
"stop" quando quiser fechar. O Atlas preenche das listas locais dele, uma categoria por lance
(corrida: o fácil é lento e às vezes deixa em branco); se ele completar tudo, ele grita stop.

No fim da rodada as palavras do usuário ficam "a conferir": quem confere é o Haiku, pela
ferramenta do controle (a_conferir() -> {categoria: palavra}; conferir({categoria: bool})).
Checagem local mínima: começar com a letra. Pontos: 10 válida e única, 5 se os dois
escreveram a mesma, 0 inválida/vazia. Sem o Haiku, o botão "conferir" aceita tudo que
começa com a letra.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo
from hud.miniapps.festa.ia import sem_acento

CATEGORIAS = ["nome", "animal", "comida", "cor", "lugar", "objeto"]
APELIDOS = {"nome": ("nome", "pessoa"), "animal": ("animal", "bicho"),
            "comida": ("comida", "fruta", "fcf", "alimento"), "cor": ("cor",),
            "lugar": ("lugar", "cidade", "pais", "cep", "estado"), "objeto": ("objeto", "coisa")}
LISTAS = {
    "nome": "Ana Arthur Alice Beatriz Bruno Bento Carla Caio Clara Daniel Diana Davi Eduardo Elisa "
            "Enzo Fernanda Felipe Gabriel Gustavo Giovana Laura Lucas Luana Mariana Mateus Miguel "
            "Natália Nicolas Nina Pedro Paula Patrícia Rafael Renata Rodrigo Sofia Samuel Sérgio "
            "Tiago Tânia Tomás Vitor Valentina Vera".split(),
    "animal": "abelha arara anta baleia burro besouro cachorro cavalo camelo dromedário doninha "
              "dinossauro elefante ema esquilo foca formiga flamingo gato girafa galinha leão lobo "
              "lagarto macaco morcego minhoca naja narval pato pinguim porco rato raposa rinoceronte "
              "sapo serpente sabiá tatu tigre tubarão vaca veado vespa".split(),
    "comida": "abacaxi arroz abacate banana bolo brigadeiro caju cenoura coxinha damasco doce "
              "empada ervilha espinafre feijão farofa figo goiaba granola gelatina lasanha limão "
              "laranja manga melancia macarrão nabo nhoque nozes pão pastel pipoca rabanete "
              "requeijão rosca salada sorvete sushi tomate tapioca torta uva vagem vatapá".split(),
    "cor": "azul amarelo âmbar branco bege bordô cinza ciano coral dourado escarlate esmeralda "
           "fúcsia grafite gelo laranja lilás magenta marrom marfim nude ocre preto prata púrpura "
           "rosa roxo rubi salmão sépia terracota turquesa verde vermelho violeta vinho".split(),
    "lugar": "Amapá Angola Argentina Bahia Brasil Bélgica Canadá Chile Curitiba Dinamarca "
             "Diamantina Egito Espanha Equador França Fortaleza Goiânia Grécia Londres Lisboa "
             "Manaus México Natal Noruega Paris Peru Portugal Recife Roma Rússia Salvador Suécia "
             "Santos Tóquio Teresina Turquia Venezuela Vitória Veneza".split(),
    "objeto": "agulha armário anel bola balde borracha caneta cadeira copo dado disco escova "
              "espelho estojo faca fita garfo garrafa guarda-chuva lápis lâmpada livro mesa mochila "
              "martelo navalha novelo panela pente prato régua relógio rádio sofá sacola tesoura "
              "televisão tijolo vaso vassoura vela".split(),
}
LETRAS = [l for l in "ABCDEFGLMNPRSTV"
          if sum(any(sem_acento(w)[0] == l.lower() for w in LISTAS[c]) for c in CATEGORIAS) >= 5]
RODADAS = 3
# chance de o Atlas deixar uma categoria em branco e tempo de cada palavra (s)
BRANCO = {"facil": 0.35, "medio": 0.12, "dificil": 0.0}
TEMPO = {"facil": (7.0, 11.0), "medio": (5.0, 8.0), "dificil": (3.5, 6.0)}


def _cat(palavra: str):
    p = sem_acento(palavra).strip()
    for c, nomes in APELIDOS.items():
        if p in nomes:
            return c
    return None


class Stop(Jogo):
    id = "stop"
    titulo = "Stop"
    subtitulo = "Adedonha falada, melhor de 3"
    voz = "as palavras ('animal: abelha', ou só a palavra para a próxima categoria) e 'stop'"
    corrida = True
    atraso_limpar = 6.0                           # o placar da rodada fica na tela

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.pontos = {HUMANO: 0, ATLAS: 0}
        self.n_rodada = 0
        self.usadas: list = []
        self._nova_rodada()

    def _nova_rodada(self):
        self.n_rodada += 1
        self.rodada += 1
        livres = [l for l in LETRAS if l not in self.usadas] or LETRAS
        self.letra = self.rng.choice(livres)
        self.usadas.append(self.letra)
        self.fase = "jogando"                     # jogando -> conferir -> resultado
        self.respostas = {HUMANO: {}, ATLAS: {}}
        self.pulos: set = set()                   # categorias que o Atlas deixou em branco
        self.validas: dict = {}
        self.ganho = {HUMANO: 0, ATLAS: 0}
        self.vez = HUMANO

    # ------------------------------------------------------------ regras
    def _comeca(self, palavra) -> bool:
        p = sem_acento(palavra).strip()
        return bool(p) and p[0] == self.letra.lower()

    def atlas_age(self) -> bool:
        if self.terminou or self.precisa_limpar or self.fase != "jogando":
            return False
        return any(c not in self.respostas[ATLAS] and c not in self.pulos for c in CATEGORIAS)

    def atraso_atlas(self) -> float:
        return self.rng.uniform(*TEMPO[self.nivel])

    def _fechar(self, quem) -> Evento:
        self.fase = "conferir"
        self.rodada += 1                          # resposta velha do Atlas não vale mais
        return self._registrar(Evento(quem, f"gritou stop na letra {self.letra}", "", ["stop"]))

    def _anotar(self, cat, palavra) -> Evento:
        if not self._comeca(palavra):
            raise Invalido(f"Tem que começar com {self.letra}.")
        self.respostas[HUMANO][cat] = palavra.strip()
        return self._registrar(Evento(HUMANO, f"escreveu {palavra} em {cat}", "", [cat]))

    def jogar_humano(self, acao) -> Evento:
        if self.terminou:
            raise Invalido("Esse jogo já acabou. Bora revanche?")
        tipo = acao[0]
        if tipo == "conferir_local":
            if self.fase != "conferir":
                raise Invalido("Ainda não é hora de conferir.")
            return self.conferir({c: True for c in self.a_conferir()})
        if self.fase != "jogando":
            raise Invalido("A rodada fechou: agora é conferir.")
        if tipo == "stop":
            return self._fechar(HUMANO)
        if tipo == "palavras":
            ev = None
            for cat, palavra in acao[1]:
                if cat is None:            # palavra solta: categoria que conhece a palavra
                    w = sem_acento(palavra)
                    cat = next((c for c in CATEGORIAS if c not in self.respostas[HUMANO]
                                and any(sem_acento(x) == w for x in LISTAS[c])), None)
                if cat is None:
                    cat = next((c for c in CATEGORIAS if c not in self.respostas[HUMANO]), None)
                    if cat is None:
                        raise Invalido("Já preencheu tudo: fala stop!")
                ev = self._anotar(cat, palavra)
            if ev is None:
                raise Invalido("Não ouvi a palavra.")
            return ev
        raise Invalido("Não entendi.")

    def lance_atlas(self):
        faltam = [c for c in CATEGORIAS if c not in self.respostas[ATLAS] and c not in self.pulos]
        if not faltam:
            return ("stop", self.rodada)
        cat = self.rng.choice(faltam)
        if self.rng.random() < BRANCO[self.nivel]:
            return ("branco", cat, self.rodada)
        opcoes = [w for w in LISTAS[cat] if self._comeca(w)]
        if not opcoes:
            return ("branco", cat, self.rodada)
        return ("palavra", cat, self.rng.choice(opcoes), self.rodada)

    def aplicar_atlas(self, lance) -> Evento:
        if lance[-1] != self.rodada or self.fase != "jogando":
            return self._registrar(Evento(ATLAS, "ficou sem escrever (a rodada já tinha fechado)"))
        if lance[0] == "branco":
            self.pulos.add(lance[1])
            ev = Evento(ATLAS, f"não achou nada em {lance[1]}", "", [])
        elif lance[0] == "palavra":
            self.respostas[ATLAS][lance[1]] = lance[2]
            ev = Evento(ATLAS, f"escreveu algo em {lance[1]}", "", [lance[1]])
        else:
            ev = None
        if ev is None or all(c in self.respostas[ATLAS] or c in self.pulos for c in CATEGORIAS):
            if ev is not None:
                self._registrar(ev)
            return self._fechar(ATLAS)
        return self._registrar(ev)

    def a_conferir(self) -> dict:
        """Palavras do usuário que o Haiku precisa julgar (só na fase de conferir)."""
        if self.fase != "conferir":
            return {}
        return {c: w for c, w in self.respostas[HUMANO].items() if self._comeca(w)}

    def conferir(self, validas: dict) -> Evento:
        """validas: {categoria: True/False} para as palavras do usuário. Pontua e segue."""
        if self.fase != "conferir":
            raise Invalido("Não tem rodada para conferir agora.")
        self.validas = {c: bool(validas.get(c, False)) for c in self.a_conferir()}
        for c in CATEGORIAS:
            a = self.respostas[HUMANO].get(c)
            b = self.respostas[ATLAS].get(c)
            ok_a = bool(a) and self.validas.get(c, False)
            ok_b = bool(b)
            iguais = ok_a and ok_b and sem_acento(a) == sem_acento(b)
            self.ganho[HUMANO] += (5 if iguais else 10) if ok_a else 0
            self.ganho[ATLAS] += (5 if iguais else 10) if ok_b else 0
        for q in (HUMANO, ATLAS):
            self.pontos[q] += self.ganho[q]
        self.fase = "resultado"
        if self.n_rodada >= RODADAS:
            a, b = self.pontos[HUMANO], self.pontos[ATLAS]
            self.vencedor = HUMANO if a > b else ATLAS if b > a else EMPATE
        else:
            self.precisa_limpar = True            # mostra o resultado um pouco e segue
        g = self.ganho
        qual = "boa" if g[HUMANO] > g[ATLAS] else ""
        return self._registrar(Evento(HUMANO, f"rodada da letra {self.letra}: usuário fez {g[HUMANO]}, "
                                             f"você fez {g[ATLAS]}", qual, ["placar"]))

    def limpar(self):
        self.precisa_limpar = False
        if not self.terminou and self.fase == "resultado":
            self._nova_rodada()

    def acao_falada(self, texto: str):
        t = (texto or "").strip()
        s = sem_acento(t)
        if s.strip(" !.") in ("stop", "estop", "para", "parou"):
            return ("stop",)
        if "conferir" in s and self.fase == "conferir":
            return ("conferir_local",)
        pares = []
        for pedaco in t.replace(";", ",").split(","):
            pedaco = pedaco.strip()
            if not pedaco:
                continue
            if ":" in pedaco:
                c, w = pedaco.split(":", 1)
                pares.append((_cat(c), w.strip()))
                continue
            ws = pedaco.split()
            if len(ws) >= 2 and _cat(ws[0]):
                pares.append((_cat(ws[0]), " ".join(ws[1:])))
            else:
                pares.append((None, pedaco))
        if not pares:
            raise Invalido("Fala a palavra, tipo 'animal: abelha'.")
        return ("palavras", pares)

    def placar_jogo(self) -> str:
        return f"rodada {self.n_rodada} de {RODADAS}; pontos: usuário {self.pontos[HUMANO]}, você {self.pontos[ATLAS]}"

    def estado_texto(self) -> str:
        a = self.respostas[HUMANO]
        t = f"letra {self.letra}; fase {self.fase}; usuário já escreveu: " + (
            ", ".join(f"{c}={w}" for c, w in a.items()) or "nada")
        t += f"; você preencheu {len(self.respostas[ATLAS])} de {len(CATEGORIAS)}"
        if self.fase == "conferir":
            t += (". CONFIRA as palavras do usuário com a ferramenta de conferir o stop: cada uma "
                  "vale se existe e é da categoria")
        return t

    def status(self) -> str:
        if self.terminou:
            return super().status()
        return {"jogando": f"Letra {self.letra}!", "conferir": "Conferindo…",
                "resultado": "Placar da rodada"}[self.fase]

    # ------------------------------------------------------------ tela
    def _linhas(self, ret):
        topo = ret.top() + 150
        alt = (ret.height() - 240) / len(CATEGORIAS)
        return {c: QRectF(ret.left() + 20, topo + k * alt, ret.width() - 40, alt - 10)
                for k, c in enumerate(CATEGORIAS)}

    def _ret_botao(self, ret):
        return QRectF(ret.center().x() - 160, ret.bottom() - 70, 320, 56)

    def centro_alvo(self, alvo, ret):
        r = self._linhas(ret).get(alvo)
        return QPointF(r.left() + r.width() * 0.78, r.center().y()) if r else None

    def desenhar(self, p, ret, anim=None):
        bola = QRectF(ret.center().x() - 60, ret.top() + 10, 120, 120)
        pt.disco(p, bola.center(), 58, "amarelo")
        pt.texto(p, bola, self.letra, 72, "fundo", peso=900)
        pt.texto(p, QRectF(ret.left() + 20, ret.top() + 40, 300, 50),
                 f"Rodada {self.n_rodada}/{RODADAS}", 24, "texto2", Qt.AlignLeft | Qt.AlignVCenter)
        cab = QRectF(ret.left() + 20, ret.top() + 120, ret.width() - 40, 30)
        pt.texto(p, QRectF(cab.left() + cab.width() * 0.22, cab.top(), cab.width() * 0.36, 30),
                 "Você", 20, "humano")
        pt.texto(p, QRectF(cab.left() + cab.width() * 0.6, cab.top(), cab.width() * 0.36, 30),
                 "Atlas", 20, "atlas")
        mostrar = self.fase != "jogando"
        alvo = self.ultimo.alvos[0] if self.ultimo and self.ultimo.alvos else None
        for c, r in self._linhas(ret).items():
            pt.caixa(p, r, "card", raio=18)
            pt.texto(p, QRectF(r.left() + 20, r.top(), r.width() * 0.2, r.height()), c.capitalize(),
                     24, "texto2", Qt.AlignLeft | Qt.AlignVCenter)
            ra = QRectF(r.left() + r.width() * 0.22, r.top() + 8, r.width() * 0.36, r.height() - 16)
            rb = QRectF(r.left() + r.width() * 0.6, r.top() + 8, r.width() * 0.36, r.height() - 16)
            a = self.respostas[HUMANO].get(c, "")
            cor_a = "texto"
            if self.fase == "resultado" and a:
                cor_a = "atlas" if self.validas.get(c) else "vermelho"
            pt.caixa(p, ra, pt.cor("humano", 30), raio=14)
            pt.texto(p, ra, a or "…", 26, cor_a if a else "apagado")
            b = self.respostas[ATLAS].get(c)
            pt.caixa(p, rb, pt.cor("atlas", 30), raio=14)
            if b and not mostrar:
                e = pt.pop(anim) if alvo == c and self.ultimo.quem == ATLAS else 1.0
                pt.texto(p, rb, "✔ escrito", 22 * max(0.05, e), "atlas")
            elif b:
                pt.texto(p, rb, b, 26, "texto")
            elif c in self.pulos and mostrar:
                pt.texto(p, rb, "—", 26, "apagado")
            else:
                pt.texto(p, rb, "…", 26, "apagado")
        if self.fase == "jogando":
            pt.botao(p, self._ret_botao(ret), "STOP!", "vermelho", px=28)
        elif self.fase == "conferir":
            pt.botao(p, self._ret_botao(ret), "Conferir (aceita tudo)", "lilas", px=22)
        elif self.fase == "resultado":
            pt.texto(p, self._ret_botao(ret).adjusted(-200, 0, 200, 0),
                     f"Rodada: você {self.ganho[HUMANO]} × {self.ganho[ATLAS]} Atlas", 26, "amarelo")
        if self.ultimo and self.ultimo.quem == ATLAS and alvo in CATEGORIAS:
            pt.mini_gotinha(p, self.centro_alvo(alvo, ret), anim)

    def clique(self, x, y, ret):
        if self._ret_botao(ret).contains(QPointF(x, y)):
            if self.fase == "jogando":
                return ("stop",)
            if self.fase == "conferir":
                return ("conferir_local",)
        return None
