"""A central: painel escuro que desce da ilha quando o usuário clica nela.

É um QWidget comum, criado ao abrir e DESTRUÍDO ao fechar (Esc, clique fora ou clique na
ilha). Aberta, a única coisa que roda é a leitura de CPU/RAM/temperatura a cada 2 s na aba
Início. Abas:
  Início     CPU, RAM, temperatura; o que está tocando com anterior/pausar/próxima; últimas ações
  Memória    o que o Atlas sabe (perfil.md, pessoas/, projetos/, rotina/, decisoes/): ver,
             editar uma linha, apagar uma linha, acrescentar um fato
  Agenda     timers, alarmes, lembretes e compromissos, com botão cancelar
  Amizade    a amizade com o usuário (0 a 100): nível, dias seguidos, conquistas, ganhos e perdas,
             e o Visual: qual acessório a gotinha usa (os bloqueados aparecem apagadinhos)
  Histórico  a auditoria do executor (o que ele fez, quando, deu certo ou não)
  Ajustes    formato e tamanho da ilha, lugar, o que aparece nela, monitor, distância do topo,
             fugir de tela cheia, "Ei, Atlas" ligado/desligado e orbe grande ligado/desligado
  Trabalhos  o que o Atlas fez com o Claude Code (Documentos/Atlas-trabalhos e o registro de
             tarefas): estado, data, resumo, abrir pasta/arquivo e pedir mudança

Se a ilha está na metade de baixo da tela, a central abre para cima dela.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QPushButton, QScrollArea, QSizePolicy,
                               QSlider, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget, QHeaderView, QAbstractItemView)

from config import preferencias
from hud.ilha import dados

log = logging.getLogger("atlas.central")

LARGURA, ALTURA = 680, 500
ABAS = ["Início", "Memória", "Agenda", "Amizade", "Histórico", "Ajustes", "Trabalhos"]

ESTILO = """
QWidget { color: #ececee; font-size: 13px; }
QLabel#titulo { font-size: 15px; font-weight: 600; }
QLabel#cinza, QLabel.cinza { color: #8d8d94; font-size: 12px; }
QLabel#grande { font-size: 22px; font-weight: 600; }
QPushButton { background: #1d1d21; border: 1px solid #2a2a30; border-radius: 10px;
              padding: 5px 12px; }
QPushButton:hover { background: #26262c; }
QPushButton:pressed { background: #303038; }
QPushButton#aba { background: transparent; border: none; border-radius: 13px;
                  padding: 5px 14px; color: #a0a0a8; }
QPushButton#aba:checked { background: #f2f2f2; color: #0b0b0c; }
QPushButton#icone { padding: 4px 9px; min-width: 18px; }
QPushButton#perigo:hover { background: #4a1d22; border-color: #6d2a31; }
QPushButton#opcao { border-radius: 12px; padding: 6px 14px; color: #c8c8ce; }
QPushButton#acessorio { border-radius: 12px; padding: 4px; }
QPushButton#acessorio:disabled { background: #121214; border-color: #1c1c20; color: #55555c; }
QPushButton:disabled { color: #5c5c63; }
QLabel#grupo { color: #8d8d94; font-size: 12px; font-weight: 600; padding-top: 4px; }
QSlider::groove:horizontal { height: 6px; background: #2d2d33; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #e9e9ec; border-radius: 3px; }
QSlider::handle:horizontal { background: #f2f2f2; width: 16px; margin: -6px 0; border-radius: 8px; }
QFrame#cartao { background: #17171a; border: 1px solid #232328; border-radius: 14px; }
QListWidget, QTableWidget { background: #141417; border: 1px solid #232328; border-radius: 12px;
                            padding: 4px; outline: none; }
QListWidget::item { padding: 6px 8px; border-radius: 8px; }
QListWidget::item:selected { background: #2a2a31; color: white; }
QHeaderView::section { background: #141417; color: #8d8d94; border: none; padding: 4px; }
QTableWidget { gridline-color: transparent; }
QTableWidget::item { padding: 3px; }
QLineEdit, QSpinBox, QComboBox { background: #1d1d21; border: 1px solid #2f2f36;
                                 border-radius: 9px; padding: 5px 8px; }
QComboBox QAbstractItemView { background: #1d1d21; selection-background-color: #34343c; }
QCheckBox { spacing: 10px; }
QCheckBox::indicator { width: 34px; height: 18px; border-radius: 9px; background: #2d2d33; }
QCheckBox::indicator:checked { background: #e9e9ec; }
QScrollArea { background: transparent; border: none; }
QWidget#corpo { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #34343b; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def _ler_cpu():
    from plataforma import sistema as plat_sistema
    return plat_sistema.cpu_tempos()


def _midia(acao: str):
    """Botões ⏮ ⏯ ⏭: manda para o player sem travar a central."""
    import threading
    from plataforma import audio as plat_audio
    threading.Thread(target=plat_audio.midia, args=(acao,), daemon=True, name="midia").start()


def _rotulo(texto="", nome=None, quebra=False) -> QLabel:
    r = QLabel(texto)
    if nome:
        r.setObjectName(nome)
    r.setWordWrap(quebra)
    return r


class Barra(QWidget):
    """Barrinha arredondada de 0 a 100%."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.valor = 0.0
        self.cor = QColor(236, 236, 238)
        self.setFixedHeight(6)

    def definir(self, valor: float, cor: QColor | None = None):
        self.valor = max(0.0, min(100.0, valor))
        if cor is not None:
            self.cor = cor
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        fundo = QPainterPath()
        fundo.addRoundedRect(r, 3, 3)
        p.fillPath(fundo, QColor(42, 42, 48))
        if self.valor > 0:
            cheio = QPainterPath()
            cheio.addRoundedRect(QRectF(0, 0, max(6.0, r.width() * self.valor / 100), r.height()), 3, 3)
            p.fillPath(cheio, self.cor)
        p.end()


def _rolagem() -> QScrollArea:
    """Área de rolagem com fundo transparente (o painel escuro aparece por trás)."""
    r = QScrollArea()
    r.setWidgetResizable(True)
    r.setFrameShape(QFrame.NoFrame)
    r.viewport().setAutoFillBackground(False)
    r.viewport().setStyleSheet("background: transparent;")
    return r


def _corpo() -> QWidget:
    w = QWidget()
    w.setObjectName("corpo")
    return w


def _cartao() -> QFrame:
    c = QFrame()
    c.setObjectName("cartao")
    return c


def _marcado(botao: QPushButton, sim: bool, estilo: str):
    """Botão de escolha marcado. O :checked da folha de estilo não pinta o fundo dentro dos
    cartões da central (janela translúcida), então o estilo vai direto no botão."""
    botao.setChecked(sim)
    botao.setStyleSheet(estilo if sim else "")


MARCADO_OPCAO = "background: #f2f2f2; color: #0b0b0c; border-color: #f2f2f2;"
MARCADO_ACESSORIO = "QPushButton#acessorio { border: 2px solid #f2f2f2; background: #2a2a31; }"


def _cor_nivel(v: float, amarelo: float, vermelho: float) -> QColor:
    if v >= vermelho:
        return QColor(255, 107, 107)
    if v >= amarelo:
        return QColor(255, 196, 87)
    return QColor(236, 236, 238)


# ======================================================================= abas
class AbaInicio(QWidget):
    def __init__(self, central: "Central"):
        super().__init__()
        self.central = central
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        grade = QHBoxLayout()
        grade.setSpacing(10)
        self.medidores = {}
        for chave, titulo in (("cpu", "Processador"), ("ram", "Memória RAM"), ("temp", "Temperatura")):
            c = _cartao()
            v = QVBoxLayout(c)
            v.setContentsMargins(14, 10, 14, 12)
            v.addWidget(_rotulo(titulo, "cinza"))
            valor = _rotulo("…", "grande")
            v.addWidget(valor)
            barra = Barra()
            v.addWidget(barra)
            grade.addWidget(c)
            self.medidores[chave] = (valor, barra)
        lay.addLayout(grade)

        # música
        c = _cartao()
        h = QHBoxLayout(c)
        h.setContentsMargins(14, 10, 10, 10)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        self.musica_titulo = _rotulo("Nada tocando", "titulo")
        self.musica_artista = _rotulo("", "cinza")
        textos.addWidget(self.musica_titulo)
        textos.addWidget(self.musica_artista)
        h.addLayout(textos, 1)
        for simbolo, comando, dica in (("⏮", "previous", "Anterior"), ("⏯", "play-pause", "Tocar/pausar"),
                                       ("⏭", "next", "Próxima")):
            b = QPushButton(simbolo)
            b.setObjectName("icone")
            b.setToolTip(dica)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=comando: _midia(c))
            h.addWidget(b)
        lay.addWidget(c)

        # últimas ações
        c = _cartao()
        v = QVBoxLayout(c)
        v.setContentsMargins(14, 10, 14, 12)
        v.addWidget(_rotulo("O que eu fiz por último", "cinza"))
        self.acoes = []
        for _ in range(3):
            r = _rotulo("")
            v.addWidget(r)
            self.acoes.append(r)
        lay.addWidget(c)
        lay.addStretch(1)

        self._cpu_antes = _ler_cpu()
        self._relogio = QTimer(self, interval=2000, timeout=self.medir)
        self._relogio.start()
        QTimer.singleShot(300, self.medir)     # primeira leitura de CPU logo depois de abrir
        self.medir(primeira=True)
        self.mostrar_musica(central.ilha._musica if central.ilha else None)
        acoes = dados.ultimas_acoes(3)
        for i, r in enumerate(self.acoes):
            r.setText(acoes[i][0] if i < len(acoes) else ("Nada ainda." if i == 0 else ""))

    def medir(self, primeira: bool = False):
        if not primeira:
            total, ocioso = _ler_cpu()
            t0, o0 = self._cpu_antes
            self._cpu_antes = (total, ocioso)
            dt = total - t0
            cpu = 0.0 if dt <= 0 else 100.0 * (1 - (ocioso - o0) / dt)
            valor, barra = self.medidores["cpu"]
            valor.setText(f"{round(cpu)}%")
            barra.definir(cpu, _cor_nivel(cpu, 60, 85))
        try:
            from executor.ferramentas.sistema import uso_memoria
            mem = uso_memoria()
            valor, barra = self.medidores["ram"]
            valor.setText(f"{mem['porcento']}%")
            valor.setToolTip(f"{mem['usada_gb']} de {mem['total_gb']} GB")
            barra.definir(mem["porcento"], _cor_nivel(mem["porcento"], 75, 90))
        except Exception:
            pass
        graus = dados.temperatura()
        valor, barra = self.medidores["temp"]
        if graus is None:
            valor.setText("—")
        else:
            valor.setText(f"{round(graus)} °C")
            barra.definir(graus, _cor_nivel(graus, 70, 80))

    def mostrar_musica(self, m):
        if not m:
            self.musica_titulo.setText("Nada tocando")
            self.musica_artista.setText("")
            return
        self.musica_titulo.setText(("♪  " if m.get("status") == "Playing" else "⏸  ") + m["titulo"])
        self.musica_artista.setText(m.get("artista") or m.get("player") or "")


class AbaMemoria(QWidget):
    def __init__(self, central: "Central"):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.lista = QListWidget()
        self.lista.setFixedWidth(170)
        lay.addWidget(self.lista)

        direita = QVBoxLayout()
        direita.setSpacing(8)
        self.rolagem = _rolagem()
        self.conteudo = _corpo()
        self.linhas_lay = QVBoxLayout(self.conteudo)
        self.linhas_lay.setContentsMargins(4, 0, 8, 0)
        self.linhas_lay.setSpacing(4)
        self.rolagem.setWidget(self.conteudo)
        direita.addWidget(self.rolagem, 1)
        self.novo = QLineEdit()
        self.novo.setPlaceholderText("Ensinar algo novo neste arquivo… (Enter)")
        self.novo.returnPressed.connect(self._adicionar)
        direita.addWidget(self.novo)
        lay.addLayout(direita, 1)

        self.arquivo = None
        try:
            arquivos = dados.arquivos_memoria()
        except Exception:
            arquivos = []
        for rel in arquivos:
            self.lista.addItem(rel)
        self.lista.currentTextChanged.connect(self.mostrar)
        if arquivos:
            self.lista.setCurrentRow(0)

    def mostrar(self, rel: str):
        self.arquivo = rel
        while self.linhas_lay.count():
            item = self.linhas_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        linhas = dados.linhas_memoria(rel) if rel else []
        fatos = 0
        for i, linha in enumerate(linhas):
            if linha.startswith("# "):
                self.linhas_lay.addWidget(_rotulo(linha[2:], "titulo", quebra=True))
            elif linha.startswith("- "):
                self.linhas_lay.addWidget(self._linha(i, linha))
                fatos += 1
            elif linha.strip():
                self.linhas_lay.addWidget(_rotulo(linha, "cinza", quebra=True))
        if not fatos:
            self.linhas_lay.addWidget(_rotulo("Nada guardado aqui ainda.", "cinza"))
        self.linhas_lay.addStretch(1)

    def _linha(self, indice: int, linha: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 2, 0, 2)
        h.setSpacing(6)
        texto = linha[2:]
        rotulo = _rotulo("•  " + texto, quebra=True)
        rotulo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        h.addWidget(rotulo, 1)
        editar = QPushButton("✎")
        editar.setObjectName("icone")
        editar.setToolTip("Editar")
        apagar = QPushButton("✕")
        apagar.setObjectName("perigo")
        apagar.setToolTip("Apagar esta linha")
        for b in (editar, apagar):
            b.setCursor(Qt.PointingHandCursor)
            h.addWidget(b, 0, Qt.AlignTop)

        def comecar_edicao():
            import re
            campo = QLineEdit(re.sub(r"\s*\(\d{4}-\d{2}-\d{2}\)$", "", texto))
            h.replaceWidget(rotulo, campo)
            rotulo.hide()
            editar.hide()
            campo.setFocus()
            campo.returnPressed.connect(
                lambda: (dados.editar_linha_memoria(self.arquivo, indice, linha, campo.text()),
                         self.mostrar(self.arquivo)))

        def confirmar_apagar():
            if apagar.text() == "✕":
                apagar.setText("Apagar?")     # segundo clique confirma
                QTimer.singleShot(3000, lambda: apagar.setText("✕") if not _morto(apagar) else None)
                return
            dados.apagar_linha_memoria(self.arquivo, indice, linha)
            self.mostrar(self.arquivo)

        editar.clicked.connect(comecar_edicao)
        apagar.clicked.connect(confirmar_apagar)
        return w

    def _adicionar(self):
        if self.arquivo and dados.adicionar_memoria(self.arquivo, self.novo.text()):
            self.novo.clear()
            self.mostrar(self.arquivo)


def _morto(widget) -> bool:
    try:
        widget.objectName()
        return False
    except RuntimeError:
        return True


NOMES_TIPO = {"timer": "⏱  Timer", "alarme": "⏰  Alarme", "lembrete": "🔔  Lembrete",
              "compromisso": "📅  Compromisso"}
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def _quando(ev: dict) -> str:
    agora = time.time()
    falta = ev["quando"] - agora
    if ev["tipo"] == "timer" or 0 <= falta < 3600:
        return "em " + dados.contagem(falta)
    t = time.localtime(ev["quando"])
    hoje = time.localtime(agora)
    if (t.tm_year, t.tm_yday) == (hoje.tm_year, hoje.tm_yday):
        dia = "hoje"
    elif (t.tm_year, t.tm_yday) == (hoje.tm_year, hoje.tm_yday + 1):
        dia = "amanhã"
    else:
        dia = f"{DIAS[t.tm_wday]} {t.tm_mday:02d}/{t.tm_mon:02d}"
    texto = f"{dia} às {t.tm_hour}:{t.tm_min:02d}"
    if ev.get("repetir"):
        dias = [DIAS[int(d)] for d in ev["repetir"].split(",") if d.strip().isdigit()]
        texto += "  ·  repete " + ", ".join(dias)
    return texto


class AbaAgenda(QWidget):
    def __init__(self, central: "Central"):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.rolagem = _rolagem()
        lay.addWidget(self.rolagem)
        self.recarregar()
        if central.ilha is not None:
            central.ilha._sinal_agenda.connect(self.recarregar)

    def recarregar(self):
        conteudo = _corpo()
        v = QVBoxLayout(conteudo)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(8)
        try:
            from tempo import banco
            eventos = banco.pendentes()
        except Exception:
            eventos = []
        for ev in eventos:
            c = _cartao()
            h = QHBoxLayout(c)
            h.setContentsMargins(14, 8, 8, 8)
            textos = QVBoxLayout()
            textos.setSpacing(1)
            titulo = NOMES_TIPO.get(ev["tipo"], ev["tipo"]) + (f"  ·  {ev['texto']}" if ev["texto"] else "")
            textos.addWidget(_rotulo(titulo, "titulo"))
            textos.addWidget(_rotulo(_quando(ev), "cinza"))
            h.addLayout(textos, 1)
            b = QPushButton("Cancelar")
            b.setObjectName("perigo")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=ev["id"]: self.cancelar(i))
            h.addWidget(b)
            v.addWidget(c)
        if not eventos:
            v.addWidget(_rotulo("Nenhum timer, alarme ou lembrete marcado.", "cinza"))
        v.addStretch(1)
        self.rolagem.setWidget(conteudo)
        self.eventos = eventos

    def cancelar(self, id_: int):
        from tempo import banco
        banco.atualizar(id_, estado="cancelado")      # o banco avisa o agendador e a ilha
        self.recarregar()


HUMOR_AMIZADE = {"chateado": "um pouco chateado", "saudade": "com saudade",
                 "muito_feliz": "muito feliz", "feliz": "feliz", "neutro": "tranquilo"}


class BarraNiveis(QWidget):
    """A barra da amizade (0 a 100) com uma marquinha e o nome de cada nível embaixo."""

    COR = QColor(255, 182, 213)

    def __init__(self, pontos: int, niveis: list, parent=None):
        super().__init__(parent)
        self.pontos = pontos
        self.niveis = niveis
        self.setFixedHeight(40)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width() - 2
        barra = QRectF(1, 4, w, 10)
        fundo = QPainterPath()
        fundo.addRoundedRect(barra, 5, 5)
        p.fillPath(fundo, QColor(42, 42, 48))
        if self.pontos > 0:
            cheio = QPainterPath()
            cheio.addRoundedRect(QRectF(1, 4, max(10.0, w * self.pontos / 100), 10), 5, 5)
            p.fillPath(cheio, self.COR)
        fonte = p.font()
        fonte.setPixelSize(10)
        p.setFont(fonte)
        for n, (minimo, nome) in enumerate(self.niveis):
            x = 1 + w * minimo / 100
            chegou = self.pontos >= minimo
            if minimo:
                p.fillRect(QRectF(x - 1, 2, 2, 14), QColor(23, 23, 26))
            p.setPen(QColor("#ececee") if chegou else QColor("#66666d"))
            if n == 0:
                ret, alin = QRectF(x, 20, 90, 16), Qt.AlignLeft
            elif n == len(self.niveis) - 1:
                ret, alin = QRectF(w - 90, 20, 90, 16), Qt.AlignRight
            else:
                ret, alin = QRectF(x - 45, 20, 90, 16), Qt.AlignHCenter
            p.drawText(ret, alin | Qt.AlignVCenter, nome)
        p.end()


class CartaoConquista(QFrame):
    """Uma conquista: medalha colorida quando feita; cadeado e progresso quando falta."""

    def __init__(self, c: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("conquista")
        self.feita = c["feita"]
        self.setStyleSheet("QFrame#conquista { background: %s; border: 1px solid %s; "
                           "border-radius: 12px; }"
                           % (("#221d14", "#4a3b1c") if self.feita else ("#141417", "#222227")))
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 8, 12, 8)
        h.setSpacing(10)
        medalha = QLabel("🏅" if self.feita else "🔒")
        medalha.setFixedWidth(30)
        medalha.setAlignment(Qt.AlignCenter)
        medalha.setStyleSheet("font-size: %dpx; background: transparent;"
                              % (24 if self.feita else 18))
        h.addWidget(medalha)
        v = QVBoxLayout()
        v.setSpacing(2)
        nome = QLabel(c["nome"])
        nome.setStyleSheet("font-weight: 600; background: transparent; color: %s;"
                           % ("#ffe2a8" if self.feita else "#c8c8ce"))
        v.addWidget(nome)
        if self.feita:
            d = c.get("data") or ""
            quando = f"Ganhou em {d[8:10]}/{d[5:7]}/{d[:4]}" if len(d) >= 10 else "Ganhou"
            extra = QLabel(quando)
            extra.setStyleSheet("font-size: 11px; color: #b39a6b; background: transparent;")
            v.addWidget(extra)
        else:
            como = QLabel(c["como"])
            como.setWordWrap(True)
            como.setStyleSheet("font-size: 11px; color: #8d8d94; background: transparent;")
            v.addWidget(como)
            if c["alvo"] > 1:
                linha = QHBoxLayout()
                linha.setSpacing(6)
                barra = Barra()
                barra.setFixedHeight(5)
                barra.definir(100 * c["atual"] / c["alvo"], QColor(140, 140, 150))
                linha.addWidget(barra, 1)
                conta = QLabel(f"{c['atual']}/{c['alvo']}")
                conta.setStyleSheet("font-size: 10px; color: #8d8d94; background: transparent;")
                linha.addWidget(conta)
                v.addLayout(linha)
        h.addLayout(v, 1)


class AbaAmizade(QWidget):
    """A amizade do Atlas com o usuário: lida só ao abrir a aba (nada de polling)."""

    def __init__(self, central: "Central"):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        rolagem = self.rolagem = _rolagem()
        corpo = _corpo()
        v = QVBoxLayout(corpo)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(10)
        try:
            from amizade import amizade
            e = (amizade.atual() or amizade.Amizade()).estado(ultimos=6)
        except Exception:
            log.exception("ler a amizade")
            e = None
        self.estado = e
        if e is None:
            v.addWidget(_rotulo("A amizade não está disponível agora.", "cinza"))
        else:
            v.addWidget(self._topo(e))
            v.addWidget(self._como_ganhar(e))
            v.addWidget(self._conquistas(e))
            v.addWidget(self._visual(e))
            v.addWidget(self._ultimos(e))
        v.addStretch(1)
        rolagem.setWidget(corpo)
        lay.addWidget(rolagem)

    # ---------- topo: a gotinha, o nível e a barra com os níveis
    def _topo(self, e: dict) -> QWidget:
        c = _cartao()
        h = QHBoxLayout(c)
        h.setContentsMargins(14, 12, 16, 12)
        h.setSpacing(14)
        self.gotinha = QLabel()
        self.gotinha.setFixedSize(84, 84)
        self.gotinha.setStyleSheet("background: transparent;")
        h.addWidget(self.gotinha)
        g = QVBoxLayout()
        g.setSpacing(4)
        topo = QHBoxLayout()
        self.nivel = _rotulo(e["nivel"], "grande")
        topo.addWidget(self.nivel, 1)
        self.numero = _rotulo(f"{e['pontos']} de 100 pontos", "cinza")
        topo.addWidget(self.numero, 0, Qt.AlignBottom)
        g.addLayout(topo)
        humor = HUMOR_AMIZADE.get(e["humor"], "tranquilo")
        partes = [f"O Atlas está {humor}."]
        partes.append(f"Faltam {e['faltam']} pontos para {e['proximo']}." if e["proximo"]
                      else "Vocês chegaram no nível máximo!")
        seq = e["sequencia"]
        if seq:
            partes.append(f"🔥 {seq} dia{'s' if seq != 1 else ''} seguido{'s' if seq != 1 else ''}.")
        self.resumo = _rotulo("  ".join(partes), quebra=True)
        self.resumo.setStyleSheet("color: #c8c8ce;")
        g.addWidget(self.resumo)
        self.barra = BarraNiveis(e["pontos"], e.get("niveis") or [])
        g.addWidget(self.barra)
        h.addLayout(g, 1)
        return c

    # ---------- como ganhar pontos (o que já ganhou hoje)
    def _como_ganhar(self, e: dict) -> QWidget:
        c = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.setSpacing(6)
        cab = QHBoxLayout()
        cab.addWidget(_rotulo("Como ganhar pontos", "titulo"), 1)
        cab.addWidget(_rotulo(f"Hoje: +{e['hoje_total']} de +{e['teto_dia']}", "cinza"))
        g.addLayout(cab)
        self.linhas_hoje = {}
        for item in e["hoje"]:
            h = QHBoxLayout()
            completo = item["ganho"] >= item["limite"]
            marca = QLabel("✓" if completo else "•")
            marca.setFixedWidth(16)
            marca.setStyleSheet("color: %s; font-weight: 700;"
                                % ("#8cdca0" if completo else "#5c5c63"))
            h.addWidget(marca)
            nome = QLabel(item["nome"])
            nome.setStyleSheet("color: %s;" % ("#8d8d94" if completo else "#ececee"))
            h.addWidget(nome, 1)
            vale = _rotulo(f"+{item['vale']} cada" if item["limite"] > item["vale"]
                           else f"+{item['vale']}", "cinza")
            h.addWidget(vale)
            conta = _rotulo(f"{item['ganho']}/{item['limite']} hoje", "cinza")
            conta.setFixedWidth(70)
            conta.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            h.addWidget(conta)
            g.addLayout(h)
            self.linhas_hoje[item["tipo"]] = conta
        g.addWidget(_rotulo("Conversar 3 dias seguidos dá bônus. Um dia inteiro sem falar com "
                            "ele faz a amizade cair um pouco.", "cinza", quebra=True))
        return c

    # ---------- conquistas: todas, as feitas primeiro
    def _conquistas(self, e: dict) -> QWidget:
        c = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.setSpacing(8)
        todas = e.get("todas_conquistas") or []
        feitas = sum(1 for x in todas if x["feita"])
        cab = QHBoxLayout()
        cab.addWidget(_rotulo("Conquistas", "titulo"), 1)
        cab.addWidget(_rotulo(f"{feitas} de {len(todas)}", "cinza"))
        g.addLayout(cab)
        # texto com as ganhas (lido por testes e leitores de tela)
        nomes = [x["nome"] for x in todas if x["feita"]]
        self.conquistas = _rotulo(", ".join(nomes) if nomes else "Nenhuma ainda. Bora conversar!",
                                  "cinza", quebra=True)
        self.conquistas.setVisible(not nomes)
        g.addWidget(self.conquistas)
        grade = QGridLayout()
        grade.setSpacing(6)
        self.cartoes_conquista = {}
        ordem = sorted(todas, key=lambda x: (not x["feita"], -(x["atual"] / x["alvo"])))
        for i, x in enumerate(ordem):
            cartao = CartaoConquista(x)
            grade.addWidget(cartao, i // 2, i % 2)
            self.cartoes_conquista[x["chave"]] = cartao
        g.addLayout(grade)
        return c

    # ---------- últimos ganhos e perdas
    def _ultimos(self, e: dict) -> QWidget:
        c = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.addWidget(_rotulo("Últimos ganhos e perdas", "titulo"))
        self.ultimos = []
        from amizade.amizade import NOMES_TIPO
        for ev in e["ultimos"]:
            h = QHBoxLayout()
            pts = int(ev["pontos"])
            sinal = _rotulo(f"{pts:+d}", "titulo")
            sinal.setFixedWidth(34)
            sinal.setStyleSheet("color: %s;" % ("#8cdca0" if pts > 0 else "#ff7878"))
            h.addWidget(sinal)
            texto = NOMES_TIPO.get(ev["tipo"], ev["tipo"])
            if ev["tipo"] in ("saudade", "sequencia") and ev["detalhe"]:
                texto = ev["detalhe"]
            h.addWidget(_rotulo(texto[:1].upper() + texto[1:]), 1)
            data = ev["data"]
            quando = data[11:16] if data.startswith(time.strftime("%Y-%m-%d")) \
                else f"{data[8:10]}/{data[5:7]}"
            h.addWidget(_rotulo(quando, "cinza"))
            g.addLayout(h)
            self.ultimos.append(texto)
        if not e["ultimos"]:
            g.addWidget(_rotulo("Nada ainda.", "cinza"))
        return c

    # ---------- Visual: o acessório da gotinha
    def _visual(self, e: dict) -> QWidget:
        c = self.cartao_visual = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.setSpacing(8)
        g.addWidget(_rotulo("Visual da gotinha", "titulo"))
        self.botoes_acessorio = {}
        self.escolha = preferencias.extra("acessorio") or "auto"
        lista = acessorios_da_amizade(e)
        if lista is None:
            g.addWidget(_rotulo("Os acessórios não estão disponíveis agora.", "cinza"))
            return c
        if self.escolha != "auto" and not any(a["chave"] == self.escolha and a["liberado"]
                                              for a in lista):
            self.escolha = "auto"                    # escolhido antes e não vale mais
        topo = QHBoxLayout()
        topo.setSpacing(14)
        self.previa = QLabel()
        self.previa.setFixedSize(120, 120)
        self.previa.setAlignment(Qt.AlignCenter)
        topo.addWidget(self.previa)
        textos = QVBoxLayout()
        self.nome_visual = _rotulo("", "titulo")
        textos.addWidget(self.nome_visual)
        textos.addWidget(_rotulo("O que a gotinha usa no mapinha e aqui na amizade. Os "
                                 "cinzas se ganham com a amizade: embaixo de cada um diz como.",
                                 "cinza", quebra=True))
        textos.addStretch(1)
        topo.addLayout(textos, 1)
        g.addLayout(topo)

        grade = QGridLayout()
        grade.setSpacing(6)
        itens = [{"chave": "auto", "nome": "Automático", "liberado": True, "falta": ""}] + lista
        self.acessorios = lista
        for i, a in enumerate(itens):
            b = QPushButton()
            b.setObjectName("acessorio")
            b.setCheckable(True)
            b.setFixedSize(124, 92)
            b.setCursor(Qt.PointingHandCursor if a["liberado"] else Qt.ArrowCursor)
            b.setEnabled(a["liberado"])
            caixa = QVBoxLayout(b)
            caixa.setContentsMargins(2, 4, 2, 4)
            caixa.setSpacing(0)
            icone = QLabel()
            icone.setAlignment(Qt.AlignCenter)
            icone.setStyleSheet("background: transparent;")
            icone.setPixmap(previa_gotinha(None if a["chave"] == "auto" else a["chave"], 48,
                                           apagada=not a["liberado"]))
            caixa.addWidget(icone)
            nome = QLabel(a["nome"] if a["liberado"] else "🔒 " + a["falta"])
            nome.setAlignment(Qt.AlignCenter)
            nome.setWordWrap(True)
            nome.setStyleSheet("font-size: 10px; color: %s; background: transparent;"
                               % ("#d6d6da" if a["liberado"] else "#66666d"))
            caixa.addWidget(nome)
            b.setToolTip(a["nome"] if a["liberado"] else f"{a['nome']}: falta {a['falta']}")
            b.clicked.connect(lambda _=False, k=a["chave"]: self.escolher_acessorio(k))
            grade.addWidget(b, i // 4, i % 4)
            self.botoes_acessorio[a["chave"]] = b
        g.addLayout(grade)
        self._mostrar_escolha()
        return c

    def escolher_acessorio(self, chave: str):
        liberados = {a["chave"] for a in getattr(self, "acessorios", []) if a["liberado"]}
        if chave != "auto" and chave not in liberados:
            return
        self.escolha = chave
        preferencias.salvar_extra("acessorio", chave)
        self._mostrar_escolha()

    def _mostrar_escolha(self):
        for k, b in self.botoes_acessorio.items():
            _marcado(b, k == self.escolha, MARCADO_ACESSORIO)
        if self.escolha == "auto":
            liberados = [a["chave"] for a in self.acessorios if a["liberado"]]
            atual = liberados[-1] if liberados else None
            self.nome_visual.setText("Automático" + (" (troca sozinho)" if len(liberados) > 1 else ""))
        else:
            atual = self.escolha
            self.nome_visual.setText(next(a["nome"] for a in self.acessorios
                                          if a["chave"] == self.escolha))
        self.previa.setPixmap(previa_gotinha(atual, 120))
        if hasattr(self, "gotinha"):
            self.gotinha.setPixmap(previa_gotinha(atual, 84))


NOMES_ACESSORIO = {"lacinho": "Lacinho", "bone": "Boné", "cachecol": "Cachecol",
                   "oculos": "Óculos escuros", "cartola": "Cartola", "capinha": "Capinha",
                   "coroinha": "Coroinha"}


def acessorios_da_amizade(e: dict | None) -> list | None:
    """[{"chave", "nome", "liberado", "falta"}] lendo hud/miniapps/mapinha/acessorios.py
    (só leitura). falta = "nível Colega" ou o nome da conquista. None = sem o módulo."""
    try:
        from hud.miniapps.mapinha import acessorios
        from amizade.amizade import NOME_CONQUISTA, nivel_de
    except Exception:
        return None
    e = e or {}
    info = {"pontos": e.get("pontos", 0),
            "conquistas": [c[0] if isinstance(c, (list, tuple)) else c for c in e.get("conquistas") or ()]}
    liberados = set(acessorios.desbloqueados(info))
    saida = []
    for chave, nome, (tipo, valor) in acessorios.ACESSORIOS:
        falta = f"nível {nivel_de(valor)}" if tipo == "pontos" else NOME_CONQUISTA.get(valor, valor)
        saida.append({"chave": chave, "nome": NOMES_ACESSORIO.get(chave, nome.capitalize()),
                      "liberado": chave in liberados, "falta": falta})
    return saida


def previa_gotinha(acessorio: str | None, lado: int = 52, apagada: bool = False) -> QPixmap:
    """A gotinha do mapinha (pixel art, hud/miniapps/mapinha/cena.py) com o acessório,
    inteira e centrada num quadrado de `lado` px (recorta o que foi desenhado e amplia sem
    borrar)."""
    grande = _desenho_gotinha(acessorio)
    caixa = _caixa_visivel(grande)
    saida = QImage(lado, lado, QImage.Format_ARGB32)
    saida.fill(Qt.transparent)
    if caixa is None:
        return QPixmap.fromImage(saida)
    x0, y0, x1, y1 = caixa
    w, h = x1 - x0 + 1, y1 - y0 + 1
    m = max(w, h)
    # ampliação inteira (pixel art nítido), deixando uma folguinha em volta
    m = max(m, _maior_gotinha())               # mesma escala para todas (a cartola é a maior)
    escala = lado * 0.92 / m
    recorte = grande.copy(x0, y0, w, h)
    if apagada:                                   # bloqueado: silhueta cinza
        for y in range(recorte.height()):
            for x in range(recorte.width()):
                c = recorte.pixelColor(x, y)
                if c.alpha():
                    cinza = int(c.lightness() * 0.25 + 45)
                    recorte.setPixelColor(x, y, QColor(cinza, cinza, cinza + 6, 170))
    recorte = recorte.scaled(round(w * escala), round(h * escala), Qt.KeepAspectRatio,
                             Qt.FastTransformation)
    p = QPainter(saida)
    # pés sempre na mesma linha (o chapéu cresce para cima)
    p.drawImage((lado - recorte.width()) // 2, lado - round(lado * 0.04) - recorte.height(), recorte)
    p.end()
    return QPixmap.fromImage(saida)


def _desenho_gotinha(acessorio: str | None) -> QImage:
    grande = QImage(400, 400, QImage.Format_ARGB32)
    grande.fill(Qt.transparent)
    try:
        from hud.miniapps.mapinha import cena
        e = cena.E
        p = QPainter(grande)
        pose = {"x": 200 / e, "y": 320 / e, "dir": 1 if acessorio == "capinha" else 0,
                "pernas": "paradas", "respira": 0, "esticar": 0, "olhar": (0, 0),
                "piscando": False, "estado": "", "sentado": False, "chao": 320 / e,
                "acessorio": acessorio}
        cena.desenhar_boneco(p, pose, cena.PALETAS["conversa"])
        p.end()
    except Exception:
        log.exception("prévia da gotinha")
    return grande


_MAIOR = []


def _maior_gotinha() -> int:
    """O maior lado (em px de tela) da gotinha com qualquer acessório, medido uma vez."""
    if not _MAIOR:
        _MAIOR.append(1)
        try:
            from hud.miniapps.mapinha import acessorios
            maior = 1
            for chave in [None] + [k for k, _n, _r in acessorios.ACESSORIOS]:
                img = _desenho_gotinha(chave)
                c = _caixa_visivel(img)
                if c:
                    maior = max(maior, c[2] - c[0] + 1, c[3] - c[1] + 1)
            _MAIOR[0] = maior
        except Exception:
            log.exception("medir a gotinha")
    return _MAIOR[0]


def _caixa_visivel(img: QImage):
    """(x0, y0, x1, y1) dos pixels não transparentes, ou None."""
    a = img.convertToFormat(QImage.Format_Alpha8)
    w, h, linha = a.width(), a.height(), a.bytesPerLine()
    dados_a = bytes(a.constBits())[: linha * h]
    ys = [y for y in range(h) if any(dados_a[y * linha: y * linha + w])]
    if not ys:
        return None
    xs = [x for x in range(w) if any(dados_a[y * linha + x] for y in ys)]
    return xs[0], ys[0], xs[-1], ys[-1]


class AbaHistorico(QWidget):
    def __init__(self, central: "Central"):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        linhas = dados.auditoria(60)
        t = QTableWidget(len(linhas), 3)
        t.setHorizontalHeaderLabels(["Quando", "O que", "Resultado"])
        t.verticalHeader().hide()
        t.setShowGrid(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.NoSelection)
        t.setFocusPolicy(Qt.NoFocus)
        cab = t.horizontalHeader()
        cab.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        cab.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        cab.setSectionResizeMode(2, QHeaderView.Stretch)
        for i, l in enumerate(linhas):
            quando = (l.get("quando") or "")
            hoje = time.strftime("%Y-%m-%d")
            quando = quando[11:16] if quando.startswith(hoje) else f"{quando[8:10]}/{quando[5:7]} {quando[11:16]}"
            t.setItem(i, 0, QTableWidgetItem(quando))
            t.setItem(i, 1, QTableWidgetItem(l["ferramenta"].replace("_", " ")))
            ok = bool(l.get("ok"))
            item = QTableWidgetItem(("●  " if ok else "✕  ") + (l.get("mensagem") or ""))
            item.setForeground(QColor(140, 220, 160) if ok else QColor(255, 120, 120))
            item.setToolTip(l.get("mensagem") or "")
            t.setItem(i, 2, item)
        if not linhas:
            t.setRowCount(1)
            t.setItem(0, 2, QTableWidgetItem("Nada ainda."))
        self.tabela = t
        lay.addWidget(t)


class AbaAjustes(QWidget):
    def __init__(self, central: "Central"):
        super().__init__()
        self.central = central
        ilha = central.ilha
        self.cfg = ilha.config if ilha is not None else dados.ler_config()   # o mesmo dict
        self.prefs = preferencias.ler()
        rolagem = _rolagem()
        corpo = _corpo()
        v = QVBoxLayout(corpo)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(10)

        # formato, tamanho e lugar
        c = _cartao()
        g = QGridLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.setVerticalSpacing(8)
        g.addWidget(_rotulo("Formato da ilha", "titulo"), 0, 0, 1, 3)
        linha = QHBoxLayout()
        linha.setSpacing(6)
        self.formatos = {}
        for chave in dados.FORMATOS:
            b = QPushButton(dados.NOMES_FORMATO[chave])
            b.setObjectName("opcao")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            _marcado(b, self.cfg.get("formato", "pilula") == chave, MARCADO_OPCAO)
            b.clicked.connect(lambda _=False, k=chave: self._formato(k))
            linha.addWidget(b)
            self.formatos[chave] = b
        linha.addStretch(1)
        g.addLayout(linha, 1, 0, 1, 3)
        g.addWidget(_rotulo("Tamanho"), 2, 0)
        self.tamanho = QSlider(Qt.Horizontal)
        self.tamanho.setRange(round(dados.ESCALA_MIN * 100), round(dados.ESCALA_MAX * 100))
        self.tamanho.setSingleStep(5)
        self.tamanho.setPageStep(10)
        self.tamanho.setValue(round(self.cfg.get("escala", 1.0) * 100))
        self.tamanho.valueChanged.connect(self._tamanho)
        g.addWidget(self.tamanho, 2, 1)
        self.tamanho_txt = _rotulo(f"{self.tamanho.value()}%")
        self.tamanho_txt.setFixedWidth(46)
        g.addWidget(self.tamanho_txt, 2, 2)
        g.addWidget(_rotulo("Lugar"), 3, 0)
        self.lugar = QComboBox()
        for lugar in dados.LUGARES:
            self.lugar.addItem(dados.NOMES_LUGAR[lugar][:1].upper() + dados.NOMES_LUGAR[lugar][1:], lugar)
        tela = ilha._tela if ilha is not None and ilha._tela is not None else QGuiApplication.primaryScreen()
        atual = (ilha.posicao(tela) if ilha is not None else {"lugar": "topo"}).get("lugar", "topo")
        self.lugar.setCurrentIndex(max(0, self.lugar.findData(atual)))
        self.lugar.currentIndexChanged.connect(self._lugar)
        g.addWidget(self.lugar, 3, 1, 1, 2)
        self.transparente = QCheckBox("Ficar transparente quando o mouse passa em cima")
        self.transparente.setChecked(self.cfg.get("transparente_mouse", True))
        self.transparente.toggled.connect(self._transparente)
        g.addWidget(self.transparente, 4, 0, 1, 3)
        g.addWidget(_rotulo("Dica: segure a ilha (ou arraste) para levar ela para qualquer canto; "
                            "Ctrl + rodinha em cima dela muda o tamanho. Por voz: \"Atlas, muda "
                            "a ilha para a carinha\".", "cinza", quebra=True), 5, 0, 1, 3)
        g.setColumnStretch(1, 1)
        v.addWidget(c)

        c = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.addWidget(_rotulo("O que aparece na ilha", "titulo"))
        self.caixas = {}
        for chave, texto in (("estado", "O que estou fazendo (ouvindo, pensando, falando)"),
                             ("acoes", "A última coisa que eu fiz"),
                             ("musica", "A música ou vídeo tocando"),
                             ("timers", "Contagem do próximo timer ou alarme")):
            cx = QCheckBox(texto)
            cx.setChecked(self.cfg["mostrar"].get(chave, True))
            cx.toggled.connect(lambda on, k=chave: self._mostrar(k, on))
            g.addWidget(cx)
            self.caixas[chave] = cx
        v.addWidget(c)

        c = _cartao()
        g = QGridLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.setVerticalSpacing(8)
        g.addWidget(_rotulo("Monitor e tela cheia", "titulo"), 0, 0, 1, 2)
        g.addWidget(_rotulo("Monitor"), 1, 0)
        self.monitor = QComboBox()
        self.monitor.addItem("O principal", "")
        for tela in QGuiApplication.screens():
            gg = tela.geometry()
            self.monitor.addItem(f"{tela.name()}  ({gg.width()}×{gg.height()})", tela.name())
        i = self.monitor.findData(self.cfg.get("monitor", ""))
        self.monitor.setCurrentIndex(max(0, i))
        self.monitor.currentIndexChanged.connect(self._monitor)
        g.addWidget(self.monitor, 1, 1)
        g.addWidget(_rotulo("Distância do topo"), 2, 0)
        self.desloc = QSpinBox()
        self.desloc.setRange(0, 300)
        self.desloc.setSuffix(" px")
        self.desloc.setValue(self.cfg.get("deslocamento", 36))
        self.desloc.valueChanged.connect(self._deslocamento)
        g.addWidget(self.desloc, 2, 1)
        self.fugir = QCheckBox("Sair do monitor que estiver em tela cheia")
        self.fugir.setChecked(self.cfg.get("fugir_tela_cheia", True))
        self.fugir.toggled.connect(self._fugir)
        g.addWidget(self.fugir, 3, 0, 1, 2)
        ligada = central.ilha is not None and central.ilha.tela_cheia is not None \
            and central.ilha.tela_cheia.estado is not None
        self.aviso_ext = _rotulo("Extensão do GNOME: ligada." if ligada else
                                 "Extensão do GNOME não encontrada: rode config/instalar_extensao.sh "
                                 "e entre de novo na sessão.", "cinza", quebra=True)
        g.addWidget(self.aviso_ext, 4, 0, 1, 2)
        v.addWidget(c)

        c = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(14, 10, 14, 12)
        g.addWidget(_rotulo("Atlas", "titulo"))
        self.palavra = QCheckBox("Acordar quando eu disser \"Ei, Atlas\"")
        self.palavra.setChecked(self.prefs["palavra_ativacao"])
        self.palavra.toggled.connect(lambda on: self._prefs(palavra_ativacao=on))
        g.addWidget(self.palavra)
        self.orbe = QCheckBox("Orbe grande durante as conversas")
        self.orbe.setChecked(self.prefs["orbe"] != "nunca")
        self.orbe.toggled.connect(lambda on: self._prefs(orbe="conversa" if on else "nunca"))
        g.addWidget(self.orbe)
        g.addWidget(_rotulo("A tecla Home sempre acorda o Atlas.", "cinza"))
        v.addWidget(c)
        v.addStretch(1)

        rolagem.setWidget(corpo)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(rolagem)

    def _salvar(self):
        dados.salvar_config(self.cfg)
        if self.central.ilha is not None:
            self.central.ilha.aplicar_config(self.cfg)

    def _formato(self, chave: str):
        for k, b in self.formatos.items():
            _marcado(b, k == chave, MARCADO_OPCAO)
        if self.central.ilha is not None:
            self.central.ilha._ao_forma(chave, 0.0)      # anima a troca e salva
        else:
            self.cfg["formato"] = chave
            dados.salvar_config(self.cfg)

    def _tamanho(self, valor: int):
        self.tamanho_txt.setText(f"{valor}%")
        escala = dados.limitar_escala(valor / 100)
        if self.central.ilha is not None:
            self.central.ilha._ao_forma("", escala)
        else:
            self.cfg["escala"] = escala
            dados.salvar_config(self.cfg)

    def _lugar(self, _i):
        lugar = self.lugar.currentData()
        if lugar == "livre":
            return                                       # livre é arrastando
        if self.central.ilha is not None:
            self.central.ilha._ao_lugar(lugar, "")
        else:
            self.cfg.setdefault("posicoes", {})[self.cfg.get("monitor", "")] = {"lugar": lugar}
            dados.salvar_config(self.cfg)

    def _transparente(self, on):
        self.cfg["transparente_mouse"] = bool(on)
        self._salvar()

    def _mostrar(self, chave, on):
        self.cfg["mostrar"][chave] = bool(on)
        self._salvar()

    def _monitor(self, _i):
        self.cfg["monitor"] = self.monitor.currentData() or ""
        self._salvar()

    def _deslocamento(self, valor):
        self.cfg["deslocamento"] = int(valor)
        self._salvar()

    def _fugir(self, on):
        self.cfg["fugir_tela_cheia"] = bool(on)
        self._salvar()

    def _prefs(self, **mudancas):
        self.prefs = preferencias.salvar(**mudancas)
        if self.central.ilha is not None:
            self.central.ilha.preferencias_mudaram.emit(dict(self.prefs))


COR_ESTADO = {"fazendo": "#ffc457", "pronto": "#8cdca0", "esperando": "#ff9f43",
              "erro": "#ff7878", "pasta": "#8d8d94"}


def _data_curta(epoca: float) -> str:
    if not epoca:
        return ""
    t = time.localtime(epoca)
    hoje = time.localtime()
    if (t.tm_year, t.tm_yday) == (hoje.tm_year, hoje.tm_yday):
        return f"hoje {t.tm_hour}:{t.tm_min:02d}"
    if (t.tm_year, t.tm_yday) == (hoje.tm_year, hoje.tm_yday - 1):
        return f"ontem {t.tm_hour}:{t.tm_min:02d}"
    return f"{t.tm_mday:02d}/{t.tm_mon:02d}" + ("" if t.tm_year == hoje.tm_year else f"/{t.tm_year}")


def abrir_com_sistema(caminho: str) -> bool:
    """Abre no programa padrão do sistema, destacado (a central não espera)."""
    from plataforma import sistema as plat_sistema
    return plat_sistema.abrir(caminho) if caminho else False


class AbaTrabalhos(QWidget):
    """Os trabalhos que o Atlas fez com o Claude Code, por matéria/tipo. Lida só ao abrir a aba
    (e no botão de recarregar): nada de polling."""
    abrir = staticmethod(abrir_com_sistema)      # o teste troca para não abrir nada de verdade

    def __init__(self, central: "Central"):
        super().__init__()
        self.central = central
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        topo = QHBoxLayout()
        self.resumo = _rotulo("", "cinza")
        topo.addWidget(self.resumo, 1)
        recarregar = QPushButton("↻")
        recarregar.setObjectName("icone")
        recarregar.setToolTip("Recarregar")
        recarregar.setCursor(Qt.PointingHandCursor)
        recarregar.clicked.connect(self.recarregar)
        topo.addWidget(recarregar)
        lay.addLayout(topo)
        self.rolagem = _rolagem()
        lay.addWidget(self.rolagem, 1)
        self.cartoes = {}
        self.recarregar()

    def recarregar(self):
        try:
            self.itens = dados.trabalhos()
        except Exception:
            self.itens = []
        conteudo = _corpo()
        v = QVBoxLayout(conteudo)
        v.setContentsMargins(0, 0, 6, 0)
        v.setSpacing(8)
        self.cartoes = {}
        for grupo, itens in dados.agrupar_trabalhos(self.itens):
            v.addWidget(_rotulo(f"{grupo}  ·  {len(itens)}", "grupo"))
            for it in itens:
                cartao = self._cartao(it)
                self.cartoes[it["pasta"]] = cartao
                v.addWidget(cartao)
        if not self.itens:
            v.addWidget(_rotulo("Nenhum trabalho ainda. Peça para o Atlas: \"faz um trabalho de "
                                "história sobre…\" e ele abre o Claude Code para fazer.", "cinza",
                                quebra=True))
        v.addStretch(1)
        self.rolagem.setWidget(conteudo)
        fazendo = sum(1 for i in self.itens if i["estado"] == "fazendo")
        esperando = sum(1 for i in self.itens if i["estado"] == "esperando")
        partes = [f"{len(self.itens)} trabalho{'s' if len(self.itens) != 1 else ''}"]
        if fazendo:
            partes.append(f"{fazendo} fazendo")
        if esperando:
            partes.append(f"{esperando} esperando você")
        self.resumo.setText("  ·  ".join(partes))

    def _cartao(self, it: dict) -> QFrame:
        c = _cartao()
        g = QVBoxLayout(c)
        g.setContentsMargins(14, 10, 10, 10)
        g.setSpacing(3)
        cab = QHBoxLayout()
        titulo = _rotulo(it["titulo"], "titulo")
        titulo.setToolTip(it["pasta"])
        cab.addWidget(titulo, 1)
        cor = COR_ESTADO.get(it["estado"], "#8d8d94")
        estado = _rotulo(f"●  {dados.NOMES_ESTADO.get(it['estado'], it['estado'])}")
        estado.setStyleSheet(f"color: {cor}; font-size: 12px;")
        cab.addWidget(estado)
        g.addLayout(cab)
        detalhes = [_data_curta(it["data"])]
        if it["principal"]:
            detalhes.append(Path(it["principal"]).name)
        g.addWidget(_rotulo("  ·  ".join(d for d in detalhes if d), "cinza"))
        texto = it["resumo"]
        if it["estado"] == "esperando" and it.get("precisa"):
            texto = (texto + " Falta: " + it["precisa"]).strip()
        if texto:
            r = _rotulo(texto, quebra=True)
            r.setStyleSheet("color: #c4c4ca; font-size: 12px;")
            g.addWidget(r)

        botoes = QHBoxLayout()
        botoes.setSpacing(6)
        pasta = QPushButton("Abrir pasta")
        pasta.clicked.connect(lambda _=False, p=it["pasta"]: self.abrir(p))
        arquivo = QPushButton("Abrir " + (Path(it["principal"]).suffix.lstrip(".").upper()
                                          if it["principal"] else "arquivo"))
        arquivo.setEnabled(bool(it["principal"]))
        arquivo.setToolTip(it["principal"] or "Ainda não tem PDF, apresentação ou documento")
        arquivo.clicked.connect(lambda _=False, p=it["principal"]: self.abrir(p))
        mudar = QPushButton("Pedir mudança")
        mudar.setEnabled(it["estado"] != "fazendo")
        mudar.setToolTip("Ainda está fazendo; espera terminar" if it["estado"] == "fazendo"
                         else "Manda um pedido para a sessão do Claude que fez este trabalho")
        for b in (pasta, arquivo, mudar):
            b.setCursor(Qt.PointingHandCursor)
            botoes.addWidget(b)
        botoes.addStretch(1)
        g.addLayout(botoes)

        campo = QLineEdit()
        campo.setPlaceholderText("O que mudar? (Enter manda)")
        campo.setMaxLength(400)
        campo.hide()
        aviso = _rotulo("", "cinza", quebra=True)
        aviso.hide()
        g.addWidget(campo)
        g.addWidget(aviso)

        def mostrar_campo():
            campo.setVisible(not campo.isVisible())
            if campo.isVisible():
                campo.setFocus()

        def mandar():
            r = dados.pedir_mudanca(it, campo.text())
            aviso.setText(r["mensagem"])
            aviso.setStyleSheet("color: %s; font-size: 12px;" % ("#8cdca0" if r["ok"] else "#ff7878"))
            aviso.show()
            if r["ok"]:
                campo.clear()
                campo.hide()
                mudar.setEnabled(False)
                estado.setText("●  fazendo")
                estado.setStyleSheet(f"color: {COR_ESTADO['fazendo']}; font-size: 12px;")

        mudar.clicked.connect(mostrar_campo)
        campo.returnPressed.connect(mandar)
        c.campo, c.mandar, c.botao_mudar, c.botao_arquivo, c.aviso = campo, mandar, mudar, arquivo, aviso
        c.botao_pasta, c.estado = pasta, estado
        return c


PAGINAS = [AbaInicio, AbaMemoria, AbaAgenda, AbaAmizade, AbaHistorico, AbaAjustes, AbaTrabalhos]


# ======================================================================= central
class Central(QWidget):
    def __init__(self, ilha=None):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.ilha = ilha
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setStyleSheet(ESTILO)
        self.resize(LARGURA, ALTURA)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 16)
        lay.setSpacing(12)
        abas = QHBoxLayout()
        abas.setSpacing(4)
        self.botoes = []
        for i, nome in enumerate(ABAS):
            b = QPushButton(nome)
            b.setObjectName("aba")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.ir_para(i))
            abas.addWidget(b)
            self.botoes.append(b)
        abas.addStretch(1)
        fechar = QPushButton("✕")
        fechar.setObjectName("aba")
        fechar.setToolTip("Fechar (Esc)")
        fechar.clicked.connect(self.close)
        abas.addWidget(fechar)
        lay.addLayout(abas)

        self.pilha = QStackedWidget()
        lay.addWidget(self.pilha, 1)
        self.paginas = [None] * len(ABAS)        # criadas só quando abertas
        for _ in ABAS:
            self.pilha.addWidget(QWidget())
        self.ir_para(0)

        if ilha is not None and ilha.musica is not None:
            ilha.musica.mudou.connect(self._musica)

        self._anim = QVariantAnimation(self, duration=300, startValue=0.0, endValue=1.0)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._passo)
        self._y_final = 0

    def ir_para(self, i: int):
        if self.paginas[i] is None:
            pagina = PAGINAS[i](self)
            antiga = self.pilha.widget(i)
            self.pilha.insertWidget(i, pagina)
            self.pilha.removeWidget(antiga)
            antiga.deleteLater()
            self.paginas[i] = pagina
        self.pilha.setCurrentIndex(i)
        for j, b in enumerate(self.botoes):
            b.setChecked(j == i)

    def pagina(self, i: int):
        self.ir_para(i)
        return self.paginas[i]

    def _musica(self, m):
        if self.paginas[0] is not None:
            self.paginas[0].mostrar_musica(m)

    # ---------- abrir com um deslize suave a partir da ilha
    def abrir(self):
        if self.ilha is not None and self.ilha.isVisible():
            g = self.ilha.geometry()
            x = g.center().x() - LARGURA // 2
            tela = self.ilha.screen().geometry() if self.ilha.screen() else None
            self._y_final = g.bottom() + 10
            self._desliza = -18                        # desce da ilha
            if tela is not None:
                x = max(tela.left() + 8, min(x, tela.right() - LARGURA - 8))
                if g.center().y() > tela.center().y():  # ilha embaixo: a central sobe dela
                    self._y_final = g.top() - 10 - ALTURA
                    self._desliza = 18
                self._y_final = max(tela.top() + 8, min(self._y_final, tela.bottom() - ALTURA - 8))
        else:
            tela = QGuiApplication.primaryScreen().geometry()
            x = tela.center().x() - LARGURA // 2
            self._y_final = tela.top() + 100
            self._desliza = -18
        self._x = x
        self.move(x, self._y_final + self._desliza)
        self.setWindowOpacity(0.0)
        self.show()
        self._anim.start()

    def _passo(self, v):
        self.move(self._x, int(self._y_final + self._desliza * (1 - v)))
        self.setWindowOpacity(v)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(ev)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        caminho = QPainterPath()
        caminho.addRoundedRect(r, 22, 22)
        p.fillPath(caminho, QColor(10, 10, 12, 250))
        p.setPen(QColor(255, 255, 255, 26))
        p.drawPath(caminho)
        p.end()
