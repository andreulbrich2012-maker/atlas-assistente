"""Quiz de perguntas e respostas (lista local em quiz_perguntas.py, várias categorias).

10 perguntas com 4 alternativas. No começo de cada pergunta o Atlas já "trava" a resposta
dele (acerta com 50% no fácil, 75% no médio, 92% no difícil) sem ver a do usuário; quando o
usuário responde (clique ou fala: "letra b" ou a própria resposta), as duas aparecem.
Cada acerto vale 1 ponto; mais pontos ganha.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo
from hud.miniapps.festa.ia import sem_acento
from hud.miniapps.festa.jogos.quiz_perguntas import PERGUNTAS

TOTAL = 10
ACERTO = {"facil": 0.5, "medio": 0.75, "dificil": 0.92}
LETRAS = "ABCD"
CORES = ["humano", "ceu", "amarelo", "atlas"]


class Quiz(Jogo):
    id = "quiz"
    titulo = "Quiz"
    subtitulo = "Perguntas e respostas"
    voz = "a alternativa ('letra B') ou a própria resposta"
    atraso_limpar = 2.6

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.vez = HUMANO
        self.fila = self.rng.sample(PERGUNTAS, TOTAL)
        self.n = 0
        self.pontos = {HUMANO: 0, ATLAS: 0}
        self._abrir()

    def _abrir(self):
        q = self.fila[self.n]
        self.pergunta = q
        self.opcoes = [q["certa"]] + list(q["erradas"])
        self.rng.shuffle(self.opcoes)
        self.certa = self.opcoes.index(q["certa"])
        # o Atlas trava a resposta agora, antes de saber a do usuário
        if self.rng.random() < ACERTO[self.nivel]:
            self.escolha_atlas = self.certa
        else:
            self.escolha_atlas = self.rng.choice([i for i in range(4) if i != self.certa])
        self.escolha_humano = None
        self.revelado = False

    def jogar_humano(self, i) -> Evento:
        self._vez_de_humano()
        if self.revelado:
            raise Invalido("Calma, já vem a próxima.")
        if not isinstance(i, int) or not 0 <= i < 4:
            raise Invalido("Escolhe A, B, C ou D.")
        self.escolha_humano = i
        self.revelado = True
        a, b = i == self.certa, self.escolha_atlas == self.certa
        self.pontos[HUMANO] += a
        self.pontos[ATLAS] += b
        self.n += 1
        if self.n >= TOTAL:
            x, y = self.pontos[HUMANO], self.pontos[ATLAS]
            self.vencedor = HUMANO if x > y else ATLAS if y > x else EMPATE
        else:
            self.precisa_limpar = True
        txt = (f"respondeu {self.opcoes[i]} ({'certo' if a else 'errado'}); você respondeu "
               f"{self.opcoes[self.escolha_atlas]} ({'certo' if b else 'errado'}); a certa era "
               f"{self.opcoes[self.certa]}")
        return self._registrar(Evento(HUMANO, txt, "boa" if a and not b else "ruim" if not a else "",
                                      [self.escolha_atlas]))

    def limpar(self):
        self.precisa_limpar = False
        if not self.terminou and self.n < TOTAL:
            self._abrir()

    def acao_falada(self, texto: str):
        t = sem_acento(texto).strip(" .!?")
        ws = t.split()
        for k, w in enumerate(ws):
            if w in ("letra", "alternativa", "opcao") and k + 1 < len(ws) and ws[k + 1][:1] in "abcd":
                return "abcd".index(ws[k + 1][:1])
        if t in ("a", "b", "c", "d", "be", "ce", "de"):
            return "abcd".index(t[0])
        for i, o in enumerate(self.opcoes):
            if sem_acento(o) == t or (len(sem_acento(o)) > 3 and sem_acento(o) in t):
                return i
        raise Invalido("Fala a letra, tipo 'letra B'.")

    def placar_jogo(self) -> str:
        return f"pergunta {min(self.n + (0 if self.revelado else 1), TOTAL)} de {TOTAL}; pontos: usuário {self.pontos[HUMANO]}, você {self.pontos[ATLAS]}"

    def estado_texto(self) -> str:
        q = self.pergunta
        alts = "; ".join(f"{LETRAS[i]}) {o}" for i, o in enumerate(self.opcoes))
        if self.revelado:
            return f"pergunta: {q['pergunta']} Resposta certa: {self.opcoes[self.certa]}"
        return (f"categoria {q['categoria']}; pergunta na tela: {q['pergunta']} {alts}. Sua "
                "resposta já está travada pela tela; NÃO sopre a resposta para o usuário")

    def status(self) -> str:
        if self.terminou:
            return super().status()
        return "Olha a resposta!" if self.revelado else "Qual é?"

    # ------------------------------------------------------------ tela
    def _rets(self, ret):
        larg = (ret.width() - 60) / 2
        alt = 130
        topo = ret.top() + 330
        return [QRectF(ret.left() + 20 + (i % 2) * (larg + 20), topo + (i // 2) * (alt + 24), larg, alt)
                for i in range(4)]

    def centro_alvo(self, i, ret):
        r = self._rets(ret)[i]
        return QPointF(r.right() - 50, r.top() + 10)

    def desenhar(self, p, ret, anim=None):
        q = self.pergunta
        pt.texto(p, QRectF(ret.left(), ret.top() + 10, ret.width(), 36),
                 f"{q['categoria'].upper()}  ·  {min(self.n + (0 if self.revelado else 1), TOTAL)}/{TOTAL}",
                 20, "texto2")
        caixa = QRectF(ret.left() + 20, ret.top() + 60, ret.width() - 40, 240)
        pt.caixa(p, caixa, "card", raio=30)
        pt.texto(p, caixa.adjusted(30, 10, -30, -10), q["pergunta"], 40, "texto", peso=700)
        for i, r in enumerate(self._rets(ret)):
            cor = CORES[i]
            borda = cor
            fundo = pt.cor(cor, 40)
            if self.revelado:
                if i == self.certa:
                    fundo, borda = pt.cor("verde", 90), "verde"
                elif i in (self.escolha_humano, self.escolha_atlas):
                    fundo, borda = pt.cor("vermelho", 60), "vermelho"
                else:
                    fundo = pt.cor("card", 200)
            pt.caixa(p, r, fundo, raio=26, borda=borda, largura_borda=3)
            pt.disco(p, QPointF(r.left() + 50, r.center().y()), 28, cor)
            pt.texto(p, QRectF(r.left() + 22, r.center().y() - 28, 56, 56), LETRAS[i], 28, "fundo", peso=900)
            pt.texto(p, r.adjusted(90, 6, -16, -6), self.opcoes[i], 28, "texto",
                     Qt.AlignLeft | Qt.AlignVCenter, 600)
            if self.revelado:
                if i == self.escolha_humano:
                    pt.caixa(p, QRectF(r.right() - 120, r.bottom() - 34, 70, 26), "humano", raio=13)
                    pt.texto(p, QRectF(r.right() - 120, r.bottom() - 34, 70, 26), "você", 15, "fundo")
                if i == self.escolha_atlas:
                    esc = pt.pop(anim)
                    pt.gotinha(p, self.centro_alvo(i, ret) + QPointF(0, 20), 46 * max(0.05, esc),
                               "muito_feliz" if i == self.certa else "envergonhado")
        if not self.revelado and not self.terminou:
            pt.texto(p, QRectF(ret.left(), ret.bottom() - 60, ret.width(), 40),
                     "Já escolhi a minha… e você?", 22, "atlas")

    def clique(self, x, y, ret):
        if self.revelado:
            return None
        for i, r in enumerate(self._rets(ret)):
            if r.contains(QPointF(x, y)):
                return i
        return None
