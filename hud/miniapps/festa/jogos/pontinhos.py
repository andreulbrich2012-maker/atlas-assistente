"""Pontinhos (dots and boxes): 4x4 caixas (5x5 pontos). Cada um risca um tracinho; quem fecha
uma caixa marca ponto e joga de novo. Riscou tudo: mais caixas ganha (8 x 8 empata).

Traços: 0..19 horizontais (linha r de 0..4, coluna c de 0..3: r * 4 + c),
20..39 verticais (linha r de 0..3, coluna c de 0..4: 20 + r * 5 + c).
IA: fácil quase aleatória; médio fecha caixa e evita dar o 3º lado; difícil igual e, quando
é forçado a entregar, entrega a menor corrente.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPen

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro

N = 4                                   # caixas por lado
TRACOS = 2 * N * (N + 1)


def lados_da_caixa(r, c):
    return (r * N + c, (r + 1) * N + c, 20 + r * (N + 1) + c, 20 + r * (N + 1) + c + 1)


CAIXAS = [lados_da_caixa(r, c) for r in range(N) for c in range(N)]
CAIXAS_DO_TRACO = [[b for b, ls in enumerate(CAIXAS) if t in ls] for t in range(TRACOS)]


def fecha(riscados: set, t: int) -> list:
    """Caixas que o traço t fecha."""
    out = []
    for b in CAIXAS_DO_TRACO[t]:
        if all(k in riscados or k == t for k in CAIXAS[b]):
            out.append(b)
    return out


def lados(riscados: set, b: int) -> int:
    return sum(1 for k in CAIXAS[b] if k in riscados)


def da_terceiro(riscados: set, t: int) -> bool:
    """Riscar t deixa alguma caixa com 3 lados (de presente para o outro)?"""
    return any(lados(riscados, b) == 2 for b in CAIXAS_DO_TRACO[t])


def entrega(riscados: set, t: int) -> int:
    """Quantas caixas o outro consegue fechar em seguida, se eu riscar t (guloso)."""
    r = set(riscados) | {t}
    total = 0
    while True:
        achou = None
        for k in range(TRACOS):
            if k not in r and fecha(r, k):
                achou = k
                break
        if achou is None:
            return total
        total += len(fecha(r, achou))
        r.add(achou)


class Pontinhos(Jogo):
    id = "pontinhos"
    titulo = "Pontinhos"
    subtitulo = "Fecha a caixinha"
    voz = "nada: os pontinhos são no mouse (clica entre dois pontos)"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.riscados: dict = {}          # traço -> quem riscou
        self.donos: dict = {}             # caixa -> quem fechou

    def livres(self) -> list:
        return [t for t in range(TRACOS) if t not in self.riscados]

    def _pontos(self, quem) -> int:
        return sum(1 for d in self.donos.values() if d == quem)

    def _jogar(self, quem, t) -> Evento:
        riscados = set(self.riscados)
        fechadas = fecha(riscados, t)
        presente = not fechadas and da_terceiro(riscados, t)
        self.riscados[t] = quem
        for b in fechadas:
            self.donos[b] = quem
        if fechadas:
            texto = f"fechou {len(fechadas)} caixa" + ("s" if len(fechadas) > 1 else "") + " e joga de novo"
            qual = "boa"
        else:
            texto = "riscou um tracinho"
            qual = "ruim" if presente and quem == HUMANO else ""
        if len(self.riscados) == TRACOS:
            a, n = self._pontos(ATLAS), self._pontos(HUMANO)
            self.vencedor = ATLAS if a > n else HUMANO if n > a else EMPATE
        elif not fechadas:
            self.vez = outro(quem)
        ev = self._registrar(Evento(quem, texto, qual, [t] + [("caixa", b) for b in fechadas]))
        if not self.terminou and fechadas and quem == HUMANO:
            self.aviso = "Fechou! Joga de novo."
        return ev

    def jogar_humano(self, t) -> Evento:
        self._vez_de_humano()
        if not isinstance(t, int) or not 0 <= t < TRACOS or t in self.riscados:
            raise Invalido("Esse tracinho já foi.")
        return self._jogar(HUMANO, t)

    def lance_atlas(self):
        livres = self.livres()
        r = set(self.riscados)
        fechar = [t for t in livres if fecha(r, t)]
        seguros = [t for t in livres if not da_terceiro(r, t)]
        if self.nivel == "facil":
            if fechar and self.rng.random() < 0.5:
                return self.rng.choice(fechar)
            return self.rng.choice(livres)
        if fechar:
            if self.nivel == "medio" and self.rng.random() < 0.1:
                return self.rng.choice(livres)
            return self.rng.choice(fechar)
        if seguros:
            return self.rng.choice(seguros)
        if self.nivel == "medio":
            return self.rng.choice(livres)
        # difícil: entrega a menor corrente
        custo = {t: entrega(r, t) for t in livres}
        menor = min(custo.values())
        return self.rng.choice([t for t in livres if custo[t] == menor])

    def aplicar_atlas(self, t) -> Evento:
        return self._jogar(ATLAS, t)

    def placar_jogo(self) -> str:
        return f"caixas: usuário {self._pontos(HUMANO)}, Atlas {self._pontos(ATLAS)}"

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        return pt.quadrado_que_cabe(ret, N, N, margem=60)

    def _ponto(self, r, c, ret):
        g, casa = self._grade(ret)
        return QPointF(g.left() + c * casa, g.top() + r * casa)

    def _extremos(self, t, ret):
        if t < 20:
            r, c = divmod(t, N)
            return self._ponto(r, c, ret), self._ponto(r, c + 1, ret)
        r, c = divmod(t - 20, N + 1)
        return self._ponto(r, c, ret), self._ponto(r + 1, c, ret)

    def centro_alvo(self, alvo, ret):
        if isinstance(alvo, int):
            a, b = self._extremos(alvo, ret)
            return (a + b) / 2
        return None

    def desenhar(self, p, ret, anim=None):
        g, casa = self._grade(ret)
        pt.caixa(p, g.adjusted(-40, -40, 40, 40), "card", raio=34)
        novos = set(self.ultimo.alvos) if self.ultimo else set()
        p.save()
        p.setPen(Qt.NoPen)
        for b, quem in self.donos.items():
            r, c = divmod(b, N)
            esc = pt.pop(anim) if ("caixa", b) in novos else 1.0
            q = QRectF(0, 0, (casa - 14) * esc, (casa - 14) * esc)
            q.moveCenter(QPointF(g.left() + (c + 0.5) * casa, g.top() + (r + 0.5) * casa))
            pt.caixa(p, q, pt.cor("humano" if quem == HUMANO else "atlas", 90), raio=14)
            if esc > 0.5:
                pt.texto(p, q, "A" if quem == HUMANO else "●", casa * 0.3, "humano" if quem == HUMANO else "atlas", peso=800)
        for t, quem in self.riscados.items():
            a, b = self._extremos(t, ret)
            cor = pt.cor("humano" if quem == HUMANO else "atlas")
            if t in novos and anim is not None and anim < 1:
                f = min(1.0, max(0.0, (anim - 0.35) / 0.4))
                b = a + (b - a) * f
            p.setPen(QPen(cor, 9, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(a, b)
        p.setPen(Qt.NoPen)
        for r in range(N + 1):
            for c in range(N + 1):
                pt.disco(p, self._ponto(r, c, ret), 9, "branco")
        p.restore()
        if self.ultimo and self.ultimo.quem == ATLAS:
            pt.mini_gotinha(p, self.centro_alvo(self.ultimo.alvos[0], ret), anim, casa * 0.35)
        if self.terminou and (anim is None or anim >= 1):
            pt.faixa_fim(p, ret, self.vencedor)

    def clique(self, x, y, ret):
        g, casa = self._grade(ret)
        melhor, dist = None, casa * 0.3
        for t in self.livres():
            a, b = self._extremos(t, ret)
            m = (a + b) / 2
            d = max(abs(m.x() - x) - (casa * 0.4 if t < 20 else 0), 0) + \
                max(abs(m.y() - y) - (casa * 0.4 if t >= 20 else 0), 0)
            if d < dist:
                melhor, dist = t, d
        return melhor
