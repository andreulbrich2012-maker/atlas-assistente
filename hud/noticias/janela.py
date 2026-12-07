"""A janela das notícias: o líquido que sai do bonequinho e vira os cartões.

Uma janela transparente, sem borda, do tamanho exato da área que o líquido ocupa (do rosto
da ilha até a fileira de cartões). É um Qt.Popup: no X11/XWayland ele não passa pelo
gerenciador de janelas (o GNOME não muda o lugar dela) e recebe o clique em qualquer lugar da
tela, então "clicar fora" funciona sem cobrir a tela inteira.

O corpo do bonequinho continua sendo desenhado pela ilha: aqui entra só o líquido que sai dele.
A forma do corpo é lida da ilha a cada quadro (as mesmas ondas), o que deixa o pescoço colado
nele. Sem ilha (escondida pela tela cheia), a janela desenha um bonequinho próprio.

CPU: o QTimer de quadros (60 fps) só roda enquanto o líquido se mexe (sair, destaque, voltar).
Parado, o líquido fica numa imagem pronta e nada roda.

Sinais: formada (os cartões ficaram prontos), clicou(i), fora (clique fora ou Esc) e
sumiu (o líquido voltou para o bonequinho e a janela fechou).
"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QLinearGradient,
                           QPainter, QPainterPath)
from PySide6.QtWidgets import QWidget

from hud.ilha import rosto
from hud.noticias import liquido as L
from hud.noticias.busca import idade_texto

log = logging.getLogger("atlas.noticias")

LARGURA, ALTURA, VAO = 300.0, 286.0, 24.0     # cartão e espaço entre eles (escala 1)
MARGEM = 10.0                                 # o leite em volta da foto
DISTANCIA = 46.0                              # da ilha até a fileira
FOLGA = 44.0                                  # em volta da fileira (sombra e destaque)
QUADRO_MS = 16
DESTAQUE_S = 0.28
AREA_LEVE = 420_000                           # px²: acima disso o campo vai em 1/3

TINTA = QColor(18, 18, 24)
CINZA = QColor(112, 118, 132)
LOCAL = QColor(0, 118, 104)                   # a cidade da pessoa, num verde-mar discreto


def _fonte(px: float, peso=QFont.Normal) -> QFont:
    f = QFont("Inter")
    f.setPixelSize(max(6, round(px)))
    f.setWeight(peso)
    return f


def montar(face: QRectF, ilha: QRectF, tela: QRect, n: int):
    """Onde fica cada coisa (coordenadas globais): (janela, cartões, sentido, escala).
    face: o rosto do bonequinho; ilha: a caixa preta dela; tela: o monitor."""
    escala = min(1.0, (tela.width() - 80) / (n * LARGURA + (n - 1) * VAO))
    w, h, vao = LARGURA * escala, ALTURA * escala, VAO * escala
    total = n * w + (n - 1) * vao
    sentido = 1 if ilha.center().y() < tela.center().y() else -1
    # os cartões ficam no MEIO do monitor (centralizados); o líquido vem da ilha
    x0 = tela.center().x() - total / 2
    y0 = tela.center().y() - h / 2
    if sentido > 0:                 # ilha em cima: os cartões não podem subir nela
        y0 = max(y0, ilha.bottom() + DISTANCIA)
    else:                           # ilha embaixo
        y0 = min(y0, ilha.top() - DISTANCIA - h)
    cartoes = [QRectF(x0 + i * (w + vao), y0, w, h) for i in range(n)]
    area = face.adjusted(-14, -14, 14, 14)
    for c in cartoes:
        area = area.united(c.adjusted(-FOLGA, -FOLGA, FOLGA, FOLGA))
    area = area.intersected(QRectF(tela))
    return area.toAlignedRect(), cartoes, sentido, escala


class JanelaNoticias(QWidget):
    formada = Signal()
    clicou = Signal(int)
    fora = Signal()
    sumiu = Signal()

    def __init__(self, noticias: list, ilha=None, tela=None, popup: bool = True):
        flags = Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
        flags |= Qt.Popup if popup else (Qt.Tool | Qt.WindowStaysOnTopHint)
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setWindowTitle("Atlas — notícias")
        self.noticias = list(noticias)
        self.ilha = ilha if (ilha is not None and ilha.isVisible()) else None
        n = len(self.noticias)

        if self.ilha is not None:
            g = QRectF(self.ilha.geometry())
            face = self.ilha._area_rosto().translated(g.topLeft())
            tela = tela or self.ilha.screen().geometry()
            caixa_ilha = g
        else:                                  # sem ilha: um bonequinho próprio no topo
            tela = tela or QGuiApplication.primaryScreen().geometry()
            face = QRectF(0, 0, 116, 104)
            face.moveCenter(QPointF(tela.center().x(), tela.top() + 24 + 52))
            caixa_ilha = face
        janela, cartoes, sentido, self.escala = montar(face, caixa_ilha, tela, n)
        self.setGeometry(janela)
        self.origem = QPointF(janela.topLeft())
        self.face = face.translated(-self.origem)
        cartoes = [c.translated(-self.origem) for c in cartoes]
        if self.ilha is not None:
            corpo = L.corpo_da_ilha(face, self.ilha.modelo.quadro(), self.origem)
        else:
            self.q_proprio = rosto.parametros("feliz")
            corpo = L.corpo_da_ilha(self.face, self.q_proprio)
            corpo.proprio = True
        self.cena = L.Cena(corpo, cartoes, sentido, raio=18.0 * self.escala)
        self.campo = L.Campo(janela.width(), janela.height())
        # cartões grandes (o fio fino já arrebentou): 1/3 da resolução basta e sobra CPU
        self.campo_leve = L.Campo(janela.width(), janela.height(), 3)

        self.fase = "sair"
        self.t0 = 0.0
        self.t_fixo = None                    # testes/imagens: congela o relógio
        self.destaque = [0.0] * n
        self.alvo = None                      # cartão destacado (o que está sendo lido)
        self._destaque_de = list(self.destaque)
        self._destaque_t0 = 0.0
        self._voltar_pendente = False
        self._impulsos_feitos = set()
        self._cache = None
        self._fotos = [self._carregar_foto(x) for x in self.noticias]
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(QUADRO_MS)
        self._timer.timeout.connect(self._tique)

    # ------------------------------------------------------------------ comandos
    def mostrar(self):
        self.t0 = time.monotonic()
        self.show()
        self._timer.start()

    def destacar(self, i):
        """Destaca o cartão i (None = nenhum): ele sobe um pouco e os outros ficam claros."""
        if i == self.alvo:
            return
        self.alvo = i
        self._destaque_de = list(self.destaque)
        self._destaque_t0 = time.monotonic()
        self._cache = None
        if self.fase == "parado" and not self._timer.isActive():
            self._timer.start()

    def recolher(self):
        """O líquido volta para o bonequinho (se ainda está saindo, volta logo depois)."""
        if self.fase == "voltar":
            return
        if self.fase == "sair":
            self._voltar_pendente = True
            return
        self.fase = "voltar"
        self.t0 = time.monotonic()
        self._impulsos_feitos = set()
        self._cache = None
        self._timer.start()

    def tempo(self) -> float:
        return self.t_fixo if self.t_fixo is not None else time.monotonic() - self.t0

    # ------------------------------------------------------------------ relógio
    def _destaques_agora(self) -> bool:
        """Atualiza o destaque de cada cartão; True enquanto algum ainda se mexe."""
        p = min(1.0, (time.monotonic() - self._destaque_t0) / DESTAQUE_S)
        e = L.com_sobra(p, 1.2)
        for i in range(len(self.destaque)):
            alvo = 1.0 if i == self.alvo else 0.0
            self.destaque[i] = self._destaque_de[i] + (alvo - self._destaque_de[i]) * e
        return p < 1.0

    def _tique(self):
        t = self.tempo()
        impulsos = L.IMPULSO_SAIR if self.fase == "sair" else L.IMPULSO_VOLTAR \
            if self.fase == "voltar" else ()
        for k, quando in enumerate(impulsos):
            if t >= quando and (self.fase, k) not in self._impulsos_feitos:
                self._impulsos_feitos.add((self.fase, k))
                if self.ilha is not None:
                    self.ilha.modelo.impulso(0.9 if self.fase == "voltar" else 0.7)
        if self.fase == "sair" and t >= L.DURACAO_SAIR:
            self.fase = "parado"
            self._cache = None
            self.formada.emit()
            if self._voltar_pendente:
                self.recolher()
                return
        elif self.fase == "voltar" and t >= L.DURACAO_VOLTAR:
            self.fase = "fechada"
            self._timer.stop()
            self.hide()
            self.sumiu.emit()
            return
        if self.fase == "parado" and not self._destaques_agora():
            self._timer.stop()
        self.update()

    # ------------------------------------------------------------------ desenho
    def _corpo_vivo(self):
        if self.ilha is not None:
            try:
                g = QRectF(self.ilha.geometry())
                face = self.ilha._area_rosto().translated(g.topLeft())
                c = L.corpo_da_ilha(face, self.ilha.modelo.quadro(), self.origem)
                self.cena.corpo = c
            except RuntimeError:              # a ilha foi destruída
                self.ilha = None

    def quadro(self) -> L.Quadro:
        apagado = [0.55 if self.alvo is not None and i != self.alvo else 0.0
                   for i in range(len(self.noticias))]
        return L.formas(self.cena, self.fase, self.tempo(), self.destaque, apagado)

    def pintar(self, p: QPainter):
        """Um quadro inteiro (o paintEvent e as imagens de teste usam)."""
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        if self.fase != "parado":
            self._corpo_vivo()
        qd = self.quadro()
        if self.fase == "parado":
            if self._cache is None:
                img = QImage(self.width(), self.height(), QImage.Format_ARGB32_Premultiplied)
                img.fill(0)
                pc = QPainter(img)
                self._campo(qd).desenhar(pc, self.cena, qd)
                pc.end()
                if not self._timer.isActive():
                    self._cache = img
                p.drawImage(0, 0, img)
            else:
                p.drawImage(0, 0, self._cache)
        else:
            self._campo(qd).desenhar(p, self.cena, qd)
        if self.cena.corpo.proprio and qd.escala_corpo > 0.02:
            self._desenhar_rosto(p, qd.escala_corpo)
        for i, (r, revela, apagado) in enumerate(qd.cartoes):
            if revela > 0.01:
                self._desenhar_cartao(p, i, r, revela, apagado)

    def _campo(self, qd):
        """Meia resolução enquanto existe fio fino; cartões grandes sozinhos: 1/3 (mais leve)."""
        fio = self.fase == "sair" and self.tempo() < L.SOLTA[1] + 0.1
        return self.campo_leve if not fio and L.area(qd) > AREA_LEVE else self.campo

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        self.pintar(p)
        p.end()

    def _desenhar_rosto(self, p: QPainter, escala: float):
        r = QRectF(self.face)
        c = QPointF(self.cena.corpo.cx, self.cena.corpo.cy)
        p.save()
        p.translate(c)
        p.scale(escala, escala)
        p.translate(-c)
        rosto.desenhar(p, r, self.q_proprio, corpo=False)
        p.restore()

    def _carregar_foto(self, n) -> QImage | None:
        if not getattr(n, "imagem", ""):
            return None
        img = QImage(n.imagem)
        return None if img.isNull() else img

    def _ret_foto(self, r: QRectF) -> QRectF:
        m = MARGEM * self.escala
        w = r.width() - 2 * m
        return QRectF(r.x() + m, r.y() + m, w, w * 0.5625)

    def _desenhar_cartao(self, p: QPainter, i: int, r: QRectF, revela: float, apagado: float):
        n = self.noticias[i]
        s = self.escala
        p.save()
        forma = QPainterPath()
        forma.addRoundedRect(r, self.cena.raio, self.cena.raio)
        p.setClipPath(forma)
        # ---- foto: aparece de dentro do leite (fica nítida e "assenta" do 3% maior)
        foto = self._ret_foto(r)
        caminho = QPainterPath()
        caminho.addRoundedRect(foto, 12 * s, 12 * s)
        p.save()
        p.setClipPath(caminho, Qt.IntersectClip)
        p.setOpacity(revela)
        img = self._fotos[i]
        if img is not None:
            cresce = 1 + 0.03 * (1 - revela)
            alvo = QRectF(foto)
            alvo.setSize(foto.size() * cresce)
            alvo.moveCenter(foto.center())
            esc = max(alvo.width() / img.width(), alvo.height() / img.height())
            fonte = QRectF(0, 0, alvo.width() / esc, alvo.height() / esc)
            fonte.moveCenter(QPointF(img.width() / 2, img.height() / 2))
            p.drawImage(alvo, img, fonte)
        else:
            g = QLinearGradient(foto.topLeft(), foto.bottomRight())
            g.setColorAt(0, QColor(232, 236, 244))
            g.setColorAt(1, QColor(216, 223, 236))
            p.fillRect(foto, g)
            p.setPen(QColor(150, 160, 182))
            p.setFont(_fonte(34 * s, QFont.Bold))
            p.drawText(foto.adjusted(16 * s, 0, -16 * s, 0), Qt.AlignCenter | Qt.TextWordWrap,
                       n.fonte or "Notícia")
        p.restore()
        # ---- manchete e rodapé
        p.setOpacity(revela)
        sobe = (1 - revela) * 6 * s
        x = r.x() + (MARGEM + 6) * s
        larg = r.width() - 2 * (MARGEM + 6) * s
        y = foto.bottom() + 12 * s + sobe
        f = _fonte(16.5 * s, QFont.DemiBold)
        fm = QFontMetricsF(f)
        p.setFont(f)
        p.setPen(TINTA)
        linhas = _quebrar(n.manchete or n.titulo, fm, larg, 3)
        alt = fm.height() * 1.02
        for k, linha in enumerate(linhas):
            p.drawText(QPointF(x, y + fm.ascent() + k * alt), linha)
        f2 = _fonte(12 * s, QFont.Medium)
        fm2 = QFontMetricsF(f2)
        p.setFont(f2)
        base = r.bottom() - (MARGEM + 6) * s - fm2.descent() + sobe
        cx = x
        if n.tipo == "local":
            from config import ajustes
            cidade = (ajustes.NOTICIAS_LOCAL or "Local").upper()
            f3 = _fonte(11 * s, QFont.Bold)
            f3.setLetterSpacing(QFont.AbsoluteSpacing, 0.8 * s)
            p.setFont(f3)
            p.setPen(LOCAL)
            p.drawText(QPointF(cx, base), cidade)
            cx += QFontMetricsF(f3).horizontalAdvance(cidade) + 8 * s
            p.setFont(f2)
        p.setPen(CINZA)
        rodape = " · ".join(x for x in (n.fonte, idade_texto(n.quando)) if x)
        p.drawText(QPointF(cx, base), fm2.elidedText(rodape, Qt.ElideRight, r.right() - cx - 14 * s))
        # ---- os outros cartões ficam clarinhos enquanto um é lido
        if apagado > 0.01:
            p.setOpacity(1.0)
            p.fillRect(r, QColor(250, 251, 253, int(255 * apagado * 0.75)))
        p.restore()

    # ------------------------------------------------------------------ mouse e teclado
    def cartao_em(self, pos: QPointF):
        if self.fase != "parado":
            return None
        for i, r in enumerate(self.cena.cartoes):
            cx, cy, hx, hy = L._cartao_final(self.cena, i, self.destaque)
            if QRectF(cx - hx, cy - hy, 2 * hx, 2 * hy).contains(pos):
                return i
        return None

    def mousePressEvent(self, ev):
        # sem chamar o QWidget: o Popup fecharia na hora, sem o líquido voltar
        pos = ev.position()
        i = self.cartao_em(pos) if self.rect().contains(pos.toPoint()) else None
        if i is not None:
            self.clicou.emit(i)
        elif self.fase == "sair" and self.rect().contains(pos.toPoint()) and any(
                r.contains(pos) for r in self.cena.cartoes):
            pass                               # ainda se formando: espera
        else:
            self.fora.emit()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Escape, Qt.Key_Home):
            self.fora.emit()

    def closeEvent(self, ev):
        # o Popup pode ser fechado pelo sistema (outra janela pegou o mouse): some limpo
        self._timer.stop()
        if self.fase != "fechada":
            self.fase = "fechada"
            self.sumiu.emit()
        super().closeEvent(ev)


def _quebrar(texto: str, fm: QFontMetricsF, largura: float, linhas: int) -> list:
    palavras, saida, atual = (texto or "").split(), [], ""
    for i, pal in enumerate(palavras):
        teste = f"{atual} {pal}".strip()
        if fm.horizontalAdvance(teste) <= largura or not atual:
            atual = teste
            continue
        saida.append(atual)
        atual = pal
        if len(saida) == linhas - 1:
            atual = " ".join(palavras[i:])
            break
    if atual:
        saida.append(fm.elidedText(atual, Qt.ElideRight, largura) if len(saida) == linhas - 1
                     else atual)
    return saida[:linhas]


__all__ = ["JanelaNoticias", "montar"]
