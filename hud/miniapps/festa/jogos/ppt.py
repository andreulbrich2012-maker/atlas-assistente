"""Pedra, papel e tesoura: melhor de 5 (primeiro a 3; empate não conta).

Honesto: o Atlas PRÉ-ESCOLHE no começo de cada rodada só com o histórico do usuário
(fácil aleatório, médio contra a mais frequente 60%, difícil Markov de 1ª ordem 80%).
O usuário clica num dos 3 botões grandes ou fala "pedra", "papel" ou "tesoura".
"""
from __future__ import annotations

from collections import Counter

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPen

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo
from hud.miniapps.festa.ia import sem_acento

OPCOES = ("pedra", "papel", "tesoura")
GANHA_DE = {"pedra": "tesoura", "papel": "pedra", "tesoura": "papel"}
PERDE_PARA = {v: k for k, v in GANHA_DE.items()}     # o que ganha de cada uma
META = 3


def vencedor_rodada(humano: str, atlas: str) -> str:
    if humano == atlas:
        return EMPATE
    return HUMANO if GANHA_DE[humano] == atlas else ATLAS


def desenhar_mao(p, centro: QPointF, tam: float, qual: str, c="texto", escala: float = 1.0):
    """Pedra (pedrinha), papel (folha com linhas) ou tesoura, feitos com QPainter."""
    if escala <= 0.01:
        return
    tam *= escala
    p.save()
    p.translate(centro)
    cor = pt.cor(c)
    if qual == "pedra":
        cam = QPainterPath()
        pts = [(-0.42, 0.10), (-0.30, -0.28), (0.05, -0.40), (0.38, -0.22), (0.44, 0.15),
               (0.20, 0.38), (-0.22, 0.36)]
        cam.moveTo(pts[0][0] * tam, pts[0][1] * tam)
        for x, y in pts[1:] + pts[:1]:
            cam.lineTo(x * tam, y * tam)
        p.setPen(QPen(cor.darker(150), tam * 0.05, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(cor)
        p.drawPath(cam)
        p.setPen(QPen(cor.darker(130), tam * 0.03, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(-0.12 * tam, -0.12 * tam), QPointF(0.06 * tam, -0.02 * tam))
        p.drawLine(QPointF(0.10 * tam, 0.12 * tam), QPointF(0.24 * tam, 0.04 * tam))
    elif qual == "papel":
        p.rotate(-8)
        p.setPen(QPen(cor.darker(150), tam * 0.04))
        p.setBrush(pt.cor("branco"))
        ret = QRectF(-0.32 * tam, -0.42 * tam, 0.64 * tam, 0.84 * tam)
        p.drawRoundedRect(ret, tam * 0.06, tam * 0.06)
        p.setPen(QPen(cor, tam * 0.035, Qt.SolidLine, Qt.RoundCap))
        for k in range(4):
            y = (-0.22 + k * 0.15) * tam
            p.drawLine(QPointF(-0.20 * tam, y), QPointF(0.20 * tam, y))
    else:
        p.setPen(QPen(pt.cor("texto2"), tam * 0.07, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(-0.05 * tam, 0.10 * tam), QPointF(0.40 * tam, -0.36 * tam))
        p.drawLine(QPointF(0.05 * tam, 0.10 * tam), QPointF(-0.40 * tam, -0.36 * tam))
        p.setPen(QPen(cor, tam * 0.07))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(-0.18 * tam, 0.28 * tam), 0.13 * tam, 0.13 * tam)
        p.drawEllipse(QPointF(0.18 * tam, 0.28 * tam), 0.13 * tam, 0.13 * tam)
        p.setBrush(cor)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(0, 0.10 * tam), 0.05 * tam, 0.05 * tam)
    p.restore()


class Ppt(Jogo):
    id = "ppt"
    titulo = "Pedra, papel e tesoura"
    subtitulo = "Melhor de 5"
    voz = "'pedra', 'papel' ou 'tesoura'"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.vez = HUMANO                    # simultâneo: o usuário sempre pode jogar
        self.pontos = {HUMANO: 0, ATLAS: 0}
        self.historico: list = []           # (humano, atlas, resultado)
        self.revelado = None                # (humano, atlas, resultado) da última rodada
        self.escolha_atlas = self._pre_escolher()

    # ------------------------------------------------------------ IA honesta
    def _pre_escolher(self) -> str:
        """Só olha o histórico (nunca a jogada atual do usuário)."""
        jogadas = [h[0] for h in self.historico]
        r = self.rng
        if self.nivel == "medio" and jogadas and r.random() < 0.6:
            mais = Counter(jogadas).most_common(1)[0][0]
            return PERDE_PARA[mais]
        if self.nivel == "dificil" and len(jogadas) >= 2 and r.random() < 0.8:
            ultima = jogadas[-1]
            seguintes = Counter(b for a, b in zip(jogadas, jogadas[1:]) if a == ultima)
            if seguintes:
                previsto = seguintes.most_common(1)[0][0]
            else:
                previsto = Counter(jogadas).most_common(1)[0][0]
            return PERDE_PARA[previsto]
        return r.choice(OPCOES)

    # ------------------------------------------------------------ lances
    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        if acao not in OPCOES:
            raise Invalido("É pedra, papel ou tesoura.")
        atlas = self.escolha_atlas
        res = vencedor_rodada(acao, atlas)
        self.historico.append((acao, atlas, res))
        self.revelado = (acao, atlas, res)
        if res != EMPATE:
            self.pontos[res] += 1
        if self.pontos[HUMANO] >= META:
            self.vencedor = HUMANO
        elif self.pontos[ATLAS] >= META:
            self.vencedor = ATLAS
        self.rodada += 1
        self.escolha_atlas = self._pre_escolher()
        frase = {HUMANO: "ganhou a rodada", ATLAS: "perdeu a rodada", EMPATE: "empatou a rodada"}[res]
        texto = f"usuário jogou {acao}, você jogou {atlas}: ele {frase}"
        qual = "boa" if res == HUMANO else ("ruim" if res == ATLAS else "")
        return self._registrar(Evento(HUMANO, texto, qual, ["humano", "atlas"]))

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        for o in OPCOES:
            if o in t:
                return o
        if "tesoura" in t or "tesora" in t:
            return "tesoura"
        raise Invalido("Fala pedra, papel ou tesoura.")

    def placar_jogo(self) -> str:
        return f"rodadas: usuário {self.pontos[HUMANO]} x {self.pontos[ATLAS]} você (primeiro a 3)"

    def estado_texto(self) -> str:
        return f"{len(self.historico)} rodadas jogadas"

    # ------------------------------------------------------------ tela
    def _botoes(self, ret):
        larg = min(260.0, ret.width() / 3.6)
        y = ret.bottom() - larg - 20
        total = 3 * larg + 2 * 40
        x0 = ret.center().x() - total / 2
        return {o: QRectF(x0 + i * (larg + 40), y, larg, larg) for i, o in enumerate(OPCOES)}

    def _arenas(self, ret):
        b = self._botoes(ret)
        alto = next(iter(b.values())).top() - ret.top() - 40
        lado = min(alto, ret.width() * 0.36)
        y = ret.top() + 20
        esq = QRectF(ret.center().x() - lado - 40, y, lado, lado)
        dir_ = QRectF(ret.center().x() + 40, y, lado, lado)
        return esq, dir_

    def centro_alvo(self, alvo, ret):
        esq, dir_ = self._arenas(ret)
        return (dir_ if alvo == "atlas" else esq).center()

    def desenhar(self, p, ret, anim=None):
        esq, dir_ = self._arenas(ret)
        rev = self.revelado
        for caixa, quem, nome in ((esq, HUMANO, "Você"), (dir_, ATLAS, "Atlas")):
            c = "humano" if quem == HUMANO else "atlas"
            ganhou = rev is not None and rev[2] == quem
            pt.caixa(p, caixa, "card", raio=36, borda=pt.cor(c, 230 if ganhou else 90),
                     largura_borda=5 if ganhou else 2)
            pt.texto(p, QRectF(caixa.left(), caixa.top() + 10, caixa.width(), 40), nome, 26, c, peso=700)
            pt.texto(p, QRectF(caixa.left(), caixa.bottom() - 60, caixa.width(), 50),
                     str(self.pontos[quem]), 40, c, peso=800)
            if rev is not None:
                qual = rev[0] if quem == HUMANO else rev[1]
                desenhar_mao(p, caixa.center(), caixa.width() * 0.55, qual, c, pt.pop(anim))
            else:
                pt.texto(p, caixa, "?", caixa.height() * 0.4, "apagado", peso=800)
        meio = QRectF(esq.right(), esq.top(), dir_.left() - esq.right(), esq.height())
        pt.texto(p, meio, "×", 48, "texto2")
        if rev is not None:
            frase = {HUMANO: "Ponto seu!", ATLAS: "Ponto meu!", EMPATE: "Empate, de novo!"}[rev[2]]
            pt.texto(p, QRectF(ret.left(), esq.bottom() + 2, ret.width(), 36), frase, 22, "texto2")
        for o, b in self._botoes(ret).items():
            pt.caixa(p, b, "card2", raio=40, borda=pt.cor("humano", 160 if not self.terminou else 50))
            desenhar_mao(p, b.center() - QPointF(0, 14), b.width() * 0.6, o, "humano")
            pt.texto(p, QRectF(b.left(), b.bottom() - 44, b.width(), 36), o.capitalize(), 22, "texto")
        if self.terminou:
            pt.faixa_fim(p, ret, self.vencedor)

    def clique(self, x, y, ret):
        for o, b in self._botoes(ret).items():
            if b.contains(QPointF(x, y)):
                return o
        return None
