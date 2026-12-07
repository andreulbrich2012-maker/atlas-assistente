"""Cobrinha em dupla, tela dividida: o usuário à esquerda (setas/WASD), o Atlas à direita (IA).

Cada um no seu campo 18x18 com a sua maçã; 8 passos por segundo (acumula dt).
Quem bater (parede ou no próprio corpo) perde; se os dois baterem no mesmo passo, empate.
Depois de 90 s ganha a cobra maior. Começa parado até o usuário apertar uma seta ou clicar.
IA do Atlas: difícil = BFS até a maçã sem se prender (confere o espaço livre depois);
médio = guloso seguro; fácil = guloso que às vezes vira para qualquer lado.
"""
from __future__ import annotations

import math
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen, QRadialGradient

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo

N = 18
PASSOS_POR_S = 8.0
DURACAO = 90.0
DIRS = {"cima": (0, -1), "baixo": (0, 1), "esq": (-1, 0), "dir": (1, 0)}
TECLAS = {"Up": "cima", "W": "cima", "Down": "baixo", "S": "baixo", "Left": "esq", "A": "esq",
          "Right": "dir", "D": "dir"}
OPOSTO = {"cima": "baixo", "baixo": "cima", "esq": "dir", "dir": "esq"}


class Cobra:
    def __init__(self):
        self.corpo = [(5, N // 2), (4, N // 2), (3, N // 2)]   # cabeça primeiro
        self.dir = "dir"
        self.prox = "dir"
        self.maca = (N - 5, N // 2)
        self.crescer = 0
        self.morreu = False

    def virar(self, d: str) -> bool:
        if d in DIRS and d != OPOSTO[self.dir]:
            self.prox = d
            return True
        return False


def livre(cobra: Cobra, x: int, y: int, comendo: bool = False) -> bool:
    if not (0 <= x < N and 0 <= y < N):
        return False
    corpo = cobra.corpo if (comendo or cobra.crescer) else cobra.corpo[:-1]   # o rabo sai do lugar
    return (x, y) not in corpo


def espaco(ocupado: set, inicio) -> int:
    """Quantas casas dá para alcançar a partir de inicio (flood fill)."""
    vistos, fila = {inicio}, deque([inicio])
    while fila:
        x, y = fila.popleft()
        for dx, dy in DIRS.values():
            v = (x + dx, y + dy)
            if 0 <= v[0] < N and 0 <= v[1] < N and v not in ocupado and v not in vistos:
                vistos.add(v)
                fila.append(v)
    return len(vistos)


def movimentos_seguros(c: Cobra) -> list:
    hx, hy = c.corpo[0]
    out = []
    for d, (dx, dy) in DIRS.items():
        if d == OPOSTO[c.dir]:
            continue
        nx, ny = hx + dx, hy + dy
        if livre(c, nx, ny, comendo=(nx, ny) == c.maca):
            out.append(d)
    return out


def bfs_primeiro_passo(c: Cobra):
    """Primeira direção do caminho mais curto até a maçã (ou None)."""
    ocupado = set(c.corpo[:-1])
    inicio = c.corpo[0]
    pai = {inicio: None}
    fila = deque([inicio])
    while fila:
        u = fila.popleft()
        if u == c.maca:
            while pai[u] is not None and pai[u][0] != inicio:
                u = pai[u][0]
            return pai[u][1] if pai[u] else None
        for d, (dx, dy) in DIRS.items():
            if u == inicio and d == OPOSTO[c.dir]:
                continue
            v = (u[0] + dx, u[1] + dy)
            if 0 <= v[0] < N and 0 <= v[1] < N and v not in ocupado and v not in pai:
                pai[v] = (u, d)
                fila.append(v)
    return None


class Cobrinha(Jogo):
    id = "cobrinha"
    titulo = "Cobrinha em dupla"
    subtitulo = "Tela dividida, quem bate perde"
    voz = "nada: é nas setas ou WASD"
    tempo_real = True

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.vez = HUMANO
        self.cobras = {HUMANO: Cobra(), ATLAS: Cobra()}
        self.correndo = False
        self.tempo = 0.0
        self.acumulado = 0.0

    # ------------------------------------------------------------ ações
    def jogar_humano(self, acao) -> Evento:
        if self.terminou:
            raise Invalido("Esse jogo já acabou. Bora revanche?")
        if acao in DIRS:
            self.cobras[HUMANO].virar(acao)
        elif acao != "comecar":
            raise Invalido("É nas setinhas.")
        if not self.correndo:
            self.correndo = True
            return self._registrar(Evento(HUMANO, "começou a corrida das cobrinhas", "", []))
        return self.ultimo or self._registrar(Evento(HUMANO, "virou", "", []))

    def acao_falada(self, texto: str):
        return "comecar"

    def tecla(self, nome: str, apertou: bool = True):
        if not apertou or self.terminou or nome not in TECLAS:
            return
        self.cobras[HUMANO].virar(TECLAS[nome])
        if not self.correndo:
            self.correndo = True

    # ------------------------------------------------------------ IA
    def decidir_atlas(self) -> str:
        c = self.cobras[ATLAS]
        seguros = movimentos_seguros(c)
        if not seguros:
            return c.dir
        r = self.rng
        hx, hy = c.corpo[0]

        def dist(d):
            dx, dy = DIRS[d]
            return abs(hx + dx - c.maca[0]) + abs(hy + dy - c.maca[1])

        if self.nivel == "facil":
            if r.random() < 0.06:
                return r.choice([d for d in DIRS if d != OPOSTO[c.dir]])
            if r.random() < 0.25:
                return r.choice(seguros)
            return min(seguros, key=lambda d: (dist(d), r.random()))
        if self.nivel == "medio":
            return min(seguros, key=lambda d: (dist(d), r.random()))
        # difícil: BFS, mas só se sobrar espaço depois do passo
        tam = len(c.corpo) + c.crescer + 1

        def folga(d):
            dx, dy = DIRS[d]
            nova = (hx + dx, hy + dy)
            corpo = [nova] + (c.corpo if nova == c.maca else c.corpo[:-1])
            return espaco(set(corpo[1:]), nova)

        d = bfs_primeiro_passo(c)
        if d in seguros and folga(d) >= tam:
            return d
        return max(seguros, key=lambda d: (min(folga(d), tam), -dist(d)))

    # ------------------------------------------------------------ passos
    def _nova_maca(self, c: Cobra):
        livres = [(x, y) for x in range(N) for y in range(N) if (x, y) not in c.corpo]
        c.maca = self.rng.choice(livres) if livres else c.corpo[0]

    def _andar(self, c: Cobra):
        c.dir = c.prox
        dx, dy = DIRS[c.dir]
        hx, hy = c.corpo[0]
        nova = (hx + dx, hy + dy)
        comendo = nova == c.maca
        if not livre(c, *nova, comendo=comendo):
            c.morreu = True
            return False
        c.corpo.insert(0, nova)
        if comendo:
            c.crescer += 2
            self._nova_maca(c)
        if c.crescer:
            c.crescer -= 1
        else:
            c.corpo.pop()
        return comendo

    def passo(self):
        """Um passo das duas cobras (o teste chama direto)."""
        a, b = self.cobras[HUMANO], self.cobras[ATLAS]
        b.virar(self.decidir_atlas())
        comeu = self._andar(a)
        self._andar(b)
        if a.morreu or b.morreu:
            self._fim(EMPATE if (a.morreu and b.morreu) else (ATLAS if a.morreu else HUMANO),
                      "bateu")
        elif comeu:
            self._registrar(Evento(HUMANO, "comeu uma maçã", "boa", []))

    def _fim(self, vencedor, motivo):
        self.vencedor = vencedor
        self.correndo = False
        if motivo == "bateu":
            texto = {ATLAS: "o usuário bateu", HUMANO: "você (Atlas) bateu", EMPATE: "os dois bateram"}[vencedor]
        else:
            texto = "acabou o tempo"
        self._registrar(Evento(HUMANO if vencedor != ATLAS else ATLAS, texto,
                               "ruim" if vencedor == ATLAS else "", []))

    def tique(self, dt: float) -> bool:
        if not self.correndo or self.terminou:
            return False
        dt = max(0.0, min(0.05, dt))
        self.tempo += dt
        self.acumulado += dt
        intervalo = 1.0 / PASSOS_POR_S
        while self.acumulado >= intervalo and not self.terminou:
            self.acumulado -= intervalo
            self.passo()
        if not self.terminou and self.tempo >= DURACAO:
            la, lb = len(self.cobras[HUMANO].corpo), len(self.cobras[ATLAS].corpo)
            self._fim(HUMANO if la > lb else ATLAS if lb > la else EMPATE, "tempo")
        return True

    # ------------------------------------------------------------ textos
    def placar_jogo(self) -> str:
        return (f"tamanho: usuário {len(self.cobras[HUMANO].corpo)} x "
                f"{len(self.cobras[ATLAS].corpo)} você")

    def estado_texto(self) -> str:
        return f"faltam {max(0, int(DURACAO - self.tempo))} s"

    def status(self) -> str:
        if not self.terminou and not self.correndo:
            return "Aperte uma seta"
        return super().status()

    # ------------------------------------------------------------ tela
    def _campos(self, ret):
        area = QRectF(ret.left(), ret.top() + 86, ret.width(), ret.height() - 96)
        meia = QRectF(area.left(), area.top(), area.width() / 2 - 15, area.height())
        g1, casa = pt.quadrado_que_cabe(meia, N, N, margem=18)
        g2 = QRectF(g1)
        g2.moveLeft(area.center().x() + 15 + (meia.width() - g1.width()) / 2)
        return {HUMANO: g1, ATLAS: g2}, casa

    def _grama(self, p, g, casa, quem):
        pt.tabuleiro(p, g, "#2C3A30", raio=22, moldura=12)
        a, b = QColor("#1F3A2A"), QColor("#234230")
        p.save()
        p.setPen(Qt.NoPen)
        for x in range(N):
            for y in range(N):
                p.setBrush(a if (x + y) % 2 else b)
                p.drawRect(QRectF(g.left() + x * casa, g.top() + y * casa, casa + 0.5, casa + 0.5))
        p.restore()
        sup = QPainterPath()
        sup.addRoundedRect(g, 8, 8)
        pt.textura(p, sup, 0.8, semente=81 + (quem == ATLAS))
        luz = QRadialGradient(g.center() + QPointF(0, -g.height() * 0.25), g.width() * 0.75)
        luz.setColorAt(0, QColor(255, 255, 255, 18))
        luz.setColorAt(1, QColor(0, 0, 0, 60))
        p.save()
        p.setClipPath(sup)
        p.fillRect(g, luz)
        p.restore()
        pt.sombra_interna(p, g, 8, 110)

    def _maca(self, p, c: QPointF, casa, pulso=0.0):
        s = casa * 0.42 * (1 + 0.06 * pulso)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawEllipse(c + QPointF(s * 0.1, s * 0.85), s * 0.8, s * 0.22)
        corpo = QPainterPath()
        corpo.addEllipse(QPointF(c.x() - s * 0.36, c.y() + s * 0.05), s * 0.66, s * 0.78)
        corpo.addEllipse(QPointF(c.x() + s * 0.36, c.y() + s * 0.05), s * 0.66, s * 0.78)
        corpo.setFillRule(Qt.WindingFill)
        corpo = corpo.simplified()
        g = QRadialGradient(c + QPointF(-s * 0.35, -s * 0.3), s * 1.3)
        g.setColorAt(0, QColor("#FF8A92"))
        g.setColorAt(0.55, QColor("#F04456"))
        g.setColorAt(1, QColor("#B5283A"))
        p.setBrush(g)
        p.drawPath(corpo)
        p.setBrush(QColor(255, 255, 255, 150))
        p.drawEllipse(QPointF(c.x() - s * 0.42, c.y() - s * 0.25), s * 0.14, s * 0.22)
        p.setPen(QPen(QColor("#6B4A2E"), max(1.2, s * 0.13), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(c.x(), c.y() - s * 0.55), QPointF(c.x() + s * 0.1, c.y() - s * 0.98))
        p.setPen(Qt.NoPen)
        folha = QPainterPath(QPointF(c.x() + s * 0.08, c.y() - s * 0.8))
        folha.quadTo(c.x() + s * 0.45, c.y() - s * 1.25, c.x() + s * 0.8, c.y() - s * 0.95)
        folha.quadTo(c.x() + s * 0.45, c.y() - s * 0.6, c.x() + s * 0.08, c.y() - s * 0.8)
        p.setBrush(QColor("#7DD36A"))
        p.drawPath(folha)
        p.restore()

    def _cobra(self, p, g, casa, quem, f):
        """Corpo contínuo (um passo atrasado e deslizando: f = fração do passo atual)."""
        c = self.cobras[quem]
        cor = pt.cor(quem)
        if c.morreu:
            cor = pt.misturar(cor, "#5A5A64", 0.55)

        def centro(x, y):
            return QPointF(g.left() + (x + 0.5) * casa, g.top() + (y + 0.5) * casa)

        corpo = c.corpo
        pts = []
        for i in range(len(corpo)):
            a = centro(*corpo[i])
            if i + 1 < len(corpo) and not c.morreu:
                b = centro(*corpo[i + 1])
                pts.append(QPointF(b.x() + (a.x() - b.x()) * f, b.y() + (a.y() - b.y()) * f))
            else:
                pts.append(a)
        if not c.morreu and len(corpo) >= 2:
            pts[0] = QPointF(*self._lerp(centro(*corpo[1]), centro(*corpo[0]), f))
        cam = QPainterPath(pts[-1])
        for q in reversed(pts[:-1]):
            cam.lineTo(q)
        larg = casa * 0.74
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 90), larg, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(cam.translated(casa * 0.06, casa * 0.12))
        p.setPen(QPen(cor.darker(150), larg, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(cam)
        p.setPen(QPen(cor, larg * 0.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(cam)
        p.setPen(QPen(cor.lighter(125), larg * 0.32, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(cam.translated(-larg * 0.1, -larg * 0.14))
        # escamas: pontinhos ao longo do corpo
        p.setPen(Qt.NoPen)
        p.setBrush(cor.darker(125))
        for k, q in enumerate(pts[1:], 1):
            if k % 2 == 0:
                p.drawEllipse(q + QPointF(larg * 0.08, larg * 0.1), larg * 0.11, larg * 0.11)
        p.restore()
        cab = pts[0]
        dx, dy = DIRS[c.dir]
        if quem == ATLAS:
            pt.gotinha(p, cab, casa * 1.2, "triste" if c.morreu else "feliz", olhar=(dx * 0.8, dy * 0.8),
                       sombra_chao=False)
            return
        # cabeça do usuário: oval com olhos olhando para onde vai
        p.save()
        p.translate(cab)
        p.rotate(math.degrees(math.atan2(dy, dx)))
        r = casa * 0.5
        p.setPen(Qt.NoPen)
        p.setBrush(cor.darker(150))
        p.drawEllipse(QPointF(0, 0), r * 1.08, r * 0.95)
        gr = QRadialGradient(QPointF(-r * 0.2, -r * 0.35), r * 1.4)
        gr.setColorAt(0, cor.lighter(125))
        gr.setColorAt(1, cor.darker(110))
        p.setBrush(gr)
        p.drawEllipse(QPointF(0, -r * 0.03), r, r * 0.86)
        for lado in (-1, 1):
            olho = QPointF(r * 0.32, lado * r * 0.42)
            if c.morreu:
                p.setPen(QPen(QColor("#1A1A22"), r * 0.14, Qt.SolidLine, Qt.RoundCap))
                d = r * 0.16
                p.drawLine(olho + QPointF(-d, -d), olho + QPointF(d, d))
                p.drawLine(olho + QPointF(-d, d), olho + QPointF(d, -d))
                p.setPen(Qt.NoPen)
            else:
                p.setBrush(QColor("#FFFFFF"))
                p.drawEllipse(olho, r * 0.24, r * 0.24)
                p.setBrush(QColor("#1A1A22"))
                p.drawEllipse(olho + QPointF(r * 0.08, 0), r * 0.13, r * 0.13)
                p.setBrush(QColor(255, 255, 255, 220))
                p.drawEllipse(olho + QPointF(r * 0.03, -r * 0.06), r * 0.05, r * 0.05)
        if not c.morreu and int(self.tempo * 3) % 4 == 0:      # a linguinha de vez em quando
            p.setPen(QPen(QColor("#FF6B7A"), r * 0.1, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(r * 0.95, 0), QPointF(r * 1.35, 0))
            p.drawLine(QPointF(r * 1.35, 0), QPointF(r * 1.55, -r * 0.14))
            p.drawLine(QPointF(r * 1.35, 0), QPointF(r * 1.55, r * 0.14))
        p.restore()

    @staticmethod
    def _lerp(a, b, f):
        return a.x() + (b.x() - a.x()) * f, a.y() + (b.y() - a.y()) * f

    def _relogio(self, p, c: QPointF, r: float):
        falta = max(0.0, DURACAO - self.tempo)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(pt.cor("card"))
        p.drawEllipse(c, r, r)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(pt.cor("linha"), r * 0.16))
        p.drawEllipse(c, r * 0.82, r * 0.82)
        urg = falta < 15
        p.setPen(QPen(pt.cor("vermelho" if urg else "amarelo"), r * 0.16, Qt.SolidLine, Qt.RoundCap))
        rr = QRectF(c.x() - r * 0.82, c.y() - r * 0.82, r * 1.64, r * 1.64)
        p.drawArc(rr, 90 * 16, int(360 * 16 * falta / DURACAO))
        p.restore()
        pt.texto(p, QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), str(int(falta + 0.999)), r * 0.72,
                 "vermelho" if urg else "texto", display=True, quebra=False)

    def desenhar(self, p, ret, anim=None):
        campos, casa = self._campos(ret)
        f = min(1.0, self.acumulado * PASSOS_POR_S) if self.correndo else 1.0
        self._relogio(p, QPointF(ret.center().x(), ret.top() + 40), 34)
        for quem, g in campos.items():
            c = self.cobras[quem]
            nome = "Você" if quem == HUMANO else "Atlas"
            topo = QRectF(g.left() - 12, g.top() - 66, g.width() + 24, 44)
            pt.texto(p, topo, nome, 24, quem, Qt.AlignLeft | Qt.AlignVCenter, display=True, quebra=False)
            chip = QRectF(topo.right() - 104, topo.top() + 4, 104, 36)
            pt.caixa(p, chip, pt.cor(quem, 30), 18, borda=pt.cor(quem, 90), largura_borda=1.4)
            pt.texto(p, chip, f"tamanho {len(c.corpo)}", 15, pt.misturar(quem, "branco", 0.5), peso=700,
                     quebra=False)
            self._grama(p, g, casa, quem)
            mc = QPointF(g.left() + (c.maca[0] + 0.5) * casa, g.top() + (c.maca[1] + 0.5) * casa)
            self._maca(p, mc, casa, math.sin(self.tempo * 5) if self.correndo else 0.0)
            self._cobra(p, g, casa, quem, f)
        if not self.correndo and not self.terminou:
            from hud.miniapps.festa.jogos.pong import _convite
            _convite(p, ret.center() + QPointF(0, -130), "Aperte uma seta para começar", "setas")

    def clique(self, x, y, ret):
        if not self.correndo and not self.terminou:
            return "comecar"
        return None
