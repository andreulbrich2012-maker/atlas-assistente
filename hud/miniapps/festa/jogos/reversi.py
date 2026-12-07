"""Reversi / Othello 8x8. O usuário é rosa, o Atlas menta; quem começa joga primeiro.

Lance vale se vira pelo menos uma peça. Sem lance, passa a vez; ninguém joga -> fim, ganha
quem tem mais peças. IA: tabela posicional + mobilidade (fácil 1 + erro, médio 2, difícil 4
com prazo); no fim do jogo conta peças.
"""
from __future__ import annotations

import math

from PySide6.QtGui import QColor, QPen
from PySide6.QtCore import QPointF, QRectF, Qt

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import GANHOU

DIRS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
PESOS = [
    120, -20, 20, 5, 5, 20, -20, 120,
    -20, -40, -5, -5, -5, -5, -40, -20,
    20, -5, 15, 3, 3, 15, -5, 20,
    5, -5, 3, 3, 3, 3, -5, 5,
    5, -5, 3, 3, 3, 3, -5, 5,
    20, -5, 15, 3, 3, 15, -5, 20,
    -20, -40, -5, -5, -5, -5, -40, -20,
    120, -20, 20, 5, 5, 20, -20, 120,
]
CANTOS = (0, 7, 56, 63)


def inicial(primeiro: str) -> tuple:
    t = [""] * 64
    segundo = outro(primeiro)
    t[27], t[36] = segundo, segundo
    t[28], t[35] = primeiro, primeiro
    return tuple(t)


def viradas(t, i, quem) -> list:
    if t[i]:
        return []
    r, c = divmod(i, 8)
    out = []
    adv = outro(quem)
    for dr, dc in DIRS:
        rr, cc = r + dr, c + dc
        linha = []
        while 0 <= rr < 8 and 0 <= cc < 8 and t[rr * 8 + cc] == adv:
            linha.append(rr * 8 + cc)
            rr += dr
            cc += dc
        if linha and 0 <= rr < 8 and 0 <= cc < 8 and t[rr * 8 + cc] == quem:
            out.extend(linha)
    return out


def lances(t, quem) -> list:
    return [i for i in range(64) if not t[i] and viradas(t, i, quem)]


def jogar(t, i, quem):
    vs = viradas(t, i, quem)
    if not vs:
        raise Invalido("Aí não vira nenhuma peça.")
    u = list(t)
    u[i] = quem
    for k in vs:
        u[k] = quem
    return tuple(u), vs


def contar(t, quem) -> int:
    return sum(1 for x in t if x == quem)


class Regras:
    """Estado: (tabuleiro, vez). Lance None = passe."""

    def lances(self, s):
        ls = lances(s[0], s[1])
        if ls:
            return ls
        return [None] if lances(s[0], outro(s[1])) else []

    def aplicar(self, s, i):
        if i is None:
            return (s[0], outro(s[1]))
        u, _ = jogar(s[0], i, s[1])
        return (u, outro(s[1]))

    def fim(self, s):
        return not lances(s[0], s[1]) and not lances(s[0], outro(s[1]))

    def avaliar(self, s):
        t = s[0]
        a, n = contar(t, ATLAS), contar(t, HUMANO)
        if self.fim(s):
            return GANHOU + (a - n) if a > n else -GANHOU - (n - a) if n > a else 0
        v = sum(PESOS[i] for i in range(64) if t[i] == ATLAS) - \
            sum(PESOS[i] for i in range(64) if t[i] == HUMANO)
        v += 5 * (len(lances(t, ATLAS)) - len(lances(t, HUMANO)))
        return v

    def vez_atlas(self, s):
        return s[1] == ATLAS

    def ordenar(self, s, ls):
        return sorted(ls, key=lambda i: -PESOS[i] if i is not None else 0)


PROF = {"facil": 1, "medio": 2, "dificil": 4}
TEMPO = {"facil": 0.3, "medio": 0.6, "dificil": 1.2}


class Reversi(Jogo):
    id = "reversi"
    titulo = "Reversi"
    subtitulo = "Vira-vira das pecinhas"
    voz = "nada: o reversi é no mouse"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.t = inicial(self.vez)

    def _jogar(self, quem, i) -> Evento:
        antes = self.t
        self.t, vs = jogar(antes, i, quem)
        qual = ""
        texto = f"virou {len(vs)} peça" + ("s" if len(vs) > 1 else "")
        if i in CANTOS:
            texto += " e pegou um canto"
            qual = "boa"
        elif len(vs) >= 6:
            qual = "boa"
        if quem == HUMANO and any(c in lances(self.t, ATLAS) for c in CANTOS):
            qual = "ruim"                              # deu um canto de presente
        prox = outro(quem)
        if lances(self.t, prox):
            self.vez = prox
        elif lances(self.t, quem):
            self.vez = quem
            texto += ("; o Atlas" if prox == ATLAS else "; o usuário") + " ficou sem lance e passou"
        else:
            a, n = contar(self.t, ATLAS), contar(self.t, HUMANO)
            self.vencedor = ATLAS if a > n else HUMANO if n > a else EMPATE
            self.vez = prox
        ev = self._registrar(Evento(quem, texto, qual, [i] + vs))
        if not self.terminou and self.vez == quem:
            self.aviso = ("O Atlas passou a vez!" if quem == HUMANO else "Você passou a vez…")
        return ev

    def jogar_humano(self, i) -> Evento:
        self._vez_de_humano()
        if not isinstance(i, int) or not 0 <= i < 64 or i not in lances(self.t, HUMANO):
            raise Invalido("Aí não vira nenhuma peça.")
        return self._jogar(HUMANO, i)

    def lance_atlas(self):
        ls = lances(self.t, ATLAS)
        melhor = ia.buscar((self.t, ATLAS), Regras(), PROF[self.nivel], TEMPO[self.nivel], rng=self.rng)
        return ia.escolher(ls, melhor, self.nivel, self.rng)

    def aplicar_atlas(self, i) -> Evento:
        return self._jogar(ATLAS, i)

    def placar_jogo(self) -> str:
        return f"peças: usuário {contar(self.t, HUMANO)}, Atlas {contar(self.t, ATLAS)}"

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        return pt.quadrado_que_cabe(ret, 8, 8, margem=24)

    def centro_alvo(self, i, ret):
        if not isinstance(i, int):
            return None
        g, casa = self._grade(ret)
        r, c = divmod(i, 8)
        return QPointF(g.left() + (c + 0.5) * casa, g.top() + (r + 0.5) * casa)

    def chave_hover(self, x, y, ret):
        if self.terminou or self.vez != HUMANO:
            return None
        i = self.clique(x, y, ret)
        return i if i is not None and i in lances(self.t, HUMANO) else None

    def ponto_demo(self, ret):
        ls = lances(self.t, HUMANO) if self.vez == HUMANO and not self.terminou else []
        if not ls:
            return None
        melhor = max(ls, key=lambda i: len(viradas(self.t, i, HUMANO)))
        return self.centro_alvo(melhor, ret)

    def desenhar(self, p, ret, anim=None):
        g, casa = self._grade(ret)
        pt.tabuleiro(p, g, "#2C5E4B", raio=22, moldura=16)
        p.save()
        p.setPen(Qt.NoPen)
        from PySide6.QtGui import QRadialGradient
        feltro = QRadialGradient(g.center() + QPointF(-g.width() * 0.15, -g.height() * 0.2), g.width() * 0.8)
        feltro.setColorAt(0, QColor("#3E8A6C"))
        feltro.setColorAt(1, QColor("#2A6650"))
        p.setBrush(feltro)
        p.drawRect(g)
        p.setPen(QPen(QColor(10, 40, 28, 150), 2))
        for k in range(1, 8):
            p.drawLine(QPointF(g.left() + k * casa, g.top()), QPointF(g.left() + k * casa, g.bottom()))
            p.drawLine(QPointF(g.left(), g.top() + k * casa), QPointF(g.right(), g.top() + k * casa))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(10, 40, 28, 170))
        for cx, cy in ((2, 2), (6, 2), (2, 6), (6, 6)):
            p.drawEllipse(QPointF(g.left() + cx * casa, g.top() + cy * casa), 4.5, 4.5)
        p.restore()
        pt.sombra_interna(p, g, 3, 80)
        novo = self.ultimo.alvos[0] if self.ultimo else None
        viradas_ult = list(self.ultimo.alvos[1:]) if self.ultimo else []
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        vai_virar = set(viradas(self.t, hov, HUMANO)) if hov is not None else set()
        if novo is not None:
            cor_r = "humano" if self.ultimo.quem == HUMANO else "atlas"
            r, c = divmod(novo, 8)
            pt.brilho_casa(p, QRectF(g.left() + c * casa + 3, g.top() + r * casa + 3, casa - 6, casa - 6),
                           cor_r, 0.7 * pt.trecho(anim, 0.4, 1.0), 6)
        for i, q in enumerate(self.t):
            if not q:
                continue
            ctr = self.centro_alvo(i, ret)
            cor = "humano" if q == HUMANO else "atlas"
            if i == novo:
                pt.disco(p, ctr, casa * 0.39, cor, pt.pop(anim))
            elif i in viradas_ult and anim is not None and anim < 1:
                # vira em cascata a partir da peça nova, levantando um pouco
                ordem = sorted(viradas_ult, key=lambda k: abs(k // 8 - novo // 8) + abs(k % 8 - novo % 8))
                atraso = 0.06 * ordem.index(i)
                u = pt.trecho(anim, 0.42 + atraso, 0.78 + atraso)
                larg = abs(math.cos(math.pi * u))
                antiga = "atlas" if q == HUMANO else "humano"
                p.save()
                p.translate(ctr + QPointF(0, -math.sin(math.pi * u) * casa * 0.18))
                p.scale(max(0.05, larg), 1.0)
                pt.disco(p, QPointF(0, 0), casa * 0.39, antiga if u < 0.5 else cor,
                         altura=math.sin(math.pi * u))
                p.restore()
            else:
                pt.disco(p, ctr, casa * 0.39, cor)
                if i in vai_virar:
                    pt.realce_casa(p, ctr, casa * 0.44, "humano", self.brilho_hover)
        if self.vez == HUMANO and not self.terminou:
            for i in lances(self.t, HUMANO):
                if i == hov:
                    p.save()
                    p.setOpacity(0.5 * self.brilho_hover)
                    pt.disco(p, self.centro_alvo(i, ret), casa * 0.39, "humano")
                    p.restore()
                else:
                    pt.realce_casa(p, self.centro_alvo(i, ret), casa * 0.1, QColor(255, 255, 255), 0.55,
                                   anel=False)
        if self.ultimo and self.ultimo.quem == ATLAS:
            pt.mini_gotinha(p, self.centro_alvo(novo, ret), anim, casa * 0.6)

    def clique(self, x, y, ret):
        g, casa = self._grade(ret)
        c = pt.casa_em(g, casa, x, y, 8, 8)
        return None if c is None else c[1] * 8 + c[0]
