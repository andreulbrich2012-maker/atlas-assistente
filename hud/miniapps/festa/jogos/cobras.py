"""Cobras e escadas 10x10 (casas 1 a 100 em zigue-zague, a 1 embaixo à esquerda).

Sorte pura: cada um rola o dado e anda; pé da escada sobe, cabeça da cobra desce. Para
chegar no 100 tem que ser exato: o que sobrar volta para trás. Não tem decisão nenhuma, então
o nível não muda o jogo (só a "torcida" do Atlas nas frases). O usuário clica no dado.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPen

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento
from hud.miniapps.festa.jogos.ludo import _pintas

ESCADAS = {4: 14, 9: 31, 20: 38, 28: 84, 40: 59, 51: 67, 63: 81, 71: 91}
COBRAS = {17: 7, 54: 34, 62: 19, 64: 60, 87: 24, 93: 73, 95: 75, 99: 78}
FIM = 100


def andar(pos: int, d: int) -> tuple[int, str]:
    """Nova casa e o que aconteceu ('escada', 'cobra' ou '')."""
    n = pos + d
    if n > FIM:
        n = FIM - (n - FIM)
    if n in ESCADAS:
        return ESCADAS[n], "escada"
    if n in COBRAS:
        return COBRAS[n], "cobra"
    return n, ""


def coluna_linha(casa: int) -> tuple[int, int]:
    """Casa 1..100 -> (coluna, linha) na tela (linha 0 em cima)."""
    k = casa - 1
    fileira = k // 10
    col = k % 10 if fileira % 2 == 0 else 9 - k % 10
    return col, 9 - fileira


class Cobras(Jogo):
    id = "cobras"
    titulo = "Cobras e escadas"
    subtitulo = "Sorte pura no dado"
    voz = "'joga o dado'"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.pos = {HUMANO: 0, ATLAS: 0}
        self.ultimo_dado = None

    def _rolar(self, quem, d) -> Evento:
        antes = self.pos[quem]
        self.pos[quem], o_que = andar(antes, d)
        self.ultimo_dado = d
        qual = {"escada": "boa", "cobra": "ruim"}.get(o_que, "")
        texto = f"tirou {d}" + {"escada": " e subiu uma escada", "cobra": " e caiu numa cobra"}.get(o_que, "")
        if self.pos[quem] == FIM:
            self.vencedor = quem
        self.vez = outro(quem)
        return self._registrar(Evento(quem, texto, qual, [quem]))

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        if acao != "dado":
            raise Invalido("Clica no dado.")
        return self._rolar(HUMANO, self.rng.randint(1, 6))

    def lance_atlas(self):
        return self.rng.randint(1, 6)

    def aplicar_atlas(self, d) -> Evento:
        if not isinstance(d, int) or not 1 <= d <= 6:
            raise Invalido("Dado esquisito.")
        return self._rolar(ATLAS, d)

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        if any(p in t for p in ("dado", "rola", "joga", "vai")):
            return "dado"
        raise Invalido("Fala 'joga o dado'.")

    def placar_jogo(self) -> str:
        return f"casas: usuário na {self.pos[HUMANO]}, Atlas na {self.pos[ATLAS]}"

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        return pt.quadrado_que_cabe(QRectF(ret.left(), ret.top(), ret.width() - 220, ret.height()), 10, 10, 10)

    def _dado_ret(self, ret):
        return QRectF(ret.right() - 190, ret.center().y() - 80, 160, 160)

    def _centro(self, casa, ret):
        g, t = self._grade(ret)
        c, l = coluna_linha(max(1, casa))
        return QPointF(g.left() + (c + 0.5) * t, g.top() + (l + 0.5) * t)

    def _ponto(self, quem, ret):
        g, t = self._grade(ret)
        casa = self.pos[quem]
        if casa == 0:
            return QPointF(g.left() - t * 0.45, g.bottom() - t * (0.3 if quem == HUMANO else 0.8))
        dx = -0.18 if quem == HUMANO else 0.18
        return self._centro(casa, ret) + QPointF(dx * t, 0.12 * t)

    def centro_alvo(self, quem, ret):
        return self._ponto(quem, ret)

    def desenhar(self, p, ret, anim=None):
        g, t = self._grade(ret)
        pt.caixa(p, g.adjusted(-10, -10, 10, 10), "card", raio=24)
        for casa in range(1, FIM + 1):
            c, l = coluna_linha(casa)
            x = QRectF(g.left() + c * t + 2, g.top() + l * t + 2, t - 4, t - 4)
            pt.caixa(p, x, "card2" if (c + l) % 2 else pt.cor("lilas", 35), raio=8)
            pt.texto(p, x.adjusted(4, 2, -4, -2), str(casa), t * 0.2, "apagado",
                     alinh=Qt.AlignLeft | Qt.AlignTop, peso=500)
        p.save()
        for de, para in ESCADAS.items():
            a, b = self._centro(de, ret), self._centro(para, ret)
            ang = math.atan2(b.y() - a.y(), b.x() - a.x()) + math.pi / 2
            off = QPointF(math.cos(ang), math.sin(ang)) * t * 0.15
            p.setPen(QPen(pt.cor("amarelo", 200), t * 0.06, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(a + off, b + off)
            p.drawLine(a - off, b - off)
            n = max(2, int(math.hypot(b.x() - a.x(), b.y() - a.y()) / (t * 0.45)))
            for k in range(1, n):
                m = a + (b - a) * (k / n)
                p.drawLine(m + off, m - off)
        for de, para in COBRAS.items():
            a, b = self._centro(de, ret), self._centro(para, ret)
            cam = QPainterPath(a)
            n = 24
            dx, dy = b.x() - a.x(), b.y() - a.y()
            comp = math.hypot(dx, dy) or 1
            nx, ny = -dy / comp, dx / comp
            for k in range(1, n + 1):
                u = k / n
                w = math.sin(u * math.pi * 3) * t * 0.22
                cam.lineTo(QPointF(a.x() + dx * u + nx * w, a.y() + dy * u + ny * w))
            p.setPen(QPen(pt.cor("verde", 210), t * 0.13, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(cam)
            pt.disco(p, a, t * 0.13, "verde")
            p.setPen(Qt.NoPen)
            p.setBrush(pt.cor("fundo"))
            p.drawEllipse(a + QPointF(-t * 0.05, -t * 0.03), t * 0.025, t * 0.025)
            p.drawEllipse(a + QPointF(t * 0.05, -t * 0.03), t * 0.025, t * 0.025)
        p.restore()
        ultimo = self.ultimo.alvos[0] if self.ultimo else None
        for quem in (HUMANO, ATLAS):
            esc = pt.pop(anim) if ultimo == quem else 1.0
            pt.disco(p, self._ponto(quem, ret), t * 0.24, quem, max(esc, 0.0001), contorno="fundo")
        d = self._dado_ret(ret)
        pode = self.vez == HUMANO and not self.terminou
        pt.caixa(p, d, "branco" if pode else "card2", raio=28, borda="amarelo" if pode else None, largura_borda=4)
        if self.ultimo_dado:
            _pintas(p, d, self.ultimo_dado, "fundo" if pode else "texto")
        pt.texto(p, QRectF(d.left() - 20, d.bottom() + 10, d.width() + 40, 60),
                 "Clica no dado!" if pode else "", 20, "texto2")
        if self.ultimo and self.ultimo.quem == ATLAS:
            pt.mini_gotinha(p, self._ponto(ATLAS, ret), anim, tamanho=t * 0.8)

    def clique(self, x, y, ret):
        return "dado" if self._dado_ret(ret).contains(QPointF(x, y)) else None
