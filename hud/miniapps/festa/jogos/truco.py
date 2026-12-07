"""Truco paulista simplificado, um contra um.

Baralho de 40 (sem 8, 9, 10 e coringas). Força normal, da mais fraca para a mais forte:
4 5 6 7 Q J K A 2 3. Vira uma carta: a manilha é o valor seguinte ao da vira (depois do 3
volta para o 4) e ganha de tudo; entre manilhas, pelo naipe: ouros < espadas < copas < paus.
Mão de 3 cartas, melhor de 3 vazas. Empate (cangou): decide a primeira vaza que alguém
ganhar; se a primeira foi ganha e a segunda empatou, ganha quem fez a primeira; tudo
empatado, ninguém marca. A mão vale 1; "truco" pede 3, depois 6, 9 e 12 (só quem não pediu
por último pode aumentar). Quem foi pedido aceita, corre (o outro leva o valor de antes) ou
aumenta. Partida até 12. Sem mão de onze nem "escuro" (simplificação).

Ações: ("carta", i) · ("truco",) · ("aceito",) · ("corro",) · ("aumento",)
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QRadialGradient

from hud.miniapps.festa import cartas as K
from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

ORDEM = ["4", "5", "6", "7", "Q", "J", "K", "A", "2", "3"]
NAIPES = ["ouros", "espadas", "copas", "paus"]
NOME_VALOR = {"4": "quatro", "5": "cinco", "6": "seis", "7": "sete", "Q": "dama", "J": "valete",
              "K": "rei", "A": "ás", "2": "dois", "3": "três"}
APOSTAS = [1, 3, 6, 9, 12]
NOME_APOSTA = {3: "truco", 6: "seis", 9: "nove", 12: "doze"}
META = 12
# vontade de aceitar/pedir por nível (força média da mão de 0 a 1)
CORAGEM = {"facil": 0.62, "medio": 0.5, "dificil": 0.45}
BLEFE = {"facil": 0.03, "medio": 0.08, "dificil": 0.12}


def nome(c) -> str:
    return f"{NOME_VALOR[c[0]]} de {c[1]}"


class Truco(Jogo):
    id = "truco"
    titulo = "Truco"
    subtitulo = "Paulista, um contra um, até 12"
    voz = "'truco', 'aceito', 'corro', 'seis', 'nove', 'doze' (as cartas são no mouse)"
    atraso_limpar = 1.3
    sem_gotinha = True            # a carta do Atlas sai voando da mão dele

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.pontos = {HUMANO: 0, ATLAS: 0}
        self.mao_de = self.vez                   # quem começa a mão (alterna)
        self._depois = ""
        self._dar()

    # ------------------------------------------------------------ cartas
    def forca(self, c) -> int:
        if c[0] == self.manilha:
            return 100 + NAIPES.index(c[1])
        return ORDEM.index(c[0])

    def forca_mao(self, quem) -> float:
        """0..1: quão boa é a mão que sobrou (conta manilha bem mais)."""
        cartas = self.maos[quem]
        if not cartas:
            return 0.0
        nota = [1.0 if self.forca(c) >= 100 else self.forca(c) / 12 for c in cartas]
        return max(nota) * 0.6 + sum(nota) / len(nota) * 0.4

    def _dar(self):
        b = [(v, n) for v in ORDEM for n in NAIPES]
        self.rng.shuffle(b)
        self.vira = b.pop()
        self.manilha = ORDEM[(ORDEM.index(self.vira[0]) + 1) % len(ORDEM)]
        self.maos = {HUMANO: [b.pop() for _ in range(3)], ATLAS: [b.pop() for _ in range(3)]}
        self.mesa = {HUMANO: None, ATLAS: None}
        self.vazas: list = []
        self.valor = 1
        self.pendente = None                     # {"quem": quem pediu, "valor": novo valor}
        self.ultimo_aumento = None
        self.vez_carta = self.mao_de
        self.lider = self.mao_de
        self.vez = self.vez_carta

    # ------------------------------------------------------------ regras
    def _decidida(self):
        """Quem ganhou a mão pelas vazas até agora (EMPATE = ninguém), ou None se segue."""
        v = self.vazas
        ganhas = {q: v.count(q) for q in (HUMANO, ATLAS)}
        for q in (HUMANO, ATLAS):
            if ganhas[q] >= 2:
                return q
        if len(v) >= 2:
            if v[0] == EMPATE and v[1] != EMPATE:
                return v[1]
            if v[0] != EMPATE and v[1] == EMPATE:
                return v[0]
        if len(v) == 3:
            primeira = next((x for x in v if x != EMPATE), None)
            if v[2] == EMPATE and v[0] != EMPATE:
                return v[0]
            return v[2] if v[2] != EMPATE else (primeira or EMPATE)
        return None

    def _marcar(self, quem, pontos, motivo) -> str:
        if quem in (HUMANO, ATLAS):
            self.pontos[quem] = min(META, self.pontos[quem] + pontos)
            if self.pontos[quem] >= META:
                self.vencedor = quem
        self.precisa_limpar = True
        self._depois = "mao"
        return motivo

    def limpar(self):
        self.precisa_limpar = False
        self.mesa = {HUMANO: None, ATLAS: None}
        if self._depois == "mao" and not self.terminou:
            self.mao_de = outro(self.mao_de)
            self._dar()
        self._depois = ""

    def _carta(self, quem, i) -> Evento:
        carta = self.maos[quem].pop(i)
        self.mesa[quem] = carta
        outro_ = outro(quem)
        txt = f"jogou {nome(carta)}" + (" (manilha)" if carta[0] == self.manilha else "")
        qual = ""
        if self.mesa[outro_] is None:
            self.vez_carta = outro_
            self.vez = outro_
            return self._registrar(Evento(quem, txt, qual, [quem]))
        a, b = self.forca(self.mesa[quem]), self.forca(self.mesa[outro_])
        ganhou = quem if a > b else outro_ if b > a else EMPATE
        self.vazas.append(ganhou)
        if ganhou == quem:
            qual = "boa" if a >= 100 or (b - a) == 0 else ""
            txt += " e levou a vaza"
        elif ganhou == outro_:
            txt += " e perdeu a vaza"
        else:
            txt += " e cangou"
        dono = self._decidida()
        if dono is not None:
            fim = self._marcar(dono, self.valor if dono != EMPATE else 0, "")
            txt += (f"; a mão ({self.valor}) foi do {'usuário' if dono == HUMANO else 'Atlas'}"
                    if dono != EMPATE else "; mão empatada") + fim
        else:
            self.precisa_limpar = True
            self._depois = "vaza"
            prox = ganhou if ganhou != EMPATE else self.lider
            self.lider = prox
            self.vez_carta = prox
            self.vez = prox
        return self._registrar(Evento(quem, txt, qual, [quem]))

    def _pode_pedir(self, quem) -> bool:
        return (self.pendente is None and self.valor < 12 and self.ultimo_aumento != quem
                and self.vez_carta == quem and not self.precisa_limpar)

    def _proxima_aposta(self, atual) -> int:
        return APOSTAS[min(len(APOSTAS) - 1, APOSTAS.index(atual) + 1)]

    def _pedir(self, quem) -> Evento:
        novo = self._proxima_aposta(self.pendente["valor"] if self.pendente else self.valor)
        if self.pendente:                         # aumentou em cima do pedido
            self.valor = self.pendente["valor"]
        self.pendente = {"quem": quem, "valor": novo}
        self.ultimo_aumento = quem
        self.vez = outro(quem)
        return self._registrar(Evento(quem, f"pediu {NOME_APOSTA[novo]}", "", ["aposta"]))

    def _responder(self, quem, aceita: bool) -> Evento:
        pedido = self.pendente
        self.pendente = None
        if aceita:
            self.valor = pedido["valor"]
            self.vez = self.vez_carta
            return self._registrar(Evento(quem, f"aceitou o {NOME_APOSTA[self.valor]}", "",
                                          ["aposta"]))
        quem_pediu = pedido["quem"]
        self._marcar(quem_pediu, self.valor, "")
        return self._registrar(Evento(quem, f"correu; {self.valor} ponto(s) para o outro",
                                      "ruim" if quem == HUMANO and self.forca_mao(HUMANO) > 0.7
                                      else "", ["aposta"]))

    def _acao(self, quem, acao) -> Evento:
        tipo = acao[0]
        if self.pendente is not None:
            if self.pendente["quem"] == quem:
                raise Invalido("Espera a resposta do truco.")
            if tipo == "aceito":
                return self._responder(quem, True)
            if tipo == "corro":
                return self._responder(quem, False)
            if tipo in ("aumento", "truco"):
                if self.pendente["valor"] >= 12:
                    raise Invalido("Não dá para passar de doze.")
                return self._pedir(quem)
            raise Invalido("Responde o truco: aceito, corro ou aumento.")
        if tipo == "truco":
            if not self._pode_pedir(quem):
                raise Invalido("Agora não dá para pedir truco.")
            return self._pedir(quem)
        if tipo == "carta":
            if self.vez_carta != quem:
                raise Invalido("Não é sua vez de jogar carta.")
            i = acao[1]
            if not (isinstance(i, int) and 0 <= i < len(self.maos[quem])):
                raise Invalido("Essa carta não existe.")
            return self._carta(quem, i)
        raise Invalido("Não entendi a jogada.")

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        return self._acao(HUMANO, acao)

    def lance_atlas(self):
        f = self.forca_mao(ATLAS)
        coragem = CORAGEM[self.nivel]
        blefe = self.rng.random() < BLEFE[self.nivel]
        if self.pendente is not None:
            # ganhou vaza já conta: mão quase feita
            vantagem = 0.15 * (self.vazas.count(ATLAS) - self.vazas.count(HUMANO))
            nota = f + vantagem
            if self.pendente["valor"] < 12 and (nota > coragem + 0.3 or blefe and nota > coragem):
                return ("aumento",)
            if nota >= coragem - 0.1 or blefe or ia.errar(self.nivel, self.rng):
                return ("aceito",)
            return ("corro",)
        if self._pode_pedir(ATLAS) and (f > coragem + 0.25 or blefe):
            return ("truco",)
        mao = self.maos[ATLAS]
        idx = sorted(range(len(mao)), key=lambda i: self.forca(mao[i]))
        if self.nivel == "facil" and ia.errar(self.nivel, self.rng):
            return ("carta", self.rng.randrange(len(mao)))
        oponente = self.mesa[HUMANO]
        if oponente is not None:
            alvo = self.forca(oponente)
            ganham = [i for i in idx if self.forca(mao[i]) > alvo]
            empatam = [i for i in idx if self.forca(mao[i]) == alvo]
            if ganham:
                return ("carta", ganham[0])          # a mais fraca que ganha
            if empatam and self.vazas and self.vazas[0] == ATLAS:
                return ("carta", empatam[0])
            return ("carta", idx[0])                 # entrega a pior
        if not self.vazas:
            return ("carta", idx[len(idx) // 2] if self.nivel != "facil" else idx[-1])
        return ("carta", idx[-1])

    def aplicar_atlas(self, lance) -> Evento:
        try:
            return self._acao(ATLAS, lance)
        except Invalido:                             # lance velho: joga a pior carta ou aceita
            if self.pendente is not None:
                return self._responder(ATLAS, True)
            mao = self.maos[ATLAS]
            return self._carta(ATLAS, min(range(len(mao)), key=lambda i: self.forca(mao[i])))

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        if any(w in t for w in ("aceit", "topo", "bora", "manda", "desce")):
            return ("aceito",)
        if any(w in t for w in ("corr", "fujo", "desist", "larg")):
            return ("corro",)
        if any(w in t for w in ("truco", "seis", "nove", "doze", "aument")):
            return ("aumento",) if self.pendente else ("truco",)
        raise Invalido("Fala 'truco', 'aceito' ou 'corro'; as cartas são no mouse.")

    def placar_jogo(self) -> str:
        return f"pontos: usuário {self.pontos[HUMANO]}, você {self.pontos[ATLAS]} (até 12)"

    def estado_texto(self) -> str:
        vz = {HUMANO: 0, ATLAS: 0}
        for v in self.vazas:
            if v in vz:
                vz[v] += 1
        t = (f"mão valendo {self.valor}, vazas: usuário {vz[HUMANO]}, você {vz[ATLAS]}; "
             f"manilha é o {NOME_VALOR[self.manilha]}")
        if self.pendente:
            q = "o usuário pediu" if self.pendente["quem"] == HUMANO else "você pediu"
            t += f"; {q} {NOME_APOSTA[self.pendente['valor']]}, esperando resposta"
        return t

    def status(self) -> str:
        if not self.terminou and self.pendente:
            if self.pendente["quem"] == ATLAS:
                return f"{NOME_APOSTA[self.pendente['valor']].capitalize()}! Aceita?"
            return "Pensando no truco…"
        return super().status()

    # ------------------------------------------------------------ tela
    LARG, ALT = 120, 175
    VW, VH = 96, 140

    def _mao_humano(self, ret):
        return K.leque(len(self.maos[HUMANO]), ret.center().x(), ret.bottom() - self.ALT / 2 - 44,
                       self.LARG, self.LARG + 22, 600, abertura=4.0, curva=8)

    def _mao_atlas(self, ret):
        y = ret.top() + self.VH / 2 + 34
        pos = K.leque(len(self.maos[ATLAS]), ret.center().x() - 40, y, self.VW, self.VW * 0.7,
                      400, abertura=5.0, curva=-6)
        return [(QPointF(c.x(), 2 * y - c.y()), -a) for c, a in pos]

    def _rets_mao(self, ret, n=None, cima=False):
        return [K.ret_em(c, self.LARG, self.ALT) for c, _a in self._mao_humano(ret)]

    def _ret_mesa(self, ret, quem):
        c = ret.center() + QPointF(-30, -14)
        return K.ret_em(QPointF(c.x() + (78 if quem == HUMANO else -78), c.y() + (10 if quem == HUMANO else -6)),
                        self.LARG, self.ALT)

    def _giro_mesa(self, quem):
        return 5.0 if quem == HUMANO else -6.0

    def _ret_vira(self, ret):
        return K.ret_em(QPointF(ret.left() + 140, ret.center().y() - 24), self.LARG, self.ALT)

    def _centro_moeda(self, ret):
        return QPointF(ret.right() - 150, ret.top() + 158)

    def _botoes(self, ret):
        """Botões que valem agora: {acao: (QRectF, rótulo, cor)}."""
        out = {}
        x = ret.right() - 255
        y = ret.center().y() - 70
        if self.terminou or self.precisa_limpar:
            return out
        if self.pendente and self.pendente["quem"] == ATLAS:
            out[("aceito",)] = (QRectF(x, y, 210, 54), "Aceito", "atlas")
            out[("corro",)] = (QRectF(x, y + 66, 210, 54), "Corro", "vermelho")
            if self.pendente["valor"] < 12:
                prox = NOME_APOSTA[self._proxima_aposta(self.pendente["valor"])]
                out[("aumento",)] = (QRectF(x, y + 132, 210, 54), prox.capitalize() + "!", "amarelo")
        elif self._pode_pedir(HUMANO) and self.vez == HUMANO:
            prox = NOME_APOSTA[self._proxima_aposta(self.valor)]
            out[("truco",)] = (QRectF(x, y + 30, 210, 64), prox.capitalize() + "!", "amarelo")
        return out

    def centro_alvo(self, alvo, ret):
        if alvo == "aposta":
            return self._centro_moeda(ret)
        return self._ret_mesa(ret, alvo).center()

    def _sua_carta(self):
        return self.vez == HUMANO and self.vez_carta == HUMANO and not self.pendente \
            and not self.precisa_limpar and not self.terminou

    def chave_hover(self, x, y, ret):
        a = self.clique(x, y, ret)
        if a is None or (a[0] == "carta" and not self._sua_carta()):
            return None
        return a

    def ponto_demo(self, ret):
        if self._sua_carta() and self.maos[HUMANO]:
            return self._mao_humano(ret)[0][0] + QPointF(0, 20)
        b = self._botoes(ret)
        return next(iter(b.values()))[0].center() if b else None

    def _face(self, c):
        return K.face_baralho(c[0], c[1], c[0] == self.manilha)

    def desenhar(self, p, ret, anim=None):
        K.mesa(p, ret, "#1B4A39", costura=QColor(242, 195, 94, 70), semente=4)
        ev = self.ultimo
        alvo = ev.alvos[0] if ev and ev.alvos else None
        u_voo = pt.sair(pt.trecho(anim, 0.0, 0.6)) if anim is not None else 1.0
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        # ---- mão do Atlas
        for c, a in self._mao_atlas(ret):
            K.carta(p, K.ret_em(c, self.VW, self.VH), K.VERSO, a)
        # ---- vira com o monte atravessado por cima
        v = self._ret_vira(ret)
        pt.texto(p, QRectF(v.left() - 20, v.top() - 56, v.width() + 40, 26), "VIRA", 13,
                 QColor(255, 255, 255, 120), peso=800, quebra=False)
        K.carta(p, v.translated(0, -18), self._face(self.vira), -3)
        for k in range(3):
            K.carta(p, K.ret_em(v.center() + QPointF(4 - k * 1.5, 52 - k * 2.2), self.VW, self.VH),
                    K.VERSO, 90 - 2 + k, sombra=k == 0)
        chip = QRectF(v.center().x() - 74, v.bottom() + 56, 148, 34)
        pt.caixa(p, chip, pt.cor("fundo", 190), 17, borda=QColor(242, 195, 94, 140))
        p.save()
        p.setPen(QPen(K.OURO.darker(130), 1))
        p.setBrush(K.OURO)
        p.drawPath(pt.estrela_path(QPointF(chip.left() + 22, chip.center().y()), 9, 4.2))
        p.restore()
        pt.texto(p, chip.adjusted(34, 0, -8, 0), f"manilha {self.manilha}", 15, "amarelo",
                 Qt.AlignLeft | Qt.AlignVCenter, peso=750, quebra=False)
        # ---- lugares na mesa
        decidiu = None
        if self.mesa[HUMANO] is not None and self.mesa[ATLAS] is not None and self.vazas:
            decidiu = self.vazas[-1]
        for quem in (ATLAS, HUMANO):
            r = self._ret_mesa(ret, quem)
            if self.mesa[quem] is None:
                K.lugar(p, r, "Atlas" if quem == ATLAS else "Você")
        for quem in (ATLAS, HUMANO):
            c = self.mesa[quem]
            if c is None:
                continue
            r = self._ret_mesa(ret, quem)
            ang = self._giro_mesa(quem)
            ganhou = decidiu == quem
            perdeu = decidiu is not None and decidiu not in (quem, EMPATE)
            if alvo == quem and u_voo < 1 and "jogou" in ev.texto:
                if quem == HUMANO:
                    de, w0 = QPointF(ret.center().x(), ret.bottom() - self.ALT / 2 - 44), 1.0
                else:
                    de, w0 = QPointF(ret.center().x() - 40, ret.top() + self.VH / 2 + 34), self.VW / self.LARG
                pos = K.voo(u_voo, de, r.center(), 60)
                esc = w0 + (1 - w0) * u_voo
                rr = K.ret_em(pos, self.LARG, self.ALT)
                if quem == ATLAS and u_voo < 0.5:
                    K.carta(p, rr, K.VERSO, ang * u_voo, levanta=1 - u_voo, escala=esc, sx=1 - 2 * u_voo)
                else:
                    sx = 1.0 if quem == HUMANO else 2 * u_voo - 1
                    K.carta(p, rr, self._face(c), ang * u_voo, levanta=1 - u_voo, escala=esc, sx=sx)
                continue
            K.carta(p, r, self._face(c), ang, brilho="amarelo" if ganhou else None,
                    apagada=0.45 if perdeu else 0.0, levanta=0.5 if ganhou else 0.0)
        # ---- vazas: três tentos (feijões) no feltro
        base = self._ret_mesa(ret, HUMANO)
        y = max(base.bottom(), self._ret_mesa(ret, ATLAS).bottom()) + 34
        cx = ret.center().x() - 30
        pt.texto(p, QRectF(cx - 150, y - 12, 100, 24), "VAZAS", 12, QColor(255, 255, 255, 110),
                 Qt.AlignRight | Qt.AlignVCenter, peso=800, quebra=False)
        for k in range(3):
            res = self.vazas[k] if k < len(self.vazas) else None
            ctr = QPointF(cx - 30 + k * 30, y)
            if res is None:
                p.save()
                p.setPen(QPen(QColor(0, 0, 0, 90), 1.2))
                p.setBrush(QColor(0, 0, 0, 60))
                p.drawEllipse(ctr, 10, 10)
                p.restore()
            else:
                cor = {HUMANO: "humano", ATLAS: "atlas", EMPATE: "amarelo"}[res]
                esc = pt.pop(anim) if k == len(self.vazas) - 1 and alvo in (HUMANO, ATLAS) else 1.0
                pt.disco(p, ctr, 10, cor, esc)
        # ---- quanto vale a mão (moeda)
        mc = self._centro_moeda(ret)
        pt.texto(p, QRectF(mc.x() - 100, mc.y() - 86, 200, 22), "A MÃO VALE", 12,
                 QColor(255, 255, 255, 120), peso=800, quebra=False)
        pulo = pt.pop(anim) if alvo == "aposta" else 1.0
        valor = self.pendente["valor"] if self.pendente else self.valor
        self._moeda(p, mc, 46 * (0.8 + 0.2 * pulo), valor, pedindo=bool(self.pendente))
        # ---- placar em tentos (até 12)
        self._tentos(p, QRectF(ret.left() + 44, ret.bottom() - 116, 270, 80))
        # ---- mão do usuário
        sua = self._sua_carta()
        for i, (c, a) in enumerate(self._mao_humano(ret)):
            em_cima = hov == ("carta", i)
            lev = (0.7 if sua else 0.0) + (0.6 * self.brilho_hover if em_cima else 0.0)
            K.carta(p, K.ret_em(c, self.LARG, self.ALT), self._face(self.maos[HUMANO][i]), a,
                    levanta=lev, brilho="branco" if em_cima else None, brilho_forca=0.5)
        for acao, (rr, rot, cor) in self._botoes(ret).items():
            pt.botao(p, rr, rot, cor, px=24, cheio=acao in (("truco",), ("aceito",)),
                     hover=float(hov == acao) * self.brilho_hover)

    def _moeda(self, p, c, r, valor, pedindo=False):
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawEllipse(c + QPointF(3, 7), r, r * 0.96)
        p.setBrush(K.OURO.darker(150))
        p.drawEllipse(c, r, r)
        g = QRadialGradient(c + QPointF(-r * 0.3, -r * 0.4), r * 1.3)
        g.setColorAt(0, K.OURO.lighter(125))
        g.setColorAt(0.6, K.OURO)
        g.setColorAt(1, K.OURO.darker(125))
        p.setBrush(g)
        p.drawEllipse(c + QPointF(0, -2), r * 0.9, r * 0.9)
        pen = QPen(K.OURO.darker(140), 1.4, Qt.CustomDashLine)
        pen.setDashPattern([1.5, 2.5])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c + QPointF(0, -2), r * 0.76, r * 0.76)
        if pedindo:
            p.setPen(QPen(pt.cor("vermelho", 200), 3))
            p.drawEllipse(c, r + 8, r + 8)
        p.restore()
        rr = QRectF(c.x() - r, c.y() - r - 2, 2 * r, 2 * r)
        pt.texto(p, rr.translated(0, 2), str(valor), r * 0.95, K.OURO.darker(190), display=True, quebra=False)
        pt.texto(p, rr, str(valor), r * 0.95, QColor("#FFF6DC"), display=True, quebra=False)

    def _tentos(self, p, r):
        """Placar do jogo: 12 tentos por jogador (cheio = ponto)."""
        caixa = r.adjusted(-14, -10, 14, 10)
        pt.caixa(p, caixa, QColor(0, 0, 0, 70), 18)
        for k, (quem, nome_, cor) in enumerate(((HUMANO, "Você", "humano"), (ATLAS, "Atlas", "atlas"))):
            y = r.top() + 18 + k * 40
            pt.texto(p, QRectF(r.left(), y - 12, 60, 24), nome_, 15, cor, Qt.AlignLeft | Qt.AlignVCenter,
                     peso=750, quebra=False)
            for i in range(META):
                ctr = QPointF(r.left() + 72 + i * 16 + (i // 3) * 6, y)
                if i < self.pontos[quem]:
                    pt.disco(p, ctr, 6.2, cor, sombra_chao=False)
                else:
                    p.save()
                    p.setPen(QPen(QColor(255, 255, 255, 34), 1.2))
                    p.setBrush(QColor(0, 0, 0, 70))
                    p.drawEllipse(ctr, 5, 5)
                    p.restore()

    def clique(self, x, y, ret):
        ponto = QPointF(x, y)
        for acao, (r, _rot, _c) in self._botoes(ret).items():
            if r.contains(ponto):
                return acao
        rets = self._rets_mao(ret)
        for i in range(len(rets) - 1, -1, -1):
            if rets[i].adjusted(0, -24, 0, 0).contains(ponto):
                return ("carta", i)
        return None
