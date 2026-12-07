"""Uma notícia em tela cheia: o cartão cresce até virar uma página grande.

"Me fala mais da segunda": o cartão 2 cresce do lugar dele até o meio da tela (o fundo
escurece atrás), mostra a foto grande, a manchete e o resumo maior inteiro, e a frase que a
voz está lendo fica escura (as outras ficam cinza). "E a outra?": o conteúdo desliza para o
lado e entra a próxima. No fim, a página encolhe de volta para o bonequinho.

Sem animação contínua: só roda QVariantAnimation enquanto abre, troca ou fecha.

Sinais: fora (Esc ou clique fora da página), passar(+1/-1) (setas), sumiu (encolheu e fechou).
"""
from __future__ import annotations

import re

from PySide6.QtCore import (QEasingCurve, QPointF, QRect, QRectF, Qt, QVariantAnimation,
                            Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QImage,
                           QLinearGradient, QPainter, QPainterPath, QTextDocument)
from PySide6.QtWidgets import QWidget

from hud.noticias.busca import idade_texto

ABRIR_MS, TROCAR_MS, FECHAR_MS = 560, 460, 420
FUNDO = 0.62                       # o quanto o fundo escurece
TINTA = QColor(18, 18, 24)
CINZA = QColor(112, 118, 132)
APAGADA = QColor(150, 156, 170)
LOCAL = QColor(0, 118, 104)


def _fonte(px: float, peso=QFont.Normal) -> QFont:
    f = QFont("Inter")
    f.setPixelSize(max(6, round(px)))
    f.setWeight(peso)
    return f


def frases(texto: str) -> list:
    return [f.strip() for f in re.split(r"(?<=[.!?])\s+", texto or "") if f.strip()]


def _mistura(a: QRectF, b: QRectF, t: float) -> QRectF:
    return QRectF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t,
                  a.width() + (b.width() - a.width()) * t,
                  a.height() + (b.height() - a.height()) * t)


def pagina_em(tela: QRect) -> QRectF:
    """A página grande (coordenadas da janela, que cobre a tela): 16:10, até 1180 px."""
    w = min(1180.0, tela.width() * 0.82)
    h = min(w * 0.62, tela.height() * 0.84)
    r = QRectF(0, 0, w, h)
    r.moveCenter(QPointF(tela.width() / 2, tela.height() / 2))
    return r


class TelaNoticia(QWidget):
    fora = Signal()
    passar = Signal(int)
    sumiu = Signal()

    def __init__(self, noticias: list, tela: QRect = None, animar: bool = True):
        super().__init__(None, Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint | Qt.Tool
                         | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("Atlas — notícia")
        self.setFocusPolicy(Qt.StrongFocus)
        self.noticias = list(noticias)
        self.animar = animar
        tela = tela or QGuiApplication.primaryScreen().geometry()
        self.setGeometry(tela)
        self.pagina = pagina_em(tela)
        self.origem = QRectF(self.pagina)          # de onde a página cresce (global → local)
        self.destino = QRectF(self.pagina)         # para onde encolhe no fim
        self.atual = None                          # índice da notícia na página
        self.anterior = None                       # a que está saindo (durante a troca)
        self.sentido = 1
        self.frase = None                          # a frase que a voz está lendo
        self.abre = 0.0                            # 0 = no cartão, 1 = página inteira
        self.troca = 1.0                           # 0..1 durante a troca de notícia
        self.fechando = False
        self.fila = None                           # (k, total) no "de todas", senão None
        self._fotos = {}
        self._a_abre = self._anim(self._abre_mudou)
        self._a_troca = self._anim(self._troca_mudou)

    # ------------------------------------------------------------------ comandos
    def _anim(self, ao_mudar):
        a = QVariantAnimation(self)
        a.valueChanged.connect(ao_mudar)
        a.finished.connect(lambda a=a: self._acabou(a))
        return a

    def _local(self, r) -> QRectF:
        return QRectF(r).translated(-QPointF(self.geometry().topLeft())) if r is not None \
            else None

    def abrir(self, i: int, de: QRectF = None, para: QRectF = None):
        """Mostra a notícia i crescendo de `de` (retângulo global do cartão)."""
        self.atual, self.anterior, self.frase = i, None, None
        self.origem = self._local(de) or self._centro_pequeno()
        self.destino = self._local(para) or self._centro_pequeno()
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()
        self._rodar(self._a_abre, 0.0, 1.0, ABRIR_MS, QEasingCurve.OutBack, 0.9)

    def ir_para(self, i: int):
        """Troca a notícia da página (desliza para o lado)."""
        if i == self.atual or self.fechando:
            return
        self.sentido = 1 if self.atual is None or i > self.atual else -1
        self.anterior, self.atual, self.frase = self.atual, i, None
        self._rodar(self._a_troca, 0.0, 1.0, TROCAR_MS, QEasingCurve.OutCubic)

    def mostrar_fila(self, k, total):
        """A etiqueta "Todas · k de total" no canto da página (None, None = some)."""
        novo = (k, total) if k and total and total > 1 else None
        if novo != self.fila:
            self.fila = novo
            self.update()

    def destacar_frase(self, frase):
        if frase != self.frase:
            self.frase = frase
            self.update()

    def recolher(self):
        """A página encolhe para o bonequinho e a janela fecha."""
        if self.fechando:
            return
        self.fechando = True
        self._a_troca.stop()
        self.troca, self.anterior = 1.0, None
        self._rodar(self._a_abre, self.abre, 0.0, FECHAR_MS, QEasingCurve.InCubic)

    def _rodar(self, a: QVariantAnimation, de: float, ate: float, ms: int, curva, sobra=None):
        a.stop()
        if not self.animar:
            a.valueChanged.emit(ate)
            self._acabou(a)
            return
        c = QEasingCurve(curva)
        if sobra is not None:
            c.setOvershoot(sobra)
        a.setStartValue(de)
        a.setEndValue(ate)
        a.setDuration(ms)
        a.setEasingCurve(c)
        a.start()

    def _acabou(self, a):
        if a is self._a_troca:
            self.anterior = None
            self.update()
        elif a is self._a_abre and self.fechando:
            self.hide()
            self.sumiu.emit()

    def _abre_mudou(self, v):
        self.abre = float(v)
        self.update()

    def _troca_mudou(self, v):
        self.troca = float(v)
        self.update()

    def _centro_pequeno(self) -> QRectF:
        r = QRectF(0, 0, self.pagina.width() * 0.3, self.pagina.height() * 0.3)
        r.moveCenter(self.pagina.center())
        return r

    # ------------------------------------------------------------------ desenho
    def ret_pagina(self) -> QRectF:
        alvo = self.destino if self.fechando else self.origem
        return _mistura(alvo, self.pagina, self.abre)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        self.pintar(p)
        p.end()

    def pintar(self, p: QPainter):
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        a = max(0.0, min(1.0, self.abre))
        p.fillRect(self.rect(), QColor(6, 7, 10, int(255 * FUNDO * a)))
        if self.atual is None:
            return
        r = self.ret_pagina()
        raio = 18 + 10 * a
        forma = QPainterPath()
        forma.addRoundedRect(r, raio, raio)
        # sombra macia
        for k in range(6):
            s = QPainterPath()
            s.addRoundedRect(r.adjusted(-k * 3, -k * 3 + 8, k * 3, k * 3 + 8), raio + k * 3,
                             raio + k * 3)
            p.fillPath(s, QColor(0, 0, 0, int(14 * a)))
        p.fillPath(forma, QColor(250, 251, 253))
        p.save()
        p.setClipPath(forma)
        # o conteúdo é montado no tamanho final e escala junto com a página (cresce do cartão)
        esc = r.width() / self.pagina.width()
        p.translate(r.topLeft())
        p.scale(esc, r.height() / self.pagina.height())
        cont = QRectF(0, 0, self.pagina.width(), self.pagina.height())
        desliza = cont.width() * 0.18
        if self.anterior is not None and self.troca < 1.0:
            t = self.troca
            p.save()
            p.setOpacity(max(0.0, 1 - t / 0.4))         # a que sai some primeiro
            p.translate(-self.sentido * desliza * t, 0)
            self._conteudo(p, cont, self.anterior)
            p.restore()
            p.save()
            p.setOpacity(max(0.0, min(1.0, (t - 0.3) / 0.7)))   # depois entra a nova
            p.translate(self.sentido * desliza * (1 - t), 0)
            self._conteudo(p, cont, self.atual)
            p.restore()
        else:
            p.setOpacity(min(1.0, 0.25 + a))
            self._conteudo(p, cont, self.atual)
        p.restore()
        self._pontos(p, r, a)
        self._etiqueta_fila(p, r, a)

    def _etiqueta_fila(self, p: QPainter, r: QRectF, a: float):
        """ "Todas · 2 de 3": a página vai passar sozinha para a próxima."""
        if self.fila is None or a < 0.6:
            return
        texto = f"Todas · {self.fila[0]} de {self.fila[1]}"
        esc = r.width() / self.pagina.width()
        f = _fonte(13 * esc, QFont.DemiBold)
        m = QFontMetricsF(f)
        w, h = m.horizontalAdvance(texto) + 26 * esc, 28 * esc
        caixa = QRectF(r.right() - 22 * esc - w, r.top() + 22 * esc, w, h)
        p.save()
        p.setOpacity((a - 0.6) / 0.4)
        p.setPen(Qt.NoPen)
        p.setBrush(TINTA)
        p.drawRoundedRect(caixa, h / 2, h / 2)
        p.setFont(f)
        p.setPen(QColor(250, 251, 253))
        p.drawText(caixa, Qt.AlignCenter, texto)
        p.restore()

    def _foto(self, i):
        if i not in self._fotos:
            n = self.noticias[i]
            img = QImage(n.imagem) if getattr(n, "imagem", "") else QImage()
            self._fotos[i] = None if img.isNull() else img
        return self._fotos[i]

    def ret_foto(self, cont: QRectF) -> QRectF:
        m = 22.0
        w = cont.width() * 0.44
        return QRectF(cont.x() + m, cont.y() + m, w, cont.height() - 2 * m)

    def _conteudo(self, p: QPainter, cont: QRectF, i: int):
        n = self.noticias[i]
        foto = self.ret_foto(cont)
        caminho = QPainterPath()
        caminho.addRoundedRect(foto, 16, 16)
        p.save()
        p.setClipPath(caminho, Qt.IntersectClip)
        img = self._foto(i)
        if img is not None:
            esc = max(foto.width() / img.width(), foto.height() / img.height())
            fonte = QRectF(0, 0, foto.width() / esc, foto.height() / esc)
            fonte.moveCenter(QPointF(img.width() / 2, img.height() / 2))
            p.drawImage(foto, img, fonte)
        else:
            g = QLinearGradient(foto.topLeft(), foto.bottomRight())
            g.setColorAt(0, QColor(232, 236, 244))
            g.setColorAt(1, QColor(214, 221, 236))
            p.fillRect(foto, g)
            p.setPen(QColor(150, 160, 182))
            p.setFont(_fonte(40, QFont.Bold))
            p.drawText(foto.adjusted(20, 0, -20, 0), Qt.AlignCenter | Qt.TextWordWrap,
                       n.fonte or "Notícia")
        p.restore()

        x = foto.right() + 34
        larg = cont.right() - 34 - x
        y = cont.y() + 34
        # etiqueta: cidade (local) e fonte · idade
        f = _fonte(13, QFont.Medium)
        p.setFont(f)
        cx = x
        if getattr(n, "tipo", "") == "local":
            from config import ajustes
            cidade = (ajustes.NOTICIAS_LOCAL or "Local").upper()
            f3 = _fonte(12, QFont.Bold)
            f3.setLetterSpacing(QFont.AbsoluteSpacing, 0.9)
            p.setFont(f3)
            p.setPen(LOCAL)
            p.drawText(QPointF(cx, y + 12), cidade)
            cx += QFontMetricsF(f3).horizontalAdvance(cidade) + 10
            p.setFont(f)
        p.setPen(CINZA)
        p.drawText(QPointF(cx, y + 12), " · ".join(
            t for t in (n.fonte, idade_texto(n.quando)) if t))
        y += 30
        # manchete
        doc = QTextDocument()
        doc.setDefaultFont(_fonte(30, QFont.Bold))
        doc.setTextWidth(larg)
        doc.setDocumentMargin(0)
        doc.setPlainText(n.manchete or n.titulo)
        p.save()
        p.translate(x, y)
        self._desenhar_doc(p, doc, TINTA)
        p.restore()
        y += doc.size().height() + 22
        # o resumo maior: a frase que a voz lê fica escura
        doc2 = QTextDocument()
        doc2.setDefaultFont(_fonte(19))
        doc2.setTextWidth(larg)
        doc2.setDocumentMargin(0)
        partes = frases(n.longo) or [n.curto or ""]
        lendo = self.frase if i == self.atual else None
        html = []
        for fr in partes:
            viva = lendo is None or fr == lendo or (lendo and (fr in lendo or lendo in fr))
            cor = TINTA if viva else APAGADA
            html.append(f'<span style="color:{cor.name()}">{_esc(fr)}</span>')
        doc2.setHtml('<div style="line-height:145%">' + " ".join(html) + "</div>")
        p.save()
        p.translate(x, y)
        p.setClipRect(QRectF(0, 0, larg, cont.bottom() - 60 - y))
        doc2.drawContents(p)
        p.restore()

    @staticmethod
    def _desenhar_doc(p, doc, cor):
        from PySide6.QtGui import QAbstractTextDocumentLayout, QPalette
        ctx = QAbstractTextDocumentLayout.PaintContext()
        ctx.palette.setColor(QPalette.Text, cor)
        doc.documentLayout().draw(p, ctx)

    def _pontos(self, p: QPainter, r: QRectF, a: float):
        """Bolinhas embaixo: qual notícia é esta (a atual vira uma pílula)."""
        n = len(self.noticias)
        if n < 2 or a < 0.6:
            return
        p.save()
        p.setOpacity((a - 0.6) / 0.4)
        p.setPen(Qt.NoPen)
        d, larga, vao = 8.0, 26.0, 8.0
        total = (n - 1) * (d + vao) + larga
        esc = r.width() / self.pagina.width()
        foto = self.ret_foto(QRectF(0, 0, self.pagina.width(), self.pagina.height()))
        meio = (foto.right() + self.pagina.width()) / 2          # embaixo do texto
        x = r.x() + meio * esc - total / 2
        y = r.bottom() - 40 * esc
        for k in range(n):
            w = larga if k == self.atual else d
            p.setBrush(TINTA if k == self.atual else QColor(200, 205, 216))
            p.drawRoundedRect(QRectF(x, y, w, d), d / 2, d / 2)
            x += w + vao
        p.restore()

    # ------------------------------------------------------------------ mouse e teclado
    def mousePressEvent(self, ev):
        if not self.ret_pagina().contains(ev.position()):
            self.fora.emit()

    def keyPressEvent(self, ev):
        k = ev.key()
        if k in (Qt.Key_Escape, Qt.Key_Home):
            self.fora.emit()
        elif k in (Qt.Key_Right, Qt.Key_Space):
            self.passar.emit(1)
        elif k == Qt.Key_Left:
            self.passar.emit(-1)


def _esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


__all__ = ["TelaNoticia", "pagina_em", "frases"]
