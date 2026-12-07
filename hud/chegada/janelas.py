"""As duas janelas da rotina: a tela preta (saída) e a animação da chegada.

TelaPreta      um QWidget preto, sem WebGL e sem animação (CPU zero), um por monitor.
               Fica no processo do Atlas.
JanelaChegada  QWebEngineView em tela cheia com hud/web/chegada.html, uma por monitor;
               só é criada no processo separado da animação (hud/chegada/processo.py).
               Os dados vão na URL (JSON em base64 depois do #). Quando a página
               termina, o título vira "chegada-fim" e a janela avisa por `terminou`.

Home ou Esc numa das janelas emite `tecla` (o núcleo trata como a tecla Home).
Só são criadas na thread da tela.
"""
import base64
import json
import logging

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import QVBoxLayout, QWidget

from config import ajustes

log = logging.getLogger("atlas.chegada")
ARQUIVO = ajustes.RAIZ / "hud" / "web" / "chegada.html"
BANDEIRAS = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint


def _teclas(janela: QWidget):
    for tecla in (Qt.Key_Home, Qt.Key_Escape):
        atalho = QShortcut(QKeySequence(tecla), janela)
        atalho.setContext(Qt.WindowShortcut)
        atalho.activated.connect(janela.tecla.emit)


class TelaPreta(QWidget):
    tecla = Signal()

    def __init__(self, tela):
        super().__init__(None, BANDEIRAS)
        self.setWindowTitle("Atlas: até mais")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAutoFillBackground(True)
        paleta = self.palette()
        paleta.setColor(self.backgroundRole(), QColor(0, 0, 0))
        self.setPalette(paleta)
        self.setCursor(Qt.BlankCursor)
        _teclas(self)
        self.setGeometry(tela.geometry())

    clique_sai = False                         # tela da noite: clicar também tira a tela
    abertas = 0                                # quantas telas pretas do Atlas estão na tela

    def mousePressEvent(self, ev):
        if self.clique_sai:
            self.tecla.emit()

    def mostrar(self):
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        TelaPreta.abertas += 1
        # a ilha fica por cima da tela preta (dá para ver o Atlas "dormindo")
        QTimer.singleShot(400, levantar_ilha)

    def closeEvent(self, ev):
        TelaPreta.abertas = max(0, TelaPreta.abertas - 1)
        super().closeEvent(ev)
        QTimer.singleShot(100, levantar_ilha)


def levantar_ilha():
    """Reposiciona a ilha e põe ela por cima (as telas pretas não contam como tela cheia)."""
    from PySide6.QtWidgets import QApplication
    for w in QApplication.topLevelWidgets():
        if getattr(w, "e_ilha", False):
            try:
                w.posicionar()
                if w.isVisible():
                    w.raise_()
            except Exception:                  # noqa: BLE001
                pass


class JanelaChegada(QWidget):
    tecla = Signal()
    terminou = Signal()
    carregou = Signal()

    def __init__(self, dados: dict, tela):
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        super().__init__(None, BANDEIRAS)
        self.setWindowTitle("Atlas: bem-vindo")
        self.setStyleSheet("background: #000")
        self.setCursor(Qt.BlankCursor)
        _teclas(self)
        self._terminou = False

        self.view = QWebEngineView(self)
        pagina = QWebEnginePage(self.view)
        pagina.setBackgroundColor(QColor(0, 0, 0))
        s = pagina.settings()
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        s.setAttribute(QWebEngineSettings.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.ShowScrollBars, False)
        self.view.setPage(pagina)
        self.view.setCursor(Qt.BlankCursor)
        self.view.titleChanged.connect(self._titulo)
        self.view.loadFinished.connect(lambda ok: self.carregou.emit())

        caixa = QVBoxLayout(self)
        caixa.setContentsMargins(0, 0, 0, 0)
        caixa.addWidget(self.view)

        url = QUrl.fromLocalFile(str(ARQUIVO))
        texto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        url.setFragment(base64.urlsafe_b64encode(texto).decode("ascii"))
        self.view.load(url)
        self.setGeometry(tela.geometry())

        # garantia: se a página travar, fecha mesmo assim
        self._limite = QTimer(self)
        self._limite.setSingleShot(True)
        self._limite.timeout.connect(self._fim)
        self._limite.start(int((float(dados.get("duracao", 20)) + 8) * 1000))

    def mostrar(self):
        self.showFullScreen()
        self.raise_()
        self.activateWindow()

    def comecar(self, quando_ms: float):
        """Começa a animação no instante combinado (ms desde 1970): as janelas andam juntas."""
        self.view.page().runJavaScript(f"window.chegada && window.chegada.comecar({quando_ms:.0f})")

    def _titulo(self, titulo: str):
        if titulo == "chegada-fim":
            self._fim()

    def _fim(self):
        if not self._terminou:
            self._terminou = True
            self.terminou.emit()

    def destruir(self):
        """Fecha de vez: sem página, sem WebGL, sem processo do QtWebEngine sobrando."""
        self._limite.stop()
        pagina = self.view.page()
        self.view.setPage(None)
        if pagina is not None:
            pagina.deleteLater()
        self.close()
        self.deleteLater()
