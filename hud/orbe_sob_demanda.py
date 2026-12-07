"""O orbe só existe enquanto o Atlas conversa.

Dormindo, a janela do orbe é destruída: nada de WebGL, nada de animação, CPU zero.
Quando ele acorda, o orbe é criado de novo (leva menos de 1 s para aparecer).
Com ajustes.ORBE = "nunca", o orbe não aparece nunca e o QtWebEngine nem é carregado.

Os métodos estado() e volume() podem ser chamados de qualquer thread.
"""
from PySide6.QtCore import QObject, QTimer, Signal, Slot

from config import ajustes

FECHAR_DEPOIS_MS = 1200      # deixa o orbe "apagar" antes de sumir


class OrbeSobDemanda(QObject):
    _estado = Signal(str)
    _volume = Signal(float)

    def __init__(self):
        super().__init__()
        self.ligado = ajustes.ORBE != "nunca"
        self.janela = None
        self.fechar = QTimer(self)
        self.fechar.setSingleShot(True)
        self.fechar.timeout.connect(self._destruir)
        self._estado.connect(self._mudar_estado)
        self._volume.connect(self._mudar_volume)

    # chamados de qualquer thread
    def estado(self, nome: str):
        if self.ligado:
            self._estado.emit(nome)

    def volume(self, valor: float):
        if self.ligado and self.janela is not None:
            self._volume.emit(float(valor))

    # rodam na thread da tela
    @Slot(str)
    def _mudar_estado(self, nome):
        if nome == "dormindo":
            if self.janela is not None:
                self.janela.estado(nome)
                self.fechar.start(FECHAR_DEPOIS_MS)
            return
        self.fechar.stop()
        if self.janela is None:
            from hud.orbe import JanelaOrbe      # só carrega o QtWebEngine quando precisa
            self.janela = JanelaOrbe()
            self.janela.show()
        self.janela.estado(nome)

    @Slot(float)
    def _mudar_volume(self, valor):
        if self.janela is not None:
            self.janela.volume(valor)

    @Slot()
    def _destruir(self):
        if self.janela is not None:
            self.janela.view.setPage(None)
            self.janela.close()
            self.janela.deleteLater()
            self.janela = None
