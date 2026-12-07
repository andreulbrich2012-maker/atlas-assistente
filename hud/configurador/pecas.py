"""Peças do configurador: botões, cartões de vidro, campos, chips, a trilha de passos e ícones.

Tudo é desenhado à mão (QPainter) com uma animação curta de hover e de escolha, para o
configurador parecer um app, e não um formulário. O fundo é liso; quem é fluido são as
peças: afundam ao apertar e voltam com mola, e o que é escolhido enche como líquido a partir
do ponto do clique (_Onda).
"""
from __future__ import annotations

import math

from PySide6.QtCore import (Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize,
                            Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QWidget)

BRANCO = QColor(242, 243, 247)
CINZA = QColor(150, 154, 166)
VERDE = QColor(110, 226, 160)
VERMELHO = QColor(255, 128, 128)
AMBAR = QColor(255, 206, 120)

ESTILO = """
QWidget { color: #f2f3f7; font-family: 'Inter', 'Cantarell', 'Noto Sans', sans-serif;
          font-size: 15px; }
QLabel#enorme { font-size: 46px; font-weight: 800; letter-spacing: -1px; }
QLabel#grande { font-size: 32px; font-weight: 800; letter-spacing: -0.5px; }
QLabel#sub { color: #a3a7b5; font-size: 17px; }
QLabel#titulo { font-size: 19px; font-weight: 700; }
QLabel#cinza { color: #9a9eac; font-size: 14px; }
QLabel#pequeno { color: #8c90a0; font-size: 13px; }
QLabel#rotulo { color: #c9ccd6; font-size: 14px; font-weight: 600; }
QLabel#ok { color: #6ee2a0; font-size: 14px; }
QLabel#erro { color: #ff8a8a; font-size: 14px; }
QLabel#destaque { color: #ffce78; font-size: 14px; font-weight: 600; }
QLabel#selo { color: #0b0b10; background: #ffce78; border-radius: 10px; padding: 2px 10px;
              font-size: 12px; font-weight: 800; }
QLineEdit { background: rgba(255,255,255,0.06); border: 1.5px solid rgba(255,255,255,0.10);
            border-radius: 14px; padding: 12px 16px; font-size: 17px;
            selection-background-color: #5b8cff; }
QLineEdit:focus { border-color: rgba(140,190,255,0.85); background: rgba(255,255,255,0.09); }
QPushButton#link { background: transparent; border: none; color: #9cc3ff; padding: 0;
                   font-size: 14px; font-weight: 600; text-align: left; }
QPushButton#link:hover { color: #c4dcff; }
QToolTip { background: #15161c; color: #f2f3f7; border: 1px solid #2a2c36; }
"""


def rotulo(texto: str = "", nome: str | None = None, quebra: bool = False,
           centro: bool = False) -> QLabel:
    r = QLabel(texto)
    if nome:
        r.setObjectName(nome)
    r.setWordWrap(quebra)
    if centro:
        r.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
    r.setTextInteractionFlags(Qt.NoTextInteraction)
    return r


def trocar_estilo(w: QWidget, nome: str):
    w.setObjectName(nome)
    w.style().unpolish(w)
    w.style().polish(w)


def link(texto: str, ao_clicar) -> QPushButton:
    b = QPushButton(texto)
    b.setObjectName("link")
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(ao_clicar)
    return b


def _anim(alvo, ao_mudar, ms=180):
    a = QVariantAnimation(alvo)
    a.setDuration(ms)
    a.setEasingCurve(QEasingCurve.OutCubic)
    a.valueChanged.connect(ao_mudar)
    return a


# ===================================================================== fundo liso
class Fundo(QWidget):
    """Fundo da janela: escuro e liso, com um degradê quase invisível de cima para baixo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)

    def paintEvent(self, _ev):
        p = QPainter(self)
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0.0, QColor(13, 14, 20))
        g.setColorAt(1.0, QColor(7, 8, 11))
        p.fillRect(self.rect(), g)
        p.end()


# ===================================================================== movimentos
class _Mola:
    """Afunda ao apertar e volta com um pulinho (mola) ao soltar."""

    def __init__(self, dono: QWidget):
        self.dono = dono
        self.v = 0.0
        self.a = QVariantAnimation(dono)
        self.a.valueChanged.connect(self._mudou)

    def _mudou(self, v):
        self.v = float(v)
        self.dono.update()

    def _ir(self, alvo, ms, curva):
        self.a.stop()
        self.a.setDuration(ms)
        self.a.setEasingCurve(curva)
        self.a.setStartValue(self.v)
        self.a.setEndValue(alvo)
        self.a.start()

    def apertar(self):
        self._ir(1.0, 110, QEasingCurve.OutQuad)

    def soltar(self):
        curva = QEasingCurve(QEasingCurve.OutElastic)
        curva.setAmplitude(1.0)
        curva.setPeriod(0.45)
        self._ir(0.0, 620, curva)


class _Onda:
    """Líquido que nasce do ponto do clique e enche a peça, com a beirada ondulando.

    fica=False: é só um toque (enche e some). fica=True: continua cheio até esvaziar()."""

    def __init__(self, dono: QWidget, fica: bool):
        self.dono = dono
        self.fica = fica
        self.centro = QPointF()
        self.v = 0.0
        self.a = QVariantAnimation(dono)
        self.a.valueChanged.connect(self._mudou)

    def _mudou(self, v):
        self.v = float(v)
        self.dono.update()

    def encher(self, ponto: QPointF | None = None, ms: int = 560):
        if ponto is not None:
            self.centro = QPointF(ponto)
        elif self.v <= 0.001:
            self.centro = QPointF(self.dono.rect().center())
        self.a.stop()
        self.a.setDuration(ms)
        self.a.setEasingCurve(QEasingCurve.OutCubic)
        self.a.setStartValue(0.0 if not self.fica else self.v)
        self.a.setEndValue(1.0)
        self.a.start()

    def esvaziar(self, ms: int = 360):
        self.a.stop()
        self.a.setDuration(ms)
        self.a.setEasingCurve(QEasingCurve.InCubic)
        self.a.setStartValue(self.v)
        self.a.setEndValue(0.0)
        self.a.start()

    def caminho(self, forma: QPainterPath) -> QPainterPath:
        """A mancha de líquido agora (já cortada pela forma da peça)."""
        r = forma.boundingRect()
        c = self.centro
        longe = max(math.hypot(c.x() - x, c.y() - y)
                    for x, y in ((r.left(), r.top()), (r.right(), r.top()),
                                 (r.left(), r.bottom()), (r.right(), r.bottom())))
        raio = longe * self.v * 1.04
        bolha = QPainterPath()
        balanco = 0.07 * (1 - self.v)                  # a beirada ondula e assenta
        for i in range(49):
            ang = i / 48 * math.tau
            rr = raio * (1 + balanco * math.sin(ang * 5 + self.v * 9)
                         + balanco * 0.6 * math.sin(ang * 3 - self.v * 6))
            pt = QPointF(c.x() + math.cos(ang) * rr, c.y() + math.sin(ang) * rr)
            bolha.lineTo(pt) if i else bolha.moveTo(pt)
        bolha.closeSubpath()
        return bolha.intersected(forma)

    def pintar(self, p: QPainter, forma: QPainterPath, cor: QColor):
        if self.v <= 0.001:
            return
        cor = QColor(cor)
        if not self.fica:                               # o toque some enquanto cresce
            cor.setAlphaF(cor.alphaF() * (1 - self.v ** 2))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(cor)
        p.drawPath(self.caminho(forma))
        p.restore()


def _pilula(r: QRectF, raio: float | None = None) -> QPainterPath:
    c = QPainterPath()
    raio = r.height() / 2 if raio is None else raio
    c.addRoundedRect(r, raio, raio)
    return c


def _encolher(r: QRectF, quanto: float) -> QRectF:
    """Encolhe o retângulo em volta do centro (quanto = fração)."""
    dx, dy = r.width() * quanto / 2, r.height() * quanto / 2
    return r.adjusted(dx, dy, -dx, -dy)


# ===================================================================== botões
class Botao(QPushButton):
    """Botão em pílula. tipo: "principal" (branco), "fantasma" (contorno) ou "texto".
    Cresce um pouco no hover, afunda ao apertar e volta com mola; o clique solta uma onda."""

    def __init__(self, texto: str, tipo: str = "principal", ao_clicar=None, parent=None):
        super().__init__(texto, parent)
        self.tipo = tipo
        self._h = 0.0
        self._a = _anim(self, self._mudou, 240)
        self.mola = _Mola(self)
        self.onda = _Onda(self, fica=False)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        f = self.font()
        f.setPixelSize(16)
        f.setWeight(QFont.Bold if tipo == "principal" else QFont.DemiBold)
        self.setFont(f)
        if ao_clicar:
            self.clicked.connect(ao_clicar)

    def _mudou(self, v):
        self._h = float(v)
        self.update()

    def _ir(self, alvo):
        self._a.stop()
        self._a.setStartValue(self._h)
        self._a.setEndValue(alvo)
        self._a.start()

    def enterEvent(self, ev):
        self._ir(1.0)
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._ir(0.0)
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):
        if self.isEnabled() and ev.button() == Qt.LeftButton:
            self.mola.apertar()
            self.onda.encher(ev.position())
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        self.mola.soltar()
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and not ev.isAutoRepeat():
            self.mola.apertar()
            self.onda.encher()
            QTimer.singleShot(110, self.mola.soltar)
        super().keyPressEvent(ev)

    def sizeHint(self):
        m = self.fontMetrics()
        return QSize(m.horizontalAdvance(self.text()) + (60 if self.tipo != "texto" else 24), 52)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isEnabled()
        h = self._h if on else 0.0
        base = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        r = _encolher(base, 0.06 * self.mola.v - (0.035 * h if self.tipo == "principal" else 0))
        forma = _pilula(r)
        if self.tipo == "principal":
            if on:                                       # brilho por trás, mais forte no hover
                for i in range(4):
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(150, 190, 255, int((8 + 22 * h) / (i + 1))))
                    p.drawPath(_pilula(r.adjusted(-i * 2.2, -i * 2.2, i * 2.2, i * 2.2)))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(244, 245, 250) if on else QColor(255, 255, 255, 26))
            p.drawPath(forma)
            self.onda.pintar(p, forma, QColor(120, 160, 255, 120))
            p.setPen(QColor(10, 11, 16) if on else QColor(255, 255, 255, 80))
        elif self.tipo == "fantasma":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(8 + 16 * h)))
            p.drawPath(forma)
            self.onda.pintar(p, forma, QColor(255, 255, 255, 70))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, int(46 + 60 * h)), 1.4))
            p.drawPath(forma)
            p.setPen(BRANCO if on else QColor(255, 255, 255, 80))
        else:
            self.onda.pintar(p, forma, QColor(255, 255, 255, 40))
            p.setPen(QColor(255, 255, 255, int(150 + 105 * h)) if on else QColor(255, 255, 255, 60))
        if self.hasFocus() and self.tipo != "texto":
            caneta = p.pen()
            p.setPen(QPen(QColor(140, 190, 255, 150), 2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(_pilula(r.adjusted(-3, -3, 3, 3)))
            p.setPen(caneta)
        p.setFont(self.font())
        p.drawText(r, Qt.AlignCenter, self.text())
        p.end()


# ===================================================================== cartão de vidro
class Cartao(QFrame):
    """Cartão escuro de cantos redondos. clicavel=True: acende no hover, afunda ao apertar,
    e quando é escolhido a cor dele enche o cartão como líquido, a partir do clique."""
    clicado = Signal()

    def __init__(self, clicavel: bool = False, parent=None):
        super().__init__(parent)
        self.clicavel = clicavel
        self._h = 0.0
        self._e = 0.0
        self._tremor = 0.0
        self.tom = QColor(140, 190, 255)
        self._ah = _anim(self, lambda v: self._set("_h", v), 240)
        self._ae = _anim(self, lambda v: self._set("_e", v), 420)
        self._at = QVariantAnimation(self)
        self._at.setDuration(560)
        self._at.setStartValue(0.0)
        self._at.setEndValue(1.0)
        self._at.valueChanged.connect(lambda v: self._set("_tremor", v))
        self.mola = _Mola(self)
        self.toque = _Onda(self, fica=False)
        self.cheio = _Onda(self, fica=True)
        self._ultimo_clique = None
        if clicavel:
            self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)

    def _set(self, nome, v):
        setattr(self, nome, float(v))
        self.update()

    def escolher(self, sim: bool):
        self._ae.stop()
        self._ae.setStartValue(self._e)
        self._ae.setEndValue(1.0 if sim else 0.0)
        self._ae.start()
        if sim:
            self.cheio.encher(self._ultimo_clique, 640)
        elif self.cheio.v > 0 or self.cheio.a.state() == QVariantAnimation.Running:
            self.cheio.esvaziar()                       # (mesmo se ainda estava começando a encher)

    @property
    def escolhido(self) -> bool:
        return self._ae.endValue() == 1.0 if self._ae.endValue() is not None else False

    def tremer(self):
        """Balança de leve (ex.: o plano que ainda não abriu)."""
        self._at.stop()
        self._at.start()

    def _hover(self, alvo):
        self._ah.stop()
        self._ah.setStartValue(self._h)
        self._ah.setEndValue(alvo)
        self._ah.start()

    def enterEvent(self, ev):
        if self.clicavel:
            self._hover(1.0)
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        if self.clicavel:
            self._hover(0.0)
            self.mola.soltar()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):
        if self.clicavel and ev.button() == Qt.LeftButton:
            self.mola.apertar()
            self._ultimo_clique = QPointF(ev.position())
            self.toque.encher(ev.position(), 620)
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self.clicavel:
            self.mola.soltar()
            if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
                self.clicado.emit()
        super().mouseReleaseEvent(ev)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dx = math.sin(self._tremor * math.pi * 6) * 8 * (1 - self._tremor)
        r = QRectF(self.rect()).adjusted(1.5 + dx, 1.5, -1.5 + dx, -1.5)
        r = _encolher(r, 0.025 * self.mola.v)
        forma = _pilula(r, 22.0)
        h, e = self._h, self._e
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(22, 23, 31, 255) if h <= 0 else
                   QColor(int(22 + 8 * h), int(23 + 8 * h), int(31 + 10 * h)))
        p.drawPath(forma)
        tinta = QColor(self.tom)
        tinta.setAlpha(46)
        self.cheio.pintar(p, forma, tinta)
        toque = QColor(self.tom)
        toque.setAlpha(60)
        self.toque.pintar(p, forma, toque)
        borda = QColor(255, 255, 255, int(20 + 36 * h))
        if e > 0:
            borda = QColor(
                int(borda.red() + (self.tom.red() - borda.red()) * e),
                int(borda.green() + (self.tom.green() - borda.green()) * e),
                int(borda.blue() + (self.tom.blue() - borda.blue()) * e),
                int(56 + 190 * e))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(borda, 1.4 + 0.8 * e))
        p.drawPath(forma)
        p.end()


# ===================================================================== chip (sim/não, gostos)
class Chip(QPushButton):
    """Pílula marcável: ao marcar, o branco enche a partir do clique; ao desmarcar, escoa."""

    def __init__(self, texto: str, parent=None):
        super().__init__(texto, parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.mola = _Mola(self)
        self.cheio = _Onda(self, fica=True)
        self._clique = None
        self.toggled.connect(self._marcou)
        f = self.font()
        f.setPixelSize(15)
        f.setWeight(QFont.DemiBold)
        self.setFont(f)

    def _marcou(self, on):
        if on:
            self.cheio.encher(self._clique, 420)
        else:
            self.cheio.esvaziar(300)
        self._clique = None

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._clique = QPointF(ev.position())
            self.mola.apertar()
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        self.mola.soltar()
        super().mouseReleaseEvent(ev)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 38, 42)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = _encolher(QRectF(self.rect()).adjusted(2, 2, -2, -2), 0.07 * self.mola.v)
        forma = _pilula(r)
        v = self.cheio.v
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 14))
        p.drawPath(forma)
        self.cheio.pintar(p, forma, QColor(244, 245, 250))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, int(40 + 200 * v)), 1.3))
        p.drawPath(forma)
        p.setFont(self.font())
        p.setPen(BRANCO)                                # texto claro fora do líquido...
        p.drawText(r, Qt.AlignCenter, self.text())
        if v > 0.001:                                   # ...e escuro dentro dele
            p.setClipPath(self.cheio.caminho(forma))
            p.setPen(QColor(10, 11, 16))
            p.drawText(r, Qt.AlignCenter, self.text())
        p.end()


# ===================================================================== campo
def campo(dica: str = "", senha: bool = False, valor: str = "") -> QLineEdit:
    c = QLineEdit(valor)
    c.setPlaceholderText(dica)
    if senha:
        c.setEchoMode(QLineEdit.Password)
    c.setMinimumHeight(50)
    return c


# ===================================================================== trilha de passos
class Trilha(QWidget):
    """Os pontinhos do topo. O ponto atual é uma pílula que escorre até o próximo."""

    def __init__(self, passos: int, parent=None):
        super().__init__(parent)
        self.passos = passos
        self._pos = 0.0
        self._a = QPropertyAnimation(self, b"pos_liquida", self)
        self._a.setDuration(620)
        self._a.setEasingCurve(QEasingCurve.OutBack)
        self.setFixedSize(QSize(passos * 22 + 30, 22))

    def _get(self):
        return self._pos

    def _setp(self, v):
        self._pos = float(v)
        self.update()

    pos_liquida = Property(float, _get, _setp)

    def ir(self, i: int, animar: bool = True):
        self._a.stop()
        if not animar:
            self._setp(i)
            return
        self._a.setStartValue(self._pos)
        self._a.setEndValue(float(i))
        self._a.start()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cy = self.height() / 2
        x0 = 15.0
        for i in range(self.passos):
            feito = i < self._pos - 0.5
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 150 if feito else 50))
            p.drawEllipse(QPointF(x0 + i * 22, cy), 3.5, 3.5)
        # a pílula: estica na direção do movimento (fica mais longa no meio do caminho)
        frac = self._pos - math.floor(self._pos)
        esticar = math.sin(frac * math.pi) * 12
        cx = x0 + self._pos * 22
        p.setBrush(BRANCO)
        p.drawRoundedRect(QRectF(cx - 9 - esticar / 2, cy - 4.5, 18 + esticar, 9), 4.5, 4.5)
        p.end()


# ===================================================================== ícones
class Icone(QWidget):
    """Ícones simples desenhados (sem depender de fonte de emoji)."""

    def __init__(self, tipo: str, cor: QColor = BRANCO, tamanho: int = 44, parent=None):
        super().__init__(parent)
        self.tipo, self.cor = tipo, cor
        self.setFixedSize(tamanho, tamanho)
        self.tocando = False

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        p.scale(s / 44, s / 44)
        fundo = QColor(self.cor)
        fundo.setAlpha(36)
        p.setPen(Qt.NoPen)
        p.setBrush(fundo)
        p.drawEllipse(QRectF(0, 0, 44, 44))
        caneta = QPen(self.cor, 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(caneta)
        p.setBrush(Qt.NoBrush)
        t = self.tipo
        if t == "chave":
            p.drawEllipse(QPointF(16, 22), 6, 6)
            p.drawLine(QPointF(22, 22), QPointF(33, 22))
            p.drawLine(QPointF(29, 22), QPointF(29, 27))
            p.drawLine(QPointF(33, 22), QPointF(33, 26))
        elif t == "plano":                              # brilho de quatro pontas
            c = QPointF(22, 22)
            caminho = QPainterPath()
            for i in range(8):
                ang = i * math.pi / 4 - math.pi / 2
                raio = 11 if i % 2 == 0 else 3.2
                pt = QPointF(c.x() + math.cos(ang) * raio, c.y() + math.sin(ang) * raio)
                caminho.lineTo(pt) if i else caminho.moveTo(pt)
            caminho.closeSubpath()
            p.setBrush(self.cor)
            p.drawPath(caminho)
        elif t == "assinatura":                         # pessoa com um selo
            p.drawEllipse(QPointF(20, 17), 5, 5)
            caminho = QPainterPath(QPointF(11, 32))
            caminho.cubicTo(QPointF(11, 24), QPointF(29, 24), QPointF(29, 32))
            p.drawPath(caminho)
            p.drawLine(QPointF(30, 14), QPointF(32.5, 16.5))
            p.drawLine(QPointF(32.5, 16.5), QPointF(37, 11))
        elif t == "voz":
            if self.tocando:
                for i, a in enumerate((6, 12, 8, 14, 7)):
                    x = 13 + i * 4.5
                    p.drawLine(QPointF(x, 22 - a / 2), QPointF(x, 22 + a / 2))
            else:
                tri = QPainterPath(QPointF(18, 14))
                tri.lineTo(QPointF(31, 22))
                tri.lineTo(QPointF(18, 30))
                tri.closeSubpath()
                p.setBrush(self.cor)
                p.drawPath(tri)
        elif t == "mic":                                # microfone
            p.drawRoundedRect(QRectF(18, 11, 8, 14), 4, 4)
            arco = QPainterPath(QPointF(14, 21))
            arco.cubicTo(QPointF(14, 31), QPointF(30, 31), QPointF(30, 21))
            p.drawPath(arco)
            p.drawLine(QPointF(22, 28.5), QPointF(22, 33))
        elif t == "pc":                                 # monitor
            p.drawRoundedRect(QRectF(11, 13, 22, 15), 2.5, 2.5)
            p.drawLine(QPointF(22, 28), QPointF(22, 32))
            p.drawLine(QPointF(17, 32.5), QPointF(27, 32.5))
        elif t == "ok":
            p.drawLine(QPointF(14, 23), QPointF(20, 29))
            p.drawLine(QPointF(20, 29), QPointF(31, 16))
        elif t == "x":
            p.drawLine(QPointF(16, 16), QPointF(28, 28))
            p.drawLine(QPointF(28, 16), QPointF(16, 28))
        elif t == "espera":
            p.drawArc(QRectF(13, 13, 18, 18), 90 * 16, -270 * 16)
        p.end()


# ===================================================================== entrada em cascata
def aparecer(pecas: list, janela_ms: int = 70, dur: int = 420, sumir: bool = False, depois=None):
    """Faz as peças aparecerem (ou sumirem) uma depois da outra, com opacidade."""
    anims = []
    for i, w in enumerate(pecas):
        ef = QGraphicsOpacityEffect(w)
        ef.setOpacity(1.0 if sumir else 0.0)
        w.setGraphicsEffect(ef)
        a = QPropertyAnimation(ef, b"opacity", w)
        a.setDuration(dur if not sumir else 180)
        a.setStartValue(1.0 if sumir else 0.0)
        a.setEndValue(0.0 if sumir else 1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)
        if not sumir:
            # ao terminar, tira o efeito (deixa o texto nítido e sem custo)
            a.finished.connect(lambda w=w: w.setGraphicsEffect(None))
        anims.append((a, 0 if sumir else i * janela_ms))
    from PySide6.QtCore import QTimer
    for a, atraso in anims:
        QTimer.singleShot(atraso, a.start)
    if depois:
        total = (180 if sumir else dur + janela_ms * max(0, len(pecas) - 1)) + 20
        QTimer.singleShot(total, depois)
    return [a for a, _ in anims]


def esticavel(w: QWidget) -> QWidget:
    w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    return w
