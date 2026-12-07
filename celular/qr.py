"""Janelinha do QR de pareamento.

O ControleQR nasce na thread da tela (o núcleo cria); as ferramentas, que rodam em outra
thread, chamam mostrar()/fechar() e o sinal leva o pedido para a thread certa.
A janela some sozinha quando o código vence, quando o celular parear ou no Esc, e é
destruída (deleteLater) — não fica nada aberto gastando memória.
"""
import qrcode
from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from celular.aparelhos import VALIDADE_CODIGO

_controle = None


def controle_qr() -> "ControleQR | None":
    return _controle


def imagem_qr(texto: str, tamanho: int = 360) -> QImage:
    """Desenha o QR com QPainter (sem precisar do Pillow)."""
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=3)
    qr.add_data(texto)
    qr.make(fit=True)
    matriz = qr.get_matrix()
    n = len(matriz)
    img = QImage(tamanho, tamanho, QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    lado = tamanho / n
    for y, linha in enumerate(matriz):
        for x, preto in enumerate(linha):
            if preto:
                p.fillRect(QRectF(x * lado, y * lado, lado + 0.5, lado + 0.5), QColor("black"))
    p.end()
    return img


class JanelaQR(QWidget):
    def __init__(self, texto: str, codigo: str):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Atlas — parear celular")
        self.setStyleSheet("background: #16161a; color: #f5f5f5;")
        caixa = QVBoxLayout(self)
        caixa.setContentsMargins(24, 20, 24, 20)
        titulo = QLabel("Aponte a câmera do app do Atlas")
        titulo.setAlignment(Qt.AlignCenter)
        titulo.setFont(QFont("", 13))
        qr = QLabel()
        qr.setPixmap(QPixmap.fromImage(imagem_qr(texto)))
        qr.setAlignment(Qt.AlignCenter)
        cod = QLabel(f"Código: {codigo[:3]} {codigo[3:]}")
        cod.setAlignment(Qt.AlignCenter)
        cod.setFont(QFont("", 20, QFont.Bold))
        aviso = QLabel("Vale por 5 minutos. Esc fecha.")
        aviso.setAlignment(Qt.AlignCenter)
        aviso.setStyleSheet("color: #96969b;")
        for w in (titulo, qr, cod, aviso):
            caixa.addWidget(w)
        QTimer.singleShot(VALIDADE_CODIGO * 1000, self.close)

    def keyPressEvent(self, evento):
        if evento.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(evento)


class ControleQR(QObject):
    _pedir_mostrar = Signal(str, str)
    _pedir_fechar = Signal()

    def __init__(self):
        global _controle
        super().__init__()
        self._janela = None
        self._pedir_mostrar.connect(self._mostrar)
        self._pedir_fechar.connect(self._fechar)
        _controle = self

    def mostrar(self, texto: str, codigo: str):
        self._pedir_mostrar.emit(texto, codigo)

    def fechar(self):
        self._pedir_fechar.emit()

    @Slot(str, str)
    def _mostrar(self, texto, codigo):
        self._fechar()
        janela = JanelaQR(texto, codigo)
        janela.destroyed.connect(lambda *_, j=janela: self._sumiu(j))
        self._janela = janela
        janela.show()
        janela.raise_()
        janela.activateWindow()

    @Slot()
    def _fechar(self):
        if self._janela is not None:
            self._janela.close()
            self._janela = None

    def _sumiu(self, janela):
        if self._janela is janela:
            self._janela = None
