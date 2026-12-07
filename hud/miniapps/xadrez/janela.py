"""Janela do tabuleiro (PySide6 + QPainter, sem WebEngine).

Leve: só redesenha quando algo muda. A única animação é o lance do Atlas: o bonequinho
(a gotinha da ilha) entra pela borda, desliza até a peça, leva a peça até a casa e sai.
O QTimer de quadros só roda enquanto essa animação acontece (~2,5 s); parado = zero CPU.
Sem borda, fundo escuro, cores do Atlas (âmbar/ouro/núcleo), fica num canto da tela e
não rouba o foco. Joga-se com o mouse (clica na peça e depois na casa).

Thread-safe: atualizar(), animar_lance(), mostrar_mensagem() e pensar() podem ser chamados
de qualquer thread (emitem sinais; o Qt entrega na thread da tela). atualizar() e
animar_lance() levam um RETRATO da partida tirado na hora da chamada: a tela nunca copia
o tabuleiro "atrasada" e não mostra o lance do Atlas antes da animação.
"""
from __future__ import annotations

import itertools
import math
import time
from dataclasses import dataclass
from typing import Optional

import chess
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen,
                           QRadialGradient, QTransform)
from PySide6.QtWidgets import QWidget

from hud.ilha import rosto

# cores do Atlas
AMBAR = QColor("#F29A1E")
OURO = QColor("#E8B14A")
NUCLEO = QColor("#FFF0C8")
FUNDO = QColor("#0F0B07")
CASA_CLARA = QColor("#C9A46C")
CASA_ESCURA = QColor("#6B4723")
PECA_BRANCA = QColor("#FFF0C8")
CONTORNO_BRANCA = QColor("#2A1A08")
PECA_PRETA = QColor("#1E140A")
CONTORNO_PRETA = QColor("#E8B14A")

# símbolos cheios (mesmo desenho para os dois lados; a cor vem do preenchimento)
SIMBOLO = {chess.KING: "♚", chess.QUEEN: "♛", chess.ROOK: "♜",
           chess.BISHOP: "♝", chess.KNIGHT: "♞", chess.PAWN: "♟"}
ALTURA_PECA = {chess.KING: 0.80, chess.QUEEN: 0.76, chess.ROOK: 0.70,
               chess.BISHOP: 0.76, chess.KNIGHT: 0.72, chess.PAWN: 0.62}
PROMOCOES = [chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT]

QUADRO_MS = 33           # 30 fps, só durante a animação do lance
ERGUER = 0.32            # quanto a peça sobe quando o bonequinho pega (em casas)
CABECA = 0.46            # o bonequinho fica esta distância abaixo da peça que carrega (casas)
CORPO = 0.72             # largura do corpo do bonequinho (casas)


_numero_retrato = itertools.count(1)


def retrato_da_partida(partida) -> dict:
    """Foto do que a tela mostra, tirada sob a trava da partida (qualquer thread).

    `seq` cresce a cada foto: a tela sabe qual é a mais nova se chegarem fora de hora.
    """
    with partida.trava:
        return {"board": partida.board.copy(), "status": partida.frase_estado(),
                "nivel": partida.nivel, "terminou": partida.terminou,
                "seq": next(_numero_retrato)}


# ---------------------------------------------------------------- roteiro do lance
def _centro(casa: int) -> tuple[float, float]:
    """Centro da casa no espaço do tabuleiro: x = coluna (a=0), y = fileira (1=0)."""
    return (chess.square_file(casa) + 0.5, chess.square_rank(casa) + 0.5)


def _dist(a, b) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _limitar(v, baixo, alto):
    return max(baixo, min(alto, v))


def _quique(u: float) -> float:
    """Altura da peça descendo: chega no chão na metade, dá um quiquezinho e assenta."""
    if u <= 0:
        return 1.0
    if u >= 1:
        return 0.0
    if u < 0.5:
        return 1.0 - rosto.suave(u / 0.5)
    v = min(1.0, (u - 0.5) / 0.5)
    return 0.24 * math.sin(math.pi * v) * (1 - 0.35 * v)


@dataclass
class Trecho:
    tipo: str                      # entrar, ir, pegar, levar, soltar, sair
    inicio: float
    dur: float
    de: tuple                      # posição do bonequinho no começo (espaço do tabuleiro)
    para: tuple                    # e no fim
    carrego: int = -1              # qual peça (índice em RoteiroLance.carregos)
    olhar: Optional[tuple] = None  # ponto para onde ele olha

    @property
    def fim(self) -> float:
        return self.inicio + self.dur

    def progresso(self, t: float) -> float:
        return _limitar((t - self.inicio) / self.dur, 0.0, 1.0) if self.dur > 0 else 1.0


EXPRESSAO_TRECHO = {"entrar": "feliz", "ir": "neutro", "pegar": "surpreso",
                    "levar": "feliz", "soltar": "muito_feliz", "sair": "feliz"}
FORCA_TRECHO = {"entrar": 0.9, "ir": 0.45, "pegar": 0.9, "levar": 0.5, "soltar": 1.0,
                "sair": 0.5}


class RoteiroLance:
    """A animação de um lance do Atlas, só com contas (sem Qt, sem relógio).

    quadro(t) diz, no tempo t (s), onde está o bonequinho, que cara ele faz, quais casas do
    tabuleiro "de antes" não se desenham e quais peças andam por cima. Assim o teste avança
    o tempo na mão. Roque leva o rei e depois a torre; en passant tira o peão do lado;
    promoção troca o peão pela peça nova quando ela toca a casa.
    """

    def __init__(self, antes: chess.Board, mv: chess.Move, de_baixo: bool = chess.WHITE):
        self.mv = mv
        self.cor = antes.turn
        self.de_baixo = de_baixo
        peca = antes.piece_at(mv.from_square)
        if peca is None:
            raise ValueError("não tem peça na casa de saída")
        self.carregos = [{"de": mv.from_square, "para": mv.to_square, "tipo": peca.piece_type,
                          "cor": peca.color, "final": mv.promotion or peca.piece_type}]
        if antes.is_castling(mv):
            fileira = chess.square_rank(mv.from_square)
            if antes.is_kingside_castling(mv):
                t_de, t_para = chess.square(7, fileira), chess.square(5, fileira)
            else:
                t_de, t_para = chess.square(0, fileira), chess.square(3, fileira)
            self.carregos.append({"de": t_de, "para": t_para, "tipo": chess.ROOK,
                                  "cor": peca.color, "final": chess.ROOK})
        self.captura = None
        if antes.is_capture(mv):
            casa = mv.to_square
            if antes.is_en_passant(mv):
                casa = chess.square(chess.square_file(mv.to_square),
                                    chess.square_rank(mv.from_square))
            comida = antes.piece_at(casa)
            if comida is not None:
                lado = chess.square_file(mv.to_square) - chess.square_file(mv.from_square)
                self.captura = {"casa": casa, "tipo": comida.piece_type, "cor": comida.color,
                                "lado": 1.0 if lado >= 0 else -1.0}
        self._montar()

    # ---------------------------------------------------------------- tempo
    def _borda(self, casa: int) -> tuple[float, float]:
        """Ponto fora do tabuleiro, do lado do Atlas, na coluna da casa."""
        em_cima = self.de_baixo != self.cor
        # linha na tela (0 = topo, 8 = base); o corpo fica CABECA abaixo deste ponto
        lin = -(CABECA + 0.30) if em_cima else 8 - (CABECA - 0.30)
        y = 8 - lin if self.de_baixo == chess.WHITE else lin
        return (chess.square_file(casa) + 0.5, y)

    def _montar(self):
        self.trechos: list[Trecho] = []
        estado = {"t": 0.0, "pos": self._borda(self.carregos[0]["de"])}

        def por(tipo, dur, para, carrego=-1, olhar=None):
            self.trechos.append(Trecho(tipo, estado["t"], dur, estado["pos"], para, carrego,
                                       olhar))
            estado["t"] += dur
            estado["pos"] = para

        por("entrar", 0.34, estado["pos"], olhar=_centro(self.carregos[0]["de"]))
        for i, c in enumerate(self.carregos):
            segunda = i > 0                           # a torre do roque vai mais ligeira
            alvo, destino = _centro(c["de"]), _centro(c["para"])
            por("ir", _limitar(0.28 + 0.09 * _dist(estado["pos"], alvo), 0.3, 0.75), alvo,
                olhar=alvo)
            por("pegar", 0.28 if segunda else 0.34, alvo, i, olhar=destino)
            por("levar", _limitar(0.40 + 0.11 * _dist(alvo, destino), 0.5, 1.0), destino, i,
                olhar=destino)
            por("soltar", 0.32 if segunda else 0.38, destino, i)
        fora = self._borda(self.carregos[-1]["para"])
        por("sair", _limitar(0.32 + 0.06 * _dist(estado["pos"], fora), 0.42, 0.7), fora)
        self.duracao = estado["t"]
        self._da_peca: dict[int, dict[str, Trecho]] = {}
        for tr in self.trechos:
            if tr.carrego >= 0:
                self._da_peca.setdefault(tr.carrego, {})[tr.tipo] = tr
        if self.captura is not None:
            self.captura["inicio"] = self._da_peca[0]["pegar"].inicio + 0.10
            self.captura["dur"] = 0.5

    def trecho_em(self, t: float) -> Trecho:
        atual = self.trechos[0]
        for tr in self.trechos:
            if tr.inicio <= t:
                atual = tr
        return atual

    def _posicao(self, t: float) -> tuple[float, float]:
        tr = self.trecho_em(t)
        f = rosto.suave(tr.progresso(t)) if tr.tipo in ("ir", "levar", "sair") else 1.0
        return (tr.de[0] + (tr.para[0] - tr.de[0]) * f, tr.de[1] + (tr.para[1] - tr.de[1]) * f)

    # ---------------------------------------------------------------- quadro
    def quadro(self, t: float) -> dict:
        t = _limitar(t, 0.0, self.duracao)
        tr = self.trecho_em(t)
        u = tr.progresso(t)
        x, y = self._posicao(t)
        dt = min(t, 0.03)
        if dt > 0:
            x0, y0 = self._posicao(t - dt)
            vel = ((x - x0) / dt, (y - y0) / dt)
        else:
            vel = (0.0, 0.0)

        # tamanho e transparência: nasce da borda e some nela
        escala, opac = 1.0, 1.0
        if tr.tipo == "entrar":
            escala = 0.25 + 0.75 * rosto.mola(u)
            opac = rosto.suave(min(1.0, u * 2.2))
        elif tr.tipo == "sair" and u > 0.5:
            v = (u - 0.5) / 0.5
            escala = 1.0 - 0.75 * rosto.suave(v)
            opac = 1.0 - rosto.suave(v)

        # cara: cada trecho troca de expressão boiando (como na ilha) e dá um impulso no líquido
        i = self.trechos.index(tr)
        anterior = EXPRESSAO_TRECHO[self.trechos[i - 1].tipo] if i > 0 else "neutro"
        q = rosto.misturar_boiando(rosto.parametros(anterior),
                                   rosto.parametros(EXPRESSAO_TRECHO[tr.tipo]), t - tr.inicio)
        q["impulsos"] = tuple((t - outro.inicio, 101 + 37 * k, FORCA_TRECHO[outro.tipo])
                              for k, outro in enumerate(self.trechos)
                              if 0 <= t - outro.inicio < rosto.DURACAO)
        q["agito"] = _limitar(0.35 + 0.35 * math.hypot(*vel), 0.0, 1.0)
        q["fase"] = t
        olhar = None
        if tr.olhar is not None:
            olhar = (tr.olhar[0] - x, tr.olhar[1] - y)
            if math.hypot(*olhar) < 0.15:
                olhar = None

        ocultas: set[int] = set()
        pecas: list[dict] = []
        # peça comida: pulinho para fora e some, antes da outra chegar
        cap = self.captura
        if cap is not None and t >= cap["inicio"]:
            ocultas.add(cap["casa"])
            v = (t - cap["inicio"]) / cap["dur"]
            if v < 1.0:
                cx, cy = _centro(cap["casa"])
                pecas.append({"tipo": cap["tipo"], "cor": cap["cor"], "comida": True,
                              "x": cx + cap["lado"] * 0.6 * v, "y": cy,
                              "alto": 1.5 * math.sin(math.pi * min(1.0, v * 1.1)),
                              "escala": 1.0 - 0.45 * v, "opac": 1.0 - v * v,
                              "giro": cap["lado"] * 50 * v})
        # peças carregadas
        for k, c in enumerate(self.carregos):
            trs = self._da_peca[k]
            pegar, levar, soltar = trs["pegar"], trs["levar"], trs["soltar"]
            if t < pegar.inicio:
                continue
            ocultas.add(c["de"])
            tipo = c["tipo"]
            escala_peca = 1.0
            if t < levar.inicio:
                alto = rosto.mola(pegar.progresso(t))
                px, py = _centro(c["de"])
            elif t < soltar.inicio:
                alto = 1.0
                px, py = x, y
            else:
                alto = _quique(soltar.progresso(t))
                px, py = _centro(c["para"])
                toque = soltar.inicio + 0.5 * soltar.dur
                if t >= toque:
                    tipo = c["final"]
                    if c["final"] != c["tipo"]:          # promoção: a peça nova "estoura"
                        w = _limitar((t - toque) / 0.3, 0.0, 1.0)
                        escala_peca = 1.0 + 0.3 * math.sin(math.pi * w)
            pecas.append({"tipo": tipo, "cor": c["cor"], "comida": False, "x": px, "y": py,
                          "alto": max(0.0, alto), "escala": escala_peca, "opac": 1.0,
                          "giro": 0.0})

        return {"t": t, "trecho": tr.tipo, "terminou": t >= self.duracao,
                "boneco": {"x": x, "y": y, "vel": vel, "escala": escala,
                           "opac": 0.0 if t >= self.duracao else opac,
                           "rosto": q, "olhar": olhar},
                "ocultas": ocultas, "pecas": pecas}


class JanelaXadrez(QWidget):
    lance_mouse = Signal(str)          # UCI do lance feito com o mouse
    pediu_fechar = Signal()            # clicou no ✕
    animacao_terminou = Signal()
    _sinal_atualizar = Signal(object)
    _sinal_animar = Signal(object)
    _sinal_mensagem = Signal(str)
    _sinal_pensando = Signal(bool)

    CASA = 56
    MARGEM = 14
    TOPO = 38
    BASE = 58

    def __init__(self, partida=None, casa: int = 56):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWindowTitle("Atlas — Xadrez")
        self.CASA = casa
        self.grande = False
        lado = 8 * casa
        self.setFixedSize(lado + 2 * self.MARGEM, self.TOPO + lado + self.BASE)

        self.partida = None
        self.board = chess.Board()             # cópia para desenhar (não segura a trava)
        self.de_baixo = chess.WHITE            # cor que fica embaixo
        self.selecionada: Optional[int] = None
        self.destinos: set[int] = set()
        self.promocao: Optional[tuple[int, int]] = None
        self.pensando = False
        self.mensagem = ""
        self.status = ""
        self.rodape = ""
        self.terminou = False
        self._arrasto: Optional[QPoint] = None
        self._caminhos: dict = {}

        # animação do lance do Atlas (o timer só roda enquanto ela acontece)
        self.relogio = time.monotonic          # o teste troca por um relógio de mentira
        self._anim: Optional[RoteiroLance] = None
        self._anim_inicio = 0.0
        self._fila: list = []                  # lances que chegaram durante uma animação
        self._pendente: Optional[dict] = None  # retrato para mostrar quando a animação acabar
        self._timer = QTimer(self)
        self._timer.setInterval(QUADRO_MS)
        self._timer.timeout.connect(self.avancar_animacao)

        self._sinal_atualizar.connect(self._ao_atualizar)
        self._sinal_animar.connect(self._ao_animar)
        self._sinal_mensagem.connect(self._ao_mensagem)
        self._sinal_pensando.connect(self.definir_pensando)
        if partida is not None:
            self.definir_partida(partida)

    # ------------------------------------------------------------ API (qualquer thread)
    def atualizar(self, retrato: Optional[dict] = None):
        """Mostra a partida. Sem retrato, tira um agora (na thread de quem chamou)."""
        if retrato is None and self.partida is not None:
            retrato = retrato_da_partida(self.partida)
        self._sinal_atualizar.emit(retrato)

    def animar_lance(self, antes: chess.Board, uci: str, depois: Optional[dict] = None):
        """O Atlas jogou `uci` a partir de `antes`: anima o bonequinho levando a peça.

        O lance já está feito na Partida; isto é só visual. Durante a animação o tabuleiro
        mostra `antes` e o mouse não mexe nas peças; no fim mostra `depois` (retrato).
        """
        self._sinal_animar.emit((antes.copy(), uci, depois))

    def mostrar_mensagem(self, texto: str):
        self._sinal_mensagem.emit(texto or "")

    def pensar(self, sim: bool):
        """Liga/desliga o aviso 'Atlas pensando…' (e bloqueia o mouse enquanto isso)."""
        self._sinal_pensando.emit(bool(sim))

    # ------------------------------------------------------------ API (thread da tela)
    def definir_partida(self, partida, retrato: Optional[dict] = None):
        self._parar_animacao()
        self.partida = partida
        self.de_baixo = partida.cor_humano
        self.mensagem = ""
        self._limpar_selecao()
        self._ao_atualizar(retrato)

    def virar(self):
        self.de_baixo = not self.de_baixo
        self.update()

    @classmethod
    def casa_para_tela(cls, lado: str = "direito") -> int:
        """Tamanho da casa para o tabuleiro ocupar a altura do monitor (modo festa)."""
        from hud.miniapps.mapinha.posicao import tela_do_lado
        tela = tela_do_lado(QGuiApplication.screens(), lado) or QGuiApplication.primaryScreen()
        if tela is None:
            return 56
        g = tela.geometry()
        return max(56, int((g.height() - cls.TOPO - cls.BASE - 60) / 8))

    def posicionar_no_meio(self, lado: str = "direito"):
        """No meio do monitor da festa (por cima da tela cheia dos jogos)."""
        from hud.miniapps.mapinha.posicao import tela_do_lado
        tela = tela_do_lado(QGuiApplication.screens(), lado) or QGuiApplication.primaryScreen()
        if tela is None:
            return
        g = tela.geometry()
        self.move(g.center().x() - self.width() // 2, g.center().y() - self.height() // 2)

    def posicionar_no_canto(self, margem: int = 24):
        tela = QGuiApplication.primaryScreen()
        if tela is None:
            return
        g = tela.availableGeometry()
        # canto inferior esquerdo (o orbe fica no direito)
        self.move(g.left() + margem, g.bottom() - self.height() - margem)

    def _ao_atualizar(self, retrato: Optional[dict] = None):
        if retrato is None and self.partida is not None:
            retrato = retrato_da_partida(self.partida)
        if self._anim is not None:
            # a animação ainda mostra a posição de antes: guarda para o fim
            self._guardar_pendente(retrato)
            return
        if retrato is not None:
            self.board = retrato["board"].copy()
            self.status = retrato["status"]
            self.terminou = retrato["terminou"]
            nivel = {"facil": "fácil", "medio": "médio", "dificil": "difícil"}[retrato["nivel"]]
            self.rodape = f"nível {nivel}"
        if self.selecionada is not None and self.board.piece_at(self.selecionada) is None:
            self._limpar_selecao()
        self.update()

    # ------------------------------------------------------------ animação do lance
    @property
    def animando(self) -> bool:
        return self._anim is not None

    def _guardar_pendente(self, retrato: Optional[dict]):
        if retrato is None:
            return
        if self._pendente is None or retrato.get("seq", 0) >= self._pendente.get("seq", 0):
            self._pendente = retrato

    def _ao_animar(self, pacote):
        if self._anim is not None:
            self._fila.append(pacote)
            return
        self._comecar_animacao(pacote)

    def _comecar_animacao(self, pacote):
        antes, uci, depois = pacote
        try:
            mv = chess.Move.from_uci(uci)
            if mv not in antes.legal_moves:
                raise ValueError(uci)
            roteiro = RoteiroLance(antes, mv, self.de_baixo)
        except ValueError:
            self._ao_atualizar(depois)          # lance estranho: mostra direto, sem animar
            return
        self._limpar_selecao()
        self.board = antes.copy()
        self._anim = roteiro
        self._anim_inicio = self.relogio()
        self._pendente = depois
        self._timer.start()
        self.update()

    def tempo_animacao(self) -> float:
        return self.relogio() - self._anim_inicio if self._anim is not None else 0.0

    def avancar_animacao(self):
        """Um quadro (o QTimer chama; o teste chama na mão com o relógio de mentira)."""
        if self._anim is None:
            self._timer.stop()
            return
        if self.tempo_animacao() >= self._anim.duracao:
            self._terminar_animacao()
        else:
            self.update()

    def _terminar_animacao(self):
        self._anim = None
        retrato, self._pendente = self._pendente, None
        if self._fila:
            self._comecar_animacao(self._fila.pop(0))
            self._guardar_pendente(retrato)     # fica o retrato mais novo
            return
        self._timer.stop()
        self._ao_atualizar(retrato)
        self.animacao_terminou.emit()

    def hideEvent(self, ev):
        # escondida não anima: pula para a posição nova e solta o timer
        if self._anim is not None:
            retrato = self._pendente
            self._parar_animacao()
            self._ao_atualizar(retrato)
        super().hideEvent(ev)

    def _parar_animacao(self):
        self._timer.stop()
        self._anim = None
        self._fila.clear()
        self._pendente = None

    def _ao_mensagem(self, texto: str):
        self.mensagem = texto
        self.update()

    def definir_pensando(self, sim: bool):
        self.pensando = sim
        self.update()

    # ------------------------------------------------------------ geometria
    def _origem(self) -> QPointF:
        return QPointF(self.MARGEM, self.TOPO)

    def _ret_casa(self, casa: int) -> QRectF:
        f, r = chess.square_file(casa), chess.square_rank(casa)
        if self.de_baixo == chess.WHITE:
            col, lin = f, 7 - r
        else:
            col, lin = 7 - f, r
        o = self._origem()
        return QRectF(o.x() + col * self.CASA, o.y() + lin * self.CASA, self.CASA, self.CASA)

    def _casa_em(self, pos) -> Optional[int]:
        o = self._origem()
        col = int((pos.x() - o.x()) // self.CASA)
        lin = int((pos.y() - o.y()) // self.CASA)
        if not (0 <= col < 8 and 0 <= lin < 8) or pos.x() < o.x() or pos.y() < o.y():
            return None
        if self.de_baixo == chess.WHITE:
            return chess.square(col, 7 - lin)
        return chess.square(7 - col, lin)

    def _botoes(self):
        w = self.width()
        return {"fechar": QRectF(w - self.MARGEM - 26, 7, 26, 24),
                "virar": QRectF(w - self.MARGEM - 58, 7, 26, 24)}

    # ------------------------------------------------------------ desenho
    def _caminho_peca(self, tipo: int) -> QPainterPath:
        """Contorno do símbolo, centralizado em (0,0). Guardado em cache."""
        if tipo not in self._caminhos:
            fonte = QFont("DejaVu Sans")
            fonte.setPixelSize(int(self.CASA * 0.80))
            cam = QPainterPath()
            cam.addText(0, 0, fonte, SIMBOLO[tipo])
            r = cam.boundingRect()
            cam.translate(-r.center().x(), -r.center().y())
            # todas as peças com altura parecida (os símbolos da fonte variam muito)
            escala = self.CASA * ALTURA_PECA[tipo] / max(r.height(), 1.0)
            cam = QTransform.fromScale(escala, escala).map(cam)
            self._caminhos[tipo] = cam
        return self._caminhos[tipo]

    def _desenhar_peca(self, p: QPainter, tipo: int, cor: bool, centro: QPointF,
                       escala: float = 1.0, opac: float = 1.0, giro: float = 0.0):
        p.save()
        p.setOpacity(opac)
        p.translate(centro)
        if giro:
            p.rotate(giro)
        if escala != 1.0:
            p.scale(escala, escala)
        if cor == chess.WHITE:
            p.setPen(QPen(CONTORNO_BRANCA, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(PECA_BRANCA)
        else:
            p.setPen(QPen(CONTORNO_PRETA, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(PECA_PRETA)
        p.drawPath(self._caminho_peca(tipo))
        p.restore()

    # ------------------------------------------------------------ desenho da animação
    def _ponto(self, x: float, y: float) -> QPointF:
        """Ponto do espaço do tabuleiro (x = coluna, y = fileira, em casas) → pixel."""
        if self.de_baixo == chess.WHITE:
            col, lin = x, 8 - y
        else:
            col, lin = 8 - x, y
        o = self._origem()
        return QPointF(o.x() + col * self.CASA, o.y() + lin * self.CASA)

    def _na_tela(self, vx: float, vy: float) -> tuple[float, float]:
        """Direção do espaço do tabuleiro → direção na tela (y para baixo)."""
        return (vx, -vy) if self.de_baixo == chess.WHITE else (-vx, vy)

    def _desenhar_animacao(self, p: QPainter, quadro: dict):
        C = self.CASA
        pecas = quadro["pecas"]
        # sombras no chão das peças erguidas
        for pc in pecas:
            if pc["alto"] > 0.02 and pc["opac"] > 0.02:
                chao = self._ponto(pc["x"], pc["y"]) + QPointF(0, C * 0.30)
                a = min(1.0, pc["alto"]) * pc["opac"]
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(15, 8, 2, int(110 * a)))
                largura = C * 0.30 * (1.0 - 0.25 * min(1.0, pc["alto"]))
                p.drawEllipse(chao, largura, C * 0.09)
        # a peça comida pula para fora atrás do bonequinho
        for pc in pecas:
            if pc["comida"]:
                self._desenhar_peca_animada(p, pc)
        self._desenhar_boneco(p, quadro["boneco"])
        for pc in pecas:
            if not pc["comida"]:
                self._desenhar_peca_animada(p, pc)

    def _desenhar_peca_animada(self, p: QPainter, pc: dict):
        centro = self._ponto(pc["x"], pc["y"]) - QPointF(0, self.CASA * ERGUER * pc["alto"])
        self._desenhar_peca(p, pc["tipo"], pc["cor"], centro, pc["escala"], pc["opac"],
                            pc["giro"])

    def _desenhar_boneco(self, p: QPainter, bon: dict):
        if bon["opac"] <= 0.01:
            return
        C = self.CASA
        centro = self._ponto(bon["x"], bon["y"]) + QPointF(0, C * CABECA)
        largura = C * CORPO * bon["escala"]
        s = largura / (2 * rosto.RX)
        caixa = rosto.CAIXA
        ret = QRectF(0, 0, caixa.width() * s, caixa.height() * s)
        ret.moveCenter(centro + QPointF((caixa.center().x() - rosto.CENTRO.x()) * s,
                                        (caixa.center().y() - rosto.CENTRO.y()) * s))
        q = dict(bon["rosto"])
        if bon["olhar"] is not None:
            ox, oy = self._na_tela(*bon["olhar"])
            n = math.hypot(ox, oy) or 1.0
            q["olhar_x"], q["olhar_y"] = 0.95 * ox / n, 0.8 * oy / n
        vx, vy = self._na_tela(*bon["vel"])
        rapidez = math.hypot(vx, vy)

        p.save()
        # sombrinha no chão
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(10, 6, 2, int(70 * bon["opac"])))
        p.drawEllipse(centro + QPointF(0, largura * 0.48), largura * 0.42, largura * 0.11)
        # gotinhas que ficam para trás quando ele corre (líquido)
        if rapidez > 0.6:
            dx, dy = -vx / rapidez, -vy / rapidez
            forca = min(1.0, (rapidez - 0.6) / 2.5)
            for k, (dist, raio) in enumerate(((0.62, 0.075), (0.86, 0.05), (1.06, 0.032))):
                g = centro + QPointF(dx * largura * dist, dy * largura * dist + largura * 0.12)
                p.setBrush(QColor(250, 250, 252, int(220 * forca * bon["opac"] * (1 - 0.25 * k))))
                p.drawEllipse(g, largura * raio, largura * raio)
        # estica na direção em que anda e afina do lado (gota escorrendo)
        if rapidez > 0.05:
            k = min(0.24, 0.085 * rapidez)
            ang = math.degrees(math.atan2(vy, vx))
            p.translate(centro)
            p.rotate(ang)
            p.scale(1 + k, 1 - 0.6 * k)
            p.rotate(-ang)
            p.translate(-centro)
        rosto.desenhar(p, ret, q, opacidade=bon["opac"])
        p.restore()

    def paintEvent(self, _evento):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        # fundo com cantos arredondados e um fio âmbar
        moldura = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
        p.setPen(QPen(QColor(242, 154, 30, 140), 1.5))
        p.setBrush(FUNDO)
        p.drawRoundedRect(moldura, 14, 14)

        self._desenhar_topo(p)
        self._desenhar_tabuleiro(p)
        self._desenhar_base(p)
        if self.promocao:
            self._desenhar_promocao(p)
        elif self._anim is None and (self.board.is_game_over() or self.terminou):
            self._desenhar_fim(p)
        p.end()

    def _desenhar_topo(self, p: QPainter):
        fonte = QFont("DejaVu Sans")
        fonte.setPixelSize(13)
        fonte.setBold(True)
        fonte.setLetterSpacing(QFont.AbsoluteSpacing, 2.5)
        p.setFont(fonte)
        p.setPen(OURO)
        p.drawText(QRectF(self.MARGEM + 2, 6, 260, 26), Qt.AlignVCenter | Qt.AlignLeft, "♞  XADREZ")
        # ponto do Atlas: aceso enquanto ele pensa ou joga
        ativo = self.pensando or self._anim is not None
        cor = AMBAR if ativo else QColor(242, 154, 30, 90)
        p.setPen(Qt.NoPen)
        p.setBrush(cor)
        p.drawEllipse(QPointF(self.MARGEM + 126, 19), 4, 4)
        fonte_peq = QFont("DejaVu Sans")
        fonte_peq.setPixelSize(11)
        p.setFont(fonte_peq)
        p.setPen(QColor(232, 177, 74, 200) if ativo else QColor(232, 177, 74, 120))
        texto = ("Atlas jogando…" if self._anim is not None else
                 "Atlas pensando…" if self.pensando else "Atlas")
        p.drawText(QRectF(self.MARGEM + 136, 6, 150, 26), Qt.AlignVCenter | Qt.AlignLeft, texto)
        fb = QFont("DejaVu Sans")
        fb.setPixelSize(15)
        p.setFont(fb)
        for nome, ret in self._botoes().items():
            p.setPen(QPen(QColor(242, 154, 30, 110), 1))
            p.setBrush(QColor(242, 154, 30, 18))
            p.drawRoundedRect(ret, 6, 6)
            p.setPen(NUCLEO)
            p.drawText(ret, Qt.AlignCenter, "✕" if nome == "fechar" else "⇅")

    def _desenhar_tabuleiro(self, p: QPainter):
        b = self.board
        lado = 8 * self.CASA
        o = self._origem()
        # sombra leve atrás do tabuleiro
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(242, 154, 30, 30))
        p.drawRoundedRect(QRectF(o.x() - 3, o.y() - 3, lado + 6, lado + 6), 5, 5)

        ultimo = b.peek() if b.move_stack else None
        fonte_coord = QFont("DejaVu Sans")
        fonte_coord.setPixelSize(10)
        fonte_coord.setBold(True)

        for casa in chess.SQUARES:
            r = self._ret_casa(casa)
            clara = (chess.square_file(casa) + chess.square_rank(casa)) % 2 == 1
            p.setPen(Qt.NoPen)
            p.setBrush(CASA_CLARA if clara else CASA_ESCURA)
            p.drawRect(r)
            if ultimo and casa in (ultimo.from_square, ultimo.to_square):
                p.setBrush(QColor(242, 154, 30, 120))
                p.drawRect(r)
            if casa == self.selecionada:
                p.setBrush(QColor(255, 240, 200, 90))
                p.drawRect(r)
                p.setPen(QPen(NUCLEO, 2))
                p.setBrush(Qt.NoBrush)
                p.drawRect(r.adjusted(1, 1, -1, -1))

        # coordenadas dentro das casas da borda
        p.setFont(fonte_coord)
        for i in range(8):
            casa_col = chess.square(i, 0 if self.de_baixo == chess.WHITE else 7)
            r = self._ret_casa(casa_col)
            clara = (chess.square_file(casa_col) + chess.square_rank(casa_col)) % 2 == 1
            p.setPen(CASA_ESCURA if clara else CASA_CLARA)
            p.drawText(r.adjusted(0, 0, -3, -1), Qt.AlignRight | Qt.AlignBottom, chess.FILE_NAMES[i])
            casa_lin = chess.square(0 if self.de_baixo == chess.WHITE else 7, i)
            r = self._ret_casa(casa_lin)
            clara = (chess.square_file(casa_lin) + chess.square_rank(casa_lin)) % 2 == 1
            p.setPen(CASA_ESCURA if clara else CASA_CLARA)
            p.drawText(r.adjusted(3, 2, 0, 0), Qt.AlignLeft | Qt.AlignTop, str(i + 1))

        # rei em xeque: brilho vermelho-âmbar
        if b.is_check():
            rei = b.king(b.turn)
            if rei is not None:
                r = self._ret_casa(rei)
                g = QRadialGradient(r.center(), self.CASA * 0.62)
                g.setColorAt(0.0, QColor(255, 80, 40, 230))
                g.setColorAt(0.55, QColor(242, 90, 30, 140))
                g.setColorAt(1.0, QColor(242, 90, 30, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(g)
                p.drawRect(r)

        # peças (durante a animação, as que o bonequinho mexe saem daqui)
        quadro = self._anim.quadro(self.tempo_animacao()) if self._anim is not None else None
        ocultas = quadro["ocultas"] if quadro else ()
        for casa, peca in b.piece_map().items():
            if casa not in ocultas:
                self._desenhar_peca(p, peca.piece_type, peca.color, self._ret_casa(casa).center())
        if quadro:
            self._desenhar_animacao(p, quadro)

        # casas possíveis
        for casa in self.destinos:
            r = self._ret_casa(casa)
            p.setBrush(Qt.NoBrush)
            if b.piece_at(casa) or (b.ep_square == casa):
                p.setPen(QPen(QColor(30, 20, 10, 150), 4))
                p.drawEllipse(r.center(), self.CASA * 0.44, self.CASA * 0.44)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(30, 20, 10, 120))
                p.drawEllipse(r.center(), self.CASA * 0.15, self.CASA * 0.15)

    def _desenhar_base(self, p: QPainter):
        y = self.TOPO + 8 * self.CASA + 6
        w = self.width() - 2 * self.MARGEM
        f1 = QFont("DejaVu Sans")
        f1.setPixelSize(14)
        f1.setBold(True)
        p.setFont(f1)
        p.setPen(NUCLEO)
        p.drawText(QRectF(self.MARGEM + 2, y, w - 90, 22), Qt.AlignVCenter | Qt.AlignLeft, self.status)
        f2 = QFont("DejaVu Sans")
        f2.setPixelSize(11)
        p.setFont(f2)
        p.setPen(QColor(232, 177, 74, 150))
        p.drawText(QRectF(self.MARGEM, y, w - 2, 22), Qt.AlignVCenter | Qt.AlignRight, self.rodape)
        f3 = QFont("DejaVu Sans")
        f3.setPixelSize(13)
        p.setFont(f3)
        p.setPen(OURO)
        texto = p.fontMetrics().elidedText(self.mensagem, Qt.ElideRight, int(w - 4))
        p.drawText(QRectF(self.MARGEM + 2, y + 22, w - 4, 22), Qt.AlignVCenter | Qt.AlignLeft, texto)

    def _desenhar_promocao(self, p: QPainter):
        lado = 8 * self.CASA
        o = self._origem()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 11, 7, 170))
        p.drawRect(QRectF(o.x(), o.y(), lado, lado))
        cor = self.board.turn
        for i, ret in enumerate(self._rets_promocao()):
            p.setPen(QPen(AMBAR, 2))
            p.setBrush(QColor(40, 28, 14, 240))
            p.drawRoundedRect(ret, 8, 8)
            self._desenhar_peca(p, PROMOCOES[i], cor, ret.center())

    def _rets_promocao(self):
        o = self._origem()
        lado = 8 * self.CASA
        t = self.CASA * 1.15
        x0 = o.x() + (lado - 4 * t - 3 * 8) / 2
        y = o.y() + (lado - t) / 2
        return [QRectF(x0 + i * (t + 8), y, t, t) for i in range(4)]

    def _desenhar_fim(self, p: QPainter):
        lado = 8 * self.CASA
        o = self._origem()
        faixa = QRectF(o.x(), o.y() + lado / 2 - 34, lado, 68)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 11, 7, 215))
        p.drawRect(faixa)
        p.setPen(QPen(AMBAR, 1.5))
        p.drawLine(faixa.topLeft(), faixa.topRight())
        p.drawLine(faixa.bottomLeft(), faixa.bottomRight())
        f = QFont("DejaVu Sans")
        f.setPixelSize(20)
        f.setBold(True)
        p.setFont(f)
        p.setPen(NUCLEO)
        p.drawText(faixa, Qt.AlignCenter, self.status)

    # ------------------------------------------------------------ mouse
    def _limpar_selecao(self):
        self.selecionada = None
        self.destinos = set()
        self.promocao = None

    def mousePressEvent(self, ev):
        pos = ev.position()
        if ev.button() != Qt.LeftButton:
            self._limpar_selecao()
            self.update()
            return
        for nome, ret in self._botoes().items():
            if ret.contains(pos):
                if nome == "fechar":
                    self.pediu_fechar.emit()
                else:
                    self.virar()
                return
        if pos.y() < self.TOPO:        # barra de cima: arrasta a janela
            self._arrasto = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()
            return
        if self._anim is not None:     # o Atlas está jogando: as peças não mexem
            return
        if self.promocao:
            de, para = self.promocao
            for i, ret in enumerate(self._rets_promocao()):
                if ret.contains(pos):
                    self._enviar(chess.Move(de, para, PROMOCOES[i]))
                    return
            self._limpar_selecao()
            self.update()
            return
        self.clicar_casa(self._casa_em(pos))

    def mouseMoveEvent(self, ev):
        if self._arrasto is not None:
            self.move(ev.globalPosition().toPoint() - self._arrasto)

    def mouseReleaseEvent(self, _ev):
        self._arrasto = None

    def clicar_casa(self, casa: Optional[int]):
        """Lógica do clique (separada do evento para dar para testar)."""
        b = self.board
        pode = (self.partida is not None and not self.pensando and self._anim is None
                and not self.partida.terminou and b.turn == self.partida.cor_humano)
        if casa is None or not pode:
            self._limpar_selecao()
            self.update()
            return
        if self.selecionada is not None and casa in self.destinos:
            de = self.selecionada
            peca = b.piece_at(de)
            if peca and peca.piece_type == chess.PAWN and chess.square_rank(casa) in (0, 7):
                self.promocao = (de, casa)
                self.update()
                return
            self._enviar(chess.Move(de, casa))
            return
        peca = b.piece_at(casa)
        if peca and peca.color == b.turn and casa != self.selecionada:
            self.selecionada = casa
            self.destinos = {mv.to_square for mv in b.legal_moves if mv.from_square == casa}
        else:
            self._limpar_selecao()
        self.update()

    def _enviar(self, mv: chess.Move):
        self._limpar_selecao()
        self.update()
        self.lance_mouse.emit(mv.uci())
