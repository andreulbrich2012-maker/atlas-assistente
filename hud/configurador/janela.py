"""O configurador do primeiro uso: janela 16:9, fundo liso e telas que deslizam.

  inicio        Vamos começar (só o bonequinho e um botão)
  inicio        também pede o aceite dos Termos de Uso (a IA pode errar; plugins de terceiros)
  cerebro       como o Atlas vai pensar: minhas chaves | plano (no meio) | assinatura
  plano         entrar ou criar a conta do plano (Termos de Uso + maior de idade ou responsável)
  chaves        escolhe a IA (Claude, GPT, Gemini, Groq) e cola a chave; "Testar e continuar"
                testa, salva e segue sozinho
  assinatura    escolhe Claude (Claude Code) ou ChatGPT (Codex CLI) e confere sozinho ao abrir
  ouvido        como ele ouve: Groq (grátis) | OpenAI (paga) | no seu PC (grátis, local)
  voce          nome e idade (obrigatórios), cidade (opcional)
  gostos        perguntas opcionais (estuda? onde? trabalha? do que gosta?), dá para pular
  voz           de onde vem a voz (Edge grátis | Piper no PC | OpenAI paga); clicar escolhe e toca
  configurando  a tela que vai fazendo cada coisa (perfil, memória, conferência, liga o Atlas)
  pronto        tudo pronto

Os botões e cartões é que são fluidos: afundam ao apertar e enchem como líquido a partir
do ponto do clique (pecas.py). Quem escolhe "minhas chaves" nunca mais vê oferta de plano. Os Ajustes abrem só a
parte que for trocar: so="cerebro" (cerebro → chaves/assinatura), so="ouvido" ou so="voz".
Cada tela diz quem paga o quê.

Nenhuma chave é mostrada de volta: os campos são de senha e esvaziam depois de testar.
Os testes (rede, Claude Code) rodam numa thread; a tela nunca trava.
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QObject, QPoint, QPropertyAnimation, QRect, QSize, Qt,
                            QTimer, QUrl, Signal)
from PySide6.QtGui import QDesktopServices, QPainter
from PySide6.QtWidgets import (QApplication, QButtonGroup, QGridLayout, QHBoxLayout, QLineEdit,
                               QVBoxLayout, QWidget)

from config import primeiro_uso as pu
from hud.configurador import pecas as P

LARGURA, ALTURA = 1280, 720
TOPO = 64
LINK_ANTHROPIC = "https://console.anthropic.com/settings/keys"
LINK_GROQ = "https://console.groq.com/keys"
LINK_CLAUDE_CODE = "https://claude.com/claude-code"
LINK_CODEX = "https://learn.chatgpt.com/codex/cli"
LINK_OPENAI = "https://platform.openai.com/api-keys"
LINK_TERMOS = "https://cartovane.com.br/atlas/termos.html"
LINK_PLANOS = "https://cartovane.com.br/atlas/#planos"
EXEMPLO_VOZ = "Oi! Eu sou o Atlas. É assim que eu vou falar com você."

GOSTOS = ("Jogos", "Música", "Filmes e séries", "Esportes", "Programação", "Desenho",
          "Leitura", "Cozinhar", "Notícias", "Animes")
QUER = ("Estudar", "Organizar a agenda", "Controlar o PC", "Conversar", "Trabalhar",
        "Me divertir")

PASSO = {"cerebro": 0, "chaves": 1, "assinatura": 1, "plano": 1, "ouvido": 2, "voce": 3, "gostos": 4,
         "voz": 5, "aparece": 5, "plugins": 6, "configurando": 7, "pronto": 7}
IAS = ("anthropic", "openai", "gemini", "groq")
NOME_CURTO = {"anthropic": "Claude", "openai": "GPT", "gemini": "Gemini", "groq": "Groq"}

# ===================================================================== threads
class _Aviso(QObject):
    """Leva o resultado de uma thread de volta para a tela."""
    pronto = Signal(object)


def em_segundo_plano(funcao, depois):
    aviso = _Aviso()
    aviso.pronto.connect(depois)
    aviso._fica = aviso                       # não deixa o Python apagar antes do sinal

    def rodar():
        try:
            r = funcao()
        except Exception as e:                # noqa: BLE001
            r = (False, f"Deu um erro inesperado ({type(e).__name__}).")
        aviso.pronto.emit(r)
    threading.Thread(target=rodar, daemon=True).start()
    return aviso


# A frase de exemplo de cada voz fica gravada aqui (feita uma vez, em segundo plano, quando o
# configurador abre): clicou, tocou, sem esperar a internet.
CACHE_VOZ = Path.home() / ".atlas" / "cache" / "vozes"


def _exemplo_pronto(voz: str, provedor: str = "edge") -> Path | None:
    import hashlib
    marca = hashlib.sha1(EXEMPLO_VOZ.encode()).hexdigest()[:8]
    for ext in (".mp3", ".wav"):
        arq = CACHE_VOZ / f"{provedor}-{voz}-{marca}{ext}"
        if arq.exists() and arq.stat().st_size > 1000:
            return arq
    return None


def _gerar_exemplo(voz: str, provedor: str = "edge") -> Path:
    import hashlib
    pronto = _exemplo_pronto(voz, provedor)
    if pronto:
        return pronto
    from voz import provedores
    dados, ext = provedores.amostra(provedor, voz, EXEMPLO_VOZ)
    CACHE_VOZ.mkdir(parents=True, exist_ok=True)
    marca = hashlib.sha1(EXEMPLO_VOZ.encode()).hexdigest()[:8]
    arq = CACHE_VOZ / f"{provedor}-{voz}-{marca}{ext}"
    tmp = arq.with_suffix(ext + ".parcial")
    tmp.write_bytes(dados)
    tmp.replace(arq)                          # nunca fica um arquivo pela metade
    return arq


def preparar_exemplos_voz(vozes=None):
    """Grava antes as frases das vozes grátis (Edge e Piper). A da OpenAI é paga: só no clique."""
    def rodar():
        lista = [("edge", v) for v in (vozes or pu.VOZES)]
        if pu.piper_pronta():
            lista.append(("piper", "faber"))
        for prov, v in lista:
            try:
                _gerar_exemplo(v, prov)
            except Exception:                 # noqa: BLE001 — sem internet: grava no clique
                pass
    threading.Thread(target=rodar, daemon=True, name="exemplos-voz").start()


def _tocar_voz(voz: str, provedor: str = "edge"):
    arq = _gerar_exemplo(voz, provedor)
    subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(arq)], timeout=30)
    return True, ""


def _ligar_atlas():
    """Liga (ou reinicia, para valer o que mudou) o serviço do Atlas."""
    from hud.ajustes import servico
    subprocess.Popen(["systemctl", "--user", "restart", servico.UNIDADE],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ===================================================================== o bonequinho sem fundo
def _rosto(tamanho: QSize):
    from hud.ilha.rosto import Rosto, desenhar

    class RostoLivre(Rosto):
        def __init__(self):
            super().__init__()
            self.setAttribute(Qt.WA_OpaquePaintEvent, False)

        def paintEvent(self, _ev):
            p = QPainter(self)
            desenhar(p, self.rect().toRectF(), self.modelo.quadro(), fundo=False)
            p.end()
    r = RostoLivre()
    r.setFixedSize(tamanho)
    r.definir("feliz", imediato=True)
    return r


class Pagina(QWidget):
    def __init__(self, nome, parent):
        super().__init__(parent)
        self.nome = nome
        self.pecas: list[QWidget] = []
        self.principal = None                 # o botão do Enter
        self.hide()


# ===================================================================== a janela
class Configurador(QWidget):
    PAGINAS = ("inicio", "cerebro", "chaves", "assinatura", "plano", "ouvido", "voce", "gostos", "voz",
               "aparece", "plugins", "configurando", "pronto")

    def __init__(self, so_cerebro: bool = False, ao_terminar=None, testes=None, ligar=None,
                 tocar=None, animar: bool = True, so: str | None = None):
        super().__init__()
        self.setWindowTitle("Configurar o Atlas")
        self.setStyleSheet(P.ESTILO)
        self.setMinimumSize(960, 540)
        self.so = so or ("cerebro" if so_cerebro else None)    # só trocar uma parte (Ajustes)
        self.so_cerebro = self.so == "cerebro"
        self.ao_terminar = ao_terminar
        self.testes = {"anthropic": pu.testar_anthropic, "groq": pu.testar_groq,
                       "openai": pu.testar_openai, "gemini": pu.testar_gemini,
                       "assinatura": pu.testar_assinatura, "chatgpt": pu.testar_chatgpt}
        self.testes.update(testes or {})
        self.ia = pu.provedor_cerebro() if pu.cerebro() == "chaves" else "anthropic"
        self.qual_assinatura = pu.assinatura()
        self.ouvido_escolhido = pu.ouvido()
        self.voz_prov = pu.voz_provedor()
        self.voz_oa = pu.voz_openai()
        self.ligar = ligar or _ligar_atlas
        self.tocar = tocar or _tocar_voz
        if tocar is None:                     # as frases de exemplo já ficam prontas
            preparar_exemplos_voz()
        self.animar = animar
        self.modo = pu.cerebro()
        self.assinatura_ok = False
        self._testando_assin = False
        self.voz = pu.voz_atual()
        self.respostas: dict = {"gostos": [], "quer": []}
        self.pacote: list = []              # plugins recomendados que a pessoa deixou marcados
        self._avisos = []
        self._anims = []
        self._historico: list[str] = []
        self._atual: Pagina | None = None

        self.fundo = P.Fundo(self)
        self.voltar = P.Botao("←  Voltar", "texto", self._voltar, self.fundo)
        self.trilha = P.Trilha(8, self.fundo)

        self.paginas: dict[str, Pagina] = {}
        for nome in self.PAGINAS:
            pg = Pagina(nome, self.fundo)
            getattr(self, f"_pagina_{nome}")(pg)
            self.paginas[nome] = pg

        self._tamanho_inicial()
        self.ir(self.so or "inicio", animar=False)

    def _tamanho_inicial(self):
        tela = QApplication.primaryScreen()
        w, h = LARGURA, ALTURA
        if tela:
            livre = tela.availableGeometry()
            fator = min(1.0, livre.width() * 0.86 / w, livre.height() * 0.86 / h)
            w, h = int(w * fator), int(h * fator)
            self.resize(w, h)
            self.move(livre.center() - QPoint(w // 2, h // 2))
        else:
            self.resize(w, h)

    # ---------------------------------------------------------------- navegação
    def resizeEvent(self, ev):
        self.fundo.setGeometry(self.rect())
        self.voltar.setGeometry(18, 14, 130, 44)
        self.trilha.move((self.width() - self.trilha.width()) // 2, 26)
        for pg in self.paginas.values():
            if pg is not self._atual or not self._movendo(pg):
                pg.setGeometry(self._area())
        super().resizeEvent(ev)

    def _area(self) -> QRect:
        return QRect(0, TOPO, self.width(), self.height() - TOPO)

    def _movendo(self, pg) -> bool:
        return any(a.targetObject() is pg and a.state() == QPropertyAnimation.Running
                   for a in self._anims if isinstance(a, QPropertyAnimation))

    def pagina_atual(self) -> str:
        return self._atual.nome if self._atual else ""

    def ir(self, nome: str, animar: bool | None = None, voltando: bool = False):
        animar = self.animar if animar is None else animar
        nova = self.paginas[nome]
        velha = self._atual
        if nova is velha:
            return
        atualizar = getattr(self, f"_entrar_{nome}", None)
        if atualizar:
            atualizar()
        if velha and not voltando:
            self._historico.append(velha.nome)
        ordem = self.PAGINAS.index
        direcao = -1 if (velha and ordem(nome) < ordem(velha.nome)) else 1
        self._atual = nova

        # topo: voltar e trilha
        sem_voltar = nome in ("inicio", "configurando", "pronto") or (self.so == nome)
        self.voltar.setVisible(not sem_voltar)
        self.trilha.setVisible(nome in PASSO and not self.so)
        if nome in PASSO:
            self.trilha.ir(PASSO[nome], animar)

        area = self._area()
        nova.setGeometry(area)
        nova.show()
        nova.raise_()
        self.voltar.raise_()
        self.trilha.raise_()
        if not animar:
            if velha:
                velha.hide()
            self._focar(nova)
            return
        if velha:
            P.aparecer(velha.pecas, sumir=True)
            a = self._mover(velha, area.topLeft(), area.topLeft() - QPoint(70 * direcao, 0), 300,
                            QEasingCurve.InCubic)
            a.finished.connect(lambda v=velha: v.hide() if v is not self._atual else None)
        self._mover(nova, area.topLeft() + QPoint(90 * direcao, 0), area.topLeft(), 620,
                    QEasingCurve.OutCubic)
        P.aparecer(nova.pecas)
        QTimer.singleShot(200, lambda: self._focar(nova))

    def _mover(self, w, de, para, ms, curva):
        a = QPropertyAnimation(w, b"pos", self)
        a.setDuration(ms)
        a.setStartValue(de)
        a.setEndValue(para)
        a.setEasingCurve(curva)
        a.start()
        self._anims = [x for x in self._anims if x.state() == QPropertyAnimation.Running] + [a]
        return a

    def _focar(self, pg):
        primeiro = pg.findChild(QLineEdit)
        if primeiro and primeiro.isVisible() and not primeiro.text():
            primeiro.setFocus()
        elif pg.principal:
            pg.principal.setFocus()

    def _voltar(self):
        if self._historico:
            self.ir(self._historico.pop(), voltando=True)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._enter()
            return
        if ev.key() == Qt.Key_Escape and self.voltar.isVisible():
            self._voltar()
            return
        super().keyPressEvent(ev)

    def _enter(self):
        b = self._atual.principal if self._atual else None
        if b and b.isEnabled() and b.isVisible():
            b.click()

    # ---------------------------------------------------------------- montagem comum
    def _coluna(self, pg: Pagina, titulo: str, sub: str = "", centro=False) -> QVBoxLayout:
        v = QVBoxLayout(pg)
        v.setContentsMargins(84, 18, 84, 36)
        v.setSpacing(10)
        t = P.rotulo(titulo, "grande", quebra=True, centro=centro)
        v.addWidget(t)
        pg.pecas.append(t)
        if sub:
            s = P.rotulo(sub, "sub", quebra=True, centro=centro)
            v.addWidget(s)
            pg.pecas.append(s)
        v.addSpacing(18)
        return v

    def _rodape(self, pg: Pagina, v: QVBoxLayout, texto: str, ao_clicar, extra=None):
        h = QHBoxLayout()
        h.setSpacing(14)
        if extra:
            h.addWidget(extra)
        h.addStretch(1)
        b = P.Botao(texto, "principal", ao_clicar)
        h.addWidget(b)
        caixa = QWidget()
        caixa.setLayout(h)
        v.addWidget(caixa)
        pg.pecas.append(caixa)
        pg.principal = b
        return b

    @staticmethod
    def _mostrar(r, ok, texto):
        r.setText(texto)
        P.trocar_estilo(r, "cinza" if ok is None else ("ok" if ok else "erro"))

    # ================================================================ 1. início
    def _pagina_inicio(self, pg):
        v = QVBoxLayout(pg)
        v.setContentsMargins(84, 0, 84, 56)
        v.addStretch(2)
        self.rosto_inicio = _rosto(QSize(230, 200))
        v.addWidget(self.rosto_inicio, 0, Qt.AlignHCenter)
        v.addSpacing(26)
        t = P.rotulo("Vamos começar", "enorme", centro=True)
        s = P.rotulo("Em dois minutinhos o Atlas fica pronto para conversar com você.",
                     "sub", centro=True)
        v.addWidget(t)
        v.addSpacing(6)
        v.addWidget(s)
        v.addSpacing(30)
        b = P.Botao("Começar", "principal", self._comecar)
        b.setMinimumWidth(200)
        v.addWidget(b, 0, Qt.AlignHCenter)
        v.addSpacing(22)
        # termos de uso: todo mundo aceita (chaves, assinatura ou plano)
        h = QHBoxLayout()
        h.addStretch(1)
        self.chip_termos = P.Chip("Li e aceito os Termos de Uso")
        self.chip_termos.setChecked(pu.termos_aceitos())
        self.chip_termos.toggled.connect(lambda on: self.botao_comecar.setEnabled(on))
        h.addWidget(self.chip_termos)
        h.addWidget(P.link("Ler os termos  ↗", lambda: QDesktopServices.openUrl(QUrl(LINK_TERMOS))))
        h.addStretch(1)
        caixa = QWidget()
        caixa.setLayout(h)
        v.addWidget(caixa)
        resumo = P.rotulo("A IA pode errar: confira o que for importante antes de confirmar. "
                          "Plugins feitos por outras pessoas são responsabilidade de quem fez.",
                          "pequeno", quebra=True, centro=True)
        v.addWidget(resumo)
        v.addStretch(3)
        self.botao_comecar = b
        b.setEnabled(self.chip_termos.isChecked())
        pg.pecas += [self.rosto_inicio, t, s, b, caixa, resumo]
        pg.principal = b

    def _comecar(self):
        if not self.chip_termos.isChecked():
            return
        pu.aceitar_termos()
        self.ir("cerebro")

    # ================================================================ 2. como pensar
    def _pagina_cerebro(self, pg):
        v = self._coluna(pg, "Como o Atlas vai pensar?",
                         "Ele usa uma inteligência artificial para entender e responder. "
                         "Escolha de onde ela vem. Dá para trocar depois.")
        h = QHBoxLayout()
        h.setSpacing(22)
        self.cartoes = {}
        tons = {"chaves": P.AMBAR, "plano": P.QColor(200, 160, 255), "assinatura": P.VERDE}
        icones = {"chaves": "chave", "plano": "plano", "assinatura": "assinatura"}
        detalhe = {
            "chaves": ("Quem paga o custo da IA (a API) é você, direto para a empresa dela. "
                       "Com o Claude Haiku, uns R$ 0,01 por fala.", "destaque"),
            "plano": ("Sem chave, sem configurar nada.", "cinza"),
            "assinatura": ("Não paga nada a mais: usa o limite da sua assinatura. "
                           "Responde um pouco mais devagar.", "cinza"),
        }
        textos = {
            "chaves": "Você cola a chave de uma IA (Claude, GPT, Gemini ou Groq) e o Atlas "
                      "configura o resto sozinho.",
            "plano": "Aqui você não paga nada a mais para usar, só o preço do plano.",
            "assinatura": "Usa o Claude Code (Claude Pro ou Max) ou o Codex (ChatGPT Plus ou "
                          "Pro) da sua conta.",
        }
        for modo in ("chaves", "plano", "assinatura"):
            titulo, texto = pu.TEXTOS[modo][0], textos[modo]
            c = P.Cartao(clicavel=True)
            c.tom = tons[modo]
            g = QVBoxLayout(c)
            g.setContentsMargins(26, 26, 26, 22)
            g.setSpacing(10)
            topo = QHBoxLayout()
            topo.addWidget(P.Icone(icones[modo], tons[modo], 48))
            topo.addStretch(1)
            if modo in pu.EM_BREVE:
                topo.addWidget(P.rotulo("Em breve", "selo"), 0, Qt.AlignTop)
            g.addLayout(topo)
            g.addSpacing(6)
            g.addWidget(P.rotulo(titulo, "titulo", quebra=True))
            g.addWidget(P.rotulo(texto, "cinza", quebra=True))
            g.addWidget(P.rotulo(detalhe[modo][0], detalhe[modo][1], quebra=True))
            g.addStretch(1)
            g.addWidget(P.rotulo("Ainda não disponível" if modo in pu.EM_BREVE
                                 else "Escolher  →", "pequeno" if modo in pu.EM_BREVE
                                 else "rotulo"))
            c.clicado.connect(lambda m=modo: self._escolher(m))
            h.addWidget(c, 1)
            self.cartoes[modo] = c
        caixa = QWidget()
        caixa.setLayout(h)
        caixa.setFixedHeight(340)
        v.addWidget(caixa)
        v.addSpacing(14)
        self.aviso_plano = P.rotulo("", "destaque", centro=True)
        v.addWidget(self.aviso_plano)
        v.addStretch(1)
        pg.pecas += [caixa, self.aviso_plano]

    def _entrar_cerebro(self):
        self.aviso_plano.setText("")
        for m, c in self.cartoes.items():
            c.escolher(m == self.modo and pu.configurado())

    def _escolher(self, modo: str):
        if modo in pu.EM_BREVE:
            self.cartoes[modo].tremer()
            self.aviso_plano.setText("O plano ainda não abriu. Por enquanto, escolha um dos outros.")
            return
        self.modo = modo
        for m, c in self.cartoes.items():
            c.escolher(m == modo)
        proxima = {"chaves": "chaves", "plano": "plano"}.get(modo, "assinatura")
        seguir = lambda: self.ir(proxima)  # noqa: E731
        QTimer.singleShot(420, seguir) if self.animar else seguir()

    # ================================================================ 3a. chaves
    def _lado_explica(self, v_esq: QVBoxLayout, linhas: list) -> list:
        rotulos = []
        for icone, texto in linhas:
            h = QHBoxLayout()
            h.setSpacing(12)
            h.addWidget(P.Icone(icone, P.BRANCO, 28), 0, Qt.AlignTop)
            r = P.rotulo(texto, "cinza", quebra=True)
            h.addWidget(r, 1)
            v_esq.addLayout(h)
            v_esq.addSpacing(6)
            rotulos.append(r)
        return rotulos

    def _bloco_chave(self, g: QVBoxLayout, titulo: str, dica: str, url: str):
        topo = QHBoxLayout()
        r_titulo = P.rotulo(titulo, "rotulo")
        topo.addWidget(r_titulo, 1)
        lk = P.link("Como conseguir  ↗", lambda: QDesktopServices.openUrl(QUrl(lk.url)))
        lk.url = url
        topo.addWidget(lk)
        g.addLayout(topo)
        c = P.campo(dica, senha=True)
        c.returnPressed.connect(self._enter)
        g.addWidget(c)
        estado = P.rotulo("", "pequeno")
        g.addWidget(estado)
        g.addSpacing(6)
        c.titulo, c.link = r_titulo, lk
        return c, estado

    def _duas_colunas(self, pg, titulo, sub, linhas):
        v = QVBoxLayout(pg)
        v.setContentsMargins(84, 18, 84, 36)
        h = QHBoxLayout()
        h.setSpacing(56)
        esq = QWidget()
        ve = QVBoxLayout(esq)
        ve.setContentsMargins(0, 0, 0, 0)
        ve.setSpacing(10)
        ve.addWidget(P.rotulo(titulo, "grande", quebra=True))
        sub_r = P.rotulo(sub, "sub", quebra=True)
        ve.addWidget(sub_r)
        ve.addSpacing(22)
        rotulos = self._lado_explica(ve, linhas)
        ve.addStretch(1)
        cartao = P.Cartao()
        g = QVBoxLayout(cartao)
        g.setContentsMargins(30, 26, 30, 22)
        g.setSpacing(8)
        dir_ = QVBoxLayout()
        dir_.addWidget(cartao)
        dir_.addStretch(1)
        h.addWidget(esq, 5)
        h.addLayout(dir_, 6)
        v.addLayout(h, 1)
        pg.pecas += [esq, cartao]
        self._ultimos_rotulos = [sub_r] + rotulos
        return v, g

    def _escolha(self, g, opcoes: list, atual: str, ao_escolher) -> dict:
        """Uma fileira de chips em que só um fica marcado (qual IA, qual assinatura...)."""
        h = QHBoxLayout()
        h.setSpacing(8)
        grupo = QButtonGroup(self)
        grupo.setExclusive(True)
        chips = {}
        for chave, texto in opcoes:
            c = P.Chip(texto)
            grupo.addButton(c)
            h.addWidget(c)
            chips[chave] = c
            c.setChecked(chave == atual)
            c.clicked.connect(lambda _=False, k=chave: ao_escolher(k))
        h.addStretch(1)
        g.addLayout(h)
        g.addSpacing(10)
        return chips

    def _pagina_chaves(self, pg):
        v, g = self._duas_colunas(
            pg, "Sua chave",
            "Escolha a IA e cole a chave. O Atlas testa, guarda e segue sozinho.",
            [("chave", ""),
             ("ok", "A chave fica só neste computador, num arquivo que só você lê. Nunca "
                    "aparece de novo na tela."),
             ("assinatura", "O Atlas em si é grátis. Na dúvida, fique no Claude: é o que o "
                            "Atlas mais testou.")])
        self.explica_paga = self._ultimos_rotulos[1]
        g.addWidget(P.rotulo("Qual IA vai pensar?", "rotulo"))
        self.chips_ia = self._escolha(
            g, [(ia, NOME_CURTO[ia] + ("  (padrão)" if ia == "anthropic" else "")) for ia in IAS],
            self.ia, self.escolher_ia)
        self.campo_anthropic, self.estado_anthropic = self._bloco_chave(
            g, "Chave da Anthropic (a IA que pensa)", "sk-ant-…", LINK_ANTHROPIC)
        self.campo_cerebro, self.estado_cerebro = self.campo_anthropic, self.estado_anthropic
        self.quem_paga_ia = P.rotulo("", "destaque", quebra=True)
        g.addWidget(self.quem_paga_ia)
        self.resultado_chaves = P.rotulo("", "cinza", quebra=True)
        g.addWidget(self.resultado_chaves)
        self.botao_chaves = self._rodape(pg, v, "Testar e continuar", self._acao_chaves)
        self.campo_anthropic.textChanged.connect(lambda _t: self._texto_botao_chaves())

    def escolher_ia(self, ia: str):
        from cerebro import provedores
        self.ia = ia
        for k, c in self.chips_ia.items():
            c.setChecked(k == ia)
        info = provedores.CEREBROS[ia]
        de = ("da " if info.a == "a" else "do ") + info.empresa
        self.campo_cerebro.titulo.setText(f"Chave {de} (a IA que pensa)")
        self.campo_cerebro.setPlaceholderText(info.dica_chave)
        self.campo_cerebro.link.url = info.link_chave
        self.quem_paga_ia.setText(info.quem_paga)
        self.explica_paga.setText(
            f"Você paga o uso da IA direto para {info.a} {info.empresa}, pela sua chave. "
            f"Modelo: {provedores.modelo(ia)}.")
        self._mostrar(self.resultado_chaves, None, "")
        self._entrar_chaves()

    def _entrar_chaves(self):
        from cerebro import provedores
        if self.quem_paga_ia.text() == "":
            self.escolher_ia(self.ia)
            return
        salva = pu.tem_chave(provedores.CEREBROS[self.ia].chave)
        r = self.estado_cerebro
        r.setText("✓  Já tem uma chave salva. Deixe em branco para manter." if salva
                  else "Ainda sem chave.")
        P.trocar_estilo(r, "ok" if salva else "pequeno")
        self._texto_botao_chaves()

    def _texto_botao_chaves(self):
        from cerebro import provedores
        digitou = self.campo_cerebro.text().strip()
        pronto = pu.tem_chave(provedores.CEREBROS[self.ia].chave)
        self.botao_chaves.setText("Continuar" if pronto and not digitou else "Testar e continuar")
        self.botao_chaves.updateGeometry()

    def _acao_chaves(self):
        from cerebro import provedores
        info = provedores.CEREBROS[self.ia]
        valor = self.campo_cerebro.text().strip()
        if not valor:
            if pu.tem_chave(info.chave):
                self._depois_do_cerebro()
            else:
                self._mostrar(self.resultado_chaves, False, "Falta a chave "
                              + ("da " if info.a == "a" else "do ") + info.empresa + ".")
            return
        self.botao_chaves.setEnabled(False)
        self._mostrar(self.resultado_chaves, None, "Testando…")
        teste, nome = self.testes[self.ia], info.chave

        def testar():
            ok, msg = teste(valor)
            if ok:
                pu.salvar_chave(nome, valor)
            return ok, msg

        def depois(r):
            ok, msg = r
            self.botao_chaves.setEnabled(True)
            self.campo_cerebro.clear()
            self._entrar_chaves()
            self._mostrar(self.estado_cerebro, ok, ("✓  " if ok else "") + msg)
            if ok:
                self._mostrar(self.resultado_chaves, True, "Tudo certo!")
                QTimer.singleShot(650 if self.animar else 0, self._depois_do_cerebro)
            else:
                self._mostrar(self.resultado_chaves, False, "")
        self._avisos.append(em_segundo_plano(testar, depois))

    # ================================================================ 3b. assinatura
    def _pagina_assinatura(self, pg):
        v, g = self._duas_colunas(
            pg, "Sua assinatura",
            "",
            [("assinatura", ""),
             ("ok", "Ele mexe no seu PC pelas ferramentas do Atlas, e ainda pergunta "
                    "\"posso?\" antes das coisas perigosas."),
             ("chave", "Nada é cobrado à parte: nenhuma assinatura nova é feita pelo Atlas.")])
        self.sub_assin, self.explica_assin = self._ultimos_rotulos[0], self._ultimos_rotulos[1]
        g.addWidget(P.rotulo("Qual assinatura você tem?", "rotulo"))
        self.chips_assin = self._escolha(
            g, [("claude", "Claude (Pro ou Max)"), ("chatgpt", "ChatGPT (Plus ou Pro)")],
            self.qual_assinatura, self.escolher_assinatura)
        self.itens_assin = {}
        for chave, texto in (("instalado", "Claude Code instalado"),
                             ("conta", "Sua conta respondeu")):
            h = QHBoxLayout()
            h.setSpacing(12)
            ic = P.Icone("espera", P.CINZA, 30)
            h.addWidget(ic)
            r = P.rotulo(texto, "rotulo")
            h.addWidget(r, 1)
            if chave == "instalado":
                lk = P.link("Como instalar  ↗", lambda: QDesktopServices.openUrl(
                    QUrl(LINK_CODEX if self.qual_assinatura == "chatgpt" else LINK_CLAUDE_CODE)))
                h.addWidget(lk)
            g.addLayout(h)
            self.itens_assin[chave] = (ic, r)
        self.resultado_assin = P.rotulo("", "cinza", quebra=True)
        g.addWidget(self.resultado_assin)
        g.addSpacing(14)
        self.botao_assin = self._rodape(pg, v, "Continuar", self._acao_assinatura)
        self._textos_assinatura()

    def _textos_assinatura(self):
        if self.qual_assinatura == "chatgpt":
            self.sub_assin.setText("O Atlas pensa pelo Codex da sua conta do ChatGPT.")
            self.explica_assin.setText("Funciona com ChatGPT Plus ou Pro. Não paga nada a mais: "
                                       "conta dentro do limite da sua assinatura. Responde um "
                                       "pouco mais devagar que o Claude.")
            self.itens_assin["instalado"][1].setText("Codex CLI instalado")
        else:
            self.sub_assin.setText("O Atlas pensa pelo Claude Code da sua conta, no modelo Haiku.")
            self.explica_assin.setText("Funciona com Claude Pro ou Max. Não paga nada a mais: "
                                       "conta dentro do limite da sua assinatura.")
            self.itens_assin["instalado"][1].setText("Claude Code instalado")

    def escolher_assinatura(self, qual: str):
        if qual == self.qual_assinatura:
            return
        self.qual_assinatura = qual
        for k, c in self.chips_assin.items():
            c.setChecked(k == qual)
        self.assinatura_ok = False
        self._textos_assinatura()
        self._entrar_assinatura()

    def _instalado(self) -> bool:
        return pu.codex_instalado() if self.qual_assinatura == "chatgpt" else pu.claude_instalado()

    def _marcar(self, chave, estado):
        ic, _r = self.itens_assin[chave]
        ic.tipo = {True: "ok", False: "x", None: "espera"}[estado]
        ic.cor = {True: P.VERDE, False: P.VERMELHO, None: P.CINZA}[estado]
        ic.update()

    def _entrar_assinatura(self):
        self._marcar("instalado", self._instalado())
        self._marcar("conta", True if self.assinatura_ok else None)
        if not self.assinatura_ok and not self._testando_assin:
            self._testar_assinatura()                     # confere sozinho ao abrir

    def _testar_assinatura(self, seguir=False):
        self._testando_assin = True
        qual = self.qual_assinatura
        self._mostrar(self.resultado_assin, None, "Conferindo sua assinatura… (até 1 minuto)")

        def depois(r):
            ok, msg = r
            self._testando_assin = False
            if qual != self.qual_assinatura:              # trocou no meio: confere a nova
                self._entrar_assinatura()
                return
            self.assinatura_ok = ok
            self._marcar("conta", ok)
            self._marcar("instalado", self._instalado())
            self._mostrar(self.resultado_assin, ok, msg)
            if seguir and ok:
                self._acao_assinatura()
        teste = self.testes["chatgpt" if qual == "chatgpt" else "assinatura"]
        self._avisos.append(em_segundo_plano(teste, depois))

    def _acao_assinatura(self):
        if not self.assinatura_ok:
            if not self._testando_assin:
                self._testar_assinatura(seguir=True)
            return
        QTimer.singleShot(400 if self.animar else 0, self._depois_do_cerebro)

    # ================================================================ 3c. plano do Atlas
    def _pagina_plano(self, pg):
        v, g = self._duas_colunas(
            pg, "Sua conta do plano",
            "O Atlas pensa e ouve pelo servidor do Atlas. Você não cola chave nenhuma.",
            [("plano", "Você paga só o plano. Na tela aparece só quanto do mês você já usou."),
             ("ok", "A conta é de quem paga: maior de 18 anos ou com o responsável de acordo."),
             ("chave", "A senha não fica neste computador: só um código de acesso, que você "
                       "apaga saindo da conta nos Ajustes.")])
        self.chips_conta = self._escolha(g, [("entrar", "Já tenho conta"),
                                             ("criar", "Criar conta")],
                                         "entrar", self.escolher_conta)
        self.conta_modo = "entrar"
        self.rotulo_nome_plano = P.rotulo("Nome de quem paga", "rotulo")
        self.nome_plano = P.campo("Nome completo")
        g.addWidget(self.rotulo_nome_plano)
        g.addWidget(self.nome_plano)
        g.addWidget(P.rotulo("Email", "rotulo"))
        self.email_plano = P.campo("voce@exemplo.com")
        g.addWidget(self.email_plano)
        g.addWidget(P.rotulo("Senha", "rotulo"))
        self.senha_plano = P.campo("Pelo menos 8 letras ou números", senha=True)
        g.addWidget(self.senha_plano)
        g.addSpacing(6)
        self.chip_termos_plano = P.Chip("Aceito os Termos de Uso do plano")
        self.chip_maior = P.Chip("Tenho 18 anos ou meu responsável concorda")
        for chip in (self.chip_termos_plano, self.chip_maior):
            h = QHBoxLayout()
            h.addWidget(chip)
            h.addStretch(1)
            g.addLayout(h)
        g.addWidget(P.link("Ler os Termos de Uso  ↗",
                           lambda: QDesktopServices.openUrl(QUrl(LINK_TERMOS))))
        self.resultado_plano = P.rotulo("", "cinza", quebra=True)
        g.addWidget(self.resultado_plano)
        self.link_planos = P.link("Ver os planos no site  ↗",
                                  lambda: QDesktopServices.openUrl(QUrl(LINK_PLANOS)))
        self.link_planos.hide()
        g.addWidget(self.link_planos)
        self.botao_plano = self._rodape(pg, v, "Entrar e continuar", self._acao_plano)
        for c in (self.nome_plano, self.email_plano, self.senha_plano):
            c.returnPressed.connect(self._enter)
        self.escolher_conta("entrar")

    def escolher_conta(self, qual: str):
        self.conta_modo = qual
        for k, c in self.chips_conta.items():
            c.setChecked(k == qual)
        criar = qual == "criar"
        for w in (self.rotulo_nome_plano, self.nome_plano, self.chip_termos_plano,
                  self.chip_maior):
            w.setVisible(criar)
        self.botao_plano.setText("Criar conta e continuar" if criar else "Entrar e continuar")
        self.botao_plano.updateGeometry()
        self._mostrar(self.resultado_plano, None, "")

    def _entrar_plano(self):
        from config import plano
        if pu.tem_chave(pu.CHAVE_PLANO) and plano.ler().get("plano"):
            self._mostrar(self.resultado_plano, True, "✓  Você já está na sua conta. "
                          "Deixe em branco para continuar.")

    def _acao_plano(self):
        from config import plano
        email, senha = self.email_plano.text().strip(), self.senha_plano.text()
        if not email and not senha and pu.tem_chave(pu.CHAVE_PLANO):
            self._conferir_plano()                        # já entrou: só confere o plano
            return
        criar = self.conta_modo == "criar"
        if not email or not senha or (criar and not self.nome_plano.text().strip()):
            self._mostrar(self.resultado_plano, False, "Preencha " + (
                "o nome, o email e a senha." if criar else "o email e a senha."))
            return
        if criar and not (self.chip_termos_plano.isChecked() and self.chip_maior.isChecked()):
            self._mostrar(self.resultado_plano, False,
                          "Para criar a conta, marque as duas caixinhas.")
            return
        self.botao_plano.setEnabled(False)
        self._mostrar(self.resultado_plano, None, "Conferindo…")
        nome = self.nome_plano.text().strip()

        def pedir():
            try:
                if criar:
                    return True, plano.criar_conta(email, senha, nome, True, True)
                return True, plano.entrar(email, senha)
            except plano.ErroPlano as e:
                return False, str(e)
        self._avisos.append(em_segundo_plano(pedir, self._depois_de_entrar))

    def _depois_de_entrar(self, r):
        ok, d = r
        self.botao_plano.setEnabled(True)
        self.senha_plano.clear()
        if not ok:
            self._mostrar(self.resultado_plano, False, d)
            return
        self._mostrar_plano(d)

    def _conferir_plano(self):
        from config import plano
        self.botao_plano.setEnabled(False)
        self._mostrar(self.resultado_plano, None, "Conferindo…")

        def pedir():
            try:
                return True, plano.uso()
            except plano.ErroPlano as e:
                return False, str(e)
        self._avisos.append(em_segundo_plano(pedir, self._depois_de_entrar))

    def _mostrar_plano(self, d: dict):
        from config import plano
        if not d.get("plano"):
            self.link_planos.show()
            self.botao_plano.setText("Já assinei, conferir")
            self._mostrar(self.resultado_plano, None,
                          "Pronto, você entrou. Falta assinar um plano no site; depois volte "
                          "aqui e confira.")
            return
        self.link_planos.hide()
        self._mostrar(self.resultado_plano, True,
                      f"✓  Plano {plano.PLANOS.get(d['plano'], d['plano'])} ativo. "
                      f"Uso do mês: {int(d.get('porcento') or 0)}%.")
        QTimer.singleShot(650 if self.animar else 0, self._depois_do_cerebro)

    def _depois_do_cerebro(self):
        if self.pagina_atual() not in ("chaves", "assinatura", "plano"):
            return
        if self.modo == "plano":
            pu.definir_cerebro("plano")
            from config import plano
            plano.aplicar()
        elif self.modo == "chaves":
            pu.definir_cerebro("chaves", provedor=self.ia)
        else:
            pu.definir_cerebro("assinatura", assinatura_=self.qual_assinatura)
        if self.so_cerebro:
            self._fechar()
        elif self.modo == "plano":
            pu.definir_ouvido("groq")          # no plano, ouve pelo servidor do Atlas
            self.ouvido_escolhido = "groq"
            self.ir("voce")
        else:
            self.ir("ouvido")

    # ================================================================ 3c. ouvido
    def _cartoes_escolha(self, v, opcoes, tom, altura, ao_escolher) -> dict:
        """Cartões lado a lado (ícone, título, texto, quem paga) em que se escolhe um."""
        h = QHBoxLayout()
        h.setSpacing(22)
        cartoes = {}
        for chave, icone, titulo, texto, paga, estilo in opcoes:
            c = P.Cartao(clicavel=True)
            c.tom = tom
            g = QVBoxLayout(c)
            g.setContentsMargins(24, 22, 24, 20)
            g.setSpacing(8)
            g.addWidget(P.Icone(icone, tom, 42))
            g.addSpacing(4)
            g.addWidget(P.rotulo(titulo, "titulo", quebra=True))
            g.addWidget(P.rotulo(texto, "cinza", quebra=True))
            g.addStretch(1)
            r = P.rotulo(paga, estilo, quebra=True)
            g.addWidget(r)
            c.paga = r
            c.clicado.connect(lambda k=chave: ao_escolher(k))
            h.addWidget(c, 1)
            cartoes[chave] = c
        caixa = QWidget()
        caixa.setLayout(h)
        caixa.setFixedHeight(altura)
        v.addWidget(caixa)
        return cartoes, caixa

    def _pagina_ouvido(self, pg):
        v = self._coluna(pg, "Como o Atlas vai ouvir você?",
                         "Sua voz vira texto antes de a IA pensar. Dá para trocar depois.")
        local_ok = pu.local_instalado("faster_whisper")
        self.cartoes_ouvido, caixa = self._cartoes_escolha(v, [
            ("groq", "mic", "Groq  ·  padrão", "Rápido e bom em português, pela internet.",
             "Grátis: o plano gratuito do Groq dá e sobra.", "ok"),
            ("openai", "mic", "OpenAI", "Pela internet, com a chave da OpenAI.",
             "Pago: você paga a OpenAI por minuto ouvido.", "destaque"),
            ("local", "pc", "No seu PC", "Sua voz não sai do computador. Mais lento e usa o "
             "processador.", "Grátis." if local_ok else
             "Grátis, mas precisa instalar (baixa uns 200 MB).", "ok" if local_ok else "pequeno"),
        ], P.QColor(120, 190, 255), 236, self.escolher_ouvido)
        pg.pecas.append(caixa)
        v.addSpacing(16)
        bloco = QWidget()
        bloco.setMaximumWidth(620)
        gb = QVBoxLayout(bloco)
        gb.setContentsMargins(0, 0, 0, 0)
        gb.setSpacing(6)
        self.campo_ouvido, self.estado_ouvido = self._bloco_chave(
            gb, "Chave do Groq (para ouvir você)", "gsk_…", LINK_GROQ)
        self.campo_groq_1 = self.campo_ouvido           # nome antigo (testes)
        self.campo_ouvido.textChanged.connect(
            lambda _t: self._mostrar(self.resultado_ouvido, None, ""))
        self.resultado_ouvido = P.rotulo("", "cinza", quebra=True)
        gb.addWidget(self.resultado_ouvido)
        v.addWidget(bloco)
        pg.pecas.append(bloco)
        v.addStretch(1)
        self.bloco_ouvido = bloco
        self.botao_ouvido = self._rodape(pg, v, "Continuar", self._acao_ouvido)

    def _entrar_ouvido(self):
        self.escolher_ouvido(self.ouvido_escolhido, marcar=True)

    def escolher_ouvido(self, qual: str, marcar: bool = True):
        self.ouvido_escolhido = qual
        for k, c in self.cartoes_ouvido.items():
            c.escolher(k == qual)
        chave = pu.OUVIDOS[qual][2]
        self.campo_ouvido.setVisible(chave is not None)
        self.campo_ouvido.titulo.setVisible(chave is not None)
        self.campo_ouvido.link.setVisible(chave is not None)
        self.campo_ouvido.clear()
        if chave == pu.CHAVE_GROQ:
            self.campo_ouvido.titulo.setText("Chave do Groq (para ouvir você)")
            self.campo_ouvido.setPlaceholderText("gsk_…")
            self.campo_ouvido.link.url = LINK_GROQ
        elif chave == pu.CHAVE_OPENAI:
            self.campo_ouvido.titulo.setText("Chave da OpenAI (para ouvir você)")
            self.campo_ouvido.setPlaceholderText("sk-…")
            self.campo_ouvido.link.url = LINK_OPENAI
        if chave is None:
            pronto = pu.local_instalado("faster_whisper")
            self._mostrar(self.estado_ouvido, pronto, "✓  Pronto para ouvir no seu PC." if pronto
                          else "Falta instalar: rode ./config/instalar_local.sh ouvido na "
                               "pasta do Atlas (baixa uns 200 MB uma vez).")
        else:
            salva = pu.tem_chave(chave)
            self.estado_ouvido.setText("✓  Já tem uma chave salva. Deixe em branco para manter."
                                       if salva else "Ainda sem chave.")
            P.trocar_estilo(self.estado_ouvido, "ok" if salva else "pequeno")
        self._mostrar(self.resultado_ouvido, None, "")

    def _acao_ouvido(self):
        qual = self.ouvido_escolhido
        chave = pu.OUVIDOS[qual][2]
        valor = self.campo_ouvido.text().strip()
        if chave and valor:
            self.botao_ouvido.setEnabled(False)
            self._mostrar(self.resultado_ouvido, None, "Testando…")
            teste = self.testes["groq" if chave == pu.CHAVE_GROQ else "openai"]

            def testar():
                ok, msg = teste(valor)
                if ok:
                    pu.salvar_chave(chave, valor)
                return ok, msg

            def depois(r):
                ok, msg = r
                self.botao_ouvido.setEnabled(True)
                self.escolher_ouvido(qual)
                self._mostrar(self.estado_ouvido, ok, ("✓  " if ok else "") + msg)
                if ok:
                    self._acao_ouvido()
            self._avisos.append(em_segundo_plano(testar, depois))
            return
        if chave and not pu.tem_chave(chave):
            self._mostrar(self.resultado_ouvido, False,
                          "Falta a chave " + ("do Groq." if qual == "groq" else "da OpenAI."))
            return
        if chave is None and not pu.local_instalado("faster_whisper"):
            self.cartoes_ouvido["local"].tremer()
            self._mostrar(self.resultado_ouvido, False,
                          "O ouvido local ainda não está instalado. Escolha outro por enquanto.")
            return
        pu.definir_ouvido(qual)
        if self.so == "ouvido":
            self._fechar()
        else:
            QTimer.singleShot(300 if self.animar else 0, lambda: self.ir("voce")
                              if self.pagina_atual() == "ouvido" else None)

    # ================================================================ 4. você
    def _pagina_voce(self, pg):
        v = QVBoxLayout(pg)
        v.setContentsMargins(84, 10, 84, 36)
        v.addStretch(1)
        t = P.rotulo("Agora, sobre você", "grande", centro=True)
        s = P.rotulo("Para o Atlas saber com quem está falando.", "sub", centro=True)
        v.addWidget(t)
        v.addWidget(s)
        v.addSpacing(26)
        cartao = P.Cartao()
        cartao.setFixedWidth(520)
        g = QGridLayout(cartao)
        g.setContentsMargins(32, 28, 32, 28)
        g.setHorizontalSpacing(16)
        g.setVerticalSpacing(8)
        perfil = pu.perfil()
        self.nome = P.campo("Seu nome ou apelido", valor=perfil.get("nome", ""))
        nasc = pu.ler_data(perfil.get("nascimento") or "")
        self.nascimento = P.campo("dd/mm/aaaa", valor=nasc.strftime("%d/%m/%Y") if nasc else "")
        self.nascimento.setInputMask("00/00/0000;_")
        self.nascimento.setCursorPosition(0)
        self.idade = self.nascimento             # nome antigo (testes e quem usava)
        self.cidade = P.campo("Ex.: São Paulo", valor=perfil.get("cidade", ""))
        g.addWidget(P.rotulo("Como você quer ser chamado?", "rotulo"), 0, 0)
        g.addWidget(P.rotulo("Data de nascimento", "rotulo"), 0, 1)
        g.addWidget(self.nome, 1, 0)
        g.addWidget(self.idade, 1, 1)
        g.addItem(_espaco(10), 2, 0)
        linha = QHBoxLayout()
        linha.setSpacing(10)
        linha.addWidget(P.rotulo("Sua cidade", "rotulo"))
        linha.addWidget(P.rotulo("opcional · para o tempo e as notícias", "pequeno"))
        linha.addStretch(1)
        g.addLayout(linha, 3, 0, 1, 2)
        g.addWidget(self.cidade, 4, 0, 1, 2)
        g.setColumnStretch(0, 3)
        g.setColumnStretch(1, 1)
        v.addWidget(cartao, 0, Qt.AlignHCenter)
        v.addStretch(1)
        pg.pecas += [t, s, cartao]
        self.seguir_voce = self._rodape(pg, v, "Continuar", lambda: self.ir("gostos"))
        for c in (self.nome, self.nascimento, self.cidade):
            c.textChanged.connect(self._validar_voce)
            c.returnPressed.connect(self._enter)
        self._validar_voce()

    def nascimento_valido(self) -> str | None:
        """"AAAA-MM-DD" se a data existe e dá uma idade de 4 a 120 anos."""
        d = pu.ler_data(self.nascimento.text())
        if d is None:
            return None
        n = pu.idade_em(d)
        return d.isoformat() if n is not None and 4 <= n <= 120 else None

    def idade_valida(self) -> int | None:
        d = self.nascimento_valido()
        return pu.idade_em(d) if d else None

    def _validar_voce(self):
        self.seguir_voce.setEnabled(bool(self.nome.text().strip()) and self.idade_valida() is not None)

    # ================================================================ 5. gostos
    def _pagina_gostos(self, pg):
        v = self._coluna(pg, "Conta um pouco mais, se quiser",
                         "Nada aqui é obrigatório. Ajuda o Atlas a lembrar de você e a escolher "
                         "o que é útil.")
        h = QHBoxLayout()
        h.setSpacing(22)
        esq, de = P.Cartao(), P.Cartao()
        ge, gd = QVBoxLayout(esq), QVBoxLayout(de)
        for g in (ge, gd):
            g.setContentsMargins(28, 22, 28, 22)
            g.setSpacing(8)

        self.estuda = self._sim_nao(ge, "Você estuda?", "estuda")
        self.caixa_estuda, (self.onde_estuda, self.ano) = self._revelar(
            ge, [("Onde?", "Escola, faculdade ou curso"),
                 (f"Que ano você está cursando em {time.localtime().tm_year}?", "Ex.: 9º ano")])
        ge.addSpacing(8)
        self.trabalha = self._sim_nao(ge, "Você trabalha?", "trabalha")
        self.caixa_trabalha, (self.trabalho,) = self._revelar(
            ge, [("Com o quê?", "Ex.: vendas, programação")])
        ge.addStretch(1)

        gd.addWidget(P.rotulo("Do que você gosta?", "rotulo"))
        self.chips_gostos = self._chips(gd, GOSTOS)
        gd.addSpacing(10)
        gd.addWidget(P.rotulo("O que você quer que o Atlas faça?", "rotulo"))
        self.chips_quer = self._chips(gd, QUER)
        gd.addStretch(1)

        h.addWidget(esq, 1)
        h.addWidget(de, 1)
        caixa = QWidget()
        caixa.setLayout(h)
        v.addWidget(caixa, 1)
        pg.pecas.append(caixa)
        pular = P.Botao("Pular", "fantasma", lambda: self.ir("voz"))
        self._rodape(pg, v, "Continuar", lambda: self.ir("voz"), extra=pular)

    def _sim_nao(self, g, pergunta, chave):
        h = QHBoxLayout()
        h.addWidget(P.rotulo(pergunta, "rotulo"), 1)
        grupo = QButtonGroup(self)
        grupo.setExclusive(True)
        chips = {}
        for valor, texto in ((True, "Sim"), (False, "Não")):
            c = P.Chip(texto)
            grupo.addButton(c)
            h.addWidget(c)
            chips[valor] = c
            c.clicked.connect(lambda _=False, v=valor: self._responder(chave, v))
        g.addLayout(h)
        return chips

    def _revelar(self, g, campos):
        caixa = QWidget()
        vc = QVBoxLayout(caixa)
        vc.setContentsMargins(0, 4, 0, 0)
        vc.setSpacing(6)
        saida = []
        for rot, dica in campos:
            vc.addWidget(P.rotulo(rot, "pequeno"))
            c = P.campo(dica)
            c.returnPressed.connect(self._enter)
            vc.addWidget(c)
            saida.append(c)
        caixa.setMaximumHeight(0)
        g.addWidget(caixa)
        return caixa, tuple(saida)

    def _abrir(self, caixa, abrir: bool):
        alvo = caixa.sizeHint().height() if abrir else 0
        if not self.animar:
            caixa.setMaximumHeight(alvo)
            return
        a = QPropertyAnimation(caixa, b"maximumHeight", self)
        a.setDuration(380)
        a.setStartValue(caixa.maximumHeight() if caixa.maximumHeight() < 10000 else alvo)
        a.setEndValue(alvo)
        a.setEasingCurve(QEasingCurve.OutBack if abrir else QEasingCurve.InCubic)
        a.start()
        self._anims.append(a)

    def _responder(self, chave, valor):
        self.respostas[chave] = valor
        caixa = {"estuda": self.caixa_estuda, "trabalha": self.caixa_trabalha}[chave]
        self._abrir(caixa, valor)
        if valor:
            QTimer.singleShot(120, (self.onde_estuda if chave == "estuda" else self.trabalho).setFocus)

    def _chips(self, g, opcoes):
        caixa = QWidget()
        fl = _Fluxo(caixa, 8)
        chips = []
        for o in opcoes:
            c = P.Chip(o)
            fl.addWidget(c)
            chips.append(c)
        g.addWidget(caixa)
        return chips

    def coletar_respostas(self) -> dict:
        r = {"gostos": [c.text() for c in self.chips_gostos if c.isChecked()],
             "quer": [c.text() for c in self.chips_quer if c.isChecked()]}
        if self.respostas.get("estuda") is not None:
            r["estuda"] = self.respostas["estuda"]
            if r["estuda"]:
                r["onde_estuda"] = self.onde_estuda.text().strip()[:80]
                r["ano"] = self.ano.text().strip()[:30]
                if r["ano"]:                      # a série muda todo ano: guarda quando contou
                    r["ano_letivo"] = time.localtime().tm_year
        if self.respostas.get("trabalha") is not None:
            r["trabalha"] = self.respostas["trabalha"]
            if r["trabalha"]:
                r["trabalho"] = self.trabalho.text().strip()[:80]
        return r

    # ================================================================ 6. voz
    def _pagina_voz(self, pg):
        from config import ajustes
        v = self._coluna(pg, "A voz do Atlas", "Escolha de onde vem a voz e clique numa para ouvir.")
        self.chips_voz_prov = self._escolha(
            v, [("edge", "Microsoft Edge  ·  grátis"), ("piper", "Piper  ·  no seu PC"),
                ("openai", "OpenAI  ·  paga")], self.voz_prov, self.escolher_voz_provedor)
        self.quem_paga_voz = P.rotulo("", "cinza", quebra=True)
        v.addWidget(self.quem_paga_voz)
        v.addSpacing(10)
        pg.pecas.append(self.quem_paga_voz)
        self.cartoes_voz, self.icones_voz, self.caixas_voz = {}, {}, {}
        listas = {
            "edge": [(k, n.partition(" (")[0], n.partition(" (")[2].rstrip(")").capitalize())
                     for k, n in pu.VOZES.items()],
            "piper": [("faber", "Faber", "Masculina · sem internet")],
            "openai": [(k, n, "Da OpenAI") for k, n in list(ajustes.VOZES_OPENAI.items())[:4]],
        }
        for prov, vozes in listas.items():
            h = QHBoxLayout()
            h.setSpacing(22)
            for i, (chave, titulo, jeito) in enumerate(vozes):
                c = P.Cartao(clicavel=True)
                c.tom = P.QColor(110, 226, 200)
                g = QVBoxLayout(c)
                g.setContentsMargins(24, 18, 24, 16)
                g.setSpacing(6)
                ic = P.Icone("voz", P.BRANCO, 42)
                g.addWidget(ic)
                g.addSpacing(2)
                g.addWidget(P.rotulo(titulo, "titulo"))
                g.addWidget(P.rotulo(jeito, "cinza"))
                g.addStretch(1)
                c.clicado.connect(lambda k=chave, p_=prov, n=i: self.escolher_voz(k, n, provedor=p_))
                h.addWidget(c, 1)
                self.cartoes_voz[(prov, chave)] = c
                self.icones_voz[(prov, chave)] = ic
            if prov == "piper":
                h.addStretch(2)
            caixa = QWidget()
            caixa.setLayout(h)
            caixa.setFixedHeight(156)
            caixa.setVisible(prov == self.voz_prov)
            v.addWidget(caixa)
            self.caixas_voz[prov] = caixa
            pg.pecas.append(caixa)
        v.addSpacing(12)
        bloco = QWidget()
        bloco.setMaximumWidth(620)
        gb = QVBoxLayout(bloco)
        gb.setContentsMargins(0, 0, 0, 0)
        gb.setSpacing(6)
        self.campo_voz, self.estado_voz = self._bloco_chave(
            gb, "Chave da OpenAI (para falar)", "sk-…", LINK_OPENAI)
        self.resultado_voz = P.rotulo("", "cinza", quebra=True)
        gb.addWidget(self.resultado_voz)
        self.campo_voz.textChanged.connect(lambda _t: self._mostrar(self.resultado_voz, None, ""))
        v.addWidget(bloco)
        self.bloco_voz = bloco
        self.dica_voz = P.rotulo("", "pequeno", quebra=True)
        v.addWidget(self.dica_voz)
        v.addStretch(1)
        pg.pecas += [bloco, self.dica_voz]
        self.botao_voz = self._rodape(pg, v, "Continuar", self._ir_configurar)

    def _entrar_voz(self):
        self.escolher_voz_provedor(self.voz_prov)

    def _voz_de(self, prov: str) -> str:
        return {"edge": self.voz, "piper": "faber", "openai": self.voz_oa}[prov]

    def escolher_voz_provedor(self, prov: str):
        self.voz_prov = prov
        for k, c in self.chips_voz_prov.items():
            c.setChecked(k == prov)
        for k, caixa in self.caixas_voz.items():
            caixa.setVisible(k == prov)
        atual = self._voz_de(prov)
        for (p_, k), c in self.cartoes_voz.items():
            if p_ == prov:
                c.escolher(k == atual)
        self.quem_paga_voz.setText(pu.VOZES_PROVEDORES[prov][1])
        P.trocar_estilo(self.quem_paga_voz, "destaque" if prov == "openai" else "cinza")
        precisa_chave = prov == "openai"
        self.bloco_voz.setVisible(precisa_chave or prov == "piper")
        self.campo_voz.setVisible(precisa_chave)
        self.campo_voz.titulo.setVisible(precisa_chave)
        self.campo_voz.link.setVisible(precisa_chave)
        self.campo_voz.clear()
        self._mostrar(self.resultado_voz, None, "")
        if precisa_chave:
            salva = pu.tem_chave(pu.CHAVE_OPENAI)
            self.estado_voz.setText("✓  Já tem uma chave da OpenAI salva. Deixe em branco para "
                                    "manter." if salva else "Ainda sem chave.")
            P.trocar_estilo(self.estado_voz, "ok" if salva else "pequeno")
        elif prov == "piper":
            pronta = pu.piper_pronta()
            self._mostrar(self.estado_voz, pronta, "✓  A Piper está instalada." if pronta else
                          "Falta instalar: rode ./config/instalar_local.sh piper na pasta do Atlas "
                          "(baixa uns 80 MB).")
        reserva = pu.piper_pronta()
        self.dica_voz.setText(
            "Para chamar o Atlas, diga \"Ei, Atlas\" ou aperte a tecla Home."
            + ("" if prov == "piper" else
               ("  Se a voz da internet falhar duas vezes seguidas, ele fala pela Piper, no seu PC."
                if reserva else "  Instale a Piper (./config/instalar_local.sh piper) para ele "
                                "ter uma voz de reserva sem internet.")))

    def escolher_voz(self, chave: str, indice: int = 0, tocar: bool = True,
                     provedor: str | None = None):
        prov = provedor or ("edge" if chave in pu.VOZES else self.voz_prov)
        if prov != self.voz_prov:
            self.escolher_voz_provedor(prov)
        if prov == "edge":
            self.voz = chave
        elif prov == "openai":
            self.voz_oa = chave
        for (p_, k), c in self.cartoes_voz.items():
            if p_ == prov:
                c.escolher(k == chave)
        if not tocar:
            return
        if prov == "openai" and not pu.tem_chave(pu.CHAVE_OPENAI):
            return                                     # sem chave ainda: não dá para ouvir
        if prov == "piper" and not pu.piper_pronta():
            return
        ic = self.icones_voz[(prov, chave)]
        ic.tocando = True
        ic.update()

        def fim(_r):
            ic.tocando = False
            ic.update()
        tocar_f = (lambda: self.tocar(chave)) if prov == "edge" else (
            lambda: self.tocar(chave, prov))
        self._avisos.append(em_segundo_plano(tocar_f, fim))

    def _ir_configurar(self):
        prov = self.voz_prov
        valor = self.campo_voz.text().strip()
        if prov == "openai" and valor:
            self.botao_voz.setEnabled(False)
            self._mostrar(self.resultado_voz, None, "Testando…")
            teste = self.testes["openai"]

            def testar():
                ok, msg = teste(valor)
                if ok:
                    pu.salvar_chave(pu.CHAVE_OPENAI, valor)
                return ok, msg

            def depois(r):
                ok, msg = r
                self.botao_voz.setEnabled(True)
                self.escolher_voz_provedor("openai")
                self._mostrar(self.estado_voz, ok, ("✓  " if ok else "") + msg)
                if ok:
                    self._ir_configurar()
            self._avisos.append(em_segundo_plano(testar, depois))
            return
        if prov == "openai" and not pu.tem_chave(pu.CHAVE_OPENAI):
            self._mostrar(self.resultado_voz, False, "Falta a chave da OpenAI.")
            return
        if prov == "piper" and not pu.piper_pronta():
            self.chips_voz_prov["piper"].setChecked(True)
            self._mostrar(self.resultado_voz, False,
                          "A Piper ainda não está instalada. Escolha outra por enquanto.")
            return
        pu.definir_voz(prov, self._voz_de(prov))
        if self.so == "voz":
            self._fechar()
            return
        if self.so:
            return
        self.ir("aparece")

    # ================================================================ 6b. quando ele aparece
    APARECE = (("sempre", "pc", "Sempre", "Recomendado. O bonequinho fica no topo da tela, "
                "até dormindo."),
               ("conversa", "mic", "Quando falo com ele", "Some enquanto ele dorme e aparece "
                "quando você chama (ou num alarme)."),
               ("icone", "voz", "Só um ícone", "Nada no meio da tela: só um iconezinho no canto "
                "de cima, enquanto ele escuta, pensa ou fala."))

    def _pagina_aparece(self, pg):
        from hud.ilha import dados as dados_ilha
        self.aparece = dados_ilha.ler_config().get("aparece", "sempre")
        v = self._coluna(pg, "Quando ele aparece?",
                         "Dá para mudar depois nos Ajustes, na parte da Ilha.")
        h = QHBoxLayout()
        h.setSpacing(22)
        self.cartoes_aparece = {}
        for chave, icone, titulo, texto in self.APARECE:
            c = P.Cartao(clicavel=True)
            c.tom = P.QColor(110, 226, 200)
            g = QVBoxLayout(c)
            g.setContentsMargins(24, 18, 24, 16)
            g.setSpacing(6)
            g.addWidget(P.Icone(icone, P.BRANCO, 42))
            g.addSpacing(2)
            g.addWidget(P.rotulo(titulo, "titulo"))
            g.addWidget(P.rotulo(texto, "cinza", quebra=True))
            g.addStretch(1)
            c.clicado.connect(lambda k=chave: self.escolher_aparece(k))
            h.addWidget(c, 1)
            self.cartoes_aparece[chave] = c
        caixa = QWidget()
        caixa.setLayout(h)
        caixa.setFixedHeight(176)
        v.addWidget(caixa)
        v.addStretch(1)
        pg.pecas.append(caixa)
        self.escolher_aparece(self.aparece)
        self.botao_aparece = self._rodape(pg, v, "Continuar", self._ir_plugins)

    def escolher_aparece(self, chave: str):
        self.aparece = chave
        for k, c in self.cartoes_aparece.items():
            c.escolher(k == chave)

    def _ir_plugins(self):
        from hud.ilha import dados as dados_ilha
        cfg = dados_ilha.ler_config()
        cfg["aparece"] = self.aparece
        dados_ilha.salvar_config(cfg)
        if self.so:
            self._fechar()
            return
        self.ir("plugins")

    # ================================================================ 7. pacote de plugins
    def _pagina_plugins(self, pg):
        v = self._coluna(pg, "Um pacote de plugins para você",
                         "Escolhido pelas suas respostas. É opcional, mas muito recomendado: "
                         "toque para tirar o que não quiser. Dá para mudar depois nos Ajustes.")
        cartao = P.Cartao()
        g = QVBoxLayout(cartao)
        g.setContentsMargins(28, 22, 28, 22)
        g.setSpacing(12)
        self.motivo_pacote = P.rotulo("", "cinza", quebra=True)
        g.addWidget(self.motivo_pacote)
        self.caixa_pacote = QWidget()
        self.fluxo_pacote = _Fluxo(self.caixa_pacote, 8)
        g.addWidget(self.caixa_pacote)
        self.usa_pacote = P.rotulo("", "pequeno", quebra=True)
        g.addWidget(self.usa_pacote)
        g.addStretch(1)
        v.addWidget(cartao, 1)
        pg.pecas.append(cartao)
        self.chips_pacote: dict = {}
        self.itens_pacote: list = []
        pular = P.Botao("Agora não", "fantasma", lambda: self._escolher_pacote(False))
        self.ligar_pacote = self._rodape(pg, v, "Ligar estes plugins",
                                         lambda: self._escolher_pacote(True), extra=pular)

    def _entrar_plugins(self):
        from plugins import pacote
        from plugins.carregador import textos_permissoes
        try:
            itens = pacote.recomendar(self.coletar_respostas(), self.idade_valida())
        except Exception:                      # noqa: BLE001 — sem pacote, segue sem plugins
            itens = []
        lay = self.fluxo_pacote.layout
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        self.chips_pacote, self.itens_pacote = {}, itens
        for it in itens:
            c = P.Chip(f"{it['icone']}  {it['titulo']}")
            c.setChecked(True)
            c.setToolTip("Porque " + it["motivo"] + ".")
            c.toggled.connect(lambda _on: self._resumo_pacote())
            self.fluxo_pacote.addWidget(c)
            self.chips_pacote[it["nome"]] = c
        motivos = []
        for it in itens:
            if it["motivo"] not in motivos:
                motivos.append(it["motivo"])
        self.motivo_pacote.setText(
            ("Porque " + ", ".join(motivos[:4]) + "." if motivos else
             "Não achei plugins para recomendar agora. Dá para ligar nos Ajustes."))
        self._textos_perm = textos_permissoes
        self._resumo_pacote()

    def _resumo_pacote(self):
        marcados = [it for it in self.itens_pacote if self.chips_pacote[it["nome"]].isChecked()]
        usa = []
        for it in marcados:
            for t in self._textos_perm(it["permissoes"]):
                if t not in usa:
                    usa.append(t)
        self.usa_pacote.setText(("Juntos, eles usam: " + ", ".join(usa) + ".") if usa else "")
        n = len(marcados)
        self.ligar_pacote.setText(f"Ligar {n} plugin{'s' if n != 1 else ''}" if n
                                  else "Continuar sem plugins")

    def _escolher_pacote(self, ligar: bool):
        self.pacote = [it for it in self.itens_pacote
                       if ligar and self.chips_pacote[it["nome"]].isChecked()]
        self.ir("configurando")

    # ================================================================ 8. configurando
    def _pagina_configurando(self, pg):
        v = QVBoxLayout(pg)
        v.setContentsMargins(84, 0, 84, 56)
        v.addStretch(3)
        self.rosto_config = _rosto(QSize(170, 148))
        self.rosto_config.definir("pensando", imediato=True)
        v.addWidget(self.rosto_config, 0, Qt.AlignHCenter)
        v.addSpacing(16)
        t = P.rotulo("Configurando", "grande", centro=True)
        s = P.rotulo("Deixando o Atlas do seu jeito…", "sub", centro=True)
        v.addWidget(t)
        v.addWidget(s)
        v.addSpacing(24)
        lista = QWidget()
        lista.setFixedWidth(420)
        vl = QVBoxLayout(lista)
        vl.setSpacing(10)
        self.etapas = []
        for texto in ("Guardando o seu perfil", "Ensinando ao Atlas quem você é",
                      "Ligando os seus plugins", "Conferindo como ele vai pensar",
                      "Ligando o Atlas"):
            h = QHBoxLayout()
            ic = P.Icone("espera", P.CINZA, 26)
            r = P.rotulo(texto, "pequeno")
            h.addWidget(ic)
            h.addWidget(r, 1)
            vl.addLayout(h)
            self.etapas.append((ic, r))
        v.addWidget(lista, 0, Qt.AlignHCenter)
        v.addStretch(4)
        pg.pecas += [self.rosto_config, t, s, lista]

    def _entrar_configurando(self):
        for ic, r in self.etapas:
            ic.tipo, ic.cor = "espera", P.CINZA
            P.trocar_estilo(r, "pequeno")
        self.rosto_config.definir("pensando")
        QTimer.singleShot(500 if self.animar else 0, lambda: self._etapa(0))

    def _etapa(self, i: int):
        if i >= len(self.etapas):
            self.rosto_config.definir("feliz")
            QTimer.singleShot(400 if self.animar else 0, lambda: self.ir("pronto"))
            return
        ic, r = self.etapas[i]
        P.trocar_estilo(r, "rotulo")
        ok = True
        try:
            if i == 0:
                pu.concluir(self.nome.text(), self.cidade.text(), self.modo, self.voz,
                            idade=self.idade_valida(), respostas=self.coletar_respostas(),
                            nascimento=self.nascimento_valido())
            elif i == 1:
                pu.lembrar_perfil()
            elif i == 2:
                if self.pacote:
                    from plugins import pacote
                    pacote.ligar(self.pacote)
            elif i == 3:
                ok = not pu.faltando(self.modo)
            else:
                self.ligar()
        except Exception:                      # noqa: BLE001
            ok = False
        ic.tipo, ic.cor = ("ok", P.VERDE) if ok else ("x", P.VERMELHO)
        ic.update()
        QTimer.singleShot(650 if self.animar else 0, lambda: self._etapa(i + 1))

    # ================================================================ 9. pronto
    def _pagina_pronto(self, pg):
        v = QVBoxLayout(pg)
        v.setContentsMargins(84, 0, 84, 56)
        v.addStretch(2)
        self.rosto_pronto = _rosto(QSize(250, 216))
        v.addWidget(self.rosto_pronto, 0, Qt.AlignHCenter)
        v.addSpacing(22)
        self.titulo_pronto = P.rotulo("Tudo pronto!", "enorme", centro=True)
        self.resumo = P.rotulo("", "sub", quebra=True, centro=True)
        v.addWidget(self.titulo_pronto)
        v.addSpacing(4)
        v.addWidget(self.resumo)
        v.addSpacing(28)
        b = P.Botao("Começar a usar", "principal", self._fechar)
        b.setMinimumWidth(220)
        v.addWidget(b, 0, Qt.AlignHCenter)
        v.addStretch(3)
        pg.pecas += [self.rosto_pronto, self.titulo_pronto, self.resumo, b]
        pg.principal = b

    def _entrar_pronto(self):
        nome = self.nome.text().strip()
        self.titulo_pronto.setText(f"Tudo pronto, {nome}!" if nome else "Tudo pronto!")
        self.resumo.setText("Diga \"Ei, Atlas\" ou aperte a tecla Home para chamar. "
                            "Tudo isso dá para mudar depois nos Ajustes.")

    # ---------------------------------------------------------------- comum
    def _fechar(self):
        if self.ao_terminar:
            self.ao_terminar()
        self.close()


def _espaco(h):
    from PySide6.QtWidgets import QSpacerItem
    return QSpacerItem(1, h)


class _Fluxo:
    """Layout simples que quebra linha (para os chips)."""

    def __init__(self, caixa: QWidget, espaco: int):
        from PySide6.QtWidgets import QLayout

        class Fluxo(QLayout):
            def __init__(self, pai):
                super().__init__(pai)
                self.itens = []

            def addItem(self, item):
                self.itens.append(item)

            def count(self):
                return len(self.itens)

            def itemAt(self, i):
                return self.itens[i] if 0 <= i < len(self.itens) else None

            def takeAt(self, i):
                return self.itens.pop(i) if 0 <= i < len(self.itens) else None

            def hasHeightForWidth(self):
                return True

            def heightForWidth(self, w):
                return self._arrumar(QRect(0, 0, w, 0), True)

            def setGeometry(self, r):
                super().setGeometry(r)
                self._arrumar(r, False)

            def sizeHint(self):
                return self.minimumSize()

            def minimumSize(self):
                s = QSize()
                for it in self.itens:
                    s = s.expandedTo(it.minimumSize())
                return s

            def _arrumar(self, r, so_medir):
                x, y, linha = r.x(), r.y(), 0
                for it in self.itens:
                    sh = it.sizeHint()
                    if x + sh.width() > r.right() and linha > 0:
                        x, y, linha = r.x(), y + linha + espaco, 0
                    if not so_medir:
                        it.setGeometry(QRect(QPoint(x, y), sh))
                    x += sh.width() + espaco
                    linha = max(linha, sh.height())
                return y + linha - r.y()

        self.layout = Fluxo(caixa)

    def addWidget(self, w):
        self.layout.addWidget(w)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Atlas")
    janela = Configurador()
    janela.show()
    sys.exit(app.exec())
