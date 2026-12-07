"""A ilha: um retângulo preto de cantos arredondados no topo-centro da tela.

À esquerda, o bonequinho (hud/ilha/rosto.py); à direita, uma ou duas linhas de texto, em
ordem de prioridade:
  1. o que o Atlas está fazendo agora (Ouvindo…, Pensando…, a frase que está falando)
  2. a ação que o executor acabou de fazer (por ~20 s)
  3. a música/vídeo tocando (playerctl --follow no Linux, o controle de mídia no Windows:
     plataforma.audio.comando_seguir_midia avisa quando muda)
  4. a última ação, em cinza
e, num cantinho à direita, a contagem do próximo timer/alarme quando faltar menos de 1 hora.
Clique abre/fecha a central (hud/ilha/central.py).

Lugar: segurar (~0,4 s) ou arrastar leva a ilha para qualquer canto de qualquer monitor. Ao
soltar perto de um lugar fixo (topo-centro, os quatro cantos, embaixo no meio) ela encaixa
com um ímã; senão fica livre onde soltou (grudando na borda se soltar rente a ela). Ela cresce
para o lado de dentro da tela: no canto de baixo cresce para cima, no da direita para a
esquerda, e nunca sai da tela. O lugar fica no ilha.json, um por monitor.

Formato: "pilula" (a de sempre), "quadrada" (mais alta, texto em 2 linhas) ou "carinha"
(rostinho grande e legenda pequena embaixo, sem caixa), em escala de 60% a 200%
(Ctrl + rodinha em cima dela, a central ou a voz). Trocar formato/tamanho é animado: caixa,
rosto e texto vão de um layout para o outro.

Mouse em cima: fica translúcida (ajuste "transparente_mouse") para não esconder o navegador.

Tela cheia (Wayland): a extensão do GNOME em config/gnome-extensao/atlas-ilha@atlas publica
pelo D-Bus (com.atlas.Ilha) quais monitores estão em tela cheia. A ilha foge do monitor coberto
para o outro (encolhe subindo num, cresce descendo no outro) e some se todos estiverem cobertos.
Sem a extensão, fica no monitor preferido.

CPU: nada de polling. Só existem: o QTimer de quadros do rosto durante animações, o tique de
1 s enquanto houver timer de menos de 1 h, uma leitura de temperatura a cada 30 s (um arquivo
do /sys) e temporizadores de disparo único. Parada, a ilha não faz nada.

Os métodos estado(), volume(), humor(), fala() e acao() podem ser chamados de qualquer thread.
"""
from __future__ import annotations

import json
import logging
import time

from PySide6.QtCore import (QEasingCurve, QObject, QPoint, QPointF, QProcess, QRect, QRectF, Qt,
                            QTimer, QVariantAnimation, Signal, Slot, SLOT)
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QPainter,
                           QPainterPath, QRegion)
from PySide6.QtWidgets import QWidget

from hud.ilha import dados
from hud.ilha.rosto import ModeloRosto, desenhar, normalizar_nome

log = logging.getLogger("atlas.ilha")

LARGURA, ALTURA = 340, 50             # tamanho normal (pílula, escala 1)
LARGURA_GRANDE, ALTURA_GRANDE = 430, 56
RAIO = 18
# formato -> ((largura, altura) normal, (largura, altura) grande), na escala 1
TAMANHOS = {"pilula": ((LARGURA, ALTURA), (LARGURA_GRANDE, ALTURA_GRANDE)),
            "quadrada": ((236, 92), (300, 108)),
            "carinha": ((160, 132), (240, 146))}
MARGEM = 14                           # px entre a ilha e a borda nos cantos
IMA = 120                             # px: soltou a menos disso de um lugar fixo, encaixa
BORDA = 40                            # px: solta livre rente à borda, gruda na borda
SEGURAR_MS = 400                      # clique longo: pega a ilha para arrastar
ARRASTO_PX = 8                        # mexeu mais que isso com o botão apertado: é arrasto
OPACIDADE_MOUSE = 0.35                # mouse em cima (ajuste transparente_mouse)
DESTAQUE_S = 4.0                      # quanto tempo fica grande com música/ação nova
ACAO_RECENTE_S = 20.0                 # ação nova fica em primeiro plano por esse tempo
HUMOR_S = 9.0                         # quanto dura um humor pedido pelo Haiku
AMIZADE_S = 4.0                       # "+1 amizade" fica esse tempo (sem crescer a ilha)
ACORDADO_S = 20.0                     # depois da conversa, fica "neutro" antes de cochilar
QUENTE = 80.0                         # °C: acima disso, cara de calor

TEXTO_ESTADO = {"ouvindo": "Ouvindo…", "pensando": "Pensando…", "falando": "Falando…",
                "erro": "Deu um probleminha…"}
ROSTO_ESTADO = {"ouvindo": "ouvindo", "pensando": "pensando", "falando": "falando",
                "erro": "confuso"}

SERVICO = "com.atlas.Ilha"
OBJETO = "/com/atlas/Ilha"

_ilha: "Ilha | None" = None


def ilha_atual() -> "Ilha | None":
    """A ilha criada pelo núcleo (as ferramentas usam)."""
    return _ilha


# ======================================================================= música
class Musica(QObject):
    """Segue o player ativo com o programa de plataforma.audio.comando_seguir_midia
    (`playerctl --follow` no Linux: só escreve quando muda)."""
    mudou = Signal(object)          # dict {status, player, artista, titulo} ou None

    FORMATO = "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}"

    def __init__(self, parent=None, programa: str | None = None):
        super().__init__(parent)
        self.atual = None
        self._programa = programa
        self._tentativas = 0
        self._proc = QProcess(self)
        self._proc.readyReadStandardOutput.connect(self._ler)
        self._proc.finished.connect(self._caiu)
        self._proc.errorOccurred.connect(lambda _e: None)
        self._iniciar()

    def _iniciar(self):
        import shutil
        if self._programa is None:
            from plataforma import audio as plat_audio
            cmd = plat_audio.comando_seguir_midia(self.FORMATO)
        else:            # os testes passam um programa no lugar do playerctl
            cmd = [self._programa, "--follow", "metadata", "--format", self.FORMATO]
        if not cmd or shutil.which(cmd[0]) is None:
            return
        self._proc.start(cmd[0], cmd[1:])

    @Slot()
    def _ler(self):
        texto = bytes(self._proc.readAllStandardOutput()).decode("utf-8", "replace")
        for linha in texto.splitlines()[-1:]:
            self.interpretar(linha)

    def interpretar(self, linha: str):
        partes = (linha.rstrip("\n").split("\t") + ["", "", "", ""])[:4]
        status, player, artista, titulo = (p.strip() for p in partes)
        novo = None
        if titulo and status in ("Playing", "Paused"):
            novo = {"status": status, "player": player, "artista": artista, "titulo": titulo}
        if novo != self.atual:
            self.atual = novo
            self.mudou.emit(novo)

    @Slot()
    def _caiu(self, *_):
        if self._tentativas < 5:          # religa poucas vezes, devagar
            self._tentativas += 1
            QTimer.singleShot(15000 * self._tentativas, self._iniciar)

    def parar(self):
        self._tentativas = 99
        if self._proc.state() != QProcess.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(500)


# ======================================================================= tela cheia
CONFERIR_VOLTA_MS = 3000      # escondida: a cada 3 s pergunta à extensão se já pode voltar


OLHAR_MS = 1500              # Windows: de quanto em quanto tempo olha se tem tela cheia


class TelaCheia(QObject):
    """Escuta a extensão do GNOME (com.atlas.Ilha) pelo D-Bus. Sem extensão: nada acontece.
    No Windows não tem quem avise: pergunta ao plataforma.janelas de tempos em tempos."""
    mudou = Signal(object)          # dict {"primario": i, "monitores": [...]} ou None

    def __init__(self, parent=None, barramento=None):
        super().__init__(parent)
        self.estado = None
        self._olhando = None
        from plataforma import janelas as plat_janelas
        if barramento is None and not plat_janelas.avisa_mudancas():
            # Windows: ninguém avisa; pergunta o Estado a cada OLHAR_MS (user32, é rápido)
            from PySide6.QtCore import QTimer
            self._olhando = QTimer(self)
            self._olhando.setInterval(OLHAR_MS)
            self._olhando.timeout.connect(self.perguntar)
            self._olhando.start()
            self.perguntar()
            return
        from PySide6.QtDBus import QDBusConnection, QDBusServiceWatcher
        self.bus = barramento if barramento is not None else QDBusConnection.sessionBus()
        if not self.bus.isConnected():
            return
        self.bus.connect(SERVICO, OBJETO, SERVICO, "Mudou", self, SLOT("aoMudou(QString)"))
        self._vigia = QDBusServiceWatcher(SERVICO, self.bus, QDBusServiceWatcher.WatchForOwnerChange, self)
        self._vigia.serviceRegistered.connect(lambda _n: self.perguntar())
        self._vigia.serviceUnregistered.connect(lambda _n: self._definir(None))
        self.perguntar()

    def perguntar(self):
        """Pede o estado atual sem travar a tela (chamada assíncrona)."""
        if self._olhando is not None:
            from plataforma import janelas as plat_janelas
            try:
                self._definir(plat_janelas.chamar("Estado"))
            except Exception:                  # noqa: BLE001
                self._definir(None)
            return
        from PySide6.QtDBus import QDBusMessage, QDBusPendingCallWatcher
        msg = QDBusMessage.createMethodCall(SERVICO, OBJETO, SERVICO, "Estado")
        self._espera = QDBusPendingCallWatcher(self.bus.asyncCall(msg, 2000), self)
        self._espera.finished.connect(self._resposta)

    def _resposta(self, vigia):
        r = vigia.reply()
        args = r.arguments() if r.type().name == "ReplyMessage" else []
        self._definir(args[0] if args else None)
        vigia.deleteLater()

    @Slot(str)
    def aoMudou(self, texto):
        self._definir(texto)

    def _definir(self, texto):
        estado = None
        if texto:
            try:
                estado = json.loads(texto)
            except ValueError:
                estado = None
        if estado != self.estado:
            self.estado = estado
            self.mudou.emit(estado)


def _tela_preta_do_atlas() -> bool:
    """A tela cheia é a tela preta do próprio Atlas? (aí a ilha não foge)"""
    try:
        from hud.chegada.janelas import TelaPreta
        return TelaPreta.abertas > 0
    except Exception:                          # noqa: BLE001
        return False


def _resumo_tela_cheia(tela_cheia) -> str:
    estado = getattr(tela_cheia, "estado", None) or {}
    return ", ".join(f"{m.get('indice')}:{'cheia' if m.get('tela_cheia') else 'livre'}"
                     for m in estado.get("monitores", [])) or "sem extensão"


def telas_livres(telas: list, estado: dict | None) -> list:
    """Das telas do Qt, as que NÃO estão em tela cheia, casando pela posição (x, y)."""
    if not estado or not estado.get("monitores"):
        return list(telas)
    cobertas = set()
    monitores = estado["monitores"]
    for m in monitores:
        if not m.get("tela_cheia"):
            continue
        achou = None
        for t in telas:
            g = t.geometry()
            if abs(g.x() - m.get("x", -9e9)) <= 2 and abs(g.y() - m.get("y", -9e9)) <= 2:
                achou = t
                break
        if achou is None:                  # geometrias diferentes (escala): casa pela ordem
            ordem = sorted(telas, key=lambda t: (t.geometry().x(), t.geometry().y()))
            ordem_m = sorted(monitores, key=lambda x: (x.get("x", 0), x.get("y", 0)))
            i = ordem_m.index(m)
            achou = ordem[i] if i < len(ordem) else None
        if achou is not None:
            cobertas.add(achou)
    return [t for t in telas if t not in cobertas]


# ======================================================================= geometria (pura)
ALINHAMENTO = {"topo": (0, -1), "topo_esq": (-1, -1), "topo_dir": (1, -1),
               "baixo": (0, 1), "baixo_esq": (-1, 1), "baixo_dir": (1, 1)}


def tamanho(formato: str, escala: float, grande: bool) -> tuple:
    w, h = TAMANHOS.get(formato, TAMANHOS["pilula"])[1 if grande else 0]
    return round(w * escala), round(h * escala)


def _alinhamento_livre(fx: float, fy: float) -> tuple:
    """Livre: perto da esquerda cresce para a direita, perto da direita para a esquerda,
    no meio para os dois lados; na metade de baixo cresce para cima."""
    hx = -1 if fx < 1 / 3 else (1 if fx > 2 / 3 else 0)
    return hx, (1 if fy > 0.5 else -1)


def limitar(g: QRect, r: QRectF, folga: float = 2) -> QRectF:
    """O retângulo r empurrado para dentro da tela g (nunca sai da tela)."""
    x = max(g.x() + folga, min(r.x(), g.x() + g.width() - r.width() - folga))
    y = max(g.y() + folga, min(r.y(), g.y() + g.height() - r.height() - folga))
    return QRectF(x, y, r.width(), r.height())


def ret_na_tela(g: QRect, pos: dict | None, w: float, h: float, topo: int = 36) -> tuple:
    """(QRectF da ilha, (hx, vy)) para a posição pos ({"lugar", "x"?, "y"?}) na tela g.
    hx: -1 presa à esquerda, 0 no meio, 1 à direita; vy: -1 presa em cima, 1 embaixo.
    topo = distância do topo da tela (no XWayland a barra do GNOME não é descontada)."""
    pos = pos or {"lugar": "topo"}
    esq, dir_ = g.x() + MARGEM, g.x() + g.width() - MARGEM
    cima, baixo = g.y() + topo, g.y() + g.height() - MARGEM
    if pos.get("lugar") == "livre":
        fx, fy = pos.get("x", 0.5), pos.get("y", 0.0)
        hx, vy = _alinhamento_livre(fx, fy)
        ax, ay = g.x() + fx * g.width(), g.y() + fy * g.height()
    else:
        hx, vy = ALINHAMENTO.get(pos.get("lugar"), (0, -1))
        ax = esq if hx < 0 else (dir_ if hx > 0 else g.x() + g.width() / 2)
        ay = cima if vy < 0 else baixo
    x = ax if hx < 0 else (ax - w if hx > 0 else ax - w / 2)
    y = ay if vy < 0 else ay - h
    return limitar(g, QRectF(x, y, w, h)), (hx, vy)


def posicao_livre(g: QRect, r: QRectF) -> dict:
    """Guarda o retângulo solto como fração da tela, pela borda que fica presa."""
    cx = (r.center().x() - g.x()) / max(1, g.width())
    cy = (r.center().y() - g.y()) / max(1, g.height())
    hx, vy = _alinhamento_livre(cx, cy)
    ax = r.left() if hx < 0 else (r.right() if hx > 0 else r.center().x())
    ay = r.top() if vy < 0 else r.bottom()
    return dados.limpar_posicao({"lugar": "livre", "x": (ax - g.x()) / max(1, g.width()),
                                 "y": (ay - g.y()) / max(1, g.height())})


def encaixar(g: QRect, r: QRectF, topo: int = 36) -> dict:
    """Onde a ilha fica ao ser solta com o retângulo r: o lugar fixo mais perto (ímã) ou livre
    (grudando na borda se soltou rente a ela)."""
    w, h = r.width(), r.height()
    melhor, dist = None, 1e9
    for lugar in ALINHAMENTO:
        alvo, _ = ret_na_tela(g, {"lugar": lugar}, w, h, topo)
        d = ((alvo.center().x() - r.center().x()) ** 2 + (alvo.center().y() - r.center().y()) ** 2) ** 0.5
        if d < dist:
            melhor, dist = lugar, d
    if dist <= IMA:
        return {"lugar": melhor}
    r = limitar(g, r)
    if r.left() - g.x() < BORDA:
        r.moveLeft(g.x() + MARGEM)
    elif g.x() + g.width() - r.right() < BORDA:
        r.moveRight(g.x() + g.width() - MARGEM)
    if r.top() - g.y() < BORDA:
        r.moveTop(g.y() + topo if r.top() - g.y() >= topo - BORDA else g.y() + MARGEM)
    elif g.y() + g.height() - r.bottom() < BORDA:
        r.moveBottom(g.y() + g.height() - MARGEM)
    return posicao_livre(g, limitar(g, r))


def _lerp(a: float, b: float, v: float) -> float:
    return a + (b - a) * v


def _lerp_ret(a: QRectF, b: QRectF, v: float) -> QRectF:
    return QRectF(_lerp(a.x(), b.x(), v), _lerp(a.y(), b.y(), v),
                  _lerp(a.width(), b.width(), v), _lerp(a.height(), b.height(), v))


def _fontes(formato: str, s: float) -> tuple:
    f1, f2 = QFont(), QFont()
    if formato == "carinha":
        f1.setPixelSize(max(8, round(12 * s)))
        f2.setPixelSize(max(7, round(10 * s)))
    else:
        f1.setPixelSize(max(8, round(14 * s)))
        f2.setPixelSize(max(7, round(11 * s)))
    f1.setWeight(QFont.DemiBold)
    return f1, f2


def layout(formato: str, w: float, h: float, s: float, principal: str = "",
           secundario: str = "") -> dict:
    """Onde fica cada coisa dentro da ilha (coordenadas locais):
    caixa (o fundo preto), raio, rosto, texto (área) e modo ("linha", "duas" ou "legenda")."""
    if formato == "quadrada":
        rh = h - 16 * s
        rosto = QRectF(10 * s, 8 * s, rh * 1.1, rh)
        return {"caixa": QRectF(0, 0, w, h), "raio": min(22 * s, h / 2), "rosto": rosto,
                "texto": QRectF(rosto.right() + 8 * s, 8 * s, w - rosto.right() - 20 * s, h - 16 * s),
                "modo": "duas"}
    if formato == "carinha":
        f1, f2 = _fontes("carinha", s)
        fm1, fm2 = QFontMetricsF(f1), QFontMetricsF(f2)
        lh = fm1.height() + (fm2.height() if secundario else 0) + 8 * s
        larg = max(fm1.horizontalAdvance(principal or " "),
                   fm2.horizontalAdvance(secundario) if secundario else 0) + 22 * s
        larg = max(min(w, 40 * s), min(w, larg))
        caixa = QRectF((w - larg) / 2, h - lh, larg, lh)
        rh = max(10.0, h - lh - 1 * s)
        rw = min(w, rh * 1.15)
        return {"caixa": caixa, "raio": min(11 * s, lh / 2),
                "rosto": QRectF((w - rw) / 2, 1, rw, rh),
                "texto": caixa.adjusted(10 * s, 0, -10 * s, 0), "modo": "legenda"}
    rosto = QRectF(8 * s, 1, h * 1.18, h - 2)
    return {"caixa": QRectF(0, 0, w, h), "raio": min(RAIO * s, h / 2), "rosto": rosto,
            "texto": QRectF(rosto.right() + 8 * s, 0, w - rosto.right() - 22 * s, h),
            "modo": "linha"}


def quebrar(texto: str, fm: QFontMetricsF, largura: float, linhas: int = 2) -> list:
    """Quebra em até `linhas` linhas pela largura; a última ganha reticências se sobrar."""
    palavras, saida, atual = texto.split(), [], ""
    for i, p in enumerate(palavras):
        tentativa = (atual + " " + p).strip()
        if fm.horizontalAdvance(tentativa) <= largura or not atual:
            atual = tentativa
            continue
        saida.append(atual)
        atual = p
        if len(saida) == linhas - 1:
            atual = " ".join([atual] + palavras[i + 1:])
            break
    if atual:
        saida.append(atual)
    saida = [fm.elidedText(l, Qt.ElideRight, largura) for l in saida[:linhas]]
    return saida or [""]


# ======================================================================= ilha
class Ilha(QWidget):
    _sinal_estado = Signal(str)
    _sinal_volume = Signal(float)
    _sinal_humor = Signal(str, float)
    _sinal_fala = Signal(str)
    _sinal_acao = Signal(str)
    _sinal_agenda = Signal()
    _sinal_amizade = Signal(str, bool)
    _sinal_alarme = Signal(str, bool)
    _sinal_tema = Signal(str)
    _sinal_some_tema = Signal(bool)
    _sinal_lugar = Signal(str, str)
    _sinal_forma = Signal(str, float)
    _sinal_widget = Signal(str, str)
    parar_alarme = Signal()                    # clicou na ilha com timer tocando
    preferencias_mudaram = Signal(object)      # dict de config/preferencias (a central emite)

    def __init__(self, config: dict | None = None, musica: bool = True, tela_cheia: bool = True,
                 barramento=None, ler_temperatura=dados.temperatura):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        global _ilha
        _ilha = self
        self.e_ilha = True                     # a tela preta do Atlas procura por isto
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowTitle("Atlas — ilha")
        self.setCursor(Qt.PointingHandCursor)

        self.config = config or dados.ler_config()
        self.modelo = ModeloRosto(self)
        self.modelo.mudou.connect(self._redesenhar_rosto)
        self.central = None

        # o que mostrar
        self._estado = "dormindo"
        self._dormiu_em = 0.0
        self._frase = ""
        self._acao = ("", 0.0)
        self._widget = ("", "")            # plugin Widgets da ilha (relógio, clima...)
        self._musica = None
        self._proximo = None           # evento de timer/alarme pendente
        self._humor = ("", 0.0)
        self._amizade = ("", 0.0)      # ("+1 amizade", até quando)
        self._alarme = ("", False)     # (texto, só para com palmas) enquanto toca
        self._quente = False
        self._tema = ""                # "vermelho" no modo estudo (Ultron)
        self._some_pelo_tema = False   # tema com outro visual (Jarvis: o orbe no lugar da ilha)
        self._destaque_ate = 0.0
        self._alpha = 1.0
        self._grande = False
        ultimas = dados.ultimas_acoes(1)
        if ultimas:
            self._acao = ultimas[0]

        # temporizadores de disparo único (não gastam nada parados)
        self._reavaliar = QTimer(self, singleShot=True, timeout=self._atualizar)
        self._tique = QTimer(self, interval=1000, timeout=self._tique_agenda)
        self._espera_agenda = QTimer(self, singleShot=True, timeout=self._recarregar_agenda)
        self._ler_temperatura = ler_temperatura
        self._termometro = QTimer(self, interval=30000, timeout=self._medir_temperatura)
        self._termometro.start()

        # animação da janela (crescer, encolher, trocar de monitor)
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._passo_anim)
        self._anim.finished.connect(self._fim_anim)
        self._de = self._para = None
        self._depois_anim = None
        self._tela = None
        self._escondida = False
        self._morph = None             # trocando formato/tamanho: {"de": (fmt, s), "r0", "r1"}
        self._morph_pendente = None
        self._v = 1.0                  # progresso da animação atual (0..1, com exagero)
        self.icone = None              # "Só um ícone no canto": hud/ilha/icone.py

        # arrastar (clique longo ou arrasto) x clique
        self._press = None             # posição global do botão apertado
        self._press_off = QPoint()
        self._arrastando = False
        self._segurou = False
        self._segurar = QTimer(self, singleShot=True, timeout=self._ao_segurar)
        self._fechou_central_em = 0.0
        self._salvar_depois = QTimer(self, singleShot=True, interval=600,
                                     timeout=lambda: dados.salvar_config(self.config))

        # translúcida com o mouse em cima
        self._hover = 1.0
        self._anim_hover = QVariantAnimation(self, duration=180)
        self._anim_hover.valueChanged.connect(self._passo_hover)

        self._sinal_estado.connect(self._ao_estado)
        self._sinal_volume.connect(self.modelo.volume)
        self._sinal_volume.connect(lambda v: self.icone.volume(v) if self.icone else None)
        self._sinal_humor.connect(self._ao_humor)
        self._sinal_fala.connect(self._ao_fala)
        self._sinal_acao.connect(self._ao_acao)
        self._sinal_widget.connect(self._ao_widget)
        self._sinal_agenda.connect(self._recarregar_agenda)
        self._sinal_amizade.connect(self._ao_amizade)
        self._sinal_alarme.connect(self._ao_alarme)
        self._sinal_tema.connect(self._ao_tema)
        self._sinal_some_tema.connect(self._ao_some_tema)
        self._sinal_lugar.connect(self._ao_lugar)
        self._sinal_forma.connect(self._ao_forma)

        self.musica = None
        if musica and self.config["mostrar"].get("musica", True):
            self.musica = Musica(self)
            self.musica.mudou.connect(self._ao_musica)
        self.tela_cheia = None
        if tela_cheia:
            try:
                self.tela_cheia = TelaCheia(self, barramento)
                self.tela_cheia.mudou.connect(lambda _e: self.posicionar())
            except Exception:
                log.warning("Sem D-Bus: a ilha não vai fugir da tela cheia.")
        # rede de segurança: escondida pela tela cheia, ela mesma pergunta de tempos em tempos
        # se já pode voltar (o aviso "Mudou" da extensão às vezes se perde depois das telas
        # pretas do Sair/Dormir, e aí a ilha nunca mais aparecia)
        self._conferir_volta = QTimer(self)
        self._conferir_volta.setInterval(CONFERIR_VOLTA_MS)
        self._conferir_volta.timeout.connect(self._perguntar_se_volta)

        try:
            from tempo import banco
            banco.ao_mudar(self._agenda_mudou)
            self._banco = banco
        except Exception:
            self._banco = None
        self._recarregar_agenda()

        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(lambda _t: self.posicionar())
            app.screenRemoved.connect(lambda _t: QTimer.singleShot(0, self.posicionar))

        self.modelo.definir("dormindo", imediato=True)
        self.posicionar(animar=False)

    # ------------------------------------------------------------------ API (qualquer thread)
    def estado(self, nome: str):
        self._sinal_estado.emit(str(nome))

    def volume(self, valor: float):
        self._sinal_volume.emit(float(valor))

    def humor(self, nome: str, segundos: float = HUMOR_S):
        self._sinal_humor.emit(str(nome), float(segundos))

    def fala(self, texto: str):
        self._sinal_fala.emit(str(texto or ""))

    def acao(self, texto: str):
        if texto:
            self._sinal_acao.emit(str(texto))

    def widget(self, principal: str, secundario: str = ""):
        """Linha fixa e discreta para quando a ilha está quieta (plugin Widgets da ilha):
        aparece no lugar do "Atlas" cinza, sem crescer a ilha. "" = some."""
        self._sinal_widget.emit(str(principal or ""), str(secundario or ""))

    def amizade(self, texto: str, festa: bool = False):
        """Ganho de amizade: "+1 amizade" rapidinho; festa (subiu de nível, conquista) = muito feliz."""
        if texto:
            self._sinal_amizade.emit(str(texto), bool(festa))

    def esconder_pelo_tema(self, sumir: bool):
        """Um tema com outro visual (o Jarvis usa o orbe): a ilha e o ícone somem."""
        self._sinal_some_tema.emit(bool(sumir))

    def tema(self, nome: str):
        """"vermelho" = modo estudo (Ultron): gotinha vermelha e séria; "" = normal."""
        self._sinal_tema.emit(str(nome or ""))

    def alarme(self, texto: str | None, palmas: bool = False):
        """Timer/alarme tocando (texto) ou parou (None)."""
        self._sinal_alarme.emit(str(texto or ""), bool(palmas))

    def mover_para(self, lugar: str, monitor: str = ""):
        """Leva a ilha para um lugar fixo (dados.LUGARES menos "livre"); monitor: "" = o atual,
        "outro" = o próximo monitor, ou o nome do monitor. lugar "" = mesmo lugar."""
        self._sinal_lugar.emit(str(lugar or ""), str(monitor or ""))

    def mudar_formato(self, formato: str = "", escala: float = 0.0):
        """formato "" = mantém; escala 0 = mantém."""
        self._sinal_forma.emit(str(formato or ""), float(escala or 0.0))

    def _agenda_mudou(self):
        self._sinal_agenda.emit()          # vem da thread de quem mexeu no banco

    # ------------------------------------------------------------------ eventos (thread da tela)
    @Slot(str)
    def _ao_estado(self, nome):
        if nome == self._estado:
            return
        if nome == "dormindo":
            self._dormiu_em = time.time()
            self._frase = ""
        if nome != "falando":
            self.modelo.falando(False)
        if nome in ("ouvindo",):
            self._frase = ""
        self._estado = nome
        self.modelo.agitar({"ouvindo": 0.7, "falando": 1.0, "pensando": 0.45}.get(nome, 0.0))
        self._atualizar()
        if self.aparece != "sempre":       # acordou/dormiu: a ilha ou o ícone aparece ou some
            self._ajustar_icone()
            self.posicionar()

    @Slot(str, float)
    def _ao_humor(self, nome, segundos):
        self._humor = (normalizar_nome(nome), time.time() + max(1.0, segundos))
        self._atualizar()

    @Slot(str, bool)
    def _ao_amizade(self, texto, festa):
        agora = time.time()
        self._amizade = (texto, agora + (DESTAQUE_S + 2 if festa else AMIZADE_S))
        if festa:                               # só a festa faz a ilha crescer e o boneco vibrar
            self._humor = ("muito_feliz", agora + 6.0)
            self._destaque_ate = agora + DESTAQUE_S
        self._atualizar()

    @Slot(bool)
    def _ao_some_tema(self, sumir):
        self._some_pelo_tema = sumir
        self._ajustar_icone()
        self.posicionar()

    @Slot(str)
    def _ao_tema(self, nome):
        self._tema = nome
        self._atualizar()

    @Slot(str, bool)
    def _ao_alarme(self, texto, palmas):
        self._alarme = (" ".join(texto.split()), palmas)
        self._atualizar()
        if self.aparece == "conversa":
            self.posicionar()

    @Slot(str)
    def _ao_fala(self, texto):
        self._frase = " ".join(texto.split())
        self._destaque_ate = time.time() + DESTAQUE_S
        self._atualizar()

    @Slot(str)
    def _ao_acao(self, texto):
        self._acao = (texto, time.time())
        self._destaque_ate = time.time() + DESTAQUE_S
        self._atualizar()

    @Slot(str, str)
    def _ao_widget(self, principal, secundario):
        if (principal, secundario) != self._widget:
            self._widget = (principal, secundario)
            self._atualizar()

    @Slot(object)
    def _ao_musica(self, m):
        antes = dados.texto_musica(self._musica)
        self._musica = m
        if m and m.get("status") == "Playing" and dados.texto_musica(m) != antes:
            self._destaque_ate = time.time() + DESTAQUE_S
        self._atualizar()

    def _medir_temperatura(self):
        graus = self._ler_temperatura()
        quente = graus is not None and graus >= QUENTE
        if quente != self._quente:
            self._quente = quente
            self._atualizar()

    # ------------------------------------------------------------------ agenda
    def _recarregar_agenda(self):
        self._tique.stop()
        self._espera_agenda.stop()
        self._proximo = None
        if self._banco is None or not self.config["mostrar"].get("timers", True):
            self._atualizar()
            return
        try:
            eventos = [e for e in self._banco.pendentes() if e["tipo"] in ("timer", "alarme")]
        except Exception:
            eventos = []
        if eventos:
            ev = eventos[0]
            falta = ev["quando"] - time.time()
            if falta <= 3600:
                self._proximo = ev
                self._tique.start()
            else:                           # acorda quando faltar 1 hora (limite do QTimer)
                self._espera_agenda.start(int(min(falta - 3599, 86400) * 1000))
        self._atualizar()

    def _tique_agenda(self):
        if self._proximo and self._proximo["quando"] - time.time() < -2:
            self._recarregar_agenda()        # já tocou (o agendador avisa pelo banco também)
            return
        self.update(self._area_texto().toAlignedRect())

    # ------------------------------------------------------------------ conteúdo
    def conteudo(self) -> tuple:
        """(linha principal, linha de baixo, cor da principal) segundo a prioridade."""
        agora = time.time()
        mostrar = self.config["mostrar"]
        branco, cinza = QColor(245, 245, 245), QColor(150, 150, 155)
        amizade = self._amizade[0] if agora < self._amizade[1] else ""
        if self._alarme[0]:
            dica = "bata 3 palmas para parar" if self._alarme[1] else "clique aqui para parar"
            return "⏰  " + self._alarme[0], dica, QColor(255, 176, 64)
        if mostrar.get("estado", True) and self._estado != "dormindo":
            if self._estado == "falando" and self._frase:
                return self._frase, amizade, branco
            return TEXTO_ESTADO.get(self._estado, ""), amizade, branco
        if amizade:
            return amizade, "", QColor(255, 182, 213)
        texto_acao, quando = self._acao
        if mostrar.get("acoes", True) and texto_acao and agora - quando < ACAO_RECENTE_S:
            return texto_acao, "", branco
        m = self._musica
        if mostrar.get("musica", True) and m and m.get("status") == "Playing":
            return "♪  " + m["titulo"], m.get("artista") or m.get("player") or "", branco
        if self._widget[0]:
            return self._widget[0], self._widget[1], QColor(200, 200, 206)
        if mostrar.get("acoes", True) and texto_acao:
            return texto_acao, "", cinza
        if mostrar.get("musica", True) and m:
            return "♪  " + m["titulo"], "pausado", cinza
        return "Atlas", "", cinza

    def expressao(self) -> str:
        agora = time.time()
        nome, ate = self._humor
        if nome and agora < ate:
            return nome
        if self._estado != "dormindo":
            nome = ROSTO_ESTADO.get(self._estado, "neutro")
            if self._tema == "vermelho" and nome in ("neutro", "ouvindo", "falando"):
                return "serio"                # modo Ultron: cara séria
            return nome
        if self._quente:
            return "cansado"
        if agora - self._dormiu_em < ACORDADO_S:
            return "neutro"
        return "dormindo"

    def _atualizar(self):
        """Recalcula rosto, tamanho e texto; agenda a próxima reavaliação (disparo único)."""
        agora = time.time()
        self.modelo.definir(self.expressao())
        self.modelo.falando(self._estado == "falando")
        prazos = [self._humor[1], self._dormiu_em + ACORDADO_S, self._destaque_ate,
                  self._acao[1] + ACAO_RECENTE_S, self._amizade[1]]
        futuros = [p for p in prazos if p > agora]
        if futuros:
            self._reavaliar.start(int((min(futuros) - agora) * 1000) + 50)
        grande = (self._estado == "falando" and bool(self._frase)) or agora < self._destaque_ate \
            or bool(self._alarme[0])
        if grande != self._grande:
            self._grande = grande
            self.posicionar()
        if self.formato == "carinha":
            self._atualizar_mascara()        # a legenda pode ter ganhado uma 2ª linha
        self.update()

    # ------------------------------------------------------------------ posição e animação
    def tela_preferida(self):
        telas = QGuiApplication.screens()
        nome = self.config.get("monitor") or ""
        for t in telas:
            if t.name() == nome:
                return t
        return QGuiApplication.primaryScreen() or (telas[0] if telas else None)

    @property
    def aparece(self) -> str:
        """sempre | conversa (some dormindo) | icone (nunca aparece; só o ícone do canto)."""
        modo = self.config.get("aparece", "sempre")
        return modo if modo in dados.APARECE else "sempre"

    def escondida_pela_escolha(self) -> bool:
        """A pessoa escolheu não ver a ilha agora (não é por causa de tela cheia)."""
        if self._some_pelo_tema:
            return True
        if self.aparece == "icone":
            return True
        if self.aparece == "conversa":
            parado = self._estado in ("dormindo", "mudo")
            return parado and not self._alarme[0]          # alarme tocando: aparece
        return False

    def mudar_aparece(self, modo: str):
        """Troca o "quando ela aparece" na hora (Ajustes, configurador)."""
        if modo not in dados.APARECE:
            return
        self.config["aparece"] = modo
        self._ajustar_icone()
        self.posicionar()

    def _ajustar_icone(self):
        if self.aparece == "icone" and not self._some_pelo_tema:
            if self.icone is None:
                from hud.ilha.icone import IconeEstado
                self.icone = IconeEstado(self.tela_preferida())
            self.icone.mudar(self._estado, self.tela_preferida())
        elif self.icone is not None:
            self.icone.fechar()
            self.icone = None

    def tela_destino(self):
        """Tela onde a ilha deve estar (None = esconder: tudo em tela cheia ou a escolha da
        pessoa: só quando conversa ou só o ícone)."""
        if self.escondida_pela_escolha():
            return None
        telas = QGuiApplication.screens()
        preferida = self.tela_preferida()
        if not self.config.get("fugir_tela_cheia", True) or self.tela_cheia is None:
            return preferida
        if _tela_preta_do_atlas():           # "vou sair"/"vou dormir": a ilha fica à vista
            return preferida
        livres = telas_livres(telas, self.tela_cheia.estado)
        if preferida in livres:
            return preferida
        return livres[0] if livres else None

    @property
    def formato(self) -> str:
        return self.config.get("formato", "pilula")

    @property
    def escala(self) -> float:
        return float(self.config.get("escala", 1.0))

    def posicao(self, tela) -> dict:
        """{"lugar", ...} salvo para esse monitor (padrão: em cima, no meio)."""
        return (self.config.get("posicoes") or {}).get(tela.name() if tela else "") or {"lugar": "topo"}

    def _ret(self, tela, presente: bool = True) -> QRectF:
        w, h = tamanho(self.formato, self.escala, self._grande)
        g = tela.geometry()
        r, (hx, vy) = ret_na_tela(g, self.posicao(tela), w, h, self.config.get("deslocamento", 36))
        if presente:
            return r
        pw, ph = w * 0.3, h * 0.5            # encolhida, um pouco para fora da tela
        x = r.left() if hx < 0 else (r.right() - pw if hx > 0 else r.center().x() - pw / 2)
        y = r.top() - 14 if vy < 0 else r.bottom() - ph + 14
        return QRectF(x, y, pw, ph)

    def posicionar(self, animar: bool = True):
        destino = self.tela_destino()
        if destino is None:
            if not self._escondida:
                if self.escondida_pela_escolha():
                    log.info("ilha: escondida (aparece: %s)", self.aparece)
                else:
                    log.info("ilha: escondida (tela cheia em todos os monitores livres: %s)",
                             _resumo_tela_cheia(self.tela_cheia))
            if not self._escondida and self.isVisible():
                self._animar(self._ret(self._tela or self.tela_preferida(), False), 0.0,
                             QEasingCurve.InCubic, 260, depois=self._esconder)
            self._escondida = True
            if self.tela_cheia is not None and not self._conferir_volta.isActive() \
                    and not self.escondida_pela_escolha():
                self._conferir_volta.start()
            return
        if self._escondida or not self.isVisible() or not animar:
            if self._escondida or not self.isVisible():
                log.info("ilha: aparecendo em %s (%s)", destino.name(),
                         self.posicao(destino).get("lugar", "?"))
            self._escondida = False
            self._conferir_volta.stop()
            self.modelo.pausar(False)
            self._tela = destino
            if animar:
                self._aplicar(self._ret(destino, False), 0.0)
                self.show()
                self._animar(self._ret(destino), 1.0, QEasingCurve.OutBack, 480)
            else:
                self._aplicar(self._ret(destino), 1.0)
                self.show()
            return
        if destino is not self._tela:         # troca de monitor: some num, aparece no outro
            antigo = self._tela
            self._tela = destino

            def aparecer():
                self._aplicar(self._ret(destino, False), 0.0)
                self._animar(self._ret(destino), 1.0, QEasingCurve.OutBack, 480)
            self._morph_pendente = None
            self._animar(self._ret(antigo, False), 0.0, QEasingCurve.InCubic, 260, depois=aparecer)
            return
        if self._morph_pendente is not None:  # trocou formato/tamanho: layout vai junto
            self._animar(self._ret(destino), 1.0, QEasingCurve.OutCubic, 420)
            return
        self._animar(self._ret(destino), 1.0, QEasingCurve.OutBack if self._grande
                     else QEasingCurve.InOutCubic, 380)

    def _animar(self, ret: QRectF, alpha: float, curva, ms: int, depois=None):
        self._anim.stop()
        self._de = (QRectF(self.geometry()), self._alpha)
        self._para = (ret, alpha)
        self._depois_anim = depois
        self._morph = None
        if self._morph_pendente is not None and self.isVisible():
            self._morph = {"de": self._morph_pendente, "r0": QRectF(self.geometry()),
                           "r1": QRectF(ret)}
        self._morph_pendente = None
        self._atualizar_mascara()
        c = QEasingCurve(curva)
        if curva == QEasingCurve.OutBack:
            c.setOvershoot(0.9)                # balancinho discreto
        self._anim.setEasingCurve(c)
        self._anim.setDuration(ms)
        self._v = 0.0
        self._anim.start()

    def _passo_anim(self, v):
        if self._de is None:
            return
        self._v = float(v)
        (r0, a0), (r1, a1) = self._de, self._para
        r = QRectF(r0.x() + (r1.x() - r0.x()) * v, r0.y() + (r1.y() - r0.y()) * v,
                   max(8.0, r0.width() + (r1.width() - r0.width()) * v),
                   max(8.0, r0.height() + (r1.height() - r0.height()) * v))
        self._aplicar(r, max(0.0, min(1.0, a0 + (a1 - a0) * v)))

    def _fim_anim(self):
        self._v = 1.0
        if self._morph is not None:
            self._morph = None
            self._atualizar_mascara()
            self.update()
        depois, self._depois_anim = self._depois_anim, None
        if depois:
            depois()

    def _aplicar(self, ret: QRectF, alpha: float):
        self._alpha = alpha
        self.setGeometry(ret.toRect())
        self.update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._atualizar_mascara()

    def _atualizar_mascara(self):
        """Na carinha não há caixa: o vazio em volta do rosto deixa o clique passar."""
        if self.formato == "carinha" and self._morph is None and not self._arrastando:
            w, h = self.width(), self.height()
            s = self.escala
            lh = round(40 * s) if self.conteudo()[1] else round(28 * s)
            rw = min(w, round((h - lh) * 1.25))
            regiao = QRegion(QRect((w - rw) // 2, 0, rw, max(1, h - lh))) | QRegion(0, h - lh, w, lh)
            if self._proximo:
                regiao |= QRegion(w - round(70 * s), 0, round(70 * s), round(24 * s))
            self.setMask(regiao)
        elif not self.mask().isEmpty():
            self.clearMask()

    def _esconder(self):
        self.hide()
        self.modelo.pausar(True)
        self.fechar_central()

    def _perguntar_se_volta(self):
        if not self._escondida or self.tela_cheia is None:
            self._conferir_volta.stop()
            return
        self.tela_cheia.perguntar()          # a resposta passa por mudou -> posicionar

    # ------------------------------------------------------------------ desenho
    def _layout_atual(self, principal: str = "", secundario: str = "") -> dict:
        return layout(self.formato, self.width(), self.height(), self.escala, principal, secundario)

    def _area_rosto(self) -> QRectF:
        return self._layout_atual()["rosto"]

    def _area_texto(self) -> QRectF:
        if self.formato == "carinha":
            return QRectF(self.rect())          # a legenda muda de largura com o texto
        return self._layout_atual()["texto"]

    def _redesenhar_rosto(self):
        if self._morph is not None:
            return                               # a animação de formato já redesenha tudo
        self.update(self._area_rosto().toAlignedRect().adjusted(-2, -2, 2, 2))

    def _layouts(self, principal: str, secundario: str) -> list:
        """[(layout, formato, escala, opacidade do texto)]: um só parada; dois trocando de formato
        (o de antes some e o novo aparece, com caixa e rosto indo de um lugar para o outro)."""
        if self._morph is None:
            return [(self._layout_atual(principal, secundario), self.formato, self.escala, 1.0)]
        v = max(0.0, min(1.0, self._v))
        (fmt0, s0), r0, r1 = self._morph["de"], self._morph["r0"], self._morph["r1"]
        aqui = QPointF(self.geometry().topLeft())
        l0 = layout(fmt0, r0.width(), r0.height(), s0, principal, secundario)
        l1 = layout(self.formato, r1.width(), r1.height(), self.escala, principal, secundario)
        for lay, r in ((l0, r0), (l1, r1)):
            d = r.topLeft() - aqui
            for k in ("caixa", "rosto", "texto"):
                lay[k] = lay[k].translated(d)
        meio = {"caixa": _lerp_ret(l0["caixa"], l1["caixa"], v),
                "raio": _lerp(l0["raio"], l1["raio"], v),
                "rosto": _lerp_ret(l0["rosto"], l1["rosto"], v)}
        return [(dict(l0, **meio), fmt0, s0, 1.0 - v), (dict(l1, **meio), self.formato, self.escala, v)]

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        opac = self._alpha * self._hover
        p.setOpacity(opac)
        principal, secundario, cor = self.conteudo()
        camadas = self._layouts(principal, secundario)
        lay = camadas[-1][0]
        caixa = lay["caixa"].adjusted(0.5, 0.5, -0.5, -0.5)
        raio = min(lay["raio"], caixa.height() / 2)
        forma = QPainterPath()
        forma.addRoundedRect(caixa, raio, raio)
        p.fillPath(forma, QColor(0, 0, 0, 215 if self.formato == "carinha" and self._morph is None else 255))
        vermelho = self._tema == "vermelho"
        p.setPen(QColor(232, 40, 60, 200) if vermelho else QColor(255, 255, 255, 22))
        if self._segurou or self._arrastando:
            p.setPen(QColor(255, 255, 255, 120))      # pegou: contorno acende
        p.drawPath(forma)
        if self.formato != "carinha" and self._morph is None:
            p.setClipPath(forma)

        if self.width() > 40 * min(1.0, self.escala) and self._alpha > 0.05:
            desenhar(p, lay["rosto"], self.modelo.quadro(), opacidade=opac,
                     tinta=QColor(240, 52, 70) if vermelho else None)
            for l, fmt, s, o in camadas:
                if o > 0.02:
                    p.setOpacity(opac * o)
                    self._desenhar_texto(p, l, fmt, s, principal, secundario, cor)
        p.end()

    def _chip(self, p: QPainter, s: float, direita: float, meio_y: float) -> float:
        """Contagem do timer/alarme: pílula laranja/cinza. Devolve a borda esquerda."""
        falta = self._proximo["quando"] - time.time()
        texto = ("⏰ " if self._proximo["tipo"] == "alarme" else "⏱ ") + dados.contagem(falta)
        f = QFont()
        f.setPixelSize(max(7, round(12 * s)))
        f.setBold(True)
        p.setFont(f)
        cw = QFontMetricsF(f).horizontalAdvance(texto) + 16 * s
        ch = 22 * s
        r = QRectF(direita - cw, meio_y - ch / 2, cw, ch)
        caminho = QPainterPath()
        caminho.addRoundedRect(r, ch / 2, ch / 2)
        p.fillPath(caminho, QColor(255, 159, 67) if falta < 60 else QColor(38, 38, 42))
        p.setPen(QColor(0, 0, 0) if falta < 60 else QColor(240, 240, 240))
        p.drawText(r, Qt.AlignCenter, texto)
        return r.left()

    def _desenhar_texto(self, p: QPainter, lay: dict, formato: str, s: float,
                        principal: str, secundario: str, cor: QColor):
        area = QRectF(lay["texto"])
        f1, f2 = _fontes(formato, s)
        fm1, fm2 = QFontMetricsF(f1), QFontMetricsF(f2)
        cinza = QColor(140, 140, 146)
        modo = lay["modo"]

        if modo == "legenda":                          # carinha: legenda curtinha embaixo
            if self._proximo:
                self._chip(p, s * 0.85, self.width() - 2, 12 * s)
            largura = max(10.0, area.width())
            h = fm1.height() + (fm2.height() if secundario else 0)
            topo = area.top() + (area.height() - h) / 2
            p.setFont(f1)
            p.setPen(cor)
            p.drawText(QRectF(area.left(), topo, largura, fm1.height()), Qt.AlignCenter,
                       fm1.elidedText(principal, Qt.ElideRight, largura))
            if secundario:
                p.setFont(f2)
                p.setPen(cinza)
                p.drawText(QRectF(area.left(), topo + fm1.height(), largura, fm2.height()),
                           Qt.AlignCenter, fm2.elidedText(secundario, Qt.ElideRight, largura))
            return

        if modo == "duas":                             # quadradinha: até 2 linhas + rodapé
            largura = max(10.0, area.width())
            linhas = quebrar(principal, fm1, largura, 2)
            rodape = bool(secundario) or bool(self._proximo)
            h = len(linhas) * fm1.height() + (max(fm2.height(), 22 * s) + 2 * s if rodape else 0)
            y = area.top() + (area.height() - h) / 2
            p.setFont(f1)
            p.setPen(cor)
            for l in linhas:
                p.drawText(QRectF(area.left(), y, largura, fm1.height()),
                           Qt.AlignLeft | Qt.AlignVCenter, l)
                y += fm1.height()
            if rodape:
                y += 2 * s
                linha_h = max(fm2.height(), 22 * s)
                esquerda = area.right()
                if self._proximo:
                    esquerda = self._chip(p, s, area.right(), y + linha_h / 2) - 6 * s
                if secundario:
                    p.setFont(f2)
                    p.setPen(cinza)
                    w2 = max(10.0, esquerda - area.left())
                    p.drawText(QRectF(area.left(), y, w2, linha_h), Qt.AlignLeft | Qt.AlignVCenter,
                               fm2.elidedText(secundario, Qt.ElideRight, w2))
            return

        # pílula: uma linha (ou principal + secundária pequenininha) e o timer à direita
        if self._proximo:
            area.setRight(self._chip(p, s, area.right(), area.center().y()) - 8 * s)
        largura = max(10.0, area.width())
        principal = fm1.elidedText(principal, Qt.ElideRight, largura)
        p.setPen(cor)
        p.setFont(f1)
        if secundario:
            h = fm1.height() + fm2.height()
            topo = area.top() + (area.height() - h) / 2
            p.drawText(QRectF(area.left(), topo, largura, fm1.height()),
                       Qt.AlignLeft | Qt.AlignVCenter, principal)
            p.setFont(f2)
            p.setPen(cinza)
            p.drawText(QRectF(area.left(), topo + fm1.height(), largura, fm2.height()),
                       Qt.AlignLeft | Qt.AlignVCenter,
                       fm2.elidedText(secundario, Qt.ElideRight, largura))
        else:
            p.drawText(QRectF(area.left(), area.top(), largura, area.height()),
                       Qt.AlignLeft | Qt.AlignVCenter, principal)

    # ------------------------------------------------------------------ mouse: clique, arrasto, rodinha
    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        self._press = ev.globalPosition().toPoint()
        self._press_off = self._press - self.geometry().topLeft()
        self._arrastando = self._segurou = False
        self._definir_hover(1.0, animar=False)    # clicou: volta a ficar opaca
        self._segurar.start(SEGURAR_MS)

    def mouseMoveEvent(self, ev):
        if self._press is None:
            return
        gp = ev.globalPosition().toPoint()
        if not self._arrastando and (self._segurou
                                     or (gp - self._press).manhattanLength() >= ARRASTO_PX):
            self._comecar_arrasto()
        if self._arrastando:
            tela = QGuiApplication.screenAt(gp) or self.screen() or self.tela_preferida()
            r = QRectF(QPointF(gp - self._press_off), self.size().toSizeF())
            if tela is not None:
                r = limitar(tela.geometry(), r)
            self.move(r.topLeft().toPoint())

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.LeftButton or self._press is None:
            return
        self._segurar.stop()
        gp = ev.globalPosition().toPoint()
        pegou = self._arrastando or self._segurou
        self._press = None
        if pegou:
            self._soltar(gp)
        else:
            self._clique()

    def _ao_segurar(self):
        """Segurou parado ~0,4 s: pegou a ilha (o contorno acende); soltar sem mexer não é clique."""
        if self._press is None:
            return
        self._segurou = True
        self._comecar_arrasto()

    def _comecar_arrasto(self):
        if self._arrastando:
            return
        self._arrastando = True
        self._segurar.stop()
        self._anim.stop()
        self._morph = None
        self._de = None
        self._alpha = 1.0
        self._definir_hover(1.0, animar=False)
        self.fechar_central()
        self.setCursor(Qt.ClosedHandCursor)
        self._atualizar_mascara()
        self.update()

    def _soltar(self, gp: QPoint):
        """Soltou: encaixa no lugar fixo mais perto (ímã) ou fica livre; salva por monitor."""
        self._arrastando = self._segurou = False
        self.setCursor(Qt.PointingHandCursor)
        tela = QGuiApplication.screenAt(gp) or self.screen() or self.tela_preferida()
        if tela is None:
            return
        pos = encaixar(tela.geometry(), QRectF(self.geometry()), self.config.get("deslocamento", 36))
        self.config.setdefault("posicoes", {})[tela.name()] = pos
        self.config["monitor"] = tela.name()
        dados.salvar_config(self.config)
        self._tela = tela
        self._animar(self._ret(tela), 1.0, QEasingCurve.OutCubic, 280)
        log.info("Ilha solta em %s: %s", tela.name(), pos)

    def _clique(self):
        if self._alarme[0]:
            if not self._alarme[1]:
                self.parar_alarme.emit()      # timer: o clique para o som
            return                            # despertador: só com as palmas
        if time.monotonic() - self._fechou_central_em < 0.35:
            return                            # este clique foi o que fechou a central
        self.alternar_central()

    def wheelEvent(self, ev):
        """Ctrl + rodinha em cima da ilha: tamanho (salva meio segundo depois de parar)."""
        if not ev.modifiers() & Qt.ControlModifier:
            ev.ignore()
            return
        passos = ev.angleDelta().y() / 120
        nova = dados.limitar_escala(self.escala + 0.1 * passos)
        if nova != self.escala:
            antes = (self.formato, self.escala)
            self.config["escala"] = nova
            self._morph_pendente = antes
            self.posicionar()
            self._salvar_depois.start()
        ev.accept()

    def enterEvent(self, ev):
        if self.config.get("transparente_mouse", True) and self._press is None and self.central is None:
            self._definir_hover(OPACIDADE_MOUSE)
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._definir_hover(1.0)
        super().leaveEvent(ev)

    def _definir_hover(self, alvo: float, animar: bool = True):
        self._anim_hover.stop()
        if not animar or not self.isVisible():
            self._hover = alvo
            self.update()
            return
        self._anim_hover.setStartValue(self._hover)
        self._anim_hover.setEndValue(alvo)
        self._anim_hover.start()

    def _passo_hover(self, v):
        self._hover = float(v)
        self.update()

    # ------------------------------------------------------------------ voz: lugar e formato
    @Slot(str, str)
    def _ao_lugar(self, lugar, monitor):
        telas = QGuiApplication.screens()
        atual = self._tela or self.tela_preferida()
        tela = atual
        if monitor == "outro" and len(telas) > 1 and atual in telas:
            tela = telas[(telas.index(atual) + 1) % len(telas)]
        elif monitor and monitor != "outro":
            tela = next((t for t in telas if t.name() == monitor), atual)
        if tela is None:
            return
        posicoes = self.config.setdefault("posicoes", {})
        if lugar in ALINHAMENTO:
            posicoes[tela.name()] = {"lugar": lugar}
        elif tela is not atual and tela.name() not in posicoes and atual is not None:
            posicoes[tela.name()] = dict(self.posicao(atual))   # leva o mesmo lugar junto
        self.config["monitor"] = tela.name()
        dados.salvar_config(self.config)
        self.posicionar()

    @Slot(str, float)
    def _ao_forma(self, formato, escala):
        antes = (self.formato, self.escala)
        if formato in dados.FORMATOS:
            self.config["formato"] = formato
        if escala:
            self.config["escala"] = dados.limitar_escala(escala)
        if (self.formato, self.escala) == antes:
            return
        dados.salvar_config(self.config)
        self._morph_pendente = antes
        self.posicionar()

    # ------------------------------------------------------------------ central
    def alternar_central(self):
        if self.central is not None:
            self.fechar_central()
            return
        from hud.ilha.central import Central
        self.central = Central(self)
        self.central.destroyed.connect(self._central_fechou)
        self.central.abrir()

    def fechar_central(self):
        if self.central is not None:
            self.central.close()

    def _central_fechou(self, *_):
        self.central = None
        self._fechou_central_em = time.monotonic()

    # ------------------------------------------------------------------ ajustes
    def aplicar_config(self, cfg: dict):
        """A central mudou o ilha.json (formato/tamanho novos animam a troca)."""
        tinha_musica = self.config["mostrar"].get("musica", True)
        antes = (self.formato, self.escala)
        self.config = cfg
        if (self.formato, self.escala) != antes:
            self._morph_pendente = antes
        if cfg["mostrar"].get("musica", True) and not tinha_musica and self.musica is None:
            self.musica = Musica(self)
            self.musica.mudou.connect(self._ao_musica)
        self._recarregar_agenda()
        self.posicionar()

    def fechar(self):
        """Desliga tudo (o teste usa)."""
        global _ilha
        if self._banco is not None:
            self._banco.sair_de_ao_mudar(self._agenda_mudou)
        if self.musica is not None:
            self.musica.parar()
        self.fechar_central()
        if self.icone is not None:
            self.icone.fechar()
            self.icone = None
        self.modelo.pausar(True)
        self._termometro.stop()
        self._tique.stop()
        if _ilha is self:
            _ilha = None
        self.close()
