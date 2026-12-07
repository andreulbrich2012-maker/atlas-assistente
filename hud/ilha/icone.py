"""Ícone do canto: no lugar da ilha, quando a pessoa escolhe "Só um ícone no canto".

Uma bolinha preta pequena no canto de cima à esquerda, no estilo da ilha (preto e branco),
que só aparece enquanto o Atlas está ouvindo, pensando ou falando, com um desenho para cada:
  ouvindo   três barrinhas que sobem e descem com a voz
  pensando  três pontinhos acendendo em fila
  falando   ondas saindo de um ponto
Dormindo ou mudo, some. Não pega clique (o mouse passa por ela) e só anima quando aparece.
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

LADO = 44            # px
MARGEM = 14          # distância do canto
ESTADOS = ("ouvindo", "pensando", "falando")


class IconeEstado(QWidget):
    def __init__(self, tela=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
                         | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setWindowTitle("Atlas — ícone")
        self.setFixedSize(LADO, LADO)
        self.estado = "dormindo"
        self.nivel = 0.0                      # volume da voz (0..1), para as barrinhas
        self._tela = tela
        self._t0 = time.monotonic()
        self._quadro = QTimer(self, interval=40, timeout=self.update)   # 25 fps só visível

    # ---------- API
    def mudar(self, estado: str, tela=None):
        if tela is not None:
            self._tela = tela
        self.estado = estado
        if estado in ESTADOS:
            self._posicionar()
            if not self.isVisible():
                self.show()
            self._quadro.start()
            self.update()
        else:
            self._quadro.stop()
            self.hide()

    def volume(self, valor: float):
        self.nivel = max(0.0, min(1.0, float(valor)))

    def fechar(self):
        self._quadro.stop()
        self.hide()
        self.deleteLater()

    # ---------- lugar
    def _posicionar(self):
        tela = self._tela or QGuiApplication.primaryScreen()
        if tela is None:
            return
        g = tela.geometry()
        self.move(g.left() + MARGEM, g.top() + MARGEM)

    # ---------- desenho
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(0, 0, 0, 235))
        p.drawEllipse(QRectF(0.5, 0.5, LADO - 1, LADO - 1))
        t = time.monotonic() - self._t0
        c = LADO / 2
        branco = QColor(245, 245, 245)
        if self.estado == "ouvindo":
            p.setPen(Qt.NoPen)
            p.setBrush(branco)
            for i, fase in enumerate((0.0, 1.3, 2.6)):
                h = 6 + 12 * max(self.nivel * 1.4, 0.25 + 0.25 * math.sin(t * 6 + fase))
                h = min(h, 22)
                x = c - 9 + i * 7
                p.drawRoundedRect(QRectF(x, c - h / 2, 4, h), 2, 2)
        elif self.estado == "pensando":
            p.setPen(Qt.NoPen)
            for i in range(3):
                luz = 0.35 + 0.65 * max(0.0, math.sin(t * 4 - i * 0.9))
                p.setBrush(QColor(245, 245, 245, int(255 * luz)))
                p.drawEllipse(QRectF(c - 11 + i * 8, c - 3, 6, 6))
        elif self.estado == "falando":
            p.setBrush(branco)
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(c - 10, c - 3, 6, 6))
            p.setBrush(Qt.NoBrush)
            for i in range(3):
                fase = (t * 1.6 + i / 3) % 1.0
                raio = 6 + 12 * fase
                p.setPen(QPen(QColor(245, 245, 245, int(230 * (1 - fase))), 2.2, Qt.SolidLine,
                              Qt.RoundCap))
                p.drawArc(QRectF(c - 7 - raio, c - raio, 2 * raio, 2 * raio), -45 * 16, 90 * 16)
        p.end()
