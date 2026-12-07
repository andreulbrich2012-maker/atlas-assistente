"""Dominó duplo-seis a dois: 7 pedras cada, 14 no monte.

Na sua vez: joga uma pedra que encaixe numa ponta; sem pedra, compra do monte (uma por vez);
monte vazio e nada para jogar, passa. Quem bater (ficar sem pedras) ganha. Se os dois passam
seguidos, o jogo trancou: ganha quem tem menos pontos na mão (igual = empate).
O usuário clica na pedra; se ela encaixa nas duas pontas (com números diferentes), clica
depois na ponta. Botões "Comprar" e "Passar" aparecem quando valem.
IA: fácil aleatória; médio joga a pedra mais pesada; difícil também prefere deixar nas
pontas números que o usuário não tem (ele mostrou isso quando comprou ou passou).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPen

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

PEDRAS = [(a, b) for a in range(7) for b in range(a, 7)]


def encaixes(pedra, pontas) -> list:
    """Lados ('esq'/'dir') onde a pedra encaixa; mesa vazia = ['dir']."""
    if pontas is None:
        return ["dir"]
    out = []
    if pontas[0] in pedra:
        out.append("esq")
    if pontas[1] in pedra and (pontas[1] != pontas[0] or not out):
        out.append("dir")
    return out


class Domino(Jogo):
    id = "domino"
    titulo = "Dominó"
    subtitulo = "Duplo-seis, bate quem zerar a mão"
    voz = "'compra' ou 'passa' (as pedras são no mouse)"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        monte = list(PEDRAS)
        self.rng.shuffle(monte)
        self.maos = {HUMANO: sorted(monte[:7]), ATLAS: monte[7:14]}
        self.monte = monte[14:]
        self.mesa: list = []            # pedras na ordem, já viradas: (esq, dir)
        self.passes = 0
        self.falta_humano: set = set()   # números que o usuário mostrou que não tem
        self.sel = None

    @property
    def pontas(self):
        return (self.mesa[0][0], self.mesa[-1][1]) if self.mesa else None

    def jogaveis(self, quem) -> list:
        return [(i, lado) for i, pd in enumerate(self.maos[quem]) for lado in encaixes(pd, self.pontas)]

    def _jogar(self, quem, i, lado) -> Evento:
        mao = self.maos[quem]
        pd = mao[i]
        if lado not in encaixes(pd, self.pontas):
            raise Invalido("Essa pedra não encaixa aí.")
        mao.pop(i)
        if not self.mesa:
            self.mesa.append(pd)
        elif lado == "esq":
            a, b = pd
            self.mesa.insert(0, (a, b) if b == self.pontas[0] else (b, a))
        else:
            a, b = pd
            self.mesa.append((a, b) if a == self.pontas[1] else (b, a))
        self.passes = 0
        self.sel = None
        qual = ""
        if quem == HUMANO and pd[0] == pd[1]:
            qual = "boa"
        if not mao:
            self.vencedor = quem
        self.vez = outro(quem)
        texto = f"jogou o {pd[0]} e {pd[1]}" + (" e bateu" if not mao else "")
        return self._registrar(Evento(quem, texto, qual, [("mesa", 0 if lado == "esq" else len(self.mesa) - 1)]))

    def _comprar(self, quem) -> Evento:
        if self.jogaveis(quem):
            raise Invalido("Você tem pedra que encaixa.")
        if not self.monte:
            raise Invalido("O monte acabou: passa.")
        if quem == HUMANO and self.pontas:
            self.falta_humano.update(self.pontas)
        self.sel = None
        self.maos[quem].append(self.monte.pop())
        if quem == HUMANO:
            self.maos[HUMANO].sort()
        return self._registrar(Evento(quem, "comprou uma pedra", "", []))

    def _passar(self, quem) -> Evento:
        if self.jogaveis(quem) or self.monte:
            raise Invalido("Ainda dá para jogar ou comprar.")
        if quem == HUMANO and self.pontas:
            self.falta_humano.update(self.pontas)
        self.passes += 1
        self.vez = outro(quem)
        if self.passes >= 2:
            pa = sum(map(sum, self.maos[HUMANO]))
            pb = sum(map(sum, self.maos[ATLAS]))
            self.vencedor = HUMANO if pa < pb else ATLAS if pb < pa else EMPATE
            return self._registrar(Evento(quem, f"passou e o jogo trancou ({pa} a {pb} pontos na mão)", "", []))
        return self._registrar(Evento(quem, "passou", "", []))

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        if acao == "comprar":
            return self._comprar(HUMANO)
        if acao == "passar":
            return self._passar(HUMANO)
        if isinstance(acao, tuple) and acao[0] == "jogar":
            _, i, lado = acao
            if not 0 <= i < len(self.maos[HUMANO]):
                raise Invalido("Essa pedra não existe.")
            return self._jogar(HUMANO, i, lado)
        raise Invalido("Clica numa pedra sua.")

    def lance_atlas(self):
        js = self.jogaveis(ATLAS)
        if not js:
            return ("comprar",) if self.monte else ("passar",)
        if self.nivel == "facil" or ia.errar(self.nivel, self.rng):
            return ("jogar",) + self.rng.choice(js)
        mao = self.maos[ATLAS]

        def nota(j):
            i, lado = j
            pd = mao[i]
            n = sum(pd) + (3 if pd[0] == pd[1] else 0)
            if self.nivel == "dificil" and self.pontas is not None:
                outra = self.pontas[1] if lado == "esq" else self.pontas[0]
                ligado = self.pontas[0] if lado == "esq" else self.pontas[1]
                nova = pd[1] if pd[0] == ligado else pd[0]
                n += 8 * len({nova, outra} & self.falta_humano)
            return n + self.rng.random()

        return ("jogar",) + max(js, key=nota)

    def aplicar_atlas(self, lance) -> Evento:
        if lance[0] == "comprar":
            return self._comprar(ATLAS)
        if lance[0] == "passar":
            return self._passar(ATLAS)
        return self._jogar(ATLAS, lance[1], lance[2])

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        if "compr" in t:
            return "comprar"
        if "pass" in t:
            return "passar"
        raise Invalido("As pedras são no mouse; pode falar 'compra' ou 'passa'.")

    def placar_jogo(self) -> str:
        return (f"pedras na mão: usuário {len(self.maos[HUMANO])}, Atlas {len(self.maos[ATLAS])}; "
                f"monte {len(self.monte)}")

    def estado_texto(self) -> str:
        if self.pontas is None:
            return "mesa vazia"
        return f"pontas da mesa: {self.pontas[0]} e {self.pontas[1]}"

    # ------------------------------------------------------------ tela
    def _layout_mesa(self, ret):
        """Retângulos das pedras da mesa em zigue-zague (linhas de até 12)."""
        n = len(self.mesa)
        por = 12
        w = min(78.0, (ret.width() - 40) / por)
        h = w / 2
        area_y = ret.top() + 150
        linhas = max(1, (n + por - 1) // por)
        out = []
        for k in range(n):
            lin, col = divmod(k, por)
            na_linha = min(por, n - lin * por)
            x0 = ret.center().x() - na_linha * (w + 4) / 2
            if lin % 2:
                col = na_linha - 1 - col
            y = area_y + lin * (h + 20) + (250 - linhas * (h + 20)) / 2
            out.append((QRectF(x0 + col * (w + 4), y, w, h), lin % 2 == 1))
        return out

    def _mao_rets(self, ret):
        n = len(self.maos[HUMANO])
        w = min(70.0, (ret.width() - 40) / max(1, n) - 10)
        x0 = ret.center().x() - n * (w + 10) / 2
        return [QRectF(x0 + i * (w + 10), ret.bottom() - 2 * w - 30, w, 2 * w) for i in range(n)]

    def _botoes(self, ret):
        y = ret.top() + 470
        return {"esq": QRectF(ret.left() + 20, y, 200, 54), "dir": QRectF(ret.right() - 220, y, 200, 54),
                "comprar": QRectF(ret.center().x() - 210, y, 200, 54),
                "passar": QRectF(ret.center().x() + 10, y, 200, 54)}

    def centro_alvo(self, alvo, ret):
        if alvo[0] != "mesa":
            return None
        rets = self._layout_mesa(ret)
        return rets[alvo[1]][0].center() if 0 <= alvo[1] < len(rets) else None

    def desenhar(self, p, ret, anim=None):
        # mão do Atlas (de costas)
        n = len(self.maos[ATLAS])
        for i in range(n):
            x = QRectF(ret.center().x() - n * 24 + i * 48, ret.top() + 10, 40, 80)
            pt.caixa(p, x, pt.cor("atlas", 90), raio=10, borda="atlas")
        pt.texto(p, QRectF(ret.left(), ret.top() + 94, ret.width(), 30),
                 f"Monte: {len(self.monte)} pedras", 18, "texto2")
        ultimo = self.ultimo.alvos[0] if self.ultimo and self.ultimo.alvos else None
        for k, (r, virada) in enumerate(self._layout_mesa(ret)):
            a, b = self.mesa[k]
            esc = pt.pop(anim) if ultimo == ("mesa", k) else 1.0
            rr = QRectF(0, 0, r.width() * esc, r.height() * esc)
            rr.moveCenter(r.center())
            _pedra(p, rr, (b, a) if virada else (a, b), deitada=True)
        pode = self.vez == HUMANO and not self.terminou
        js = self.jogaveis(HUMANO) if pode else []
        ok = {i for i, _ in js}
        for i, r in enumerate(self._mao_rets(ret)):
            rr = r.translated(0, -16) if i == self.sel else r
            _pedra(p, rr, self.maos[HUMANO][i], deitada=False,
                   borda="amarelo" if i == self.sel else ("humano" if i in ok else None))
        b = self._botoes(ret)
        if self.sel is not None and pode:
            pt.botao(p, b["esq"], f"◀ ponta {self.pontas[0]}", "humano")
            pt.botao(p, b["dir"], f"ponta {self.pontas[1]} ▶", "humano")
        if pode and not js:
            pt.botao(p, b["comprar"], "Comprar", "amarelo", bool(self.monte))
            pt.botao(p, b["passar"], "Passar", "lilas", not self.monte)
        if self.ultimo and self.ultimo.quem == ATLAS and ultimo is not None:
            c = self.centro_alvo(ultimo, ret)
            if c is not None:
                pt.mini_gotinha(p, c, anim)

    def clique(self, x, y, ret):
        pt_ = QPointF(x, y)
        b = self._botoes(ret)
        if self.sel is not None:
            for lado in ("esq", "dir"):
                if b[lado].contains(pt_):
                    return ("jogar", self.sel, lado)
        if not self.jogaveis(HUMANO):
            if b["comprar"].contains(pt_):
                return "comprar"
            if b["passar"].contains(pt_):
                return "passar"
        for i, r in enumerate(self._mao_rets(ret)):
            if r.adjusted(0, -16, 0, 0).contains(pt_):
                lados = encaixes(self.maos[HUMANO][i], self.pontas)
                if not lados:
                    self.aviso = "Essa não encaixa."
                    self.sel = None
                    return None
                if len(lados) == 1:
                    return ("jogar", i, lados[0])
                self.sel = i
                self.aviso = "Em qual ponta?"
                return None
        return None


_PINTAS = {0: [], 1: [(1, 1)], 2: [(0, 0), (2, 2)], 3: [(0, 0), (1, 1), (2, 2)],
           4: [(0, 0), (2, 0), (0, 2), (2, 2)], 5: [(0, 0), (2, 0), (1, 1), (0, 2), (2, 2)],
           6: [(0, 0), (2, 0), (0, 1), (2, 1), (0, 2), (2, 2)]}


def _pedra(p, r: QRectF, pd, deitada: bool, borda=None):
    if r.width() < 2:
        return
    pt.caixa(p, r, "branco", raio=min(r.width(), r.height()) * 0.18, borda=borda, largura_borda=4)
    p.save()
    p.setPen(QPen(pt.cor("apagado"), 2))
    if deitada:
        metades = [QRectF(r.left(), r.top(), r.width() / 2, r.height()),
                   QRectF(r.center().x(), r.top(), r.width() / 2, r.height())]
        p.drawLine(QPointF(r.center().x(), r.top() + 4), QPointF(r.center().x(), r.bottom() - 4))
    else:
        metades = [QRectF(r.left(), r.top(), r.width(), r.height() / 2),
                   QRectF(r.left(), r.center().y(), r.width(), r.height() / 2)]
        p.drawLine(QPointF(r.left() + 4, r.center().y()), QPointF(r.right() - 4, r.center().y()))
    p.setPen(Qt.NoPen)
    p.setBrush(pt.cor("fundo"))
    for m, v in zip(metades, pd):
        raio = min(m.width(), m.height()) * 0.09
        for a, b in _PINTAS[v]:
            p.drawEllipse(QPointF(m.left() + m.width() * (0.25 + 0.25 * a),
                                  m.top() + m.height() * (0.25 + 0.25 * b)), raio, raio)
    p.restore()
