"""Tela inicial do modo festa: a gotinha, abas de categoria, nível e os cards dos jogos.

Sem Qt de janela: desenhar(p, ...) pinta na tela virtual 1600x900 e clique(x, y) devolve
("jogo", id) | ("categoria", c) | ("nivel", n) | ("sair",) | None.

Animação (só enquanto mexe; parado, passo() devolve False e a janela desliga o timer):
  - hover no card: levanta, a sombra cresce, a borda pega a cor da categoria e a ilustração
    toca a animaçãozinha dela uma vez (icones.py);
  - clique: o card afunda um tiquinho;
  - a pílula da aba ativa desliza até a aba nova e os cards entram em cascata;
  - rolagem macia (rolagem_alvo -> rolagem).
"""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPen

from hud.miniapps.festa import catalogo, icones
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.ia import NIVEIS, NOME_NIVEL

ABAS = [("todos", "Todos")] + catalogo.CATEGORIAS
AREA = QRectF(40, 236, 1520, 664)          # onde os cards rolam (vai até o pé da tela)
COLUNAS = 5
CARD_L, CARD_A, VAO = 284, 252, 25
TOPO_GRADE = 16                            # folga para o card levantar sem cortar
DUR_ICONE = 0.9                            # s da animaçãozinha da ilustração
VEL_HOVER = 9.0                            # 1/s (aproximação exponencial)

NOME_CATEGORIA = dict(catalogo.CATEGORIAS)


def acento(categoria: str) -> QColor:
    return pt.cor(categoria if categoria in pt.C else "lilas")


class Hub:
    SAIR = QRectF(1432, 50, 128, 56)

    def __init__(self):
        self.categoria = "todos"
        self.rolagem = 0.0               # o que aparece
        self.rolagem_alvo = 0.0          # para onde a rodinha mandou
        self.mouse: Optional[QPointF] = None
        self.sobre: Optional[str] = None # id do card (ou "sair", "aba:x", "nivel:x") sob o mouse
        self.hv: dict = {}               # id -> 0..1 (hover suavizado)
        self.fase: dict = {}             # id -> s desde que o mouse entrou (ilustração)
        self.aperto: dict = {}           # id -> 0..1 (afunda no clique e volta)
        self.aba_x, self.aba_w = None, None
        self.entrada = 1.0               # 0..1 cascata dos cards ao trocar de aba

    # ------------------------------------------------------------ layout
    def entradas(self) -> list:
        lista = catalogo.disponiveis()
        if self.categoria != "todos":
            lista = [e for e in lista if e.categoria == self.categoria]
        return lista

    def _rets_cards(self):
        out = []
        x0 = AREA.left() + (AREA.width() - (COLUNAS * CARD_L + (COLUNAS - 1) * VAO)) / 2
        for k, e in enumerate(self.entradas()):
            lin, col = divmod(k, COLUNAS)
            r = QRectF(x0 + col * (CARD_L + VAO),
                       AREA.top() + TOPO_GRADE + lin * (CARD_A + VAO) - self.rolagem, CARD_L, CARD_A)
            out.append((e, r))
        return out

    def rolagem_maxima(self) -> float:
        linhas = (len(self.entradas()) + COLUNAS - 1) // COLUNAS
        altura = linhas * (CARD_A + VAO) + TOPO_GRADE + 30
        return max(0.0, altura - AREA.height())

    def rolar(self, delta: float) -> bool:
        antes = self.rolagem_alvo
        self.rolagem_alvo = max(0.0, min(self.rolagem_maxima(), self.rolagem_alvo + delta))
        return self.rolagem_alvo != antes

    @staticmethod
    def _rets_abas():
        out, x = [], 40.0
        for chave, nome in ABAS:
            w = 42 + 9.6 * len(nome) + (20 if chave != "todos" else 0)
            out.append((chave, nome, QRectF(x, 168, w, 46)))
            x += w + 6
        return out

    @staticmethod
    def _rets_niveis():
        return [(n, QRectF(1236 + i * 108, 168, 104, 46)) for i, n in enumerate(NIVEIS)]

    # ------------------------------------------------------------ animação
    def mover(self, x: float, y: float) -> bool:
        """Mouse andou: devolve True se o que está sob ele mudou (precisa redesenhar)."""
        self.mouse = QPointF(x, y)
        novo = self._sob(x, y)
        if novo != self.sobre:
            self.sobre = novo
            if novo is not None:
                self.fase[novo] = 0.0
            return True
        return False

    def _sob(self, x, y) -> Optional[str]:
        pto = QPointF(x, y)
        if self.SAIR.contains(pto):
            return "sair"
        for chave, _n, r in self._rets_abas():
            if r.contains(pto):
                return "aba:" + chave
        for n, r in self._rets_niveis():
            if r.contains(pto):
                return "nivel:" + n
        if AREA.contains(pto):
            for e, r in self._rets_cards():
                if r.contains(pto):
                    return e.id
        return None

    def apertar(self, chave: str):
        self.aperto[chave] = 1.0

    def passo(self, dt: float) -> bool:
        """Avança as animações; True enquanto ainda há algo mexendo."""
        mexe = False
        k = 1 - math.exp(-VEL_HOVER * dt)
        for chave in set(self.hv) | ({self.sobre} if self.sobre else set()):
            alvo = 1.0 if chave == self.sobre else 0.0
            v = self.hv.get(chave, 0.0)
            v += (alvo - v) * k
            if abs(alvo - v) < 0.004:
                v = alvo
            else:
                mexe = True
            if v == 0.0:
                self.hv.pop(chave, None)
            else:
                self.hv[chave] = v
        for chave in list(self.fase):
            self.fase[chave] += dt
            if self.fase[chave] >= DUR_ICONE:
                del self.fase[chave]
            else:
                mexe = True
        for chave in list(self.aperto):
            self.aperto[chave] -= dt / 0.22
            if self.aperto[chave] <= 0:
                del self.aperto[chave]
            else:
                mexe = True
        d = self.rolagem_alvo - self.rolagem
        if abs(d) > 0.5:
            self.rolagem += d * (1 - math.exp(-14 * dt))
            mexe = True
        else:
            self.rolagem = self.rolagem_alvo
        alvo = next(r for c, _n, r in self._rets_abas() if c == self.categoria)
        if self.aba_x is None:
            self.aba_x, self.aba_w = alvo.left(), alvo.width()
        dx, dw = alvo.left() - self.aba_x, alvo.width() - self.aba_w
        if abs(dx) > 0.3 or abs(dw) > 0.3:
            kk = 1 - math.exp(-16 * dt)
            self.aba_x += dx * kk
            self.aba_w += dw * kk
            mexe = True
        else:
            self.aba_x, self.aba_w = alvo.left(), alvo.width()
        if self.entrada < 1:
            self.entrada = min(1.0, self.entrada + dt / 0.55)
            mexe = True
        return mexe

    def animando(self) -> bool:
        return bool(self.fase or self.aperto or self.entrada < 1
                    or abs(self.rolagem_alvo - self.rolagem) > 0.5
                    or any(0 < v < 1 for v in self.hv.values())
                    or (self.sobre and self.hv.get(self.sobre, 0) < 1)
                    or any(v and k != self.sobre for k, v in self.hv.items())
                    or self._aba_mexendo())

    def _aba_mexendo(self) -> bool:
        if self.aba_x is None:
            return False
        alvo = next(r for c, _n, r in self._rets_abas() if c == self.categoria)
        return abs(alvo.left() - self.aba_x) > 0.3 or abs(alvo.width() - self.aba_w) > 0.3

    # ------------------------------------------------------------ desenho
    def desenhar(self, p, nivel: str, placar: dict, aviso: str = "", expressao: str = "feliz",
                 q_rosto: Optional[dict] = None):
        tela = QRectF(0, 0, pt.LARGURA, pt.ALTURA)
        pt.fundo(p, tela)
        self._cabecalho(p, placar, aviso, expressao, q_rosto)
        self._abas(p)
        self._niveis(p, nivel)
        self._grade(p, placar)

    def _cabecalho(self, p, placar, aviso, expressao, q_rosto):
        # a gotinha olha para o card sob o mouse
        olhar = (0.5, 0.2)
        if self.mouse is not None:
            dx, dy = self.mouse.x() - 100, self.mouse.y() - 96
            n = max(1.0, math.hypot(dx, dy))
            olhar = (max(-1, min(1, dx / n * 1.1)), max(-1, min(1, dy / n * 0.9)))
        pt.gotinha(p, QPointF(100, 94), 104, expressao, olhar=olhar, q=q_rosto)
        pt.texto(p, QRectF(178, 34, 700, 66), "Modo festa", 54, "texto", Qt.AlignLeft | Qt.AlignVCenter,
                 display=True, quebra=False)
        pt.texto(p, QRectF(180, 98, 900, 32),
                 aviso or "Escolhe um jogo: clica no card ou fala “vamos de damas”.",
                 19, "amarelo" if aviso else "texto2", Qt.AlignLeft | Qt.AlignVCenter, 500)
        # placar da noite
        a, b = placar_total(placar)
        pil = QRectF(1096, 50, 320, 56)
        pt.superficie(p, pil, "card", 28, elevacao=0.2)
        meio = pil.center().x()
        p.save()
        p.setPen(QPen(pt.cor("linha"), 1.5))
        p.drawLine(QPointF(meio, pil.top() + 14), QPointF(meio, pil.bottom() - 14))
        p.restore()
        for lado, nome, n, c in ((0, "Você", a, "humano"), (1, "Atlas", b, "atlas")):
            x0 = pil.left() if lado == 0 else meio
            area = QRectF(x0 + 18, pil.top(), pil.width() / 2 - 36, pil.height())
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(pt.cor(c))
            p.drawEllipse(QPointF(area.left() + 6, area.center().y()), 5, 5)
            p.restore()
            pt.texto(p, area.adjusted(18, 0, 0, 0), nome, 18, "texto2", Qt.AlignLeft | Qt.AlignVCenter, 600)
            pt.texto(p, area, str(n), 32, c, Qt.AlignRight | Qt.AlignVCenter, display=True)
        # sair
        h = self.hv.get("sair", 0.0)
        r = QRectF(self.SAIR).translated(0, -2 * h)
        pt.caixa(p, r, pt.misturar(pt.cor("card"), pt.cor("vermelho", 255), 0.12 + 0.18 * h), r.height() / 2,
                 borda=pt.cor("vermelho", 60 + 120 * h), largura_borda=1.5)
        pt.glifo(p, "fechar", QPointF(r.left() + 34, r.center().y()), 18,
                 pt.misturar("texto2", "vermelho", 0.4 + 0.6 * h))
        pt.texto(p, r.adjusted(48, 0, -10, 0), "Sair", 19, pt.misturar("texto", "vermelho", 0.3 * h),
                 Qt.AlignLeft | Qt.AlignVCenter, 650)

    def _abas(self, p):
        abas = self._rets_abas()
        trilho = QRectF(abas[0][2].left() - 6, 162, abas[-1][2].right() - abas[0][2].left() + 12, 58)
        pt.caixa(p, trilho, "card", 29)
        if self.aba_x is None:
            alvo = next(r for c, _n, r in abas if c == self.categoria)
            self.aba_x, self.aba_w = alvo.left(), alvo.width()
        ind = QRectF(self.aba_x, 168, self.aba_w, 46)
        ac = acento(self.categoria) if self.categoria != "todos" else pt.cor("texto")
        pt.superficie(p, ind, pt.misturar(pt.cor("card2"), ac, 0.16), 23, elevacao=0.3)
        for chave, nome, r in abas:
            ativa = chave == self.categoria
            h = self.hv.get("aba:" + chave, 0.0)
            c = pt.cor("texto") if ativa else pt.misturar("texto2", "texto", h)
            x = r.left() + 20
            if chave != "todos":
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(acento(chave) if ativa or h > 0.01 else pt.cor(acento(chave), 150))
                p.drawEllipse(QPointF(x + 5, r.center().y()), 5, 5)
                p.restore()
                x += 18
            pt.texto(p, QRectF(x, r.top(), r.right() - x, r.height()), nome, 18, c,
                     Qt.AlignLeft | Qt.AlignVCenter, 700 if ativa else 600, quebra=False)

    def _niveis(self, p, nivel):
        rets = self._rets_niveis()
        pt.texto(p, QRectF(rets[0][1].left() - 110, 168, 96, 46), "Nível", 17, "apagado",
                 Qt.AlignRight | Qt.AlignVCenter, 600)
        trilho = QRectF(rets[0][1].left() - 6, 162, rets[-1][1].right() - rets[0][1].left() + 12, 58)
        pt.caixa(p, trilho, "card", 29)
        for n, r in rets:
            segmento_nivel(p, r, n, n == nivel, self.hv.get("nivel:" + n, 0.0))

    def _grade(self, p, placar):
        p.save()
        p.setClipRect(AREA.adjusted(-40, 0, 40, 0))
        cards = self._rets_cards()
        # quem está em hover vai por último (a sombra dele passa por cima dos vizinhos)
        cards.sort(key=lambda er: self.hv.get(er[0].id, 0.0))
        for k, (e, r) in enumerate(cards):
            if r.bottom() < AREA.top() - 20 or r.top() > AREA.bottom() + 20:
                continue
            self._card(p, e, r, placar.get(e.id))
        p.restore()
        # pé da tela: os cards somem num degradê em vez de cortar seco
        fim = QRectF(0, pt.ALTURA - 64, pt.LARGURA, 64)
        g = QLinearGradient(fim.topLeft(), fim.bottomLeft())
        g.setColorAt(0, pt.cor("fundo", 0))
        g.setColorAt(1, pt.cor("fundo", 245))
        p.fillRect(fim, g)
        topo = QRectF(0, AREA.top() - 2, pt.LARGURA, 14)
        g2 = QLinearGradient(topo.topLeft(), topo.bottomLeft())
        g2.setColorAt(0, pt.cor("fundo", 200 if self.rolagem > 4 else 0))
        g2.setColorAt(1, pt.cor("fundo", 0))
        p.fillRect(topo, g2)
        mx = self.rolagem_maxima()
        if mx > 0:          # barrinha de rolagem fininha
            trilho = QRectF(AREA.right() + 14, AREA.top() + 20, 4, AREA.height() - 80)
            frac = trilho.height() / (trilho.height() + mx)
            alt = trilho.height() * frac
            y = trilho.top() + (trilho.height() - alt) * (self.rolagem / mx)
            pt.caixa(p, trilho, pt.cor("card2"), 2)
            pt.caixa(p, QRectF(trilho.left(), y, 4, alt), pt.cor("texto2", 120), 2)

    def _card(self, p, e, r: QRectF, pl: Optional[dict]):
        h = pt.suave(self.hv.get(e.id, 0.0))
        ap = self.aperto.get(e.id, 0.0)
        ac = acento(e.categoria)
        # entrada em cascata ao trocar de aba
        idx = next((k for k, x in enumerate(self.entradas()) if x.id == e.id), 0)
        u = pt.trecho(self.entrada, min(0.5, idx * 0.035), min(0.5, idx * 0.035) + 0.5)
        if u <= 0.001:
            return
        p.save()
        p.setOpacity(pt.sair(u))
        r = QRectF(r).translated(0, 18 * (1 - pt.sair(u)) - 7 * h + 3 * ap)
        if ap:
            s = 1 - 0.025 * ap
            p.translate(r.center())
            p.scale(s, s)
            p.translate(-r.center())
        pt.superficie(p, r, pt.misturar(pt.cor("card"), pt.cor("card2"), 0.35 * h), 24,
                      elevacao=0.18 + 0.82 * h, borda=pt.cor(ac, int(26 + 120 * h)))
        # vitrine com a cor da categoria e uma textura discreta dela
        vit = QRectF(r.left() + 10, r.top() + 10, r.width() - 20, 146)
        _vitrine(p, vit, e.categoria, h)
        f = 1.0
        if e.id in self.fase:
            f = self.fase[e.id] / DUR_ICONE
        p.save()
        p.setClipRect(vit.adjusted(-2, -30, 2, 2))
        ic = QRectF(vit)
        if h:
            s = 1 + 0.045 * h
            p.translate(ic.center())
            p.scale(s, s)
            p.translate(-ic.center())
        icones.desenhar(p, e.id, ic, h, f)
        p.restore()
        # placar do jogo (chip no canto da vitrine)
        if pl and (pl.get("humano") or pl.get("atlas") or pl.get("empate") or pl.get("juntos")):
            if pl.get("juntos"):
                s, cs = f"juntos {pl['juntos']}", "lilas"
            else:
                s, cs = f"{pl.get('humano', 0)} × {pl.get('atlas', 0)}", "texto"
            chip = QRectF(vit.right() - 74, vit.top() + 10, 64, 26)
            pt.caixa(p, chip, pt.cor("fundo", 190), 13)
            pt.texto(p, chip, s, 14, cs, peso=700, quebra=False)
        tit = catalogo.titulo(e.id)
        pt.texto(p, QRectF(r.left() + 20, r.top() + 166, r.width() - 40, 30), tit, 22, "texto",
                 Qt.AlignLeft | Qt.AlignVCenter, 750, quebra=False)
        c = catalogo.classe(e.id)
        sub = c.subtitulo if c is not None else "Abre o tabuleiro do canto"
        pt.texto(p, QRectF(r.left() + 20, r.top() + 196, r.width() - 40, 24), sub, 15, "texto2",
                 Qt.AlignLeft | Qt.AlignVCenter, 500, quebra=False)
        # rodapé: categoria (e a setinha que aparece no hover)
        pt.texto(p, QRectF(r.left() + 20, r.top() + 222, 200, 18), NOME_CATEGORIA.get(e.categoria, "").upper(),
                 11.5, pt.cor(ac, 150 + int(105 * h)), Qt.AlignLeft | Qt.AlignVCenter, 750, quebra=False)
        if h > 0.02:
            pt.texto(p, QRectF(r.right() - 120 + 10 * (1 - h), r.top() + 218, 100, 24), "Jogar",
                     14, pt.cor(ac, int(255 * h)), Qt.AlignRight | Qt.AlignVCenter, 750, quebra=False)
        p.restore()

    # ------------------------------------------------------------ clique
    def clique(self, x: float, y: float):
        pto = QPointF(x, y)
        if self.SAIR.contains(pto):
            return ("sair",)
        for chave, _nome, r in self._rets_abas():
            if r.contains(pto):
                return ("categoria", chave)
        for n, r in self._rets_niveis():
            if r.contains(pto):
                return ("nivel", n)
        if AREA.contains(pto):
            for e, r in self._rets_cards():
                if r.contains(pto):
                    return ("jogo", e.id)
        return None

    def mudar_categoria(self, c: str):
        if c in dict(ABAS) and c != self.categoria:
            self.categoria = c
            self.rolagem = self.rolagem_alvo = 0.0
            self.entrada = 0.0


_TEXTURAS: dict = {}


def _textura(categoria: str, w: int, h: int) -> QImage:
    """Textura bem discreta da categoria (desenhada uma vez e guardada)."""
    chave = (categoria, w, h)
    if chave in _TEXTURAS:
        return _TEXTURAS[chave]
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    branco = QColor(255, 255, 255, 6)
    if categoria == "tabuleiro":        # cruzinhas de interseção (como um goban)
        s = 24
        p.setPen(QPen(QColor(255, 255, 255, 14), 1.2))
        for i in range(0, w + s, s):
            for j in range(0, h + s, s):
                p.drawLine(QPointF(i - 3, j), QPointF(i + 3, j))
                p.drawLine(QPointF(i, j - 3), QPointF(i, j + 3))
    elif categoria == "cartas":         # losangos de verso de carta
        p.setPen(QPen(branco, 1.4))
        for k in range(-h, w, 18):
            p.drawLine(QPointF(k, 0), QPointF(k + h, h))
            p.drawLine(QPointF(k + h, 0), QPointF(k, h))
    elif categoria == "palavras":       # pautado de caderno
        p.setPen(QPen(QColor(255, 255, 255, 9), 1.2))
        for y in range(14, h, 16):
            p.drawLine(QPointF(0, y), QPointF(w, y))
    else:                               # rapidinhos: pontinhos
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 13))
        for i in range(0, w, 16):
            for j in range(0, h, 16):
                p.drawEllipse(QPointF(i + 8 * ((j // 16) % 2), j), 1.4, 1.4)
    p.end()
    _TEXTURAS[chave] = img
    return img


def _vitrine(p, vit: QRectF, categoria: str, h: float):
    from PySide6.QtGui import QPainterPath, QRadialGradient
    ac = acento(categoria)
    path = QPainterPath()
    path.addRoundedRect(vit, 18, 18)
    p.save()
    p.setClipPath(path)
    p.fillRect(vit, pt.misturar(pt.cor("fundo2"), ac, 0.07 + 0.05 * h))
    g = QRadialGradient(QPointF(vit.center().x(), vit.top() + vit.height() * 0.38), vit.width() * 0.62)
    g.setColorAt(0, pt.cor(ac, int(40 + 34 * h)))
    g.setColorAt(1, pt.cor(ac, 0))
    p.fillRect(vit, g)
    p.drawImage(vit.topLeft(), _textura(categoria, int(vit.width()), int(vit.height())))
    p.restore()


CORES_NIVEL = {"facil": "verde", "medio": "amarelo", "dificil": "vermelho"}


def segmento_nivel(p, r: QRectF, n: str, ativo: bool, h: float = 0.0, px: float = 17):
    """Um botão do seletor de nível: barrinhas de força (1, 2, 3) na cor do nível + o nome."""
    cn = CORES_NIVEL.get(n, "atlas")
    if ativo:
        pt.superficie(p, r, "#34343E", r.height() / 2, elevacao=0.3)
    elif h > 0.01:
        pt.caixa(p, r, pt.cor("card2", int(170 * h)), r.height() / 2)
    k = NIVEIS.index(n) + 1 if n in NIVEIS else 1
    larg = pt.largura_texto(NOME_NIVEL[n], px, 700) if _tem_app() else 9 * len(NOME_NIVEL[n])
    x0 = r.center().x() - (larg + 24) / 2
    p.save()
    p.setPen(Qt.NoPen)
    for i in range(3):
        hh = 5 + i * 4
        p.setBrush(pt.cor(cn, 255 if (i < k and ativo) else 110 if i < k else 35))
        p.drawRoundedRect(QRectF(x0 + i * 6, r.center().y() + 7 - hh, 4, hh), 1.5, 1.5)
    p.restore()
    pt.texto(p, QRectF(x0 + 24, r.top(), larg + 10, r.height()), NOME_NIVEL[n], px,
             "texto" if ativo else pt.misturar("texto2", "texto", h), Qt.AlignLeft | Qt.AlignVCenter,
             700 if ativo else 600, quebra=False)


def _tem_app() -> bool:
    from PySide6.QtGui import QGuiApplication
    return QGuiApplication.instance() is not None


def placar_total(placar: dict) -> tuple:
    a = sum(v.get("humano", 0) for v in placar.values())
    b = sum(v.get("atlas", 0) for v in placar.values())
    return a, b
