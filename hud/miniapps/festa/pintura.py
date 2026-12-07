"""Cores, fontes e desenhos do modo festa, no jeito da ilha: preto macio, cantos redondos, a gotinha.

Tudo desenha numa tela VIRTUAL de 1600x900 (a janela escala para o monitor). Os jogos usam:
    C["humano"] (rosa) para o usuário, C["atlas"] (menta) para o Atlas
    caixa(), superficie(), texto(), botao(), disco(), tabuleiro(), realce_casa(), gotinha(),
    mini_gotinha(), pop(), quadrado_que_cabe()
Curvas de animação (u de 0 a 1): suave, sair (cúbica), sair_back (passa e volta), quique, mola.

Tipografia: Fredoka One (empacotada em fontes/, OFL) só nos títulos e números grandes;
Inter (do sistema) no resto. Sem Fredoka, cai para Inter Display.
"""
from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QLinearGradient, QPainter,
                           QPainterPath, QPen, QRadialGradient)

from hud.ilha import rosto

LARGURA, ALTURA = 1600, 900

C = {
    # neutros quase pretos, como a ilha (nada de roxo no fundo)
    "fundo": QColor("#0E0E11"),
    "fundo2": QColor("#15151A"),
    "card": QColor("#1B1B21"),
    "card2": QColor("#25252D"),
    "linha": QColor("#32323B"),
    "texto": QColor("#F4F4F6"),
    "texto2": QColor("#A6A6B0"),
    "apagado": QColor("#64646E"),
    # quem joga
    "humano": QColor("#FF8FC0"),      # rosa: o usuário
    "atlas": QColor("#7FE3C4"),      # menta: o Atlas
    # acentos
    "amarelo": QColor("#FFD36E"),
    "lilas": QColor("#B9A6FF"),
    "ceu": QColor("#7CC4FF"),
    "pessego": QColor("#FFB088"),
    "vermelho": QColor("#FF6B7A"),
    "verde": QColor("#9BE67A"),
    "branco": QColor("#FAFAFC"),
    # um acento por categoria do hub
    "tabuleiro": QColor("#F2B65E"),  # âmbar de madeira
    "cartas": QColor("#FF8C78"),     # coral
    "palavras": QColor("#B6A6FF"),   # lilás
    "rapidinhos": QColor("#6FC8FF"), # céu
}

FAMILIA = "Inter"
_DISPLAY: Optional[str] = None


def familia_display() -> str:
    """Fredoka One (empacotada) para títulos; carrega uma vez. Sem ela: Inter Display."""
    global _DISPLAY
    if _DISPLAY is None:
        _DISPLAY = "Inter Display"
        arq = Path(__file__).with_name("fontes") / "FredokaOne-Regular.ttf"
        try:
            i = QFontDatabase.addApplicationFont(str(arq))
            fams = QFontDatabase.applicationFontFamilies(i) if i >= 0 else []
            if fams:
                _DISPLAY = fams[0]
        except Exception:
            pass
    return _DISPLAY


def cor(nome_ou_cor, alfa: Optional[int] = None) -> QColor:
    if isinstance(nome_ou_cor, str):
        c = QColor(C[nome_ou_cor]) if nome_ou_cor in C else QColor(nome_ou_cor)   # nome ou "#hex"
    else:
        c = QColor(nome_ou_cor)
    if alfa is not None:
        c.setAlpha(max(0, min(255, int(alfa))))
    return c


def misturar(a, b, t: float) -> QColor:
    a, b = cor(a), cor(b)
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t), int(a.alpha() + (b.alpha() - a.alpha()) * t))


# ---------------------------------------------------------------- curvas
suave = rosto.suave
mola = rosto.mola


def limitar(u: float) -> float:
    return 0.0 if u <= 0 else 1.0 if u >= 1 else u


def sair(u: float) -> float:
    """Cúbica que chega devagar (ease-out)."""
    u = limitar(u)
    return 1 - (1 - u) ** 3


def sair_back(u: float, s: float = 1.6) -> float:
    """Passa um tiquinho do alvo e volta (ease-out-back)."""
    u = limitar(u) - 1
    return 1 + (s + 1) * u ** 3 + s * u ** 2


def quique(u: float) -> float:
    """Cai e quica duas vezes (ease-out-bounce)."""
    u = limitar(u)
    n, d = 7.5625, 2.75
    if u < 1 / d:
        return n * u * u
    if u < 2 / d:
        u -= 1.5 / d
        return n * u * u + 0.75
    if u < 2.5 / d:
        u -= 2.25 / d
        return n * u * u + 0.9375
    u -= 2.625 / d
    return n * u * u + 0.984375


def trecho(u: Optional[float], a: float, b: float) -> float:
    """Progresso 0..1 de u dentro da janela [a, b] (None = já acabou = 1)."""
    if u is None:
        return 1.0
    return limitar((u - a) / (b - a))


# ---------------------------------------------------------------- texto
def fonte(px: float, peso: int = 600, display: bool = False) -> QFont:
    f = QFont(familia_display() if display else FAMILIA)
    f.setPixelSize(max(1, int(round(px))))
    if not display:
        f.setWeight(QFont.Weight(peso))
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def texto(p: QPainter, ret: QRectF, s: str, px: float = 24, c="texto", alinh=Qt.AlignCenter,
          peso: int = 600, display: bool = False, quebra: bool = True):
    p.save()
    p.setFont(fonte(px, peso, display))
    p.setPen(cor(c))
    p.drawText(ret, int(alinh) | (int(Qt.TextWordWrap) if quebra else 0), s)
    p.restore()


def largura_texto(s: str, px: float, peso: int = 600, display: bool = False) -> float:
    from PySide6.QtGui import QFontMetricsF
    return QFontMetricsF(fonte(px, peso, display)).horizontalAdvance(s)


# ---------------------------------------------------------------- superfícies
def caixa(p: QPainter, ret: QRectF, preench, raio: float = 22, borda=None, largura_borda=2.0):
    p.save()
    p.setPen(QPen(cor(borda), largura_borda) if borda is not None else Qt.NoPen)
    p.setBrush(cor(preench) if not hasattr(preench, "stops") else preench)
    p.drawRoundedRect(ret, raio, raio)
    p.restore()


def sombra(p: QPainter, ret: QRectF, raio: float = 22, alcance: float = 18, alfa: int = 90,
           dy: float = 8):
    """Sombra macia em camadas (sem blur de verdade, que é caro): várias cascas transparentes."""
    if alfa <= 0 or alcance <= 0:
        return
    p.save()
    p.setPen(Qt.NoPen)
    n = 7
    for k in range(n):
        f = (k + 1) / n
        e = alcance * (1 - f)
        a = alfa * (f ** 2) / n * 1.9
        p.setBrush(QColor(0, 0, 0, int(min(255, a))))
        r = ret.adjusted(-e, -e + dy, e, e + dy)
        p.drawRoundedRect(r, raio + e, raio + e)
    p.restore()


def superficie(p: QPainter, ret: QRectF, preench="card", raio: float = 22, elevacao: float = 0.0,
               borda=None, brilho: float = 1.0):
    """Cartão com sombra (elevacao 0..1), filete de luz em cima e borda finíssima."""
    if elevacao > 0:
        sombra(p, ret, raio, 10 + 26 * elevacao, int(70 + 80 * elevacao), 4 + 10 * elevacao)
    base = cor(preench) if not hasattr(preench, "stops") else None
    p.save()
    p.setPen(Qt.NoPen)
    if base is not None:
        g = QLinearGradient(ret.topLeft(), ret.bottomLeft())
        g.setColorAt(0, base.lighter(108))
        g.setColorAt(1, base)
        p.setBrush(g)
    else:
        p.setBrush(preench)
    p.drawRoundedRect(ret, raio, raio)
    # filete de luz no alto (o "vidro" da ilha)
    if brilho > 0:
        luz = QLinearGradient(ret.topLeft(), QPointF(ret.left(), ret.top() + raio * 1.6))
        luz.setColorAt(0, QColor(255, 255, 255, int(16 * brilho)))
        luz.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(luz, 1.4))
        p.drawRoundedRect(ret.adjusted(0.7, 0.7, -0.7, -0.7), raio, raio)
    if borda is not None:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(cor(borda), 1.6))
        p.drawRoundedRect(ret.adjusted(0.8, 0.8, -0.8, -0.8), raio, raio)
    p.restore()


def fundo(p: QPainter, ret: QRectF, acento=None):
    """Preto macio com um brilho bem leve no alto (e um toque do acento, se vier)."""
    p.fillRect(ret, C["fundo"])
    g = QRadialGradient(QPointF(ret.left() + ret.width() * 0.3, ret.top() - ret.height() * 0.15),
                        ret.width() * 0.75)
    g.setColorAt(0, QColor(255, 255, 255, 13))
    g.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(ret, g)
    if acento is not None:
        g2 = QRadialGradient(QPointF(ret.right() - ret.width() * 0.1, ret.bottom() + ret.height() * 0.1),
                             ret.width() * 0.6)
        g2.setColorAt(0, cor(acento, 16))
        g2.setColorAt(1, cor(acento, 0))
        p.fillRect(ret, g2)


def tabuleiro(p: QPainter, ret: QRectF, base, raio: float = 26, moldura: float = 14):
    """Base de tabuleiro: sombra no chão, moldura com volume e a área de jogo afundadinha."""
    fora = ret.adjusted(-moldura, -moldura, moldura, moldura)
    sombra(p, fora, raio, 30, 150, 14)
    b = cor(base)
    p.save()
    p.setPen(Qt.NoPen)
    g = QLinearGradient(fora.topLeft(), fora.bottomLeft())
    g.setColorAt(0, b.lighter(122))
    g.setColorAt(0.5, b)
    g.setColorAt(1, b.darker(135))
    p.setBrush(g)
    p.drawRoundedRect(fora, raio, raio)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 30), 1.5))
    p.drawRoundedRect(fora.adjusted(1, 1, -1, -1), raio - 1, raio - 1)
    # área de jogo: um degrau para dentro, com sombra interna no alto
    p.setPen(Qt.NoPen)
    p.setBrush(b.darker(150))
    ri = max(4.0, raio - moldura * 0.6)
    p.drawRoundedRect(ret.adjusted(-3, -3, 3, 3), ri, ri)
    p.restore()


_GRAOS: dict = {}


def _grao(tipo: str, semente: int):
    """Ladrilho 160x160 de textura (gerado uma vez e guardado): 'grao' = pontinhos claros e
    escuros (feltro, papel, terra); 'fibra' = risquinhos horizontais (madeira, tecido)."""
    from PySide6.QtGui import QImage
    chave = (tipo, semente)
    if chave in _GRAOS:
        return _GRAOS[chave]
    n = 160
    img = QImage(n, n, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    rng = random.Random(semente)
    q = QPainter(img)
    q.setRenderHint(QPainter.Antialiasing)
    q.setPen(Qt.NoPen)
    if tipo == "fibra":
        for _ in range(140):
            y = rng.random() * n
            x = rng.random() * n
            w = 10 + rng.random() * 40
            claro = rng.random() < 0.5
            q.setBrush(QColor(255, 255, 255, 16) if claro else QColor(0, 0, 0, 26))
            for dx in (0, -n):                    # costura do ladrilho
                q.drawRoundedRect(QRectF(x + dx, y, w, 0.9 + rng.random() * 0.8), 0.6, 0.6)
    else:
        for _ in range(900):
            x, y = rng.random() * n, rng.random() * n
            r = 0.35 + rng.random() * 0.75
            claro = rng.random() < 0.45
            q.setBrush(QColor(255, 255, 255, 22) if claro else QColor(0, 0, 0, 34))
            q.drawEllipse(QPointF(x, y), r, r)
    q.end()
    _GRAOS[chave] = img
    return img


def textura(p: QPainter, forma, forca: float = 1.0, tipo: str = "grao", semente: int = 1,
            escala: float = 1.0):
    """Cobre `forma` (QRectF ou QPainterPath) com a textura discreta (forca 0..1 = opacidade)."""
    if forca <= 0.01:
        return
    from PySide6.QtGui import QBrush, QTransform
    p.save()
    if isinstance(forma, QPainterPath):
        p.setClipPath(forma, Qt.IntersectClip)
        ret = forma.boundingRect()
    else:
        ret = QRectF(forma)
        p.setClipRect(ret, Qt.IntersectClip)
    p.setOpacity(p.opacity() * min(1.0, forca))
    pincel = QBrush(_grao(tipo, semente))
    t = QTransform()
    t.translate(ret.left(), ret.top())
    t.scale(escala, escala)
    pincel.setTransform(t)
    p.fillRect(ret, pincel)
    p.restore()


def estrela_path(c: QPointF, r_ext: float, r_int: float = 0.0, pontas: int = 5,
                 giro: float = -90.0) -> QPainterPath:
    """Estrela de `pontas` pontas (vetorial, sem fonte)."""
    r_int = r_int or r_ext * 0.48
    path = QPainterPath()
    for k in range(pontas * 2):
        r = r_ext if k % 2 == 0 else r_int
        a = math.radians(giro + k * 180.0 / pontas)
        pnt = QPointF(c.x() + r * math.cos(a), c.y() + r * math.sin(a))
        if k == 0:
            path.moveTo(pnt)
        else:
            path.lineTo(pnt)
    path.closeSubpath()
    return path


def sombra_interna(p: QPainter, ret: QRectF, raio: float = 8, alfa: int = 90):
    """Gradiente escuro no alto de ret: parece afundado."""
    p.save()
    path = QPainterPath()
    path.addRoundedRect(ret, raio, raio)
    p.setClipPath(path)
    g = QLinearGradient(ret.topLeft(), QPointF(ret.left(), ret.top() + min(ret.height(), 26)))
    g.setColorAt(0, QColor(0, 0, 0, alfa))
    g.setColorAt(1, QColor(0, 0, 0, 0))
    p.fillRect(ret, g)
    p.restore()


def botao(p: QPainter, ret: QRectF, rotulo: str, c="lilas", ativo: bool = True, px: float = 22,
          hover: float = 0.0, cheio: bool = False, aperto: float = 0.0):
    """Pílula clicável. cheio=True é o botão principal (fundo na cor, texto escuro)."""
    r = QRectF(ret)
    if aperto:
        e = 1 - 0.04 * aperto
        r = QRectF(0, 0, ret.width() * e, ret.height() * e)
        r.moveCenter(ret.center())
    r.translate(0, -2 * hover)
    raio = r.height() / 2
    if cheio and ativo:
        base = cor(c)
        superficie(p, r, misturar(base, "branco", 0.08 * hover), raio, elevacao=0.25 + 0.35 * hover,
                   brilho=2.5)
        texto(p, r, rotulo, px, cor("fundo"), peso=750)
    else:
        f = cor(c, 30 + 22 * hover) if ativo else cor("card2", 160)
        caixa(p, r, f, raio, borda=cor(c, 70 + 70 * hover) if ativo else None, largura_borda=1.5)
        texto(p, r, rotulo, px, misturar(c, "branco", 0.55) if ativo else "apagado", peso=680)


# ---------------------------------------------------------------- peças
def disco(p: QPainter, centro: QPointF, raio: float, c, escala: float = 1.0, contorno=None,
          sombra_chao: bool = True, altura: float = 0.0):
    """Peça redonda com volume: sombra no chão, borda escura, cúpula iluminada e brilho.
    altura (0..1) levanta a peça (a sombra fica para trás e mais clara)."""
    if escala <= 0.01:
        return
    r = raio * escala
    base = cor(c)
    p.save()
    p.setPen(Qt.NoPen)
    if sombra_chao:
        sx = r * (0.06 + 0.25 * altura)
        sy = r * (0.16 + 0.35 * altura)
        p.setBrush(QColor(0, 0, 0, int(95 * (1 - 0.45 * altura))))
        p.drawEllipse(centro + QPointF(sx, sy), r * (1.0 + 0.1 * altura), r * (0.96 + 0.1 * altura))
    centro = centro + QPointF(0, -r * 0.3 * altura)
    # corpo: borda mais escura (a lateral da peça)
    p.setBrush(base.darker(150))
    p.drawEllipse(centro, r, r)
    g = QRadialGradient(centro + QPointF(-r * 0.32, -r * 0.42), r * 1.25)
    g.setColorAt(0.0, base.lighter(128))
    g.setColorAt(0.5, base)
    g.setColorAt(1.0, base.darker(118))
    p.setBrush(g)
    p.drawEllipse(centro + QPointF(0, -r * 0.04), r * 0.9, r * 0.9)
    # brilho especular
    gl = QRadialGradient(centro + QPointF(-r * 0.3, -r * 0.42), r * 0.5)
    gl.setColorAt(0, QColor(255, 255, 255, 150))
    gl.setColorAt(1, QColor(255, 255, 255, 0))
    p.setBrush(gl)
    p.drawEllipse(centro + QPointF(-r * 0.3, -r * 0.42), r * 0.5, r * 0.4)
    if contorno is not None:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(cor(contorno), max(1.2, r * 0.06)))
        p.drawEllipse(centro, r, r)
    p.restore()


def realce_casa(p: QPainter, centro: QPointF, raio: float, c="branco", forca: float = 1.0,
                anel: bool = True):
    """Bolinha/anel que marca uma casa possível (forca 0..1 anima a entrada)."""
    if forca <= 0.01:
        return
    p.save()
    if anel:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(cor(c, int(200 * forca)), max(2.0, raio * 0.14)))
        p.drawEllipse(centro, raio * (0.75 + 0.25 * sair_back(forca)), raio * (0.75 + 0.25 * sair_back(forca)))
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(cor(c, int(170 * forca)))
        rr = raio * sair_back(forca)
        p.drawEllipse(centro, rr, rr)
    p.restore()


def brilho_casa(p: QPainter, ret: QRectF, c="amarelo", forca: float = 1.0, raio: float = 8):
    """Brilho suave no fundo de uma casa (último lance)."""
    if forca <= 0.01:
        return
    g = QRadialGradient(ret.center(), max(ret.width(), ret.height()) * 0.7)
    g.setColorAt(0, cor(c, int(70 * forca)))
    g.setColorAt(1, cor(c, int(18 * forca)))
    caixa(p, ret, g, raio, borda=cor(c, int(170 * forca)), largura_borda=2.5)


# ---------------------------------------------------------------- a gotinha
def gotinha(p: QPainter, centro: QPointF, largura: float, expressao: str = "feliz",
            olhar: tuple = (0.0, 0.0), opac: float = 1.0, tinta=None, q: Optional[dict] = None,
            sombra_chao: bool = True):
    """A gotinha da ilha (rosto.desenhar), com o centro do corpo em `centro`.
    q = quadro pronto do ModeloRosto (troca de expressão animada); senão, a expressão parada."""
    if opac <= 0.01 or largura <= 1:
        return
    s = largura / (2 * rosto.RX)
    cx = rosto.CAIXA
    ret = QRectF(0, 0, cx.width() * s, cx.height() * s)
    ret.moveCenter(centro + QPointF((cx.center().x() - rosto.CENTRO.x()) * s,
                                    (cx.center().y() - rosto.CENTRO.y()) * s))
    q = dict(q) if q is not None else dict(rosto.parametros(expressao))
    if olhar != (0.0, 0.0):
        q["olhar_x"], q["olhar_y"] = olhar
    p.save()
    if sombra_chao:
        p.setPen(Qt.NoPen)
        g = QRadialGradient(centro + QPointF(0, largura * 0.52), largura * 0.42)
        g.setColorAt(0, QColor(0, 0, 0, int(110 * opac)))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.setBrush(g)
        p.drawEllipse(centro + QPointF(0, largura * 0.52), largura * 0.42, largura * 0.1)
    rosto.desenhar(p, ret, q, opacidade=opac, tinta=tinta)
    p.restore()


def mini_gotinha(p: QPainter, alvo: QPointF, anim: float, tamanho: float = 46):
    """A gotinha caindo no alvo do lance do Atlas: desce, pousa (amassa) e some."""
    if anim is None or anim >= 1 or alvo is None:
        return
    if anim < 0.45:
        u = anim / 0.45
        y = -tamanho * 2.2 * (1 - sair(u))
        gotinha(p, alvo + QPointF(0, y - tamanho * 0.15), tamanho, "feliz", olhar=(0, 0.6))
    else:
        u = (anim - 0.45) / 0.55
        gotinha(p, alvo + QPointF(0, -tamanho * 0.15 - tamanho * 0.9 * u), tamanho * (1 - 0.4 * u),
                "muito_feliz", opac=1 - suave(u))


def pop(anim: Optional[float]) -> float:
    """Escala da peça nova: 0 antes da gotinha pousar, depois salta e assenta."""
    if anim is None or anim >= 1:
        return 1.0
    if anim < 0.4:
        return 0.0
    return sair_back(min(1.0, (anim - 0.4) / 0.45), 2.2)


# ---------------------------------------------------------------- grades
def quadrado_que_cabe(ret: QRectF, colunas: int, linhas: int, margem: float = 0.0):
    """Maior grade de casas quadradas que cabe em ret, centralizada: (QRectF, lado da casa)."""
    casa = min((ret.width() - 2 * margem) / colunas, (ret.height() - 2 * margem) / linhas)
    g = QRectF(0, 0, casa * colunas, casa * linhas)
    g.moveCenter(ret.center())
    return g, casa


def casa_em(grade: QRectF, casa: float, x: float, y: float, colunas: int, linhas: int):
    """(coluna, linha) do ponto, ou None se fora da grade."""
    if not grade.contains(QPointF(x, y)):
        return None
    c = int((x - grade.left()) // casa)
    l = int((y - grade.top()) // casa)
    if 0 <= c < colunas and 0 <= l < linhas:
        return c, l
    return None


# ---------------------------------------------------------------- festa
def estrelinhas(p: QPainter, ret: QRectF, n: int = 18, semente: int = 7):
    """Confete parado (sem animação): pontinhos coloridos bem discretos."""
    rng = random.Random(semente)
    cores = ["humano", "atlas", "amarelo", "lilas", "ceu", "pessego"]
    p.save()
    p.setPen(Qt.NoPen)
    for _ in range(n):
        p.setBrush(cor(rng.choice(cores), 70))
        x = ret.left() + rng.random() * ret.width()
        y = ret.top() + rng.random() * ret.height()
        r = 2 + rng.random() * 3
        p.drawEllipse(QPointF(x, y), r, r)
    p.restore()


def novo_confete(ret: QRectF, n: int = 90, semente: Optional[int] = None) -> list:
    """Partículas para a vitória: [x, y, vx, vy, giro, vgiro, cor, tamanho, forma]."""
    rng = random.Random(semente)
    cores = ["humano", "atlas", "amarelo", "lilas", "ceu", "pessego"]
    out = []
    for _ in range(n):
        x = ret.left() + ret.width() * (0.2 + 0.6 * rng.random())
        out.append([x, ret.top() + ret.height() * 0.42, (rng.random() - 0.5) * 900,
                    -500 - rng.random() * 650, rng.random() * 360, (rng.random() - 0.5) * 720,
                    rng.choice(cores), 5 + rng.random() * 6, rng.random() < 0.6])
    return out


def confete(p: QPainter, parts: list, t: float, duracao: float = 2.4):
    """Confete leve: sobe, cai com gravidade e arrasto, e some no fim."""
    if t >= duracao:
        return
    a = 1.0 - suave(max(0.0, (t - duracao * 0.6) / (duracao * 0.4)))
    p.save()
    p.setPen(Qt.NoPen)
    k = 1.6       # arrasto do ar
    e = (1 - math.exp(-k * t)) / k
    for x0, y0, vx, vy, g0, vg, c, tam, fita in parts:
        x = x0 + vx * e
        y = y0 + vy * e + 0.5 * 980 * t * t * 0.55
        ang = g0 + vg * t
        p.save()
        p.translate(x, y)
        p.rotate(ang)
        p.setBrush(cor(c, int(230 * a)))
        if fita:
            p.scale(1.0, abs(math.cos(math.radians(ang * 2))) * 0.8 + 0.2)
            p.drawRoundedRect(QRectF(-tam, -tam * 0.4, tam * 2, tam * 0.8), 2, 2)
        else:
            p.drawEllipse(QPointF(0, 0), tam * 0.55, tam * 0.55)
        p.restore()
    p.restore()


FRASES_FIM = {"humano": ("Você ganhou!", "humano"), "atlas": ("Ganhei!", "atlas"),
              "empate": ("Empate!", "amarelo"), "juntos": ("Conseguimos!", "lilas")}


def faixa_fim(p: QPainter, ret: QRectF, vencedor: str):
    """Antes os jogos pintavam a faixa do fim; agora quem pinta é a janela (banner_fim, com
    entrada animada e confete). Fica aqui para os jogos não quebrarem."""
    return


def banner_fim(p: QPainter, ret: QRectF, vencedor: str, u: float = 1.0, saida: float = 0.0):
    """Faixa de fim de jogo: entra com mola (u 0..1) e depois sai (saida 0..1) para deixar o
    tabuleiro final à mostra (o resultado continua na pílula do painel)."""
    if vencedor not in FRASES_FIM or saida >= 1:
        return
    s, c = FRASES_FIM[vencedor]
    e = sair(u) * (1 - suave(saida))
    p.save()
    p.setPen(Qt.NoPen)
    vinheta = QRadialGradient(ret.center(), max(ret.width(), ret.height()) * 0.55)
    vinheta.setColorAt(0, QColor(8, 8, 10, int(150 * e)))
    vinheta.setColorAt(1, QColor(8, 8, 10, 0))
    p.setBrush(vinheta)
    p.drawRect(ret)
    f = QRectF(0, 0, min(ret.width() * 0.8, 520), 150)
    f.moveCenter(ret.center() + QPointF(0, 26 * (1 - sair(u)) - 20 * suave(saida)))
    k = sair_back(u, 1.9)
    p.translate(f.center())
    p.scale(0.85 + 0.15 * k, 0.85 + 0.15 * k)
    p.translate(-f.center())
    p.setOpacity(e)
    superficie(p, f, "card", 34, elevacao=1.0, borda=cor(c, 120))
    texto(p, QRectF(f.left(), f.top() + 22, f.width(), 66), s, 52, c, display=True)
    texto(p, QRectF(f.left(), f.top() + 92, f.width(), 30), "Revanche? É só clicar ali do lado.",
          17, "texto2", peso=500)
    p.restore()


def angulo(a: QPointF, b: QPointF) -> float:
    return math.degrees(math.atan2(b.y() - a.y(), b.x() - a.x()))


# ---------------------------------------------------------------- glifos da interface
def glifo(p: QPainter, nome: str, centro: QPointF, tam: float, c="texto", espessura: float = 0.0):
    """Ícones pequenos de traço (sem emoji): voltar, fechar, mic, repetir, grade."""
    p.save()
    w = espessura or max(1.8, tam * 0.13)
    p.setPen(QPen(cor(c), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    x, y, h = centro.x(), centro.y(), tam / 2
    if nome == "voltar":
        path = QPainterPath(QPointF(x + h * 0.35, y - h * 0.75))
        path.lineTo(x - h * 0.4, y)
        path.lineTo(x + h * 0.35, y + h * 0.75)
        p.drawPath(path)
    elif nome == "fechar":
        p.drawLine(QPointF(x - h * 0.6, y - h * 0.6), QPointF(x + h * 0.6, y + h * 0.6))
        p.drawLine(QPointF(x - h * 0.6, y + h * 0.6), QPointF(x + h * 0.6, y - h * 0.6))
    elif nome == "mic":
        p.drawRoundedRect(QRectF(x - h * 0.32, y - h * 0.9, h * 0.64, h * 1.15), h * 0.32, h * 0.32)
        arco = QPainterPath(QPointF(x - h * 0.62, y - h * 0.05))
        arco.cubicTo(x - h * 0.62, y + h * 0.75, x + h * 0.62, y + h * 0.75, x + h * 0.62, y - h * 0.05)
        p.drawPath(arco)
        p.drawLine(QPointF(x, y + h * 0.55), QPointF(x, y + h * 0.9))
    elif nome == "repetir":
        p.drawArc(QRectF(x - h * 0.7, y - h * 0.7, h * 1.4, h * 1.4), 40 * 16, 290 * 16)
        a = math.radians(40)
        px_, py_ = x + h * 0.7 * math.cos(a), y - h * 0.7 * math.sin(a)
        p.drawLine(QPointF(px_, py_), QPointF(px_ - h * 0.05, py_ - h * 0.45))
        p.drawLine(QPointF(px_, py_), QPointF(px_ - h * 0.45, py_ + h * 0.05))
    elif nome == "grade":
        p.setPen(Qt.NoPen)
        p.setBrush(cor(c))
        for i in range(2):
            for j in range(2):
                p.drawRoundedRect(QRectF(x - h * 0.8 + i * h * 0.9, y - h * 0.8 + j * h * 0.9,
                                         h * 0.7, h * 0.7), h * 0.18, h * 0.18)
    p.restore()
