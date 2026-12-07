"""Mancala (Kalah): 6 casas de cada lado com 4 sementes, um armazém em cada ponta.

Casas 0..5 = usuário (embaixo, da esquerda para a direita), 6 = armazém do usuário (à direita),
7..12 = Atlas (em cima, da direita para a esquerda), 13 = armazém do Atlas (à esquerda).
Semeia no sentido anti-horário pulando o armazém do outro. Última semente no seu armazém:
joga de novo. Última numa casa SUA vazia com sementes do outro lado em frente: captura as
duas para o armazém. Um lado vazio acaba o jogo; o outro leva o que sobrou. Mais sementes ganha.
"""
from __future__ import annotations

import math

from PySide6.QtGui import QColor
from PySide6.QtCore import QPointF, QRectF, Qt

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import GANHOU, sem_acento

ARM = {HUMANO: 6, ATLAS: 13}
CASAS = {HUMANO: range(0, 6), ATLAS: range(7, 13)}


def semear(t, i, quem):
    """(novo tabuleiro, joga_de_novo, capturou, fim). Varre os lados no fim."""
    u = list(t)
    n = u[i]
    u[i] = 0
    k = i
    pular = ARM[outro(quem)]
    while n:
        k = (k + 1) % 14
        if k == pular:
            continue
        u[k] += 1
        n -= 1
    de_novo = k == ARM[quem]
    capturou = 0
    if k in CASAS[quem] and u[k] == 1 and u[12 - k] > 0:
        capturou = u[12 - k] + 1
        u[ARM[quem]] += capturou
        u[k] = u[12 - k] = 0
    fim = False
    if sum(u[j] for j in CASAS[HUMANO]) == 0 or sum(u[j] for j in CASAS[ATLAS]) == 0:
        for lado in (HUMANO, ATLAS):
            for j in CASAS[lado]:
                u[ARM[lado]] += u[j]
                u[j] = 0
        fim = True
        de_novo = False
    return tuple(u), de_novo, capturou, fim


def lances(t, quem):
    return [i for i in CASAS[quem] if t[i] > 0]


class Regras:
    """Estado: (tabuleiro, vez, fim)."""

    def lances(self, s):
        return [] if s[2] else lances(s[0], s[1])

    def aplicar(self, s, i):
        u, de_novo, _c, fim = semear(s[0], i, s[1])
        return (u, s[1] if de_novo else outro(s[1]), fim)

    def fim(self, s):
        return s[2]

    def avaliar(self, s):
        t = s[0]
        d = t[13] - t[6]
        if s[2]:
            return GANHOU + d if d > 0 else -GANHOU + d if d < 0 else 0
        return d * 10 + (sum(t[7:13]) - sum(t[0:6]))

    def vez_atlas(self, s):
        return s[1] == ATLAS


PROF = {"facil": 2, "medio": 5, "dificil": 9}
TEMPO = {"facil": 0.3, "medio": 0.7, "dificil": 1.2}


class Mancala(Jogo):
    id = "mancala"
    titulo = "Mancala"
    subtitulo = "Semeia e captura"
    voz = "a casa dele de 1 a 6, da esquerda para a direita ('casa 4')"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.t = tuple([4] * 6 + [0] + [4] * 6 + [0])

    def _jogar(self, quem, i) -> Evento:
        antes = self.t
        self.t, de_novo, capt, fim = semear(antes, i, quem)
        qual = ""
        texto = f"semeou {antes[i]} sementes"
        if de_novo:
            texto += " e caiu no armazém: joga de novo"
            qual = "boa"
        if capt:
            texto += f" e capturou {capt}"
            qual = "boa" if capt >= 3 else qual
        if quem == HUMANO and not fim:
            melhor = 0
            for j in lances(self.t, ATLAS):
                u, *_ = semear(self.t, j, ATLAS)
                melhor = max(melhor, u[13] - self.t[13])
            if melhor >= 5 and not capt:
                qual = "ruim"                          # deixou uma captura gorda
        if fim:
            a, n = self.t[13], self.t[6]
            self.vencedor = ATLAS if a > n else HUMANO if n > a else EMPATE
            self.vez = outro(quem)
        else:
            self.vez = quem if de_novo else outro(quem)
        alvos = [i] + [k for k in range(14) if self.t[k] != antes[k] and k != i]
        ev = self._registrar(Evento(quem, texto, qual, alvos))
        if not self.terminou and de_novo and quem == HUMANO:
            self.aviso = "Joga de novo!"
        return ev

    def jogar_humano(self, i) -> Evento:
        self._vez_de_humano()
        if not isinstance(i, int) or i not in lances(self.t, HUMANO):
            raise Invalido("Escolhe uma casa sua com sementes.")
        return self._jogar(HUMANO, i)

    def lance_atlas(self):
        ls = lances(self.t, ATLAS)
        melhor = ia.buscar((self.t, ATLAS, False), Regras(), PROF[self.nivel], TEMPO[self.nivel],
                           rng=self.rng)
        return ia.escolher(ls, melhor, self.nivel, self.rng)

    def aplicar_atlas(self, i) -> Evento:
        return self._jogar(ATLAS, i)

    def acao_falada(self, texto: str):
        palavras = ("um", "dois", "tres", "quatro", "cinco", "seis")
        for w in sem_acento(texto).split():
            if w.isdigit() and 1 <= int(w) <= 6:
                return int(w) - 1
            if w in palavras:
                return palavras.index(w)
        raise Invalido("Fala a casa de 1 a 6.")

    def placar_jogo(self) -> str:
        return f"armazém: usuário {self.t[6]}, Atlas {self.t[13]}"

    # ------------------------------------------------------------ tela
    def _geo(self, ret):
        u = min(ret.width() / 8.6, ret.height() / 3.6)
        tab = QRectF(0, 0, 8.4 * u, 3.2 * u)
        tab.moveCenter(ret.center())
        return tab, u

    def _centro(self, k, ret):
        tab, u = self._geo(ret)
        if k == 6:
            return QPointF(tab.right() - 0.75 * u, tab.center().y())
        if k == 13:
            return QPointF(tab.left() + 0.75 * u, tab.center().y())
        if k < 6:
            return QPointF(tab.left() + (1.7 + k) * u, tab.center().y() + 0.75 * u)
        return QPointF(tab.left() + (1.7 + (12 - k)) * u, tab.center().y() - 0.75 * u)

    def centro_alvo(self, k, ret):
        return self._centro(k, ret) if isinstance(k, int) else None

    def desenhar(self, p, ret, anim=None):
        tab, u = self._geo(ret)
        pt.caixa(p, tab, QColor("#4A3A2E"), raio=u * 0.8)
        mudou = set(self.ultimo.alvos[1:]) if self.ultimo else set()
        p.save()
        p.setPen(Qt.NoPen)
        jogaveis = set(lances(self.t, HUMANO)) if self.vez == HUMANO and not self.terminou else set()
        for k in range(14):
            ctr = self._centro(k, ret)
            if k in (6, 13):
                r = QRectF(0, 0, 1.1 * u, 2.6 * u)
                r.moveCenter(ctr)
                p.setBrush(QColor("#2E241C"))
                p.drawRoundedRect(r, 0.5 * u, 0.5 * u)
            else:
                p.setBrush(QColor("#2E241C"))
                p.drawEllipse(ctr, 0.42 * u, 0.42 * u)
                if k in jogaveis:
                    p.setBrush(pt.cor("humano", 40))
                    p.drawEllipse(ctr, 0.45 * u, 0.45 * u)
            n = self.t[k]
            esc = pt.pop(anim) if k in mudou else 1.0
            cor = "humano" if k <= 6 else "atlas"
            for s in range(min(n, 12)):
                ang = s * 2.399
                rad = 0.07 * u * (s ** 0.5) * 1.4
                pos = ctr + QPointF(rad * math.cos(ang), rad * math.sin(ang))
                pt.disco(p, pos, 0.075 * u, cor, max(0.6, esc))
            lab = QRectF(ctr.x() - 0.5 * u, ctr.y() + (0.42 if k < 6 or k == 6 else -0.88) * u, u, 0.46 * u)
            if k in (6, 13):
                lab = QRectF(ctr.x() - 0.6 * u, ctr.y() + 1.32 * u, 1.2 * u, 0.4 * u)
            pt.texto(p, lab, str(n), 0.3 * u, "texto", peso=700)
        p.restore()
        if self.ultimo and self.ultimo.quem == ATLAS:
            pt.mini_gotinha(p, self._centro(self.ultimo.alvos[0], ret), anim, 0.55 * u)
        if self.terminou and (anim is None or anim >= 1):
            pt.faixa_fim(p, ret, self.vencedor)

    def clique(self, x, y, ret):
        for k in range(6):
            c = self._centro(k, ret)
            _tab, u = self._geo(ret)
            if (c.x() - x) ** 2 + (c.y() - y) ** 2 <= (0.5 * u) ** 2:
                return k
        return None
