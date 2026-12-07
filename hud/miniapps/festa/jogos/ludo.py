"""Ludo a dois: usuário (rosa, canto de cima à esquerda) x Atlas (menta, canto de baixo à direita).

Regras: 4 peões cada; o peão sai da base só com 6; tirou 6 joga de novo; cair em cima de um
peão do outro fora das casas seguras (as saídas e as estrelas) manda ele de volta para a base;
depois de dar a volta (51 casas) o peão entra na reta final (5 casas) e chega no centro com o
número exato. Ganha quem levar os 4 peões. Simplificação: sem bloqueio de dois peões.
O usuário clica no dado e depois no peão (se só tem um lance, ele anda sozinho).
IA: fácil aleatória; médio prefere capturar, sair da base e o peão mais adiantado;
difícil soma capturar, ficar seguro, sair, chegar e o risco de ser comido (peão inimigo até 6 atrás).
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

BASE, CHEGOU = -1, 56            # passos: -1 base; 0..50 volta; 51..55 reta final; 56 centro
INICIO = {HUMANO: 0, ATLAS: 26}
SEGURAS = {0, 8, 13, 21, 26, 34, 39, 47}


def _trilha():
    """As 52 casas da volta na grade 15x15 (coluna, linha), a partir da saída do usuário."""
    t = [(c, 6) for c in range(1, 6)]
    t += [(6, l) for l in range(5, -1, -1)]
    t += [(7, 0)]
    t += [(8, l) for l in range(0, 6)]
    t += [(c, 6) for c in range(9, 15)]
    t += [(14, 7)]
    t += [(c, 8) for c in range(14, 8, -1)]
    t += [(8, l) for l in range(9, 15)]
    t += [(7, 14)]
    t += [(6, l) for l in range(14, 8, -1)]
    t += [(c, 8) for c in range(5, -1, -1)]
    t += [(0, 7), (0, 6)]
    return t


TRILHA = _trilha()
assert len(TRILHA) == 52
RETA = {HUMANO: [(c, 7) for c in range(1, 6)], ATLAS: [(c, 7) for c in range(13, 8, -1)]}
BASES = {HUMANO: [(1.5, 1.5), (3.5, 1.5), (1.5, 3.5), (3.5, 3.5)],
         ATLAS: [(10.5, 10.5), (12.5, 10.5), (10.5, 12.5), (12.5, 12.5)]}


def absoluta(quem, passo):
    """Índice da casa na volta (0..51) ou None fora da volta."""
    return (INICIO[quem] + passo) % 52 if 0 <= passo <= 50 else None


class Ludo(Jogo):
    id = "ludo"
    titulo = "Ludo"
    subtitulo = "Dado, peões e muita zoeira"
    voz = "'joga o dado' e depois o peão: 'peão 1' a 'peão 4'"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.peoes = {HUMANO: [BASE] * 4, ATLAS: [BASE] * 4}
        self.dado = None               # valor rolado pelo usuário esperando escolher o peão
        self.ultimo_dado = None
        self.quem_dado = None          # quem rolou por último (cor do dado na tela)
        self.mov = None                # o último movimento, para a animação: dict

    # ------------------------------------------------------------ regras
    def lances(self, quem, d) -> list:
        out = []
        for i, s in enumerate(self.peoes[quem]):
            if s == BASE:
                if d == 6:
                    out.append(i)
            elif s != CHEGOU and s + d <= CHEGOU:
                out.append(i)
        return out

    def _destino(self, quem, i, d):
        s = self.peoes[quem][i]
        return 0 if s == BASE else s + d

    def _comidos(self, quem, destino) -> list:
        a = absoluta(quem, destino)
        if a is None or a in SEGURAS:
            return []
        o = outro(quem)
        return [j for j, s in enumerate(self.peoes[o]) if absoluta(o, s) == a]

    def _mover(self, quem, d, i, rolou: bool = True) -> Evento:
        self.ultimo_dado = d
        self.quem_dado = quem
        self.mov = None
        if i is None:
            self.vez = quem if d == 6 else outro(quem)
            return self._registrar(Evento(quem, f"tirou {d} e não tinha lance", "", []))
        dest = self._destino(quem, i, d)
        saiu = self.peoes[quem][i] == BASE
        comidos = self._comidos(quem, dest)
        self.mov = {"quem": quem, "i": i, "de": self.peoes[quem][i], "para": dest, "rolou": rolou,
                    "comidos": [(j, self.peoes[outro(quem)][j]) for j in comidos]}
        self.peoes[quem][i] = dest
        for j in comidos:
            self.peoes[outro(quem)][j] = BASE
        partes = [f"tirou {d}"]
        qual = ""
        if saiu:
            partes.append("tirou um peão da base")
        if comidos:
            partes.append("comeu um peão e mandou pra base")
            qual = "boa"
        if dest == CHEGOU:
            partes.append("levou um peão até o centro")
            qual = "boa"
        if quem == HUMANO and not comidos:
            opcoes = [k for k in self.lances(HUMANO, d) if k != i]
            # tinha como comer e não comeu (o dado já foi aplicado; confere no estado de antes)
            if any(self._comidos_antes(HUMANO, k, d, i, dest) for k in opcoes):
                qual = "ruim"
        if all(s == CHEGOU for s in self.peoes[quem]):
            self.vencedor = quem
        self.vez = quem if d == 6 else outro(quem)
        return self._registrar(Evento(quem, ", ".join(partes), qual, [(quem, i)]))

    def _comidos_antes(self, quem, k, d, i_movido, dest_movido):
        s = self.peoes[quem][k]
        dest = 0 if s == BASE else s + d
        return bool(self._comidos(quem, dest))

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        if acao == "dado":
            if self.dado is not None:
                raise Invalido("Já rolou: escolhe o peão.")
            d = self.rng.randint(1, 6)
            lances = self.lances(HUMANO, d)
            if len(lances) <= 1:
                return self._mover(HUMANO, d, lances[0] if lances else None)
            self.dado = d
            self.ultimo_dado = d
            self.quem_dado = HUMANO
            self.mov = None
            self.aviso = f"Tirou {d}! Escolhe o peão."
            return self._registrar(Evento(HUMANO, f"rolou {d}", "", []))
        if isinstance(acao, tuple) and acao[0] == "peao":
            if self.dado is None:
                raise Invalido("Primeiro joga o dado.")
            if acao[1] not in self.lances(HUMANO, self.dado):
                raise Invalido("Esse peão não pode andar com esse número.")
            d, self.dado = self.dado, None
            return self._mover(HUMANO, d, acao[1], rolou=False)
        raise Invalido("Clica no dado ou num peão.")

    def lance_atlas(self):
        d = self.rng.randint(1, 6)
        lances = self.lances(ATLAS, d)
        if not lances:
            return (d, None)
        if self.nivel == "facil" or ia.errar(self.nivel, self.rng):
            return (d, self.rng.choice(lances))
        return (d, max(lances, key=lambda i: (self._nota(i, d), self.rng.random())))

    def _nota(self, i, d) -> float:
        s = self.peoes[ATLAS][i]
        dest = self._destino(ATLAS, i, d)
        nota = 0.0
        if self._comidos(ATLAS, dest):
            nota += 50
        if s == BASE:
            nota += 20
        if dest == CHEGOU:
            nota += 30
        if self.nivel == "medio":
            return nota + dest * 0.1
        a = absoluta(ATLAS, dest)
        if a is not None and a in SEGURAS:
            nota += 12
        nota -= 18 * self._perigo(dest)
        nota += 10 * self._perigo(s) if s >= 0 else 0
        return nota + dest * 0.2

    def _perigo(self, passo) -> int:
        """Quantos peões do usuário podem cair nesta casa do Atlas no próximo dado."""
        a = absoluta(ATLAS, passo)
        if a is None or a in SEGURAS:
            return 0
        n = 0
        for s in self.peoes[HUMANO]:
            aa = absoluta(HUMANO, s)
            if aa is not None and 1 <= (a - aa) % 52 <= 6 and s + (a - aa) % 52 <= 50:
                n += 1
        return n

    def aplicar_atlas(self, lance) -> Evento:
        d, i = lance
        return self._mover(ATLAS, d, i)

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        if "dado" in t or "rola" in t or "joga" in t and "peao" not in t:
            return "dado"
        for n, p in enumerate(("1", "2", "3", "4"), 0):
            if p in t or ("um dois tres quatro".split()[n]) in t.split():
                return ("peao", n)
        raise Invalido("Fala 'joga o dado' ou 'peão 2'.")

    def placar_jogo(self) -> str:
        return (f"peões no centro: usuário {self.peoes[HUMANO].count(CHEGOU)}, "
                f"Atlas {self.peoes[ATLAS].count(CHEGOU)}")

    def estado_texto(self) -> str:
        return (f"peões na base: usuário {self.peoes[HUMANO].count(BASE)}, "
                f"Atlas {self.peoes[ATLAS].count(BASE)}")

    # ------------------------------------------------------------ tela
    sem_gotinha = True             # o peão do Atlas anda casa a casa: já se vê quem jogou
    PAPEL = QColor("#EFE7D9")
    CASA = QColor("#FBF7EF")
    TRACO = QColor("#D5C9B5")
    ENFEITE = {(9, 0): QColor("#E9D6A6"), (0, 9): QColor("#CFC6EA")}   # cantos de quem não joga

    def _grade(self, ret):
        return pt.quadrado_que_cabe(QRectF(ret.left(), ret.top(), ret.width() - 250, ret.height()),
                                    15, 15, 22)

    def _dado_ret(self, ret):
        return QRectF(ret.right() - 200, ret.center().y() - 110, 150, 150)

    def _celula(self, quem, passo, i, g, t):
        """Centro (QPointF) do peão i de `quem` se ele estivesse no passo `passo`."""
        if passo == BASE:
            c, l = BASES[quem][i]
            return QPointF(g.left() + c * t, g.top() + l * t)
        if passo == CHEGOU:
            dx = (-0.55 if quem == HUMANO else 0.55) + ((i % 2) - 0.5) * 0.36
            dy = (-0.55 if quem == HUMANO else 0.55) + ((i // 2) - 0.5) * 0.36
            return QPointF(g.left() + (7.5 + dx * 0.75) * t, g.top() + (7.5 + dy * 0.75) * t)
        c, l = TRILHA[absoluta(quem, passo)] if passo <= 50 else RETA[quem][passo - 51]
        return QPointF(g.left() + (c + 0.5) * t, g.top() + (l + 0.5) * t)

    def _ponto(self, quem, i, ret):
        g, t = self._grade(ret)
        return self._celula(quem, self.peoes[quem][i], i, g, t)

    def centro_alvo(self, alvo, ret):
        quem, i = alvo
        return self._ponto(quem, i, ret)

    def _pode_rolar(self):
        return self.vez == HUMANO and self.dado is None and not self.terminou

    def chave_hover(self, x, y, ret):
        a = self.clique(x, y, ret)
        if a == "dado" and self._pode_rolar():
            return a
        if isinstance(a, tuple) and self.dado and a[1] in self.lances(HUMANO, self.dado):
            return a
        return None

    def ponto_demo(self, ret):
        if self._pode_rolar():
            return self._dado_ret(ret).center()
        if self.dado:
            ls = self.lances(HUMANO, self.dado)
            if ls:
                return self._ponto(HUMANO, ls[0], ret)
        return None

    # ---- desenho
    def _tabuleiro(self, p, g, t):
        pt.tabuleiro(p, g, "#4A3B52", raio=26, moldura=16)
        p.save()
        p.setPen(Qt.NoPen)
        papel = QPainterPath()
        papel.addRoundedRect(g, 12, 12)
        gr = QLinearGradient(g.topLeft(), g.bottomRight())
        gr.setColorAt(0, self.PAPEL.lighter(104))
        gr.setColorAt(1, self.PAPEL.darker(106))
        p.setBrush(gr)
        p.drawPath(papel)
        pt.textura(p, papel, 0.7, semente=41)
        # quatro cantos: as duas bases de quem joga e dois enfeites
        cantos = {(0, 0): pt.cor(HUMANO), (9, 9): pt.cor(ATLAS)}
        cantos.update(self.ENFEITE)
        for (c0, l0), cc in cantos.items():
            q = QRectF(g.left() + c0 * t + 5, g.top() + l0 * t + 5, 6 * t - 10, 6 * t - 10)
            jog = (c0, l0) in ((0, 0), (9, 9))
            gq = QLinearGradient(q.topLeft(), q.bottomRight())
            gq.setColorAt(0, cc.lighter(108))
            gq.setColorAt(1, cc.darker(118 if jog else 108))
            p.setBrush(gq)
            p.drawRoundedRect(q, t * 0.5, t * 0.5)
            pt.textura(p, q, 0.5, semente=c0 + l0)
            dentro = q.adjusted(t * 0.7, t * 0.7, -t * 0.7, -t * 0.7)
            p.setBrush(QColor(255, 255, 255, 235 if jog else 150))
            p.drawRoundedRect(dentro, t * 0.45, t * 0.45)
            if jog:                                     # as quatro covinhas dos peões
                quem = HUMANO if c0 == 0 else ATLAS
                for (bc, bl) in BASES[quem]:
                    ctr = QPointF(g.left() + bc * t, g.top() + bl * t + t * 0.2)
                    cov = QRadialGradient(ctr + QPointF(0, -t * 0.08), t * 0.42)
                    cov.setColorAt(0, cc.darker(135))
                    cov.setColorAt(1, cc.darker(105))
                    p.setBrush(cov)
                    p.drawEllipse(ctr, t * 0.42, t * 0.3)
        # trilha
        for k, (c, l) in enumerate(TRILHA):
            r = QRectF(g.left() + c * t + 1.5, g.top() + l * t + 1.5, t - 3, t - 3)
            cor_ = self.CASA
            if k == INICIO[HUMANO]:
                cor_ = pt.cor(HUMANO)
            elif k == INICIO[ATLAS]:
                cor_ = pt.cor(ATLAS)
            p.setBrush(cor_)
            p.setPen(QPen(self.TRACO, 1.2))
            p.drawRoundedRect(r, t * 0.16, t * 0.16)
            p.setPen(Qt.NoPen)
            if k in SEGURAS and k not in INICIO.values():
                p.setBrush(QColor("#E8B84A"))
                p.drawPath(pt.estrela_path(r.center() + QPointF(0, t * 0.02), t * 0.3, t * 0.14))
            elif k in INICIO.values():                  # seta de saída
                quem = HUMANO if k == INICIO[HUMANO] else ATLAS
                p.setBrush(QColor(255, 255, 255, 220))
                ctr = r.center()
                s = t * 0.2
                sinal = 1 if quem == HUMANO else -1
                seta = QPainterPath(QPointF(ctr.x() + sinal * s * 1.2, ctr.y()))
                seta.lineTo(ctr.x() - sinal * s * 0.6, ctr.y() - s)
                seta.lineTo(ctr.x() - sinal * s * 0.6, ctr.y() + s)
                seta.closeSubpath()
                p.drawPath(seta)
        # retas finais (as das cores que não jogam ficam no tom do enfeite)
        for l in range(1, 6):
            p.setPen(QPen(self.TRACO, 1.2))
            p.setBrush(self.ENFEITE[(9, 0)].lighter(106))
            p.drawRoundedRect(QRectF(g.left() + 7 * t + 1.5, g.top() + l * t + 1.5, t - 3, t - 3), t * 0.16, t * 0.16)
        for l in range(9, 14):
            p.setPen(QPen(self.TRACO, 1.2))
            p.setBrush(self.ENFEITE[(0, 9)].lighter(106))
            p.drawRoundedRect(QRectF(g.left() + 7 * t + 1.5, g.top() + l * t + 1.5, t - 3, t - 3), t * 0.16, t * 0.16)
        for quem in (HUMANO, ATLAS):
            for c, l in RETA[quem]:
                p.setPen(QPen(pt.cor(quem).darker(120), 1.2))
                p.setBrush(pt.cor(quem).lighter(108))
                p.drawRoundedRect(QRectF(g.left() + c * t + 1.5, g.top() + l * t + 1.5, t - 3, t - 3), t * 0.16, t * 0.16)
        # centro: quatro triângulos
        cc = QRectF(g.left() + 6 * t, g.top() + 6 * t, 3 * t, 3 * t)
        m = cc.center()
        tri = {"esq": (cc.topLeft(), cc.bottomLeft(), pt.cor(HUMANO)),
               "cima": (cc.topLeft(), cc.topRight(), self.ENFEITE[(9, 0)]),
               "dir": (cc.topRight(), cc.bottomRight(), pt.cor(ATLAS)),
               "baixo": (cc.bottomLeft(), cc.bottomRight(), self.ENFEITE[(0, 9)])}
        p.setPen(QPen(self.TRACO, 1.0))
        for a, b, cor_ in tri.values():
            path = QPainterPath(a)
            path.lineTo(b)
            path.lineTo(m)
            path.closeSubpath()
            gt = QLinearGradient(QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2), m)
            gt.setColorAt(0, cor_)
            gt.setColorAt(1, cor_.lighter(125))
            p.setBrush(gt)
            p.drawPath(path)
        p.restore()

    def _peao(self, p, base: QPointF, t: float, quem: str, n: int, levanta: float = 0.0,
              escala: float = 1.0):
        """Peão gordinho: base larga, corpo de sino, gola e cabeça redonda com o número."""
        from hud.miniapps.festa.icones import _sombra_chao
        cc = pt.cor(quem)
        H = t * 0.96 * escala
        rb = t * 0.36 * escala
        _sombra_chao(p, base + QPointF(t * 0.05, t * 0.03), rb * (1.15 - 0.3 * levanta), rb * 0.36,
                     int(130 * (1 - 0.45 * levanta)))
        b = base + QPointF(0, -t * 0.5 * levanta)
        p.save()
        p.setPen(Qt.NoPen)
        # base (aro)
        p.setBrush(cc.darker(150))
        p.drawEllipse(b + QPointF(0, rb * 0.08), rb, rb * 0.36)
        lado = QLinearGradient(QPointF(b.x() - rb, 0), QPointF(b.x() + rb, 0))
        lado.setColorAt(0, cc.lighter(118))
        lado.setColorAt(0.45, cc)
        lado.setColorAt(1, cc.darker(145))
        p.setBrush(lado)
        p.drawEllipse(b + QPointF(0, -rb * 0.06), rb * 0.98, rb * 0.33)
        # corpo
        pesc = b.y() - H * 0.62
        corpo = QPainterPath(QPointF(b.x() - rb * 0.8, b.y() - rb * 0.1))
        corpo.cubicTo(b.x() - rb * 0.62, b.y() - H * 0.25, b.x() - rb * 0.24, b.y() - H * 0.45,
                      b.x() - rb * 0.26, pesc)
        corpo.lineTo(b.x() + rb * 0.26, pesc)
        corpo.cubicTo(b.x() + rb * 0.24, b.y() - H * 0.45, b.x() + rb * 0.62, b.y() - H * 0.25,
                      b.x() + rb * 0.8, b.y() - rb * 0.1)
        corpo.closeSubpath()
        p.setBrush(lado)
        p.drawPath(corpo)
        p.setBrush(QColor(255, 255, 255, 60))
        brilho = QPainterPath(QPointF(b.x() - rb * 0.5, b.y() - rb * 0.2))
        brilho.cubicTo(b.x() - rb * 0.4, b.y() - H * 0.25, b.x() - rb * 0.2, b.y() - H * 0.4,
                       b.x() - rb * 0.16, pesc + H * 0.04)
        brilho.lineTo(b.x() - rb * 0.05, pesc + H * 0.04)
        brilho.cubicTo(b.x() - rb * 0.1, b.y() - H * 0.4, b.x() - rb * 0.2, b.y() - H * 0.25,
                       b.x() - rb * 0.3, b.y() - rb * 0.2)
        brilho.closeSubpath()
        p.drawPath(brilho)
        # gola
        p.setBrush(cc.darker(125))
        p.drawEllipse(QPointF(b.x(), pesc), rb * 0.5, rb * 0.16)
        p.setBrush(cc.lighter(110))
        p.drawEllipse(QPointF(b.x(), pesc - rb * 0.04), rb * 0.46, rb * 0.13)
        p.restore()
        cab = QPointF(b.x(), pesc - H * 0.21)
        pt.disco(p, cab, H * 0.27, quem, sombra_chao=False)
        pt.texto(p, QRectF(cab.x() - t * 0.3, cab.y() - t * 0.3 - H * 0.01, t * 0.6, t * 0.6), str(n + 1),
                 H * 0.27, cc.darker(240), peso=800, quebra=False)

    def _dado(self, p, r, valor, quem, ativo, hover, giro=0.0, pulo=0.0):
        cor_ = QColor("#FBF8F2") if quem != ATLAS else pt.misturar("#FBF8F2", "atlas", 0.35)
        if ativo:
            cor_ = QColor("#FFFFFF")
        rr = QRectF(r)
        rr.translate(0, -10 * hover - pulo)
        pt.sombra(p, QRectF(r.adjusted(10, 10, -10, -10)), 30, 24 + 10 * hover, 150, 14 + 6 * hover + pulo * 0.3)
        p.save()
        p.translate(rr.center())
        p.rotate(giro)
        q = QRectF(-rr.width() / 2, -rr.height() / 2, rr.width(), rr.height())
        raio = rr.width() * 0.2
        p.setPen(Qt.NoPen)
        p.setBrush(cor_.darker(135))                    # lateral (volume)
        p.drawRoundedRect(q.translated(0, rr.height() * 0.06), raio, raio)
        g = QLinearGradient(q.topLeft(), q.bottomRight())
        g.setColorAt(0, cor_)
        g.setColorAt(1, cor_.darker(112))
        p.setBrush(g)
        p.drawRoundedRect(q, raio, raio)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 160), 2))
        p.drawRoundedRect(q.adjusted(2, 2, -2, -2), raio - 2, raio - 2)
        if ativo:
            p.setPen(QPen(pt.cor("amarelo", int(150 + 90 * hover)), 3))
            p.drawRoundedRect(q.adjusted(-7, -7, 7, 7), raio + 7, raio + 7)
        if valor:
            pos = {1: [(1, 1)], 2: [(0, 0), (2, 2)], 3: [(0, 0), (1, 1), (2, 2)],
                   4: [(0, 0), (2, 0), (0, 2), (2, 2)], 5: [(0, 0), (2, 0), (1, 1), (0, 2), (2, 2)],
                   6: [(0, 0), (2, 0), (0, 1), (2, 1), (0, 2), (2, 2)]}[valor]
            p.setPen(Qt.NoPen)
            w = q.width()
            for a, b in pos:
                ctr = QPointF(q.left() + w * (0.24 + 0.26 * a), q.top() + w * (0.24 + 0.26 * b))
                cv = QRadialGradient(ctr + QPointF(0, w * 0.02), w * 0.09)
                cv.setColorAt(0, QColor("#1A1A22"))
                cv.setColorAt(1, QColor("#3A3A46"))
                p.setBrush(QColor(255, 255, 255, 200))
                p.drawEllipse(ctr + QPointF(0, w * 0.012), w * 0.082, w * 0.082)
                p.setBrush(cv)
                p.drawEllipse(ctr, w * 0.08, w * 0.08)
        p.restore()

    def desenhar(self, p, ret, anim=None):
        g, t = self._grade(ret)
        self._tabuleiro(p, g, t)
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        mov = self.mov if (self.ultimo and self.ultimo.alvos and anim is not None and anim < 1) else None
        rolou_agora = anim is not None and anim < 1 and self.ultimo is not None and \
            ("rolou" in self.ultimo.texto or (mov is None and "tirou" in self.ultimo.texto)
             or (mov is not None and mov["rolou"]))
        a0 = 0.3 if rolou_agora else 0.0
        fim_mov = 0.78 if (mov and mov["comidos"]) else 1.0
        jogaveis = self.lances(HUMANO, self.dado) if self.dado else []
        # realce das casas dos peões que podem andar
        for i in jogaveis:
            ctr = self._ponto(HUMANO, i, ret)
            pt.realce_casa(p, ctr, t * 0.5, "amarelo", 0.6 + 0.4 * (hov == ("peao", i)))
        # peões, de cima para baixo (o de baixo cobre o de cima)
        desenhos = []
        for quem in (HUMANO, ATLAS):
            for i in range(4):
                base = self._ponto(quem, i, ret)
                lev, esc = 0.0, 1.0
                if mov and mov["quem"] == quem and mov["i"] == i:
                    u = pt.trecho(anim, a0, fim_mov)
                    base, lev = self._no_caminho(quem, i, mov["de"], mov["para"], u, g, t)
                elif mov and quem != mov["quem"]:
                    velho = dict(mov["comidos"]).get(i)
                    if velho is not None:
                        u = pt.trecho(anim, fim_mov, 1.0)
                        if u <= 0:
                            base = self._celula(quem, velho, i, g, t)
                        else:
                            de = self._celula(quem, velho, i, g, t)
                            k = pt.sair(u)
                            base = QPointF(de.x() + (base.x() - de.x()) * k, de.y() + (base.y() - de.y()) * k)
                            lev = math.sin(math.pi * u) * 1.6
                if hov == ("peao", i) and quem == HUMANO:
                    lev = max(lev, 0.35 * self.brilho_hover)
                desenhos.append((base.y(), quem, i, base, lev, esc))
        for _y, quem, i, base, lev, esc in sorted(desenhos, key=lambda d: d[0]):
            self._peao(p, base + QPointF(0, t * 0.2), t, quem, i, lev, esc)
        # dado
        d = self._dado_ret(ret)
        pode = self._pode_rolar()
        valor = self.dado or self.ultimo_dado
        giro, pulo = 0.0, 0.0
        if rolou_agora:
            u = pt.trecho(anim, 0.0, 0.34)
            if u < 1:
                giro = 340 * (1 - pt.sair(u))
                pulo = 46 * math.sin(math.pi * min(1.0, u * 1.15))
                valor = 1 + int(u * 13 + (valor or 1)) % 6
        self._dado(p, d, valor, self.quem_dado, pode, float(hov == "dado") * self.brilho_hover, giro, pulo)
        if self.quem_dado and valor and not pode:
            quem = "Você tirou" if self.quem_dado == HUMANO else "O Atlas tirou"
            pt.texto(p, QRectF(d.left() - 40, d.top() - 52, d.width() + 80, 26), quem, 16, "texto2",
                     peso=600, quebra=False)
        dica = "Clica no dado!" if pode else ("Escolhe o peão" if self.dado else "")
        if dica:
            pt.texto(p, QRectF(d.left() - 40, d.bottom() + 24, d.width() + 80, 30), dica, 20,
                     "amarelo" if pode else "texto", peso=700, quebra=False)
        # placar dos peões que chegaram
        for k, quem in enumerate((HUMANO, ATLAS)):
            y = d.bottom() + 110 + k * 46
            pt.texto(p, QRectF(d.left() - 30, y - 14, 90, 28), "Você" if quem == HUMANO else "Atlas", 16, quem,
                     Qt.AlignLeft | Qt.AlignVCenter, peso=750, quebra=False)
            for n in range(4):
                ctr = QPointF(d.left() + 64 + n * 26, y)
                if self.peoes[quem][n] == CHEGOU:
                    pt.disco(p, ctr, 9, quem, sombra_chao=False)
                else:
                    p.save()
                    p.setPen(QPen(QColor(255, 255, 255, 40), 1.2))
                    p.setBrush(QColor(0, 0, 0, 60))
                    p.drawEllipse(ctr, 8, 8)
                    p.restore()

    def _no_caminho(self, quem, i, de, para, u, g, t):
        """Posição e altura do peão pulando casa a casa de `de` até `para` (u 0..1)."""
        passos = [BASE, 0] if de == BASE else list(range(de, para + 1))
        if u >= 1 or len(passos) < 2:
            return self._celula(quem, para, i, g, t), 0.0
        if u <= 0:
            return self._celula(quem, de, i, g, t), 0.0
        n = len(passos) - 1
        x = u * n
        k = min(n - 1, int(x))
        f = x - k
        a = self._celula(quem, passos[k], i, g, t)
        b = self._celula(quem, passos[k + 1], i, g, t)
        fe = pt.suave(f)
        pos = QPointF(a.x() + (b.x() - a.x()) * fe, a.y() + (b.y() - a.y()) * fe)
        return pos, math.sin(math.pi * f) * (1.1 if de == BASE else 0.7)

    def clique(self, x, y, ret):
        if self._dado_ret(ret).adjusted(-10, -10, 10, 10).contains(QPointF(x, y)):
            return "dado"
        g, t = self._grade(ret)
        for i in range(4):
            c = self._ponto(HUMANO, i, ret)
            if (c.x() - x) ** 2 + (c.y() - y) ** 2 <= (t * 0.55) ** 2:
                return ("peao", i)
        return None


def _pintas(p, d: QRectF, valor: int, cor):
    """Pintas chapadas de um dado em d (usado pelo cobras e escadas)."""
    pos = {1: [(1, 1)], 2: [(0, 0), (2, 2)], 3: [(0, 0), (1, 1), (2, 2)],
           4: [(0, 0), (2, 0), (0, 2), (2, 2)], 5: [(0, 0), (2, 0), (1, 1), (0, 2), (2, 2)],
           6: [(0, 0), (2, 0), (0, 1), (2, 1), (0, 2), (2, 2)]}[valor]
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor(cor))
    for a, b in pos:
        p.drawEllipse(QPointF(d.left() + d.width() * (0.25 + 0.25 * a), d.top() + d.height() * (0.25 + 0.25 * b)),
                      d.width() * 0.08, d.width() * 0.08)
    p.restore()
