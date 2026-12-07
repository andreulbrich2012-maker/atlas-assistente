"""O app do Atlas: o que abre ao pesquisar "Atlas" no GNOME (com.atlas.Atlas.desktop).

Uma janela com uma ABA LATERAL (o bonequinho e o estado no topo dela) e uma página por assunto:
  Início          ligado ou não, o que está fazendo, quanto gasta do PC; Ligar / Desligar /
                  Reiniciar / Acordar, "ligar junto com o PC", "Ei, Atlas" e o orbe
  Cérebro e voz   de onde vem o cérebro, o ouvido e a voz, quem paga cada um, e "Mudar"
                  (abre o configurador só naquela parte)
  Memória         o que ele sabe de você: ver, editar, apagar e ensinar (a mesma da central)
  Plugins         os instalados e o pacote grátis: ligar e desligar (as permissões aparecem
                  antes), "Configurar" (formulário montado do plugin.toml, com login) e os
                  obrigatórios travados ligados; o Atlas segue o preferencias.json sem reiniciar
  Ilha            o que aparece nela, distância do topo, fugir de tela cheia
  Gastos          hoje, mês, média, por categoria e um limite mensal opcional
  Conta           seu nome e idade, o jeito de pensar e o configurador inteiro de novo
  Arquivos        registro (log), pasta de dados e os planos
Trocar de página: o destaque da aba desliza e os cartões da página entram um depois do outro.

O núcleo lê preferencias.json e ilha.json ao ligar; mudando aqui, a janela oferece reiniciar
(os plugins não precisam). Nunca lê nem mostra o .env. Aberta, só roda uma leitura do serviço
a cada 3 s; fechada, nada.

Abrir: ./atlas.sh ajustes   (ou pelo ícone do Atlas no GNOME)
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QProcess, QRectF, QSize, Qt, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen,
                           QPixmap)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog, QDoubleSpinBox, QFrame,
                               QGridLayout, QHBoxLayout, QKeySequenceEdit, QLabel, QPushButton, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from config import ajustes as config_ajustes, preferencias
from gastos import contador as gastos
from hud.ajustes import icone, servico
from hud.configurador.pecas import Botao, Chip, aparecer, campo as campo_texto
from hud.ilha import dados
from hud.ilha.central import ESTILO, _cartao, _rolagem, _corpo, _rotulo
from hud.ilha.rosto import Rosto

LARGURA, ALTURA = 1000, 680
LARGURA_LATERAL = 232
INTERVALO_MS = 3000
CLAUDE_CODE_MS = 60_000      # de quanto em quanto soma o custo das sessões do Claude Code

# cara do bonequinho para cada estado
CARAS = {"dormindo": "dormindo", "ouvindo": "ouvindo", "pensando": "pensando",
         "falando": "falando", "inactive": "triste", "failed": "confuso",
         "activating": "surpreso", "deactivating": "cansado", "reloading": "surpreso"}

PAGINAS = (("inicio", "Início"), ("partes", "Cérebro e voz"), ("memoria", "Memória"),
           ("plugins", "Plugins"), ("ilha", "Ilha"), ("gastos", "Gastos"), ("conta", "Conta"),
           ("arquivos", "Arquivos"))

ESTILO_JANELA = ESTILO + """
QWidget#janela { background: #0b0b0c; }
QDialog#janela_plugin { background: #0b0b0c; }
QWidget#lateral { background: #101012; border-right: 1px solid #1c1c20; }
QLabel#nome { font-size: 22px; font-weight: 700; }
QLabel#estado { font-size: 13px; color: #c8c8ce; }
QLabel#pagina { font-size: 26px; font-weight: 800; }
QLabel#subpagina { color: #8d8d94; font-size: 13px; }
QPushButton:disabled { color: #55555c; }
QLabel#aviso { color: #ffd27a; font-size: 12px; }
QLabel#gasto { font-size: 18px; font-weight: 600; }
QLabel#limite_alto { color: #ffb040; font-size: 12px; }
QLabel#limite_passou { color: #ff7a7a; font-size: 12px; font-weight: 600; }
QLabel#permissao { color: #ffce78; font-size: 12px; }
QLabel#etiqueta { color: #0b0b0c; background: #e9e9ec; border-radius: 8px; padding: 1px 8px;
                  font-size: 11px; font-weight: 700; }
QLabel#etiqueta_cinza { color: #c8c8ce; background: #26262c; border-radius: 8px;
                        padding: 1px 8px; font-size: 11px; font-weight: 600; }
QLabel#vivo { color: #6ee2a0; font-size: 12px; font-weight: 600; }
QLabel#esperando { color: #ffd27a; font-size: 12px; }
QLabel#exemplo { color: #b9bcc8; font-size: 12px; font-style: italic; }
QFrame#faixa { background: #1a1813; border: 1px solid #3a3322; border-radius: 12px; }
"""

SUBTITULOS = {
    "inicio": "Ligar, desligar e como ele acorda.",
    "partes": "Quem pensa, quem ouve você e quem fala.",
    "memoria": "O que o Atlas sabe de você. Edite ou apague o que quiser.",
    "plugins": "Coisas a mais para o Atlas. Ligue só o que quiser usar.",
    "ilha": "A ilha do canto da tela.",
    "gastos": "Quanto o Atlas gasta em dinheiro.",
    "conta": "Quem é você para o Atlas e como ele pensa.",
    "arquivos": "Registro, pasta de dados e planos.",
}


def icone_app() -> QIcon:
    """O ícone instalado no tema; se não tiver, desenha na hora."""
    tema = QIcon.fromTheme("atlas")
    if not tema.isNull():
        return tema
    svg = icone.SVG
    if svg.exists():
        return QIcon(str(svg))
    pix = QPixmap(128, 128)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    icone.pintar(p, 128)
    p.end()
    return QIcon(pix)


class Bolinha(QWidget):
    """Bolinha colorida do estado (verde ligado, cinza desligado, vermelha caiu)."""

    def __init__(self):
        super().__init__()
        self.cor = QColor(120, 120, 128)
        self.setFixedSize(10, 10)

    def definir(self, cor: QColor):
        self.cor = cor
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPainterPath()
        c.addEllipse(0, 0, 10, 10)
        p.fillPath(c, self.cor)
        p.end()


class Interruptor(QCheckBox):
    """Liga/desliga em pílula: a bolinha desliza com mola e o fundo acende."""

    def __init__(self, texto: str = ""):
        super().__init__(texto)
        self._v = 0.0
        self._a = QVariantAnimation(self)
        self._a.setDuration(320)
        self._a.setEasingCurve(QEasingCurve.OutBack)
        self._a.valueChanged.connect(self._mudou)
        self.toggled.connect(self._animar)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("QCheckBox::indicator { width: 0; height: 0; }")
        self.setMinimumHeight(26)

    def setChecked(self, sim: bool):           # noqa: N802 (Qt)
        super().setChecked(sim)
        if not self._a.state():
            self._v = 1.0 if sim else 0.0
            self.update()

    def _animar(self, sim):
        self._a.stop()
        self._a.setStartValue(self._v)
        self._a.setEndValue(1.0 if sim else 0.0)
        self._a.start()

    def _mudou(self, v):
        self._v = float(v)
        self.update()

    def sizeHint(self):                        # noqa: N802
        fm = self.fontMetrics()
        return QSize(46 + 12 + fm.horizontalAdvance(self.text()), max(26, fm.height() + 6))

    def hitButton(self, pos):                  # noqa: N802 — clicar no texto também vale
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = 22.0
        y = (self.height() - h) / 2
        trilho = QRectF(0, y, 40, h)
        v = max(0.0, min(1.0, self._v))
        fundo = QColor(45 + int((233 - 45) * v), 45 + int((233 - 45) * v), 51 + int((236 - 51) * v))
        if not self.isEnabled():
            fundo.setAlpha(90)
        caminho = QPainterPath()
        caminho.addRoundedRect(trilho, h / 2, h / 2)
        p.fillPath(caminho, fundo)
        d = h - 6
        x = 3 + (40 - 6 - d) * self._v
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(11, 11, 12) if v > 0.5 else QColor(236, 236, 238))
        p.drawEllipse(QRectF(x, y + 3, d, d))
        if self.text():
            p.setPen(QColor(236, 236, 238) if self.isEnabled() else QColor(92, 92, 99))
            r = self.rect().adjusted(52, 0, 0, 0)
            p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, self.text())
        p.end()


def _icone_aba(p: QPainter, chave: str, r: QRectF, cor: QColor):
    """Ícones de linha da aba lateral (18 px)."""
    p.save()
    p.translate(r.topLeft())
    p.scale(r.width() / 18, r.height() / 18)
    p.setPen(QPen(cor, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    c = QPainterPath()
    if chave == "inicio":
        c.moveTo(2.5, 8.5); c.lineTo(9, 2.5); c.lineTo(15.5, 8.5)
        c.moveTo(4.5, 7.5); c.lineTo(4.5, 15.5); c.lineTo(13.5, 15.5); c.lineTo(13.5, 7.5)
    elif chave == "partes":
        c.addEllipse(QRectF(3, 3, 12, 12))
        c.moveTo(6, 9); c.lineTo(7.5, 7); c.lineTo(9, 11); c.lineTo(10.5, 7); c.lineTo(12, 9)
    elif chave == "memoria":
        c.addRoundedRect(QRectF(3.5, 2.5, 11, 13), 2, 2)
        c.moveTo(6.5, 6.5); c.lineTo(11.5, 6.5); c.moveTo(6.5, 9.5); c.lineTo(11.5, 9.5)
    elif chave == "plugins":
        c.addRoundedRect(QRectF(2.5, 5.5, 10, 10), 2, 2)
        c.addEllipse(QRectF(5.5, 1.5, 4, 4))
        c.addEllipse(QRectF(12.5, 8.5, 4, 4))
    elif chave == "ilha":
        c.addRoundedRect(QRectF(2, 6, 14, 6), 3, 3)
    elif chave == "gastos":
        c.addEllipse(QRectF(2.5, 2.5, 13, 13))
        c.moveTo(11, 6.5); c.lineTo(7.8, 6.5); c.quadTo(6.3, 6.5, 6.3, 7.9); c.quadTo(6.3, 9, 9, 9)
        c.quadTo(11.7, 9, 11.7, 10.2); c.quadTo(11.7, 11.5, 10.2, 11.5); c.lineTo(7, 11.5)
        c.moveTo(9, 5); c.lineTo(9, 13)
    elif chave == "conta":
        c.addEllipse(QRectF(6, 2.5, 6, 6))
        c.moveTo(3, 15.5); c.quadTo(3, 10.5, 9, 10.5); c.quadTo(15, 10.5, 15, 15.5)
    else:                                      # arquivos
        c.moveTo(2.5, 5); c.lineTo(7, 5); c.lineTo(8.5, 6.5); c.lineTo(15.5, 6.5)
        c.lineTo(15.5, 14.5); c.lineTo(2.5, 14.5); c.closeSubpath()
    p.drawPath(c)
    p.restore()


class Lateral(QWidget):
    """Os itens da aba lateral. O destaque (pílula clara) desliza até o item escolhido."""
    escolheu = Signal(int)
    ALTURA_ITEM = 40

    def __init__(self, itens):
        super().__init__()
        self.itens = list(itens)
        self.atual = 0
        self._y = 0.0
        self._sobre = -1
        self.selos: dict = {}                # chave da aba -> número na bolinha vermelha
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedHeight(len(self.itens) * self.ALTURA_ITEM)
        self._a = QVariantAnimation(self)
        self._a.setDuration(380)
        self._a.setEasingCurve(QEasingCurve.OutBack)
        self._a.valueChanged.connect(self._mudou)

    def _mudou(self, v):
        self._y = float(v)
        self.update()

    def escolher(self, i: int, animar: bool = True):
        i = max(0, min(len(self.itens) - 1, i))
        if i == self.atual and self._y == i * self.ALTURA_ITEM:
            return
        self.atual = i
        self._a.stop()
        if animar:
            self._a.setStartValue(self._y)
            self._a.setEndValue(float(i * self.ALTURA_ITEM))
            self._a.start()
        else:
            self._y = float(i * self.ALTURA_ITEM)
            self.update()
        self.escolheu.emit(i)

    def item_em(self, y: float) -> int:
        i = int(y // self.ALTURA_ITEM)
        return i if 0 <= i < len(self.itens) else -1

    def mouseMoveEvent(self, ev):
        i = self.item_em(ev.position().y())
        if i != self._sobre:
            self._sobre = i
            self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, _ev):
        self._sobre = -1
        self.update()

    def mousePressEvent(self, ev):
        i = self.item_em(ev.position().y())
        if i >= 0:
            self.escolher(i)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Down:
            self.escolher(self.atual + 1)
        elif ev.key() == Qt.Key_Up:
            self.escolher(self.atual - 1)
        else:
            super().keyPressEvent(ev)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.ALTURA_ITEM
        if 0 <= self._sobre != self.atual:
            c = QPainterPath()
            c.addRoundedRect(QRectF(8, self._sobre * h + 3, w - 16, h - 6), 11, 11)
            p.fillPath(c, QColor(255, 255, 255, 14))
        c = QPainterPath()
        c.addRoundedRect(QRectF(8, self._y + 3, w - 16, h - 6), 11, 11)
        p.fillPath(c, QColor(242, 242, 242))
        f = QFont(self.font())
        f.setPixelSize(14)
        for i, (chave, texto) in enumerate(self.itens):
            # a cor acompanha o destaque enquanto ele desliza
            perto = max(0.0, 1 - abs(self._y - i * h) / h)
            tom = int(200 - (200 - 11) * perto)
            cor = QColor(tom, tom, tom + (6 if tom > 100 else 1))
            _icone_aba(p, chave, QRectF(24, i * h + (h - 18) / 2, 18, 18), cor)
            f.setWeight(QFont.DemiBold if i == self.atual else QFont.Medium)
            p.setFont(f)
            p.setPen(cor)
            p.drawText(QRectF(54, i * h, w - 60, h), Qt.AlignVCenter | Qt.AlignLeft, texto)
            n = self.selos.get(chave, 0)
            if n:
                d = 18
                bola = QRectF(w - 22 - d, i * h + (h - d) / 2, d, d)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(235, 72, 72))
                p.drawEllipse(bola)
                fs = QFont(f)
                fs.setPixelSize(11)
                fs.setWeight(QFont.Bold)
                p.setFont(fs)
                p.setPen(QColor(255, 255, 255))
                p.drawText(bola, Qt.AlignCenter, str(n) if n < 10 else "9+")
        p.end()

    def definir_selo(self, chave: str, n: int):
        if self.selos.get(chave, 0) != n:
            self.selos[chave] = n
            self.update()


class JanelaAjustes(QWidget):
    def __init__(self, ler_estado=servico.ler_estado, rodar=None, pagina: str = "inicio"):
        super().__init__()
        self.setObjectName("janela")
        self.setWindowTitle("Atlas")
        self.setWindowIcon(icone_app())
        self.setStyleSheet(ESTILO_JANELA)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.resize(LARGURA, ALTURA)
        self.setMinimumSize(860, 560)
        self.ler_estado = ler_estado
        self.rodar = rodar or self._rodar_systemctl
        self.estado: dict = {}
        self.cfg = dados.ler_config()
        self.prefs = preferencias.ler()
        self._processos = []

        tudo = QHBoxLayout(self)
        tudo.setContentsMargins(0, 0, 0, 0)
        tudo.setSpacing(0)
        tudo.addWidget(self._montar_lateral())

        direita = QVBoxLayout()
        direita.setContentsMargins(34, 26, 24, 18)
        direita.setSpacing(4)
        self.titulo_pagina = _rotulo("", "pagina")
        self.sub_pagina = _rotulo("", "subpagina")
        direita.addWidget(self.titulo_pagina)
        direita.addWidget(self.sub_pagina)
        direita.addSpacing(14)
        self.pilha = QStackedWidget()
        self.paginas = {}
        self.cartoes_da_pagina = {}
        for chave, _texto in PAGINAS:
            pagina = getattr(self, f"_pagina_{chave}")()
            self.paginas[chave] = pagina
            self.pilha.addWidget(pagina)
        direita.addWidget(self.pilha, 1)

        # ---- aviso de reiniciar (aparece depois de mudar algo; vale em qualquer página)
        self.aviso = QFrame()
        self.aviso.setObjectName("faixa")
        h = QHBoxLayout(self.aviso)
        h.setContentsMargins(14, 8, 8, 8)
        h.addWidget(_rotulo("Salvo. Vale quando o Atlas reiniciar.", "aviso"), 1)
        agora = QPushButton("Reiniciar agora")
        agora.setCursor(Qt.PointingHandCursor)
        agora.clicked.connect(lambda: self.acao("reiniciar"))
        h.addWidget(agora)
        self.aviso.hide()
        direita.addSpacing(8)
        direita.addWidget(self.aviso)

        # ---- versão nova (procurada a cada hora pelo plugin de atualizações)
        self.faixa_versao = QFrame()
        self.faixa_versao.setObjectName("faixa")
        h = QHBoxLayout(self.faixa_versao)
        h.setContentsMargins(14, 8, 8, 8)
        self.texto_versao = _rotulo("", "aviso")
        h.addWidget(self.texto_versao, 1)
        self.botao_atualizar = QPushButton("Atualizar")
        self.botao_atualizar.setCursor(Qt.PointingHandCursor)
        self.botao_atualizar.clicked.connect(self.atualizar_atlas)
        h.addWidget(self.botao_atualizar)
        self.faixa_versao.hide()
        self._resultado_atualizacao = None        # (ok, mensagem) quando a instalação acaba
        direita.addWidget(self.faixa_versao)
        tudo.addLayout(direita, 1)

        self.lateral.escolheu.connect(self._ir)
        self.ir_para(pagina, animar=False)

        self._relogio = QTimer(self, interval=INTERVALO_MS, timeout=self.atualizar)
        self._relogio.start()
        self._relogio_claude = QTimer(self, interval=CLAUDE_CODE_MS, timeout=self._contar_claude)
        self._relogio_claude.start()
        self._contar_claude()
        self.atualizar()

    # ---------- aba lateral e páginas
    def _montar_lateral(self) -> QWidget:
        lado = QWidget()
        lado.setObjectName("lateral")
        lado.setAttribute(Qt.WA_StyledBackground, True)
        lado.setFixedWidth(LARGURA_LATERAL)
        v = QVBoxLayout(lado)
        v.setContentsMargins(0, 22, 0, 16)
        v.setSpacing(0)
        self.rosto = Rosto(fundo=False)          # sem o quadrado preto atrás
        self.rosto.setFixedSize(QSize(112, 100))
        v.addWidget(self.rosto, 0, Qt.AlignHCenter)
        v.addSpacing(4)
        v.addWidget(_rotulo("Atlas", "nome"), 0, Qt.AlignHCenter)
        linha = QHBoxLayout()
        linha.setSpacing(7)
        linha.addStretch(1)
        self.bolinha = Bolinha()
        linha.addWidget(self.bolinha, 0, Qt.AlignVCenter)
        self.rotulo_estado = _rotulo("…", "estado")
        linha.addWidget(self.rotulo_estado)
        linha.addStretch(1)
        v.addLayout(linha)
        v.addSpacing(22)
        self.lateral = Lateral(PAGINAS)
        # a bolinha vermelha dos logins que faltam: logo ao abrir e a cada 30 s
        QTimer.singleShot(600, self._atualizar_selo_logins)
        self._relogio_logins = QTimer(self)
        self._relogio_logins.timeout.connect(self._atualizar_selo_logins)
        self._relogio_logins.start(30_000)
        v.addWidget(self.lateral)
        v.addStretch(1)
        self.rotulo_gasto = _rotulo("", "cinza", quebra=True)
        self.rotulo_gasto.setAlignment(Qt.AlignHCenter)
        self.rotulo_gasto.setContentsMargins(14, 0, 14, 0)
        v.addWidget(self.rotulo_gasto)
        return lado

    def ir_para(self, chave: str, animar: bool = True):
        nomes = [c for c, _ in PAGINAS]
        self.lateral.escolher(nomes.index(chave) if chave in nomes else 0, animar=animar)
        if not animar:
            self._ir(self.lateral.atual, animar=False)

    def _ir(self, i: int, animar: bool = True):
        chave, texto = PAGINAS[i]
        self.pagina_atual = chave
        self.titulo_pagina.setText(texto)
        self.sub_pagina.setText(SUBTITULOS.get(chave, ""))
        self.pilha.setCurrentIndex(i)
        if chave == "plugins":
            self._mostrar_plugins()
        if animar:
            aparecer([self.titulo_pagina, self.sub_pagina] + self.cartoes_da_pagina.get(chave, []),
                     janela_ms=45, dur=300)

    def _pagina(self, chave: str, cartoes: list, rolar: bool = True) -> QWidget:
        """Uma página: os cartões em coluna (com rolagem)."""
        self.cartoes_da_pagina[chave] = list(cartoes)
        corpo = _corpo()
        v = QVBoxLayout(corpo)
        v.setContentsMargins(0, 0, 10, 0)
        v.setSpacing(12)
        for c in cartoes:
            v.addWidget(c)
        v.addStretch(1)
        if not rolar:
            return corpo
        r = _rolagem()
        r.setWidget(corpo)
        return r

    @staticmethod
    def _cartao_com(titulo: str | None = None, texto: str | None = None):
        c = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(18, 14, 18, 16)
        g.setSpacing(8)
        if titulo:
            g.addWidget(_rotulo(titulo, "titulo"))
        if texto:
            g.addWidget(_rotulo(texto, "cinza", quebra=True))
        return c, g

    # ---------- Início
    def _pagina_inicio(self) -> QWidget:
        c, g = self._cartao_com("O Atlas agora")
        self.rotulo_resumo = _rotulo("", "cinza", quebra=True)
        g.addWidget(self.rotulo_resumo)
        botoes = QHBoxLayout()
        botoes.setSpacing(10)
        self.botoes = {}
        for acao, texto, tipo in (("ligar", "Ligar", "principal"), ("desligar", "Desligar", "fantasma"),
                                  ("reiniciar", "Reiniciar", "fantasma"),
                                  ("acordar", "Acordar", "fantasma")):
            b = Botao(texto, tipo)
            b.setMinimumHeight(42)
            b.clicked.connect(lambda _=False, a=acao: self.acao(a))
            botoes.addWidget(b)
            self.botoes[acao] = b
        botoes.addStretch(1)
        g.addLayout(botoes)
        self.com_o_pc = Interruptor("Ligar o Atlas junto com o PC")
        self.com_o_pc.toggled.connect(self._com_o_pc)
        g.addWidget(self.com_o_pc)
        g.addWidget(_rotulo("Se ele cair, o sistema liga de novo sozinho em 5 segundos.",
                            "cinza", quebra=True))

        c2, g2 = self._cartao_com("Como ele acorda e aparece")
        self.palavra = Interruptor("Acordar quando eu disser \"Ei, Atlas\"")
        self.palavra.setChecked(self.prefs["palavra_ativacao"])
        self.palavra.toggled.connect(lambda on: self._prefs(palavra_ativacao=on))
        g2.addWidget(self.palavra)
        self.orbe = Interruptor("Orbe grande durante as conversas")
        self.orbe.setChecked(self.prefs["orbe"] != "nunca")
        self.orbe.toggled.connect(lambda on: self._prefs(orbe="conversa" if on else "nunca"))
        g2.addWidget(self.orbe)
        g2.addWidget(_rotulo("A tecla de acordar sempre funciona, mesmo sem o \"Ei, Atlas\".",
                             "cinza", quebra=True))

        c3, g3 = self._cartao_com("Teclas do Atlas",
                                  "Clique no campo e aperte a tecla (ou a combinação) que você quer.")
        self.campos_tecla = {}
        for comando, texto in (("acordar", "Acordar o Atlas"),
                               ("privado", "Modo privado (microfone mudo)")):
            linha = QHBoxLayout()
            linha.addWidget(_rotulo(texto))
            linha.addStretch(1)
            campo = QKeySequenceEdit()
            campo.setMaximumSequenceLength(1)
            campo.setMinimumWidth(180)
            campo.editingFinished.connect(lambda k=comando: self._tecla_escolhida(k))
            linha.addWidget(campo)
            g3.addLayout(linha)
            self.campos_tecla[comando] = campo
        linha = QHBoxLayout()
        self.aviso_tecla = _rotulo("", "cinza", quebra=True)
        linha.addWidget(self.aviso_tecla, 1)
        padrao = Botao("Voltar ao padrão", "fantasma")
        padrao.clicked.connect(self._teclas_padrao)
        linha.addWidget(padrao)
        g3.addLayout(linha)
        self._mostrar_teclas()
        return self._pagina("inicio", [c, c2, c3])

    # ---------- teclas do Atlas
    def _mostrar_teclas(self):
        from PySide6.QtGui import QKeySequence
        from plataforma import atalhos
        for comando, acel in atalhos.teclas_escolhidas().items():
            campo = self.campos_tecla[comando]
            campo.blockSignals(True)
            campo.setKeySequence(QKeySequence(atalhos.texto_tecla(acel).replace("Super", "Meta")
                                              .replace("Page Up", "PgUp").replace("Page Down", "PgDown")
                                              .replace("Espaço", "Space")))
            campo.blockSignals(False)

    def _gravar_teclas(self, teclas: dict):
        from ouvido.atalho import enviar
        from plataforma import atalhos
        preferencias.salvar_extra("teclas", teclas)
        ligado = enviar("teclas")          # o Atlas ligado troca na hora; desligado, vale ao ligar
        nomes = ", ".join(f"{atalhos.texto_tecla(t)} para {'acordar' if k == 'acordar' else 'o modo privado'}"
                          for k, t in atalhos.teclas_escolhidas().items())
        self.aviso_tecla.setText(f"Pronto: {nomes}." + ("" if ligado else " Vale quando o Atlas ligar."))

    def _tecla_escolhida(self, comando: str):
        from PySide6.QtGui import QKeySequence
        from plataforma import atalhos
        texto = self.campos_tecla[comando].keySequence().toString(QKeySequence.PortableText)
        acel = atalhos.de_sequencia_qt(texto)
        atuais = atalhos.teclas_escolhidas()
        if not acel:
            self.aviso_tecla.setText("Essa tecla não dá. Use uma letra, número, F1 a F12 ou "
                                     "Home/End/Insert, com ou sem Ctrl, Alt, Shift e Super.")
            self._mostrar_teclas()
            return
        outro = "privado" if comando == "acordar" else "acordar"
        if acel == atuais[outro]:
            self.aviso_tecla.setText("Essa tecla já é a do outro comando. Escolha outra.")
            self._mostrar_teclas()
            return
        atuais[comando] = acel
        self._gravar_teclas(atuais)

    def _teclas_padrao(self):
        from plataforma import atalhos
        self._gravar_teclas(dict(atalhos.TECLAS_PADRAO))
        self._mostrar_teclas()

    # ---------- Cérebro e voz
    def _pagina_partes(self) -> QWidget:
        return self._pagina("partes", [self._cartao_cerebro()])

    # ---------- Memória (a mesma da central da ilha)
    def _pagina_memoria(self) -> QWidget:
        from hud.ilha.central import AbaMemoria
        c, g = self._cartao_com()
        self.memoria = AbaMemoria(None)
        self.memoria.setMinimumHeight(420)
        self.memoria.lista.setFixedWidth(230)
        g.addWidget(self.memoria, 1)
        g.addWidget(_rotulo("O Atlas nunca guarda senha, chave, documento, endereço, telefone "
                            "nem e-mail.", "cinza", quebra=True))
        self.cartoes_da_pagina["memoria"] = [c]
        corpo = _corpo()
        v = QVBoxLayout(corpo)
        v.setContentsMargins(0, 0, 10, 0)
        v.addWidget(c, 1)
        return corpo

    # ---------- Plugins
    def _pagina_plugins(self) -> QWidget:
        """Pesquisa + filtros por grupo + lista compacta (cada plugin abre ao clicar).
        Os obrigatórios não entram na lista: ficam numa linha discreta no fim, só para
        configurar."""
        corpo = _corpo()
        v = QVBoxLayout(corpo)
        v.setContentsMargins(0, 0, 10, 0)
        v.setSpacing(10)
        topo = QHBoxLayout()
        topo.setSpacing(10)
        self.plugins_busca = campo_texto("Pesquisar plugins (ex.: música, escola, advogado)")
        self.plugins_busca.setClearButtonEnabled(True)
        self.plugins_busca.textChanged.connect(lambda _t: self._filtrar_plugins())
        topo.addWidget(self.plugins_busca, 1)
        self.plugins_contagem = _rotulo("", "cinza")
        topo.addWidget(self.plugins_contagem)
        v.addLayout(topo)
        from plugins.grupos import GRUPOS
        self.plugins_chips = QButtonGroup(corpo)
        self.plugins_chips.setExclusive(True)
        todos = [("todos", "Todos"), ("ligados", "Ligados")] + list(GRUPOS.items())
        for linha_chips in (todos[:5], todos[5:]):          # duas linhas: cabe sem rolar de lado
            chips = QHBoxLayout()
            chips.setSpacing(6)
            for chave, nome in linha_chips:
                chip = Chip(nome)
                chip.chave = chave
                chip.setChecked(chave == "todos")
                self.plugins_chips.addButton(chip)
                chips.addWidget(chip)
            chips.addStretch(1)
            v.addLayout(chips)
        self.plugins_chips.buttonClicked.connect(lambda _b: self._filtrar_plugins())
        self.plugins_corpo = QWidget()
        self.plugins_lay = QVBoxLayout(self.plugins_corpo)
        self.plugins_lay.setContentsMargins(0, 4, 0, 0)
        self.plugins_lay.setSpacing(6)
        v.addWidget(self.plugins_corpo)
        self.plugins_vazio = _rotulo("Nenhum plugin com esse nome.", "cinza")
        self.plugins_vazio.hide()
        v.addWidget(self.plugins_vazio)
        v.addStretch(1)
        self.cartoes_plugin = {}
        r = _rolagem()
        r.setWidget(corpo)
        self.cartoes_da_pagina["plugins"] = []
        return r

    def _carregador(self):
        from plugins.carregador import Carregador
        return Carregador(registro=None)

    def _mostrar_plugins(self):
        from plugins import grupos
        while self.plugins_lay.count():
            item = self.plugins_lay.takeAt(0)
            if item.widget():
                item.widget().hide()           # some já (o deleteLater só vale depois)
                item.widget().deleteLater()
        self.cartoes_plugin = {}
        try:
            car = self._carregador()
            lista = car.lista()
        except Exception:                      # noqa: BLE001 — a página não pode quebrar
            car, lista = None, []
            self.plugins_lay.addWidget(_rotulo("Não consegui ler os plugins agora.", "cinza"))
        from plugins import carregador as mod
        salvos = mod._prefs()
        # pasta sem plugin.toml = plugin ainda sendo feito: não mostra
        lista = [x for x in lista if x.get("erro") != "Falta o plugin.toml."]
        if car is not None:
            caixa = self._caixa_logins(car, lista, salvos)
            if caixa is not None:
                self.plugins_lay.addWidget(caixa)
        essenciais = [x for x in lista if x.get("obrigatorio")]
        # os essenciais (agenda, clima, lembretes...) no topo; depois os mais gerais
        normais = sorted((x for x in lista if not x.get("obrigatorio")),
                         key=lambda x: grupos.ordem(x["nome"], x.get("para") or ()))
        if essenciais:
            self.plugins_lay.addWidget(self._essenciais(car, essenciais))
        for info in normais:
            c = self._cartao_plugin(car, info, salvos.get(info["nome"]) or {})
            self.cartoes_plugin[info["nome"]] = c
            self.plugins_lay.addWidget(c)
        self.plugins_lay.addWidget(_rotulo(
            "Quer outro? Um plugin é uma pasta em ~/.atlas/plugins (veja docs/plugins.md). "
            "A loja de plugins vem em breve.", "cinza", quebra=True))
        self.cartoes_da_pagina["plugins"] = []
        self._filtrar_plugins()
        self._status_plugins()

    def _pendentes_login(self, car=None, lista=None, salvos=None) -> list:
        from plugins import logins
        try:
            return logins.pendentes(car or self._carregador(), lista, salvos)
        except Exception:                      # noqa: BLE001 — a bolinha não pode quebrar o app
            return []

    def _atualizar_selo_logins(self, pendentes=None):
        if pendentes is None:
            pendentes = self._pendentes_login()
        self.lateral.definir_selo("plugins", len(pendentes))

    def _caixa_logins(self, car, lista, salvos):
        """ "Faça login nos que precisam": um botão por plugin ligado que ainda não entrou."""
        import threading
        from plugins import logins
        pend = self._pendentes_login(car, lista, salvos)
        self._atualizar_selo_logins(pend)
        if not pend:
            return None
        box = _cartao()
        from PySide6.QtWidgets import QSizePolicy
        box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        v = QVBoxLayout(box)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        v.addWidget(_rotulo(f"Faça login nos que precisam ({len(pend)})", "titulo"))
        v.addWidget(_rotulo("🔒 Você entra direto no site de cada serviço. E-mail e senha só passam "
                            "pelo seu PC: o Atlas não vê, não guarda e nada vai para fora.",
                            "cinza", quebra=True))
        faceis = [p for p in pend if logins.jeito_facil(p)]
        if faceis:
            topo = QHBoxLayout()
            self.login_andamento = _rotulo("Abre uma janelinha por vez: é só entrar em cada uma.",
                                           "cinza")
            topo.addWidget(self.login_andamento, 1)
            todas = Botao(f"Entrar em todas ({len(faceis)})", "principal")
            topo.addWidget(todas)
            v.addLayout(topo)
            self.botao_todas = todas

            def comecar_todas(_=False):
                todas.setEnabled(False)
                msgs = []

                def mudou(i, total, it, fase):
                    if fase == "entrando":
                        msgs.append(f"{i + 1} de {total}: {it['titulo']}. Entre na janela que abriu.")
                    elif fase == "erro":
                        msgs.append(f"{it['titulo']} não terminou. Seguindo para o próximo.")

                caixa = {}

                def rodar():
                    caixa["feitos"] = logins.entrar_em_todas(car, faceis, ao_mudar=mudou)

                def esperar():
                    if msgs:
                        self.login_andamento.setText(msgs[-1])
                    if "feitos" not in caixa:
                        QTimer.singleShot(400, esperar)
                        return
                    for nome in dict.fromkeys(caixa["feitos"]):
                        self._religar_plugin(nome)
                    self.login_andamento.setText(f"Pronto: entrou em {len(caixa['feitos'])}.")
                    QTimer.singleShot(1500, self._mostrar_plugins)
                threading.Thread(target=rodar, daemon=True, name="login-todas").start()
                QTimer.singleShot(400, esperar)
            todas.clicked.connect(comecar_todas)
        self.botoes_login = {}
        for item in pend:
            linha = QHBoxLayout()
            linha.setSpacing(10)
            linha.addWidget(_rotulo(f"{item['icone']}  {item['titulo']}"), 1)
            estado = _rotulo("", "cinza")
            linha.addWidget(estado)
            texto = logins.jeito_facil(item)
            botao = Botao(texto or "Configurar", "fantasma" if texto else "texto")
            linha.addWidget(botao)
            v.addLayout(linha)
            self.botoes_login[item["nome"]] = botao

            if not texto:
                def abrir_cartao(_=False, nome=item["nome"]):
                    c = self.cartoes_plugin.get(nome)
                    if c is not None and hasattr(c, "abrir_fechar"):
                        c.abrir_fechar()
                botao.clicked.connect(abrir_cartao)
                continue

            def comecar(_=False, it=item, b=botao, e=estado):
                b.setEnabled(False)
                e.setText("Esperando você entrar…")
                caixa = {}

                def rodar():
                    try:
                        caixa["res"] = logins.entrar(car, it)
                    except Exception as erro:      # noqa: BLE001
                        from executor.contrato import Resultado
                        caixa["res"] = Resultado(False, str(erro))

                def esperar():
                    if "res" not in caixa:
                        QTimer.singleShot(400, esperar)
                        return
                    res = caixa["res"]
                    b.setEnabled(True)
                    e.setText("✓ Pronto" if res.ok else res.mensagem[:80])
                    if res.ok:
                        self._religar_plugin(it["nome"])
                        QTimer.singleShot(1500, self._mostrar_plugins)
                threading.Thread(target=rodar, daemon=True, name="login").start()
                QTimer.singleShot(400, esperar)
            botao.clicked.connect(comecar)
        return box

    def _religar_plugin(self, nome: str):
        """O Atlas religa o plugin para pegar o login novo (o interruptor fica ligado)."""
        from plugins import carregador as mod
        mod.pedir_recarga(nome)

    def _filtrar_plugins(self):
        from executor.ferramentas._comum import normalizar
        if not hasattr(self, "plugins_chips"):
            return
        marcado = self.plugins_chips.checkedButton()
        grupo = marcado.chave if marcado else "todos"
        busca = normalizar(self.plugins_busca.text()).split()
        vistos = ligados = 0
        for nome, c in self.cartoes_plugin.items():
            try:
                ligado = c.interruptor.isChecked()
                ok = (grupo == "todos" or (grupo == "ligados" and ligado) or c.grupo == grupo)
                ok = ok and all(p in c.texto_busca for p in busca)
                c.setVisible(ok)
                vistos += ok
                ligados += ligado
            except RuntimeError:
                pass
        self.plugins_vazio.setVisible(vistos == 0 and bool(self.cartoes_plugin))
        self.plugins_contagem.setText(f"{len(self.cartoes_plugin)} plugins · {ligados} ligados")

    def _essenciais(self, car, lista: list) -> QWidget:
        """Os obrigatórios: sempre ligados. Só aparecem aqui para configurar."""
        from plugins import grupos
        c = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(18, 12, 18, 12)
        g.setSpacing(8)
        g.addWidget(_rotulo("Já vêm no Atlas", "titulo"))
        g.addWidget(_rotulo("Ficam sempre ligados. Toque num deles para abrir as configurações "
                            "dele (cidade, horários, som do alarme...).", "cinza", quebra=True))
        linhas = [QHBoxLayout(), QHBoxLayout()]
        for linha in linhas:
            linha.setSpacing(6)
        self.botoes_essenciais = {}
        for n_info, info in enumerate(sorted(lista, key=lambda x: grupos.titulo(x["nome"]))):
            linha = linhas[0 if n_info < (len(lista) + 1) // 2 else 1]
            chip = Chip(f"{grupos.icone(info['nome'])}  {grupos.titulo(info['nome'])}")
            chip.setEnabled(bool(info.get("configuracoes")) and car is not None)
            self.botoes_essenciais[info["nome"]] = chip

            def abrir(_on=False, info=info, chip=chip):
                chip.setChecked(False)
                self.janela_essencial = self._janela_plugin(car, info)
            chip.clicked.connect(abrir)
            linha.addWidget(chip)
        for linha in linhas:
            linha.addStretch(1)
            g.addLayout(linha)
        return c

    def _cartao_plugin(self, car, info: dict, salvo: dict) -> QWidget:
        """Linha compacta (ícone, nome, uma frase, interruptor). Clicar abre os detalhes:
        o que falar, o que ele usa e as configurações."""
        from plugins import grupos
        from plugins.carregador import textos_permissoes
        from executor.ferramentas._comum import normalizar
        nome_pasta = info["nome"]
        c = _cartao()
        c.setCursor(Qt.PointingHandCursor)
        c.grupo = grupos.grupo(nome_pasta, info.get("para"))
        c.texto_busca = normalizar(" ".join([
            nome_pasta, grupos.titulo(nome_pasta), info.get("descricao") or "",
            " ".join(info.get("exemplos") or []), " ".join(info.get("para") or []),
            grupos.GRUPOS.get(c.grupo, "")]))
        g = QVBoxLayout(c)
        g.setContentsMargins(14, 10, 14, 10)
        g.setSpacing(4)
        topo = QHBoxLayout()
        topo.setSpacing(12)
        icone_rot = QLabel(grupos.icone(nome_pasta))
        icone_rot.setFixedWidth(28)
        icone_rot.setAlignment(Qt.AlignCenter)
        icone_rot.setStyleSheet("font-size: 20px; background: transparent;")
        topo.addWidget(icone_rot)
        textos = QVBoxLayout()
        textos.setSpacing(1)
        textos.addWidget(_rotulo(grupos.titulo(nome_pasta), "titulo"))
        textos.addWidget(_rotulo(grupos.frase_curta(info.get("descricao") or ""), "cinza"))
        topo.addLayout(textos, 1)
        quebrado = info.get("estado") == "quebrado"
        configurar = Botao("⚙  Configurar", "fantasma")
        configurar.setToolTip("Tudo deste plugin numa janela: o que falar e as configurações")
        topo.addWidget(configurar)
        c.botao_configurar = configurar
        chave = Interruptor("")
        chave.setChecked(bool(salvo.get("ligado")) and not quebrado)
        chave.setEnabled(not quebrado)
        topo.addWidget(chave)
        g.addLayout(topo)
        status = _rotulo("", "vivo", quebra=True)
        status.setContentsMargins(40, 0, 0, 0)
        g.addWidget(status)
        c.status = status
        if quebrado:
            aviso = _rotulo("Não está funcionando agora.", "cinza")
            aviso.setContentsMargins(40, 0, 0, 0)
            aviso.setToolTip(info.get("erro") or "")
            g.addWidget(aviso)

        # tudo do plugin (o que falar, o que usa, configurações) numa janela à parte
        def abrir_fechar():
            c.janela = self._janela_plugin(car, info)
        c.abrir_fechar = abrir_fechar
        c.janela = None
        configurar.clicked.connect(lambda _=False: abrir_fechar())
        configurar.setVisible(chave.isChecked())
        chave.toggled.connect(configurar.setVisible)

        def clique(ev, base=c.mousePressEvent):
            if ev.button() == Qt.LeftButton:
                abrir_fechar()
            base(ev)
        c.mousePressEvent = clique

        # confirmação (só ao ligar um plugin que pede algo novo): tom neutro
        confirma = QWidget()
        h = QHBoxLayout(confirma)
        h.setContentsMargins(40, 4, 0, 0)
        h.setSpacing(8)
        texto_confirma = _rotulo("", None, quebra=True)
        h.addWidget(texto_confirma, 1)
        sim = Botao("Ligar", "principal")
        nao = Botao("Agora não", "texto")
        h.addWidget(sim)
        h.addWidget(nao)
        confirma.hide()
        g.addWidget(confirma)
        c.interruptor, c.confirma, c.permitir, c.cancelar = chave, confirma, sim, nao

        aceitas = set(salvo.get("permissoes") or [])
        novas = [p for p in (info.get("permissoes") or []) if p not in aceitas]

        def mudou(on):
            if on and novas:
                texto_confirma.setText("Para funcionar, ele vai usar: "
                                       + ", ".join(textos_permissoes(novas)) + ".")
                confirma.show()
                return
            confirma.hide()
            self._gravar_plugin(info["nome"], on, info.get("permissoes") if on else None)

        def permitir():
            confirma.hide()
            novas.clear()
            self._gravar_plugin(info["nome"], True, info.get("permissoes") or [])
            self._status_plugins()

        def cancelar():
            confirma.hide()
            chave.blockSignals(True)
            chave.setChecked(False)
            chave.blockSignals(False)
            chave._animar(False)
            self._filtrar_plugins()

        chave.toggled.connect(lambda _on: QTimer.singleShot(0, self._status_plugins))
        chave.toggled.connect(lambda _on: QTimer.singleShot(0, self._filtrar_plugins))
        chave.toggled.connect(mudou)
        sim.clicked.connect(permitir)
        nao.clicked.connect(cancelar)
        return c

    def _janela_plugin(self, car, info: dict):
        """Uma janela só deste plugin: nome, o que ele faz, o que falar, o que usa e as
        configurações (com Salvar). Fecha sozinha depois de salvar."""
        from plugins import grupos
        from plugins.carregador import textos_permissoes
        antiga = getattr(self, "_janela_aberta", None)
        if antiga is not None:
            try:
                antiga.close()
            except RuntimeError:
                pass
        jan = QDialog(self)
        jan.setWindowTitle(f"{grupos.titulo(info['nome'])} — configurar")
        jan.setObjectName("janela_plugin")
        jan.setStyleSheet(ESTILO_JANELA)
        jan.setAttribute(Qt.WA_DeleteOnClose, True)
        jan.setMinimumSize(560, 360)
        jan.resize(620, 560)
        fora = QVBoxLayout(jan)
        fora.setContentsMargins(0, 0, 0, 0)
        corpo = QWidget()
        v = QVBoxLayout(corpo)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(10)
        topo = QHBoxLayout()
        icone = QLabel(grupos.icone(info["nome"]))
        icone.setStyleSheet("font-size: 26px; background: transparent;")
        topo.addWidget(icone)
        topo.addWidget(_rotulo(grupos.titulo(info["nome"]), "titulo"), 1)
        v.addLayout(topo)
        if info.get("descricao"):
            v.addWidget(_rotulo(info["descricao"], None, quebra=True))
        exemplos = info.get("exemplos") or []
        if exemplos:
            v.addWidget(_rotulo("Diga: " + " · ".join(f"“{x}”" for x in exemplos),
                                "exemplo", quebra=True))
        pede = textos_permissoes(info.get("permissoes") or [])
        rodape = [f"Por {info['autor']}"] if info.get("autor") else []
        if pede:
            rodape.append("usa: " + ", ".join(pede))
        if rodape:
            v.addWidget(_rotulo(" · ".join(rodape), "cinza", quebra=True))
        if info.get("configuracoes") and car is not None:
            v.addWidget(self._formulario_plugin(car, info, ao_fechar=jan.close))
        else:
            v.addWidget(_rotulo("Este plugin não tem configurações.", "cinza"))
            fechar = Botao("Fechar", "texto")
            fechar.clicked.connect(jan.close)
            linha = QHBoxLayout()
            linha.addStretch(1)
            linha.addWidget(fechar)
            v.addLayout(linha)
        v.addStretch(1)
        rolagem = _rolagem()
        rolagem.setWidget(corpo)
        fora.addWidget(rolagem)
        self._janela_aberta = jan
        jan.show()
        return jan

    def _formulario_plugin(self, car, info: dict, ao_fechar=None) -> QWidget:
        """Formulário montado sozinho a partir de [[configuracoes]] do plugin.toml.
        Os valores vão para preferencias.json → plugins.<nome>.config (o Atlas segue em até
        3 s); os logins vão para plugins/segredos.py (só neste PC)."""
        nome = info["nome"]
        valores = car.config_de(nome)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 10, 0, 0)
        v.setSpacing(12)
        leitores = {}
        for cp in info.get("configuracoes") or []:
            bloco = QVBoxLayout()
            bloco.setSpacing(6)
            chave, tipo, atual = cp["chave"], cp["tipo"], valores.get(cp["chave"], cp.get("padrao"))
            if tipo != "liga_desliga":
                bloco.addWidget(_rotulo(cp["titulo"]))
            if tipo == "escolha":
                linha = QHBoxLayout()
                linha.setSpacing(8)
                grupo = QButtonGroup(w)
                grupo.setExclusive(True)
                for op in cp["opcoes"]:
                    chip = Chip(op["titulo"])
                    chip.valor = op["valor"]
                    chip.setChecked(op["valor"] == atual)
                    grupo.addButton(chip)
                    linha.addWidget(chip)
                linha.addStretch(1)
                bloco.addLayout(linha)
                leitores[chave] = lambda gr=grupo, a=atual: (gr.checkedButton().valor
                                                             if gr.checkedButton() else a)
            elif tipo == "liga_desliga":
                caixa = Interruptor(cp["titulo"])
                caixa.setChecked(bool(atual))
                bloco.addWidget(caixa)
                leitores[chave] = caixa.isChecked
            elif tipo == "texto":
                campo = campo_texto(cp.get("dica", ""), valor=str(atual or ""))
                campo.setMaxLength(int(cp.get("maximo", 500)))
                bloco.addWidget(campo)
                leitores[chave] = campo.text
            elif tipo == "numero":
                caixa = QSpinBox() if cp.get("inteiro") else QDoubleSpinBox()
                caixa.setRange(cp["minimo"] if cp.get("minimo") is not None else -1_000_000,
                               cp["maximo"] if cp.get("maximo") is not None else 1_000_000)
                caixa.setSingleStep(cp.get("passo", 1))
                caixa.setValue(atual)
                linha = QHBoxLayout()
                linha.addWidget(caixa)
                linha.addStretch(1)
                bloco.addLayout(linha)
                leitores[chave] = caixa.value
            elif tipo == "hora":
                campo = campo_texto("07:30", valor=str(atual or ""))
                campo.setInputMask("99:99")
                campo.setMaximumWidth(120)
                bloco.addWidget(campo)
                leitores[chave] = campo.text
            elif tipo == "login":
                bloco.addWidget(self._login_plugin(car, nome, cp))
            if cp.get("ajuda"):
                bloco.addWidget(_rotulo(cp["ajuda"], "cinza", quebra=True))
            v.addLayout(bloco)
        rodape = QHBoxLayout()
        rodape.setSpacing(8)
        aviso = _rotulo("", "cinza", quebra=True)
        rodape.addWidget(aviso, 1)
        if leitores:
            salvar = Botao("Salvar", "principal")
            cancelar = Botao("Cancelar", "texto")
            rodape.addWidget(cancelar)
            rodape.addWidget(salvar)

            def gravar():
                res = car.salvar_config(nome, {k: f() for k, f in leitores.items()})
                aviso.setObjectName("vivo" if res.ok else "limite_passou")
                aviso.style().unpolish(aviso)
                aviso.style().polish(aviso)
                aviso.setText("✓ Salvo. O Atlas usa em até 3 s." if res.ok else res.mensagem)
                if res.ok and ao_fechar:
                    def fechar():
                        try:
                            if w.isVisible():
                                ao_fechar()
                        except RuntimeError:          # o formulário já foi fechado
                            pass
                    QTimer.singleShot(1200, fechar)
            salvar.clicked.connect(gravar)
            if ao_fechar:
                cancelar.clicked.connect(ao_fechar)
            else:
                cancelar.hide()
        v.addLayout(rodape)
        return w

    def _login_plugin(self, car, nome: str, cp: dict) -> QWidget:
        """Entrar pelo navegador (OAuth) e/ou colar um token. O token nunca aparece de volta."""
        import threading
        from plugins import segredos
        servico = cp["servico"]
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        linha = QHBoxLayout()
        linha.setSpacing(8)
        estado = _rotulo("", "vivo")
        linha.addWidget(estado)
        linha.addStretch(1)
        sair = Botao("Sair da conta", "texto")
        linha.addWidget(sair)
        v.addLayout(linha)

        def atualizar(msg: str = ""):
            ok = segredos.conectado(nome, servico)
            estado.setText(msg or ("✓ Conectado" if ok else "Não conectado"))
            estado.setObjectName("vivo" if ok else "esperando")
            estado.style().unpolish(estado)
            estado.style().polish(estado)
            sair.setVisible(ok)

        if cp.get("site"):
            # entra direto no site, no Chrome do Atlas: o Atlas nunca vê e-mail nem senha
            ir = Botao("Entrar no site", "fantasma")
            l1 = QHBoxLayout()
            l1.addWidget(ir)
            l1.addStretch(1)
            v.addLayout(l1)
            estado.setText("Entre uma vez: depois o Atlas já usa sozinho.")
            sair.hide()

            def abrir_site(url=cp["site"]):
                estado.setText("Abrindo o site no Chrome do Atlas…")

                def rodar():
                    try:
                        from executor.ferramentas import navegador as nv
                        nv.garantir()
                        nv.ir(url)
                    except Exception:   # noqa: BLE001
                        QDesktopServices.openUrl(QUrl(url))
                threading.Thread(target=rodar, daemon=True, name="login-site").start()
                QTimer.singleShot(4000, lambda: estado.setText(
                    "Entre no site que abriu. Quando terminar, pode fechar."))
            ir.clicked.connect(abrir_site)
        aviso = _rotulo("🔒 Você digita o e-mail e a senha direto no site do serviço. Isso só "
                        "passa pelo seu PC: o Atlas não vê, não guarda e nada vai para fora.",
                        "cinza")
        aviso.setWordWrap(True)
        v.addWidget(aviso)
        if cp.get("oauth"):
            entrar = Botao("Entrar pelo navegador", "fantasma")
            l2 = QHBoxLayout()
            l2.addWidget(entrar)
            l2.addStretch(1)
            v.addLayout(l2)
            caixa = {}

            def esperar():
                if "res" not in caixa:
                    QTimer.singleShot(300, esperar)
                    return
                res = caixa.pop("res")
                entrar.setEnabled(True)
                atualizar("" if res.ok else res.mensagem)

            def comecar():
                entrar.setEnabled(False)
                estado.setText("Esperando você entrar no navegador…")

                def rodar():
                    abrir = lambda url: QDesktopServices.openUrl(QUrl(url))   # noqa: E731
                    try:
                        caixa["res"] = car.entrar(nome, servico, abrir=abrir)
                    except Exception as e:      # noqa: BLE001
                        from executor.contrato import Resultado
                        caixa["res"] = Resultado(False, f"Não deu para entrar ({e}).")
                threading.Thread(target=rodar, daemon=True, name="login").start()
                QTimer.singleShot(300, esperar)
            entrar.clicked.connect(comecar)
        if cp.get("token"):
            l3 = QHBoxLayout()
            l3.setSpacing(8)
            tok = campo_texto("Cole o token aqui", senha=True)
            usar = Botao("Guardar", "fantasma")
            l3.addWidget(tok, 1)
            l3.addWidget(usar)
            v.addLayout(l3)

            def guardar():
                res = car.guardar_token(nome, servico, tok.text())
                tok.clear()
                atualizar("" if res.ok else res.mensagem)
            usar.clicked.connect(guardar)
            tok.returnPressed.connect(guardar)
        sair.clicked.connect(lambda: (car.sair(nome, servico), atualizar()))
        if not cp.get("site") or cp.get("token") or cp.get("oauth"):
            atualizar()
        return w

    def _status_plugins(self):
        """Cada cartão diz se o Atlas já está usando o plugin (lê o que o núcleo gravou)."""
        if not getattr(self, "cartoes_plugin", None):
            return
        from config import ajustes
        from plugins import carregador as mod
        vivo = mod.ler_estado(Path(ajustes.DADOS) / "plugins_estado.json").get("plugins", {})
        ligado_atlas = bool(self.estado.get("ligado"))
        for nome, c in self.cartoes_plugin.items():
            try:
                quer = c.interruptor.isChecked() and c.confirma.isHidden()
                agora = vivo.get(nome) or {}
                if agora.get("estado") == "quebrado" and agora.get("erro"):
                    texto, estilo = "Não conseguiu ligar no Atlas.", "cinza"
                    c.status.setToolTip(agora["erro"])
                elif not quer:
                    texto, estilo = "", "vivo"
                elif agora.get("estado") == "ligado":
                    texto, estilo = "✓ Funcionando", "vivo"
                elif ligado_atlas:
                    texto, estilo = "Ligando…", "cinza"
                else:
                    texto, estilo = "Liga junto quando o Atlas ligar.", "cinza"
                c.status.setText(texto)
                c.status.setVisible(bool(texto))
                if c.status.objectName() != estilo:
                    c.status.setObjectName(estilo)
                    c.status.style().unpolish(c.status)
                    c.status.style().polish(c.status)
            except RuntimeError:                 # cartão já apagado (página recarregou)
                pass

    def _gravar_plugin(self, nome: str, ligado: bool, permissoes):
        """O Atlas liga ou desliga sozinho em até 3 s (segue o preferencias.json)."""
        from plugins import carregador as mod
        mod._gravar(nome, ligado=ligado, permissoes=permissoes)

    # ---------- Ilha
    def _pagina_ilha(self) -> QWidget:
        c0, g0 = self._cartao_com("Quando ela aparece")
        linha_ap = QHBoxLayout()
        linha_ap.setSpacing(6)
        self.aparece_chips = QButtonGroup(c0)
        self.aparece_chips.setExclusive(True)
        for modo in dados.APARECE:
            chip = Chip(dados.NOMES_APARECE[modo])
            chip.chave = modo
            chip.setChecked(self.cfg.get("aparece", "sempre") == modo)
            self.aparece_chips.addButton(chip)
            linha_ap.addWidget(chip)
        linha_ap.addStretch(1)
        g0.addLayout(linha_ap)
        self.aparece_dica = _rotulo("", "cinza", quebra=True)
        g0.addWidget(self.aparece_dica)
        self.aparece_chips.buttonClicked.connect(lambda b: self._aparece(b.chave))
        self._dica_aparece()
        c, g = self._cartao_com("O que aparece nela")
        self.caixas = {}
        for chave, texto in (("estado", "O que estou fazendo (ouvindo, pensando, falando)"),
                             ("acoes", "A última coisa que eu fiz"),
                             ("musica", "A música ou vídeo tocando"),
                             ("timers", "Contagem do próximo timer ou alarme")):
            cx = Interruptor(texto)
            cx.setChecked(self.cfg["mostrar"].get(chave, True))
            cx.toggled.connect(lambda on, k=chave: self._mostrar(k, on))
            g.addWidget(cx)
            self.caixas[chave] = cx
        c2, g2 = self._cartao_com("Onde ela fica")
        self.fugir = Interruptor("Sair do monitor que estiver em tela cheia")
        self.fugir.setChecked(self.cfg.get("fugir_tela_cheia", True))
        self.fugir.toggled.connect(self._fugir)
        g2.addWidget(self.fugir)
        linha = QHBoxLayout()
        linha.addWidget(_rotulo("Distância da borda"))
        linha.addStretch(1)
        self.desloc = QSpinBox()
        self.desloc.setRange(0, 300)
        self.desloc.setSuffix(" px")
        self.desloc.setValue(self.cfg.get("deslocamento", 36))
        self.desloc.valueChanged.connect(self._deslocamento)
        linha.addWidget(self.desloc)
        g2.addLayout(linha)
        g2.addWidget(_rotulo("Arraste a ilha com o mouse para trocar de canto. Plugins ligados "
                             "também podem mostrar coisas nela.", "cinza", quebra=True))
        return self._pagina("ilha", [c0, c, c2])

    # ---------- Gastos
    def _pagina_gastos(self) -> QWidget:
        return self._pagina("gastos", [self._cartao_gastos()])

    # ---------- Conta
    def _pagina_conta(self) -> QWidget:
        c, g = self._cartao_com("Você")
        self.rotulo_perfil = _rotulo("", None, quebra=True)
        g.addWidget(self.rotulo_perfil)
        c2, g2 = self._cartao_com(
            "Configurar de novo",
            "Abre o configurador inteiro: como o Atlas pensa (suas chaves ou a sua assinatura "
            "do Claude), seu nome e idade, as perguntas sobre você e a voz.")
        linha = QHBoxLayout()
        b = Botao("Abrir o configurador", "principal")
        b.setMinimumHeight(42)
        b.clicked.connect(self._abrir_configurador)
        self.botao_configurador = b
        linha.addWidget(b)
        linha.addStretch(1)
        g2.addLayout(linha)
        self._mostrar_perfil()
        return self._pagina("conta", [c, c2])

    def _mostrar_perfil(self):
        try:
            from config import primeiro_uso
            p = primeiro_uso.perfil() or {}
            modo = primeiro_uso.cerebro()
        except Exception:
            p, modo = {}, ""
        partes = []
        if p.get("nome"):
            partes.append(p["nome"] + (f", {p['idade']} anos" if p.get("idade") else ""))
        if p.get("cidade"):
            partes.append(p["cidade"])
        nomes = {"chaves": "com as suas chaves", "assinatura": "com a sua assinatura",
                 "plano": "com o plano do Atlas"}
        if not partes:
            partes.append("Seu nome e sua idade aparecem aqui depois do configurador.")
        if modo:
            partes.append("O Atlas pensa " + nomes.get(modo, modo) + ".")
        self.rotulo_perfil.setText("\n".join(partes) or "Você ainda não passou pelo configurador.")

    def _abrir_configurador(self):
        from hud.configurador import Configurador

        def terminou():
            self._mostrar_perfil()
            self._mostrar_cerebro()
            self._mudou()
        self._config = Configurador(ao_terminar=terminou)
        self._config.show()

    # ---------- Arquivos
    def _pagina_arquivos(self) -> QWidget:
        c, g = self._cartao_com("Arquivos")
        h = QHBoxLayout()
        for texto, caminho in (("Registro (log)", "logs/atlas.log"), ("Pasta de dados", "")):
            b = Botao(texto, "fantasma")
            b.setMinimumHeight(40)
            b.clicked.connect(lambda _=False, c_=caminho: self._abrir(c_))
            h.addWidget(b)
        h.addStretch(1)
        g.addLayout(h)
        # planos: só aqui, discreto (quem usa as próprias chaves não vê em outro lugar)
        c2, _g2 = self._cartao_com("Planos do Atlas (em breve)",
                                   "Sem chaves e sem configurar nada: você paga só o preço do plano.")
        return self._pagina("arquivos", [c, c2])

    # ---------- de onde vem cada parte (cérebro, ouvido, voz)
    PARTES = (("cerebro", "Cérebro", "quem pensa"), ("ouvido", "Ouvido", "quem ouve você"),
              ("voz", "Voz", "quem fala"))

    def _cartao_cerebro(self) -> QWidget:
        c = _cartao()
        g = QGridLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.setVerticalSpacing(4)
        g.addWidget(_rotulo("De onde vem cada parte", "titulo"), 0, 0, 1, 2)
        self.rotulos_partes = {}
        linha = 1
        for parte, nome, _quem in self.PARTES:
            g.addWidget(_rotulo(nome, "cinza"), linha, 0, 1, 2)
            r_nome = _rotulo("", None, quebra=True)
            r_paga = _rotulo("", "cinza", quebra=True)
            g.addWidget(r_nome, linha + 1, 0)
            g.addWidget(r_paga, linha + 2, 0)
            b = QPushButton("Mudar")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, p_=parte: self._mudar_parte(p_))
            g.addWidget(b, linha + 1, 1, 2, 1, Qt.AlignVCenter)
            self.rotulos_partes[parte] = (r_nome, r_paga)
            linha += 3
        self.rotulo_reserva = _rotulo("", "cinza", quebra=True)
        g.addWidget(self.rotulo_reserva, linha, 0, 1, 2)
        g.setColumnStretch(0, 1)
        self.rotulo_cerebro = self.rotulos_partes["cerebro"][0]     # nome antigo
        self._mostrar_cerebro()
        return c

    def _mostrar_cerebro(self):
        from config import primeiro_uso
        r = primeiro_uso.resumo_partes()
        for parte, (nome, paga) in r.items():
            r_nome, r_paga = self.rotulos_partes[parte]
            r_nome.setText(nome)
            r_paga.setText(paga)
        if primeiro_uso.voz_provedor() == "piper":
            self.rotulo_reserva.setText("")
        elif primeiro_uso.piper_pronta():
            self.rotulo_reserva.setText("Reserva da voz: se ela falhar duas vezes seguidas, "
                                        "o Atlas fala pela Piper, no seu PC.")
        else:
            self.rotulo_reserva.setText("Sem voz de reserva: rode ./config/instalar_local.sh piper "
                                        "(uns 80 MB) para ele falar mesmo sem internet.")

    def _mudar_cerebro(self):
        self._mudar_parte("cerebro")

    def _mudar_parte(self, parte: str):
        from hud.configurador import Configurador

        def mudou():
            self._mostrar_cerebro()
            self._mudou()
        self._config = Configurador(so=parte, ao_terminar=mudou)
        self._config.show()

    # ---------- gastos
    def _cartao_gastos(self) -> QWidget:
        c = _cartao()
        g = QGridLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.setVerticalSpacing(6)
        g.addWidget(_rotulo("Quanto estou gastando", "titulo"), 0, 0, 1, 2)
        self.cerebro = _rotulo("", "cinza")          # API ou Claude Code (assinatura)
        self.cerebro.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        g.addWidget(self.cerebro, 0, 2)
        self.gasto_valores = {}
        for col, (chave, texto) in enumerate((("hoje", "Hoje"), ("mes", "Este mês"),
                                               ("media_dia", "Média por dia"))):
            g.addWidget(_rotulo(texto, "cinza"), 1, col)
            self.gasto_valores[chave] = _rotulo("—", "gasto")
            g.addWidget(self.gasto_valores[chave], 2, col)
        self.gasto_categorias = _rotulo("", "cinza", quebra=True)
        g.addWidget(self.gasto_categorias, 3, 0, 1, 3)
        g.addWidget(_rotulo("Limite por mês (0 = sem limite)"), 4, 0, 1, 2)
        self.limite = QDoubleSpinBox()
        self.limite.setRange(0, 1000)
        self.limite.setDecimals(2)
        self.limite.setSingleStep(0.5)
        self.limite.setPrefix("US$ ")
        self.limite.setValue(gastos.painel().get("limite") or 0)
        self.limite.valueChanged.connect(self._limite)
        g.addWidget(self.limite, 4, 2)
        self.gasto_limite = _rotulo("", "cinza", quebra=True)
        g.addWidget(self.gasto_limite, 5, 0, 1, 3)
        g.addWidget(_rotulo(f"Preços de {_data_br(config_ajustes.PRECOS_DATA)} (config/ajustes.py). "
                            "A voz (Edge) é grátis. O Claude Code roda pela assinatura: o valor "
                            "é só a estimativa dele e não entra no total nem no limite.", "cinza", quebra=True),
                    6, 0, 1, 3)
        return c

    def _contar_claude(self):
        gastos.contar_claude_code()

    def atualizar_gastos(self):
        try:
            p = gastos.painel()
        except Exception:
            return
        for chave, rotulo in self.gasto_valores.items():
            rotulo.setText(dolar(p[chave]))
        from cerebro import claude_code
        c = claude_code.ler_arquivo()
        texto = "Cérebro: " + claude_code.NOMES[c["caminho"]]
        if c["caminho"] == claude_code.CLAUDE_CODE and c.get("desde"):
            import time as _t
            texto += _t.strftime(" desde %H:%M", _t.localtime(c["desde"]))
        self.cerebro.setText(texto)
        self.cerebro.setToolTip(c.get("motivo") or "")
        d = p["mes_detalhes"]
        cat = p["por_categoria"]
        linhas = [
            f"Haiku: {dolar(cat['haiku'])} · {d['haiku'].get('chamadas', 0)} chamadas · "
            f"{_mil(d['haiku'].get('entrada', 0) + d['haiku'].get('cache_lido', 0) + d['haiku'].get('cache_gravado', 0))} "
            f"tokens de entrada, {_mil(d['haiku'].get('saida', 0))} de saída",
            f"Groq: {'grátis' if getattr(config_ajustes, 'GROQ_GRATIS', False) else dolar(cat['groq'])} · "
            f"{d['groq'].get('segundos', 0) / 60:.0f} min de áudio ouvidos",
            f"Voz: grátis · {_mil(d['tts'].get('caracteres', 0))} caracteres falados",
            f"Claude Code (assinatura, estimativa): {dolar(cat['claude_code'])} · "
            f"{d['claude_code'].get('sessoes', 0)} rodadas",
        ]
        self.gasto_categorias.setText("Este mês\n" + "\n".join(linhas))
        pc = p["porcento"]
        if pc is None:
            self.gasto_limite.setObjectName("cinza")
            self.gasto_limite.setText("")
        else:
            nome = "limite_passou" if pc >= 100 else "limite_alto" if pc >= 80 else "cinza"
            texto = (f"Passou do limite: {pc:.0f}%." if pc >= 100 else
                     f"Já foi {pc:.0f}% do limite do mês.")
            self.gasto_limite.setObjectName(nome)
            self.gasto_limite.setText(texto)
        self.gasto_limite.style().unpolish(self.gasto_limite)
        self.gasto_limite.style().polish(self.gasto_limite)

    def _limite(self, valor):
        gastos.definir_limite(float(valor))
        self.atualizar_gastos()

    # ---------- estado
    def atualizar(self):
        try:
            e = self.ler_estado()
        except Exception:
            e = {"ligado": False, "ativo": "", "texto": "Sem resposta do systemd", "dentro": None,
                 "com_o_pc": False, "memoria": "—", "cpu": "—"}
        self.estado = e
        self.rotulo_estado.setText(e["texto"])
        if e["ligado"]:
            self.rotulo_gasto.setText(f"Gastando {e['memoria']} de memória · {e['cpu']} de CPU")
            self.rotulo_resumo.setText(f"{e['texto']}. Gastando {e['memoria']} de memória e "
                                       f"{e['cpu']} de CPU desde que ligou.")
        else:
            self.rotulo_gasto.setText("Desligado não gasta nada.")
            self.rotulo_resumo.setText("Desligado. Desligado ele não ouve nem gasta nada.")
        cor = {"active": QColor(120, 220, 150), "failed": QColor(255, 110, 110)}.get(
            e["ativo"], QColor(255, 200, 90) if e["ativo"].endswith("ing") else QColor(120, 120, 128))
        self.bolinha.definir(cor)
        self.rosto.definir(CARAS.get(e["dentro"] or e["ativo"], "feliz" if e["ligado"] else "triste"))
        self.botoes["ligar"].setVisible(not e["ligado"])     # um ou outro, nunca os dois
        self.botoes["desligar"].setVisible(e["ligado"])
        self.botoes["acordar"].setEnabled(e["ligado"])
        self.com_o_pc.blockSignals(True)
        self.com_o_pc.setChecked(bool(e["com_o_pc"]))
        self.com_o_pc.blockSignals(False)
        self.atualizar_gastos()
        self._mostrar_versao_nova()
        if getattr(self, "pagina_atual", "") == "plugins":
            self._status_plugins()

    # ---------- versão nova do Atlas
    def _mostrar_versao_nova(self):
        from config import atualizacao
        if self._resultado_atualizacao is not None:
            ok, msg = self._resultado_atualizacao
            self._resultado_atualizacao = None
            self.texto_versao.setText(msg)
            self.botao_atualizar.setEnabled(not ok)
            self.botao_atualizar.setText("Tentar de novo")
            return
        if not self.botao_atualizar.isEnabled():       # instalando: não mexe no texto
            return
        nova = atualizacao.nova_disponivel() if atualizacao.pode_atualizar() else None
        if nova:
            self.texto_versao.setText(f"Versão nova do Atlas: {nova['versao']} "
                                      f"(esta é a {atualizacao.versao_atual()}).")
        self.faixa_versao.setVisible(bool(nova))

    def atualizar_atlas(self):
        import threading
        from config import atualizacao
        nova = atualizacao.nova_disponivel()
        if not nova:
            return
        self.botao_atualizar.setEnabled(False)
        self.texto_versao.setText(f"Baixando a versão {nova['versao']}… Quando a janela "
                                  "pedir, digite a sua senha do computador.")

        def trabalhar():
            ok, msg = atualizacao.instalar(nova)
            if ok:
                atualizacao.reiniciar_atualizado()
            self._resultado_atualizacao = (ok, msg)

        threading.Thread(target=trabalhar, name="atlas-atualizar", daemon=True).start()

    # ---------- ações
    def _rodar_systemctl(self, cmd: list[str]):
        """Roda sem travar a janela (reiniciar pode levar uns segundos)."""
        proc = QProcess(self)

        def terminou(*_):
            if proc in self._processos:
                self._processos.remove(proc)
            proc.deleteLater()
            self.atualizar()

        proc.finished.connect(terminou)
        self._processos.append(proc)
        proc.start(cmd[0], cmd[1:])

    def acao(self, acao: str):
        if acao == "acordar":
            from ouvido.atalho import enviar
            enviar("acordar")
            return
        self.rodar(servico.comando(acao, self.estado.get("unidade")))
        if acao in ("ligar", "reiniciar", "desligar"):
            self.rotulo_estado.setText({"ligar": "Ligando…", "reiniciar": "Reiniciando…",
                                        "desligar": "Desligando…"}[acao])
            if acao != "desligar":
                self.aviso.hide()           # reiniciando, as mudanças já valem
        QTimer.singleShot(1500, self.atualizar)

    def _com_o_pc(self, on: bool):
        self.rodar(servico.comando("com_o_pc" if on else "sem_o_pc", self.estado.get("unidade")))

    def _abrir(self, relativo: str):
        from config import ajustes
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(ajustes.DADOS) / relativo)))

    # ---------- preferências e ilha
    def _mudou(self):
        if self.estado.get("ligado"):
            self.aviso.show()

    def _prefs(self, **mudancas):
        self.prefs = preferencias.salvar(**mudancas)
        self._mudou()

    def _salvar_cfg(self):
        dados.salvar_config(self.cfg)
        self._mudou()

    def _mostrar(self, chave, on):
        self.cfg["mostrar"][chave] = bool(on)
        self._salvar_cfg()

    DICAS_APARECE = {
        "sempre": "A ilha fica sempre no topo da tela, até com ele dormindo.",
        "conversa": "A ilha some enquanto ele dorme e aparece quando você chama (ou num alarme).",
        "icone": "A ilha nunca aparece: só um iconezinho no canto de cima à esquerda enquanto "
                 "ele escuta, pensa ou fala.",
    }

    def _dica_aparece(self):
        self.aparece_dica.setText(self.DICAS_APARECE.get(self.cfg.get("aparece", "sempre"), ""))

    def _aparece(self, modo):
        self.cfg["aparece"] = modo
        self._dica_aparece()
        self._salvar_cfg()

    def _fugir(self, on):
        self.cfg["fugir_tela_cheia"] = bool(on)
        self._salvar_cfg()

    def _deslocamento(self, valor):
        self.cfg["deslocamento"] = int(valor)
        self._salvar_cfg()


def dolar(v: float) -> str:
    """US$ 0,004 · US$ 0,12 · US$ 3,40"""
    v = float(v or 0)
    texto = f"{v:.3f}" if 0 < v < 0.1 else f"{v:.2f}"
    return "US$ " + texto.replace(".", ",")


def _mil(n) -> str:
    n = int(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} mi".replace(".", ",")
    if n >= 1000:
        return f"{n / 1000:.0f} mil"
    return str(n)


def _data_br(iso: str) -> str:
    a, m, d = (iso.split("-") + ["", "", ""])[:3]
    return f"{d}/{m}/{a}" if d else iso


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Atlas")
    app.setApplicationDisplayName("Atlas")
    app.setDesktopFileName(servico.ID_APP)     # o GNOME casa a janela com com.atlas.Atlas.desktop
    app.setWindowIcon(icone_app())
    from config import primeiro_uso
    janelas = []

    def abrir_ajustes():
        j = JanelaAjustes()
        janelas.append(j)
        j.show()
    if primeiro_uso.configurado():
        abrir_ajustes()
    else:                                      # primeira vez: o configurador vem antes
        from hud.configurador import Configurador
        # ao terminar, os Ajustes abrem antes de o configurador fechar (o app não sai)
        c = Configurador(ao_terminar=abrir_ajustes)
        janelas.append(c)
        c.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
