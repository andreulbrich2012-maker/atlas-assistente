"""Pong contra o Atlas: primeiro a 7.

Tempo real: o usuário mexe a raquete com o mouse (mover) ou setas/W/S; o Atlas segue a bola
com velocidade, atraso e erro de mira pelo nível (o difícil prevê as tabelas na parede).
A bola só anda depois do saque (clique ou espaço): parada, tique() não faz nada e a janela
desliga o timer (correndo == False). Física em subpassos de no máximo 10 ms (dt limitado a 50 ms).
"""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, Evento, Invalido, Jogo

W, H = 160.0, 100.0
RAQ_ALT, RAQ_LARG = 20.0, 3.0
X_HUMANO, X_ATLAS = 6.0, W - 6.0
RAIO = 2.0
VEL_INICIAL, VEL_MAX, ACELERA = 75.0, 170.0, 1.06
VEL_RAQ = 130.0
META = 7
IA_VEL = {"facil": 50.0, "medio": 78.0, "dificil": 115.0}
IA_ERRO = {"facil": 11.0, "medio": 6.0, "dificil": 2.0}


class Pong(Jogo):
    id = "pong"
    titulo = "Pong"
    subtitulo = "Raquete contra raquete"
    voz = "nada: é no mouse ou nas setas (clique ou espaço para sacar)"
    tempo_real = True

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.vez = HUMANO
        self.pontos = {HUMANO: 0, ATLAS: 0}
        self.y_humano = self.y_atlas = H / 2
        self.alvo_mouse = None          # y que o mouse pediu (None = teclado)
        self.dir_tecla = 0              # -1 sobe, +1 desce
        self.correndo = False
        self.erro_ia = 0.0
        self.batida = 0                 # lado da última raquetada (1 usuário, -1 Atlas) para o brilho
        self.desde_batida = 9.0
        self._colocar_bola(ATLAS)       # o primeiro saque vai para o lado do Atlas

    def _colocar_bola(self, para: str):
        self.bx, self.by = W / 2, H / 2
        self.vel = VEL_INICIAL
        ang = self.rng.choice((-1, 1)) * self.rng.uniform(0.2, 0.5)   # nunca reto demais
        sentido = 1 if para == ATLAS else -1
        self.vx, self.vy = sentido * math.cos(ang) * self.vel, math.sin(ang) * self.vel
        self.erro_ia = self.rng.uniform(-IA_ERRO[self.nivel], IA_ERRO[self.nivel])

    # ------------------------------------------------------------ ações
    def jogar_humano(self, acao) -> Evento:
        if self.terminou:
            raise Invalido("Esse jogo já acabou. Bora revanche?")
        if acao != "sacar":
            raise Invalido("Clica ou aperta espaço para sacar.")
        if self.correndo:
            raise Invalido("A bola já está rolando!")
        self.correndo = True
        return self._registrar(Evento(HUMANO, "sacou", "", []))

    def acao_falada(self, texto: str):
        return "sacar"

    def tecla(self, nome: str, apertou: bool = True):
        if nome in ("Up", "W"):
            self.dir_tecla = -1 if apertou else (0 if self.dir_tecla == -1 else self.dir_tecla)
            self.alvo_mouse = None
        elif nome in ("Down", "S"):
            self.dir_tecla = 1 if apertou else (0 if self.dir_tecla == 1 else self.dir_tecla)
            self.alvo_mouse = None

    def mover(self, x, y, ret):
        campo = self._campo(ret)
        self.alvo_mouse = max(0.0, min(H, (y - campo.top()) / campo.height() * H))

    # ------------------------------------------------------------ física
    def _prever_y(self) -> float:
        """Onde a bola cruza a raquete do Atlas (com tabelas), para o difícil."""
        if self.vx <= 0:
            return H / 2
        t = (X_ATLAS - RAQ_LARG - self.bx) / self.vx
        y = self.by + self.vy * t
        periodo = 2 * (H - 2 * RAIO)
        y = (y - RAIO) % periodo
        if y > H - 2 * RAIO:
            y = periodo - y
        return y + RAIO

    def _mover_raquete(self, y, alvo, vel, dt):
        d = alvo - y
        passo = vel * dt
        y += max(-passo, min(passo, d))
        return max(RAQ_ALT / 2, min(H - RAQ_ALT / 2, y))

    def _passo(self, dt):
        # usuário
        if self.alvo_mouse is not None:
            self.y_humano = self._mover_raquete(self.y_humano, self.alvo_mouse, VEL_RAQ * 2.2, dt)
        elif self.dir_tecla:
            self.y_humano = self._mover_raquete(self.y_humano, self.y_humano + self.dir_tecla * 100,
                                               VEL_RAQ, dt)
        # Atlas
        if self.vx > 0 and (self.nivel != "facil" or self.bx > W * 0.45):
            alvo = (self._prever_y() if self.nivel == "dificil" else self.by) + self.erro_ia
        else:
            alvo = H / 2
        self.y_atlas = self._mover_raquete(self.y_atlas, alvo, IA_VEL[self.nivel], dt)
        # bola
        self.bx += self.vx * dt
        self.by += self.vy * dt
        if self.by < RAIO:
            self.by, self.vy = 2 * RAIO - self.by, abs(self.vy)
        elif self.by > H - RAIO:
            self.by, self.vy = 2 * (H - RAIO) - self.by, -abs(self.vy)
        if self.vx < 0 and self.bx - RAIO <= X_HUMANO + RAQ_LARG / 2 and self.bx > X_HUMANO - 2:
            if abs(self.by - self.y_humano) <= RAQ_ALT / 2 + RAIO:
                self._rebater(self.y_humano, 1)
        elif self.vx > 0 and self.bx + RAIO >= X_ATLAS - RAQ_LARG / 2 and self.bx < X_ATLAS + 2:
            if abs(self.by - self.y_atlas) <= RAQ_ALT / 2 + RAIO:
                self._rebater(self.y_atlas, -1)
        if self.bx < -RAIO:
            return ATLAS
        if self.bx > W + RAIO:
            return HUMANO
        return None

    def _rebater(self, y_raq, sentido):
        off = max(-1.0, min(1.0, (self.by - y_raq) / (RAQ_ALT / 2)))
        self.vel = min(VEL_MAX, self.vel * ACELERA)
        ang = off * 0.9
        self.vx = sentido * math.cos(ang) * self.vel
        self.vy = math.sin(ang) * self.vel
        self.bx = (X_HUMANO + RAQ_LARG / 2 + RAIO) if sentido > 0 else (X_ATLAS - RAQ_LARG / 2 - RAIO)
        self.batida, self.desde_batida = sentido, 0.0
        self.erro_ia = self.rng.uniform(-IA_ERRO[self.nivel], IA_ERRO[self.nivel])

    def tique(self, dt: float) -> bool:
        if not self.correndo or self.terminou:
            return False
        dt = max(0.0, min(0.05, dt))
        self.desde_batida += dt
        while dt > 1e-9:
            d = min(0.01, dt)
            dt -= d
            ponto = self._passo(d)
            if ponto:
                self._marcar(ponto)
                break
        return True

    def _marcar(self, quem):
        self.pontos[quem] += 1
        self.correndo = False
        self.rodada += 1
        if self.pontos[quem] >= META:
            self.vencedor = quem
        self._colocar_bola(quem)        # a próxima bola vai para quem fez o ponto
        texto = "usuário fez ponto" if quem == HUMANO else "você fez ponto"
        self._registrar(Evento(quem, texto, "boa" if quem == HUMANO else "", []))

    # ------------------------------------------------------------ textos
    def placar_jogo(self) -> str:
        return f"usuário {self.pontos[HUMANO]} x {self.pontos[ATLAS]} você (primeiro a {META})"

    def status(self) -> str:
        if not self.terminou and not self.correndo:
            return "Clique para sacar"
        return super().status()

    # ------------------------------------------------------------ tela
    def _campo(self, ret):
        area = QRectF(ret.left() + 10, ret.top() + 70, ret.width() - 110, ret.height() - 90)   # sobra lugar para a gotinha
        esc = min(area.width() / W, area.height() / H)
        c = QRectF(0, 0, W * esc, H * esc)
        c.moveCenter(area.center())
        return c

    def _pt(self, campo, x, y):
        return QPointF(campo.left() + x / W * campo.width(), campo.top() + y / H * campo.height())

    def _mesa(self, p, campo, e):
        """Mesa azul-petróleo com textura, linhas brancas e a rede no meio."""
        pt.tabuleiro(p, campo, "#2B3442", raio=26, moldura=14)
        sup = QPainterPath()
        sup.addRoundedRect(campo, 14, 14)
        base = QColor("#164056")
        luz = QRadialGradient(campo.center() + QPointF(0, -campo.height() * 0.2), campo.width() * 0.7)
        luz.setColorAt(0, base.lighter(140))
        luz.setColorAt(1, base.darker(135))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(luz)
        p.drawPath(sup)
        pt.textura(p, sup, 0.9, semente=71)
        p.setClipPath(sup)
        # placar grande no fundo de cada lado (marca d'água)
        for lado, quem in ((0, HUMANO), (1, ATLAS)):
            meia = QRectF(campo.left() + lado * campo.width() / 2, campo.top(), campo.width() / 2, campo.height())
            pt.texto(p, meia, str(self.pontos[quem]), campo.height() * 0.42, pt.cor(quem, 34),
                     display=True, quebra=False)
        # linhas
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 120), max(2.0, e * 0.7)))
        m = e * 2.2
        p.drawRoundedRect(campo.adjusted(m, m, -m, -m), 8, 8)
        p.setPen(QPen(QColor(255, 255, 255, 40), max(1.0, e * 0.35)))
        p.drawLine(QPointF(campo.left() + m, campo.center().y()), QPointF(campo.right() - m, campo.center().y()))
        # rede: sombra, faixa e postes
        cx = campo.center().x()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawRect(QRectF(cx + e * 0.4, campo.top(), e * 1.2, campo.height()))
        pen = QPen(QColor(255, 255, 255, 150), max(2.0, e * 0.55), Qt.CustomDashLine, Qt.RoundCap)
        pen.setDashPattern([0.1, 2.2])
        p.setPen(pen)
        p.drawLine(QPointF(cx, campo.top() + m), QPointF(cx, campo.bottom() - m))
        p.restore()
        pt.sombra_interna(p, campo, 14, 120)
        for y in (campo.top() - 4, campo.bottom() + 4):
            pt.disco(p, QPointF(cx, y), e * 1.5, "#D9DDE4", sombra_chao=False)

    def _raquete(self, p, ctr, e, cor, brilho=0.0):
        w, h = RAQ_LARG * e * 1.25, RAQ_ALT * e
        r = QRectF(0, 0, w, h)
        r.moveCenter(ctr)
        base = pt.cor(cor)
        p.save()
        p.setPen(Qt.NoPen)
        if brilho > 0.01:
            g = QRadialGradient(ctr, h * 0.75)
            g.setColorAt(0, pt.cor(cor, int(120 * brilho)))
            g.setColorAt(1, pt.cor(cor, 0))
            p.setBrush(g)
            p.drawEllipse(ctr, h * 0.75, h * 0.75)
        p.setBrush(QColor(0, 0, 0, 100))
        p.drawRoundedRect(r.translated(e * 0.6, e * 1.2), w / 2, w / 2)
        p.setBrush(base.darker(150))
        p.drawRoundedRect(r, w / 2, w / 2)
        gr = QLinearGradient(r.topLeft(), r.topRight())
        gr.setColorAt(0, base.lighter(130))
        gr.setColorAt(0.6, base)
        gr.setColorAt(1, base.darker(125))
        p.setBrush(gr)
        p.drawRoundedRect(r.adjusted(0, 0, -w * 0.18, -w * 0.12), w * 0.42, w * 0.42)
        p.setBrush(QColor(255, 255, 255, 110))
        p.drawRoundedRect(QRectF(r.left() + w * 0.18, r.top() + w * 0.5, w * 0.2, h - w), w * 0.1, w * 0.1)
        p.restore()

    def desenhar(self, p, ret, anim=None):
        campo = self._campo(ret)
        e = campo.width() / W
        # placar no alto
        meio = QPointF(campo.center().x(), ret.top() + 26)
        for lado, quem, nome_ in ((-1, HUMANO, "Você"), (1, ATLAS, "Atlas")):
            pil = QRectF(0, 0, 170, 48)
            pil.moveCenter(meio + QPointF(lado * 112, 0))
            pt.superficie(p, pil, "card", 24, elevacao=0.2, borda=pt.cor(quem, 60))
            pt.texto(p, pil.adjusted(20, 0, 0, 0), nome_, 17, "texto2", Qt.AlignLeft | Qt.AlignVCenter,
                     peso=650, quebra=False)
            pt.texto(p, pil.adjusted(0, 0, -20, 0), str(self.pontos[quem]), 28, quem,
                     Qt.AlignRight | Qt.AlignVCenter, display=True, quebra=False)
        pt.texto(p, QRectF(meio.x() - 30, meio.y() - 14, 60, 28), f"a {META}", 13, "apagado", peso=700,
                 quebra=False)
        self._mesa(p, campo, e)
        # ponto marcado: a parede de quem levou acende na cor de quem fez
        ev = self.ultimo
        if ev is not None and anim is not None and anim < 1 and "ponto" in ev.texto:
            u = pt.trecho(anim, 0.0, 1.0)
            lado_x = campo.right() if ev.quem == HUMANO else campo.left()
            g = QRadialGradient(QPointF(lado_x, campo.center().y()), campo.height() * 0.7)
            g.setColorAt(0, pt.cor(ev.quem, int(150 * (1 - u))))
            g.setColorAt(1, pt.cor(ev.quem, 0))
            p.save()
            sup = QPainterPath()
            sup.addRoundedRect(campo, 14, 14)
            p.setClipPath(sup)
            p.fillRect(campo, g)
            p.restore()
        # raquetes (acendem logo depois da batida)
        acende = max(0.0, 1.0 - self.desde_batida / 0.35) if self.batida else 0.0
        for x, y, c, lado in ((X_HUMANO, self.y_humano, "humano", 1), (X_ATLAS, self.y_atlas, "atlas", -1)):
            self._raquete(p, self._pt(campo, x, y), e, c, acende if self.batida == lado else 0.0)
        # bola com rastro (pelo sentido da velocidade; sem guardar histórico)
        bola = self._pt(campo, self.bx, self.by)
        if self.correndo:
            v = math.hypot(self.vx, self.vy) or 1.0
            ux, uy = -self.vx / v, -self.vy / v
            p.save()
            p.setPen(Qt.NoPen)
            for k in range(6, 0, -1):
                d = k * e * 1.6 * (v / VEL_MAX)
                a = int(70 * (1 - k / 7))
                p.setBrush(pt.cor("amarelo", a))
                rr = RAIO * e * (1.1 - k * 0.1)
                p.drawEllipse(bola + QPointF(ux * d * 2, uy * d * 2), rr, rr)
            p.restore()
        p.save()
        g = QRadialGradient(bola, RAIO * e * 3)
        g.setColorAt(0, pt.cor("amarelo", 90))
        g.setColorAt(1, pt.cor("amarelo", 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(bola, RAIO * e * 3, RAIO * e * 3)
        p.restore()
        pt.disco(p, bola, RAIO * e * 1.25, "#FFE08A", altura=0.35)
        # a gotinha fica atrás da raquete do Atlas, olhando a bola
        gp = self._pt(campo, W, self.y_atlas)
        olhar = (-0.9, max(-0.8, min(0.8, (self.by - self.y_atlas) / 30)))
        pt.gotinha(p, gp + QPointF(e * 13, 0), e * 9, "pensando" if self.vx > 0 else "feliz", olhar=olhar)
        if not self.correndo and not self.terminou:
            _convite(p, campo.center() + QPointF(0, -campo.height() * 0.22), "Clique ou espaço para sacar",
                     "espaco")

    def clique(self, x, y, ret):
        if not self.correndo and not self.terminou:
            return "sacar"
        return None


def _tecla(p, r: QRectF, rotulo: str = "", seta: Optional[str] = None):
    """Teclinha desenhada (para os convites de começar)."""
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#0B0B0E"))
    p.drawRoundedRect(r.translated(0, 3), 7, 7)
    g = QLinearGradient(r.topLeft(), r.bottomLeft())
    g.setColorAt(0, QColor("#3A3A45"))
    g.setColorAt(1, QColor("#2A2A33"))
    p.setBrush(g)
    p.drawRoundedRect(r, 7, 7)
    p.setPen(QPen(QColor(255, 255, 255, 40), 1))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
    p.restore()
    if seta:
        p.save()
        p.translate(r.center())
        p.rotate({"cima": 0, "dir": 90, "baixo": 180, "esq": 270}[seta])
        s = r.height() * 0.2
        tri = QPainterPath(QPointF(0, -s))
        tri.lineTo(s, s * 0.6)
        tri.lineTo(-s, s * 0.6)
        tri.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(pt.cor("texto"))
        p.drawPath(tri)
        p.restore()
    elif rotulo:
        pt.texto(p, r, rotulo, r.height() * 0.36, "texto", peso=700, quebra=False)


def _convite(p, centro: QPointF, frase: str, teclas: str):
    """Cartão de 'aperte para começar' com as teclas desenhadas."""
    larg = pt.largura_texto(frase, 22, 650) + 56
    alt = 128 if teclas == "setas" else 118
    caixa = QRectF(0, 0, max(larg, 320), alt)
    caixa.moveCenter(centro)
    pt.superficie(p, caixa, pt.cor("fundo", 235), 26, elevacao=0.8, borda=pt.cor("amarelo", 150))
    pt.texto(p, QRectF(caixa.left(), caixa.top() + 12, caixa.width(), 36), frase, 22, "texto", peso=650,
             quebra=False)
    cx, y = caixa.center().x(), caixa.top() + 56
    if teclas == "setas":
        k = 30
        _tecla(p, QRectF(cx - k / 2, y, k, k), seta="cima")
        for i, s in enumerate(("esq", "baixo", "dir")):
            _tecla(p, QRectF(cx - k * 1.5 - 4 + i * (k + 4), y + k + 4, k, k), seta=s)
    else:
        _tecla(p, QRectF(cx - 90, y, 180, 40), "espaço")
