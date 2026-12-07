"""Janela do modo festa: sem borda, ocupa o monitor da DIREITA inteiro (menos a barra do GNOME).

Desenha numa tela virtual de 1600x900 escalada para o monitor (sobra = faixa do fundo).
CPU: parada não tem timer de quadros. O QTimer (60 fps) só liga enquanto algo anima de verdade:
  - o lance novo (~0,8 s: peça caindo/deslizando, a gotinha pousando);
  - a troca hub <-> jogo (fade + deslize de 0,4 s);
  - hover nos cards e botões (levanta, sombra cresce, ilustração toca uma vez);
  - o destaque da casa sob o mouse aparecendo;
  - o fim de jogo (faixa com mola e confete leve, ~2,4 s);
  - um jogo de tempo real (pong, cobrinha) correndo.
A gotinha do painel é o ModeloRosto da ilha: troca de expressão com a mola dela e pisca de vez
em quando (disparo único). Escondida, para tudo. Cliques, rodinha e teclado vão para o ControleFesta.
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPen, QTransform
from PySide6.QtWidgets import QWidget

from hud.ilha import rosto as rosto_ilha
from hud.miniapps.festa import catalogo
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, JUNTOS
from hud.miniapps.festa.hub import Hub, acento, segmento_nivel
from hud.miniapps.festa.ia import NIVEIS

QUADRO_MS = 16                 # ~60 fps, só enquanto anima
DURACAO_ANIM = 0.8
DURACAO_TROCA = 0.42
DURACAO_FIM = 3.0
RET_JOGO = QRectF(40, 110, 1100, 760)
PAINEL = QRectF(1170, 110, 390, 760)
VOLTAR = QRectF(40, 30, 168, 56)
REVANCHE = QRectF(1194, 690, 342, 60)
OUTRO = QRectF(1194, 764, 342, 60)
LADO = "direito"               # a tela de jogos mora SEMPRE no monitor da direita


def _rets_niveis():
    return [(n, QRectF(1196 + i * 114, 610, 104, 44)) for i, n in enumerate(NIVEIS)]


class Suaves:
    """Valores 0..1 que seguem um alvo com aproximação exponencial (hover de botões)."""

    def __init__(self, vel: float = 10.0):
        self.v: dict = {}
        self.alvo: dict = {}
        self.vel = vel

    def __getitem__(self, k) -> float:
        return self.v.get(k, 0.0)

    def mirar(self, k, alvo: float):
        self.alvo[k] = alvo

    def so(self, k):
        """Só k fica em 1; o resto vai a 0."""
        for x in set(self.v) | set(self.alvo):
            self.alvo[x] = 1.0 if x == k else 0.0
        if k is not None:
            self.alvo[k] = 1.0

    def passo(self, dt: float) -> bool:
        mexe = False
        f = 1 - math.exp(-self.vel * dt)
        for k, a in list(self.alvo.items()):
            v = self.v.get(k, 0.0)
            v += (a - v) * f
            if abs(a - v) < 0.004:
                v = a
            else:
                mexe = True
            self.v[k] = v
            if v == 0.0 and a == 0.0:
                self.v.pop(k, None)
                self.alvo.pop(k, None)
        return mexe

    def mexendo(self) -> bool:
        return any(abs(self.alvo.get(k, 0.0) - self.v.get(k, 0.0)) >= 0.004
                   for k in set(self.v) | set(self.alvo))


class JanelaFesta(QWidget):
    def __init__(self, controle, parent=None):
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint)
        self.setWindowTitle("Atlas — modo festa")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.c = controle
        self.hub = Hub()
        self.resize(1280, 720)
        self._anim_t0 = None
        self._ultimo = time.monotonic()
        self.timer = QTimer(self, interval=QUADRO_MS, timeout=self._tique)
        self.timer.setTimerType(Qt.PreciseTimer)
        # a gotinha do painel/hub (expressão com a mola da ilha)
        self.rosto = rosto_ilha.ModeloRosto(self)
        self.rosto.definir("feliz", imediato=True)
        self.rosto.mudou.connect(self.update)
        # troca de tela
        self._tela_vista = None
        self._troca_t0 = None
        self._troca_dir = 1
        self._velho = None            # QImage da tela anterior (para o fade/deslize)
        self._ultimo_img = None
        # hover/aperto dos botões da tela de jogo
        self.hv = Suaves(11.0)
        self.aperto: dict = {}
        self._sobre = None
        # hover dentro do jogo (destaque das casas possíveis)
        self._chave_jogo = None
        self._hover_jogo_t0 = None
        # fim de jogo
        self._fim_de = None           # (id do jogo, n_lances) do fim já visto
        self._fim_t0 = None
        self._confete = []

    # ------------------------------------------------------------ chamados pelo controle
    def mudou(self):
        self._sincronizar()
        self._talvez_ligar()
        self.update()

    def animar(self):
        self._anim_t0 = time.monotonic()
        self._sincronizar()
        self._talvez_ligar()
        self.update()

    def anim(self):
        if self._anim_t0 is None:
            return None
        u = (time.monotonic() - self._anim_t0) / DURACAO_ANIM
        if u >= 1:
            self._anim_t0 = None
            return None
        return max(0.0, u)

    # ------------------------------------------------------------ estado das animações
    def _sincronizar(self):
        """Confere troca de tela, fim de jogo e expressão da gotinha (thread da tela)."""
        tela = self.c.tela if self.c.jogo is not None else "hub"
        if self._tela_vista is None:
            self._tela_vista = tela
        elif tela != self._tela_vista:
            self._troca_dir = 1 if tela == "jogo" else -1
            self._tela_vista = tela
            self._velho = self._ultimo_img
            self._troca_t0 = time.monotonic() if self._velho is not None else None
            self._chave_jogo = None
            self._fim_t0 = None
            self._sobre = None
            self.hv.so(None)
        j = self.c.jogo
        if tela == "jogo" and j is not None and j.terminou:
            marca = (j.id, j.n_lances, j.vencedor)
            if marca != self._fim_de:
                self._fim_de = marca
                self._fim_t0 = time.monotonic() + (DURACAO_ANIM if self._anim_t0 else 0.0)
                if j.vencedor in (HUMANO, JUNTOS):
                    self._confete = pt.novo_confete(RET_JOGO, 90)
                else:
                    self._confete = []
        elif j is None or not j.terminou:
            self._fim_de = None
            self._fim_t0 = None
        expr = self._expressao(j) if (tela == "jogo" and j is not None) else (
            "pensando" if self.c.pensando else "feliz")
        self.rosto.definir(expr)

    def _t_fim(self):
        if self._fim_t0 is None:
            return None
        return time.monotonic() - self._fim_t0

    def _troca(self):
        if self._troca_t0 is None:
            return None
        u = (time.monotonic() - self._troca_t0) / DURACAO_TROCA
        if u >= 1:
            self._troca_t0 = None
            self._velho = None
            return None
        return max(0.0, u)

    def _precisa_timer(self) -> bool:
        if not self.isVisible():
            return False
        if self._anim_t0 is not None or self._troca_t0 is not None:
            return True
        if self.hv.mexendo() or self.aperto:
            return True
        t = self._t_fim()
        if t is not None and t < DURACAO_FIM:
            return True
        if self._hover_jogo_t0 is not None and time.monotonic() - self._hover_jogo_t0 < 0.3:
            return True
        if self.c.tela != "jogo" or self.c.jogo is None:
            return self.hub.animando()
        j = self.c.jogo
        return bool(j is not None and j.tempo_real and getattr(j, "correndo", False) and not j.terminou)

    def _talvez_ligar(self):
        if self._precisa_timer():
            if not self.timer.isActive():
                self._ultimo = time.monotonic()
                self.timer.start()
        else:
            self.timer.stop()

    def _tique(self):
        agora = time.monotonic()
        dt_, self._ultimo = min(0.05, agora - self._ultimo), agora
        self.c.tique(dt_)
        self.hub.passo(dt_)
        self.hv.passo(dt_)
        for k in list(self.aperto):
            self.aperto[k] -= dt_ / 0.22
            if self.aperto[k] <= 0:
                del self.aperto[k]
        self._sincronizar()
        self.update()
        if not self._precisa_timer():
            self.timer.stop()

    def hideEvent(self, ev):
        self.timer.stop()
        self.rosto.pausar(True)
        super().hideEvent(ev)

    def showEvent(self, ev):
        self.rosto.pausar(False)
        self._sincronizar()
        self._talvez_ligar()
        super().showEvent(ev)

    # ------------------------------------------------------------ escala e posição
    def _transformacao(self) -> QTransform:
        s = min(self.width() / pt.LARGURA, self.height() / pt.ALTURA)
        t = QTransform()
        t.translate((self.width() - pt.LARGURA * s) / 2, (self.height() - pt.ALTURA * s) / 2)
        t.scale(s, s)
        return t

    def _virtual(self, pos) -> QPointF:
        inv, _ok = self._transformacao().inverted()
        return inv.map(QPointF(pos))

    def posicionar(self, lado: str = LADO):
        """O monitor inteiro do lado pedido (pela posição x real das telas), menos a barra
        de cima do GNOME (availableGeometry), sem bordas."""
        from hud.miniapps.mapinha.posicao import ocupar_monitor, tela_do_lado
        tela = tela_do_lado(QGuiApplication.screens(), lado) or QGuiApplication.primaryScreen()
        if tela is None:
            return
        g = tela.availableGeometry()
        if self.windowHandle() is not None:
            self.windowHandle().setScreen(tela)
        ocupar_monitor(self, g, tela_cheia=True)     # tela cheia de verdade, sem a barra

    # ------------------------------------------------------------ desenho
    def paintEvent(self, _ev):
        dpr = self.devicePixelRatioF()
        img = QImage(int(self.width() * dpr), int(self.height() * dpr), QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        p = QPainter(img)
        self.desenhar_em(p)
        p.end()
        self._ultimo_img = img
        w = QPainter(self)
        w.drawImage(0, 0, img)
        w.end()

    def desenhar_em(self, p: QPainter):
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(QRectF(0, 0, self.width(), self.height()), pt.C["fundo"])
        self._sincronizar()
        u = self._troca()
        if u is not None and self._velho is not None:
            e = pt.sair(u)
            d = 70 * self._troca_dir
            p.save()
            p.setOpacity(1 - pt.suave(min(1.0, u * 1.6)))
            p.drawImage(QRectF(-d * e, 0, self.width(), self.height()), self._velho)
            p.restore()
            p.save()
            p.setOpacity(pt.suave(u))
            p.translate(d * (1 - e), 0)
            self._desenhar_atual(p)
            p.restore()
        else:
            self._desenhar_atual(p)

    def _desenhar_atual(self, p: QPainter):
        p.save()
        p.setTransform(self._transformacao(), True)
        with self.c.trava:
            if self.c.tela == "jogo" and self.c.jogo is not None:
                self._desenhar_jogo(p)
            else:
                self.hub.desenhar(p, self.c.nivel, self.c.placar, self.c.aviso_hub,
                                  "pensando" if self.c.pensando else "feliz", q_rosto=self.rosto.quadro())
        p.restore()

    def _expressao(self, j) -> str:
        if self.c.pensando:
            return "pensando"
        if j.terminou:
            return {ATLAS: "muito_feliz", HUMANO: "envergonhado", JUNTOS: "muito_feliz",
                    EMPATE: "piscadinha"}.get(j.vencedor, "feliz")
        ev = j.ultimo
        if ev is not None and ev.quem == HUMANO and ev.qualidade == "boa":
            return "surpreso"
        if ev is not None and ev.quem == HUMANO and ev.qualidade == "ruim":
            return "piscadinha"
        if ev is not None and ev.quem == ATLAS and ev.qualidade == "boa":
            return "muito_feliz"
        if not (j.corrida or j.tempo_real) and j.vez == HUMANO:
            return "ouvindo"
        return "feliz"

    def _botao(self, p, chave, ret, rotulo, c, cheio=False, glifo=None):
        h = pt.suave(self.hv[chave])
        ap = self.aperto.get(chave, 0.0)
        if glifo:
            r = QRectF(ret).translated(0, -2 * h)
            pt.caixa(p, r, pt.misturar(pt.cor("card"), pt.cor("card2"), 0.5 + 0.5 * h), r.height() / 2,
                     borda=pt.cor("linha" if not h else c, 255 if not h else int(90 + 100 * h)), largura_borda=1.4)
            pt.glifo(p, glifo, QPointF(r.left() + 30 - 3 * h, r.center().y()), 18,
                     pt.misturar("texto2", c, h))
            pt.texto(p, r.adjusted(48, 0, -12, 0), rotulo, 19, "texto", Qt.AlignLeft | Qt.AlignVCenter, 650)
            return
        pt.botao(p, ret, rotulo, c, px=20, hover=h, cheio=cheio, aperto=ap)

    def _desenhar_jogo(self, p: QPainter):
        j, c = self.c.jogo, self.c
        e = catalogo.POR_ID.get(j.id)
        cat = e.categoria if e else "tabuleiro"
        ac = acento(cat)
        pt.fundo(p, QRectF(0, 0, pt.LARGURA, pt.ALTURA), acento=ac)
        # ---- topo
        self._botao(p, "voltar", VOLTAR, "Jogos", "texto", glifo="voltar")
        cx = RET_JOGO.center().x()
        pt.texto(p, QRectF(cx - 300, 16, 600, 20), dict(catalogo.CATEGORIAS).get(cat, "").upper(),
                 12, pt.cor(ac, 220), peso=800, quebra=False)
        pt.texto(p, QRectF(cx - 400, 34, 800, 58), j.titulo, 40, "texto", display=True, quebra=False)
        v = c.placar.get(j.id, {})
        pil = QRectF(1194, 30, 342, 56)
        pt.superficie(p, pil, "card", 28, elevacao=0.2)
        if j.cooperativo:
            pt.texto(p, pil, f"Juntos {v.get('juntos', 0)}   ·   não deu {v.get('empate', 0)}", 19, "lilas", peso=700)
        else:
            meio = pil.center().x()
            p.save()
            p.setPen(QPen(pt.cor("linha"), 1.5))
            p.drawLine(QPointF(meio, pil.top() + 14), QPointF(meio, pil.bottom() - 14))
            p.restore()
            for lado, nome, n, cc in ((0, "Você", v.get("humano", 0), "humano"), (1, "Atlas", v.get("atlas", 0), "atlas")):
                x0 = pil.left() if lado == 0 else meio
                area = QRectF(x0 + 18, pil.top(), pil.width() / 2 - 36, pil.height())
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(pt.cor(cc))
                p.drawEllipse(QPointF(area.left() + 6, area.center().y()), 5, 5)
                p.restore()
                pt.texto(p, area.adjusted(18, 0, 0, 0), nome, 18, "texto2", Qt.AlignLeft | Qt.AlignVCenter, 600)
                pt.texto(p, area, str(n), 30, cc, Qt.AlignRight | Qt.AlignVCenter, display=True)
        # ---- o jogo
        anim = self.anim()
        if self._hover_jogo_t0 is not None:
            j.brilho_hover = pt.sair((time.monotonic() - self._hover_jogo_t0) / 0.25)
        else:
            j.brilho_hover = 1.0
        p.save()
        try:
            j.desenhar(p, QRectF(RET_JOGO), anim)
        except Exception:
            import logging
            logging.getLogger("atlas.festa").exception("desenho do %s", j.id)
        p.restore()
        # a gotinha que pousa no lance do Atlas (se o jogo não desenha a própria)
        ev = j.ultimo
        if anim is not None and ev is not None and ev.quem == ATLAS and ev.alvos \
                and not getattr(j, "gotinha_propria", False) and not getattr(j, "sem_gotinha", False):
            try:
                ponto = j.centro_alvo(ev.alvos[0], QRectF(RET_JOGO))
            except Exception:
                ponto = None
            if ponto is not None and not _desenha_gotinha(j):
                pt.mini_gotinha(p, ponto, anim)
        t = self._t_fim()
        if j.terminou and t is not None and t >= 0:
            pt.banner_fim(p, RET_JOGO, j.vencedor, t / 0.6,
                          saida=(t - (DURACAO_FIM - 0.55)) / 0.55)
            if self._confete:
                pt.confete(p, self._confete, t)
        # ---- painel do Atlas
        self._painel(p, j, c, ac)

    def _painel(self, p, j, c, ac):
        pt.superficie(p, PAINEL, "card", 30, elevacao=0.35)
        # brilho de quem joga atrás da gotinha
        vez = None if (j.terminou or j.corrida or j.tempo_real) else j.vez
        from PySide6.QtGui import QRadialGradient
        centro = QPointF(PAINEL.center().x(), 214)
        g = QRadialGradient(centro, 150)
        cg = "atlas" if vez == ATLAS else "humano" if vez == HUMANO else ac
        g.setColorAt(0, pt.cor(cg, 46))
        g.setColorAt(1, pt.cor(cg, 0))
        p.save()
        p.setClipRect(PAINEL.adjusted(2, 2, -2, -2))
        p.fillRect(QRectF(PAINEL.left(), 64, PAINEL.width(), 300), g)
        p.restore()
        olhar = (-0.65, 0.2) if not c.pensando else (0.0, 0.0)
        pt.gotinha(p, centro, 148, "feliz", olhar=olhar if not c.pensando else (0, 0), q=self._quadro_rosto(olhar))
        # balão com rabinho apontando para a gotinha
        balao = QRectF(PAINEL.left() + 22, 318, PAINEL.width() - 44, 118)
        from PySide6.QtGui import QPainterPath
        path = QPainterPath()
        path.addRoundedRect(balao, 22, 22)
        rabo = QPainterPath(QPointF(balao.center().x() - 14, balao.top() + 1))
        rabo.lineTo(balao.center().x(), balao.top() - 14)
        rabo.lineTo(balao.center().x() + 14, balao.top() + 1)
        rabo.closeSubpath()
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(pt.cor("card2"))
        p.drawPath(path.united(rabo))
        p.restore()
        fala = c.comentario or j.status()
        if c.pensando:
            fala = "Hmm, deixa eu pensar…"
        pt.texto(p, balao.adjusted(18, 10, -18, -10), fala, 21 if len(fala) < 60 else 18, "texto", peso=600)
        # status em pílula (se o balão já diz o mesmo, a pílula não repete)
        st = j.status()
        if fala.strip() == st.strip():
            st = ""
        cst = {HUMANO: "humano", ATLAS: "atlas", EMPATE: "amarelo", JUNTOS: "lilas"}.get(j.vencedor) or \
            ("humano" if vez == HUMANO else "atlas" if vez == ATLAS else "amarelo")
        if st:
            larg = min(PAINEL.width() - 60, pt.largura_texto(st, 19, 750) + 56)
            pil = QRectF(0, 0, larg, 38)
            pil.moveCenter(QPointF(PAINEL.center().x(), 474))
            pt.caixa(p, pil, pt.cor(cst, 34), 19, borda=pt.cor(cst, 90), largura_borda=1.2)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(pt.cor(cst))
            p.drawEllipse(QPointF(pil.left() + 20, pil.center().y()), 5, 5)
            p.restore()
            pt.texto(p, pil.adjusted(30, 0, -10, 0), st, 19, pt.misturar(cst, "branco", 0.35), peso=750,
                     quebra=False)
        pl = para_tela(j.placar_jogo())
        if pl:
            y = 500 if st else 456
            pt.texto(p, QRectF(PAINEL.left() + 24, y, PAINEL.width() - 48, 54), pl[:1].upper() + pl[1:], 16,
                     "texto2", peso=550)
        if j.voz:
            voz = j.voz.strip()
            dica = "Esse é no mouse." if voz.lower().startswith("nada") else "Pode falar " + voz
            pt.glifo(p, "mic", QPointF(PAINEL.left() + 34, 574), 16, "apagado")
            pt.texto(p, QRectF(PAINEL.left() + 50, 554, PAINEL.width() - 74, 44), dica, 13, "apagado",
                     Qt.AlignLeft | Qt.AlignVCenter, 500)
        # nível
        trilho = QRectF(1190, 604, 354, 56)
        pt.caixa(p, trilho, "fundo2", 28)
        for n, r in _rets_niveis():
            segmento_nivel(p, r, n, n == j.nivel, pt.suave(self.hv["nivel:" + n]), px=16)
        self._botao(p, "revanche", REVANCHE, "Revanche" if j.terminou else "Recomeçar", "humano", cheio=j.terminou)
        self._botao(p, "outro", OUTRO, "Outro jogo", "lilas")

    def _quadro_rosto(self, olhar):
        q = self.rosto.quadro()
        if self.rosto.nome not in ("pensando",) and olhar != (0.0, 0.0):
            q["olhar_x"], q["olhar_y"] = olhar
        return q

    # ------------------------------------------------------------ eventos
    def _sob_jogo(self, v: QPointF):
        if VOLTAR.contains(v):
            return "voltar"
        if REVANCHE.contains(v):
            return "revanche"
        if OUTRO.contains(v):
            return "outro"
        for n, r in _rets_niveis():
            if r.contains(v):
                return "nivel:" + n
        return None

    def mousePressEvent(self, ev):
        if ev.button() == Qt.RightButton and self.c.tela == "jogo" and self.c.jogo is not None:
            v = self._virtual(ev.position())
            if RET_JOGO.contains(v):           # naval: gira o navio da vez
                self.c.clicar_direito(v.x(), v.y(), QRectF(RET_JOGO))
                self.mudou()
            return
        if ev.button() != Qt.LeftButton:
            return
        v = self._virtual(ev.position())
        x, y = v.x(), v.y()
        if self.c.tela == "jogo" and self.c.jogo is not None:
            alvo = self._sob_jogo(v)
            if alvo:
                self.aperto[alvo] = 1.0
            if VOLTAR.contains(v) or OUTRO.contains(v):
                self.c.voltar_hub()
            elif REVANCHE.contains(v):
                self.c.revanche()
            elif any(r.contains(v) for _n, r in _rets_niveis()):
                n = next(n for n, r in _rets_niveis() if r.contains(v))
                self.c.mudar_nivel(n)
            elif RET_JOGO.contains(v):
                self.c.clicar(x, y, QRectF(RET_JOGO))
            self.mudou()
            return
        acao = self.hub.clique(x, y)
        if acao is None:
            return
        if acao[0] == "sair":
            import threading
            threading.Thread(target=self.c.sair, kwargs={"motivo": "botão"}, daemon=True).start()
        elif acao[0] == "categoria":
            self.hub.mudar_categoria(acao[1])
        elif acao[0] == "nivel":
            self.c.nivel = acao[1]
        elif acao[0] == "jogo":
            import threading
            self.hub.apertar(acao[1])
            threading.Thread(target=self.c.escolher, args=(acao[1],), kwargs={"falar": True},
                             daemon=True).start()
        self._talvez_ligar()
        self.update()

    def mouseMoveEvent(self, ev):
        v = self._virtual(ev.position())
        if self.c.tela == "jogo" and self.c.jogo is not None:
            j = self.c.jogo
            if j.tempo_real:
                self.c.mover(v.x(), v.y(), QRectF(RET_JOGO))
            sobre = self._sob_jogo(v)
            if sobre != self._sobre:
                self._sobre = sobre
                self.hv.so(sobre)
                self.setCursor(Qt.PointingHandCursor if sobre else Qt.ArrowCursor)
            mudou = False
            with self.c.trava:
                j.mouse = v
                try:
                    chave = j.chave_hover(v.x(), v.y(), QRectF(RET_JOGO))
                except Exception:
                    chave = None
            if chave != self._chave_jogo:
                self._chave_jogo = chave
                self._hover_jogo_t0 = time.monotonic() if chave is not None else None
                mudou = True
            if mudou or self.hv.mexendo():
                self._talvez_ligar()
                self.update()
            return
        if self.hub.mover(v.x(), v.y()):
            s = self.hub.sobre
            self.setCursor(Qt.PointingHandCursor if s else Qt.ArrowCursor)
            self._talvez_ligar()
            self.update()

    def leaveEvent(self, ev):
        self.hub.mover(-100, -100)
        self.hub.mouse = None
        self._sobre = None
        self.hv.so(None)
        if self.c.jogo is not None:
            self.c.jogo.mouse = None
        self._chave_jogo = None
        self._talvez_ligar()
        self.update()
        super().leaveEvent(ev)

    def wheelEvent(self, ev):
        if self.c.tela != "jogo" and self.hub.rolar(-ev.angleDelta().y() * 0.9):
            self._talvez_ligar()
            self.update()

    def keyPressEvent(self, ev):
        if ev.isAutoRepeat():
            return
        nome = _nome_tecla(ev.key())
        if nome == "Escape" and self.c.tela == "jogo":
            self.c.voltar_hub()
        elif nome:
            self.c.tecla(nome, True)
        self.mudou()

    def keyReleaseEvent(self, ev):
        if ev.isAutoRepeat():
            return
        nome = _nome_tecla(ev.key())
        if nome:
            self.c.tecla(nome, False)

    # ------------------------------------------------------------ para os prints e testes
    def simular_hover(self, indice: int = 0):
        """Põe o mouse (virtual) sobre o card `indice` do hub e assenta as animações."""
        e, r = self.hub._rets_cards()[indice]
        self.hub.mover(r.center().x(), r.center().y())
        for _ in range(120):
            self.hub.passo(1 / 60)

    def simular_hover_jogo(self, x: float = None, y: float = None):
        j = self.c.jogo
        if j is None:
            return
        if x is None:
            alvo = getattr(j, "ponto_demo", None)
            pto = alvo(QRectF(RET_JOGO)) if alvo else None
            if pto is None:
                return
            x, y = pto.x(), pto.y()
        j.mouse = QPointF(x, y)
        self._chave_jogo = j.chave_hover(x, y, QRectF(RET_JOGO))
        self._hover_jogo_t0 = None


_GOTINHA_PROPRIA: dict = {}


def _desenha_gotinha(j) -> bool:
    """Jogos que já pintam a mini-gotinha no próprio desenhar() (não pinta duas vezes)."""
    cls = type(j)
    if cls not in _GOTINHA_PROPRIA:
        import inspect
        try:
            _GOTINHA_PROPRIA[cls] = "mini_gotinha" in inspect.getsource(cls)
        except (OSError, TypeError):
            _GOTINHA_PROPRIA[cls] = False
    return _GOTINHA_PROPRIA[cls]


def para_tela(s: str) -> str:
    """O placar do jogo é escrito para o Haiku ("usuário 2, você 1"); na tela quem fala é o
    painel do Atlas, então vira "você 2, Atlas 1"."""
    import re
    s = re.sub(r"\b[Vv]ocê\b", "Atlas", s or "")
    return re.sub(r"\b[Uu]suário\b", "você", s)


def _nome_tecla(k) -> str:
    try:
        return Qt.Key(k).name.replace("Key_", "")
    except Exception:
        return ""
