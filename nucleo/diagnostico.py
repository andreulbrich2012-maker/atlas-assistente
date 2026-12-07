"""Autodiagnóstico do Atlas: microfone (PipeWire), extensão da ilha, TV e celular.

Roda ao ligar (depois de PRIMEIRA_VEZ s, para o PipeWire assentar) e a cada INTERVALO s, em
prioridade mínima. Cada conferência é barata (um pw-dump de ~30 ms, um gdbus e dois GETs).

O caminho certo do microfone:
    alsa_input.pci-0000_00_1f.3.analog-stereo  (a placa, perfil analog-stereo)
      -> capture.mic_limpo / mic_limpo         (filter-chain: tira o zumbido)
      -> capture.mic_sem_chiado / mic_sem_chiado (echo-cancel: tira o chiado e o eco)
      -> o stream do Atlas (este processo)
Já aconteceu: depois de sair/entrar na sessão o filter-chain parar; a placa vir como
"stereo-fallback" e o filtro pegar a webcam; o nível do mic ficar ~0 por muito tempo.

O que é seguro consertar sozinho (sem sudo, nada permanente além do que já era o certo):
  * systemctl --user start/restart filter-chain
  * wpctl set-profile da placa de volta para analog-stereo
  * pw-link: desfaz ligação errada e liga a certa
  * wpctl set-default mic_sem_chiado
  * reabrir o stream do microfone do Atlas
  * gnome-extensions enable da ilha
  * religar o servidor do celular
O que não der, avisa UMA vez por voz (frase curta) e com notificação; avisa de novo só se
voltar a quebrar depois de ter ficado bom. A TV desligada é normal: só aparece no relatório.

A cadeia mic_limpo/mic_sem_chiado é uma montagem opcional do PipeWire (arquivos em
~/.config/pipewire). Em outro PC, sem esses arquivos, só o nível do microfone é conferido:
antes ele avisava "meu microfone está com problema" em todo PC e reabria o microfone a cada
5 min (cortando a fala de quem estivesse falando).

O microfone e a ilha dependem do sistema: a cadeia do PipeWire e a extensão do GNOME moram em
plataforma/linux/diagnostico.py; no Windows (plataforma/windows/diagnostico.py) só o nível do
microfone é conferido e a ilha não precisa de extensão.
"""
import logging
import os
import threading
import time

from plataforma import diagnostico as plat_diag
from plataforma import sistema as plat_sistema
from plataforma.diagnostico import Item  # noqa: F401 — o resto do Atlas pega daqui

log = logging.getLogger("atlas.diagnostico")

PRIMEIRA_VEZ = 20.0
INTERVALO = 5 * 60.0
MUDO_DEPOIS = 10 * 60.0         # s com o microfone em zero absoluto = mic mudo
PORTA_CELULAR = 8765


def cadeia_configurada(pasta=None) -> bool:
    """Este PC tem a montagem mic_limpo/mic_sem_chiado (montagem opcional, só no Linux)?"""
    return plat_diag.cadeia_configurada(pasta)


# ---------- o diagnóstico ----------
class Diagnostico:
    def __init__(self, religar_microfone=None, segundos_sem_som=None, celular_ok=None,
                 religar_celular=None, avisar=None, pid=None):
        """Ganchos do núcleo (todos opcionais, para os testes):
        religar_microfone()      reabre o stream de entrada do Atlas
        segundos_sem_som()       há quantos s o microfone só manda zero (None = não sei)
        celular_ok()             o servidor do celular existe neste processo?
        religar_celular()        tenta ligar o servidor do celular de novo
        avisar(texto)            fala uma frase curta (o núcleo também notifica)"""
        self.religar_microfone = religar_microfone
        self.segundos_sem_som = segundos_sem_som
        self.celular_ok = celular_ok
        self.religar_celular = religar_celular
        self.avisar = avisar
        self.pid = pid or os.getpid()
        self.avisados = set()            # problemas já avisados (até voltarem a ficar bons)
        self.ultimo = []                 # último resultado (lista de Item)
        self.quando = 0.0
        self._trava = threading.Lock()
        self.esperar = time.sleep        # os testes trocam
        self.tem_cadeia = cadeia_configurada   # a montagem opcional do PipeWire (os testes trocam)
        self.notificar = plat_sistema.notificar  # os testes trocam

    # ----- laço -----
    def iniciar(self):
        threading.Thread(target=self._laco, daemon=True, name="diagnostico").start()

    def _laco(self):
        try:                                     # prioridade mínima só nesta thread
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
        except (OSError, AttributeError):
            pass
        time.sleep(PRIMEIRA_VEZ)
        while True:
            try:
                self.conferir(consertar=True, avisar=True)
            except Exception:
                log.exception("Erro no autodiagnóstico; sigo.")
            time.sleep(INTERVALO)

    def conferir(self, consertar=True, avisar=False) -> list:
        with self._trava:
            itens = [self.microfone(consertar), self.ilha(consertar), self.tv(consertar),
                     self.celular(consertar)]
            self.ultimo, self.quando = itens, time.time()
        for it in itens:
            if it.consertos:
                log.info("Diagnóstico %s: consertei (%s) -> %s", it.nome, "; ".join(it.consertos),
                         "ok" if it.ok else it.detalhe)
            elif it.ok is False:
                log.warning("Diagnóstico %s: %s", it.nome, it.detalhe)
        if avisar:
            self._avisar(itens)
        return itens

    def _avisar(self, itens):
        for it in itens:
            if it.ok is not False:
                self.avisados.discard(it.nome)          # ficou bom: pode avisar de novo depois
                continue
            if not it.falar or it.nome in self.avisados:
                continue
            self.avisados.add(it.nome)
            texto = it.aviso or f"Problema com {it.nome}."
            try:
                self.notificar("Atlas: " + it.nome, it.detalhe)
            except Exception:
                log.exception("notificar")
            if self.avisar:
                try:
                    self.avisar(texto)
                except Exception:
                    log.exception("avisar")

    # ----- microfone e ilha: dependem do sistema (plataforma/<sistema>/diagnostico.py) -----
    def microfone(self, consertar=True) -> Item:
        return plat_diag.microfone(self, consertar)

    def ilha(self, consertar=True) -> Item:
        return plat_diag.ilha(self, consertar)

    def _microfone_simples(self, consertar=True) -> Item:
        """PC sem a cadeia opcional: só confere se o microfone manda som de verdade."""
        consertos = []
        mudo = self.segundos_sem_som() if self.segundos_sem_som else None
        if mudo is not None and mudo > MUDO_DEPOIS:
            if consertar and self.religar_microfone:
                self.religar_microfone()
                consertos.append(f"microfone mudo há {mudo / 60:.0f} min: reabri")
                return Item("microfone", True, "reabri o microfone mudo", consertos)
            return Item("microfone", False, f"o microfone está mudo há {mudo / 60:.0f} minutos",
                        aviso="Meu microfone está com problema; pode ser que eu não te ouça direito.")
        return Item("microfone", True, "microfone mandando som", consertos)

    # ----- TV -----
    def tv(self, consertar=True) -> Item:
        try:
            from tv import roku
        except Exception as e:
            return Item("tv", None, f"módulo da TV indisponível ({e})", falar=False)
        endereco = roku.endereco_guardado()
        if not endereco:
            return Item("tv", None, "nenhuma TV guardada", falar=False)
        if _roku_responde(endereco):
            return Item("tv", True, f"Roku respondendo em {endereco}", falar=False)
        consertos = []
        if consertar:
            try:
                achadas = roku.descobrir(2.0)
            except Exception:
                achadas = []
            novo = next((a for a in achadas if a.split(":")[0] != endereco.split(":")[0]), None)
            if novo and _roku_responde(novo):
                roku.guardar_endereco(novo)
                return Item("tv", True, f"a TV mudou de IP; agora {novo}",
                            [f"guardei o IP novo da TV ({novo})"], falar=False)
        return Item("tv", False, "a TV não respondeu (deve estar desligada ou fora da rede)",
                    consertos, falar=False)

    # ----- celular -----
    def celular(self, consertar=True) -> Item:
        if _celular_responde():
            return Item("celular", True, f"servidor de pé na porta {PORTA_CELULAR}")
        consertos = []
        if consertar and self.religar_celular:
            try:
                self.religar_celular()
                consertos.append("religuei o servidor do celular")
            except Exception as e:
                log.warning("religar o celular: %s", e)
            self.esperar(2.0)
            if _celular_responde():
                return Item("celular", True, f"servidor de pé na porta {PORTA_CELULAR}", consertos)
        return Item("celular", False, "o servidor do celular não responde", consertos,
                    aviso="O servidor do celular caiu; o celular não vai conseguir falar comigo.")

    # ----- para a ferramenta -----
    def resumo(self, itens=None) -> str:
        itens = itens if itens is not None else self.ultimo
        partes = []
        for it in itens:
            marca = "ok" if it.ok else ("não se aplica" if it.ok is None else "PROBLEMA")
            texto = f"{it.nome}: {marca} ({it.detalhe})"
            if it.consertos:
                texto += "; consertei: " + ", ".join(it.consertos)
            partes.append(texto)
        return "\n".join(partes)


def _roku_responde(endereco) -> bool:
    import requests
    endereco = endereco.removeprefix("http://").rstrip("/")
    if ":" not in endereco:
        endereco += ":8060"
    try:
        return requests.get(f"http://{endereco}/query/device-info", timeout=2).status_code == 200
    except requests.RequestException:
        return False


def _celular_responde() -> bool:
    import requests
    try:
        r = requests.get(f"http://127.0.0.1:{PORTA_CELULAR}/api/ping", timeout=2)
        return r.status_code == 200 and r.json().get("atlas") is True
    except (requests.RequestException, ValueError):
        return False


# o diagnóstico do Atlas ligado (o núcleo põe aqui; a ferramenta usa)
atual: Diagnostico | None = None
