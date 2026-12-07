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
"""
import json
import logging
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field

log = logging.getLogger("atlas.diagnostico")

PRIMEIRA_VEZ = 20.0
INTERVALO = 5 * 60.0
MUDO_DEPOIS = 10 * 60.0         # s com o microfone em zero absoluto = mic mudo

PLACA = "alsa_input.pci-0000_00_1f.3.analog-stereo"
CARTAO = "alsa_card.pci-0000_00_1f.3"
PERFIL_CERTO = "output:analog-stereo+input:analog-stereo"
LIMPO, CAP_LIMPO = "mic_limpo", "capture.mic_limpo"
SEM_CHIADO, CAP_SEM_CHIADO = "mic_sem_chiado", "capture.mic_sem_chiado"
EXTENSAO = "atlas-ilha@atlas"
DBUS_ILHA = "com.atlas.Ilha"
PORTA_CELULAR = 8765


@dataclass
class Item:
    nome: str                 # "microfone", "ilha", "tv", "celular"
    ok: bool | None           # None = não se aplica (ex.: nenhuma TV guardada)
    detalhe: str              # curto, em português
    consertos: list = field(default_factory=list)   # o que foi feito para consertar
    aviso: str = ""           # frase curta para falar se continuar quebrado
    falar: bool = True        # False: só no relatório (ex.: TV desligada)


def rodar(cmd, tempo=5.0):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 1, "", str(e))


# ---------- leitura do grafo do PipeWire ----------
class Grafo:
    """Fotografia do pw-dump: nós, portas, ligações, aparelhos e o microfone padrão."""

    def __init__(self, objetos: list):
        self.nos, self.portas, self.ligacoes, self.aparelhos, self.clientes = {}, {}, [], {}, {}
        self.padrao = None
        for o in objetos:
            tipo = str(o.get("type", "")).split(":")[-1]
            info = o.get("info") or {}
            props = info.get("props") or {}
            if tipo == "Node":
                self.nos[o["id"]] = props
            elif tipo == "Port":
                self.portas[o["id"]] = props
            elif tipo == "Link":
                self.ligacoes.append({"id": o["id"], "saida_no": info.get("output-node-id"),
                                      "saida_porta": info.get("output-port-id"),
                                      "entrada_no": info.get("input-node-id"),
                                      "entrada_porta": info.get("input-port-id")})
            elif tipo == "Device":
                self.aparelhos[o["id"]] = {"props": props, "params": info.get("params") or {}}
            elif tipo == "Client":
                self.clientes[o["id"]] = props
            elif tipo == "Metadata":
                for m in o.get("metadata") or []:
                    if m.get("key") == "default.audio.source":
                        valor = m.get("value")
                        if isinstance(valor, str):
                            try:
                                valor = json.loads(valor)
                            except ValueError:
                                valor = {"name": valor}
                        self.padrao = (valor or {}).get("name")

    @classmethod
    def ler(cls):
        r = rodar(["pw-dump"], 8)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        try:
            return cls(json.loads(r.stdout))
        except ValueError:
            return None

    def no(self, nome):
        for i, p in self.nos.items():
            if p.get("node.name") == nome:
                return i
        return None

    def nome(self, no_id):
        return (self.nos.get(no_id) or {}).get("node.name")

    def entradas(self, no_id):
        """Ligações que chegam neste nó."""
        return [l for l in self.ligacoes if l["entrada_no"] == no_id]

    def portas_de(self, no_id, direcao):
        return sorted((p.get("port.name") for p in self.portas.values()
                       if str(p.get("node.id")) == str(no_id) and p.get("port.direction") == direcao
                       and p.get("port.name")), key=str)

    def streams_do_processo(self, pid):
        """Nós de captura de áudio deste processo (o stream do microfone do Atlas)."""
        clientes = {i for i, p in self.clientes.items()
                    if str(p.get("application.process.id")) == str(pid)}
        return [i for i, p in self.nos.items()
                if p.get("media.class") == "Stream/Input/Audio"
                and (p.get("client.id") in clientes or str(p.get("client.id")) in map(str, clientes))]

    def cartao(self):
        for i, a in self.aparelhos.items():
            if a["props"].get("device.name") == CARTAO:
                return i, a
        return None, None


def cadeia_configurada(pasta=None) -> bool:
    """Este PC tem a montagem mic_limpo/mic_sem_chiado nos arquivos do PipeWire?"""
    if pasta is None:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        pasta = os.path.join(base, "pipewire")
    for sub in ("filter-chain.conf.d", "pipewire.conf.d"):
        try:
            nomes = os.listdir(os.path.join(pasta, sub))
        except OSError:
            continue
        for nome in nomes:
            if not nome.endswith(".conf"):
                continue
            try:
                with open(os.path.join(pasta, sub, nome), encoding="utf-8", errors="ignore") as f:
                    texto = f.read()
            except OSError:
                continue
            if LIMPO in texto or SEM_CHIADO in texto:
                return True
    return False


# ---------- o diagnóstico ----------
def _tela_bloqueada() -> bool:
    try:
        r = rodar(["gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
                   "--object-path", "/org/gnome/ScreenSaver",
                   "--method", "org.gnome.ScreenSaver.GetActive"])
        return "true" in (r.stdout or "")
    except Exception:
        return False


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
            rodar(["notify-send", "--app-name=Atlas", "Atlas: " + it.nome, it.detalhe])
            if self.avisar:
                try:
                    self.avisar(texto)
                except Exception:
                    log.exception("avisar")

    # ----- microfone -----
    def microfone(self, consertar=True) -> Item:
        consertos = []
        g = Grafo.ler()
        if g is None:
            return Item("microfone", False, "o PipeWire não respondeu", aviso=
                        "Não consigo falar com o som do PC; o microfone pode não estar funcionando.")
        if not self.tem_cadeia():
            return self._microfone_simples(consertar)

        # 1) a placa no perfil certo (não "stereo-fallback")
        if g.no(PLACA) is None and consertar:
            cid, cartao = g.cartao()
            perfil = _indice_perfil(cartao)
            if cid is not None and perfil is not None:
                rodar(["wpctl", "set-profile", str(cid), str(perfil)])
                consertos.append("perfil da placa de volta para analog-stereo")
                self.esperar(2.0)
                rodar(["systemctl", "--user", "restart", "filter-chain"])
                consertos.append("reiniciei o filter-chain")
                self.esperar(3.0)
                g = Grafo.ler() or g

        # 2) o filter-chain de pé (mic_limpo)
        if (g.no(LIMPO) is None or g.no(CAP_LIMPO) is None) and consertar:
            ativo = rodar(["systemctl", "--user", "is-active", "filter-chain"]).stdout.strip()
            acao = "restart" if ativo == "active" else "start"
            rodar(["systemctl", "--user", acao, "filter-chain"], 15)
            consertos.append(f"{'reiniciei' if acao == 'restart' else 'liguei'} o filter-chain")
            self.esperar(3.0)
            g = Grafo.ler() or g

        # 3) ligações: placa -> mic_limpo -> mic_sem_chiado
        mudou = False
        if consertar:
            mudou |= self._ligar_certo(g, PLACA, CAP_LIMPO, consertos)
            mudou |= self._ligar_certo(g, LIMPO, CAP_SEM_CHIADO, consertos)
            if g.no(SEM_CHIADO) is not None and g.padrao != SEM_CHIADO:
                rodar(["wpctl", "set-default", str(g.no(SEM_CHIADO))])
                consertos.append("mic_sem_chiado de volta como microfone padrão")
                mudou = True
            if mudou:
                self.esperar(1.0)
                g = Grafo.ler() or g

        # 4) o Atlas lendo do mic_sem_chiado
        streams = g.streams_do_processo(self.pid)
        if consertar and not self._atlas_ok(g, streams) and self.religar_microfone:
            self.religar_microfone()
            consertos.append("reabri o microfone do Atlas")
            self.esperar(2.0)
            g = Grafo.ler() or g
            streams = g.streams_do_processo(self.pid)
        if consertar and not self._atlas_ok(g, streams) and streams:
            for s in streams:
                if self._ligar_certo(g, SEM_CHIADO, g.nome(s), consertos, no_entrada=s):
                    mudou = True
            self.esperar(1.0)
            g = Grafo.ler() or g
            streams = g.streams_do_processo(self.pid)

        # 5) nível: zero absoluto por muito tempo
        mudo = self.segundos_sem_som() if self.segundos_sem_som else None
        if mudo is not None and mudo > MUDO_DEPOIS and consertar and self.religar_microfone:
            self.religar_microfone()
            consertos.append(f"microfone mudo há {mudo / 60:.0f} min: reabri")
            mudo = None                 # a próxima conferência diz se voltou

        # resultado
        problemas = []
        if g.no(PLACA) is None:
            problemas.append("a placa de som não aparece como analog-stereo")
        if g.no(LIMPO) is None:
            problemas.append("o filtro mic_limpo não está de pé")
        elif not self._vem_de(g, CAP_LIMPO, PLACA):
            problemas.append("o mic_limpo não está recebendo da placa")
        if g.no(SEM_CHIADO) is None:
            problemas.append("o mic_sem_chiado não existe")
        elif not self._vem_de(g, CAP_SEM_CHIADO, LIMPO):
            problemas.append("o mic_sem_chiado não está recebendo do mic_limpo")
        if streams and not self._atlas_ok(g, streams):
            problemas.append("o Atlas não está lendo do mic_sem_chiado")
        if mudo is not None and mudo > MUDO_DEPOIS:
            problemas.append(f"o microfone está mudo há {mudo / 60:.0f} minutos")
        if problemas:
            return Item("microfone", False, "; ".join(problemas), consertos,
                        aviso="Meu microfone está com problema; pode ser que eu não te ouça direito.")
        return Item("microfone", True, "placa -> mic_limpo -> mic_sem_chiado -> Atlas", consertos)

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

    @staticmethod
    def _vem_de(g, no_entrada, no_saida):
        i, o = g.no(no_entrada), g.no(no_saida)
        if i is None or o is None:
            return False
        origens = {l["saida_no"] for l in g.entradas(i)}
        return origens == {o}

    def _atlas_ok(self, g, streams):
        if not streams:
            return True            # sem stream (ou ALSA sem pid): não dá para conferir
        o = g.no(SEM_CHIADO)
        return o is not None and all({l["saida_no"] for l in g.entradas(s)} == {o} for s in streams)

    def _ligar_certo(self, g, saida, entrada, consertos, no_entrada=None) -> bool:
        """Faz `entrada` receber só de `saida`: desfaz o resto e liga o que falta."""
        o = g.no(saida)
        i = no_entrada if no_entrada is not None else g.no(entrada)
        if o is None or i is None:
            return False
        mexeu = False
        for l in g.entradas(i):
            if l["saida_no"] != o:
                rodar(["pw-link", "-d", str(l["id"])])
                consertos.append(f"desliguei {g.nome(l['saida_no'])} -> {g.nome(i)}")
                mexeu = True
        if not any(l["saida_no"] == o for l in g.entradas(i)):
            outs, ins = g.portas_de(o, "out"), g.portas_de(i, "in")
            nome_o, nome_i = g.nome(o), g.nome(i)
            pares = list(zip(outs, ins)) if len(outs) == len(ins) else \
                [(outs[0], p) for p in ins] if len(outs) == 1 else [(p, ins[0]) for p in outs[:1]]
            for po, pi in pares:
                rodar(["pw-link", f"{nome_o}:{po}", f"{nome_i}:{pi}"])
            if pares:
                consertos.append(f"liguei {nome_o} -> {nome_i}")
                mexeu = True
        return mexeu

    # ----- extensão do GNOME (a ilha) -----
    def ilha(self, consertar=True) -> Item:
        if _no_dbus(DBUS_ILHA):
            return Item("ilha", True, "extensão respondendo no D-Bus")
        if _tela_bloqueada():               # na tela de senha o GNOME desliga as extensões
            return Item("ilha", True, "tela bloqueada: a extensão volta ao desbloquear")
        consertos = []
        if consertar:
            info = rodar(["gnome-extensions", "info", EXTENSAO]).stdout
            estado = re.search(r"(?:State|Estado):\s*(\w+)", info)
            if not estado or estado.group(1).upper() != "ACTIVE":
                rodar(["gnome-extensions", "enable", EXTENSAO])
                consertos.append("liguei a extensão da ilha")
                self.esperar(2.0)
                if _no_dbus(DBUS_ILHA):
                    return Item("ilha", True, "extensão respondendo no D-Bus", consertos)
        return Item("ilha", False, "a extensão da ilha não responde no D-Bus", consertos,
                    aviso="A ilha do topo não está respondendo. Talvez precise sair e entrar na sessão.")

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


def _indice_perfil(cartao):
    if not cartao:
        return None
    perfis = cartao["params"].get("EnumProfile") or []
    for nome in (PERFIL_CERTO, "input:analog-stereo"):
        for p in perfis:
            if p.get("name") == nome and p.get("available") != "no":
                return p.get("index")
    return None


def _no_dbus(nome) -> bool:
    r = rodar(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
               "--object-path", "/org/freedesktop/DBus",
               "--method", "org.freedesktop.DBus.NameHasOwner", nome], 4)
    return r.returncode == 0 and "true" in r.stdout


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
