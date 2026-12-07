"""Controle da saída e da chegada: tela preta, 3 palmas, animação, "bem-vindo".

Estados:
  em_casa   normal; as palmas não valem
  fora      tela preta em todos os monitores (depois do "vou sair"); 3 palmas = chegada
  chegando  animação rodando (a música não pode acordar o Atlas nem contar palmas)

A tela preta é um QWidget simples, aqui mesmo (CPU zero). A animação roda num processo
separado (hud/chegada/processo.py), que leva junto todos os processos do QtWebEngine
quando termina. A música é tocada daqui (ffplay), começando no instante que o processo
combinou com as janelas.

sair(), voltar() e chegar() podem ser chamados de qualquer thread: mudam o estado na hora
e pedem à thread da tela (por sinais) para abrir/fechar as coisas.
Ganchos que o núcleo preenche:
  ao_bem_vindo(texto)   a Thalita fala (perto do fim da animação)
  ao_tecla()            Home/Esc numa das janelas (padrão: voltar sem animação)
  ao_terminar()         a animação acabou e tudo foi fechado
  ao_acordar()          3 palmas na tela da noite: a animação vai começar (notícias: buscar já)
  ao_fim_acordar()      essa animação acabou inteira (notícias: mostrar os cartões)
"""
import json
import logging
import os
import sys
import threading
import time
from typing import Optional

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from config import ajustes

log = logging.getLogger("atlas.chegada")

_controle: Optional["ControleChegada"] = None
FALAR_ANTES_DO_FIM = 3.0      # segundos: a Thalita fala enquanto "SISTEMAS ONLINE" está na tela
FOLGA_PROCESSO = 20.0         # segundos além da duração antes de desistir do processo


def monitores_dormindo(dormir: bool):
    """Desliga a luz dos monitores (modo espera do GNOME/Mutter) ou acende de novo.
    Mexer no mouse/teclado também acende (o próprio GNOME faz isso)."""
    import subprocess
    try:
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.DisplayConfig",
                        "--object-path", "/org/gnome/Mutter/DisplayConfig", "--method",
                        "org.freedesktop.DBus.Properties.Set", "org.gnome.Mutter.DisplayConfig",
                        "PowerSaveMode", f"<int32 {3 if dormir else 0}>"],
                       capture_output=True, timeout=5)
    except Exception:
        log.warning("Não consegui %s os monitores.", "apagar" if dormir else "acender")


def controle() -> Optional["ControleChegada"]:
    return _controle


class ControleChegada(QObject):
    _sinal_sair = Signal()
    _sinal_chegar = Signal(dict)
    _sinal_fechar = Signal()

    def __init__(self, duracao: float = None, parent=None):
        super().__init__(parent)
        global _controle
        _controle = self
        self.duracao = float(duracao or ajustes.CHEGADA_DURACAO)
        self.estado = "em_casa"
        self.saiu_em: Optional[float] = None
        self.telas = []                 # TelaPreta, uma por monitor
        self.processo: Optional[QProcess] = None
        self.musica = None
        self.arquivo_musica = None
        self.inicio_musica = 0.0
        self.pasta_sons = ajustes.SONS     # onde procurar chegada.mp3 / chegada.json (teste: temporária)
        self.quadros = None             # pasta: o processo salva quadros (só no teste)
        self.mudo = False               # teste: não toca música nem whoosh
        self.ao_bem_vindo = lambda texto: None
        self.ao_tecla = lambda: self.voltar("tecla")
        self.ao_terminar = lambda: None
        self.ao_acordar = lambda: None   # 3 palmas na tela da noite: a animação vai começar
        self.ao_fim_acordar = lambda: None   # e acabou inteira (as notícias entram aqui)
        self._acordando = False
        self._trava = threading.Lock()
        self._timers = []
        self._sinal_sair.connect(self._mostrar_preta)
        self._sinal_chegar.connect(self._comecar_chegada)
        self._sinal_fechar.connect(self._fechar_tudo)

    # ------------------------------------------------------------ qualquer thread
    @property
    def fora_de_casa(self) -> bool:
        return self.estado != "em_casa"

    @property
    def esperando_palmas(self) -> bool:
        return self.estado == "fora"

    @property
    def de_noite(self) -> bool:
        """Protocolo Dormir: tela preta em todos os monitores; 3 palmas/Home/"Ei, Atlas" desfazem."""
        return self.estado == "noite"

    @property
    def animando(self) -> bool:
        return self.estado == "chegando"

    def _mudar(self, estado):
        log.info("chegada: %s → %s", self.estado, estado)
        self.estado = estado

    def sair(self) -> bool:
        """'Vou sair': tela preta e palmas ligadas. False se já estava fora."""
        with self._trava:
            if self.estado != "em_casa":
                return False
            self.saiu_em = time.time()
            self._mudar("fora")
        self._sinal_sair.emit()
        return True

    def dormir_tela(self) -> bool:
        """Boa noite: as mesmas telas pretas do "vou sair", mas as palmas só tiram a tela
        (sem animação nem música). Não usa o bloqueio do GNOME, que pede senha."""
        with self._trava:
            if self.estado != "em_casa":
                return False
            self.saiu_em = time.time()
            self._mudar("noite")
        self._sinal_sair.emit()
        return True

    def acordar_da_noite(self) -> bool:
        """3 palmas na tela da noite: a mesma animação da chegada (com a música)."""
        with self._trava:
            if self.estado != "noite":
                return False
            self._mudar("fora")
        ok = self.chegar()
        if ok:
            self._acordando = True
            try:            # já começa a buscar as notícias enquanto a animação roda
                self.ao_acordar()
            except Exception:
                log.exception("ao_acordar falhou")
        return ok

    def voltar(self, motivo: str = "") -> bool:
        """Desfaz a saída sem animação (Home, 'Ei, Atlas'); durante a animação, corta ela."""
        with self._trava:
            if self.estado == "em_casa":
                return False
            log.info("Voltou sem animação (%s).", motivo or "?")
            self._mudar("em_casa")
            self._acordando = False      # cortou a animação: sem notícias depois
        self._sinal_fechar.emit()
        return True

    def chegar(self, dados: Optional[dict] = None) -> bool:
        """3 palmas: começa a animação. Os dados e as batidas são lidos numa thread."""
        with self._trava:
            if self.estado != "fora":
                return False
            self._mudar("chegando")
        threading.Thread(target=self._preparar, args=(dados,), daemon=True, name="chegada-dados").start()
        return True

    def chegar_agora(self, dados: Optional[dict] = None) -> bool:
        """Chegada sem as palmas (protocolo "Cheguei em casa" do relógio): vale também sem o
        "vou sair" antes (aí as telas pretas nascem junto com a animação)."""
        with self._trava:
            if self.estado == "chegando":
                return False
            if self.estado == "em_casa":
                self.saiu_em = None
                self._mudar("fora")
        return self.chegar(dados)

    def _preparar(self, dados):
        from hud.chegada import som
        d = dict(dados) if dados else None
        if d is None:
            from hud.chegada.dados import coletar
            d = coletar(self.saiu_em, self.duracao, ajustes.nome_usuario())
        self.arquivo_musica = som.musica_escolhida(self.pasta_sons, ajustes.CHEGADA_MUSICA)
        self.inicio_musica = ajustes.CHEGADA_MUSICA_INICIO
        self.fade_musica = None
        batidas = None
        if self.arquivo_musica is not None:
            # começa no refrão: chegada.json manda; sem ele, o palpite do detector (guardado lá)
            cfg = som.configuracao_musica(self.arquivo_musica, ajustes.CHEGADA_MUSICA_INICIO, self.duracao)
            self.inicio_musica, self.duracao = cfg["inicio"], cfg["duracao"]
            self.fade_musica = cfg.get("fade")
            log.info("Música da chegada a partir de %.1f s, por %.0f s.", self.inicio_musica, self.duracao)
            try:   # batidas contadas a partir do ponto de início (o segundo 0 da animação)
                batidas = som.analisar_batidas(self.arquivo_musica, self.duracao, self.inicio_musica)
            except Exception as e:
                log.warning("Não analisei a música (%s): batida fixa.", e)
        d["batidas"] = batidas or som.batidas_fixas(self.duracao)
        d["duracao"] = self.duracao
        self._sinal_chegar.emit(d)

    # ------------------------------------------------------------ thread da tela
    def _depois(self, segundos: float, funcao):
        t = QTimer(self)
        t.setSingleShot(True)
        t.timeout.connect(funcao)
        t.start(max(0, int(segundos * 1000)))
        self._timers.append(t)

    def _criar_pretas(self):
        from hud.chegada.janelas import TelaPreta
        for tela in QGuiApplication.screens():
            t = TelaPreta(tela)
            t.clique_sai = self.estado == "noite"
            t.tecla.connect(self._tecla)
            t.mostrar()
            self.telas.append(t)

    @Slot()
    def _mostrar_preta(self):
        if self.estado not in ("fora", "noite") or self.telas:
            return
        self._criar_pretas()
        if self.estado == "noite" and not self.mudo:      # o mais preto possível: luz desligada
            self._depois(3.0, lambda: self.estado == "noite" and monitores_dormindo(True))
        log.info("Tela preta ligada (%d monitor%s).", len(self.telas), "" if len(self.telas) == 1 else "es")

    @Slot(dict)
    def _comecar_chegada(self, dados):
        if self.estado != "chegando" or self.processo is not None:
            return
        if not self.telas:                  # ./atlas.sh chegada: sem saída antes
            self._criar_pretas()
        elif not self.mudo:
            monitores_dormindo(False)       # vindo da tela da noite: acende os monitores
        p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        raiz = str(ajustes.RAIZ)
        env.insert("PYTHONPATH", raiz + os.pathsep + env.value("PYTHONPATH", ""))
        env.insert("QT_QPA_PLATFORM", env.value("QT_QPA_PLATFORM", "xcb"))
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(raiz)
        p.setProcessChannelMode(QProcess.ForwardedErrorChannel)
        p.readyReadStandardOutput.connect(self._ler_processo)
        p.finished.connect(self._processo_acabou)
        argumentos = ["-m", "hud.chegada.processo"]
        if self.quadros:
            argumentos += ["--quadros", str(self.quadros)]
        self.processo = p
        p.start(sys.executable, argumentos)
        p.write((json.dumps(dados, ensure_ascii=False) + "\n").encode("utf-8"))
        p.closeWriteChannel()
        self._depois(self.duracao + FOLGA_PROCESSO, lambda: self.voltar("a animação travou"))

    @Slot()
    def _ler_processo(self):
        p = self.processo
        if p is None:
            return
        while p.canReadLine():
            linha = bytes(p.readLine()).decode("utf-8", "ignore").strip()
            if linha.startswith("inicio "):
                self._ao_comecar(float(linha.split()[1]))
            elif linha == "tecla":
                self._tecla()
            elif linha == "fim":
                self._fim_da_animacao()
            elif linha:
                log.info("animação: %s", linha)

    def _ao_comecar(self, inicio: float):
        """As janelas combinaram começar em `inicio`: música e "bem-vindo" no mesmo relógio."""
        from hud.chegada import som
        falta = inicio - time.time()
        if self.mudo:
            pass
        elif self.arquivo_musica is not None:
            self.musica = som.Musica(self.arquivo_musica, self.duracao, self.inicio_musica,
                                     getattr(self, "fade_musica", None))
            self._depois(falta, self._tocar)
        elif som.MODO != "silencio":
            self._depois(falta + 0.5, som.tocar_whoosh)       # junto com o orbe nascendo
        self._depois(falta + self.duracao - FALAR_ANTES_DO_FIM, self._bem_vindo)

    @Slot()
    def _tocar(self):
        if self.musica is not None and self.estado == "chegando":
            self.musica.tocar()

    @Slot()
    def _bem_vindo(self):
        if self.estado == "chegando":
            try:
                self.ao_bem_vindo(f"Bem-vindo de volta{ajustes.vocativo()}.")
            except Exception:
                log.exception("ao_bem_vindo falhou")

    @Slot()
    def _tecla(self):
        try:
            self.ao_tecla()
        except Exception:
            log.exception("ao_tecla falhou")

    @Slot()
    def _processo_acabou(self):
        if self.estado == "chegando":
            self._fim_da_animacao()

    def _fim_da_animacao(self):
        with self._trava:
            if self.estado == "chegando":
                self._mudar("em_casa")
        self._fechar_tudo()
        acordando, self._acordando = self._acordando, False
        try:
            self.ao_terminar()
        except Exception:
            log.exception("ao_terminar falhou")
        if acordando:
            try:
                self.ao_fim_acordar()
            except Exception:
                log.exception("ao_fim_acordar falhou")

    @Slot()
    def _fechar_tudo(self):
        if self.telas and not self.mudo:
            monitores_dormindo(False)
        for t in self._timers:
            t.stop()
            t.deleteLater()
        self._timers = []
        if self.musica is not None:
            self.musica.parar()
            self.musica = None
        p, self.processo = self.processo, None
        if p is not None:
            p.finished.disconnect(self._processo_acabou)
            if p.state() != QProcess.NotRunning and not p.waitForFinished(800):
                p.terminate()
                if not p.waitForFinished(2000):
                    p.kill()
                    p.waitForFinished(1000)
            p.deleteLater()
        for t in self.telas:
            t.close()
        self.telas = []
