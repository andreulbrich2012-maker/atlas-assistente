"""Janela transparente do Qt com o orbe em Three.js.

O Python manda o estado e o volume ao orbe pelo QWebChannel. A janela fica num canto
da tela, por cima das outras, sem borda e sem pegar os cliques do mouse.
No Wayland ela roda pelo XWayland (QT_QPA_PLATFORM=xcb, ver atlas.sh), porque só assim
o Qt consegue pôr a janela no canto e mantê-la por cima.
"""
import logging

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QWidget, QVBoxLayout

from config import ajustes

log = logging.getLogger("atlas.orbe")
ARQUIVO = ajustes.RAIZ / "hud" / "web" / "orbe.html"


class Ponte(QObject):
    """O que o JavaScript do orbe enxerga (canal.objects.ponte)."""
    estadoMudou = Signal(str)
    volumeMudou = Signal(float)
    ao_ficar_pronto = None

    @Slot()
    def pronto(self):
        log.info("Orbe carregado.")
        if self.ao_ficar_pronto:
            self.ao_ficar_pronto()


class Pagina(QWebEnginePage):
    def javaScriptConsoleMessage(self, nivel, mensagem, linha, origem):
        log.debug("orbe.js:%s %s", linha, mensagem)


class JanelaOrbe(QWidget):
    # sinais internos: podem ser emitidos de qualquer thread (o Qt entrega na thread da tela)
    _estado = Signal(str)
    _volume = Signal(float)

    def __init__(self, tamanho=300, margem=24):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Atlas")
        self.resize(tamanho, tamanho)

        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WA_TranslucentBackground)
        self.view.setStyleSheet("background: transparent")
        pagina = Pagina(self.view)
        pagina.setBackgroundColor(QColor(0, 0, 0, 0))
        s = pagina.settings()
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        s.setAttribute(QWebEngineSettings.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.ShowScrollBars, False)
        self.view.setPage(pagina)

        self.ponte = Ponte()
        self.canal = QWebChannel(pagina)
        self.canal.registerObject("ponte", self.ponte)
        pagina.setWebChannel(self.canal)
        self._estado.connect(self.ponte.estadoMudou)
        self._volume.connect(self.ponte.volumeMudou)
        self._ultimo = "dormindo"
        # o estado pedido antes da página carregar não pode se perder
        self.ponte.ao_ficar_pronto = lambda: self.ponte.estadoMudou.emit(self._ultimo)

        caixa = QVBoxLayout(self)
        caixa.setContentsMargins(0, 0, 0, 0)
        caixa.addWidget(self.view)
        self.view.load(QUrl.fromLocalFile(str(ARQUIVO)))

        tela = QGuiApplication.primaryScreen().availableGeometry()
        self.move(tela.right() - tamanho - margem, tela.bottom() - tamanho - margem)

    def estado(self, nome: str):
        self._ultimo = nome
        self._estado.emit(nome)

    def volume(self, valor: float):
        self._volume.emit(float(valor))
