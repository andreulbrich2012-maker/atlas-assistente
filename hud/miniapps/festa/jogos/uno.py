"""Cartas coloridas (estilo "descarte a cor ou o número", baralho próprio, sem marca).

Baralho de 108: 4 cores com 0 (um), 1 a 9, pula, inverte e +2 (dois de cada), mais 4 curingas
e 4 curingas +4. Cada um começa com 7. Vale jogar a mesma cor, o mesmo valor ou curinga.
Com 2 jogadores, inverte = pula (quem jogou joga de novo). +2/+4: o outro compra e perde a vez
(sem acumular). Sem carta boa: compra 1; se a comprada servir pode jogar, senão passa.
Ganha quem zerar a mão.

Ações do usuário: ("carta", i) · ("comprar",) · ("passar",) · ("cor", nome) depois do curinga.
O Atlas faz a vez inteira num lance: ("carta", i, cor) ou ("comprar",).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPen, QRadialGradient

from hud.miniapps.festa import cartas as K
from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

CORES = ("vermelho", "amarelo", "verde", "azul")
CORES_CARTA = K.CORES_CARTA
ESPECIAIS = ("pula", "inverte", "+2")
CURINGAS = ("curinga", "+4")
FALADO = {"pula": "pula", "inverte": "inverte", "+2": "mais dois", "curinga": "curinga",
          "+4": "curinga mais quatro"}


def baralho() -> list:
    cartas = []
    for c in CORES:
        cartas.append((c, "0"))
        for v in [str(n) for n in range(1, 10)] + list(ESPECIAIS):
            cartas += [(c, v), (c, v)]
    for v in CURINGAS:
        cartas += [("preto", v)] * 4
    return cartas


def nome_carta(c) -> str:
    cor, v = c
    if cor == "preto":
        return FALADO[v]
    return f"{FALADO.get(v, v)} {cor}"


class Uno(Jogo):
    id = "uno"
    titulo = "Cartas coloridas"
    subtitulo = "Mesma cor ou mesmo número"
    voz = "'compro', 'passo', uma carta ('cinco vermelho', 'curinga') ou a cor depois do curinga"
    sem_gotinha = True            # a carta do Atlas sai voando da mão dele: já diz quem jogou

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.monte = baralho()
        self.rng.shuffle(self.monte)
        self.maos = {HUMANO: [self._comprar1() for _ in range(7)],
                     ATLAS: [self._comprar1() for _ in range(7)]}
        primeira = next(i for i in range(len(self.monte) - 1, -1, -1)
                        if self.monte[i][1].isdigit())
        self.descarte = [self.monte.pop(primeira)]
        self.cor_atual = self.descarte[-1][0]
        self.escolhendo_cor = False
        self.comprou = False            # já comprou nesta vez (pode jogar ou passar)

    # ------------------------------------------------------------ regras
    @property
    def topo(self):
        return self.descarte[-1]

    def _comprar1(self):
        if not self.monte:
            topo = self.descarte[-1]
            self.monte = self.descarte[:-1]
            self.descarte = [topo]
            self.rng.shuffle(self.monte)
        return self.monte.pop() if self.monte else None

    def _comprar(self, quem, n):
        for _ in range(n):
            c = self._comprar1()
            if c is not None:
                self.maos[quem].append(c)

    def pode(self, carta) -> bool:
        cor, v = carta
        return cor == "preto" or cor == self.cor_atual or v == self.topo[1]

    def jogaveis(self, quem) -> list:
        return [i for i, c in enumerate(self.maos[quem]) if self.pode(c)]

    def _jogar_carta(self, quem, i, cor=None) -> Evento:
        carta = self.maos[quem].pop(i)
        self.descarte.append(carta)
        self.comprou = False
        outro_ = outro(quem)
        txt = f"jogou {nome_carta(carta)}"
        qual = ""
        if carta[0] != "preto":
            self.cor_atual = carta[0]
        if not self.maos[quem]:
            self.vencedor = quem
            return self._registrar(Evento(quem, txt + " e bateu", "boa", ["descarte"]))
        v = carta[1]
        if v == "+2":
            self._comprar(outro_, 2)
            qual = "boa"
        elif v == "+4":
            self._comprar(outro_, 4)
            qual = "boa"
        if carta[0] == "preto":
            if cor in CORES:
                self.cor_atual = cor
                txt += f" e escolheu {cor}"
            else:                               # o usuário escolhe a cor no seletor
                self.escolhendo_cor = True
                return self._registrar(Evento(quem, txt, qual, ["descarte"]))
        self.vez = quem if v in ("pula", "inverte", "+2", "+4") else outro_
        if len(self.maos[quem]) == 1:
            txt += " e ficou com uma carta só"
        return self._registrar(Evento(quem, txt, qual, ["descarte"]))

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        tipo = acao[0] if isinstance(acao, tuple) and acao else None
        if self.escolhendo_cor:
            if tipo != "cor" or acao[1] not in CORES:
                raise Invalido("Escolhe a cor primeiro.")
            self.escolhendo_cor = False
            self.cor_atual = acao[1]
            v = self.topo[1]
            self.vez = HUMANO if v == "+4" else ATLAS
            return self._registrar(Evento(HUMANO, f"escolheu {acao[1]}", "", ["descarte"]))
        if tipo == "carta":
            i = acao[1]
            if not (isinstance(i, int) and 0 <= i < len(self.maos[HUMANO])):
                raise Invalido("Essa carta não existe.")
            if not self.pode(self.maos[HUMANO][i]):
                raise Invalido("Essa não serve: tem que ser a mesma cor ou o mesmo número.")
            antes = len(self.maos[ATLAS])
            ev = self._jogar_carta(HUMANO, i, acao[2] if len(acao) > 2 else None)
            if antes <= 2 and self.topo[1] in ("+2", "+4", "pula"):
                ev.qualidade = "boa"
            return ev
        if tipo == "comprar":
            if self.comprou:
                raise Invalido("Já comprou: joga a comprada ou passa.")
            self._comprar(HUMANO, 1)
            self.comprou = True
            qual = "ruim" if len(self.jogaveis(HUMANO)) > 1 else ""
            return self._registrar(Evento(HUMANO, "comprou uma carta", qual, ["monte"]))
        if tipo == "passar":
            if not self.comprou and self.jogaveis(HUMANO):
                raise Invalido("Compra uma antes de passar.")
            self.comprou = False
            self.vez = ATLAS
            return self._registrar(Evento(HUMANO, "passou a vez", "", []))
        raise Invalido("Não entendi a jogada.")

    def atlas_age(self) -> bool:
        return super().atlas_age() and not self.escolhendo_cor

    def _melhor_cor(self, mao) -> str:
        conta = {c: 0 for c in CORES}
        for c, _v in mao:
            if c in conta:
                conta[c] += 1
        return max(CORES, key=lambda c: (conta[c], self.rng.random()))

    def lance_atlas(self):
        mao = self.maos[ATLAS]
        boas = self.jogaveis(ATLAS)
        if not boas:
            return ("comprar",)
        if self.nivel == "facil" or ia.errar(self.nivel, self.rng):
            i = self.rng.choice(boas)
        else:
            perigo = len(self.maos[HUMANO]) <= 2

            def nota(i):
                cor, v = mao[i]
                n = 0.0
                if cor == "preto":
                    n -= 5                       # guarda curinga
                if cor == self.cor_atual:
                    n += 2
                if v in ESPECIAIS:
                    n += 3 if perigo else 1
                if v == "+4":
                    n += 9 if perigo else 0
                if self.nivel == "dificil" and v.isdigit():
                    n += int(v) * 0.2            # livra números altos
                return n + self.rng.random() * 0.1
            i = max(boas, key=nota)
        resto = [c for j, c in enumerate(mao) if j != i]
        return ("carta", i, self._melhor_cor(resto or mao))

    def aplicar_atlas(self, lance) -> Evento:
        if lance[0] == "carta" and lance[1] < len(self.maos[ATLAS]) \
                and self.pode(self.maos[ATLAS][lance[1]]):
            return self._jogar_carta(ATLAS, lance[1], lance[2])
        boas = self.jogaveis(ATLAS)
        if boas:                                # lance velho: joga uma que sirva
            return self._jogar_carta(ATLAS, boas[0], self._melhor_cor(self.maos[ATLAS]))
        self._comprar(ATLAS, 1)
        nova = len(self.maos[ATLAS]) - 1
        if nova >= 0 and self.pode(self.maos[ATLAS][nova]):
            ev = self._jogar_carta(ATLAS, nova, self._melhor_cor(self.maos[ATLAS][:nova]
                                                                 or self.maos[ATLAS]))
            ev.texto = "comprou e " + ev.texto
            return ev
        self.vez = HUMANO
        return self._registrar(Evento(ATLAS, "comprou e passou", "", ["monte"]))

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        cor = next((c for c in CORES if c in t), None)
        if self.escolhendo_cor:
            if cor:
                return ("cor", cor)
            raise Invalido("Qual cor? Vermelho, amarelo, verde ou azul.")
        if any(w in t for w in ("compr", "cava", "pesca")):
            return ("comprar",)
        if "pass" in t:
            return ("passar",)
        numeros = {"zero": "0", "um": "1", "dois": "2", "tres": "3", "quatro": "4", "cinco": "5",
                   "seis": "6", "sete": "7", "oito": "8", "nove": "9"}
        valor = None
        if "curinga" in t or "coringa" in t:
            valor = "+4" if ("quatro" in t or "4" in t) else "curinga"
        elif "mais dois" in t or "+2" in t:
            valor = "+2"
        elif "pula" in t or "bloq" in t:
            valor = "pula"
        elif "invert" in t:
            valor = "inverte"
        else:
            for w in t.split():
                if w in numeros:
                    valor = numeros[w]
                elif w.isdigit() and len(w) == 1:
                    valor = w
        if valor is None:
            raise Invalido("Fala a carta, tipo 'cinco vermelho', ou 'compro'.")
        for i, (c, v) in enumerate(self.maos[HUMANO]):
            if v == valor and (c == "preto" or cor is None or c == cor):
                return ("carta", i, cor if c == "preto" else None)
        raise Invalido("Você não tem essa carta.")

    def placar_jogo(self) -> str:
        return f"cartas na mão: usuário {len(self.maos[HUMANO])}, você {len(self.maos[ATLAS])}"

    def estado_texto(self) -> str:
        return f"na mesa: {nome_carta(self.topo)}, cor valendo {self.cor_atual}"

    def status(self) -> str:
        if not self.terminou and self.escolhendo_cor:
            return "Escolhe a cor!"
        if not self.terminou and self.vez == HUMANO and self.comprou:
            return "Joga ou passa"
        return super().status()

    # ------------------------------------------------------------ tela
    CW, CH = 112, 162             # carta na mão do usuário
    VW, VH = 76, 110              # verso na mão do Atlas
    MW, MH = 124, 180             # monte e descarte

    def _ret_mesa(self, ret):
        c = ret.center() + QPointF(0, -14)
        monte = K.ret_em(QPointF(c.x() - 120, c.y()), self.MW, self.MH)
        desc = K.ret_em(QPointF(c.x() + 70, c.y()), self.MW, self.MH)
        return monte, desc

    def _mao_humano(self, ret):
        return K.leque(len(self.maos[HUMANO]), ret.center().x(), ret.bottom() - self.CH / 2 - 44,
                       self.CW, self.CW + 8, 860, abertura=2.2, curva=9)

    def _mao_atlas(self, ret):
        pos = K.leque(len(self.maos[ATLAS]), ret.center().x(), ret.top() + self.VH / 2 + 30,
                      self.VW, self.VW * 0.62, 640, abertura=2.2, curva=-8)
        return [(QPointF(c.x(), 2 * (ret.top() + self.VH / 2 + 30) - c.y()), -a) for c, a in pos]

    def _rets_mao(self, ret, n=None, cima=False):
        """Retângulos (sem giro) das cartas do usuário, para clique e testes."""
        return [K.ret_em(c, self.CW, self.CH) for c, _a in self._mao_humano(ret)]

    def _rets_cores(self, ret):
        c = ret.center() + QPointF(0, 18)
        return {cor: K.ret_em(QPointF(c.x() + (k - 1.5) * 124, c.y()), 96, 116)
                for k, cor in enumerate(CORES)}

    def _ret_passar(self, ret):
        monte, _ = self._ret_mesa(ret)
        return QRectF(monte.left() - 8, monte.bottom() + 18, monte.width() + 16, 46)

    def centro_alvo(self, alvo, ret):
        monte, desc = self._ret_mesa(ret)
        return desc.center() if alvo == "descarte" else monte.center()

    def _sua_vez(self):
        return self.vez == HUMANO and not self.terminou and not self.escolhendo_cor

    def chave_hover(self, x, y, ret):
        a = self.clique(x, y, ret)
        if a is None or self.terminou:
            return None
        if a[0] == "carta" and not self._sua_vez():
            return None
        return a

    def ponto_demo(self, ret):
        if self.escolhendo_cor:
            return self._rets_cores(ret)["verde"].center()
        boas = self.jogaveis(HUMANO) if self._sua_vez() else []
        if not boas:
            return None
        c, _a = self._mao_humano(ret)[boas[0]]
        return c + QPointF(0, 30)

    @staticmethod
    def _giro_pilha(i):
        return ((i * 37) % 23) - 11, ((i * 53) % 13) - 6, ((i * 29) % 11) - 5

    def desenhar(self, p, ret, anim=None):
        K.mesa(p, ret, "#1F3346", costura=pt.cor("ceu", 60), semente=9)
        monte, desc = self._ret_mesa(ret)
        ev = self.ultimo
        u_voo = pt.sair(pt.trecho(anim, 0.0, 0.6)) if anim is not None else 1.0
        jogou = ev is not None and "descarte" in ev.alvos and "jogou" in ev.texto and u_voo < 1
        comprou = ev is not None and "monte" in ev.alvos and u_voo < 1
        hov = None
        if self.mouse is not None:
            hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret)
        # ---- mão do Atlas (de costas)
        atlas = self._mao_atlas(ret)
        esconde_atlas = comprou and ev.quem == ATLAS and "jogou" not in ev.texto
        for k, (c, a) in enumerate(atlas):
            if esconde_atlas and k == len(atlas) - 1:
                continue
            K.carta(p, K.ret_em(c, self.VW, self.VH), K.VERSO, a)
        if atlas:
            n = len(atlas)
            fim = atlas[-1][0]
            chip = QRectF(fim.x() + self.VW / 2 + 16, fim.y() - 15, 84, 30)
            pt.caixa(p, chip, pt.cor("fundo", 170), 15)
            pt.texto(p, chip, f"{n} carta{'s' if n > 1 else ''}", 14, "texto2", peso=700, quebra=False)
        # ---- monte
        K.lugar(p, monte.adjusted(-6, -6, 6, 6))
        camadas = min(4, max(1, len(self.monte) // 12 + 1)) if self.monte else 0
        for k in range(camadas):
            d = (camadas - 1 - k) * 2.4
            K.carta(p, monte.translated(-d * 0.6, d), K.VERSO, -1.5 + k * 0.6,
                    sombra=k == 0, levanta=0.35 * (hov == ("comprar",)) * (k == camadas - 1))
        chip = QRectF(monte.center().x() - 26, monte.bottom() - 4, 52, 26)
        pt.caixa(p, chip, pt.cor("fundo", 200), 13)
        pt.texto(p, chip, str(len(self.monte)), 14, "texto2", peso=700, quebra=False)
        # ---- descarte: brilho da cor valendo embaixo e a pilha bagunçadinha
        cv = CORES_CARTA[self.cor_atual]
        p.save()
        g = QRadialGradient(desc.center(), desc.height() * 0.95)
        g.setColorAt(0, QColor(cv.red(), cv.green(), cv.blue(), 95))
        g.setColorAt(1, QColor(cv.red(), cv.green(), cv.blue(), 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(desc.center(), desc.height() * 0.95, desc.height() * 0.95)
        p.restore()
        K.lugar(p, desc.adjusted(-6, -6, 6, 6))
        topo_i = len(self.descarte) - 1
        primeira = max(0, topo_i - 3)
        for i in range(primeira, topo_i + (0 if jogou else 1)):
            a, dx, dy = self._giro_pilha(i)
            K.carta(p, desc.translated(dx, dy), K.face_cores(*self.descarte[i]), a,
                    sombra=i >= topo_i - 1)
        # pílula da cor valendo
        pil = QRectF(desc.right() + 34, desc.center().y() - 22, 132, 44)
        pt.caixa(p, pil, pt.cor("fundo", 190), 22, borda=QColor(cv.red(), cv.green(), cv.blue(), 150))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(cv)
        p.drawPath(K.gota_path(QPointF(pil.left() + 26, pil.center().y() + 1), 18, 26))
        p.restore()
        pt.texto(p, pil.adjusted(44, 0, -10, 0), self.cor_atual, 16, "texto", Qt.AlignLeft | Qt.AlignVCenter,
                 peso=700, quebra=False)
        # ---- mão do usuário
        sua = self._sua_vez()
        mao = self._mao_humano(ret)
        esconde_humano = comprou and ev.quem == HUMANO
        for i, (c, a) in enumerate(mao):
            if esconde_humano and i == len(mao) - 1:
                continue
            carta = self.maos[HUMANO][i]
            serve = sua and self.pode(carta)
            em_cima = hov == ("carta", i)
            lev = (1.0 if em_cima else 0.0) * (0.4 + 0.6 * self.brilho_hover) + (0.9 if serve else 0.0)
            K.carta(p, K.ret_em(c, self.CW, self.CH), K.face_cores(*carta), a, levanta=lev,
                    apagada=0.55 if sua and not serve else 0.0,
                    brilho="amarelo" if serve else None, brilho_forca=0.55 + 0.45 * em_cima)
        if sua and self.comprou:
            pt.botao(p, self._ret_passar(ret), "Passar", "lilas", hover=float(hov == ("passar",)))
        # ---- carta voando (jogada ou comprada)
        if jogou:
            a_fim, dx, dy = self._giro_pilha(topo_i)
            if ev.quem == HUMANO:
                de, esc0 = QPointF(ret.center().x(), ret.bottom() - self.CH / 2 - 44), self.CW / self.MW
            else:
                de, esc0 = QPointF(ret.center().x(), ret.top() + self.VH / 2 + 30), self.VW / self.MW
            pos = K.voo(u_voo, de, desc.center() + QPointF(dx, dy), 70)
            esc = esc0 + (1 - esc0) * u_voo
            ang = a_fim * u_voo
            r = K.ret_em(pos, self.MW, self.MH)
            if ev.quem == ATLAS and u_voo < 0.5:
                K.carta(p, r, K.VERSO, ang, levanta=1 - u_voo, escala=esc, sx=1 - 2 * u_voo)
            else:
                sx = 1.0 if ev.quem == HUMANO else 2 * u_voo - 1
                K.carta(p, r, K.face_cores(*self.topo), ang, levanta=1 - u_voo, escala=esc, sx=sx)
        elif comprou:
            if ev.quem == HUMANO and mao:
                alvo, w = mao[-1][0], self.CW / self.MW
            elif atlas:
                alvo, w = atlas[-1][0], self.VW / self.MW
            else:
                alvo, w = None, 1.0
            if alvo is not None:
                pos = K.voo(u_voo, monte.center(), alvo, 50)
                esc = 1 + (w - 1) * u_voo
                r = K.ret_em(pos, self.MW, self.MH)
                if ev.quem == HUMANO and u_voo > 0.5:
                    K.carta(p, r, K.face_cores(*self.maos[HUMANO][-1]), 0, levanta=1 - u_voo,
                            escala=esc, sx=2 * u_voo - 1)
                else:
                    sx = 1 - 2 * u_voo if ev.quem == HUMANO else 1.0
                    K.carta(p, r, K.VERSO, 0, levanta=1 - u_voo, escala=esc, sx=sx)
        # ---- escolha da cor (curinga)
        if self.escolhendo_cor:
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(8, 8, 10, 120))
            p.drawRoundedRect(ret, 44, 44)
            p.restore()
            caixa = QRectF(0, 0, 580, 250)
            caixa.moveCenter(ret.center() + QPointF(0, -4))
            pt.superficie(p, caixa, "card", 32, elevacao=1.0, borda=pt.cor("linha"))
            pt.texto(p, QRectF(caixa.left(), caixa.top() + 16, caixa.width(), 40), "Qual cor vale agora?",
                     26, "texto", display=True, quebra=False)
            for c, r in self._rets_cores(ret).items():
                h = 1.0 if hov == ("cor", c) else 0.0
                base = CORES_CARTA[c]
                ctr = r.center() + QPointF(0, -8 * h)
                gw, gh = r.width() * 0.8, r.height() * 0.86
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 90))
                p.drawEllipse(r.center() + QPointF(0, gh * 0.5 + 4), gw * 0.42, 6)
                gota = K.gota_path(ctr, gw, gh)
                gr = QLinearGradient(QPointF(ctr.x() - gw / 2, ctr.y() - gh / 2),
                                     QPointF(ctr.x() + gw / 2, ctr.y() + gh / 2))
                gr.setColorAt(0, base.lighter(125))
                gr.setColorAt(1, base.darker(120))
                p.setBrush(gr)
                p.drawPath(gota)
                p.setClipPath(gota)
                p.setBrush(QColor(255, 255, 255, 90))
                p.drawEllipse(QPointF(ctr.x() - gw * 0.18, ctr.y() + gh * 0.02), gw * 0.1, gh * 0.12)
                p.restore()
                if h:
                    p.save()
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(pt.cor("branco", 220), 3))
                    p.drawPath(K.gota_path(ctr, gw + 10, gh + 12))
                    p.restore()
                pt.texto(p, QRectF(r.left() - 10, r.bottom() + 4, r.width() + 20, 24), c, 15, "texto2",
                         peso=700, quebra=False)

    def clique(self, x, y, ret):
        ponto = QPointF(x, y)
        if self.escolhendo_cor:
            for c, r in self._rets_cores(ret).items():
                if r.contains(ponto):
                    return ("cor", c)
            return None
        monte, _ = self._ret_mesa(ret)
        if monte.contains(ponto):
            return ("comprar",)
        if self.comprou and self._ret_passar(ret).contains(ponto):
            return ("passar",)
        rets = self._rets_mao(ret)
        for i in range(len(rets) - 1, -1, -1):          # a de cima (direita) ganha
            if rets[i].adjusted(0, -30, 0, 0).contains(ponto):
                return ("carta", i)
        return None
