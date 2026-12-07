"""Janela do mapinha: o quadro de 640x360 (mundo de 320x180) escalado sem suavização.

No "vamos conversar" a gotinha joga sozinha um jogo de plataforma (jogo.py + cena_jogo.py);
no modo estudo (Ultron) ela joga a fase de plataforma no tema Ultron (vermelha e séria) e o
jogo pausa nos pontos de questão: a múltipla escolha aparece grande por cima (cena_questao.py).
"Atlas joga" (padrão): a IA anda e o usuário responde falando. "Eu jogo": setas/A-D andam,
espaço/cima pula, X/J/Ctrl espadada, Tab alterna; na questão, 1–4 ou A–D (ou clique) respondem. Apertar uma seta
com o Atlas jogando já passa o controle para o usuário.
"mostra os cards": volta o card simples (boneco passeando + flashcard), sem jogo.
CPU: o QTimer de quadros (18 fps) só roda com a janela à vista; escondida ou minimizada, para.
O painel da amizade é relido a cada 30 s (só com a janela aberta). Nada de Haiku aqui.
"""
from __future__ import annotations

import math
import random
import time
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from hud.miniapps.mapinha import cena, cena_jogo
from hud.miniapps.mapinha.boneco import ALTURA, LARGURA, Boneco
from hud.miniapps.mapinha.jogo import Jogo

FPS = 18
AMIZADE_MS = 30_000


def info_amizade() -> Optional[dict]:
    """{nivel, pontos, humor} da amizade ligada (None se desligada)."""
    try:
        from amizade import amizade
        a = amizade.atual()
        if a is None:
            return None
        e = a.estado(ultimos=0)
        return {"nivel": e["nivel"], "pontos": int(e["pontos"]), "humor": e["humor"],
                "conquistas": tuple(c[0] for c in e.get("conquistas", ()))}
    except Exception:
        return None


class JanelaMapinha(QWidget):
    pediu_fechar = Signal()

    def __init__(self, modo: str = "conversa", escala: int = 3,
                 estado: Callable[[], str] = lambda: "", voz: Callable[[], float] = lambda: 0.0,
                 card: Callable[[], Optional[dict]] = lambda: None, quiz=None,
                 responder: Optional[Callable[[int], object]] = None,
                 trocar_quem: Optional[Callable[[str], object]] = None,
                 cards_visiveis: Callable[[], bool] = lambda: False):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)     # não rouba o foco do jogo
        self.setWindowTitle("Atlas — mapinha")
        self.escala = escala
        self.setFixedSize(LARGURA * escala, ALTURA * escala)
        self.modo = modo
        self._estado = estado          # o núcleo: "ouvindo", "falando"...
        self._voz = voz                # volume da voz do Atlas (0..1)
        self._card = card              # o card do modo estudo (ou None)
        self.quiz = quiz               # quiz.Quiz do ControleModos (estudo)
        self._responder = responder    # índice escolhido (teclado/clique) -> ControleModos
        self._trocar_quem = trocar_quem
        self._cards_visiveis = cards_visiveis
        self.quem = "atlas"            # quem joga no estudo: "atlas" (IA) ou "eu" (teclado)
        self.rets_opcoes: list = []    # onde estão as alternativas na tela (clique)
        self.lado: Optional[str] = None
        self.boneco = Boneco(random.Random(), modo=modo)
        self.jogo: Optional[Jogo] = None           # criado ao entrar no "vamos conversar"
        self.jogo_estudo: Optional[Jogo] = None    # criado ao entrar no estudo (tema Ultron)
        self.pintor = cena_jogo.Pintor()
        self.pintor_estudo = cena_jogo.Pintor()
        self.setFocusPolicy(Qt.StrongFocus)
        if modo == "conversa":
            self.jogo = self._novo_jogo()
        else:
            self.jogo_estudo = self._novo_jogo_estudo()
        self.quadro = cena.novo_quadro()
        self.info = info_amizade()
        self.boca = 0.0
        self._t0 = self._ultimo = time.monotonic()
        self._arrasto: Optional[QPoint] = None
        self.timer = QTimer(self, interval=int(1000 / FPS), timeout=self._tique)
        self.timer.setTimerType(Qt.CoarseTimer)
        self.relogio_amizade = QTimer(self, interval=AMIZADE_MS, timeout=self._ler_amizade)

    @staticmethod
    def _novo_jogo() -> Jogo:
        """O jogo, com o acessório escolhido na central da ilha (lido ao abrir o mapinha)."""
        from hud.miniapps.mapinha.acessorios import preferencia
        jogo = Jogo(random.Random())
        jogo.roupa.escolhido = preferencia()
        return jogo

    def _novo_jogo_estudo(self) -> Jogo:
        """O jogo do modo estudo: Ultron, questões nos checkpoints (mapinha-estudo.json)."""
        jogo = Jogo(random.Random(), estudo=True, quiz=self.quiz)
        jogo.humano = self.quem == "eu"
        return jogo

    # ------------------------------------------------------------------ modo
    def definir_modo(self, modo: str):
        self.modo = modo
        self.boneco.modo = modo
        if modo == "conversa" and self.jogo is None:
            self.jogo = self._novo_jogo()           # continua de onde parou (mapinha.json)
            self.jogo.atualizar_amizade(self.info)
        if modo == "estudo" and self.jogo_estudo is None:
            self.jogo_estudo = self._novo_jogo_estudo()
        self.update()

    def definir_quem(self, quem: str):
        """"atlas" = a IA joga; "eu" = o usuário pelo teclado (a janela pega o foco)."""
        self.quem = "eu" if quem == "eu" else "atlas"
        if self.jogo_estudo is not None:
            self.jogo_estudo.humano = self.quem == "eu"
            for k in self.jogo_estudo.teclas:
                self.jogo_estudo.teclas[k] = False
            self.jogo_estudo.piloto.proxima = self.jogo_estudo.t
        if self.quem == "eu" and self.isVisible():
            self.raise_()
            self.activateWindow()
            self.setFocus()
        self.update()

    def _jogando_estudo(self) -> bool:
        return self.modo == "estudo" and self.jogo_estudo is not None and not self._cards_visiveis()

    # ------------------------------------------------------------------ quadros
    def _ligar(self, sim: bool):
        if sim and not self.timer.isActive():
            self._ultimo = time.monotonic()
            self.timer.start()
            self.relogio_amizade.start()
            self._ler_amizade()
        elif not sim:
            if self.timer.isActive():
                for j in (self.jogo, self.jogo_estudo):
                    if j is not None:
                        j.salvar()                  # guarda fase e moedas ao esconder
            self.timer.stop()
            self.relogio_amizade.stop()

    def _ler_amizade(self):
        self.info = info_amizade()
        if self.jogo is not None:
            self.jogo.atualizar_amizade(self.info)      # acessório novo: "DESBLOQUEOU X!"

    def passo(self, dt: float):
        """Um passo da animação (o teste chama sem timer)."""
        estado = self._estado()
        falando = estado == "falando"
        if self.modo == "conversa" and self.jogo is not None:
            self.jogo.passo(dt, falando=falando)  # falando: o jogo anda mais devagar
        elif self._jogando_estudo():
            self.jogo_estudo.passo(dt, falando=falando and self.quem != "eu")
        else:
            self.boneco.passo(dt, falando=falando)
        if falando:
            t = time.monotonic() - self._t0
            alvo = min(1.0, self._voz() * 1.6) * (0.55 + 0.45 * abs(math.sin(t * 13)))
        else:
            alvo = 0.0
        self.boca += (alvo - self.boca) * 0.6

    def _tique(self):
        agora = time.monotonic()
        self.passo(agora - self._ultimo)
        self._ultimo = agora
        self.update()

    def desenhar_em(self, p: QPainter):
        estudo_jogo = self._jogando_estudo()
        if self.modo == "conversa" and self.jogo is not None:
            self.pintor.desenhar(self.quadro, self.jogo, boca=self.boca, info=self.info,
                                 estado=self._estado())
        elif estudo_jogo:
            placar = dict(self.quiz.placar()) if self.quiz is not None else {}
            placar["quem"] = self.quem
            self.pintor_estudo.desenhar(self.quadro, self.jogo_estudo, boca=self.boca,
                                        info=self.info, estado=self._estado(), placar=placar)
        else:
            cena.desenhar_quadro(self.quadro, self.boneco.pose(), self.modo,
                                 time.monotonic() - self._t0, boca=self.boca, info=self.info,
                                 estado=self._estado())
        p.drawImage(QRectF(0, 0, self.width(), self.height()), self.quadro)   # sem suavização
        ex, ey = self.width() / LARGURA, self.height() / ALTURA   # esticado para encher o monitor
        e = min(ex, ey)
        self.rets_opcoes = []
        if estudo_jogo:
            j = self.jogo_estudo
            if j.questao is not None and j.estado in ("questao", "acertou", "errou"):
                from hud.miniapps.mapinha.cena_questao import desenhar_questao
                q = j.questao.para_dict() if hasattr(j.questao, "para_dict") else dict(j.questao)
                tempo = j.tempo_estado if j.estado == "questao" else 1.0
                saida = max(0.0, (j.tempo_estado - 0.9) / 0.45) if j.estado == "acertou" else 0.0
                if saida < 1.0:
                    rets = desenhar_questao(
                        p, self.width(), self.height(), q,
                        resposta=j.resposta if j.estado != "questao" else None, tempo=tempo,
                        quem=self.quem, numero=q.get("numero", ""), saida=saida)
                    self.rets_opcoes = rets if j.estado == "questao" else []
        elif self.modo == "estudo":
            ret = QRectF(56 * ex, 34 * ey, 208 * ex, 82 * ey)
            cena.desenhar_card(p, ret, self._card(), escala=e)
        # botão de fechar (x em pixel art)
        c = cena.PALETAS["ultron" if self.modo == "estudo" else "conversa"]
        x0, y0 = self.width() - 9 * e, self.height() - 9 * e
        p.fillRect(QRectF(x0, y0, 7 * e, 7 * e), c["painel"])
        for i in range(5):
            p.fillRect(QRectF(x0 + (1 + i) * e, y0 + (1 + i) * e, e, e), c["borda"])
            p.fillRect(QRectF(x0 + (5 - i) * e, y0 + (1 + i) * e, e, e), c["borda"])

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        self.desenhar_em(p)
        p.end()

    # ------------------------------------------------------------------ eventos
    def showEvent(self, ev):
        self._ligar(not self.isMinimized())
        super().showEvent(ev)

    def hideEvent(self, ev):
        self._ligar(False)
        super().hideEvent(ev)

    def changeEvent(self, ev):
        if ev.type() == QEvent.WindowStateChange:
            self._ligar(self.isVisible() and not self.isMinimized())
        super().changeEvent(ev)

    def _no_fechar(self, pos) -> bool:
        e = self.escala
        return pos.x() >= self.width() - 9 * e and pos.y() >= self.height() - 9 * e

    # teclas do estudo: setas/A-D andam, espaço/cima/W pulam, X/J/Ctrl dão espadada;
    # na questão 1–4/A–D respondem
    _MOVER = {Qt.Key_Left: "esq", Qt.Key_Right: "dir", Qt.Key_Space: "pulo", Qt.Key_Up: "pulo",
              Qt.Key_W: "pulo", Qt.Key_A: "esq", Qt.Key_D: "dir", Qt.Key_X: "ataque",
              Qt.Key_J: "ataque", Qt.Key_Control: "ataque"}
    _RESPOSTA = {Qt.Key_1: 0, Qt.Key_2: 1, Qt.Key_3: 2, Qt.Key_4: 3,
                 Qt.Key_A: 0, Qt.Key_B: 1, Qt.Key_C: 2, Qt.Key_D: 3}

    def escolher(self, indice: int) -> bool:
        """O usuário escolheu a alternativa (tecla ou clique). True se havia questão."""
        j = self.jogo_estudo
        if not self._jogando_estudo() or j.estado != "questao" or j.questao is None:
            return False
        if indice >= len(getattr(j.questao, "opcoes", [])):
            return False
        if self._responder is not None:
            self._responder(indice)
        return True

    def keyPressEvent(self, ev):
        if not self._jogando_estudo():
            return super().keyPressEvent(ev)
        k = ev.key()
        j = self.jogo_estudo
        if j.estado == "questao" and k in self._RESPOSTA:
            if not ev.isAutoRepeat():
                self.escolher(self._RESPOSTA[k])
            return
        if k == Qt.Key_Tab:
            if not ev.isAutoRepeat():
                novo = "atlas" if self.quem == "eu" else "eu"
                (self._trocar_quem or self.definir_quem)(novo)
            return
        if k in self._MOVER:
            if self.quem != "eu":                    # mexeu: o controle passa para ele
                (self._trocar_quem or self.definir_quem)("eu")
                if self.quem != "eu":
                    self.definir_quem("eu")
            j.apertar(self._MOVER[k], True)
            return
        super().keyPressEvent(ev)

    def focusNextPrevChild(self, _proximo: bool) -> bool:
        return False                  # o Tab é nosso (alterna quem joga)

    def keyReleaseEvent(self, ev):
        if self._jogando_estudo() and ev.key() in self._MOVER and not ev.isAutoRepeat():
            self.jogo_estudo.apertar(self._MOVER[ev.key()], False)
            return
        super().keyReleaseEvent(ev)

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        if self._no_fechar(ev.position()):
            self.pediu_fechar.emit()
            return
        if self.rets_opcoes:
            from hud.miniapps.mapinha.cena_questao import em_qual
            i = em_qual(self.rets_opcoes, ev.position().x(), ev.position().y())
            if i is not None and self.escolher(i):
                return
        self._arrasto = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, ev):
        if self._arrasto is not None:
            self.move(ev.globalPosition().toPoint() - self._arrasto)

    def mouseReleaseEvent(self, _ev):
        self._arrasto = None

    # ------------------------------------------------------------------ posição
    def posicionar(self, lado: str = "esquerdo", telas: Optional[list] = None,
                   tela_cheia: bool = False):
        """O monitor inteiro do lado pedido, menos a barra do GNOME (telas: os testes trocam)."""
        from hud.miniapps.mapinha.posicao import tela_do_lado
        tela = tela_do_lado(telas if telas is not None else QGuiApplication.screens(), lado) or \
            QGuiApplication.primaryScreen()
        self.lado = lado
        if tela is None:
            return
        g = tela.geometry() if tela_cheia else tela.availableGeometry()
        # o monitor inteiro, menos a barra de cima do GNOME (availableGeometry), sem bordas:
        # o quadro estica um tiquinho na vertical se o monitor não for 16:9 exato
        self.escala = min(g.width() / LARGURA, g.height() / ALTURA)
        from hud.miniapps.mapinha.posicao import ocupar_monitor
        ocupar_monitor(self, g, fixo=not tela_cheia, tela_cheia=tela_cheia)
