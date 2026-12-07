"""Jogo da memória: 20 cartas (10 pares), o usuário e o Atlas revezando.

Achou par: ponto e joga de novo. Errou: as duas ficam à mostra um tiquinho (precisa_limpar)
e a vez passa. O Atlas vira UMA carta por lance (a vez continua dele até a segunda) e só lembra
das cartas que já foram viradas na mesa, com chance por nível (fácil 35%, médio 70%,
difícil 100%). Ele nunca olha carta que ninguém virou.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QPolygonF

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

SIMBOLOS = ["★", "♥", "☀", "☂", "♪", "⚓", "☘", "✿", "☕", "✈", "⚡", "❄"]
NOMES = ["estrela", "coração", "sol", "guarda-chuva", "nota musical", "âncora", "trevo",
         "flor", "xícara", "avião", "raio", "floco de neve"]
CORES = ["amarelo", "humano", "pessego", "ceu", "lilas", "atlas", "verde", "humano", "pessego",
         "ceu", "amarelo", "branco"]
COLUNAS, LINHAS = 5, 4
PARES = 10
LEMBRAR = {"facil": 0.35, "medio": 0.7, "dificil": 1.0}


class Memoria(Jogo):
    id = "memoria"
    titulo = "Jogo da memória"
    subtitulo = "Ache os pares antes de mim"
    voz = "o número da carta de 1 a 20 (contando da esquerda, linha por linha)"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.cartas = [s for s in range(PARES) for _ in (0, 1)]
        self.rng.shuffle(self.cartas)
        self.achadas: dict[int, str] = {}       # índice -> quem achou
        self.abertas: list[int] = []
        self.pares = {HUMANO: 0, ATLAS: 0}
        self.lembra: dict[int, int] = {}        # memória do Atlas: índice -> símbolo
        self.vistas: set[int] = set()           # tudo que já foi virado na mesa

    # ------------------------------------------------------------ regras
    def _pode(self, i) -> bool:
        return isinstance(i, int) and 0 <= i < len(self.cartas) and i not in self.achadas \
            and i not in self.abertas

    def _virar(self, quem: str, i: int) -> Evento:
        conhecida_antes = any(j != i and j in self.vistas and j not in self.achadas
                              and self.cartas[j] == self.cartas[i] for j in range(len(self.cartas)))
        self.abertas.append(i)
        self.vistas.add(i)
        for j in self.abertas:                  # o Atlas vê o que está na mesa (e às vezes esquece)
            if j not in self.lembra and self.rng.random() < LEMBRAR[self.nivel]:
                self.lembra[j] = self.cartas[j]
        nome = NOMES[self.cartas[i]]
        if len(self.abertas) < 2:
            return self._registrar(Evento(quem, f"virou {_artigo(nome)}", "", [i]))
        a, b = self.abertas
        if self.cartas[a] == self.cartas[b]:
            self.achadas[a] = self.achadas[b] = quem
            self.pares[quem] += 1
            self.abertas = []
            if len(self.achadas) == len(self.cartas):
                p1, p2 = self.pares[HUMANO], self.pares[ATLAS]
                self.vencedor = HUMANO if p1 > p2 else ATLAS if p2 > p1 else EMPATE
            return self._registrar(Evento(quem, f"achou o par de {nome}", "boa", [i]))
        # errou: as duas ficam à mostra e a vez passa
        self.precisa_limpar = True
        self.vez = outro(quem)
        qual = "ruim" if conhecida_antes else ""
        return self._registrar(Evento(quem, f"errou o par (virou {nome})", qual, [i]))

    def limpar(self):
        self.abertas = []
        self.precisa_limpar = False

    def jogar_humano(self, i) -> Evento:
        self._vez_de_humano()
        if not self._pode(i):
            raise Invalido("Essa carta não dá para virar.")
        return self._virar(HUMANO, i)

    def lance_atlas(self):
        """Só usa self.lembra (o que viu) e a carta já aberta na mesa."""
        livres = [i for i in range(len(self.cartas)) if self._pode(i)]
        desconhecidas = [i for i in livres if i not in self.lembra]
        if not self.abertas:
            por_simbolo: dict[int, list] = {}
            for i, s in self.lembra.items():
                if i in livres:
                    por_simbolo.setdefault(s, []).append(i)
            pares = [v for v in por_simbolo.values() if len(v) >= 2]
            if pares and not ia.errar(self.nivel, self.rng):
                return pares[0][0]
            return self.rng.choice(desconhecidas or livres)
        aberta = self.abertas[0]
        simbolo = self.cartas[aberta]           # está virada na mesa: todo mundo vê
        par = [i for i, s in self.lembra.items() if s == simbolo and i in livres]
        if par and not ia.errar(self.nivel, self.rng):
            return par[0]
        return self.rng.choice(desconhecidas or livres)

    def aplicar_atlas(self, i) -> Evento:
        if not self._pode(i):
            i = next(j for j in range(len(self.cartas)) if self._pode(j))
        return self._virar(ATLAS, i)

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        for palavra in t.replace(",", " ").split():
            if palavra.isdigit() and 1 <= int(palavra) <= len(self.cartas):
                return int(palavra) - 1
        raise Invalido("Fala o número da carta, de 1 a 20.")

    def placar_jogo(self) -> str:
        return f"pares: usuário {self.pares[HUMANO]}, você {self.pares[ATLAS]}"

    def estado_texto(self) -> str:
        return f"{PARES - len(self.achadas) // 2} pares escondidos"

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        larg = min(ret.width() / COLUNAS, ret.height() / LINHAS * 0.78)
        alt = larg / 0.78
        g = QRectF(0, 0, larg * COLUNAS, alt * LINHAS)
        g.moveCenter(ret.center())
        return g, larg, alt

    def _ret_carta(self, i, ret):
        g, larg, alt = self._grade(ret)
        c, l = i % COLUNAS, i // COLUNAS
        return QRectF(g.left() + c * larg + 8, g.top() + l * alt + 8, larg - 16, alt - 16)

    def centro_alvo(self, i, ret):
        return self._ret_carta(i, ret).center()

    def chave_hover(self, x, y, ret):
        if self.terminou or self.vez != HUMANO or self.precisa_limpar:
            return None
        i = self.clique(x, y, ret)
        if i is None or i in self.abertas or i in self.achadas:
            return None
        return i

    def ponto_demo(self, ret):
        for i in range(len(self.cartas)):
            if i not in self.abertas and i not in self.achadas:
                return self.centro_alvo(i, ret)
        return None

    def desenhar(self, p, ret, anim=None):
        alvo = self.ultimo.alvos[0] if self.ultimo and self.ultimo.alvos else None
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        for i, s in enumerate(self.cartas):
            r = self._ret_carta(i, ret)
            aberta = i in self.abertas or i in self.achadas
            larg, lev = 1.0, 0.0
            if i == alvo and anim is not None and anim < 1:
                u = pt.trecho(anim, 0.3, 0.85)               # vira de lado, levantando
                larg = abs(math.cos(math.pi * u))
                lev = math.sin(math.pi * u)
                aberta = aberta and u >= 0.5
            if i == hov:
                lev = max(lev, 0.5 * self.brilho_hover)
            rr = QRectF(r).translated(0, -10 * lev)
            p.save()
            p.translate(rr.center())
            p.scale(max(0.03, larg), 1.0)
            p.translate(-rr.center())
            pt.sombra(p, rr, 16, 10 + 14 * lev, int(110 + 60 * lev), 5 + 8 * lev)
            if not aberta:
                _verso(p, rr, i + 1, i == hov)
            else:
                dono = self.achadas.get(i)
                pt.superficie(p, rr, "#F6F2EA", 16)
                if dono:
                    p.save()
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(pt.cor(dono), 5))
                    p.drawRoundedRect(rr.adjusted(2.5, 2.5, -2.5, -2.5), 14, 14)
                    p.restore()
                simbolo(p, s, rr.center(), min(rr.width(), rr.height()) * 0.3, QColor(CORES_FIG[s]))
            p.restore()
        if self.ultimo and self.ultimo.quem == ATLAS and alvo is not None:
            pt.mini_gotinha(p, self.centro_alvo(alvo, ret), anim)

    def clique(self, x, y, ret):
        for i in range(len(self.cartas)):
            if self._ret_carta(i, ret).contains(QPointF(x, y)):
                return i
        return None


def _artigo(nome: str) -> str:
    fem = nome in ("estrela", "flor", "xícara", "âncora", "nota musical")
    return ("uma " if fem else "um ") + nome


# ---------------------------------------------------------------- desenhos das cartas
CORES_FIG = ["#F2B400", "#FF5C93", "#FF8A3D", "#3F8EF0", "#8B6BFF", "#2B8FB5", "#3FAF4A",
             "#FF6FB0", "#C8743A", "#3F8EF0", "#F2B400", "#59B6FF"]


def _verso(p, r: QRectF, n: int, hover: bool):
    """Costas da carta: azul-noite com losangos finos e a gotinha no meio, número no canto."""
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor("#34437E" if hover else "#2B3768"))
    g.setColorAt(1, QColor("#1E2650"))
    p.save()
    path = QPainterPath()
    path.addRoundedRect(r, 16, 16)
    p.setClipPath(path)
    p.fillRect(r, g)
    p.setPen(QPen(QColor(255, 255, 255, 16), 1.2))
    passo = r.width() / 5
    k = -r.height()
    while k < r.width() + r.height():
        p.drawLine(QPointF(r.left() + k, r.top()), QPointF(r.left() + k + r.height(), r.bottom()))
        p.drawLine(QPointF(r.left() + k + r.height(), r.top()), QPointF(r.left() + k, r.bottom()))
        k += passo
    p.setClipping(False)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 55 if hover else 30), 2))
    p.drawRoundedRect(r.adjusted(7, 7, -7, -7), 11, 11)
    p.restore()
    pt.gotinha(p, r.center() + QPointF(0, 2), r.width() * 0.32, "feliz", opac=0.9, sombra_chao=False)
    pt.texto(p, QRectF(r.left() + 14, r.top() + 10, 40, 22), str(n), 14, QColor(255, 255, 255, 110),
             Qt.AlignLeft | Qt.AlignVCenter, 700, quebra=False)


def _estrela_path(c: QPointF, r_ext: float, r_int: float, pontas: int = 5) -> QPainterPath:
    path = QPainterPath()
    for k in range(pontas * 2):
        a = -math.pi / 2 + k * math.pi / pontas
        rr = r_ext if k % 2 == 0 else r_int
        pto = QPointF(c.x() + math.cos(a) * rr, c.y() + math.sin(a) * rr)
        if k == 0:
            path.moveTo(pto)
        else:
            path.lineTo(pto)
    path.closeSubpath()
    return path


def simbolo(p, s: int, c: QPointF, t: float, cor: QColor):
    """Os 12 desenhos da memória (vetor, cada um com sua cor), cabem num círculo de raio t."""
    p.save()
    escuro = cor.darker(135)
    p.setPen(Qt.NoPen)
    p.setBrush(cor)
    if s == 0:          # estrela
        p.setPen(QPen(escuro, t * 0.06, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(_estrela_path(c, t, t * 0.45))
    elif s == 1:        # coração
        path = QPainterPath(QPointF(c.x(), c.y() + t * 0.85))
        path.cubicTo(c.x() - t * 1.25, c.y() + t * 0.05, c.x() - t * 0.75, c.y() - t * 0.95, c.x(), c.y() - t * 0.35)
        path.cubicTo(c.x() + t * 0.75, c.y() - t * 0.95, c.x() + t * 1.25, c.y() + t * 0.05, c.x(), c.y() + t * 0.85)
        p.drawPath(path)
    elif s == 2:        # sol
        p.setPen(QPen(cor, t * 0.13, Qt.SolidLine, Qt.RoundCap))
        for k in range(8):
            a = k * math.pi / 4
            p.drawLine(QPointF(c.x() + math.cos(a) * t * 0.68, c.y() + math.sin(a) * t * 0.68),
                       QPointF(c.x() + math.cos(a) * t * 0.98, c.y() + math.sin(a) * t * 0.98))
        p.setPen(Qt.NoPen)
        p.drawEllipse(c, t * 0.48, t * 0.48)
    elif s == 3:        # guarda-chuva
        topo = QPainterPath(QPointF(c.x() - t, c.y()))
        topo.cubicTo(c.x() - t, c.y() - t * 1.05, c.x() + t, c.y() - t * 1.05, c.x() + t, c.y())
        for k in range(4):
            x0 = c.x() + t - k * t * 0.5
            topo.quadTo(QPointF(x0 - t * 0.25, c.y() - t * 0.2), QPointF(x0 - t * 0.5, c.y()))
        p.drawPath(topo)
        p.setPen(QPen(escuro, t * 0.1, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(c.x(), c.y()), QPointF(c.x(), c.y() + t * 0.75))
        p.drawArc(QRectF(c.x() - t * 0.3, c.y() + t * 0.55, t * 0.3, t * 0.4), 0, -180 * 16)
    elif s == 4:        # nota musical
        p.drawEllipse(QPointF(c.x() - t * 0.35, c.y() + t * 0.6), t * 0.32, t * 0.25)
        p.drawEllipse(QPointF(c.x() + t * 0.55, c.y() + t * 0.42), t * 0.32, t * 0.25)
        p.setPen(QPen(cor, t * 0.12, Qt.SolidLine, Qt.FlatCap))
        p.drawLine(QPointF(c.x() - t * 0.08, c.y() + t * 0.6), QPointF(c.x() - t * 0.08, c.y() - t * 0.75))
        p.drawLine(QPointF(c.x() + t * 0.82, c.y() + t * 0.42), QPointF(c.x() + t * 0.82, c.y() - t * 0.93))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(c.x() - t * 0.14, c.y() - t * 0.75), QPointF(c.x() + t * 0.88, c.y() - t * 0.98),
                                 QPointF(c.x() + t * 0.88, c.y() - t * 0.68), QPointF(c.x() - t * 0.14, c.y() - t * 0.45)]))
    elif s == 5:        # âncora
        p.setPen(QPen(cor, t * 0.16, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(c.x(), c.y() - t * 0.72), t * 0.18, t * 0.18)
        p.drawLine(QPointF(c.x(), c.y() - t * 0.54), QPointF(c.x(), c.y() + t * 0.85))
        p.drawLine(QPointF(c.x() - t * 0.42, c.y() - t * 0.3), QPointF(c.x() + t * 0.42, c.y() - t * 0.3))
        p.drawArc(QRectF(c.x() - t * 0.8, c.y() - t * 0.25, t * 1.6, t * 1.1), 200 * 16, 140 * 16)
    elif s == 6:        # trevo
        for a in (-90, 30, 150):
            r_ = math.radians(a)
            cc = QPointF(c.x() + math.cos(r_) * t * 0.38, c.y() - t * 0.12 + math.sin(r_) * t * 0.38)
            p.drawEllipse(cc, t * 0.36, t * 0.36)
        p.setPen(QPen(escuro, t * 0.1, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath(QPointF(c.x(), c.y()))
        path.quadTo(QPointF(c.x() + t * 0.1, c.y() + t * 0.6), QPointF(c.x() + t * 0.35, c.y() + t * 0.95))
        p.drawPath(path)
    elif s == 7:        # flor
        for k in range(5):
            a = math.radians(k * 72 - 90)
            p.drawEllipse(QPointF(c.x() + math.cos(a) * t * 0.5, c.y() + math.sin(a) * t * 0.5), t * 0.38, t * 0.38)
        p.setBrush(QColor("#FFD36E"))
        p.drawEllipse(c, t * 0.3, t * 0.3)
    elif s == 8:        # xícara
        p.drawRoundedRect(QRectF(c.x() - t * 0.7, c.y() - t * 0.35, t * 1.2, t * 0.95), t * 0.2, t * 0.2)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(cor, t * 0.14))
        p.drawEllipse(QPointF(c.x() + t * 0.6, c.y() + t * 0.1), t * 0.24, t * 0.24)
        p.setPen(QPen(escuro, t * 0.1, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(c.x() - t * 0.9, c.y() + t * 0.78), QPointF(c.x() + t * 0.7, c.y() + t * 0.78))
        p.setPen(QPen(QColor(150, 150, 160), t * 0.08, Qt.SolidLine, Qt.RoundCap))
        for dx in (-0.35, 0.0):
            fumo = QPainterPath(QPointF(c.x() + t * dx, c.y() - t * 0.5))
            fumo.cubicTo(QPointF(c.x() + t * (dx - 0.15), c.y() - t * 0.7), QPointF(c.x() + t * (dx + 0.15), c.y() - t * 0.8),
                         QPointF(c.x() + t * dx, c.y() - t * 1.0))
            p.drawPath(fumo)
    elif s == 9:        # avião
        p.translate(c)
        p.rotate(-35)
        p.drawRoundedRect(QRectF(-t * 0.95, -t * 0.14, t * 1.9, t * 0.28), t * 0.14, t * 0.14)
        for sy in (-1, 1):
            p.drawPolygon(QPolygonF([QPointF(-t * 0.15, 0), QPointF(t * 0.25, 0),
                                     QPointF(-t * 0.25, sy * t * 0.85), QPointF(-t * 0.45, sy * t * 0.85)]))
            p.drawPolygon(QPolygonF([QPointF(-t * 0.75, 0), QPointF(-t * 0.55, 0),
                                     QPointF(-t * 0.85, sy * t * 0.4), QPointF(-t * 0.95, sy * t * 0.4)]))
    elif s == 10:       # raio
        p.setPen(QPen(escuro, t * 0.06, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolygon(QPolygonF([QPointF(c.x() + t * 0.2, c.y() - t), QPointF(c.x() - t * 0.55, c.y() + t * 0.12),
                                 QPointF(c.x() - t * 0.02, c.y() + t * 0.12), QPointF(c.x() - t * 0.25, c.y() + t),
                                 QPointF(c.x() + t * 0.55, c.y() - t * 0.15), QPointF(c.x() + t * 0.02, c.y() - t * 0.15)]))
    else:               # floco de neve
        p.setPen(QPen(cor, t * 0.12, Qt.SolidLine, Qt.RoundCap))
        for k in range(6):
            a = math.radians(k * 60)
            p.drawLine(c, QPointF(c.x() + math.cos(a) * t, c.y() + math.sin(a) * t))
            meio = QPointF(c.x() + math.cos(a) * t * 0.6, c.y() + math.sin(a) * t * 0.6)
            for d in (-0.5, 0.5):
                b_ = a + d
                p.drawLine(meio, QPointF(meio.x() + math.cos(b_) * t * 0.3, meio.y() + math.sin(b_) * t * 0.3))
    p.restore()
