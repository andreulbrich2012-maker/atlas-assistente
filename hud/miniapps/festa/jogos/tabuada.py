"""Batalha de contas rápidas (corrida): 10 contas, quem acertar primeiro pontua.

Cada rodada mostra uma conta e 4 opções (clica ou fala o número). O Atlas responde depois
do "tempo de reação" do nível e às vezes erra. Errou, sai da rodada; se os dois erram,
ninguém pontua. As contas vão ficando mais difíceis. A resposta do Atlas que chegar depois
de a rodada fechar (jogo.rodada mudou) é descartada.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo
from hud.miniapps.festa.jogos.adivinha import numero_falado

TOTAL = 10
REACAO = {"facil": (5.0, 8.0), "medio": (3.0, 5.0), "dificil": (1.8, 3.0)}
ACERTO = {"facil": 0.65, "medio": 0.82, "dificil": 0.94}


class Tabuada(Jogo):
    id = "tabuada"
    titulo = "Contas rápidas"
    subtitulo = "Quem responde primeiro?"
    voz = "o número da resposta"
    corrida = True
    atraso_limpar = 1.3

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.vez = HUMANO
        self.pontos = {HUMANO: 0, ATLAS: 0}
        self.indice = 0                 # qual conta (0..TOTAL-1)
        self.fora: set = set()          # quem já errou nesta rodada
        self.ganhou_rodada = None       # quem acertou a rodada que acabou (ou EMPATE)
        self.marcas: dict = {}          # opção -> quem escolheu (para pintar)
        self._nova_conta()

    # ------------------------------------------------------------ contas
    def _nova_conta(self):
        r, k = self.rng, self.indice + {"facil": 0, "medio": 1, "dificil": 3}[self.nivel]
        if k < 3:
            tipo = r.choice("+-")
            a, b = r.randint(2, 12), r.randint(2, 9)
        elif k < 6:
            tipo = r.choice("+-x")
            a, b = (r.randint(2, 9), r.randint(2, 9)) if tipo == "x" else (r.randint(10, 60), r.randint(5, 39))
        else:
            tipo = r.choice("+-xx")
            a, b = (r.randint(3, 12), r.randint(6, 12)) if tipo == "x" else (r.randint(25, 99), r.randint(12, 79))
        if tipo == "-" and b > a:
            a, b = b, a
        res = a + b if tipo == "+" else a - b if tipo == "-" else a * b
        self.conta = f"{a} {'×' if tipo == 'x' else tipo} {b}"
        self.resposta = res
        cand = {res + d for d in (1, -1, 2, -2, 10, -10, a, -b) if res + d >= 0} - {res}
        cand = sorted(cand, key=lambda _: r.random())[:3]
        while len(cand) < 3:
            x = res + r.randint(3, 15)
            if x not in cand:
                cand.append(x)
        self.opcoes = cand + [res]
        r.shuffle(self.opcoes)
        self.fora = set()
        self.marcas = {}
        self.ganhou_rodada = None

    def _fechar_rodada(self, quem):
        self.ganhou_rodada = quem
        if quem in (HUMANO, ATLAS):
            self.pontos[quem] += 1
        self.rodada += 1
        if self.indice + 1 >= TOTAL:
            a, b = self.pontos[HUMANO], self.pontos[ATLAS]
            self.vencedor = HUMANO if a > b else ATLAS if b > a else EMPATE
        else:
            self.precisa_limpar = True          # mostra o resultado e depois troca a conta

    def limpar(self):
        self.precisa_limpar = False
        if not self.terminou:
            self.indice += 1
            self._nova_conta()

    def _responder(self, quem, n) -> Evento:
        self.marcas[n] = quem
        quem_txt = "usuário" if quem == HUMANO else "você"
        if n == self.resposta:
            self._fechar_rodada(quem)
            texto = f"{quem_txt} acertou {self.conta} = {n} primeiro"
            qual = "boa" if quem == HUMANO else ""
        else:
            self.fora.add(quem)
            texto = f"{quem_txt} errou {self.conta} (disse {n})"
            qual = "ruim" if quem == HUMANO else ""
            if self.fora >= {HUMANO, ATLAS}:
                self._fechar_rodada(EMPATE)
        return self._registrar(Evento(quem, texto, qual, [n]))

    # ------------------------------------------------------------ lances
    def jogar_humano(self, n) -> Evento:
        self._vez_de_humano()
        if HUMANO in self.fora:
            raise Invalido("Você já errou essa, espera a próxima.")
        if not isinstance(n, int):
            raise Invalido("Fala o número.")
        return self._responder(HUMANO, n)

    def atlas_age(self) -> bool:
        return not self.terminou and not self.precisa_limpar and ATLAS not in self.fora

    def atraso_atlas(self) -> float:
        return self.rng.uniform(*REACAO[self.nivel])

    def lance_atlas(self):
        if self.rng.random() < ACERTO[self.nivel]:
            return (self.rodada, self.resposta)
        erradas = [o for o in self.opcoes if o != self.resposta]
        return (self.rodada, self.rng.choice(erradas))

    def aplicar_atlas(self, lance) -> Evento:
        rodada, n = lance
        if rodada != self.rodada or self.terminou or self.precisa_limpar or ATLAS in self.fora:
            raise Invalido("rodada já fechou")
        return self._responder(ATLAS, n)

    def acao_falada(self, texto: str):
        n = numero_falado(texto)
        if n is None:
            raise Invalido("Fala o número da resposta.")
        return n

    def placar_jogo(self) -> str:
        return f"usuário {self.pontos[HUMANO]} x {self.pontos[ATLAS]} você"

    def estado_texto(self) -> str:
        return f"conta {self.indice + 1} de {TOTAL}"

    def status(self) -> str:
        if not self.terminou and self.precisa_limpar:
            return {HUMANO: "Ponto seu!", ATLAS: "Ponto meu!"}.get(self.ganhou_rodada, "Ninguém acertou!")
        if not self.terminou and HUMANO in self.fora:
            return "Errou! Agora é comigo…"
        return super().status()

    # ------------------------------------------------------------ tela
    def _botoes(self, ret):
        larg, alt, esp = min(240.0, ret.width() / 4.8), 130.0, 30.0
        total = 4 * larg + 3 * esp
        x0, y = ret.center().x() - total / 2, ret.bottom() - alt - 60
        return [(o, QRectF(x0 + i * (larg + esp), y, larg, alt)) for i, o in enumerate(self.opcoes)]

    def centro_alvo(self, n, ret):
        for o, b in self._botoes(ret):
            if o == n:
                return b.center()
        return None

    def desenhar(self, p, ret, anim=None):
        topo = QRectF(ret.left(), ret.top() + 10, ret.width(), 40)
        pt.texto(p, topo, f"Conta {self.indice + 1} de {TOTAL}", 24, "texto2")
        placa = QRectF(0, 0, min(760.0, ret.width() * 0.8), 230)
        placa.moveCenter(QPointF(ret.center().x(), ret.top() + 220))
        pt.caixa(p, placa, "card", raio=40, borda=pt.cor("verde", 140), largura_borda=3)
        pt.texto(p, placa, f"{self.conta} = ?", 96, "texto", peso=800)
        mostrar = self.precisa_limpar or self.terminou
        ultimo = self.ultimo.alvos[0] if self.ultimo else None
        for o, b in self._botoes(ret):
            quem = self.marcas.get(o)
            if mostrar and o == self.resposta:
                fundo, borda = pt.cor("amarelo", 200), "amarelo"
            elif quem:
                c = "humano" if quem == HUMANO else "atlas"
                fundo, borda = pt.cor(c, 170), c
            else:
                fundo, borda = pt.cor("card2"), "linha"
            r = QRectF(b)
            if o == ultimo and anim is not None and anim < 1:
                e = 0.8 + 0.2 * pt.pop(anim)
                r = QRectF(0, 0, b.width() * e, b.height() * e)
                r.moveCenter(b.center())
            pt.caixa(p, r, fundo, raio=34, borda=borda, largura_borda=3)
            pt.texto(p, r, str(o), 54, "fundo" if (quem or (mostrar and o == self.resposta)) else "texto", peso=800)
        pl = QRectF(ret.left(), ret.bottom() - 50, ret.width(), 40)
        pt.texto(p, pl, f"Você {self.pontos[HUMANO]}   ×   {self.pontos[ATLAS]} Atlas", 26, "texto", peso=700)
        if self.ultimo and self.ultimo.quem == ATLAS and ultimo is not None:
            c = self.centro_alvo(ultimo, ret)
            if c is not None:
                pt.mini_gotinha(p, c, anim)
        if self.terminou:
            pt.faixa_fim(p, ret, self.vencedor)

    def clique(self, x, y, ret):
        for o, b in self._botoes(ret):
            if b.contains(QPointF(x, y)):
                return o
        return None
