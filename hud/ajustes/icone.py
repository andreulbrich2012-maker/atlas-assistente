"""Ícone do Atlas: a gotinha branca com olhinhos (o mesmo desenho de hud/ilha/rosto.py)
sem fundo (sem quadrado preto atrás).

O SVG versionado fica em config/app/atlas.svg e é gerado daqui, pintando com a própria função
desenhar() do bonequinho num QSvgGenerator. Para gerar de novo (depois de mudar o rosto):
  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m hud.ajustes.icone
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QRectF, QSize
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtSvg import QSvgGenerator

RAIZ = Path(__file__).resolve().parent.parent.parent
SVG = RAIZ / "config" / "app" / "atlas.svg"
LADO = 128          # o GNOME escala; 128 é o tamanho de referência dos ícones de app
EXPRESSAO = "feliz"
FUNDO = False       # o quadrado preto arredondado atrás da gotinha


def pintar(p: QPainter, lado: float = LADO, expressao: str = EXPRESSAO, fundo: bool = FUNDO):
    """Bonequinho (com o fundo preto arredondado se fundo=True). Serve para o SVG e para a janela."""
    from hud.ilha import rosto
    p.setRenderHint(QPainter.Antialiasing, True)
    margem = lado * 0.04
    caixa = QRectF(margem, margem, lado - 2 * margem, lado - 2 * margem)
    if fundo:
        quadro = QPainterPath()
        quadro.addRoundedRect(caixa, lado * 0.22, lado * 0.22)
        p.fillPath(quadro, QColor(12, 12, 14))
    # a caixa do rosto tem folga para os enfeites (zzz, ?); aqui a gotinha ocupa ~2/3 do ícone
    folga = 0.05 if fundo else 0.06       # sem o quadro, a gotinha ocupa quase o ícone todo
    dentro = caixa.adjusted(-lado * folga, -lado * folga * 0.6, lado * folga, lado * folga * 1.2)
    if not fundo:      # a caixa do rosto deixa folga em cima/à direita (zzz): centraliza a gotinha
        dentro.translate(lado * 0.05, -lado * 0.08)
    rosto.desenhar(p, dentro, rosto.parametros(expressao))


def gerar_svg(expressao: str = EXPRESSAO) -> str:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    ger = QSvgGenerator()
    ger.setOutputDevice(buf)
    ger.setSize(QSize(LADO, LADO))
    ger.setViewBox(QRectF(0, 0, LADO, LADO))
    ger.setTitle("Atlas")
    ger.setDescription("A gotinha do Atlas")
    p = QPainter(ger)
    pintar(p, LADO, expressao)
    p.end()
    return bytes(buf.data()).decode("utf-8")


def main(destino: str | None = None):
    from PySide6.QtWidgets import QApplication
    global _APP                                  # o app Qt precisa ficar vivo até o fim
    _APP = QApplication.instance() or QApplication(sys.argv)
    alvo = Path(destino) if destino else SVG
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(gerar_svg(), encoding="utf-8")
    print(alvo)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
