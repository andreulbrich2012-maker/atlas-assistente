"""O rosto da ilha virado imagem polar para o ventilador de LED do holograma.

O ventilador tem 4 braços de 9 LEDs (fita de 144/m, passo 6,94 mm) intercalados de 1/4 de
passo: 36 anéis do centro (7,5 mm) até a borda (68,2 mm). A cada volta ele acende COLUNAS
colunas. Aqui o rosto é pintado (hud/ilha/rosto.desenhar, o mesmo da ilha) e amostrado
nesses anéis e colunas: bytes RGB na ordem [coluna][anel], coluna 0 = direita, crescendo no
sentido horário da tela (y para baixo), anel 0 = centro.
"""
import math

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter

ANEIS = 36
PASSO_MM = 6.94
BRACOS = 4
R0_MM = 7.5
R_MAX_MM = R0_MM + (ANEIS - 1) * PASSO_MM / BRACOS
LADO = 256                     # o rosto é pintado em 256x256 (36 anéis não pedem mais)


def raios() -> list:
    """Raio de cada anel em fração do raio do disco (0..1)."""
    return [(R0_MM + i * PASSO_MM / BRACOS) / R_MAX_MM for i in range(ANEIS)]


def pintar(q: dict, lado: int = LADO) -> QImage:
    """O rosto enchendo o círculo (mesmo enquadramento do firmware do ventilador)."""
    from hud.ilha import rosto
    img = QImage(lado, lado, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    L = lado * 1518 / 1024
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    rosto.desenhar(p, QRectF(lado / 2 - L / 2 + 0.0655 * L, lado / 2 - L / 2 - 0.0144 * L, L, L), q)
    p.end()
    return img


def polar(q: dict, colunas: int = 200, img: QImage | None = None) -> bytes:
    img = img or pintar(q)
    lado = img.width()
    meio = lado / 2
    rs = [f * (meio - 1) for f in raios()]
    out = bytearray(colunas * ANEIS * 3)
    n = 0
    for c in range(colunas):
        a = 2 * math.pi * c / colunas
        cos, sen = math.cos(a), math.sin(a)
        for r in rs:
            x = min(lado - 1, max(0, int(meio + r * cos)))
            y = min(lado - 1, max(0, int(meio + r * sen)))
            px = img.pixel(x, y)
            out[n] = (px >> 16) & 255
            out[n + 1] = (px >> 8) & 255
            out[n + 2] = px & 255
            n += 3
    return bytes(out)


def pedacos(quadro: bytes, ident: int, colunas: int, por_pacote: int = 13) -> list:
    """Pacotes UDP 'AQ' id col n + RGB (13 colunas = 1411 bytes, cabe num pacote de Wi-Fi)."""
    passo = ANEIS * 3
    out = []
    for col in range(0, colunas, por_pacote):
        n = min(por_pacote, colunas - col)
        cab = b"AQ" + (ident & 0xFFFF).to_bytes(2, "little") + col.to_bytes(2, "little") + bytes([n])
        out.append(cab + quadro[col * passo:(col + n) * passo])
    return out
