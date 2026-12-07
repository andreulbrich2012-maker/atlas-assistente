"""Lig 4 (quatro em linha), 7 colunas x 6 linhas. O usuário é rosa, o Atlas menta.

IA: alfa-beta com profundidade limitada e prazo (fácil 2 + erro, médio 4, difícil 6),
colunas do centro primeiro, avaliação por janelas de 4. Fala: "coluna 3" ou só o número.
Casa i = linha * 7 + coluna, linha 0 = a de baixo.
"""
from __future__ import annotations

from PySide6.QtGui import QColor, QPen
from PySide6.QtCore import QPointF, QRectF, Qt

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import GANHOU, sem_acento

COLS, LINS = 7, 6
NOMES_COL = ["primeira", "segunda", "terceira", "do meio", "quinta", "sexta", "sétima"]


def _janelas():
    js = []
    for r in range(LINS):
        for c in range(COLS):
            for dr, dc in ((0, 1), (1, 0), (1, 1), (-1, 1)):
                pts = [(r + k * dr, c + k * dc) for k in range(4)]
                if all(0 <= rr < LINS and 0 <= cc < COLS for rr, cc in pts):
                    js.append(tuple(rr * COLS + cc for rr, cc in pts))
    return js


JANELAS = _janelas()
JANELAS_DA_CASA = [[j for j in JANELAS if i in j] for i in range(COLS * LINS)]


def altura(t, c) -> int:
    for r in range(LINS):
        if not t[r * COLS + c]:
            return r
    return LINS


def colunas_livres(t) -> list:
    return [c for c in range(COLS) if not t[(LINS - 1) * COLS + c]]


def soltar(t, c, quem):
    """(novo tabuleiro, casa onde caiu)."""
    r = altura(t, c)
    if r >= LINS:
        raise Invalido("Essa coluna está cheia.")
    u = list(t)
    u[r * COLS + c] = quem
    return tuple(u), r * COLS + c


def venceu_em(t, i):
    """A linha de 4 que passa pela casa i (ou None)."""
    q = t[i]
    if not q:
        return None
    for j in JANELAS_DA_CASA[i]:
        if all(t[k] == q for k in j):
            return j
    return None


def ganha_em(t, quem) -> list:
    out = []
    for c in colunas_livres(t):
        u, i = soltar(t, c, quem)
        if venceu_em(u, i):
            out.append(c)
    return out


class Regras:
    """Estado: (tabuleiro, vez, vencedor ou None)."""

    def lances(self, s):
        return [] if s[2] else colunas_livres(s[0])

    def aplicar(self, s, c):
        u, i = soltar(s[0], c, s[1])
        v = s[1] if venceu_em(u, i) else (EMPATE if not colunas_livres(u) else None)
        return (u, outro(s[1]), v)

    def fim(self, s):
        return s[2] is not None

    def avaliar(self, s):
        t, _vez, v = s
        if v == ATLAS:
            return GANHOU
        if v == HUMANO:
            return -GANHOU
        if v == EMPATE:
            return 0
        pontos = 0
        for c in range(LINS):
            k = c * COLS + 3
            pontos += 6 if t[k] == ATLAS else -6 if t[k] == HUMANO else 0
        for j in JANELAS:
            a = n = 0
            for k in j:
                if t[k] == ATLAS:
                    a += 1
                elif t[k] == HUMANO:
                    n += 1
            if a and n:
                continue
            if a == 3:
                pontos += 50
            elif a == 2:
                pontos += 10
            elif n == 3:
                pontos -= 60
            elif n == 2:
                pontos -= 10
        return pontos

    def vez_atlas(self, s):
        return s[1] == ATLAS

    def ordenar(self, s, ls):
        return sorted(ls, key=lambda c: abs(c - 3))


PROF = {"facil": 2, "medio": 4, "dificil": 6}
TEMPO = {"facil": 0.4, "medio": 0.8, "dificil": 1.2}


class Lig4(Jogo):
    id = "lig4"
    titulo = "Lig 4"
    subtitulo = "Quatro em linha"
    voz = "a coluna: 'coluna 3' ou só o número de 1 a 7"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.t = tuple([""] * (COLS * LINS))
        self.linha_vitoria = None

    def _jogar(self, quem, c) -> Evento:
        antes = self.t
        self.t, i = soltar(antes, c, quem)
        linha = venceu_em(self.t, i)
        qual = ""
        texto = f"soltou na coluna {NOMES_COL[c]}"
        if linha:
            self.vencedor = quem
            self.linha_vitoria = linha
            texto += " e fechou quatro"
        elif not colunas_livres(self.t):
            self.vencedor = EMPATE
        if quem == HUMANO and not linha:
            if ganha_em(antes, HUMANO):
                qual = "ruim"                          # tinha vitória e não viu
            elif ganha_em(antes, ATLAS) and not ganha_em(self.t, ATLAS):
                qual = "boa"                           # bloqueou
            elif ganha_em(self.t, ATLAS):
                qual = "ruim"                          # deixou a vitória de bandeja
            elif len(ganha_em(self.t, HUMANO)) >= 2:
                qual = "boa"                           # ameaça dupla
        elif quem == ATLAS and not linha and ganha_em(antes, HUMANO) and not ganha_em(self.t, HUMANO):
            qual = "boa"
        self.vez = outro(quem)
        return self._registrar(Evento(quem, texto, qual, [i]))

    def jogar_humano(self, c) -> Evento:
        self._vez_de_humano()
        if not isinstance(c, int) or not 0 <= c < COLS:
            raise Invalido("Coluna de 1 a 7.")
        if c not in colunas_livres(self.t):
            raise Invalido("Essa coluna está cheia.")
        return self._jogar(HUMANO, c)

    def lance_atlas(self):
        s = (self.t, ATLAS, None)
        ls = colunas_livres(self.t)
        melhor = ia.buscar(s, Regras(), PROF[self.nivel], TEMPO[self.nivel], rng=self.rng)
        return ia.escolher(ls, melhor, self.nivel, self.rng)

    def aplicar_atlas(self, c) -> Evento:
        return self._jogar(ATLAS, c)

    def acao_falada(self, texto: str):
        t = sem_acento(texto).split()
        palavras = ("um", "dois", "tres", "quatro", "cinco", "seis", "sete")
        for w in t:
            if w.isdigit() and 1 <= int(w) <= 7:
                return int(w) - 1
            if w in palavras:
                return palavras.index(w)
        if "meio" in t:
            return 3
        raise Invalido("Fala o número da coluna, de 1 a 7.")

    def estado_texto(self) -> str:
        ameacas = ganha_em(self.t, HUMANO) if self.vez == HUMANO else []
        return "o usuário tem uma vitória na mão" if ameacas and not self.terminou else ""

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        return pt.quadrado_que_cabe(ret, COLS, LINS + 0.6, margem=20)

    def _centro(self, i, ret):
        g, casa = self._grade(ret)
        r, c = divmod(i, COLS)
        return QPointF(g.left() + (c + 0.5) * casa, g.top() + (0.6 + LINS - 1 - r + 0.5) * casa)

    def centro_alvo(self, i, ret):
        if not isinstance(i, int):
            return None
        g, casa = self._grade(ret)
        return QPointF(g.left() + (i % COLS + 0.5) * casa, g.top() + 0.3 * casa)

    def chave_hover(self, x, y, ret):
        if self.terminou or self.vez != HUMANO:
            return None
        c = self.clique(x, y, ret)
        return c if c is not None and c in colunas_livres(self.t) else None

    def ponto_demo(self, ret):
        livres = colunas_livres(self.t)
        if not livres:
            return None
        g, casa = self._grade(ret)
        c = 4 if 4 in livres else livres[0]
        return QPointF(g.left() + (c + 0.5) * casa, g.center().y())

    def desenhar(self, p, ret, anim=None):
        g, casa = self._grade(ret)
        tab = QRectF(g.left(), g.top() + 0.6 * casa, g.width(), LINS * casa)
        ultimo = self.ultimo.alvos[0] if self.ultimo else None
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        # coluna sob o mouse: faixa clarinha e a peça esperando lá em cima
        pt.tabuleiro(p, tab, "#2F51B8", raio=26, moldura=12)
        if hov is not None:
            faixa = QRectF(g.left() + hov * casa + 4, tab.top() + 2, casa - 8, tab.height() - 4)
            pt.caixa(p, faixa, QColor(255, 255, 255, int(26 * self.brilho_hover)), casa * 0.4)
        p.save()
        p.setPen(Qt.NoPen)
        from PySide6.QtGui import QRadialGradient
        for i in range(COLS * LINS):
            ctr = self._centro(i, ret)
            buraco = QRadialGradient(ctr + QPointF(0, -casa * 0.12), casa * 0.42)
            buraco.setColorAt(0, QColor("#0B1024"))
            buraco.setColorAt(0.8, QColor("#121A3A"))
            buraco.setColorAt(1, QColor("#1D2C66"))
            p.setBrush(buraco)
            p.drawEllipse(ctr, casa * 0.39, casa * 0.39)
            # filete de luz embaixo do furo (a borda do plástico)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 40), 1.6))
            p.drawArc(QRectF(ctr.x() - casa * 0.39, ctr.y() - casa * 0.39, casa * 0.78, casa * 0.78),
                      200 * 16, 140 * 16)
            p.setPen(Qt.NoPen)
        p.restore()
        for i, q in enumerate(self.t):
            if not q:
                continue
            ctr = self._centro(i, ret)
            if i == ultimo and anim is not None and anim < 1:
                topo = g.top() + 0.3 * casa
                f = pt.trecho(anim, 0.32, 0.92)
                if f <= 0:
                    continue
                ctr = QPointF(ctr.x(), topo + (ctr.y() - topo) * pt.quique(f))
            self._disco(p, ctr, casa, q)
        if self.linha_vitoria and (anim is None or anim >= 1):
            cor = "humano" if self.t[self.linha_vitoria[0]] == HUMANO else "atlas"
            a_, b_ = self._centro(self.linha_vitoria[0], ret), self._centro(self.linha_vitoria[-1], ret)
            p.save()
            p.setPen(QPen(QColor(255, 255, 255, 220), casa * 0.12, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(a_, b_)
            p.setPen(QPen(pt.cor(cor).darker(140), casa * 0.05, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(a_, b_)
            p.restore()
        if hov is not None:
            p.save()
            p.setOpacity(0.55 + 0.45 * self.brilho_hover)
            y = g.top() + 0.3 * casa - 6 * (1 - self.brilho_hover)
            self._disco(p, QPointF(g.left() + (hov + 0.5) * casa, y), casa, HUMANO)
            p.restore()
        if self.ultimo and self.ultimo.quem == ATLAS:
            pt.mini_gotinha(p, self.centro_alvo(ultimo, ret), anim, casa * 0.6)

    def _disco(self, p, ctr, casa, q):
        cor = "humano" if q == HUMANO else "atlas"
        r = casa * 0.37
        pt.disco(p, ctr, r, cor, sombra_chao=False)
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(pt.cor(cor).darker(125), max(1.2, r * 0.08)))
        p.drawEllipse(ctr + QPointF(0, -r * 0.04), r * 0.6, r * 0.6)
        p.restore()

    def clique(self, x, y, ret):
        g, casa = self._grade(ret)
        if not (g.left() <= x < g.right() and g.top() <= y < g.bottom()):
            return None
        return int((x - g.left()) // casa)
