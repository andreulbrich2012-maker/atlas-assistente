"""Ilustrações dos cards do hub: uma por jogo, desenhada com QPainter (nada de emoji).

desenhar(p, id, ret, h, f): ret é a vitrine do card; h (0..1) é quanto o mouse está em cima
(fica parado em 1 enquanto ele estiver lá) e f (0..1) é a animação curta que toca quando o
mouse entra (volta para a pose de descanso em f=1). Sem hover: h=0, f=1.
Luz sempre do alto à esquerda; peças com volume (pintura.disco) e sombra no chão.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from hud.miniapps.festa import pintura as pt

ROSA, MENTA = "humano", "atlas"


def _bump(f: float) -> float:
    """0 -> 1 -> 0 com a cara de um pulinho."""
    return math.sin(math.pi * pt.limitar(f))


def _sombra_chao(p, centro: QPointF, rx: float, ry: float, alfa: int = 90):
    from PySide6.QtGui import QRadialGradient
    g = QRadialGradient(centro, rx)
    g.setColorAt(0, QColor(0, 0, 0, alfa))
    g.setColorAt(1, QColor(0, 0, 0, 0))
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.translate(centro)
    p.scale(1, ry / rx)
    p.drawEllipse(QPointF(0, 0), rx, rx)
    p.restore()


def _peca_cilindro(p, c: QPointF, r: float, cor_, alt: float = 0.32, coroa: bool = False):
    """Peça de damas em pé: lateral, tampa com sulcos e brilho."""
    base = pt.cor(cor_)
    a = r * alt
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(base.darker(165))
    p.drawEllipse(QPointF(c.x(), c.y() + a), r, r * 0.55)
    p.drawRect(QRectF(c.x() - r, c.y(), 2 * r, a))
    g = QLinearGradient(QPointF(c.x() - r, 0), QPointF(c.x() + r, 0))
    g.setColorAt(0, base.darker(120))
    g.setColorAt(0.35, base)
    g.setColorAt(1, base.darker(150))
    p.setBrush(g)
    p.drawRect(QRectF(c.x() - r, c.y(), 2 * r, a * 0.92))
    p.drawEllipse(QPointF(c.x(), c.y() + a * 0.92), r, r * 0.55)
    gt = QLinearGradient(QPointF(c.x(), c.y() - r * 0.55), QPointF(c.x(), c.y() + r * 0.55))
    gt.setColorAt(0, base.lighter(125))
    gt.setColorAt(1, base)
    p.setBrush(gt)
    p.drawEllipse(c, r, r * 0.55)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(base.darker(125), max(1.0, r * 0.07)))
    p.drawEllipse(c, r * 0.68, r * 0.37)
    p.setPen(QPen(QColor(255, 255, 255, 90), max(1.0, r * 0.05)))
    p.drawArc(QRectF(c.x() - r * 0.9, c.y() - r * 0.5, r * 1.8, r * 1.0), 100 * 16, 70 * 16)
    if coroa:
        _coroa(p, c, r * 0.42, pt.cor("amarelo"))
    p.restore()


def _coroa(p, c: QPointF, s: float, cor_):
    path = QPainterPath(QPointF(c.x() - s, c.y() + s * 0.45))
    path.lineTo(c.x() - s, c.y() - s * 0.35)
    path.lineTo(c.x() - s * 0.5, c.y() + s * 0.05)
    path.lineTo(c.x(), c.y() - s * 0.6)
    path.lineTo(c.x() + s * 0.5, c.y() + s * 0.05)
    path.lineTo(c.x() + s, c.y() - s * 0.35)
    path.lineTo(c.x() + s, c.y() + s * 0.45)
    path.closeSubpath()
    p.save()
    p.setPen(QPen(QColor(cor_).darker(140), max(1.0, s * 0.12), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(cor_)
    p.drawPath(path)
    p.restore()


def _placa(p, ret: QRectF, cor_, raio: float = 12):
    """Plaquinha com volume (tabuleiro em miniatura)."""
    pt.sombra(p, ret, raio, 12, 120, 6)
    b = pt.cor(cor_)
    g = QLinearGradient(ret.topLeft(), ret.bottomLeft())
    g.setColorAt(0, b.lighter(118))
    g.setColorAt(1, b.darker(118))
    p.save()
    p.setPen(QPen(QColor(255, 255, 255, 28), 1.2))
    p.setBrush(g)
    p.drawRoundedRect(ret, raio, raio)
    p.restore()


def _carta(p, ret: QRectF, face, ang: float = 0.0, raio: float = 9, borda=None):
    p.save()
    p.translate(ret.center())
    p.rotate(ang)
    r = QRectF(-ret.width() / 2, -ret.height() / 2, ret.width(), ret.height())
    pt.sombra(p, r, raio, 10, 110, 5)
    p.setPen(QPen(pt.cor(borda) if borda is not None else QColor(0, 0, 0, 40), 1.4))
    p.setBrush(pt.cor(face))
    p.drawRoundedRect(r, raio, raio)
    p.restore()


def _coracao(p, c: QPointF, s: float, cor_):
    path = QPainterPath(QPointF(c.x(), c.y() + s * 0.9))
    path.cubicTo(c.x() - s * 1.3, c.y() + s * 0.05, c.x() - s * 0.75, c.y() - s * 1.0, c.x(), c.y() - s * 0.35)
    path.cubicTo(c.x() + s * 0.75, c.y() - s * 1.0, c.x() + s * 1.3, c.y() + s * 0.05, c.x(), c.y() + s * 0.9)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor(cor_))
    p.drawPath(path)
    p.restore()


def _dado(p, c: QPointF, s: float, n: int, ang: float = 0.0, face="branco", ponto="#24242C"):
    p.save()
    p.translate(c)
    p.rotate(ang)
    r = QRectF(-s / 2, -s / 2, s, s)
    pt.sombra(p, r, s * 0.22, 8, 120, 4)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, pt.cor(face))
    g.setColorAt(1, pt.cor(face).darker(118))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(r, s * 0.22, s * 0.22)
    pos = {1: [(0, 0)], 2: [(-1, -1), (1, 1)], 3: [(-1, -1), (0, 0), (1, 1)],
           4: [(-1, -1), (1, -1), (-1, 1), (1, 1)], 5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
           6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)]}[n]
    p.setBrush(pt.cor(ponto))
    for dx, dy in pos:
        p.drawEllipse(QPointF(dx * s * 0.25, dy * s * 0.25), s * 0.085, s * 0.085)
    p.restore()


def _txt(p, ret, s, px, c, display=True, peso=700):
    pt.texto(p, ret, s, px, c, peso=peso, display=display, quebra=False)


# ================================================================ um por jogo
def damas(p, r, h, f):
    c = r.center() + QPointF(0, 10)
    _sombra_chao(p, c + QPointF(0, 30), 90, 14)
    # tabuleirinho em perspectiva (losango) por baixo
    p.save()
    p.translate(c + QPointF(0, 18))
    p.scale(1, 0.42)
    p.rotate(45)
    s = 34
    p.setPen(Qt.NoPen)
    for i in range(-2, 2):
        for j in range(-2, 2):
            p.setBrush(QColor("#E9D3AE") if (i + j) % 2 else QColor("#7A4E33"))
            p.drawRect(QRectF(i * s, j * s, s, s))
    p.restore()
    _peca_cilindro(p, c + QPointF(-34, 0), 26, ROSA)
    _peca_cilindro(p, c + QPointF(-34, -10), 26, ROSA)
    u = pt.suave(f) if f < 1 else 1.0
    salto = _bump(f) * 34
    x = -2 + 36 * (u if h > 0 else 1.0)
    _peca_cilindro(p, c + QPointF(x, -14 - salto), 26, MENTA, coroa=True)


def velha(p, r, h, f):
    g = QRectF(0, 0, 112, 112)
    g.moveCenter(r.center())
    casa = g.width() / 3
    p.save()
    p.setPen(QPen(pt.cor("texto2", 150), 6, Qt.SolidLine, Qt.RoundCap))
    for k in (1, 2):
        p.drawLine(QPointF(g.left() + k * casa, g.top() + 4), QPointF(g.left() + k * casa, g.bottom() - 4))
        p.drawLine(QPointF(g.left() + 4, g.top() + k * casa), QPointF(g.right() - 4, g.top() + k * casa))

    def xis(i):
        cc = QPointF(g.left() + (i % 3 + 0.5) * casa, g.top() + (i // 3 + 0.5) * casa)
        q = casa * 0.24
        p.setPen(QPen(pt.cor(ROSA), 8, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(cc + QPointF(-q, -q), cc + QPointF(q, q))
        p.drawLine(cc + QPointF(-q, q), cc + QPointF(q, -q))

    def bola(i, frac=1.0):
        cc = QPointF(g.left() + (i % 3 + 0.5) * casa, g.top() + (i // 3 + 0.5) * casa)
        q = casa * 0.26
        p.setPen(QPen(pt.cor(MENTA), 8, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(cc.x() - q, cc.y() - q, 2 * q, 2 * q), 90 * 16, int(-360 * 16 * frac))

    xis(0)
    xis(4)
    bola(2)
    bola(6)
    frac = pt.sair(f) if h > 0 else 0.0
    if frac > 0.02:
        bola(8, frac)
    p.restore()


def lig4(p, r, h, f):
    cols, lins = 5, 4
    casa = 26
    g = QRectF(0, 0, cols * casa + 16, lins * casa + 16)
    g.moveCenter(r.center() + QPointF(0, 10))
    _placa(p, g, "#2E4A9E", 14)
    pecas = {(0, 3): ROSA, (1, 3): MENTA, (2, 3): ROSA, (2, 2): MENTA, (3, 3): MENTA, (1, 2): ROSA,
             (4, 3): ROSA, (3, 2): ROSA}
    p.save()
    for cc in range(cols):
        for ll in range(lins):
            ctr = QPointF(g.left() + 8 + (cc + 0.5) * casa, g.top() + 8 + (ll + 0.5) * casa)
            q = pecas.get((cc, ll))
            if q:
                pt.disco(p, ctr, casa * 0.4, q, sombra_chao=False)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#151A2E"))
                p.drawEllipse(ctr, casa * 0.38, casa * 0.38)
    # a peça que cai no hover (coluna 3, para em cima da (3,2))
    if h > 0:
        alvo = QPointF(g.left() + 8 + 3.5 * casa, g.top() + 8 + 1.5 * casa)
        topo = g.top() - casa * 1.2
        y = topo + (alvo.y() - topo) * pt.quique(f)
        pt.disco(p, QPointF(alvo.x(), y), casa * 0.4, MENTA, sombra_chao=False)
    else:
        pt.disco(p, QPointF(g.left() + 8 + 3.5 * casa, g.top() - casa * 0.55), casa * 0.4, MENTA)
    p.restore()


def reversi(p, r, h, f):
    g = QRectF(0, 0, 120, 120)
    g.moveCenter(r.center() + QPointF(0, 4))
    _placa(p, g, "#2F6B55", 14)
    s = g.width() / 4
    p.save()
    p.setPen(QPen(QColor(0, 0, 0, 60), 1.4))
    for k in (1, 2, 3):
        p.drawLine(QPointF(g.left() + k * s, g.top() + 6), QPointF(g.left() + k * s, g.bottom() - 6))
        p.drawLine(QPointF(g.left() + 6, g.top() + k * s), QPointF(g.right() - 6, g.top() + k * s))
    p.restore()
    pos = [((1, 1), ROSA), ((2, 1), MENTA), ((1, 2), MENTA), ((2, 2), ROSA), ((3, 1), ROSA)]
    for (cx, cy), q in pos:
        ctr = QPointF(g.left() + (cx + 0.5) * s, g.top() + (cy + 0.5) * s)
        if (cx, cy) == (2, 1) and h > 0:
            u = pt.suave(f)
            larg = abs(math.cos(math.pi * u))
            p.save()
            p.translate(ctr + QPointF(0, -_bump(f) * 10))
            p.scale(max(0.06, larg), 1)
            pt.disco(p, QPointF(0, 0), s * 0.38, MENTA if u < 0.5 else ROSA, sombra_chao=False)
            p.restore()
        else:
            pt.disco(p, ctr, s * 0.38, q)


def naval(p, r, h, f):
    c = r.center()
    bob = math.sin(f * math.pi * 2) * 4 * (1 if h > 0 else 0)
    # água: três ondas
    p.save()
    for k, a in enumerate((150, 100, 60)):
        p.setPen(QPen(pt.cor("ceu", a), 4, Qt.SolidLine, Qt.RoundCap))
        y = c.y() + 26 + k * 13
        path = QPainterPath(QPointF(c.x() - 96 + k * 10, y))
        for i in range(6):
            x0 = c.x() - 96 + k * 10 + i * 32
            path.quadTo(QPointF(x0 + 8, y - 7), QPointF(x0 + 16, y))
            path.quadTo(QPointF(x0 + 24, y + 7), QPointF(x0 + 32, y))
        p.drawPath(path)
    # barco
    p.translate(0, bob)
    casco = QPainterPath(QPointF(c.x() - 70, c.y() + 2))
    casco.lineTo(c.x() + 74, c.y() + 2)
    casco.quadTo(QPointF(c.x() + 62, c.y() + 26), QPointF(c.x() + 44, c.y() + 28))
    casco.lineTo(c.x() - 52, c.y() + 28)
    casco.quadTo(QPointF(c.x() - 64, c.y() + 22), QPointF(c.x() - 70, c.y() + 2))
    g = QLinearGradient(QPointF(0, c.y()), QPointF(0, c.y() + 28))
    g.setColorAt(0, QColor("#DCE3EE"))
    g.setColorAt(1, QColor("#8E9AB0"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(casco)
    p.setBrush(pt.cor("vermelho"))
    p.drawRect(QRectF(c.x() - 62, c.y() + 15, 120, 5))
    p.setBrush(QColor("#C7CFDC"))
    p.drawRoundedRect(QRectF(c.x() - 30, c.y() - 22, 54, 26), 6, 6)
    p.setBrush(QColor("#9AA6BA"))
    p.drawRoundedRect(QRectF(c.x() - 12, c.y() - 44, 22, 24), 4, 4)
    p.setBrush(QColor("#1B1B21"))
    for k in range(3):
        p.drawEllipse(QPointF(c.x() - 18 + k * 15, c.y() - 9), 3.2, 3.2)
    p.restore()
    # mira
    m = QPointF(r.right() - 34, r.top() + 34)
    p.save()
    p.setPen(QPen(pt.cor("vermelho", 220), 3))
    p.setBrush(Qt.NoBrush)
    rr = 14 + 3 * _bump(f) * (1 if h > 0 else 0)
    p.drawEllipse(m, rr, rr)
    p.drawLine(m + QPointF(-rr - 6, 0), m + QPointF(-rr + 5, 0))
    p.drawLine(m + QPointF(rr - 5, 0), m + QPointF(rr + 6, 0))
    p.drawLine(m + QPointF(0, -rr - 6), m + QPointF(0, -rr + 5))
    p.drawLine(m + QPointF(0, rr - 5), m + QPointF(0, rr + 6))
    p.restore()


def mancala(p, r, h, f):
    b = QRectF(0, 0, 196, 84)
    b.moveCenter(r.center() + QPointF(0, 6))
    pt.sombra(p, b, 42, 14, 130, 7)
    g = QLinearGradient(b.topLeft(), b.bottomLeft())
    g.setColorAt(0, QColor("#B97A4A"))
    g.setColorAt(1, QColor("#7C4A2A"))
    p.save()
    p.setPen(QPen(QColor(255, 255, 255, 35), 1.2))
    p.setBrush(g)
    p.drawRoundedRect(b, 42, 42)
    p.setPen(Qt.NoPen)
    cores = ["humano", "atlas", "amarelo", "ceu", "lilas"]
    for k in range(4):
        for lado in (0, 1):
            ctr = QPointF(b.left() + 52 + k * 31, b.top() + 24 + lado * 36)
            p.setBrush(QColor("#5A321C"))
            p.drawEllipse(ctr, 12, 11)
            for s in range(2 + (k + lado) % 2):
                pulo = _bump(pt.limitar(f * 1.4 - k * 0.1)) * 9 if h > 0 and lado == 0 else 0
                q = ctr + QPointF(-5 + s * 5, (-2 + (s % 2) * 4) - pulo)
                pt.disco(p, q, 3.6, cores[(k + s + lado) % 5], sombra_chao=False)
    for x in (b.left() + 22, b.right() - 22):
        p.setBrush(QColor("#5A321C"))
        p.drawRoundedRect(QRectF(x - 13, b.top() + 14, 26, b.height() - 28), 13, 13)
    p.restore()


def pontinhos(p, r, h, f):
    s = 36
    g = QRectF(0, 0, 3 * s, 3 * s)
    g.moveCenter(r.center())
    p.save()
    caixa = QRectF(g.left(), g.top(), s, s)
    pt.caixa(p, caixa.adjusted(4, 4, -4, -4), pt.cor(ROSA, 90), 6)
    caixa2 = QRectF(g.left() + s, g.top() + s, s, s)
    pt.caixa(p, caixa2.adjusted(4, 4, -4, -4), pt.cor(MENTA, 90), 6)

    def linha(a, b, c_, frac=1.0):
        p.setPen(QPen(pt.cor(c_), 6, Qt.SolidLine, Qt.RoundCap))
        pa = QPointF(g.left() + a[0] * s, g.top() + a[1] * s)
        pb = QPointF(g.left() + b[0] * s, g.top() + b[1] * s)
        p.drawLine(pa, pa + (pb - pa) * frac)

    for a, b, c_ in (((0, 0), (1, 0), ROSA), ((0, 0), (0, 1), ROSA), ((1, 0), (1, 1), ROSA),
                     ((0, 1), (1, 1), ROSA), ((1, 1), (2, 1), MENTA), ((1, 2), (2, 2), MENTA),
                     ((1, 1), (1, 2), MENTA), ((2, 0), (3, 0), ROSA), ((3, 1), (3, 2), MENTA)):
        linha(a, b, c_)
    linha((2, 1), (2, 2), MENTA, pt.sair(f) if h > 0 else 1.0)
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor("texto"))
    for i in range(4):
        for j in range(4):
            p.drawEllipse(QPointF(g.left() + i * s, g.top() + j * s), 5, 5)
    p.restore()


def ludo(p, r, h, f):
    g = QRectF(0, 0, 118, 118)
    g.moveCenter(r.center() + QPointF(-30, 4))
    _placa(p, g, "#EDE6DA", 14)
    q = g.width() / 2
    cores = ["vermelho", "atlas", "amarelo", "ceu"]
    p.save()
    p.setPen(Qt.NoPen)
    for k, (dx, dy) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        rr = QRectF(g.left() + dx * q + 7, g.top() + dy * q + 7, q - 14, q - 14)
        p.setBrush(pt.cor(cores[k]))
        p.drawRoundedRect(rr, 9, 9)
        p.setBrush(QColor(255, 255, 255, 200))
        p.drawEllipse(rr.center(), rr.width() * 0.26, rr.width() * 0.26)
    p.setBrush(QColor("#EDE6DA"))
    p.drawRect(QRectF(g.center().x() - 11, g.top() + 7, 22, g.height() - 14))
    p.drawRect(QRectF(g.left() + 7, g.center().y() - 11, g.width() - 14, 22))
    p.restore()
    # peão
    base = QPointF(r.center().x() + 58, r.center().y() + 34 - _bump(f) * 26 * (1 if h > 0 else 0))
    _sombra_chao(p, QPointF(base.x(), r.center().y() + 38), 24, 6)
    _peao(p, base, 30, "humano")
    _dado(p, QPointF(r.center().x() + 22, r.center().y() + 34), 26, 5,
          ang=-12 + 200 * pt.sair(f) * (1 if h > 0 else 0))


def _peao(p, base: QPointF, alt: float, cor_):
    c = pt.cor(cor_)
    p.save()
    p.setPen(Qt.NoPen)
    g = QLinearGradient(QPointF(base.x() - alt * 0.4, 0), QPointF(base.x() + alt * 0.4, 0))
    g.setColorAt(0, c.lighter(125))
    g.setColorAt(1, c.darker(140))
    p.setBrush(g)
    corpo = QPainterPath(QPointF(base.x() - alt * 0.42, base.y()))
    corpo.quadTo(QPointF(base.x() - alt * 0.15, base.y() - alt * 0.45), QPointF(base.x() - alt * 0.12, base.y() - alt * 0.7))
    corpo.lineTo(base.x() + alt * 0.12, base.y() - alt * 0.7)
    corpo.quadTo(QPointF(base.x() + alt * 0.15, base.y() - alt * 0.45), QPointF(base.x() + alt * 0.42, base.y()))
    corpo.closeSubpath()
    p.drawPath(corpo)
    p.drawEllipse(QPointF(base.x(), base.y()), alt * 0.42, alt * 0.12)
    p.restore()
    pt.disco(p, QPointF(base.x(), base.y() - alt * 0.82), alt * 0.22, cor_, sombra_chao=False)


def cobras(p, r, h, f):
    c = r.center()
    # escada
    p.save()
    p.translate(c + QPointF(-40, 2))
    p.rotate(-18)
    p.setPen(QPen(QColor("#E6B36A"), 6, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(-14, -56), QPointF(-14, 56))
    p.drawLine(QPointF(14, -56), QPointF(14, 56))
    p.setPen(QPen(QColor("#C48A45"), 5, Qt.SolidLine, Qt.RoundCap))
    for k in range(6):
        y = -46 + k * 18.5
        p.drawLine(QPointF(-14, y), QPointF(14, y))
    p.restore()
    # cobra
    fase = f * math.pi * 2 if h > 0 else 0.0
    pts = []
    for k in range(40):
        t = k / 39
        x = c.x() + 10 + t * 80
        y = c.y() + 44 - t * 90 + math.sin(t * 7 + fase) * 16 * (0.4 + 0.6 * t)
        pts.append(QPointF(x, y))
    p.save()
    for k in range(len(pts) - 1):
        w = 5 + 9 * (k / len(pts))
        p.setPen(QPen(pt.cor("verde").darker(150), w + 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(pts[k], pts[k + 1])
    for k in range(len(pts) - 1):
        w = 5 + 9 * (k / len(pts))
        p.setPen(QPen(pt.cor("verde"), w, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(pts[k], pts[k + 1])
    cab = pts[-1]
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor("verde"))
    p.drawEllipse(cab, 12, 10)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(cab + QPointF(-4, -3), 3.6, 3.6)
    p.drawEllipse(cab + QPointF(5, -3), 3.6, 3.6)
    p.setBrush(QColor("#111"))
    p.drawEllipse(cab + QPointF(-3.4, -2.6), 1.8, 1.8)
    p.drawEllipse(cab + QPointF(5.6, -2.6), 1.8, 1.8)
    p.setPen(QPen(pt.cor("vermelho"), 2, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(cab + QPointF(0, -10), cab + QPointF(0, -17))
    p.restore()


def gamao(p, r, h, f):
    b = QRectF(0, 0, 190, 100)
    b.moveCenter(r.center() + QPointF(0, 4))
    _placa(p, b, "#6B4430", 12)
    inner = b.adjusted(8, 8, -8, -8)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#E9D8B8"))
    p.drawRoundedRect(inner, 6, 6)
    w = inner.width() / 8
    for k in range(8):
        cor_ = QColor("#C0623F") if k % 2 else QColor("#3E3A48")
        p.setBrush(cor_)
        x = inner.left() + k * w
        p.drawPolygon(QPolygonF([QPointF(x + 2, inner.top()), QPointF(x + w - 2, inner.top()),
                                 QPointF(x + w / 2, inner.top() + inner.height() * 0.42)]))
        p.setBrush(QColor("#3E3A48") if k % 2 else QColor("#C0623F"))
        p.drawPolygon(QPolygonF([QPointF(x + 2, inner.bottom()), QPointF(x + w - 2, inner.bottom()),
                                 QPointF(x + w / 2, inner.bottom() - inner.height() * 0.42)]))
    p.restore()
    for k in range(3):
        pt.disco(p, QPointF(inner.left() + w * 0.5, inner.bottom() - 10 - k * 14), 8, ROSA, sombra_chao=False)
    for k in range(2):
        pt.disco(p, QPointF(inner.right() - w * 0.5, inner.top() + 10 + k * 14), 8, MENTA, sombra_chao=False)
    giro = 360 * pt.sair(f) if h > 0 else 0
    _dado(p, QPointF(b.center().x() - 18, b.center().y() - _bump(f) * 16 * (h > 0)), 28, 5, -10 + giro)
    _dado(p, QPointF(b.center().x() + 18, b.center().y() - _bump(f) * 12 * (h > 0)), 28, 3, 14 - giro)


def minado(p, r, h, f):
    c = r.center() + QPointF(-30, 6)
    # campo
    s = 30
    for i in range(3):
        for j in range(3):
            rr = QRectF(c.x() - 1.5 * s + i * s + 2, c.y() - 1.5 * s + j * s + 2, s - 4, s - 4)
            aberto = (i + j) % 3 == 0
            pt.caixa(p, rr, "#2B2B33" if aberto else "#4A4A57", 6)
            if aberto and (i, j) != (1, 1):
                _txt(p, rr, str(1 + (i + 2 * j) % 3), 17, ["ceu", "verde", "vermelho"][(i + j) % 3])
    # mina
    m = QPointF(c.x() + 92, c.y() - 6)
    p.save()
    p.setPen(QPen(QColor("#2A2A31"), 5, Qt.SolidLine, Qt.RoundCap))
    for k in range(8):
        a = math.radians(k * 45 + 22.5 * _bump(f) * (h > 0))
        p.drawLine(m, m + QPointF(math.cos(a) * 25, math.sin(a) * 25))
    p.restore()
    pt.disco(p, m, 19, "#3A3A44")
    # bandeirinha
    fb = QPointF(c.x() + 50, c.y() + 36)
    p.save()
    p.setPen(QPen(pt.cor("texto2"), 3, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(fb, fb + QPointF(0, -40))
    onda = math.sin(f * math.pi * 3) * 4 * (h > 0)
    band = QPainterPath(fb + QPointF(0, -40))
    band.quadTo(fb + QPointF(12, -38 + onda), fb + QPointF(24, -32))
    band.lineTo(fb + QPointF(0, -24))
    band.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor("vermelho"))
    p.drawPath(band)
    p.restore()


def sudoku(p, r, h, f):
    s = 32
    g = QRectF(0, 0, 3 * s, 3 * s)
    g.moveCenter(r.center())
    pt.sombra(p, g, 10, 10, 110, 5)
    pt.caixa(p, g, "#ECE9F5", 10)
    p.save()
    p.setPen(QPen(QColor("#B9B3CC"), 1.5))
    for k in (1, 2):
        p.drawLine(QPointF(g.left() + k * s, g.top()), QPointF(g.left() + k * s, g.bottom()))
        p.drawLine(QPointF(g.left(), g.top() + k * s), QPointF(g.right(), g.top() + k * s))
    p.restore()
    nums = {0: "5", 1: "3", 3: "6", 5: "1", 7: "9", 8: "8"}
    for i, n in nums.items():
        rr = QRectF(g.left() + (i % 3) * s, g.top() + (i // 3) * s, s, s)
        _txt(p, rr, n, 20, "#2B2840")
    # o número que entra no hover
    rr = QRectF(g.left() + s, g.top() + s, s, s)
    pt.brilho_casa(p, rr.adjusted(2, 2, -2, -2), "lilas", 0.6 + 0.4 * h, 6)
    k = pt.sair_back(f) if h > 0 else 1.0
    if k > 0.05:
        p.save()
        p.translate(rr.center())
        p.scale(k, k)
        _txt(p, QRectF(-s / 2, -s / 2, s, s), "7", 22, "#6D55E0")
        p.restore()


def xadrez(p, r, h, f):
    c = r.center() + QPointF(0, 8)
    _sombra_chao(p, c + QPointF(0, 44), 50, 9)
    p.save()
    p.translate(c)
    p.rotate(-8 * _bump(f) * (h > 0))
    path = QPainterPath(QPointF(-30, 42))
    path.lineTo(30, 42)
    path.quadTo(QPointF(30, 30), QPointF(20, 28))
    path.quadTo(QPointF(24, 4), QPointF(18, -14))
    path.quadTo(QPointF(12, -36), QPointF(-6, -42))
    path.lineTo(-4, -52)
    path.lineTo(-14, -40)
    path.quadTo(QPointF(-30, -30), QPointF(-34, -12))
    path.lineTo(-30, -4)
    path.quadTo(QPointF(-20, -6), QPointF(-12, -10))
    path.quadTo(QPointF(-6, 6), QPointF(-20, 28))
    path.quadTo(QPointF(-30, 30), QPointF(-30, 42))
    path.closeSubpath()
    g = QLinearGradient(QPointF(-34, 0), QPointF(30, 0))
    g.setColorAt(0, QColor("#FFE7A8"))
    g.setColorAt(1, QColor("#C8913A"))
    p.setPen(QPen(QColor("#8A5E1E"), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(g)
    p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#3A2A10"))
    p.drawEllipse(QPointF(-10, -26), 3.4, 3.4)
    p.setPen(QPen(QColor("#8A5E1E"), 2))
    p.drawLine(QPointF(-24, 34), QPointF(24, 34))
    p.restore()


def memoria(p, r, h, f):
    c = r.center()
    _carta(p, QRectF(c.x() - 82, c.y() - 46, 66, 92), "#2C3E66", -9, borda="#46598A")
    p.save()
    p.setPen(QPen(QColor(255, 255, 255, 40), 2))
    for k in range(3):
        p.drawEllipse(QPointF(c.x() - 49, c.y()), 8 + k * 8, 8 + k * 8)
    p.restore()
    # carta que vira no hover
    u = pt.suave(f) if h > 0 else 1.0
    larg = abs(math.cos(math.pi * u))
    frente = u >= 0.5
    ret = QRectF(c.x() + 6, c.y() - 50, 70, 98)
    p.save()
    p.translate(ret.center() + QPointF(0, -_bump(f) * 10 * (h > 0)))
    p.rotate(7)
    p.scale(max(0.04, larg), 1)
    rr = QRectF(-35, -49, 70, 98)
    pt.sombra(p, rr, 9, 10, 110, 5)
    pt.caixa(p, rr, "#F6F3EE" if frente else "#2C3E66", 9, borda="#D9D2C6" if frente else "#46598A",
             largura_borda=1.4)
    if frente:
        _coracao(p, QPointF(0, 0), 16, ROSA)
    p.restore()


def domino(p, r, h, f):
    c = r.center()

    def peca(ctr, ang, a, b):
        p.save()
        p.translate(ctr)
        p.rotate(ang)
        rr = QRectF(-24, -46, 48, 92)
        pt.sombra(p, rr, 9, 10, 120, 5)
        g = QLinearGradient(rr.topLeft(), rr.bottomRight())
        g.setColorAt(0, QColor("#FFFDF8"))
        g.setColorAt(1, QColor("#D9D3C6"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(rr, 9, 9)
        p.setPen(QPen(QColor("#B7AE9C"), 2))
        p.drawLine(QPointF(-16, 0), QPointF(16, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#26242C"))
        for meia, n in ((-1, a), (1, b)):
            pos = {1: [(0, 0)], 2: [(-1, -1), (1, 1)], 3: [(-1, -1), (0, 0), (1, 1)],
                   4: [(-1, -1), (1, -1), (-1, 1), (1, 1)], 5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
                   6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)]}[n]
            for dx, dy in pos:
                p.drawEllipse(QPointF(dx * 11, meia * 23 + dy * 11), 3.8, 3.8)
        p.restore()

    peca(c + QPointF(-34, 4), -14, 6, 3)
    tomb = pt.sair(f) * 14 if h > 0 else 0
    peca(c + QPointF(30, -2 - _bump(f) * 8 * (h > 0)), 12 + tomb, 2, 5)


def _leque(p, c: QPointF, faces, abrir: float, w: float, h: float, sobe_meio: float = 0.0):
    """Três cartas em leque girando em volta de um ponto abaixo delas (como na mão)."""
    from hud.miniapps.festa import cartas as K
    for k, face in enumerate(faces):
        ang = (k - 1) * (17 + 8 * abrir)
        a = math.radians(ang)
        raio = h * 0.62
        ctr = QPointF(c.x() + math.sin(a) * raio, c.y() - math.cos(a) * raio - sobe_meio * (k == 1))
        K.carta(p, K.ret_em(ctr, w, h), face, ang)


def uno(p, r, h, f):
    from hud.miniapps.festa import cartas as K
    abrir = h * pt.sair(f) if h > 0 else 0.0
    _leque(p, r.center() + QPointF(0, 70), [K.face_cores("vermelho", "7"), K.face_cores("amarelo", "+2"),
                                            K.face_cores("azul", "9")], abrir, 62, 90)


def truco(p, r, h, f):
    from hud.miniapps.festa import cartas as K
    abrir = pt.sair(f) if h > 0 else 0.0
    _leque(p, r.center() + QPointF(0, 72), [K.face_baralho("A", "espadas"), K.face_baralho("7", "copas"),
                                            K.face_baralho("3", "paus", True)], abrir, 62, 90, 6 * abrir)


def forca(p, r, h, f):
    c = r.center()
    sobe = _bump(f) * 10 * (h > 0)
    baloes = [(-34, -24, ROSA), (0, -38, "amarelo"), (32, -22, "ceu"), (-12, -8, MENTA), (18, -6, "lilas")]
    p.save()
    no = QPointF(c.x(), c.y() + 44)
    for dx, dy, cc in baloes:
        b = QPointF(c.x() + dx, c.y() + dy - sobe * (1 + abs(dx) / 40))
        p.setPen(QPen(pt.cor("texto2", 140), 1.4))
        path = QPainterPath(b + QPointF(0, 18))
        path.quadTo(QPointF((b.x() + no.x()) / 2 + 6, (b.y() + no.y()) / 2), no)
        p.drawPath(path)
    for dx, dy, cc in baloes:
        b = QPointF(c.x() + dx, c.y() + dy - sobe * (1 + abs(dx) / 40))
        base = pt.cor(cc)
        from PySide6.QtGui import QRadialGradient
        g = QRadialGradient(b + QPointF(-5, -7), 22)
        g.setColorAt(0, base.lighter(130))
        g.setColorAt(1, base.darker(115))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(b, 15, 18)
        p.setBrush(base.darker(120))
        p.drawPolygon(QPolygonF([b + QPointF(-3, 19), b + QPointF(3, 19), b + QPointF(0, 15)]))
        p.setBrush(QColor(255, 255, 255, 120))
        p.drawEllipse(b + QPointF(-6, -8), 3.5, 5)
    p.restore()
    # letrinhas embaixo
    for k, ch in enumerate("F_R_A"):
        x = c.x() - 66 + k * 30
        rr = QRectF(x, c.y() + 48, 26, 24)
        if ch == "_":
            p.save()
            p.setPen(QPen(pt.cor("texto2"), 3, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x + 4, rr.bottom()), QPointF(x + 22, rr.bottom()))
            p.restore()
        else:
            _txt(p, rr, ch, 20, "texto")


def stop(p, r, h, f):
    c = r.center()
    # relógio
    rel = QPointF(c.x() + 46, c.y() + 2)
    pt.disco(p, rel, 40, "#ECE9F5")
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor("cartas" if False else "palavras", 210))
    frac = 0.7 + 0.3 * pt.sair(f) if h > 0 else 0.7
    p.drawPie(QRectF(rel.x() - 30, rel.y() - 30, 60, 60), 90 * 16, int(-360 * 16 * frac))
    p.setBrush(QColor("#ECE9F5"))
    p.drawEllipse(rel, 7, 7)
    p.setBrush(QColor("#9A93B6"))
    p.drawRoundedRect(QRectF(rel.x() - 7, rel.y() - 52, 14, 10), 3, 3)
    p.restore()
    # letra sorteada
    t = QRectF(c.x() - 92, c.y() - 36, 76, 76)
    p.save()
    p.translate(t.center())
    p.rotate(-8 + 16 * _bump(f) * (h > 0))
    rr = QRectF(-38, -38, 76, 76)
    pt.sombra(p, rr, 16, 10, 120, 5)
    pt.caixa(p, rr, "#FFD36E", 16)
    _txt(p, rr, "A", 50, "#5A3E00")
    p.restore()


def quiz(p, r, h, f):
    c = r.center()
    b = QRectF(c.x() - 58, c.y() - 46, 116, 80)
    p.save()
    p.translate(0, -_bump(f) * 8 * (h > 0))
    pt.sombra(p, b, 24, 12, 110, 6)
    path = QPainterPath()
    path.addRoundedRect(b, 26, 26)
    cauda = QPainterPath(QPointF(b.left() + 26, b.bottom() - 4))
    cauda.lineTo(b.left() + 14, b.bottom() + 22)
    cauda.lineTo(b.left() + 50, b.bottom() - 4)
    cauda.closeSubpath()
    path = path.united(cauda)
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor("lilas"))
    p.drawPath(path)
    p.translate(b.center())
    p.rotate(-10 + 20 * _bump(f) * (h > 0))
    _txt(p, QRectF(-40, -40, 80, 80), "?", 58, "#2B1F66")
    p.restore()
    for k, cc in enumerate((ROSA, MENTA, "amarelo")):
        pt.disco(p, QPointF(c.x() + 74, c.y() - 30 + k * 26), 8, cc, sombra_chao=False)


def filme(p, r, h, f):
    c = r.center() + QPointF(0, 10)
    corpo = QRectF(c.x() - 66, c.y() - 22, 132, 70)
    pt.sombra(p, corpo, 10, 12, 120, 6)
    pt.caixa(p, corpo, "#26262E", 10)
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 30))
    p.drawRect(QRectF(corpo.left(), corpo.top() + 12, corpo.width(), 3))
    _txt(p, corpo.adjusted(0, 16, 0, 0), "CENA 1", 15, "texto2", display=True)
    # claquete
    ang = -26 + 26 * (pt.quique(f) if h > 0 else 0.0)
    p.translate(QPointF(corpo.left(), corpo.top()))
    p.rotate(ang)
    tampa = QRectF(0, -22, 132, 20)
    p.setBrush(QColor("#EDEDF1"))
    p.drawRoundedRect(tampa, 4, 4)
    p.setBrush(QColor("#26262E"))
    for k in range(5):
        x = 6 + k * 28
        p.drawPolygon(QPolygonF([QPointF(x, -22), QPointF(x + 13, -22), QPointF(x + 4, -2), QPointF(x - 9, -2)]))
    p.restore()


def ppt(p, r, h, f):
    c = r.center()
    giro = 12 * _bump(f) * (h > 0)
    # pedra
    p.save()
    p.translate(c + QPointF(-70, 12))
    p.rotate(-giro)
    pedra = QPolygonF([QPointF(-26, 8), QPointF(-18, -16), QPointF(4, -24), QPointF(24, -10),
                       QPointF(26, 12), QPointF(6, 24), QPointF(-16, 22)])
    g = QLinearGradient(QPointF(-20, -20), QPointF(20, 20))
    g.setColorAt(0, QColor("#B7B3C4"))
    g.setColorAt(1, QColor("#6E6A7C"))
    p.setPen(QPen(QColor("#55515F"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(g)
    p.drawPolygon(pedra)
    p.restore()
    # papel
    p.save()
    p.translate(c + QPointF(0, -6))
    p.rotate(6 + giro)
    rr = QRectF(-24, -30, 48, 62)
    pt.sombra(p, rr, 4, 8, 90, 4)
    pt.caixa(p, rr, "#F7F4EE", 4)
    p.setPen(QPen(QColor("#B9C8E0"), 2))
    for k in range(5):
        p.drawLine(QPointF(-16, -18 + k * 10), QPointF(16, -18 + k * 10))
    p.restore()
    # tesoura
    p.save()
    p.translate(c + QPointF(70, 10))
    ab = 14 + 14 * _bump(f) * (h > 0)
    for s in (-1, 1):
        p.save()
        p.rotate(s * ab)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#D9DEE8"))
        p.drawPolygon(QPolygonF([QPointF(-3, 0), QPointF(3, 0), QPointF(1.5, -40), QPointF(-1, -40)]))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(pt.cor(ROSA), 5))
        p.drawEllipse(QPointF(s * 3, 14), 8, 10)
        p.restore()
    p.restore()


def adivinha(p, r, h, f):
    c = r.center()
    b = QRectF(c.x() - 52, c.y() - 40, 104, 80)
    pt.sombra(p, b, 20, 12, 110, 6)
    pt.caixa(p, b, "#1F3346", 20, borda=pt.cor("ceu", 120), largura_borda=1.5)
    _txt(p, b, "42", 50, "ceu")
    d = 6 * _bump(f) * (h > 0)
    p.save()
    p.setPen(Qt.NoPen)
    for s, cc in ((-1, "humano"), (1, "atlas")):
        y = c.y() + s * 22 + s * d
        x = c.x() + 82
        p.setBrush(pt.cor(cc))
        p.drawPolygon(QPolygonF([QPointF(x - 13, y - s * 7), QPointF(x + 13, y - s * 7), QPointF(x, y + s * 9)]))
    p.restore()
    _txt(p, QRectF(c.x() - 108, c.y() - 26, 40, 52), "?", 44, "texto2")


def tabuada(p, r, h, f):
    c = r.center()
    tiles = [("6", "#2A2A33", "texto"), ("×", "#2A2A33", "verde"), ("7", "#2A2A33", "texto")]
    for k, (s, fundo_, cc) in enumerate(tiles):
        d = _bump(pt.limitar(f * 1.3 - k * 0.15)) * 12 * (h > 0)
        rr = QRectF(c.x() - 96 + k * 50, c.y() - 34 - d, 44, 52)
        pt.sombra(p, rr, 10, 8, 110, 4)
        pt.caixa(p, rr, fundo_, 10)
        _txt(p, rr, s, 30, cc)
    rr = QRectF(c.x() + 58, c.y() - 34, 52, 52)
    pt.sombra(p, rr, 10, 8, 110, 4)
    pt.caixa(p, rr, "verde", 12)
    _txt(p, rr, "42", 26, "#173A10")
    _txt(p, QRectF(c.x() + 40, c.y() - 34, 20, 52), "=", 26, "texto2")


def pong(p, r, h, f):
    c = r.center()
    campo = QRectF(c.x() - 96, c.y() - 50, 192, 100)
    pt.caixa(p, campo, "#15151B", 14, borda=pt.cor("linha"), largura_borda=1.4)
    p.save()
    p.setPen(QPen(pt.cor("texto2", 70), 2, Qt.DashLine))
    p.drawLine(QPointF(c.x(), campo.top() + 8), QPointF(c.x(), campo.bottom() - 8))
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor(ROSA))
    p.drawRoundedRect(QRectF(campo.left() + 10, c.y() - 26, 9, 42), 4.5, 4.5)
    p.setBrush(pt.cor(MENTA))
    p.drawRoundedRect(QRectF(campo.right() - 19, c.y() - 12, 9, 42), 4.5, 4.5)
    u = pt.suave(f) if h > 0 else 0.62
    pts = [QPointF(campo.left() + 30 + (campo.width() - 60) * (u - k * 0.05),
                   c.y() - 6 + math.sin((u - k * 0.05) * math.pi * 1.5) * 26) for k in range(5)]
    for k in range(4, -1, -1):
        p.setBrush(pt.cor("amarelo", 255 if k == 0 else 60 - k * 10))
        rr = 7 - k * 0.8
        p.drawEllipse(pts[k], rr, rr)
    p.restore()


def cobrinha(p, r, h, f):
    c = r.center()
    s = 20
    caminho = [(-4, 1), (-3, 1), (-2, 1), (-2, 0), (-1, 0), (0, 0), (1, 0), (1, -1), (2, -1)]
    avanco = pt.sair(f) if h > 0 else 0.0
    p.save()
    p.setPen(Qt.NoPen)
    n = len(caminho)
    for k, (x, y) in enumerate(caminho):
        ctr = QPointF(c.x() + x * s + avanco * s * 0.5, c.y() + y * s)
        t = k / (n - 1)
        rr = QRectF(ctr.x() - s * 0.46, ctr.y() - s * 0.46, s * 0.92, s * 0.92)
        p.setBrush(pt.misturar(pt.cor("verde").darker(130), pt.cor("verde"), t))
        p.drawRoundedRect(rr, 7, 7)
    cab = QPointF(c.x() + 2 * s + avanco * s * 0.5, c.y() - s)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(cab + QPointF(2, -4), 3.6, 3.6)
    p.drawEllipse(cab + QPointF(2, 4), 3.6, 3.6)
    p.setBrush(QColor("#111"))
    p.drawEllipse(cab + QPointF(3, -4), 1.8, 1.8)
    p.drawEllipse(cab + QPointF(3, 4), 1.8, 1.8)
    p.restore()
    # maçã
    m = QPointF(c.x() + 84, c.y() - 20)
    k = 1 - 0.25 * _bump(f) * (h > 0)
    pt.disco(p, m, 13 * k, "vermelho")
    p.save()
    p.setPen(QPen(QColor("#6B4A2A"), 2.4, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(m + QPointF(0, -12 * k), m + QPointF(2, -19 * k))
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor("verde"))
    p.drawEllipse(m + QPointF(7, -17 * k), 5, 3)
    p.restore()


DESENHOS = {n: globals()[n] for n in (
    "damas", "velha", "lig4", "reversi", "naval", "mancala", "pontinhos", "ludo", "cobras", "gamao",
    "minado", "sudoku", "xadrez", "memoria", "domino", "uno", "truco", "forca", "stop", "quiz",
    "filme", "ppt", "adivinha", "tabuada", "pong", "cobrinha")}


def desenhar(p: QPainter, id_: str, ret: QRectF, h: float = 0.0, f: float = 1.0) -> bool:
    """Pinta a ilustração do jogo. False se não tem desenho próprio."""
    fn = DESENHOS.get(id_)
    if fn is None:
        return False
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    try:
        fn(p, ret, h, f)
    finally:
        p.restore()
    return True
