"""Batalha naval 8x8: frota 4, 3, 3, 2, 2 (navios sem encostar nem na diagonal).

Montagem (antes da partida): o usuário põe a frota dele, um navio de cada vez, clicando no mar
dele (a casa clicada é a proa: a ponta de cima ou da esquerda). Gira com a tecla R, com o botão
"Girar" ou com o botão direito (clique_direito). "Sortear" põe tudo de uma vez, clicar num navio
já posto tira ele de volta e "Pronto" começa. Pela voz: "sorteia", "gira", "B5", "B5 vertical",
"limpa", "pronto". A frota do Atlas é sempre sorteada.

Partida: à esquerda a frota do usuário (com os tiros do Atlas); à direita o mar do Atlas (neblina).
O usuário clica no mar do Atlas; a vez alterna a cada tiro; afundou avisa.
IA: fácil chuta (com erro de propósito); médio caça/alvo; difícil mapa de probabilidade com
os navios que ainda boiam. Os três sabem que em volta de navio afundado é água (regra do
"sem encostar"). Fala: "B5" (coluna A a H, linha 1 a 8).
"""
from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

N = 8
FROTA = (4, 3, 3, 2, 2)
LETRAS = "ABCDEFGH"


def vizinhos8(r, c):
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if (dr or dc) and 0 <= r + dr < N and 0 <= c + dc < N:
                yield r + dr, c + dc


def posicionar(rng) -> list:
    """Lista de navios (cada um uma lista de casas (linha, coluna)), sem encostar."""
    while True:
        navios, ocup = [], set()
        ok = True
        for tam in FROTA:
            for _ in range(300):
                hor = rng.random() < 0.5
                r = rng.randrange(N if hor else N - tam + 1)
                c = rng.randrange(N - tam + 1 if hor else N)
                casas = [(r, c + k) if hor else (r + k, c) for k in range(tam)]
                if any(x in ocup for x in casas):
                    continue
                navios.append(casas)
                for (a, b) in casas:
                    ocup.add((a, b))
                    ocup.update(vizinhos8(a, b))
                break
            else:
                ok = False
                break
        if ok:
            return navios


def nome_casa(rc) -> str:
    return f"{LETRAS[rc[1]]}{rc[0] + 1}"


def casas_do_navio(r, c, tam, hor) -> list:
    return [(r, c + k) if hor else (r + k, c) for k in range(tam)]


NOMES = {4: "Encouraçado", 3: "Cruzador", 2: "Destróier"}
VOZ_JOGO = "a casa do tiro, tipo 'B5' (coluna A a H, linha 1 a 8)"
VOZ_MONTAGEM = "\"sorteia\", \"gira\", \"pronto\" ou a casa do navio, tipo 'B5' ou 'B5 vertical'"


class Naval(Jogo):
    id = "naval"
    titulo = "Batalha naval"
    subtitulo = "Afunde a frota do Atlas"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        # a frota do usuário nasce vazia: ele monta antes da partida. montagem[i] = casas ou None,
        # na ordem de FROTA (assim os índices de afundados batem com os tamanhos)
        self.navios = {HUMANO: [], ATLAS: posicionar(self.rng)}
        self.montando = True
        self.montagem = [None] * len(FROTA)
        self.horizontal = True
        self.recem = []               # navios que acabaram de cair na água (animação)
        # tiros[quem] = casa -> "agua" | "acerto" (tiros de `quem` no mar do outro)
        self.tiros = {HUMANO: {}, ATLAS: {}}
        self.afundados = {HUMANO: [], ATLAS: []}   # índices de navios do OUTRO que `quem` afundou

    @property
    def voz(self) -> str:
        return VOZ_MONTAGEM if self.montando else VOZ_JOGO

    @property
    def guardar_ao_mudar_nivel(self) -> bool:
        """Trocar o nível na montagem não joga fora os navios que ele já pôs."""
        return self.montando and any(n is not None for n in self.montagem)

    # ------------------------------------------------------------ montagem
    def peca_atual(self):
        """Índice (em FROTA) do próximo navio a pôr, ou None se a frota está completa."""
        return next((i for i, n in enumerate(self.montagem) if n is None), None)

    def cabe(self, r, c, tam, hor) -> bool:
        """O navio cabe no mar e não encosta em nenhum já posto (nem na diagonal)?"""
        casas = casas_do_navio(r, c, tam, hor)
        if not all(0 <= a < N and 0 <= b < N for a, b in casas):
            return False
        ocup = set()
        for n in self.montagem:
            for casa in n or ():
                ocup.add(casa)
                ocup.update(vizinhos8(*casa))
        return not any(x in ocup for x in casas)

    def navio_em(self, rc):
        """Índice do navio já posto (montagem) que ocupa a casa, ou None."""
        for i, n in enumerate(self.montagem):
            if n is not None and rc in n:
                return i
        return None

    def _montar(self, acao) -> Evento:
        """Ações da montagem. Não contam como lance (nada de último lance nem vez)."""
        tipo = acao[0] if isinstance(acao, tuple) and acao else acao
        texto = None
        if tipo == "girar":
            self.horizontal = not self.horizontal
            texto = "girou o navio"
        elif tipo == "orientar":
            self.horizontal = bool(acao[1])
            texto = "deixou o navio " + ("deitado" if self.horizontal else "em pé")
        elif tipo == "sortear":
            self.montagem = posicionar(self.rng)
            self.recem = list(range(len(FROTA)))
            texto = "sorteou a frota dele"
        elif tipo == "limpar":
            if all(n is None for n in self.montagem):
                raise Invalido("Seu mar já está vazio.")
            self.montagem = [None] * len(FROTA)
            self.recem = []
            texto = "tirou todos os navios"
        elif tipo == "pronto":
            falta = sum(1 for n in self.montagem if n is None)
            if falta:
                raise Invalido(f"Falta pôr {falta} navio{'s' if falta > 1 else ''}.")
            self.navios[HUMANO] = [list(n) for n in self.montagem]
            self.montando = False
            self.recem = []
            texto = "montou a frota e a partida começou"
        elif tipo == "tirar":
            i = acao[1]
            if not (isinstance(i, int) and 0 <= i < len(FROTA)) or self.montagem[i] is None:
                raise Invalido("Não tem navio aí.")
            self.montagem[i] = None
            self.recem = []
            texto = f"tirou o {NOMES[FROTA[i]].lower()} da água"
        elif tipo == "por":
            r, c = acao[1], acao[2]
            if len(acao) > 3 and acao[3] is not None:
                self.horizontal = bool(acao[3])
            if not (0 <= r < N and 0 <= c < N):
                raise Invalido("Essa casa não existe.")
            i = self.peca_atual()
            if i is None:
                raise Invalido("A frota já está toda na água. Aperta Pronto!")
            tam = FROTA[i]
            casas = casas_do_navio(r, c, tam, self.horizontal)
            if not all(0 <= a < N and 0 <= b < N for a, b in casas):
                raise Invalido("Não cabe aí: o navio sai do mar.")
            if not self.cabe(r, c, tam, self.horizontal):
                raise Invalido("Não pode encostar em outro navio, nem na diagonal.")
            self.montagem[i] = casas
            self.recem = [i]
            texto = f"pôs o {NOMES[tam].lower()} em {nome_casa((r, c))}"
        if texto is None:
            raise Invalido("Primeiro monte sua frota: clica no seu mar ou em Sortear.")
        self.aviso = ""
        return Evento(HUMANO, texto)

    def atlas_age(self) -> bool:
        return not self.montando and super().atlas_age()

    def status(self) -> str:
        if not self.montando:
            return super().status()
        if self.aviso:
            return self.aviso
        return "Monte sua frota!" if self.peca_atual() is not None else "Tudo certo? Aperta Pronto!"

    # ------------------------------------------------------------ regras
    def _conhecida_agua(self, quem, rc) -> bool:
        """Casa que `quem` já sabe que é água (encosta num navio que ele afundou)."""
        frota = self.navios[outro(quem)]
        for i in self.afundados[quem]:
            for casa in frota[i]:
                if rc in vizinhos8(*casa):
                    return True
        return False

    def _atirar(self, quem, rc) -> Evento:
        alvo = self.navios[outro(quem)]
        tiros = self.tiros[quem]
        acertou = None
        for i, navio in enumerate(alvo):
            if rc in navio:
                acertou = i
        qual = ""
        if quem == HUMANO and self._conhecida_agua(HUMANO, rc):
            qual = "ruim"
        if acertou is None:
            tiros[rc] = "agua"
            texto = "deu água"
        else:
            tiros[rc] = "acerto"
            qual = "boa"
            if all(c in tiros for c in alvo[acertou]):
                self.afundados[quem].append(acertou)
                texto = f"afundou um navio de {len(alvo[acertou])}"
                if len(self.afundados[quem]) == len(alvo):
                    self.vencedor = quem
            else:
                texto = "acertou um navio"
        self.vez = outro(quem)
        return self._registrar(Evento(quem, texto, qual, [(quem, rc)]))

    def jogar_humano(self, rc) -> Evento:
        if self.montando:
            return self._montar(rc)
        self._vez_de_humano()
        if not (isinstance(rc, tuple) and len(rc) == 2 and 0 <= rc[0] < N and 0 <= rc[1] < N):
            raise Invalido("Essa casa não existe.")
        if rc in self.tiros[HUMANO]:
            raise Invalido("Você já atirou aí.")
        return self._atirar(HUMANO, rc)

    def aplicar_atlas(self, rc) -> Evento:
        if self.montando:
            raise Invalido("A frota ainda está sendo montada.")
        return self._atirar(ATLAS, rc)

    def _livres(self):
        t = self.tiros[ATLAS]
        return [(r, c) for r in range(N) for c in range(N) if (r, c) not in t]

    def _feridos(self):
        """Acertos do Atlas em navios que ainda não afundaram."""
        afund = set()
        for i in self.afundados[ATLAS]:
            afund.update(self.navios[HUMANO][i])
        return [rc for rc, v in self.tiros[ATLAS].items() if v == "acerto" and rc not in afund]

    def lance_atlas(self):
        livres = self._livres()
        uteis = [rc for rc in livres if not self._conhecida_agua(ATLAS, rc)] or livres
        if self.nivel == "facil" and ia.errar("facil", self.rng):
            return self.rng.choice(livres)
        if self.nivel == "dificil":
            return self._probabilidade(uteis)
        return self._caca_alvo(uteis)

    def _caca_alvo(self, uteis):
        feridos = self._feridos()
        if feridos:
            cand = []
            if len(feridos) >= 2:
                linhas = {r for r, _ in feridos}
                colunas = {c for _, c in feridos}
                if len(linhas) == 1:
                    r = feridos[0][0]
                    cs = sorted(c for _, c in feridos)
                    cand = [(r, cs[0] - 1), (r, cs[-1] + 1)]
                elif len(colunas) == 1:
                    c = feridos[0][1]
                    rs = sorted(r for r, _ in feridos)
                    cand = [(rs[0] - 1, c), (rs[-1] + 1, c)]
            cand = [x for x in cand if x in uteis]
            if not cand:
                for r, c in feridos:
                    for x in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                        if x in uteis:
                            cand.append(x)
            if cand:
                return self.rng.choice(cand)
        paridade = [x for x in uteis if (x[0] + x[1]) % 2 == 0]
        return self.rng.choice(paridade or uteis)

    def _probabilidade(self, uteis):
        tiros = self.tiros[ATLAS]
        feridos = set(self._feridos())
        proibidas = {rc for rc, v in tiros.items() if v == "agua"}
        afund = set()
        for i in self.afundados[ATLAS]:
            afund.update(self.navios[HUMANO][i])
        for casa in afund:
            proibidas.add(casa)
            proibidas.update(vizinhos8(*casa))
        restantes = [len(n) for i, n in enumerate(self.navios[HUMANO]) if i not in self.afundados[ATLAS]]
        peso = {}
        for tam in restantes:
            for hor in (True, False):
                for r in range(N if hor else N - tam + 1):
                    for c in range(N - tam + 1 if hor else N):
                        casas = [(r, c + k) if hor else (r + k, c) for k in range(tam)]
                        if any(x in proibidas for x in casas):
                            continue
                        bonus = 1 + 20 * sum(1 for x in casas if x in feridos)
                        for x in casas:
                            if x not in tiros:
                                peso[x] = peso.get(x, 0) + bonus
        cand = [x for x in uteis if x in peso]
        if not cand:
            return self.rng.choice(uteis)
        alto = max(peso[x] for x in cand)
        return self.rng.choice([x for x in cand if peso[x] == alto])

    def acao_falada(self, texto: str):
        t = sem_acento(texto or "").lower()
        m = re.search(r"\b([a-h])\s*-?\s*([1-8])\b", t)
        if self.montando:
            return self._fala_montagem(t, m)
        if not m:
            raise Invalido("Fala a casa tipo B5.")
        return (int(m.group(2)) - 1, LETRAS.index(m.group(1).upper()))

    def _fala_montagem(self, t, m):
        hor = None
        if re.search(r"\b(vertical|em pe|de pe|pra baixo|para baixo)\b", t):
            hor = False
        elif re.search(r"\b(horizontal|deitad[oa]|de lado|pro lado|para o lado)\b", t):
            hor = True
        if re.search(r"\b(sorte\w*|aleatori\w*|tanto faz|qualquer lugar|"
                     r"(poe|coloca|bota|monta)\w* (pra|por|para) mim)\b", t):
            return "sortear"
        if re.search(r"\b(limpa\w*|apaga\w*|tira tudo|tira todos)\b", t):
            return "limpar"
        if m:
            return ("por", int(m.group(2)) - 1, LETRAS.index(m.group(1).upper()), hor)
        if re.search(r"\b(gir\w*|vira\w*|roda\w*)\b", t):
            return "girar"
        if hor is not None:
            return ("orientar", hor)
        if re.search(r"\b(pronto|bora|comec\w*|vamos|pode ir|partiu|fechou)\b", t):
            return "pronto"
        raise Invalido("Fala a casa do navio tipo B5, ou \"sorteia\", ou \"pronto\".")

    def placar_jogo(self) -> str:
        if self.montando:
            postos = sum(1 for n in self.montagem if n is not None)
            return f"frota montada: usuário {postos} de {len(FROTA)} navios"
        return (f"navios afundados: usuário {len(self.afundados[HUMANO])}, "
                f"Atlas {len(self.afundados[ATLAS])} de {len(FROTA)}")

    def estado_texto(self) -> str:
        if self.montando:
            return ("o usuário ainda está posicionando os navios dele; os tiros só começam "
                    "quando ele apertar Pronto")
        return f"o usuário deu {len(self.tiros[HUMANO])} tiros e você {len(self.tiros[ATLAS])}"

    # ------------------------------------------------------------ tela
    def _grades(self, ret):
        meio = ret.width() / 2
        esq = QRectF(ret.left(), ret.top() + 70, meio - 14, ret.height() - 90)
        dir_ = QRectF(ret.left() + meio + 14, ret.top() + 70, meio - 14, ret.height() - 90)
        return {HUMANO: pt.quadrado_que_cabe(esq, N, N, 34), ATLAS: pt.quadrado_que_cabe(dir_, N, N, 34)}

    def centro_alvo(self, alvo, ret):
        quem, (r, c) = alvo
        g, casa = self._grades(ret)[outro(quem)]   # o tiro cai no mar do outro
        return QPointF(g.left() + (c + 0.5) * casa, g.top() + (r + 0.5) * casa)

    def _casa(self, dono, x, y, ret):
        g, casa = self._grades(ret)[dono]
        c = pt.casa_em(g, casa, x, y, N, N)
        return None if c is None else (c[1], c[0])

    def chave_hover(self, x, y, ret):
        if self.montando:
            return self._hover_montagem(x, y, ret)
        if self.terminou or self.vez != HUMANO:
            return None
        rc = self._casa(ATLAS, x, y, ret)
        return rc if rc is not None and rc not in self.tiros[HUMANO] else None

    def ponto_demo(self, ret):
        if self.montando:
            g, casa = self._grades(ret)[HUMANO]
            return QPointF(g.left() + 1.5 * casa, g.top() + 5.5 * casa)
        g, casa = self._grades(ret)[ATLAS]
        for rc in ((4, 5), (3, 3), (2, 6), (5, 2)):
            if rc not in self.tiros[HUMANO]:
                return QPointF(g.left() + (rc[1] + 0.5) * casa, g.top() + (rc[0] + 0.5) * casa)
        return None

    def _mar(self, p, g, casa, dono):
        """Água com volume: fundo azul-petróleo, luz no meio, ondinhas e a grade de cordas."""
        moldura = g.adjusted(-14, -14, 14, 14)
        pt.tabuleiro(p, g, "#2A3B4A", raio=22, moldura=14)
        agua = QPainterPath()
        agua.addRoundedRect(g, 10, 10)
        base = QColor("#123A52") if dono == HUMANO else QColor("#0F2C40")
        luz = QRadialGradient(g.center() + QPointF(-g.width() * 0.15, -g.height() * 0.2), g.width() * 0.8)
        luz.setColorAt(0, base.lighter(150))
        luz.setColorAt(1, base.darker(130))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(luz)
        p.drawPath(agua)
        p.setClipPath(agua)
        # ondinhas: arcos curtos espalhados (fixos, pela casa)
        p.setPen(QPen(QColor(160, 220, 255, 34), 1.6, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        for r in range(N):
            for c in range(N):
                k = (r * 7 + c * 13 + (3 if dono == ATLAS else 0)) % 5
                x = g.left() + (c + 0.2 + 0.12 * k) * casa
                y = g.top() + (r + 0.3 + 0.1 * ((k * 3) % 5)) * casa
                w = casa * 0.32
                p.drawArc(QRectF(x, y, w, w * 0.5), 20 * 16, 140 * 16)
                p.drawArc(QRectF(x + w * 0.85, y, w, w * 0.5), 20 * 16, 140 * 16)
        pt.textura(p, agua, 0.7, semente=12 + (dono == ATLAS))
        # grade
        p.setPen(QPen(QColor(200, 235, 255, 30), 1.2))
        for k in range(1, N):
            p.drawLine(QPointF(g.left() + k * casa, g.top()), QPointF(g.left() + k * casa, g.bottom()))
            p.drawLine(QPointF(g.left(), g.top() + k * casa), QPointF(g.right(), g.top() + k * casa))
        p.restore()
        pt.sombra_interna(p, g, 10, 110)
        return moldura

    def _navio(self, p, casas, g, casa, afundado=False):
        rs = [r for r, _ in casas]
        cs = [c for _, c in casas]
        hor = len(set(rs)) == 1
        x = QRectF(g.left() + min(cs) * casa, g.top() + min(rs) * casa,
                   (max(cs) - min(cs) + 1) * casa, (max(rs) - min(rs) + 1) * casa)
        p.save()
        p.translate(x.center())
        if not hor:
            p.rotate(90)
        comp = max(x.width(), x.height()) - casa * 0.18
        larg = casa * 0.56
        # casco: proa pontuda à direita, popa arredondada
        casco = QPainterPath(QPointF(-comp / 2 + larg * 0.35, -larg / 2))
        casco.lineTo(comp / 2 - larg * 0.7, -larg / 2)
        casco.quadTo(comp / 2 - larg * 0.1, -larg * 0.42, comp / 2, 0)
        casco.quadTo(comp / 2 - larg * 0.1, larg * 0.42, comp / 2 - larg * 0.7, larg / 2)
        casco.lineTo(-comp / 2 + larg * 0.35, larg / 2)
        casco.quadTo(-comp / 2, larg / 2, -comp / 2, 0)
        casco.quadTo(-comp / 2, -larg / 2, -comp / 2 + larg * 0.35, -larg / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawPath(casco.translated(casa * 0.05, casa * 0.08))
        tom = QColor("#8A94A3") if not afundado else QColor("#5C4A4E")
        gr = QLinearGradient(QPointF(0, -larg / 2), QPointF(0, larg / 2))
        gr.setColorAt(0, tom.lighter(130))
        gr.setColorAt(0.5, tom)
        gr.setColorAt(1, tom.darker(150))
        p.setBrush(gr)
        p.setPen(QPen(tom.darker(170), 1.4))
        p.drawPath(casco)
        # convés e torres
        p.setPen(Qt.NoPen)
        p.setBrush(tom.darker(125))
        conv = QRectF(-comp / 2 + larg * 0.3, -larg * 0.24, comp - larg * 1.05, larg * 0.48)
        p.drawRoundedRect(conv, larg * 0.2, larg * 0.2)
        n = len(casas)
        for k in range(n):
            cx = -comp / 2 + (k + 0.5) * comp / n - larg * 0.05
            torre = tom.lighter(118)
            p.setBrush(torre.darker(130))
            p.drawEllipse(QPointF(cx, larg * 0.03), larg * 0.2, larg * 0.2)
            p.setBrush(torre)
            p.drawEllipse(QPointF(cx, -larg * 0.01), larg * 0.16, larg * 0.16)
            if k == n // 2:
                p.setBrush(QColor(0, 0, 0, 70))
                p.drawRect(QRectF(cx, -larg * 0.05, larg * 0.42, larg * 0.1))
        # brilho no costado
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 60), 1.2))
        p.drawLine(QPointF(-comp / 2 + larg * 0.4, -larg * 0.38), QPointF(comp / 2 - larg * 0.8, -larg * 0.38))
        p.restore()

    def _fogo(self, p, cc, casa, t=1.0, fumaca=True):
        """Acerto: clarão vermelho com chama e brasa."""
        s = casa * 0.42 * t
        p.save()
        p.setPen(Qt.NoPen)
        g = QRadialGradient(cc, s * 1.4)
        g.setColorAt(0, QColor(255, 160, 90, 150))
        g.setColorAt(1, QColor(255, 80, 60, 0))
        p.setBrush(g)
        p.drawEllipse(cc, s * 1.4, s * 1.4)
        chama = QPainterPath(QPointF(cc.x(), cc.y() - s * 0.95))
        chama.cubicTo(cc.x() + s * 0.2, cc.y() - s * 0.5, cc.x() + s * 0.65, cc.y() - s * 0.2, cc.x() + s * 0.55, cc.y() + s * 0.25)
        chama.cubicTo(cc.x() + s * 0.45, cc.y() + s * 0.6, cc.x() - s * 0.45, cc.y() + s * 0.6, cc.x() - s * 0.55, cc.y() + s * 0.25)
        chama.cubicTo(cc.x() - s * 0.65, cc.y() - s * 0.15, cc.x() - s * 0.25, cc.y() - s * 0.3, cc.x(), cc.y() - s * 0.95)
        gc = QLinearGradient(QPointF(cc.x(), cc.y() - s), QPointF(cc.x(), cc.y() + s * 0.6))
        gc.setColorAt(0, QColor("#FFD36E"))
        gc.setColorAt(0.55, QColor("#FF8A4C"))
        gc.setColorAt(1, QColor("#E5484D"))
        p.setBrush(gc)
        p.drawPath(chama)
        p.setBrush(QColor(255, 244, 200, 220))
        p.drawEllipse(QPointF(cc.x(), cc.y() + s * 0.2), s * 0.2, s * 0.26)
        p.restore()

    def _respingo(self, p, cc, casa, t=1.0):
        """Água: pino branco (como no tabuleiro de verdade) e uma ondinha em volta."""
        if t <= 0.01:
            return
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(200, 230, 255, 55), 1.6))
        p.drawEllipse(cc + QPointF(0, casa * 0.04), casa * 0.3 * t, casa * 0.17 * t)
        p.restore()
        pt.disco(p, cc, casa * 0.12, "#E9EEF4", t)

    def _coordenadas(self, p, g, casa, moldura):
        for k in range(N):
            pt.texto(p, QRectF(g.left() + k * casa, moldura.bottom() + 4, casa, 24), LETRAS[k], 15,
                     "apagado", peso=700, quebra=False)
            pt.texto(p, QRectF(moldura.left() - 30, g.top() + k * casa, 24, casa), str(k + 1), 15,
                     "apagado", peso=700, quebra=False)

    def desenhar(self, p, ret, anim=None):
        if self.montando:
            self._desenhar_montagem(p, ret, anim)
            return
        grades = self._grades(ret)
        ultimo = self.ultimo.alvos[0] if self.ultimo and self.ultimo.alvos else None
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        for dono, (g, casa) in grades.items():
            atirador = outro(dono)
            moldura = self._mar(p, g, casa, dono)
            # cabeçalho: nome + navios que restam
            rot = "Sua frota" if dono == HUMANO else "Mar do Atlas"
            cor = "humano" if dono == HUMANO else "atlas"
            topo = QRectF(moldura.left(), moldura.top() - 54, moldura.width(), 40)
            pt.texto(p, topo, rot, 26, cor, Qt.AlignLeft | Qt.AlignVCenter, display=True, quebra=False)
            afund = set(self.afundados[atirador])
            x = moldura.right()
            for i in range(len(FROTA) - 1, -1, -1):
                tam = FROTA[i]
                w = tam * 9 + 4
                x -= w + 8
                r = QRectF(x, topo.center().y() - 5, w, 10)
                pt.caixa(p, r, pt.cor("vermelho", 120) if i in afund else pt.cor("texto2", 150), 5)
                if i in afund:
                    p.save()
                    p.setPen(QPen(pt.cor("fundo"), 2))
                    p.drawLine(QPointF(r.left() + 2, r.center().y()), QPointF(r.right() - 2, r.center().y()))
                    p.restore()
            self._coordenadas(p, g, casa, moldura)
            # navios
            visiveis = range(len(self.navios[dono])) if dono == HUMANO or self.terminou else sorted(afund)
            for i in visiveis:
                self._navio(p, self.navios[dono][i], g, casa, afundado=i in afund)
            # neblina no mar do Atlas: casas ainda não atiradas ficam veladas
            if dono == ATLAS:
                p.save()
                p.setPen(Qt.NoPen)
                for r in range(N):
                    for c in range(N):
                        if (r, c) in self.tiros[HUMANO] or self.terminou:
                            continue
                        x = QRectF(g.left() + c * casa + 3, g.top() + r * casa + 3, casa - 6, casa - 6)
                        p.setBrush(QColor(170, 200, 230, 14))
                        p.drawRoundedRect(x, 6, 6)
                p.restore()
            # tiros
            for rc, v in self.tiros[atirador].items():
                cc = QPointF(g.left() + (rc[1] + 0.5) * casa, g.top() + (rc[0] + 0.5) * casa)
                novo = ultimo == (atirador, rc) and anim is not None and anim < 1
                t = 1.0
                if novo:
                    f = pt.trecho(anim, 0.0, 0.38)
                    if f < 1:                        # o tiro caindo: ponto que cresce do alto
                        yb = cc.y() - casa * 1.6 * (1 - pt.sair(f))
                        p.save()
                        p.setPen(Qt.NoPen)
                        p.setBrush(QColor(0, 0, 0, int(80 * f)))
                        p.drawEllipse(cc, casa * 0.1 * f, casa * 0.06 * f)
                        p.setBrush(QColor("#E8EEF4"))
                        p.drawEllipse(QPointF(cc.x(), yb), casa * 0.08, casa * 0.12)
                        p.restore()
                        continue
                    t = pt.sair_back(pt.trecho(anim, 0.38, 0.8), 2.0)
                    # onda de impacto
                    u = pt.trecho(anim, 0.38, 1.0)
                    p.save()
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor(255, 255, 255, int(160 * (1 - u))), 2.5))
                    p.drawEllipse(cc, casa * (0.2 + 0.7 * u), casa * (0.14 + 0.5 * u))
                    p.restore()
                if v == "agua":
                    self._respingo(p, cc, casa, t)
                else:
                    self._fogo(p, cc, casa, t)
            # último tiro: anel que fica
            if ultimo is not None and ultimo[0] == atirador and (anim is None or anim >= 1):
                rc = ultimo[1]
                x = QRectF(g.left() + rc[1] * casa + 2, g.top() + rc[0] * casa + 2, casa - 4, casa - 4)
                pt.brilho_casa(p, x, "amarelo", 0.7, 8)
            # mira no hover
            if dono == ATLAS and hov is not None:
                r, c = hov
                cc = QPointF(g.left() + (c + 0.5) * casa, g.top() + (r + 0.5) * casa)
                a = 0.5 + 0.5 * self.brilho_hover
                p.save()
                p.setBrush(QColor(255, 143, 192, int(40 * a)))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(QRectF(g.left() + c * casa + 2, g.top() + r * casa + 2, casa - 4, casa - 4), 8, 8)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(pt.cor("humano", int(230 * a)), 2.4, Qt.SolidLine, Qt.RoundCap))
                rr = casa * (0.36 - 0.06 * self.brilho_hover)
                p.drawEllipse(cc, rr, rr)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    p.drawLine(cc + QPointF(dx * rr * 0.45, dy * rr * 0.45), cc + QPointF(dx * rr * 1.3, dy * rr * 1.3))
                p.restore()
        if self.ultimo and self.ultimo.quem == ATLAS:
            pt.mini_gotinha(p, self.centro_alvo(ultimo, ret), anim)

    def clique(self, x, y, ret):
        if self.montando:
            k = self._hover_montagem(x, y, ret)
            if k is None:
                return None
            if k[0] == "botao":
                return k[1]
            if k[0] == "tirar":
                return ("tirar", k[1])
            return ("por", k[1][0], k[1][1])
        return self._casa(ATLAS, x, y, ret)

    def clique_direito(self, x, y, ret):
        """Botão direito: na montagem gira o navio."""
        return "girar" if self.montando else None

    def acao_tecla(self, nome: str):
        """Tecla R: na montagem gira o navio."""
        return "girar" if self.montando and nome == "R" else None

    # ------------------------------------------------------------ tela da montagem
    ALT_LINHA = 52

    def _doca(self, ret):
        """O estaleiro (à direita, no lugar do mar do Atlas): a área de dentro da moldura."""
        return self._grades(ret)[ATLAS][0]

    def _botoes(self, ret):
        d = self._doca(ret)
        x0, w = d.left() + 14, d.width() - 28
        meia = (w - 12) / 2
        y = d.top() + 14 + len(FROTA) * self.ALT_LINHA + 10
        return {"girar": QRectF(x0, y, meia, 50), "sortear": QRectF(x0 + meia + 12, y, meia, 50),
                "pronto": QRectF(x0, y + 62, w, 56)}

    def _hover_montagem(self, x, y, ret):
        """("botao", nome) | ("tirar", i) | ("casa", (r, c), horizontal) | None."""
        if self.terminou:
            return None
        pto = QPointF(x, y)
        for nome, r in self._botoes(ret).items():
            if r.contains(pto):
                return ("botao", nome)
        rc = self._casa(HUMANO, x, y, ret)
        if rc is None:
            return None
        i = self.navio_em(rc)
        if i is not None:
            return ("tirar", i)
        if self.peca_atual() is None:
            return None
        return ("casa", rc, self.horizontal)

    def _navio_caindo(self, p, casas, g, casa, u):
        """Navio que acabou de ir para a água: desce encolhendo um tiquinho e espirra."""
        if u >= 1:
            self._navio(p, casas, g, casa)
            return
        if u <= 0:
            return
        rs = [r for r, _ in casas]
        cs = [c for _, c in casas]
        centro = QPointF(g.left() + (min(cs) + max(cs) + 1) / 2 * casa,
                         g.top() + (min(rs) + max(rs) + 1) / 2 * casa)
        e = pt.sair_back(min(1.0, u / 0.6), 2.2)
        p.save()
        p.setOpacity(min(1.0, u * 3))
        p.translate(centro)
        p.scale(1.25 - 0.25 * e, 1.25 - 0.25 * e)
        p.translate(-centro)
        self._navio(p, casas, g, casa)
        p.restore()
        # ondinha de espirro em volta do casco
        w = (max(cs) - min(cs) + 1) * casa
        h = (max(rs) - min(rs) + 1) * casa
        a = pt.trecho(u, 0.25, 1.0)
        if 0 < a < 1:
            p.save()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(220, 240, 255, int(150 * (1 - a))), 2.2))
            p.drawRoundedRect(QRectF(0, 0, w * (0.8 + 0.4 * a), h * (0.8 + 0.4 * a)).translated(
                centro - QPointF(w * (0.4 + 0.2 * a), h * (0.4 + 0.2 * a))), casa * 0.4, casa * 0.4)
            p.restore()

    def _previa(self, p, g, casa, rc, hor):
        """O navio da vez na casa sob o mouse: casas verdes se cabe, vermelhas se não."""
        i = self.peca_atual()
        if i is None:
            return
        tam = FROTA[i]
        casas = casas_do_navio(rc[0], rc[1], tam, hor)
        ok = self.cabe(rc[0], rc[1], tam, hor)
        dentro = [(a, b) for a, b in casas if 0 <= a < N and 0 <= b < N]
        cor = "verde" if ok else "vermelho"
        a = 0.55 + 0.45 * self.brilho_hover
        for (r, c) in dentro:
            x = QRectF(g.left() + c * casa + 3, g.top() + r * casa + 3, casa - 6, casa - 6)
            pt.caixa(p, x, pt.cor(cor, int(62 * a)), 9, borda=pt.cor(cor, int(200 * a)), largura_borda=2)
        if len(dentro) == len(casas):
            agua = QPainterPath()
            agua.addRoundedRect(g, 10, 10)
            p.save()
            p.setClipPath(agua)
            p.setOpacity((0.75 if ok else 0.4) * a)
            self._navio(p, casas, g, casa)
            p.restore()
        if not ok:                              # um xis no meio: não dá
            r0, c0 = dentro[len(dentro) // 2] if dentro else rc
            cc = QPointF(g.left() + (c0 + 0.5) * casa, g.top() + (r0 + 0.5) * casa)
            s = casa * 0.16
            p.save()
            p.setPen(QPen(pt.cor("vermelho", int(240 * a)), 3.2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(cc + QPointF(-s, -s), cc + QPointF(s, s))
            p.drawLine(cc + QPointF(-s, s), cc + QPointF(s, -s))
            p.restore()

    def _visto(self, p, cc, tam, c):
        """Marquinha de "ok" desenhada com traço (sem emoji)."""
        caminho = QPainterPath(cc + QPointF(-tam * 0.45, 0))
        caminho.lineTo(cc + QPointF(-tam * 0.12, tam * 0.32))
        caminho.lineTo(cc + QPointF(tam * 0.5, -tam * 0.36))
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(pt.cor(c), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(caminho)
        p.restore()

    def _estaleiro(self, p, ret, hov):
        d = self._doca(ret)
        moldura = d.adjusted(-14, -14, 14, 14)
        pt.tabuleiro(p, d, "#3A3428", raio=22, moldura=14)
        fundo = QPainterPath()
        fundo.addRoundedRect(d, 10, 10)
        luz = QRadialGradient(d.center() + QPointF(-d.width() * 0.2, -d.height() * 0.25), d.width() * 0.9)
        luz.setColorAt(0, QColor("#2B2F38"))
        luz.setColorAt(1, QColor("#17191F"))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(luz)
        p.drawPath(fundo)
        p.setClipPath(fundo)
        pt.textura(p, fundo, 0.8, semente=31)
        p.restore()
        pt.sombra_interna(p, d, 10, 110)
        topo = QRectF(moldura.left(), moldura.top() - 54, moldura.width(), 40)
        pt.texto(p, topo, "Estaleiro", 26, "amarelo", Qt.AlignLeft | Qt.AlignVCenter, display=True,
                 quebra=False)
        postos = sum(1 for n in self.montagem if n is not None)
        pt.texto(p, topo, f"{postos} de {len(FROTA)} na água", 17, "texto2",
                 Qt.AlignRight | Qt.AlignVCenter, peso=650, quebra=False)
        # a lista da frota
        atual = self.peca_atual()
        mini = 32.0
        for i, tam in enumerate(FROTA):
            lin = QRectF(d.left() + 10, d.top() + 14 + i * self.ALT_LINHA, d.width() - 20, self.ALT_LINHA - 6)
            posto = self.montagem[i] is not None
            if i == atual:
                pt.caixa(p, lin, pt.cor("humano", 30), 14, borda=pt.cor("humano", 150), largura_borda=1.6)
            elif posto:
                pt.caixa(p, lin, pt.cor("card2", 120), 14)
            gf = QRectF(lin.left() + 12, lin.center().y() - mini / 2, mini * 4, mini)
            p.save()
            if not posto and i != atual:
                p.setOpacity(0.45)
            self._navio(p, [(0, k) for k in range(tam)], gf, mini)
            p.restore()
            xt = lin.left() + 12 + 4 * mini + 14
            nome = QRectF(xt, lin.top() + 2, 190, lin.height() * 0.58)
            pt.texto(p, nome, NOMES[tam], 19, "texto" if i == atual or not posto else "texto2",
                     Qt.AlignLeft | Qt.AlignBottom, peso=700, quebra=False)
            pt.texto(p, QRectF(xt, nome.bottom(), 190, lin.height() * 0.4), f"{tam} casas", 14, "apagado",
                     Qt.AlignLeft | Qt.AlignTop, peso=600, quebra=False)
            pil = QRectF(lin.right() - 104, lin.center().y() - 15, 92, 30)
            if posto:
                pt.caixa(p, pil, pt.cor("atlas", 28), 15, borda=pt.cor("atlas", 90), largura_borda=1.2)
                self._visto(p, QPointF(pil.left() + 19, pil.center().y()), 14, "atlas")
                pt.texto(p, pil.adjusted(30, 0, -6, 0), "na água", 14, "atlas", Qt.AlignLeft | Qt.AlignVCenter,
                         peso=700, quebra=False)
            elif i == atual:
                pt.caixa(p, pil, pt.cor("humano", 200), 15)
                pt.texto(p, pil, "agora", 15, "fundo", peso=800, quebra=False)
        # botões
        bt = self._botoes(ret)
        sob = hov[1] if hov and hov[0] == "botao" else None
        h = lambda n: (0.4 + 0.6 * self.brilho_hover) if sob == n else 0.0   # noqa: E731
        pt.botao(p, bt["girar"], "    Girar (R)", "ceu", px=19, hover=h("girar"))
        # mini navio no botão girar: mostra se está deitado ou em pé agora
        r = bt["girar"].translated(0, -2 * h("girar"))
        cx, cy = r.left() + 34, r.center().y()
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(pt.cor("ceu", 220))
        if self.horizontal:
            p.drawRoundedRect(QRectF(cx - 14, cy - 5, 28, 10), 5, 5)
        else:
            p.drawRoundedRect(QRectF(cx - 5, cy - 14, 10, 28), 5, 5)
        p.restore()
        pt.botao(p, bt["sortear"], "Sortear", "lilas", px=19, hover=h("sortear"))
        falta = sum(1 for n in self.montagem if n is None)
        pt.botao(p, bt["pronto"], "Pronto! Bora jogar" if not falta else f"Pronto  (falta {falta})",
                 "atlas", ativo=not falta, px=21, hover=h("pronto") if not falta else 0.0, cheio=not falta)
        # dica
        dica = QRectF(d.left() + 16, bt["pronto"].bottom() + 4, d.width() - 32, d.bottom() - bt["pronto"].bottom() - 6)
        pt.texto(p, dica, "Clique no seu mar para pôr o navio. Clicou num navio? Ele volta.", 14,
                 "texto2", peso=550)

    def _desenhar_montagem(self, p, ret, anim):
        g, casa = self._grades(ret)[HUMANO]
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        moldura = self._mar(p, g, casa, HUMANO)
        topo = QRectF(moldura.left(), moldura.top() - 54, moldura.width(), 40)
        pt.texto(p, topo, "Sua frota", 26, "humano", Qt.AlignLeft | Qt.AlignVCenter, display=True, quebra=False)
        x = moldura.right()
        for i in range(len(FROTA) - 1, -1, -1):
            w = FROTA[i] * 9 + 4
            x -= w + 8
            r = QRectF(x, topo.center().y() - 5, w, 10)
            pt.caixa(p, r, pt.cor("humano", 200) if self.montagem[i] is not None else pt.cor("texto2", 50), 5)
        self._coordenadas(p, g, casa, moldura)
        # navios já postos (o que acabou de ir para a água cai com espirro)
        for i, n in enumerate(self.montagem):
            if n is None:
                continue
            u = 1.0
            if anim is not None and i in self.recem:
                atraso = 0.08 * self.recem.index(i) if len(self.recem) > 1 else 0.0
                u = pt.trecho(anim, atraso, atraso + 0.6)
            self._navio_caindo(p, n, g, casa, u)
            if hov is not None and hov[0] == "tirar" and hov[1] == i:
                rs = [a for a, _ in n]
                cs = [b for _, b in n]
                x = QRectF(g.left() + min(cs) * casa + 2, g.top() + min(rs) * casa + 2,
                           (max(cs) - min(cs) + 1) * casa - 4, (max(rs) - min(rs) + 1) * casa - 4)
                pt.brilho_casa(p, x, "vermelho", 0.5 + 0.5 * self.brilho_hover, 10)
        if hov is not None and hov[0] == "casa":
            self._previa(p, g, casa, hov[1], hov[2])
        self._estaleiro(p, ret, hov)
