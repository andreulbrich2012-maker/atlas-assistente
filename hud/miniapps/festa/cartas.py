"""Cartas desenhadas à mão (QPainter, nada de fonte de símbolo nem emoji) e a mesa de feltro.

    naipe(p, nome, centro, tam, cor)              copas, ouros, espadas, paus (vetoriais)
    carta(p, ret, desenho, chave, ang, levanta, apagada, brilho)
                                                  pinta uma carta com sombra, giro e "levanta"
    verso                                         o verso da casa: tinta escura, trama fina e a gotinha
    face_cores(cor, valor)                        cartas coloridas (gotinha no meio, símbolos próprios)
    face_baralho(valor, naipe, manilha)           baralho do truco (papel, índices, pips, figuras)
    mesa(p, ret, base)                            feltro com borda de couro, costura e textura

As faces são pintadas uma vez num QImage (2x) e guardadas: a mão inteira redesenha barato
durante as animações. A sombra, o giro e o "levantar" ficam fora do cache.
"""
from __future__ import annotations

import math
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)

from hud.miniapps.festa import pintura as pt

TINTA = QColor("#26242C")          # preto do baralho
RUBI = QColor("#E0434F")           # vermelho do baralho
PAPEL = QColor("#FBF8F2")
BORDA_PAPEL = QColor("#D9D2C6")
OURO = QColor("#F2C35E")

CORES_CARTA = {                    # cartas coloridas: um tom mais cheio que o da interface
    "vermelho": QColor("#F25C6E"),
    "amarelo": QColor("#F7C74F"),
    "verde": QColor("#7DD36A"),
    "azul": QColor("#5BB3F5"),
    "preto": QColor("#24242C"),
}
ESCALA = 2.0                       # resolução do cache (a janela escala 1600x900 até ~2x)
_CACHE: dict = {}


# ---------------------------------------------------------------- naipes
def naipe_path(nome: str, c: QPointF, s: float) -> QPainterPath:
    """Contorno do naipe com altura ~2s centrado em c."""
    x, y = c.x(), c.y()
    path = QPainterPath()
    path.setFillRule(Qt.WindingFill)
    if nome == "copas":
        path.moveTo(x, y + s * 0.95)
        path.cubicTo(x - s * 0.35, y + s * 0.55, x - s * 1.05, y + s * 0.1, x - s * 1.0, y - s * 0.38)
        path.cubicTo(x - s * 0.95, y - s * 0.95, x - s * 0.2, y - s * 1.05, x, y - s * 0.5)
        path.cubicTo(x + s * 0.2, y - s * 1.05, x + s * 0.95, y - s * 0.95, x + s * 1.0, y - s * 0.38)
        path.cubicTo(x + s * 1.05, y + s * 0.1, x + s * 0.35, y + s * 0.55, x, y + s * 0.95)
    elif nome == "ouros":
        path.moveTo(x, y - s)
        path.quadTo(x + s * 0.3, y - s * 0.3, x + s * 0.78, y)
        path.quadTo(x + s * 0.3, y + s * 0.3, x, y + s)
        path.quadTo(x - s * 0.3, y + s * 0.3, x - s * 0.78, y)
        path.quadTo(x - s * 0.3, y - s * 0.3, x, y - s)
    elif nome == "espadas":
        path.moveTo(x, y - s * 1.0)
        path.cubicTo(x + s * 0.3, y - s * 0.55, x + s * 1.05, y - s * 0.2, x + s * 1.0, y + s * 0.3)
        path.cubicTo(x + s * 0.95, y + s * 0.78, x + s * 0.35, y + s * 0.85, x + s * 0.08, y + s * 0.42)
        path.quadTo(x + s * 0.2, y + s * 0.85, x + s * 0.48, y + s * 1.0)
        path.lineTo(x - s * 0.48, y + s * 1.0)
        path.quadTo(x - s * 0.2, y + s * 0.85, x - s * 0.08, y + s * 0.42)
        path.cubicTo(x - s * 0.35, y + s * 0.85, x - s * 0.95, y + s * 0.78, x - s * 1.0, y + s * 0.3)
        path.cubicTo(x - s * 1.05, y - s * 0.2, x - s * 0.3, y - s * 0.55, x, y - s * 1.0)
    else:  # paus
        r = s * 0.47
        path.addEllipse(QPointF(x, y - s * 0.5), r, r)
        path.addEllipse(QPointF(x - s * 0.52, y + s * 0.12), r, r)
        path.addEllipse(QPointF(x + s * 0.52, y + s * 0.12), r, r)
        path.addEllipse(QPointF(x, y + s * 0.02), r * 0.5, r * 0.5)
        haste = QPainterPath(QPointF(x - s * 0.07, y + s * 0.1))
        haste.quadTo(x - s * 0.12, y + s * 0.8, x - s * 0.45, y + s * 1.0)
        haste.lineTo(x + s * 0.45, y + s * 1.0)
        haste.quadTo(x + s * 0.12, y + s * 0.8, x + s * 0.07, y + s * 0.1)
        haste.closeSubpath()
        path = path.united(haste)
    return path


def cor_naipe(nome: str) -> QColor:
    return RUBI if nome in ("copas", "ouros") else TINTA


def naipe(p: QPainter, nome: str, c: QPointF, s: float, cor=None, brilho: bool = True):
    """Naipe cheio, com um fio de luz no alto (parece impresso em papel bom)."""
    cc = QColor(cor) if cor is not None else cor_naipe(nome)
    path = naipe_path(nome, c, s)
    p.save()
    p.setPen(Qt.NoPen)
    g = QLinearGradient(QPointF(c.x(), c.y() - s), QPointF(c.x(), c.y() + s))
    g.setColorAt(0, cc.lighter(118))
    g.setColorAt(1, cc.darker(112))
    p.setBrush(g)
    p.drawPath(path)
    if brilho and s > 7:
        p.setClipPath(path)
        p.setBrush(QColor(255, 255, 255, 46))
        p.drawEllipse(QPointF(c.x() - s * 0.4, c.y() - s * 0.45), s * 0.32, s * 0.2)
    p.restore()


# ---------------------------------------------------------------- cache e carta genérica
def _cacheado(chave, w: float, h: float, pintar: Callable[[QPainter, QRectF], None]) -> QImage:
    k = (chave, int(round(w)), int(round(h)))
    img = _CACHE.get(k)
    if img is None:
        if len(_CACHE) > 260:
            _CACHE.clear()
        img = QImage(int(math.ceil(w * ESCALA)), int(math.ceil(h * ESCALA)),
                     QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        q = QPainter(img)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.TextAntialiasing)
        q.scale(ESCALA, ESCALA)
        pintar(q, QRectF(0, 0, w, h))
        q.end()
        _CACHE[k] = img
    return img


def raio_de(r: QRectF) -> float:
    return min(r.width(), r.height()) * 0.11


def carta(p: QPainter, ret: QRectF, desenho, ang: float = 0.0, levanta: float = 0.0,
          apagada: float = 0.0, brilho=None, brilho_forca: float = 1.0, escala: float = 1.0,
          sombra: bool = True, sx: float = 1.0):
    """Pinta a carta `desenho` = (chave, função(p, r)) em ret, girada `ang` graus em volta do
    centro. levanta 0..1 = a carta sobe e a sombra cresce; apagada 0..1 escurece (não serve);
    brilho = cor do contorno brilhante (jogável, manilha, vencedora); sx < 1 achata na
    horizontal (a carta virando)."""
    if escala <= 0.02 or abs(sx) < 0.02:
        return
    chave, funcao = desenho
    w, h = ret.width(), ret.height()
    p.save()
    p.translate(ret.center() + QPointF(0, -14 * levanta))
    p.rotate(ang)
    p.scale(escala * sx, escala)
    r = QRectF(-w / 2, -h / 2, w, h)
    raio = raio_de(r)
    if sombra:
        pt.sombra(p, r, raio, 8 + 14 * levanta, int(110 + 50 * levanta), 4 + 10 * levanta)
    if brilho is not None and brilho_forca > 0.01:
        p.setPen(Qt.NoPen)
        for k in range(4):
            e = 2 + k * 3.2
            p.setBrush(pt.cor(brilho, int(70 * brilho_forca / (k + 1))))
            p.drawRoundedRect(r.adjusted(-e, -e, e, e), raio + e, raio + e)
    p.drawImage(r, _cacheado(chave, w, h, funcao))
    if brilho is not None and brilho_forca > 0.01:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(pt.cor(brilho, int(235 * brilho_forca)), 2.6))
        p.drawRoundedRect(r.adjusted(-1.5, -1.5, 1.5, 1.5), raio + 1.5, raio + 1.5)
    if apagada > 0.01:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(10, 10, 14, int(120 * apagada)))
        p.drawRoundedRect(r, raio, raio)
    p.restore()


# ---------------------------------------------------------------- verso (o mesmo nos dois jogos)
def _pintar_verso(p: QPainter, r: QRectF):
    raio = raio_de(r)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ECE8E0"))
    p.drawRoundedRect(r, raio, raio)
    m = min(r.width(), r.height()) * 0.055
    dentro = r.adjusted(m, m, -m, -m)
    ri = max(2.0, raio - m * 0.6)
    g = QLinearGradient(dentro.topLeft(), dentro.bottomRight())
    g.setColorAt(0, QColor("#203043"))
    g.setColorAt(1, QColor("#141B27"))
    p.setBrush(g)
    p.drawRoundedRect(dentro, ri, ri)
    caminho = QPainterPath()
    caminho.addRoundedRect(dentro, ri, ri)
    p.save()
    p.setClipPath(caminho)
    # trama fina em losango (guilhoché simples)
    passo = max(5.0, r.width() * 0.075)
    p.setPen(QPen(QColor(127, 227, 196, 34), max(0.6, r.width() * 0.007)))
    n = int((dentro.width() + dentro.height()) / passo) + 2
    for k in range(-n, n):
        x = dentro.left() + k * passo
        p.drawLine(QPointF(x, dentro.top()), QPointF(x + dentro.height(), dentro.bottom()))
        p.drawLine(QPointF(x, dentro.bottom()), QPointF(x + dentro.height(), dentro.top()))
    pt.textura(p, dentro, 0.9, semente=21)
    # brilho de verniz no alto
    luz = QLinearGradient(dentro.topLeft(), dentro.bottomLeft())
    luz.setColorAt(0, QColor(255, 255, 255, 28))
    luz.setColorAt(0.45, QColor(255, 255, 255, 0))
    p.fillRect(dentro, luz)
    p.restore()
    # filete interno
    m2 = m * 1.3
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(127, 227, 196, 120), max(0.8, r.width() * 0.012)))
    p.drawRoundedRect(dentro.adjusted(m2, m2, -m2, -m2), ri * 0.7, ri * 0.7)
    # medalhão com a gotinha
    c = r.center()
    rm = min(r.width(), r.height()) * 0.3
    p.setPen(Qt.NoPen)
    halo = QRadialGradient(c, rm * 1.35)
    halo.setColorAt(0, QColor(127, 227, 196, 70))
    halo.setColorAt(1, QColor(127, 227, 196, 0))
    p.setBrush(halo)
    p.drawEllipse(c, rm * 1.35, rm * 1.35)
    p.setBrush(QColor("#0F151F"))
    p.setPen(QPen(QColor(127, 227, 196, 150), max(0.8, r.width() * 0.013)))
    p.drawEllipse(c, rm * 0.95, rm * 1.1)
    pt.gotinha(p, c + QPointF(0, rm * 0.05), rm * 1.15, "feliz", sombra_chao=False)


VERSO = ("verso", _pintar_verso)


# ---------------------------------------------------------------- cartas coloridas
def gota_path(c: QPointF, w: float, h: float) -> QPainterPath:
    """Gota com a ponta para cima (o desenho do meio da carta colorida)."""
    x, y = c.x(), c.y()
    topo = y - h * 0.5
    base = y + h * 0.5
    path = QPainterPath(QPointF(x, topo))
    path.cubicTo(x + w * 0.18, topo + h * 0.22, x + w * 0.5, y - h * 0.02, x + w * 0.5, y + h * 0.16)
    path.cubicTo(x + w * 0.5, base - h * 0.05, x + w * 0.26, base, x, base)
    path.cubicTo(x - w * 0.26, base, x - w * 0.5, base - h * 0.05, x - w * 0.5, y + h * 0.16)
    path.cubicTo(x - w * 0.5, y - h * 0.02, x - w * 0.18, topo + h * 0.22, x, topo)
    return path


def _seta_curva(p, c: QPointF, raio: float, de: float, ate: float, cor_, larg: float):
    """Arco com ponta de seta no fim (ângulos em graus, sentido anti-horário do Qt)."""
    ret = QRectF(c.x() - raio, c.y() - raio, 2 * raio, 2 * raio)
    p.setPen(QPen(cor_, larg, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    p.drawArc(ret, int(de * 16), int((ate - de) * 16))
    a = math.radians(ate)
    ponta = QPointF(c.x() + raio * math.cos(a), c.y() - raio * math.sin(a))
    # tangente no sentido do arco
    sinal = 1 if ate > de else -1
    tx, ty = -math.sin(a) * sinal, -math.cos(a) * sinal
    nx, ny = math.cos(a), -math.sin(a)
    t = larg * 1.5
    tri = QPainterPath(QPointF(ponta.x() + tx * t * 1.3, ponta.y() + ty * t * 1.3))
    tri.lineTo(ponta.x() + nx * t, ponta.y() + ny * t)
    tri.lineTo(ponta.x() - nx * t, ponta.y() - ny * t)
    tri.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(cor_)
    p.drawPath(tri)


def _mini_carta(p, c: QPointF, w: float, h: float, ang: float, preench, borda=QColor("#FFFFFF")):
    p.save()
    p.translate(c)
    p.rotate(ang)
    r = QRectF(-w / 2, -h / 2, w, h)
    p.setPen(QPen(QColor(0, 0, 0, 60), w * 0.05))
    p.setBrush(QColor(0, 0, 0, 50))
    p.drawRoundedRect(r.translated(w * 0.06, w * 0.08), w * 0.16, w * 0.16)
    p.setPen(QPen(borda, w * 0.09))
    p.setBrush(preench)
    p.drawRoundedRect(r, w * 0.16, w * 0.16)
    p.restore()


def simbolo_cores(p: QPainter, valor: str, c: QPointF, s: float, cor_: QColor, tinta: QColor):
    """O valor no meio da carta: número (Fredoka) ou símbolo desenhado. s ~ altura útil."""
    if valor == "pula":
        larg = s * 0.11
        p.setPen(QPen(tinta, larg, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        rr = s * 0.3
        p.drawEllipse(c, rr, rr)
        d = rr * 0.7
        p.drawLine(QPointF(c.x() - d, c.y() + d), QPointF(c.x() + d, c.y() - d))
    elif valor == "inverte":
        larg = s * 0.085
        _seta_curva(p, c, s * 0.27, 200, 340, tinta, larg)
        _seta_curva(p, c, s * 0.27, 20, 160, tinta, larg)
    elif valor in ("+2", "+4"):
        n = 2 if valor == "+2" else 4
        w, h = s * 0.24, s * 0.34
        if n == 2:
            _mini_carta(p, c + QPointF(-w * 0.32, h * 0.12), w, h, -12, cor_.darker(108))
            _mini_carta(p, c + QPointF(w * 0.32, -h * 0.12), w, h, 10, cor_)
        else:
            cores = [CORES_CARTA[k] for k in ("vermelho", "amarelo", "verde", "azul")]
            for k, cc in enumerate(cores):
                ang = -27 + k * 18
                p.save()
                p.translate(c + QPointF(0, h * 0.55))
                p.rotate(ang)
                _mini_carta(p, QPointF(0, -h * 0.62), w * 0.95, h * 0.95, 0, cc)
                p.restore()
    elif valor == "curinga":
        pass                                     # a gota em quatro cores já é o desenho
    else:
        pt.texto(p, QRectF(c.x() - s, c.y() - s * 0.5 + s * 0.04, 2 * s, s), valor, s * 0.56,
                 QColor(0, 0, 0, 60), display=True, quebra=False)
        pt.texto(p, QRectF(c.x() - s, c.y() - s * 0.5, 2 * s, s), valor, s * 0.56, tinta,
                 display=True, quebra=False)


def _pintar_cores(cor_nome: str, valor: str):
    def pintar(p: QPainter, r: QRectF):
        base = CORES_CARTA[cor_nome]
        raio = raio_de(r)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FAF8F4"))
        p.drawRoundedRect(r, raio, raio)
        m = r.width() * 0.065
        dentro = r.adjusted(m, m, -m, -m)
        ri = max(2.0, raio - m * 0.6)
        g = QLinearGradient(dentro.topLeft(), dentro.bottomRight())
        g.setColorAt(0, base.lighter(112))
        g.setColorAt(1, base.darker(112))
        p.setBrush(g)
        p.drawRoundedRect(dentro, ri, ri)
        caminho = QPainterPath()
        caminho.addRoundedRect(dentro, ri, ri)
        p.save()
        p.setClipPath(caminho)
        # faixas diagonais bem leves (a "estampa" da casa)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 18 if cor_nome != "preto" else 10))
        for k in range(-3, 4):
            x0 = dentro.center().x() + k * dentro.width() * 0.36
            faixa = QPainterPath(QPointF(x0, dentro.top()))
            faixa.lineTo(x0 + dentro.width() * 0.16, dentro.top())
            faixa.lineTo(x0 + dentro.width() * 0.16 - dentro.height() * 0.5, dentro.bottom())
            faixa.lineTo(x0 - dentro.height() * 0.5, dentro.bottom())
            faixa.closeSubpath()
            p.drawPath(faixa)
        pt.textura(p, dentro, 0.8, semente=5 + len(valor))
        p.restore()
        # a gota do meio
        c = dentro.center() + QPointF(0, dentro.height() * 0.02)
        gw, gh = dentro.width() * 0.78, dentro.height() * 0.66
        gota = gota_path(c, gw, gh)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawPath(gota.translated(gw * 0.03, gw * 0.05))
        if cor_nome == "preto":
            p.save()
            p.setClipPath(gota)
            nomes = ("vermelho", "amarelo", "verde", "azul")
            for k, nm in enumerate(nomes):
                p.setBrush(CORES_CARTA[nm])
                ang = 45 + k * 90
                p.drawPie(QRectF(c.x() - gh, c.y() - gh + gh * 0.08, 2 * gh, 2 * gh), ang * 16, 90 * 16)
            p.restore()
            borda = QColor("#FAF8F4")
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(borda, gw * 0.05))
            p.drawPath(gota)
            tinta = QColor("#FAF8F4")
        else:
            p.setBrush(QColor("#FBFAF6"))
            p.drawPath(gota)
            tinta = base.darker(150)
        # brilho na gota
        p.save()
        p.setClipPath(gota)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 70 if cor_nome == "preto" else 0))
        p.drawEllipse(QPointF(c.x() - gw * 0.2, c.y() - gh * 0.05), gw * 0.12, gh * 0.16)
        p.restore()
        s = gh * 0.95
        simb_c = c + QPointF(0, gh * 0.1)
        if cor_nome == "preto" and valor == "+4":
            simbolo_cores(p, valor, simb_c, s, base, tinta)
        elif cor_nome != "preto":
            simbolo_cores(p, valor, simb_c, s, base, tinta)
        # índices nos cantos (o de baixo de ponta-cabeça)
        idx = valor if valor not in ("pula", "inverte", "curinga") else None
        for canto in (0, 1):
            p.save()
            if canto:
                p.translate(r.center())
                p.rotate(180)
                p.translate(-r.center())
            ic = QPointF(dentro.left() + dentro.width() * 0.16, dentro.top() + dentro.height() * 0.11)
            if idx is not None:
                px = dentro.height() * (0.13 if len(idx) == 1 else 0.11)
                caixa_t = QRectF(ic.x() - px, ic.y() - px * 0.62, px * 2, px * 1.24)
                pt.texto(p, caixa_t.translated(0, px * 0.06), idx, px, QColor(0, 0, 0, 70),
                         display=True, quebra=False)
                pt.texto(p, caixa_t, idx, px, QColor("#FFFFFF"), display=True, quebra=False)
            else:
                ss = dentro.height() * 0.2
                if valor == "curinga":
                    mini = gota_path(ic, ss * 0.5, ss * 0.62)
                    p.save()
                    p.setClipPath(mini)
                    p.setPen(Qt.NoPen)
                    for k, nm in enumerate(("vermelho", "amarelo", "verde", "azul")):
                        p.setBrush(CORES_CARTA[nm])
                        p.drawPie(QRectF(ic.x() - ss, ic.y() - ss, 2 * ss, 2 * ss),
                                  (45 + k * 90) * 16, 90 * 16)
                    p.restore()
                else:
                    simbolo_cores(p, valor, ic, ss, base, QColor("#FFFFFF"))
            p.restore()
    return pintar


def face_cores(cor_nome: str, valor: str):
    return (("cores", cor_nome, valor), _pintar_cores(cor_nome, valor))


# ---------------------------------------------------------------- baralho (truco)
PIPS = {
    "2": [(0, -0.62), (0, 0.62)],
    "3": [(0, -0.62), (0, 0), (0, 0.62)],
    "4": [(-0.48, -0.62), (0.48, -0.62), (-0.48, 0.62), (0.48, 0.62)],
    "5": [(-0.48, -0.62), (0.48, -0.62), (0, 0), (-0.48, 0.62), (0.48, 0.62)],
    "6": [(-0.48, -0.62), (0.48, -0.62), (-0.48, 0), (0.48, 0), (-0.48, 0.62), (0.48, 0.62)],
    "7": [(-0.48, -0.62), (0.48, -0.62), (0, -0.31), (-0.48, 0), (0.48, 0), (-0.48, 0.62),
          (0.48, 0.62)],
}


def _emblema(p, letra: str, c: QPointF, s: float, cor_: QColor):
    """Coroa (rei), tiara com pedra (dama) ou chapéu com pena (valete)."""
    p.save()
    p.setPen(QPen(cor_.darker(135), max(0.8, s * 0.07), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if letra == "K":
        path = QPainterPath(QPointF(c.x() - s, c.y() + s * 0.45))
        path.lineTo(c.x() - s * 1.05, c.y() - s * 0.45)
        path.lineTo(c.x() - s * 0.5, c.y() + s * 0.02)
        path.lineTo(c.x(), c.y() - s * 0.7)
        path.lineTo(c.x() + s * 0.5, c.y() + s * 0.02)
        path.lineTo(c.x() + s * 1.05, c.y() - s * 0.45)
        path.lineTo(c.x() + s, c.y() + s * 0.45)
        path.closeSubpath()
        p.setBrush(OURO)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(cor_)
        for dx in (-0.5, 0, 0.5):
            p.drawEllipse(QPointF(c.x() + s * dx, c.y() + s * 0.24), s * 0.12, s * 0.12)
    elif letra == "Q":
        path = QPainterPath(QPointF(c.x() - s * 0.95, c.y() + s * 0.4))
        path.cubicTo(c.x() - s * 0.9, c.y() - s * 0.3, c.x() - s * 0.3, c.y() - s * 0.6, c.x(), c.y() - s * 0.62)
        path.cubicTo(c.x() + s * 0.3, c.y() - s * 0.6, c.x() + s * 0.9, c.y() - s * 0.3, c.x() + s * 0.95, c.y() + s * 0.4)
        path.closeSubpath()
        p.setBrush(OURO)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(cor_)
        p.drawEllipse(QPointF(c.x(), c.y() - s * 0.08), s * 0.24, s * 0.3)
        p.setBrush(QColor(255, 255, 255, 120))
        p.drawEllipse(QPointF(c.x() - s * 0.07, c.y() - s * 0.17), s * 0.07, s * 0.09)
    else:  # J: boina com pena
        boina = QPainterPath(QPointF(c.x() - s, c.y() + s * 0.4))
        boina.cubicTo(c.x() - s, c.y() - s * 0.45, c.x() + s, c.y() - s * 0.45, c.x() + s, c.y() + s * 0.4)
        boina.closeSubpath()
        p.setBrush(cor_)
        p.drawPath(boina)
        pena = QPainterPath(QPointF(c.x() + s * 0.35, c.y() - s * 0.1))
        pena.cubicTo(c.x() + s * 0.6, c.y() - s * 1.0, c.x() + s * 1.25, c.y() - s * 1.0, c.x() + s * 1.35, c.y() - s * 0.9)
        pena.cubicTo(c.x() + s * 1.0, c.y() - s * 0.6, c.x() + s * 0.7, c.y() - s * 0.3, c.x() + s * 0.35, c.y() - s * 0.1)
        p.setBrush(OURO)
        p.drawPath(pena)
        p.setPen(Qt.NoPen)
        p.setBrush(OURO)
        p.drawRect(QRectF(c.x() - s, c.y() + s * 0.28, 2 * s, s * 0.16))
    p.restore()


def _pintar_baralho(valor: str, nome_naipe: str, manilha: bool):
    def pintar(p: QPainter, r: QRectF):
        raio = raio_de(r)
        cc = cor_naipe(nome_naipe)
        p.setPen(QPen(OURO if manilha else BORDA_PAPEL, 2.4 if manilha else 1.2))
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, PAPEL)
        g.setColorAt(1, QColor("#F1ECE2"))
        p.setBrush(g)
        p.drawRoundedRect(r.adjusted(0.6, 0.6, -0.6, -0.6), raio, raio)
        caminho = QPainterPath()
        caminho.addRoundedRect(r, raio, raio)
        p.save()
        p.setClipPath(caminho)
        pt.textura(p, r, 0.55, semente=33)
        p.restore()
        w, h = r.width(), r.height()
        # índices
        for canto in (0, 1):
            p.save()
            if canto:
                p.translate(r.center())
                p.rotate(180)
                p.translate(-r.center())
            x0 = r.left() + w * 0.13
            px = h * 0.15
            pt.texto(p, QRectF(x0 - px, r.top() + h * 0.02, px * 2, px * 1.2), valor, px, cc,
                     display=True, quebra=False)
            naipe(p, nome_naipe, QPointF(x0, r.top() + h * 0.215), h * 0.045, cc, brilho=False)
            p.restore()
        # miolo
        miolo = QRectF(r.left() + w * 0.25, r.top() + h * 0.12, w * 0.5, h * 0.76)
        c = miolo.center()
        if valor == "A":
            if nome_naipe == "espadas":            # o espadilha ganha um aro dourado
                p.save()
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(OURO, max(1.0, h * 0.008)))
                p.drawEllipse(c, h * 0.27, h * 0.27)
                p.setPen(QPen(QColor(OURO.red(), OURO.green(), OURO.blue(), 110), max(0.6, h * 0.004)))
                p.drawEllipse(c, h * 0.245, h * 0.245)
                p.restore()
            naipe(p, nome_naipe, c, h * (0.17 if nome_naipe != "espadas" else 0.19), cc)
        elif valor in PIPS:
            s = h * 0.075
            for dx, dy in PIPS[valor]:
                ctr = QPointF(r.center().x() + dx * w * 0.4, r.center().y() + dy * h * 0.33)
                p.save()
                if dy > 0.01:
                    p.translate(ctr)
                    p.rotate(180)
                    p.translate(-ctr)
                naipe(p, nome_naipe, ctr, s, cc)
                p.restore()
        else:                                    # figuras: moldura, meia figura espelhada
            quadro = QRectF(r.left() + w * 0.25, r.top() + h * 0.09, w * 0.5, h * 0.82)
            p.setPen(QPen(cc, 1.3))
            tom = QColor(cc)
            tom.setAlpha(26)
            p.setBrush(tom)
            p.drawRoundedRect(quadro, w * 0.05, w * 0.05)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(cc.red(), cc.green(), cc.blue(), 110), 0.8))
            p.drawRoundedRect(quadro.adjusted(3, 3, -3, -3), w * 0.04, w * 0.04)
            p.setPen(QPen(QColor(cc.red(), cc.green(), cc.blue(), 90), 1.0, Qt.DashLine))
            p.drawLine(QPointF(quadro.left() + 6, quadro.center().y()),
                       QPointF(quadro.right() - 6, quadro.center().y()))
            for metade in (0, 1):
                p.save()
                if metade:
                    p.translate(quadro.center())
                    p.rotate(180)
                    p.translate(-quadro.center())
                topo = QPointF(quadro.center().x(), quadro.top() + quadro.height() * 0.15)
                _emblema(p, valor, topo, quadro.width() * 0.3, cc)
                pt.texto(p, QRectF(quadro.left(), quadro.top() + quadro.height() * 0.24,
                                   quadro.width(), quadro.height() * 0.25), valor,
                         quadro.height() * 0.22, cc, display=True, quebra=False)
                p.restore()
        if manilha:
            # selo dourado da manilha
            sc = QPointF(r.right() - w * 0.16, r.top() + h * 0.11)
            p.setPen(QPen(OURO.darker(130), 1.0))
            p.setBrush(OURO)
            p.drawPath(pt.estrela_path(sc, h * 0.055, h * 0.026))
    return pintar


def face_baralho(valor: str, nome_naipe: str, manilha: bool = False):
    return (("baralho", valor, nome_naipe, manilha), _pintar_baralho(valor, nome_naipe, manilha))


# ---------------------------------------------------------------- mesa de feltro
def mesa(p: QPainter, ret: QRectF, base, raio: float = 44, borda: float = 16,
         costura=None, semente: int = 3):
    """Mesa de jogo: sombra, aro de couro com brilho, feltro com luz no meio, textura e costura."""
    b = pt.cor(base)
    fora = QRectF(ret)
    pt.sombra(p, fora, raio, 30, 160, 14)
    p.save()
    p.setPen(Qt.NoPen)
    g = QLinearGradient(fora.topLeft(), fora.bottomLeft())
    g.setColorAt(0, QColor("#3A2E2A"))
    g.setColorAt(1, QColor("#1E1715"))
    p.setBrush(g)
    p.drawRoundedRect(fora, raio, raio)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 34), 1.4))
    p.drawRoundedRect(fora.adjusted(1, 1, -1, -1), raio - 1, raio - 1)
    dentro = fora.adjusted(borda, borda, -borda, -borda)
    ri = raio - borda * 0.7
    caminho = QPainterPath()
    caminho.addRoundedRect(dentro, ri, ri)
    luz = QRadialGradient(dentro.center() + QPointF(0, -dentro.height() * 0.1), dentro.width() * 0.62)
    luz.setColorAt(0, b.lighter(132))
    luz.setColorAt(0.6, b)
    luz.setColorAt(1, b.darker(150))
    p.setPen(Qt.NoPen)
    p.setBrush(luz)
    p.drawPath(caminho)
    pt.textura(p, caminho, 1.0, semente=semente)
    pt.textura(p, caminho, 0.6, semente=semente + 1, escala=1.7)
    pt.sombra_interna(p, dentro, ri, 120)
    # costura
    p.setBrush(Qt.NoBrush)
    pen = QPen(pt.cor(costura) if costura is not None else QColor(255, 255, 255, 40), 1.6,
               Qt.CustomDashLine, Qt.RoundCap)
    pen.setDashPattern([3.5, 3.5])
    p.setPen(pen)
    m = 12
    p.drawRoundedRect(dentro.adjusted(m, m, -m, -m), ri - m * 0.6, ri - m * 0.6)
    p.restore()
    return dentro


def lugar(p: QPainter, ret: QRectF, rotulo: str = "", cor_=None):
    """Marca no feltro onde vai uma carta (contorno tracejado bem leve)."""
    p.save()
    pen = QPen(pt.cor(cor_) if cor_ is not None else QColor(255, 255, 255, 46), 1.6,
               Qt.CustomDashLine, Qt.RoundCap)
    pen.setDashPattern([4, 4])
    p.setPen(pen)
    p.setBrush(QColor(0, 0, 0, 30))
    rr = raio_de(ret)
    p.drawRoundedRect(ret, rr, rr)
    p.restore()
    if rotulo:
        pt.texto(p, ret, rotulo, 14, QColor(255, 255, 255, 80), peso=700)


def leque(n: int, centro_x: float, base_y: float, larg: float, passo_max: float, espaco: float,
          abertura: float = 3.0, curva: float = 0.0):
    """Posições de uma mão em leque: [(QPointF centro, ângulo)]. curva = quanto as pontas descem."""
    if n <= 0:
        return []
    passo = min(passo_max, (espaco - larg) / max(1, n - 1)) if n > 1 else 0
    meio = (n - 1) / 2
    out = []
    for k in range(n):
        d = k - meio
        x = centro_x + d * passo
        ang = d * min(abertura, 26.0 / max(1, n))
        y = base_y + curva * (d / max(1.0, meio)) ** 2 if n > 1 else base_y
        out.append((QPointF(x, y), ang))
    return out


def ret_em(c: QPointF, w: float, h: float) -> QRectF:
    r = QRectF(0, 0, w, h)
    r.moveCenter(c)
    return r


def lerp(a: QPointF, b: QPointF, t: float) -> QPointF:
    return QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)


def voo(u: float, de: QPointF, para: QPointF, altura: float = 60.0) -> QPointF:
    """Caminho de uma carta jogada: curva com um arco para cima (u já com curva de animação)."""
    q = lerp(de, para, u)
    return QPointF(q.x(), q.y() - altura * math.sin(math.pi * u))
