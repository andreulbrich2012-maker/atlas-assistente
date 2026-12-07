"""Jogo da velha. O usuário é o X (rosa), o Atlas a bolinha (menta).

IA: minimax completo (alfa-beta); no difícil é imbatível. Fácil erra muito de propósito.
Fala: "meio", "canto de cima à esquerda", ou o número da casa de 1 a 9 (leitura).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import GANHOU, sem_acento

LINHAS = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
NOMES = ["canto de cima à esquerda", "em cima no meio", "canto de cima à direita",
         "meio da esquerda", "centro", "meio da direita",
         "canto de baixo à esquerda", "embaixo no meio", "canto de baixo à direita"]


def resultado(t) -> str | None:
    for a, b, c in LINHAS:
        if t[a] and t[a] == t[b] == t[c]:
            return t[a]
    return EMPATE if all(t) else None


def ganha_em(t, quem) -> list:
    """Casas onde `quem` ganha na hora."""
    out = []
    for i in range(9):
        if not t[i]:
            u = list(t)
            u[i] = quem
            if resultado(u) == quem:
                out.append(i)
    return out


class Regras:
    """Estado da busca: (tabuleiro tupla, de quem é a vez)."""

    def lances(self, s):
        return [i for i in range(9) if not s[0][i]]

    def aplicar(self, s, i):
        t = list(s[0])
        t[i] = s[1]
        return (tuple(t), outro(s[1]))

    def fim(self, s):
        return resultado(s[0]) is not None

    def avaliar(self, s):
        r = resultado(s[0])
        return GANHOU if r == ATLAS else -GANHOU if r == HUMANO else 0

    def vez_atlas(self, s):
        return s[1] == ATLAS


PROF = {"facil": 2, "medio": 9, "dificil": 9}


class Velha(Jogo):
    id = "velha"
    titulo = "Jogo da velha"
    subtitulo = "Três em linha, clássico"
    voz = "a casa: 'centro', 'canto de cima à esquerda' ou um número de 1 a 9"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.t = [""] * 9
        self.linha_vitoria = None

    def _jogar(self, quem, i) -> Evento:
        antes = list(self.t)
        self.t[i] = quem
        qual = ""
        if quem == HUMANO:
            if ganha_em(antes, HUMANO) and resultado(self.t) != HUMANO:
                qual = "ruim"                          # tinha vitória e não viu
            elif ganha_em(antes, ATLAS) and not ganha_em(self.t, ATLAS):
                qual = "boa"                           # bloqueou
            elif len(ganha_em(self.t, HUMANO)) >= 2:
                qual = "boa"                           # armou duas ameaças
        r = resultado(self.t)
        if r is not None:
            self.vencedor = r
            self.linha_vitoria = next(((a, b, c) for a, b, c in LINHAS
                                       if self.t[a] and self.t[a] == self.t[b] == self.t[c]), None)
        self.vez = outro(quem)
        texto = ("jogou no " if quem == HUMANO else "jogou no ") + NOMES[i]
        return self._registrar(Evento(quem, texto, qual, [i]))

    def jogar_humano(self, i) -> Evento:
        self._vez_de_humano()
        if not isinstance(i, int) or not 0 <= i < 9 or self.t[i]:
            raise Invalido("Essa casa já tem dono.")
        return self._jogar(HUMANO, i)

    def lance_atlas(self):
        s = (tuple(self.t), ATLAS)
        lances = Regras().lances(s)
        melhor = ia.buscar(s, Regras(), PROF[self.nivel], rng=self.rng)
        return ia.escolher(lances, melhor, self.nivel, self.rng)

    def aplicar_atlas(self, i) -> Evento:
        return self._jogar(ATLAS, i)

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        for n, palavra in enumerate(("um", "dois", "tres", "quatro", "cinco", "seis", "sete",
                                     "oito", "nove"), 1):
            if str(n) in t.split() or palavra in t.split():
                return n - 1
        if "centro" in t or t.strip() in ("meio", "no meio"):
            return 4
        lin = 0 if ("cima" in t or "topo" in t) else 2 if ("baixo" in t or "embaixo" in t) else 1
        col = 0 if "esquerd" in t else 2 if "direit" in t else 1
        if lin == 1 and col == 1 and "meio" not in t:
            raise Invalido("Não entendi a casa. Fala tipo 'canto de cima à esquerda'.")
        return lin * 3 + col

    def estado_texto(self) -> str:
        livres = sum(1 for c in self.t if not c)
        return f"{livres} casas livres"

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        return pt.quadrado_que_cabe(ret, 3, 3, margem=40)

    def centro_alvo(self, i, ret):
        g, casa = self._grade(ret)
        return QPointF(g.left() + (i % 3 + 0.5) * casa, g.top() + (i // 3 + 0.5) * casa)

    def chave_hover(self, x, y, ret):
        if self.terminou or self.vez != HUMANO:
            return None
        i = self.clique(x, y, ret)
        return i if i is not None and not self.t[i] else None

    def ponto_demo(self, ret):
        livres = [i for i in range(9) if not self.t[i]]
        return self.centro_alvo(livres[-1], ret) if livres and self.vez == HUMANO else None

    def _marca(self, p, dono, c, casa, frac=1.0, alfa=255):
        """X em dois traços / O num traço só, desenhados até frac (0..1)."""
        r = casa * 0.27
        w = casa * 0.1
        if dono == HUMANO:
            cor = pt.cor("humano", alfa)
            for k, (a_, b_) in enumerate(((QPointF(-r, -r), QPointF(r, r)), (QPointF(r, -r), QPointF(-r, r)))):
                f = pt.limitar(frac * 2 - k)
                if f <= 0:
                    continue
                f = pt.sair(f)
                p.setPen(QPen(QColor(0, 0, 0, alfa // 3), w, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(c + a_ + QPointF(0, 4), c + a_ + (b_ - a_) * f + QPointF(0, 4))
                p.setPen(QPen(cor, w, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(c + a_, c + a_ + (b_ - a_) * f)
        else:
            cor = pt.cor("atlas", alfa)
            f = pt.sair(frac)
            p.setBrush(Qt.NoBrush)
            for dy, cc in ((4, QColor(0, 0, 0, alfa // 3)), (0, cor)):
                p.setPen(QPen(cc, w, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(QRectF(c.x() - r, c.y() - r + dy, 2 * r, 2 * r), 90 * 16, int(-360 * 16 * f))

    def desenhar(self, p, ret, anim=None):
        g, casa = self._grade(ret)
        pt.superficie(p, g.adjusted(-22, -22, 22, 22), "card", raio=36, elevacao=0.6)
        ultimo = self.ultimo.alvos[0] if self.ultimo else None
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        p.save()
        if hov is not None:
            c = self.centro_alvo(hov, ret)
            pt.caixa(p, QRectF(c.x() - casa * 0.44, c.y() - casa * 0.44, casa * 0.88, casa * 0.88),
                     pt.cor("humano", int(22 * self.brilho_hover)), 24)
        p.setPen(QPen(pt.cor("linha").lighter(135), 8, Qt.SolidLine, Qt.RoundCap))
        for k in (1, 2):
            p.drawLine(QPointF(g.left() + k * casa, g.top() + 18), QPointF(g.left() + k * casa, g.bottom() - 18))
            p.drawLine(QPointF(g.left() + 18, g.top() + k * casa), QPointF(g.right() - 18, g.top() + k * casa))
        for i, dono in enumerate(self.t):
            if not dono:
                continue
            frac = pt.trecho(anim, 0.35, 0.85) if i == ultimo else 1.0
            if frac > 0:
                self._marca(p, dono, self.centro_alvo(i, ret), casa, frac)
        if hov is not None:
            self._marca(p, HUMANO, self.centro_alvo(hov, ret), casa, 1.0, int(70 * self.brilho_hover))
        if self.linha_vitoria and (anim is None or anim >= 1):
            a, _b, c = self.linha_vitoria
            cor = "humano" if self.t[a] == HUMANO else "atlas"
            pa, pc = self.centro_alvo(a, ret), self.centro_alvo(c, ret)
            d = pc - pa
            n = max(1.0, (d.x() ** 2 + d.y() ** 2) ** 0.5)
            ext = d * (casa * 0.3 / n)
            p.setPen(QPen(QColor(255, 255, 255, 230), 16, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(pa - ext, pc + ext)
            p.setPen(QPen(pt.cor(cor), 8, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(pa - ext, pc + ext)
        p.restore()
        if self.ultimo and self.ultimo.quem == ATLAS:
            pt.mini_gotinha(p, self.centro_alvo(ultimo, ret), anim)

    def clique(self, x, y, ret):
        g, casa = self._grade(ret)
        c = pt.casa_em(g, casa, x, y, 3, 3)
        return None if c is None else c[1] * 3 + c[0]
