"""Campo minado em dupla: o usuário e o Atlas revezam no MESMO campo (12x10, 20 minas).

Cada casa aberta vale 1 ponto para quem abriu (a abertura em cascata conta todas).
Quem abrir uma mina perde na hora. Abertas todas as casas seguras, ganha quem tem mais pontos.
O primeiro clique da partida é seguro (as minas são sorteadas depois, longe dele).
IA: difícil deduz casas certamente seguras (regras simples + subconjuntos) e, sem certeza,
pega a menor probabilidade; médio só a regra simples; fácil chuta muito.
Fala: "C4" (coluna A a L, linha 1 a 10).
"""
from __future__ import annotations

import math
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

COLS, LINS, MINAS = 12, 10, 20
LETRAS = "ABCDEFGHIJKL"
CORES_NUM = {1: "#7CC4FF", 2: "#A6E88A", 3: "#FF7A86", 4: "#C3B2FF", 5: "#FFB088", 6: "#7FE3C4",
             7: "#FFD36E", 8: "#F4F4F6"}


def vizinhos(c, l):
    for dc in (-1, 0, 1):
        for dl in (-1, 0, 1):
            if (dc or dl) and 0 <= c + dc < COLS and 0 <= l + dl < LINS:
                yield c + dc, l + dl


class Minado(Jogo):
    id = "minado"
    titulo = "Campo minado"
    subtitulo = "Em dupla: quem pisar na mina perde"
    voz = "a casa para abrir, tipo 'C4' (coluna A a L, linha 1 a 10)"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.minas: set = set()
        self.abertas: dict = {}         # casa -> quem abriu
        self.pontos = {HUMANO: 0, ATLAS: 0}
        self.explodiu = None
        self.recem: dict = {}           # casas do último lance -> atraso da animação (0..0,5)

    def numero(self, casa) -> int:
        return sum(1 for v in vizinhos(*casa) if v in self.minas)

    def _sortear(self, primeira):
        longe = {primeira, *vizinhos(*primeira)}
        livres = [(c, l) for c in range(COLS) for l in range(LINS) if (c, l) not in longe]
        self.minas = set(self.rng.sample(livres, MINAS))

    def _abrir(self, quem, casa) -> Evento:
        if not self.minas:
            self._sortear(casa)
        qual = ""
        if quem == HUMANO and casa not in self._seguras_simples():
            qual = "ruim" if self._seguras_simples() else ""
        self.recem = {}
        if casa in self.minas:
            self.explodiu = casa
            self.vencedor = outro(quem)
            return self._registrar(Evento(quem, "pisou numa mina", "ruim", [casa]))
        fila, novas = [casa], []
        while fila:
            x = fila.pop()
            if x in self.abertas or x in self.minas:
                continue
            self.abertas[x] = quem
            novas.append(x)
            if self.numero(x) == 0:
                fila.extend(v for v in vizinhos(*x) if v not in self.abertas)
        self.pontos[quem] += len(novas)
        self.recem = {x: min(0.5, 0.05 * max(abs(x[0] - casa[0]), abs(x[1] - casa[1]))) for x in novas}
        if len(novas) >= 8 and quem == HUMANO:
            qual = "boa"
        if len(self.abertas) == COLS * LINS - MINAS:
            a, b = self.pontos[HUMANO], self.pontos[ATLAS]
            self.vencedor = HUMANO if a > b else ATLAS if b > a else EMPATE
        self.vez = outro(quem)
        texto = f"abriu {len(novas)} casa" + ("s" if len(novas) > 1 else "")
        return self._registrar(Evento(quem, texto, qual, [casa]))

    def _valida(self, casa):
        if not (isinstance(casa, tuple) and len(casa) == 2 and 0 <= casa[0] < COLS and 0 <= casa[1] < LINS):
            raise Invalido("Essa casa não existe.")
        if casa in self.abertas:
            raise Invalido("Essa já está aberta.")

    def jogar_humano(self, casa) -> Evento:
        self._vez_de_humano()
        self._valida(casa)
        return self._abrir(HUMANO, casa)

    def aplicar_atlas(self, casa) -> Evento:
        return self._abrir(ATLAS, casa)

    # ------------------------------------------------------------ IA (só vê o que está aberto)
    def _fechadas(self):
        return [(c, l) for c in range(COLS) for l in range(LINS) if (c, l) not in self.abertas]

    def _restricoes(self):
        """[(conjunto de vizinhos fechados, minas que faltam)] de cada número aberto."""
        out = []
        for casa in self.abertas:
            fech = frozenset(v for v in vizinhos(*casa) if v not in self.abertas)
            if fech:
                out.append((fech, self.numero(casa)))
        return out

    def _deduzir(self, profundo: bool):
        """(seguras, minas) certas pelo que está aberto."""
        restr = self._restricoes()
        minas, seguras = set(), set()
        mudou = True
        while mudou:
            mudou = False
            reduz = []
            for fech, n in restr:
                f = fech - seguras
                k = n - len(f & minas)
                f = f - minas
                reduz.append((f, k))
                if not f:
                    continue
                if k == 0:
                    seguras |= f
                    mudou = True
                elif k == len(f):
                    minas |= f
                    mudou = True
            if profundo and not mudou:
                for a, ka in reduz:
                    for b, kb in reduz:
                        if a and a < b:
                            d = b - a
                            if kb - ka == 0 and not d <= seguras:
                                seguras |= d
                                mudou = True
                            elif kb - ka == len(d) and not d <= minas:
                                minas |= d
                                mudou = True
            if not profundo:
                break
        return seguras - set(self.abertas), minas

    def _seguras_simples(self):
        if not self.minas:
            return set()
        return self._deduzir(False)[0]

    def lance_atlas(self):
        fechadas = self._fechadas()
        if not self.minas:
            return (COLS // 2 + self.rng.randint(-2, 1), LINS // 2 + self.rng.randint(-2, 1))
        if ia.errar(self.nivel, self.rng):
            return self.rng.choice(fechadas)
        seguras, minas = self._deduzir(self.nivel == "dificil")
        if seguras:
            return self.rng.choice(sorted(seguras))
        cand = [x for x in fechadas if x not in minas] or fechadas
        if self.nivel != "dificil":
            return self.rng.choice(cand)
        prob = {}
        for fech, n in self._restricoes():
            f = fech - minas
            k = n - len(fech & minas)
            if f:
                for x in f:
                    prob[x] = max(prob.get(x, 0.0), k / len(f))
        fronteira = set(prob)
        resto = [x for x in cand if x not in fronteira]
        faltam = MINAS - len(minas) - sum(prob.values()) * 0.5
        p_resto = max(0.0, faltam) / max(1, len(resto))
        return min(cand, key=lambda x: (prob.get(x, p_resto), self.rng.random()))

    def acao_falada(self, texto: str):
        m = re.search(r"\b([a-l])\s*-?\s*(10|[1-9])\b", sem_acento(texto))
        if not m:
            raise Invalido("Fala a casa tipo C4.")
        return (LETRAS.index(m.group(1).upper()), int(m.group(2)) - 1)

    def placar_jogo(self) -> str:
        return f"pontos: usuário {self.pontos[HUMANO]}, Atlas {self.pontos[ATLAS]}"

    def estado_texto(self) -> str:
        return f"faltam {COLS * LINS - MINAS - len(self.abertas)} casas seguras"

    # ------------------------------------------------------------ tela
    GRAMA = (QColor("#4E9A55"), QColor("#468E4D"))
    TERRA = (QColor("#3B3129"), QColor("#40352C"))

    def _grade(self, ret):
        return pt.quadrado_que_cabe(ret.adjusted(30, 64, 0, -26), COLS, LINS, 22)

    def centro_alvo(self, casa, ret):
        g, t = self._grade(ret)
        return QPointF(g.left() + (casa[0] + 0.5) * t, g.top() + (casa[1] + 0.5) * t)

    def chave_hover(self, x, y, ret):
        if self.terminou or self.vez != HUMANO:
            return None
        casa = self.clique(x, y, ret)
        return casa if casa is not None and casa not in self.abertas else None

    def ponto_demo(self, ret):
        for casa in ((5, 4), (6, 5), (2, 2), (9, 7)):
            if casa not in self.abertas:
                return self.centro_alvo(casa, ret)
        return None

    def _grama(self, p, x: QRectF, casa, t, claro: float = 0.0, escala: float = 1.0, alfa: float = 1.0):
        """Torrão de grama levantado: bisel, tufinhos e luz no alto."""
        if escala <= 0.02 or alfa <= 0.02:
            return
        c, l = casa
        base = self.GRAMA[(c + l) % 2]
        if claro:
            base = pt.misturar(base, "#7BC47F", 0.35 * claro)
        r = QRectF(x)
        if escala != 1.0:
            r = QRectF(0, 0, x.width() * escala, x.height() * escala)
            r.moveCenter(x.center())
        p.save()
        p.setOpacity(p.opacity() * alfa)
        p.setPen(Qt.NoPen)
        raio = t * 0.14
        p.setBrush(base.darker(150))                     # a lateral do torrão
        p.drawRoundedRect(r.translated(0, t * 0.06), raio, raio)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, base.lighter(118))
        g.setColorAt(1, base.darker(108))
        p.setBrush(g)
        p.drawRoundedRect(r, raio, raio)
        # tufinhos (fixos por casa)
        p.setPen(QPen(base.lighter(135), max(1.0, t * 0.03), Qt.SolidLine, Qt.RoundCap))
        for k in range(3):
            sx = ((c * 31 + l * 17 + k * 47) % 100) / 100.0
            sy = ((c * 13 + l * 29 + k * 61) % 100) / 100.0
            px_ = r.left() + r.width() * (0.18 + 0.64 * sx)
            py_ = r.top() + r.height() * (0.3 + 0.5 * sy)
            h = t * 0.11
            p.drawLine(QPointF(px_, py_), QPointF(px_ - h * 0.35, py_ - h))
            p.drawLine(QPointF(px_, py_), QPointF(px_ + h * 0.3, py_ - h * 0.85))
        p.setPen(QPen(QColor(255, 255, 255, 46), 1.3))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(r.left() + raio, r.top() + 1.2), QPointF(r.right() - raio, r.top() + 1.2))
        p.restore()

    def _mina(self, p, c: QPointF, r: float, explodiu=False, escala=1.0):
        if escala <= 0.02:
            return
        r *= escala
        p.save()
        if explodiu:
            g = QRadialGradient(c, r * 2.6)
            g.setColorAt(0, QColor(255, 120, 90, 200))
            g.setColorAt(0.5, QColor(255, 80, 70, 90))
            g.setColorAt(1, QColor(255, 60, 60, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(c, r * 2.6, r * 2.6)
        p.setPen(QPen(QColor("#15151A"), r * 0.22, Qt.SolidLine, Qt.RoundCap))
        for k in range(8):
            a = math.radians(k * 45 + 22.5)
            p.drawLine(QPointF(c.x() + math.cos(a) * r * 0.6, c.y() + math.sin(a) * r * 0.6),
                       QPointF(c.x() + math.cos(a) * r * 1.3, c.y() + math.sin(a) * r * 1.3))
        p.restore()
        pt.disco(p, c, r, "#2A2A33" if not explodiu else "#5A2A30", sombra_chao=False)

    def desenhar(self, p, ret, anim=None):
        g, t = self._grade(ret)
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        ultimo = self.ultimo.alvos[0] if self.ultimo else None
        animando = anim is not None and anim < 1 and ultimo is not None
        novas = self.recem if animando else {}
        # placar no alto: pílula de cada um e as minas no meio
        meio = QPointF(g.center().x(), ret.top() + 24)
        for lado, quem, nome_ in ((-1, HUMANO, "Você"), (1, ATLAS, "Atlas")):
            pil = QRectF(0, 0, 170, 46)
            pil.moveCenter(meio + QPointF(lado * 175, 0))
            vez = self.vez == quem and not self.terminou
            pt.superficie(p, pil, "card", 23, elevacao=0.2, borda=pt.cor(quem, 150 if vez else 40))
            pt.texto(p, pil.adjusted(20, 0, 0, 0), nome_, 17, "texto2", Qt.AlignLeft | Qt.AlignVCenter,
                     peso=650, quebra=False)
            pt.texto(p, pil.adjusted(0, 0, -20, 0), str(self.pontos[quem]), 26, quem,
                     Qt.AlignRight | Qt.AlignVCenter, display=True, quebra=False)
        self._mina(p, meio + QPointF(-22, 0), 9)
        pt.texto(p, QRectF(meio.x() - 6, meio.y() - 16, 60, 32), str(MINAS), 20, "texto", Qt.AlignLeft | Qt.AlignVCenter,
                 display=True, quebra=False)
        # moldura e chão
        pt.tabuleiro(p, g, "#3A3A2E", raio=22, moldura=14)
        p.save()
        p.setPen(Qt.NoPen)
        for c in range(COLS):
            for l in range(LINS):
                p.setBrush(self.TERRA[(c + l) % 2])
                p.drawRect(QRectF(g.left() + c * t, g.top() + l * t, t + 0.5, t + 0.5))
        p.restore()
        chao = QPainterPath()
        chao.addRoundedRect(g, 8, 8)
        pt.textura(p, chao, 1.0, semente=61)
        # casas abertas: dono (tinta leve), sombra da grama vizinha e o número
        for casa, dono in self.abertas.items():
            c, l = casa
            x = QRectF(g.left() + c * t, g.top() + l * t, t, t)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(pt.cor(dono, 30))
            p.drawRect(x)
            for (dc, dl, a, b) in ((0, -1, x.topLeft(), QPointF(x.left(), x.top() + t * 0.22)),
                                   (-1, 0, x.topLeft(), QPointF(x.left() + t * 0.18, x.top()))):
                viz = (c + dc, l + dl)
                if 0 <= viz[0] < COLS and 0 <= viz[1] < LINS and viz not in self.abertas:
                    sg = QLinearGradient(a, b)
                    sg.setColorAt(0, QColor(0, 0, 0, 110))
                    sg.setColorAt(1, QColor(0, 0, 0, 0))
                    p.setBrush(sg)
                    p.drawRect(x)
            p.restore()
            n = self.numero(casa)
            if n:
                k = 1.0
                if casa in novas:
                    k = pt.sair_back(pt.trecho(anim, novas[casa] + 0.12, novas[casa] + 0.4), 2.2)
                if k > 0.02:
                    rr = QRectF(0, 0, t * k, t * k)
                    rr.moveCenter(x.center())
                    pt.texto(p, rr.translated(0, t * 0.03), str(n), t * 0.52 * k, QColor(0, 0, 0, 120),
                             display=True, quebra=False)
                    pt.texto(p, rr, str(n), t * 0.52 * k, CORES_NUM[n], display=True, quebra=False)
        # grama (casas fechadas) e a que acabou de abrir saindo
        for c in range(COLS):
            for l in range(LINS):
                casa = (c, l)
                x = QRectF(g.left() + c * t + 1.5, g.top() + l * t + 1.5, t - 3, t - 3.5)
                if casa in self.abertas:
                    if casa in novas:
                        u = pt.trecho(anim, novas[casa], novas[casa] + 0.22)
                        if u < 1:
                            self._grama(p, x.translated(0, -t * 0.25 * u), casa, t, 0.0, 1 - 0.35 * u, 1 - u)
                    continue
                if (self.terminou and casa in self.minas) or casa == self.explodiu:
                    continue
                em_cima = hov == casa
                self._grama(p, x.translated(0, -2 * em_cima * self.brilho_hover), casa, t,
                            claro=float(em_cima) * self.brilho_hover)
        # minas no fim
        for casa in (self.minas if self.terminou else ()):
            ctr = self.centro_alvo(casa, ret)
            esc = 1.0
            if animando and casa != self.explodiu:
                d = max(abs(casa[0] - ultimo[0]), abs(casa[1] - ultimo[1]))
                esc = pt.sair_back(pt.trecho(anim, 0.2 + d * 0.04, 0.5 + d * 0.04), 2.0)
            elif animando:
                esc = pt.sair_back(pt.trecho(anim, 0.0, 0.3), 2.4)
            self._mina(p, ctr, t * 0.22, casa == self.explodiu, esc)
        # último lance
        if ultimo is not None and not animando and ultimo in self.abertas:
            c, l = ultimo
            pt.brilho_casa(p, QRectF(g.left() + c * t + 2, g.top() + l * t + 2, t - 4, t - 4),
                           self.ultimo.quem, 0.8, 6)
        # coordenadas (para falar "C4")
        for c in range(COLS):
            pt.texto(p, QRectF(g.left() + c * t, g.bottom() + 16, t, 20), LETRAS[c], 13, "apagado",
                     peso=700, quebra=False)
        for l in range(LINS):
            pt.texto(p, QRectF(g.left() - 44, g.top() + l * t, 22, t), str(l + 1), 13, "apagado",
                     peso=700, quebra=False)
        if self.ultimo and self.ultimo.quem == ATLAS and ultimo is not None:
            pt.mini_gotinha(p, self.centro_alvo(ultimo, ret), anim, tamanho=t * 0.9)

    def clique(self, x, y, ret):
        g, t = self._grade(ret)
        return pt.casa_em(g, t, x, y, COLS, LINS)
