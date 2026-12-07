"""Linux: autodiagnóstico do microfone (a cadeia do PipeWire) e da extensão do GNOME.

O que era de nucleo/diagnostico.py e só existe no Linux mora aqui; o laço, o aviso, a TV e o
celular continuam no núcleo. Cada função recebe o Diagnostico (diag) para usar os ganchos
dele (esperar, religar_microfone, segundos_sem_som, pid, tem_cadeia).

O caminho certo do microfone (com a montagem opcional):
    alsa_input.pci-0000_00_1f.3.analog-stereo  (a placa, perfil analog-stereo)
      -> capture.mic_limpo / mic_limpo         (filter-chain: tira o zumbido)
      -> capture.mic_sem_chiado / mic_sem_chiado (echo-cancel: tira o chiado e o eco)
      -> o stream do Atlas (este processo)
"""
import json
import os
import re
import subprocess

from plataforma.diagnostico import Item

PLACA = "alsa_input.pci-0000_00_1f.3.analog-stereo"
CARTAO = "alsa_card.pci-0000_00_1f.3"
PERFIL_CERTO = "output:analog-stereo+input:analog-stereo"
LIMPO, CAP_LIMPO = "mic_limpo", "capture.mic_limpo"
SEM_CHIADO, CAP_SEM_CHIADO = "mic_sem_chiado", "capture.mic_sem_chiado"
EXTENSAO = "atlas-ilha@atlas"
DBUS_ILHA = "com.atlas.Ilha"
MUDO_DEPOIS = 10 * 60.0         # s com o microfone em zero absoluto = mic mudo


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


def _tela_bloqueada() -> bool:
    try:
        r = rodar(["gdbus", "call", "--session", "--dest", "org.gnome.ScreenSaver",
                   "--object-path", "/org/gnome/ScreenSaver",
                   "--method", "org.gnome.ScreenSaver.GetActive"])
        return "true" in (r.stdout or "")
    except Exception:
        return False


# ----- microfone -----
def microfone(diag, consertar=True) -> Item:
    consertos = []
    g = Grafo.ler()
    if g is None:
        return Item("microfone", False, "o PipeWire não respondeu", aviso=
                    "Não consigo falar com o som do PC; o microfone pode não estar funcionando.")
    if not diag.tem_cadeia():
        return diag._microfone_simples(consertar)

    # 1) a placa no perfil certo (não "stereo-fallback")
    if g.no(PLACA) is None and consertar:
        cid, cartao = g.cartao()
        perfil = _indice_perfil(cartao)
        if cid is not None and perfil is not None:
            rodar(["wpctl", "set-profile", str(cid), str(perfil)])
            consertos.append("perfil da placa de volta para analog-stereo")
            diag.esperar(2.0)
            rodar(["systemctl", "--user", "restart", "filter-chain"])
            consertos.append("reiniciei o filter-chain")
            diag.esperar(3.0)
            g = Grafo.ler() or g

    # 2) o filter-chain de pé (mic_limpo)
    if (g.no(LIMPO) is None or g.no(CAP_LIMPO) is None) and consertar:
        ativo = rodar(["systemctl", "--user", "is-active", "filter-chain"]).stdout.strip()
        acao = "restart" if ativo == "active" else "start"
        rodar(["systemctl", "--user", acao, "filter-chain"], 15)
        consertos.append(f"{'reiniciei' if acao == 'restart' else 'liguei'} o filter-chain")
        diag.esperar(3.0)
        g = Grafo.ler() or g

    # 3) ligações: placa -> mic_limpo -> mic_sem_chiado
    mudou = False
    if consertar:
        mudou |= _ligar_certo(diag, g, PLACA, CAP_LIMPO, consertos)
        mudou |= _ligar_certo(diag, g, LIMPO, CAP_SEM_CHIADO, consertos)
        if g.no(SEM_CHIADO) is not None and g.padrao != SEM_CHIADO:
            rodar(["wpctl", "set-default", str(g.no(SEM_CHIADO))])
            consertos.append("mic_sem_chiado de volta como microfone padrão")
            mudou = True
        if mudou:
            diag.esperar(1.0)
            g = Grafo.ler() or g

    # 4) o Atlas lendo do mic_sem_chiado
    streams = g.streams_do_processo(diag.pid)
    if consertar and not _atlas_ok(diag, g, streams) and diag.religar_microfone:
        diag.religar_microfone()
        consertos.append("reabri o microfone do Atlas")
        diag.esperar(2.0)
        g = Grafo.ler() or g
        streams = g.streams_do_processo(diag.pid)
    if consertar and not _atlas_ok(diag, g, streams) and streams:
        for s in streams:
            if _ligar_certo(diag, g, SEM_CHIADO, g.nome(s), consertos, no_entrada=s):
                mudou = True
        diag.esperar(1.0)
        g = Grafo.ler() or g
        streams = g.streams_do_processo(diag.pid)

    # 5) nível: zero absoluto por muito tempo
    mudo = diag.segundos_sem_som() if diag.segundos_sem_som else None
    if mudo is not None and mudo > MUDO_DEPOIS and consertar and diag.religar_microfone:
        diag.religar_microfone()
        consertos.append(f"microfone mudo há {mudo / 60:.0f} min: reabri")
        mudo = None                 # a próxima conferência diz se voltou

    # resultado
    problemas = []
    if g.no(PLACA) is None:
        problemas.append("a placa de som não aparece como analog-stereo")
    if g.no(LIMPO) is None:
        problemas.append("o filtro mic_limpo não está de pé")
    elif not _vem_de(g, CAP_LIMPO, PLACA):
        problemas.append("o mic_limpo não está recebendo da placa")
    if g.no(SEM_CHIADO) is None:
        problemas.append("o mic_sem_chiado não existe")
    elif not _vem_de(g, CAP_SEM_CHIADO, LIMPO):
        problemas.append("o mic_sem_chiado não está recebendo do mic_limpo")
    if streams and not _atlas_ok(diag, g, streams):
        problemas.append("o Atlas não está lendo do mic_sem_chiado")
    if mudo is not None and mudo > MUDO_DEPOIS:
        problemas.append(f"o microfone está mudo há {mudo / 60:.0f} minutos")
    if problemas:
        return Item("microfone", False, "; ".join(problemas), consertos,
                    aviso="Meu microfone está com problema; pode ser que eu não te ouça direito.")
    return Item("microfone", True, "placa -> mic_limpo -> mic_sem_chiado -> Atlas", consertos)

def _vem_de(g, no_entrada, no_saida):
    i, o = g.no(no_entrada), g.no(no_saida)
    if i is None or o is None:
        return False
    origens = {l["saida_no"] for l in g.entradas(i)}
    return origens == {o}

def _atlas_ok(diag, g, streams):
    if not streams:
        return True            # sem stream (ou ALSA sem pid): não dá para conferir
    o = g.no(SEM_CHIADO)
    return o is not None and all({l["saida_no"] for l in g.entradas(s)} == {o} for s in streams)

def _ligar_certo(diag, g, saida, entrada, consertos, no_entrada=None) -> bool:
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
def ilha(diag, consertar=True) -> Item:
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
            diag.esperar(2.0)
            if _no_dbus(DBUS_ILHA):
                return Item("ilha", True, "extensão respondendo no D-Bus", consertos)
    return Item("ilha", False, "a extensão da ilha não responde no D-Bus", consertos,
                aviso="A ilha do topo não está respondendo. Talvez precise sair e entrar na sessão.")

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
