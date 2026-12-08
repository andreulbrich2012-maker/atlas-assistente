"""As MÃOS do Atlas no navegador, pelo OpenClaw.

Como funciona (leve e separado do navegador do usuário):
  * um Google Chrome SÓ do Atlas (/usr/bin/google-chrome), com perfil próprio em
    ~/.atlas/navegador/openclaw/browser/openclaw/user-data, visível na tela. O usuário entra
    UMA vez nas contas (Netflix, YouTube, Prime, Disney+, Max, Globoplay, WhatsApp Web).
    Nunca usa o Chromium do usuário nem o perfil dele.
  * o Chrome abre com a porta CDP 18800 (só 127.0.0.1) e fica aberto sozinho;
  * o "gateway" do OpenClaw (as mãos: snapshot com refs, clicar, digitar) só sobe quando o
    Atlas usa o navegador e desce depois de alguns minutos parado (um vigia em shell desliga
    — e também desliga se o Atlas morrer). Desligar o gateway NÃO fecha o Chrome.
  * a conversa com o OpenClaw é pela API HTTP de controle (127.0.0.1:18852, com token).

Segurança: clicar em enviar/comprar/pagar/assinar/apagar pede confirmação
(clicar_confirmando é CONFIRMA); nunca digita em campo de senha, cartão ou código.
"""
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from glob import glob
from pathlib import Path
from urllib.parse import quote, quote_plus, urlparse

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas import navegador_texto as nt
from executor.ferramentas._comum import normalizar

log = logging.getLogger("atlas.navegador")

PASTA = Path.home() / ".atlas" / "navegador"
ESTADO = PASTA / "openclaw"                       # OPENCLAW_STATE_DIR (config, token, perfil)
CONFIG = ESTADO / "openclaw.json"
PERFIL = ESTADO / "browser" / "openclaw" / "user-data"
AJUSTES = PASTA / "ajustes.json"
ULTIMO_USO = PASTA / "ultimo_uso"
LOG_GATEWAY = PASTA / "gateway.log"
PID_GATEWAY = PASTA / "gateway.pid"
DONO = PASTA / "dono.pid"                         # processo do Atlas que está usando o gateway

CHROME = "/usr/bin/google-chrome"
PORTA_GATEWAY = 18850
PORTA_CONTROLE = PORTA_GATEWAY + 2                # o OpenClaw usa gateway + 2
PORTA_CDP = 18800

AJUSTES_PADRAO = {
    "ordem_servicos": ["netflix", "prime", "disney", "max", "youtube"],
    "desligar_apos_min": 5,          # gateway parado por mais que isso -> desliga
    "perfil_netflix": "",            # nome do perfil na tela "Quem está assistindo?"
}

_trava = threading.RLock()
_mapa = {}                           # número da ler_pagina -> item (ref do OpenClaw...)
_mapa_aba = None                     # targetId da aba em que o mapa foi lido
_mapa_url = ""                       # endereço da página quando o mapa foi lido


# ===========================================================================
# Ajustes e config do OpenClaw
# ===========================================================================

def ajustes() -> dict:
    a = dict(AJUSTES_PADRAO)
    try:
        a.update(json.loads(AJUSTES.read_text()))
    except (OSError, ValueError):
        pass
    return a


def _privado(pasta: Path):
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pasta, 0o700)
    except OSError:
        pass


def preparar_config() -> str:
    """Escreve o openclaw.json (só o plugin do navegador, sem cron, sem mDNS) e devolve o token."""
    _privado(PASTA)
    _privado(ESTADO)
    try:
        cfg = json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        cfg = {}
    token = (cfg.get("gateway", {}).get("auth", {}) or {}).get("token") or secrets.token_hex(24)
    navegador = {
        "enabled": True,
        "executablePath": CHROME,
        "headless": False,
        "attachOnly": True,                       # o Chrome é nosso; o gateway só se conecta
        "defaultProfile": "openclaw",
        "profiles": {"openclaw": {"cdpPort": PORTA_CDP}},
    }
    if os.environ.get("ATLAS_NAVEGADOR_LOCAL") == "1":       # testes com página local
        navegador["ssrfPolicy"] = {"allowedHostnames": ["127.0.0.1", "localhost"]}
    novo = {
        "gateway": {"mode": "local", "bind": "loopback", "port": PORTA_GATEWAY,
                    "auth": {"mode": "token", "token": token}},
        "browser": navegador,
        "plugins": {"allow": ["browser"], "slots": {"memory": "none"}},
        "cron": {"enabled": False},
        "diagnostics": {"enabled": False},
        "discovery": {"mdns": {"mode": "off"}},
    }
    if novo != cfg:
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(novo, indent=2))
        os.chmod(tmp, 0o600)
        tmp.replace(CONFIG)
    if not AJUSTES.exists():
        AJUSTES.write_text(json.dumps(AJUSTES_PADRAO, indent=2, ensure_ascii=False))
    return token


def _openclaw() -> str:
    achado = shutil.which("openclaw")
    if achado:
        return achado
    # o atlas.service pode não ter o nvm no PATH
    candidatos = sorted(glob(str(Path.home() / ".nvm/versions/node/*/bin/openclaw")))
    candidatos += [str(Path.home() / ".local/bin/openclaw")]
    for c in reversed(candidatos):
        if os.path.exists(c):
            return c
    raise FileNotFoundError("openclaw")


# ===========================================================================
# Chrome do Atlas e gateway do OpenClaw (sobem sob demanda)
# ===========================================================================

def _responde(url: str, tempo: float = 0.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=tempo):
            return True
    except Exception:       # noqa: BLE001
        return False


def chrome_aberto() -> bool:
    return _responde(f"http://127.0.0.1:{PORTA_CDP}/json/version")


def _lembrar_sessao():
    """Sites sem "manter conectado" (ex.: portal da escola) usam cookie de sessão, que o
    Chrome apaga ao fechar. Com "continuar de onde parou" (restore_on_startup = 1) o Chrome
    guarda esses cookies entre aberturas. Só mexe com o Chrome fechado."""
    arq = PERFIL / "Default" / "Preferences"
    try:
        prefs = json.loads(arq.read_text())
    except (OSError, ValueError):
        return
    sessao = prefs.setdefault("session", {})
    if sessao.get("restore_on_startup") == 1:
        return
    sessao["restore_on_startup"] = 1
    tmp = arq.with_suffix(".atlas-tmp")
    tmp.write_text(json.dumps(prefs))
    tmp.replace(arq)


MODO = PASTA / "chrome_modo"          # "escondido" ou "visivel": como o Chrome está aberto agora

# Escondido = sem janela nenhuma (headless) e só o que o Atlas precisa. Medido em 07/12/2026
# numa página em branco: aparecendo 516 MB, escondido 358 MB, escondido e leve 330 MB.
# O isolamento de sites (um processo por site) fica LIGADO de propósito: desligar economiza
# uns 100 MB na Disney, mas este Chrome guarda o WhatsApp e as contas da pessoa.
LEVE = ["--headless=new", "--disable-gpu", "--disable-software-rasterizer", "--disable-extensions",
        "--disable-component-extensions-with-background-pages", "--disable-sync",
        "--disable-background-networking", "--disable-component-update", "--disable-default-apps",
        "--no-pings", "--disable-breakpad", "--disable-domain-reliability",
        "--disable-client-side-phishing-detection", "--disable-hang-monitor",
        "--renderer-process-limit=2", "--mute-audio",
        "--disable-features=Translate,MediaRouter,OptimizationHints,OptimizationGuideModelDownloading,"
        "OptimizationHintsFetching,AutofillServerCommunication,BackForwardCache,Prerender2,"
        "SpareRendererForSitePerProcess,LensOverlay,OnDeviceModelService,"
        "InterestFeedContentSuggestions,CertificateTransparencyComponentUpdater"]


def _fechar_abas_velhas(manter: str, esperar: float = 1.5) -> int:
    """O perfil reabre as abas da última vez (precisa disso para guardar os logins), e cada aba
    gasta memória. No modo escondido fica só uma: a que o Atlas pediu."""
    time.sleep(esperar)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORTA_CDP}/json/list", timeout=3) as r:
            paginas = [a for a in json.loads(r.read().decode()) if a.get("type") == "page"]
    except (OSError, ValueError):
        return 0
    if len(paginas) <= 1:
        return 0
    fica = next((a for a in paginas if a.get("url", "").rstrip("/") == manter.rstrip("/")),
                paginas[0])
    n = 0
    for a in paginas:
        if a is fica:
            continue
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORTA_CDP}/json/close/{a['id']}",
                                   timeout=3).read()
            n += 1
        except OSError:
            pass
    return n


def _versao_chrome() -> str:
    try:
        r = subprocess.run([CHROME, "--version"], capture_output=True, text=True, timeout=5)
        m = re.search(r"(\d+)\.\d+\.\d+\.\d+", r.stdout)
        return m.group(1) if m else "140"
    except (OSError, subprocess.SubprocessError):
        return "140"


def _agente() -> str:
    """O "HeadlessChrome" do modo escondido faz sites (WhatsApp, streamings) recusarem."""
    return (f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
            f"Chrome/{_versao_chrome()}.0.0.0 Safari/537.36")


def modo_chrome() -> str:
    try:
        return MODO.read_text().strip() or "escondido"
    except OSError:
        return "escondido"


def _pids_chrome() -> list:
    alvo = f"--user-data-dir={PERFIL}"
    pids = []
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            linha = (d / "cmdline").read_bytes().replace(b"\0", b" ")
        except OSError:
            continue
        # o Chrome reescreve a própria linha de comando (tudo junto, com espaços): busca no texto
        if alvo.encode() in linha and b"--type=" not in linha and b"chrome" in linha:
            pids.append(int(d.name))
    return pids


def fechar_chrome(esperar: float = 8.0) -> bool:
    """Fecha o Chrome do Atlas (para trocar de escondido para a janelinha de login)."""
    import signal
    pids = _pids_chrome()
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    limite = time.time() + esperar
    while time.time() < limite and (chrome_aberto() or _pids_chrome()):
        time.sleep(0.2)
    return not chrome_aberto()


def abrir_chrome(url: str = "about:blank", visivel: bool = False) -> float:
    """Abre o Chrome do Atlas (se já não estiver aberto). Devolve os segundos gastos.
    visivel=False (o normal): sem janela, rodando em segundo plano do jeito mais leve.
    visivel=True: com janela (só para filme no PC)."""
    inicio = time.time()
    if chrome_aberto():
        if visivel and modo_chrome() != "visivel":
            fechar_chrome()
        else:
            return 0.0
    if not os.path.exists(CHROME):
        raise FileNotFoundError(CHROME)
    PERFIL.mkdir(parents=True, exist_ok=True)
    _lembrar_sessao()
    cmd = [CHROME, f"--remote-debugging-port={PORTA_CDP}", "--remote-debugging-address=127.0.0.1",
           f"--user-data-dir={PERFIL}", "--no-first-run", "--no-default-browser-check",
           "--autoplay-policy=no-user-gesture-required", "--lang=pt-BR"]
    if visivel:
        cmd += ["--disable-features=Translate", "--start-maximized", url]
    else:
        cmd += LEVE + [f"--user-agent={_agente()}", "--window-size=1280,800", url]
    MODO.write_text("visivel" if visivel else "escondido")
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    limite = time.time() + 15
    while time.time() < limite:
        if chrome_aberto():
            if not visivel:
                _fechar_abas_velhas(url)
            return time.time() - inicio
        time.sleep(0.1)
    raise TimeoutError("chrome")


def janela_login(url: str) -> bool:
    """Abre só a página de login numa janelinha do Chrome do Atlas (modo app: sem abas, sem
    barra de endereço, nada além da página). A pessoa digita e-mail, senha e código ali, direto
    no site: o Atlas não lê nada dessa janela. Usa o mesmo perfil (fica entrado depois)."""
    if not os.path.exists(CHROME):
        return False
    PERFIL.mkdir(parents=True, exist_ok=True)
    cmd = [CHROME, f"--user-data-dir={PERFIL}", f"--app={url}", "--window-size=520,720",
           "--no-first-run", "--no-default-browser-check", "--lang=pt-BR"]
    if chrome_aberto() and modo_chrome() == "escondido":
        fechar_chrome()                  # o escondido não abre janela: troca pela janelinha
    if not chrome_aberto():              # o Chrome nasce já com o controle do Atlas
        MODO.write_text("visivel")
        cmd[1:1] = [f"--remote-debugging-port={PORTA_CDP}", "--remote-debugging-address=127.0.0.1",
                    "--autoplay-policy=no-user-gesture-required", "--disable-features=Translate"]
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    return True


def fechar_janelas_login(contendo: str = "127.0.0.1:") -> int:
    """Fecha as janelinhas de login que já terminaram (a página de volta do login)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORTA_CDP}/json/list", timeout=3) as r:
            alvos = json.loads(r.read().decode())
    except (OSError, ValueError):
        return 0
    n = 0
    for a in alvos:
        if a.get("type") == "page" and contendo in a.get("url", ""):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORTA_CDP}/json/close/{a['id']}",
                                       timeout=3).read()
                n += 1
            except OSError:
                pass
    return n


def gateway_no_ar() -> bool:
    return _porta_aberta(PORTA_CONTROLE)


def _porta_aberta(porta: int) -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", porta)) == 0


_VIGIA = r'''
G="$1"; D="$2"; F="$3"; L="$4"; M="$5"; P="$6"
while kill -0 "$G" 2>/dev/null; do
  sleep 20
  agora=$(date +%s); uso=$(stat -c %Y "$F" 2>/dev/null || echo 0)
  A=$(cat "$D" 2>/dev/null || echo 0)
  if ! kill -0 "$A" 2>/dev/null || [ $((agora - uso)) -gt "$L" ]; then
    kill -TERM -"$G" 2>/dev/null
    sleep 15; kill -KILL -"$G" 2>/dev/null
    break
  fi
done
# o gateway desceu (parado, o Atlas fechou ou ele caiu): o Chrome escondido fecha junto
# (ninguém vê, só gasta memória); o com janela fica
if [ "$(cat "$M" 2>/dev/null)" != "visivel" ] && [ -n "$P" ]; then
  pkill -TERM -f -- "--user-data-dir=$P --no-first-run" 2>/dev/null
fi
'''


def marcar_uso():
    _privado(PASTA)
    ULTIMO_USO.touch()
    meu = str(os.getpid())
    try:
        if DONO.read_text() == meu:
            return
    except OSError:
        pass
    DONO.write_text(meu)       # se o Atlas reiniciar, o gateway que já está no ar passa a ser dele


def _gateway_vivo() -> bool:
    """O gateway que nós subimos ainda está rodando (talvez ainda abrindo as portas)?"""
    try:
        pid = int(PID_GATEWAY.read_text())
        os.kill(pid, 0)
        return "openclaw" in Path(f"/proc/{pid}/cmdline").read_text()
    except (OSError, ValueError):
        return False


def subir_gateway(esperar: bool = True) -> float:
    """Sobe o gateway do OpenClaw (se não estiver no ar) + o vigia que o desliga parado."""
    inicio = time.time()
    marcar_uso()
    if _porta_aberta(PORTA_CONTROLE):
        return 0.0
    with _trava:
        if not _porta_aberta(PORTA_GATEWAY) and not _gateway_vivo():
            preparar_config()
            programa = _openclaw()
            env = os.environ.copy()
            env.update({
                "OPENCLAW_STATE_DIR": str(ESTADO),
                "OPENCLAW_CONFIG_PATH": str(CONFIG),
                "OPENCLAW_EAGER_BROWSER_CONTROL_SERVER": "1",   # liga a API HTTP de controle
                "PATH": os.path.dirname(programa) + os.pathsep + env.get("PATH", ""),
            })
            saida = open(LOG_GATEWAY, "wb")
            proc = subprocess.Popen(
                ["nice", "-n", "10", programa, "gateway", "run"], stdin=subprocess.DEVNULL,
                stdout=saida, stderr=subprocess.STDOUT, start_new_session=True,
                close_fds=True, env=env, cwd=str(ESTADO))
            saida.close()
            PID_GATEWAY.write_text(str(proc.pid))
            minutos = float(ajustes().get("desligar_apos_min") or 5)
            subprocess.Popen(
                ["sh", "-c", _VIGIA, "vigia", str(proc.pid), str(DONO),
                 str(ULTIMO_USO), str(int(minutos * 60)), str(MODO), str(PERFIL)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True, close_fds=True)
            log.info("Gateway do OpenClaw subindo (pid %s)", proc.pid)
    if not esperar:
        return time.time() - inicio
    limite = time.time() + 40
    while time.time() < limite:
        if _porta_aberta(PORTA_CONTROLE):
            return time.time() - inicio
        time.sleep(0.2)
    raise TimeoutError("gateway")


def descer_gateway():
    """Desliga o gateway agora (o Chrome continua aberto)."""
    import signal
    try:
        os.killpg(int(PID_GATEWAY.read_text()), signal.SIGTERM)   # o vigia sai sozinho depois
    except (OSError, ValueError):
        pass


# ===========================================================================
# Cliente da API HTTP de controle do OpenClaw
# ===========================================================================

class ErroNavegador(Exception):
    pass


def _token() -> str:
    try:
        return json.loads(CONFIG.read_text())["gateway"]["auth"]["token"]
    except (OSError, ValueError, KeyError):
        return preparar_config()


def api(metodo: str, caminho: str, corpo: dict = None, tempo: float = 20.0) -> dict:
    marcar_uso()
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORTA_CONTROLE}{caminho}", data=dados, method=metodo,
        headers={"Authorization": f"Bearer {_token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            resposta = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            resposta = json.loads(e.read() or b"{}")
        except ValueError:
            resposta = {"error": f"HTTP {e.code}"}
    if isinstance(resposta, dict) and resposta.get("error"):
        raise ErroNavegador(str(resposta.get("error")))
    return resposta


def garantir(url_inicial: str = "about:blank", visivel: bool = False) -> dict:
    """Chrome aberto + gateway no ar + conectado. Devolve os tempos (para medir).
    O Chrome roda escondido; visivel=True só para filme no PC."""
    tempos = {}
    if not chrome_aberto() or (visivel and modo_chrome() != "visivel"):
        # o gateway sobe junto, em paralelo, enquanto o Chrome abre
        subir_gateway(esperar=False)
        tempos["chrome"] = round(abrir_chrome(url_inicial, visivel=visivel), 2)
    tempos["gateway"] = round(subir_gateway(), 2)
    limite = time.time() + 20
    while True:                          # a porta abre um pouco antes do gateway estar pronto
        try:
            api("POST", "/start", tempo=15)
            return tempos
        except (ConnectionError, urllib.error.URLError, ErroNavegador):
            if time.time() > limite:
                raise
            if not chrome_aberto():          # o vigia fechou o Chrome bem agora: abre de novo
                tempos["chrome"] = round(abrir_chrome(url_inicial, visivel=visivel), 2)
            time.sleep(0.5)


def agir(acao: dict, tempo: float = 20.0) -> dict:
    return api("POST", "/act", acao, tempo)


def avaliar(funcao: str, ref: str = None):
    corpo = {"kind": "evaluate", "fn": funcao}
    if ref:
        corpo["ref"] = ref
    return agir(corpo).get("result")


def ir(url: str) -> dict:
    r = api("POST", "/navigate", {"url": url}, 30)
    if modo_chrome() == "escondido" and r.get("targetId"):
        so_uma_aba(r["targetId"])
    return r


def so_uma_aba(manter: str) -> int:
    """Escondido, o Chrome fica com uma aba só (cada aba a mais gasta memória): fecha as
    outras, como popups e abas que os sites abrem sozinhos. Devolve quantas fechou."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORTA_CDP}/json/list", timeout=3) as r:
            paginas = [a for a in json.loads(r.read().decode()) if a.get("type") == "page"]
    except (OSError, ValueError):
        return 0
    if not any(a.get("id") == manter for a in paginas):
        return 0                         # não achou a aba do Atlas: melhor não fechar nada
    n = 0
    for a in paginas:
        if a.get("id") != manter:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORTA_CDP}/json/close/{a['id']}",
                                       timeout=3).read()
                n += 1
            except OSError:
                pass
    return n


def snapshot(urls: bool = False) -> dict:
    q = "/snapshot?interactive=true&compact=true" + ("&urls=true" if urls else "")
    return api("GET", q)


def url_atual() -> str:
    try:
        return avaliar("() => location.href") or ""
    except ErroNavegador:
        return ""


def _host(url: str) -> str:
    return urlparse(url or "").netloc.lower().removeprefix("www.")


def _ok(msg, **dados) -> Resultado:
    return Resultado(True, msg, dados=dados or None, verificado=bool(dados.get("verificado")))


def _falha(msg, **dados) -> Resultado:
    return Resultado(False, msg, dados=dados or None)


def _amigavel(e: Exception) -> Resultado:
    if isinstance(e, FileNotFoundError):
        return _falha("O OpenClaw ou o Chrome não está instalado.")
    if isinstance(e, TimeoutError):
        return _falha("O navegador demorou demais para abrir.")
    texto = str(e).lower()
    if "ref" in texto and ("unknown" in texto or "not found" in texto or "stale" in texto):
        return _falha("A página mudou. Leia a página de novo.")
    if "blocked" in texto:
        return _falha("Esse endereço é bloqueado por segurança.")
    log.warning("Navegador: %s", e)
    return _falha("O navegador não respondeu como eu esperava.")


def _protegido(funcao):
    """Transforma erros em Resultado curto e falado."""
    def envolta(**kw):
        try:
            return funcao(**kw)
        except (ErroNavegador, OSError, TimeoutError, urllib.error.URLError) as e:
            return _amigavel(e)
    envolta.__name__ = funcao.__name__
    envolta.__doc__ = funcao.__doc__
    return envolta


# ===========================================================================
# Ferramentas básicas
# ===========================================================================

def _montar_endereco(endereco: str):
    from executor.ferramentas.web import montar_endereco
    return montar_endereco(endereco)


@_protegido
def abrir_navegador(endereco: str = "") -> Resultado:
    url = _montar_endereco(endereco) if endereco else None
    if endereco and not url:
        return _falha("Não entendi o endereço desse site.")
    tempos = garantir(url or "about:blank")
    if url and tempos.get("chrome") is None:
        ir(url)
    _esquecer_mapa()
    onde = f" em {_host(url)}" if url else ""
    return _ok(f"Navegador do Atlas aberto{onde}.", tempos=tempos)


@_protegido
def fechar_navegador() -> Resultado:
    """Fecha o Chrome do Atlas (escondido ou com janela) e o gateway. O do usuário não é tocado."""
    aberto = chrome_aberto() or bool(_pids_chrome())
    descer_gateway()
    if aberto:
        fechar_chrome()
    _esquecer_mapa()
    if not aberto:
        return _ok("O navegador do Atlas já estava fechado.")
    return _ok("Fechei o navegador do Atlas.")


@_protegido
def ir_para(endereco: str) -> Resultado:
    url = _montar_endereco(endereco)
    if not url:
        return _falha("Não entendi o endereço desse site.")
    garantir()
    r = ir(url)
    _esquecer_mapa()
    return _ok(f"Abri {_host(r.get('url') or url)}.", url=r.get("url") or url)


def _esquecer_mapa():
    global _mapa_aba, _mapa_url
    _mapa.clear()
    _mapa_aba = None
    _mapa_url = ""


@_protegido
def ler_pagina(filtro: str = "", com_texto: bool = False) -> Resultado:
    global _mapa_aba, _mapa_url
    garantir()
    snap = snapshot(urls=False)
    itens = nt.ler_snapshot(snap.get("snapshot", ""))
    texto, mapa = nt.compactar(itens, filtro)
    _mapa.clear()
    _mapa.update(mapa)
    _mapa_aba = snap.get("targetId")
    _mapa_url = snap.get("url", "")
    titulo = ""
    try:
        titulo = (avaliar("() => document.title") or "")[:80]
    except ErroNavegador:
        pass
    cabeca = f"Página: {titulo} ({_host(snap.get('url', ''))})"
    corpo = texto or ("Nada com esse filtro." if filtro else "Não achei botões nem links aqui.")
    pagina = f"{cabeca}\n{corpo}"
    if com_texto:
        try:
            t = api("GET", "/text?maxChars=1200").get("text", "")
            pagina += "\nTexto:\n" + " ".join(t.split())[:1200]
        except ErroNavegador:
            pass
    return _ok(pagina + "\nPara agir, use o número (ref).")


def _item(ref) -> dict:
    try:
        n = int(str(ref).strip().lstrip("#"))
    except ValueError:
        n = None
    if n is None or n not in _mapa:
        raise ErroNavegador("ref not found")
    return _mapa[n]


def _descrever(ref_openclaw: str) -> dict:
    """Pergunta à página o que é o elemento (tipo do campo, texto, ícone...)."""
    try:
        return avaliar(
            "(el) => ({tipo: el.type || '', ac: el.autocomplete || el.getAttribute('autocomplete') || '',"
            " nome: el.name || '', id: el.id || '', rotulo: el.getAttribute('aria-label') || '',"
            " dica: el.placeholder || el.title || '', texto: (el.innerText || '').slice(0, 80),"
            " icone: [...el.querySelectorAll('[data-icon]')].map(e => e.dataset.icon).join(' '),"
            " editavel: !!el.isContentEditable})", ref_openclaw) or {}
    except ErroNavegador:
        return {}


@_protegido
def clicar(ref: int) -> Resultado:
    it = _item(ref)
    d = _descrever(it["ref"]) if not it["nome"] else {}
    if nt.botao_perigoso(it["nome"], d.get("rotulo", ""), d.get("texto", ""),
                         d.get("icone", "").replace("-", " ")):
        return _falha(f'"{it["nome"] or "Esse botão"}" envia, compra ou apaga. '
                      f"Para isso use clicar_confirmando com ref {ref}.",
                      perigoso=True, ref=ref)
    return _clicar_item(it)


def _clicar_item(it: dict) -> Resultado:
    depois = agir({"kind": "click", "ref": it["ref"]}).get("url", "")
    if depois != _mapa_url:
        _esquecer_mapa()                 # a página mudou: os números velhos não valem mais
    return _ok(f'Cliquei em "{it["nome"] or "botão"}".', url=depois)


@_protegido
def clicar_confirmando(ref: int) -> Resultado:
    """Só roda depois do 'sim' do usuário (nível CONFIRMA)."""
    return _clicar_item(_item(ref))


SITES_DE_MENSAGEM = ("web.whatsapp.com", "messenger.com", "instagram.com", "discord.com",
                     "web.telegram.org", "mail.google.com", "x.com", "twitter.com",
                     "facebook.com", "teams.microsoft.com")


@_protegido
def digitar(ref: int, texto: str, enter: bool = False) -> Resultado:
    it = _item(ref)
    d = _descrever(it["ref"])
    if nt.campo_secreto(it["nome"], d.get("tipo", ""), d.get("ac", ""),
                        " ".join([d.get("nome", ""), d.get("id", ""), d.get("rotulo", ""),
                                  d.get("dica", "")])) or nt.parece_cartao(texto):
        return _falha("Isso eu não faço: senha, cartão e códigos é o usuário quem digita. "
                      "É proibido por segurança.", proibido=True)
    busca = it["papel"] in ("searchbox", "combobox") or any(
        p in normalizar(f'{it["nome"]} {d.get("dica", "")} {d.get("rotulo", "")}')
        for p in ("pesquis", "busca", "buscar", "search", "procurar"))
    if enter and not busca and any(s in _host(url_atual()) for s in SITES_DE_MENSAGEM):
        # Enter numa conversa = enviar mensagem: só com confirmação
        agir({"kind": "type", "ref": it["ref"], "text": texto})
        return _falha("Escrevi, mas não enviei: enviar mensagem precisa do sim do usuário. "
                      "Use enviar_whatsapp ou clicar_confirmando no botão de enviar.",
                      perigoso=True)
    agir({"kind": "type", "ref": it["ref"], "text": texto, "submit": bool(enter)})
    if enter:
        _esquecer_mapa()
    return _ok("Digitei" + (" e apertei Enter." if enter else "."))


@_protegido
def rolar(direcao: str = "baixo") -> Resultado:
    passos = {
        "baixo": "() => window.scrollBy(0, innerHeight * 0.8)",
        "cima": "() => window.scrollBy(0, -innerHeight * 0.8)",
        "inicio": "() => window.scrollTo(0, 0)",
        "fim": "() => window.scrollTo(0, document.body.scrollHeight)",
    }
    avaliar(passos.get(direcao, passos["baixo"]))
    return _ok("Rolei a página.")


@_protegido
def voltar() -> Resultado:
    avaliar("() => history.back()")
    _esquecer_mapa()
    time.sleep(0.8)                      # dá tempo da página anterior aparecer
    return _ok("Voltei uma página.")


@_protegido
def pausar_video() -> Resultado:
    host = _host(url_atual())
    if "youtube.com" in host:
        agir({"kind": "press", "key": "k"})
    elif "netflix.com" in host:
        agir({"kind": "press", "key": "Space"})
    else:
        r = avaliar("() => { const v = document.querySelector('video'); if (!v) return 'sem';"
                    " if (v.paused) { v.play(); return 'tocando'; } v.pause(); return 'pausado'; }")
        if r == "sem":
            agir({"kind": "press", "key": "Space"})
    estado = None
    try:
        estado = avaliar("() => { const v = document.querySelector('video');"
                         " return v ? (v.paused ? 'pausado' : 'tocando') : null; }")
    except ErroNavegador:
        pass
    return _ok({"pausado": "Pausei.", "tocando": "Voltou a tocar."}.get(estado, "Apertei pausa."))


@_protegido
def tela_cheia() -> Resultado:
    agir({"kind": "press", "key": "f"})
    return _ok("Pronto, tela cheia (aperta de novo para sair).")


@_protegido
def fechar_aba() -> Resultado:
    abas = api("GET", "/tabs").get("tabs", [])
    if not abas:
        return _falha("Não tem aba aberta no navegador do Atlas.")
    alvo = _mapa_aba or abas[-1].get("targetId")
    try:
        api("DELETE", f"/tabs/{quote(alvo)}")
    except ErroNavegador:
        agir({"kind": "close"})
    _esquecer_mapa()
    return _ok("Fechei a aba.")


# ===========================================================================
# assistir: vai direto para a busca do serviço e dá play
# ===========================================================================

SERVICOS = {
    "netflix": {"em": "na", "nome": "Netflix", "busca": "https://www.netflix.com/search?q={q}",
                "resultado": r"netflix\.com/(?:(?:[a-z-]+/)?(?:watch|title)/\d+|.*[?&]jbv=\d+)"},
    "prime": {"em": "no", "nome": "Prime Video",
              "busca": "https://www.primevideo.com/search/ref=atv_nb_sug?phrase={q}",
              "resultado": r"primevideo\.com/.*(?:detail|dp)/"},
    "disney": {"em": "no", "nome": "Disney+", "busca": "https://www.disneyplus.com/pt-br/search?q={q}",
               "resultado": r"disneyplus\.com/.*(?:browse/entity-|movies/|series/|video/)"},
    "max": {"em": "na", "nome": "Max", "busca": "https://play.hbomax.com/search/result?q={q}",
            "resultado": r"(?:hbomax|max)\.com/.*(?:movie|show|video|series)/"},
    "globoplay": {"em": "no", "nome": "Globoplay", "busca": "https://globoplay.globo.com/busca/?q={q}",
                  "resultado": r"globoplay\.globo\.com/(?:v/\d+|[^?]+/t/)"},
    "youtube": {"em": "no", "nome": "YouTube", "busca": "https://www.youtube.com/results?search_query={q}",
                "resultado": r"youtube\.com/watch\?v="},
}
_LOGIN_URL = re.compile(r"login|signin|sign-in|/ap/|auth|entrar|/welcome|identity|/br/?$|"
                        r"netflix\.com/?$|netflix\.com/[a-z]{2}(-[a-z]{2})?/?$", re.I)
_LOGIN_TEXTO = re.compile(r"^(entrar|fazer login|iniciar sessao|sign in|log in|assine ja|"
                          r"assine agora|comece ja)$")
_PLAY = re.compile(r"^(assistir|assista|reproduzir|play|continuar|retomar|comecar|"
                   r"assistir agora|continuar assistindo|reproduzir agora|assistir filme|"
                   r"assista agora|tocar|play episode|reproduzir episodio)\b")
_PERFIS = re.compile(r"quem esta assistindo|who s watching|escolha seu perfil|choose your profile")


def _faltou_login(servico: str, url: str, itens: list) -> bool:
    if servico == "youtube":
        return False
    if _LOGIN_URL.search(url or ""):
        return True
    tem_resultado = any(re.search(SERVICOS[servico]["resultado"], i.get("url", "")) for i in itens)
    tem_entrar = any(_LOGIN_TEXTO.match(normalizar(i["nome"])) for i in itens
                     if i["papel"] in ("link", "button"))
    return tem_entrar and not tem_resultado


def _esperar_resultados(servico: str, segundos: float = 8.0):
    """Lê a página até aparecerem resultados (sites de streaming carregam aos poucos)."""
    inicio = time.time()
    limite = inicio + segundos
    padrao = re.compile(SERVICOS[servico]["resultado"])
    while True:
        snap = snapshot(urls=True)
        itens = nt.ler_snapshot(snap.get("snapshot", ""))
        resultados = [i for i in itens if padrao.search(i.get("url", ""))]
        url = snap.get("url", "")
        if servico == "youtube" and "/results" not in url and time.time() < limite:
            time.sleep(0.3)               # o YouTube troca de página sem recarregar
            continue
        if resultados or time.time() > limite or _faltou_login(servico, url, itens):
            return url, itens, resultados
        if _PERFIS.search(normalizar(snap.get("snapshot", ""))):
            return url, itens, []
        if servico != "youtube" and len(itens) < 8 and time.time() - inicio > 4:
            return url, itens, []            # página quase vazia: é a tela de quem não entrou
        time.sleep(0.7)


def _tela_de_perfis(itens: list) -> bool:
    nomes = normalizar(" ".join(i["nome"] for i in itens))
    return bool(_PERFIS.search(nomes) or re.search(r"gerenciar perfis|adicionar perfil|"
                                                   r"manage profiles|add profile", nomes))


def _escolher_perfil(itens: list) -> bool:
    """Tela 'Quem está assistindo?': entra no perfil configurado (ou no primeiro)."""
    from config import ajustes as cfg
    preferido = normalizar(ajustes().get("perfil_netflix", "") or cfg.NOME)
    perfis = [i for i in itens if i["papel"] in ("link", "button") and i["nome"]
              and not re.search(r"adicionar|gerenciar|infantil|kids|add|manage",
                                normalizar(i["nome"]))]
    if not perfis:
        return False
    # o do usuário; senão um que pareça (começa igual); senão o geral (o primeiro)
    alvo = (next((p for p in perfis if preferido and normalizar(p["nome"]) == preferido), None)
            or next((p for p in perfis if preferido and preferido in normalizar(p["nome"])), None)
            or perfis[0])
    try:
        agir({"kind": "click", "ref": alvo["ref"]})
    except (ErroNavegador, TimeoutError, OSError):
        # a Netflix anima os perfis e o clique "de verdade" não acha o botão parado
        avaliar("(el) => { el.click(); return true; }", alvo["ref"])
    time.sleep(1.5)
    return True


def _url_play(servico: str, url: str) -> str:
    if servico == "netflix":
        m = re.search(r"(?:/(?:watch|title)/|[?&]jbv=)(\d+)", url)
        return f"https://www.netflix.com/watch/{m.group(1)}" if m else url
    if servico == "prime" and "autoplay" not in url:
        return url + ("&" if "?" in url else "?") + "autoplay=1"
    return url


def _apertar_play(segundos: float = 7.0) -> bool:
    """Na página do título, acha o botão Assistir/Play e clica. True se clicou ou já toca."""
    limite = time.time() + segundos
    while time.time() < limite:
        try:
            tocando = avaliar("() => { const v = document.querySelector('video');"
                              " return !!(v && !v.paused && v.readyState > 1); }")
        except ErroNavegador:
            tocando = False
        if tocando:
            return True
        itens = nt.ler_snapshot(snapshot().get("snapshot", ""))
        for i in itens:
            if i["papel"] in ("button", "link") and _PLAY.match(normalizar(i["nome"])):
                agir({"kind": "click", "ref": i["ref"]})
                return True
        time.sleep(0.8)
    return False


def _tentar(servico: str, titulo: str, alternativo: str, tocar: bool = True) -> dict:
    """Uma tentativa num serviço. Devolve {"estado": tocando|duvida|login|nada, ...}.
    Com tocar=False só acha o título certo e devolve {"estado": "achou", "titulo", "url"}
    (a TV usa isso para abrir direto no app dela)."""
    s = SERVICOS[servico]
    ir(s["busca"].format(q=quote_plus(titulo)))
    url, itens, resultados = _esperar_resultados(servico)
    if not resultados and _tela_de_perfis(itens):
        if _escolher_perfil(itens):
            ir(s["busca"].format(q=quote_plus(titulo)))
            url, itens, resultados = _esperar_resultados(servico)
    if _faltou_login(servico, url, itens) or (not resultados and len(itens) < 8):
        return {"estado": "login"}
    if not resultados and alternativo and normalizar(alternativo) != normalizar(titulo):
        ir(s["busca"].format(q=quote_plus(alternativo)))
        url, itens, resultados = _esperar_resultados(servico, 5)
    candidatos = []
    vistos = set()
    for r in resultados:
        nome = nt.limpar_nome(r["nome"])
        if len(nome) < 2 or r["url"] in vistos or _PLAY.match(normalizar(nome)):
            continue
        vistos.add(r["url"])
        candidatos.append(dict(r, nome=nome))
    if not candidatos:
        return {"estado": "nada"}
    if servico == "youtube":
        # no YouTube vale o mais relevante que tenha as palavras pedidas
        melhor, opcoes = nt.escolher(titulo, candidatos[:8], alternativo)
        if melhor is None:
            melhor, opcoes = candidatos[0], []
    else:
        melhor, opcoes = nt.escolher(titulo, candidatos, alternativo)
    if opcoes:
        return {"estado": "duvida", "opcoes": opcoes}
    if melhor is None:
        return {"estado": "nada", "vistos": [c["nome"] for c in candidatos[:3]]}
    if not tocar:
        return {"estado": "achou", "titulo": melhor["nome"], "url": melhor["url"]}
    destino = _url_play(servico, melhor["url"])
    ir(destino)
    tocou = True
    if servico not in ("netflix", "youtube"):
        tocou = _apertar_play()
    if servico != "youtube":
        time.sleep(1.0)
        if _LOGIN_URL.search(url_atual()):
            return {"estado": "login"}          # o site só pediu login na hora do play
    return {"estado": "tocando", "titulo": melhor["nome"], "url": destino, "play": tocou}


@_protegido
def assistir(titulo: str, onde: str = "auto", titulo_original: str = "") -> Resultado:
    titulo = (titulo or "").strip()
    if not titulo:
        return _falha("Faltou dizer o que assistir.")
    inicio = time.time()
    tempos = garantir(visivel=True)          # filme no PC: a única hora em que o Chrome aparece
    if onde == "auto":
        ordem = [s for s in ajustes().get("ordem_servicos", []) if s in SERVICOS] or ["youtube"]
    else:
        ordem = [onde]
    sem_login = []
    for servico in ordem:
        r = _tentar(servico, titulo, titulo_original)
        nome = SERVICOS[servico]["nome"]
        em_nome = f'{SERVICOS[servico]["em"]} {nome}'
        if r["estado"] == "tocando":
            _esquecer_mapa()
            extra = "" if r["play"] else " Aperta o play se não começar."
            return _ok(f'Colocando {r["titulo"]} {em_nome}.{extra}', servico=servico,
                       titulo=r["titulo"], segundos=round(time.time() - inicio, 1),
                       tempos=tempos, sem_login=sem_login or None)
        if r["estado"] == "duvida":
            a, b = r["opcoes"]
            return _falha(f"{em_nome.capitalize()} achei {a} e {b}. Qual dos dois?",
                          opcoes=r["opcoes"], servico=servico)
        if r["estado"] == "login":
            sem_login.append(nome)
            if onde != "auto":
                return _falha(f"Entra {em_nome} no Chrome do Atlas uma vez que eu lembro.",
                              sem_login=[nome])
    if sem_login and len(sem_login) == len(ordem):
        return _falha(f"Não estou logado em {', '.join(sem_login)}. Entra uma vez no Chrome "
                      "do Atlas que eu lembro.", sem_login=sem_login)
    unico = SERVICOS[ordem[0]]
    lugar = f'{unico["em"]} {unico["nome"]}' if len(ordem) == 1 else "nos serviços"
    return _falha(f"Não achei {titulo} {lugar}.", sem_login=sem_login or None)


# ===========================================================================
# WhatsApp Web
# ===========================================================================

WHATSAPP = "https://web.whatsapp.com/"
_QR = re.compile(r"escaneie|scan me|qr code|codigo qr|use o whatsapp no seu|conectar com numero|"
                 r"link with phone|entrar com numero|use whatsapp on your computer")


def _aba_whatsapp():
    """Usa a aba do WhatsApp se já existir; senão abre."""
    for aba in api("GET", "/tabs").get("tabs", []):
        if "web.whatsapp.com" in aba.get("url", ""):
            api("POST", "/tabs/focus", {"targetId": aba.get("suggestedTargetId") or aba["targetId"]})
            return
    ir(WHATSAPP)


# Conectado = o Atlas VIU a lista de conversas (não o QR). Fica marcado num arquivo para o app
# saber sem abrir o Chrome; quando ele vê o QR de novo (a pessoa saiu), a marca some.
MARCA_WHATSAPP = PASTA / "whatsapp_conectado"


def whatsapp_conectado() -> bool:
    return MARCA_WHATSAPP.exists()


def _marcar_whatsapp(estado: str):
    try:
        if estado == "pronto":
            PASTA.mkdir(parents=True, exist_ok=True)
            MARCA_WHATSAPP.write_text(str(int(time.time())))
        elif estado == "qr":
            MARCA_WHATSAPP.unlink(missing_ok=True)
    except OSError:
        pass


def _estado_whatsapp(segundos: float = 25.0):
    """Espera o WhatsApp carregar: ('pronto', itens) | ('qr', itens) | ('lento', itens)."""
    limite = time.time() + segundos
    itens = []
    while time.time() < limite:
        snap = snapshot()
        itens = nt.ler_snapshot(snap.get("snapshot", ""))
        texto = normalizar(" ".join(i["nome"] for i in itens))
        if _busca_whatsapp(itens):
            _marcar_whatsapp("pronto")
            return "pronto", itens
        try:
            corpo = normalizar(avaliar("() => document.body.innerText.slice(0, 600)") or "")
        except ErroNavegador:
            corpo = ""
        if _QR.search(texto) or _QR.search(corpo):
            _marcar_whatsapp("qr")
            return "qr", itens
        time.sleep(1.0)
    return "lento", itens


def whatsapp_pronto_agora(segundos: float = 4.0) -> bool:
    """Olha uma vez (sem trocar a janela de lugar) se o WhatsApp já mostra as conversas."""
    try:
        garantir()
        _aba_whatsapp()
        return _estado_whatsapp(segundos)[0] == "pronto"
    except Exception:                         # noqa: BLE001 — Chrome fechando, gateway subindo
        return False


# Lista de conversas: cada linha tem o nome (1º span[title]), a última mensagem (2º) e, se
# tiver não lidas, uma etiqueta "N mensagens não lidas" (ou "N unread messages").
_NAO_LIDAS = r"""() => {
  const pane = document.querySelector('#pane-side'); if (!pane) return null;
  const out = [];
  for (const r of pane.querySelectorAll('[role="row"], [role="listitem"]')) {
    const rot = [...r.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label'))
      .find(l => /^\s*\d+\s+(mensage|unread)/i.test(l || ''));
    if (!rot) continue;
    const t = [...r.querySelectorAll('span[title]')].map(e => e.getAttribute('title'));
    out.push({nome: t[0] || '', ultima: t[1] || '', nao_lidas: parseInt(rot, 10) || 1});
  }
  return out;
}"""


def whatsapp_nao_lidas() -> list | None:
    """Abre o WhatsApp Web no Chrome do Atlas e lê as conversas com mensagem não lida:
    [{nome, ultima, nao_lidas}]. None = não deu para ver (QR, sem internet, Chrome fechado)."""
    garantir()
    _aba_whatsapp()
    estado, _ = _estado_whatsapp(30)
    if estado != "pronto":
        return None
    time.sleep(1.5)                      # as etiquetas de não lidas chegam logo depois da lista
    lidas = avaliar(_NAO_LIDAS)
    return lidas if isinstance(lidas, list) else None


def _busca_whatsapp(itens: list):
    for i in itens:
        n = normalizar(i["nome"])
        if i["papel"] in ("textbox", "searchbox", "combobox") and (
                "pesquis" in n or "search" in n or "buscar" in n):
            return i
    return None


def _caixa_mensagem(itens: list):
    for i in itens:
        n = normalizar(i["nome"])
        if i["papel"] in ("textbox", "combobox") and ("mensagem" in n or "message" in n) \
                and "pesquis" not in n and "search" not in n:
            return i
    return None


_NOMES_CONVERSAS = ("() => [...document.querySelectorAll('#pane-side span[title]')]"
                    ".map(s => s.getAttribute('title')).filter(Boolean).slice(0, 15)")
_TITULO_CONVERSA = ("() => { const h = document.querySelector('#main header');"
                    " if (!h) return ''; const s = h.querySelector('span[title], span[dir=auto]');"
                    " return s ? (s.getAttribute('title') || s.textContent) : ''; }")
# a última mensagem da conversa (o WhatsApp tirou o .message-out em dez/2026; o
# data-pre-plain-text "[21:12, 07/12/2026] Nome: " continua)
_ULTIMA_ENVIADA = ("() => { const m = [...document.querySelectorAll('#main .message-out')].pop()"
                   " || [...document.querySelectorAll('#main [data-pre-plain-text]')].pop();"
                   " return m ? m.innerText : ''; }")


@_protegido
def enviar_whatsapp(contato: str, texto: str) -> Resultado:
    """Só roda depois do 'sim' do usuário (nível CONFIRMA)."""
    contato, texto = (contato or "").strip(), (texto or "").strip()
    if not contato or not texto:
        return _falha("Faltou dizer para quem ou o quê.")
    garantir()
    _aba_whatsapp()
    estado, itens = _estado_whatsapp()
    if estado == "qr":
        return _falha("O WhatsApp do Atlas não está conectado. O usuário precisa escanear o QR "
                      "no Chrome do Atlas uma vez.", sem_login=["WhatsApp"])
    if estado != "pronto":
        return _falha("O WhatsApp Web não carregou. Tenta de novo daqui a pouco.")

    busca = _busca_whatsapp(itens)
    agir({"kind": "click", "ref": busca["ref"]})
    agir({"kind": "type", "ref": busca["ref"], "text": contato})
    time.sleep(1.5)
    nomes = []
    for _ in range(4):
        nomes = avaliar(_NOMES_CONVERSAS) or []
        if nomes:
            break
        time.sleep(0.7)
    # a busca também mostra mensagens e arquivos ("Farmacia_..._v4.pptx"): não são contatos
    nomes = [n for n in nomes if not re.search(r"\.[A-Za-z0-9]{2,4}\W*$", n)]
    candidatos = [{"nome": n} for n in dict.fromkeys(nomes)]
    melhor, opcoes = nt.escolher(contato, candidatos)
    if opcoes:
        a, b = opcoes
        return _falha(f"Achei {a} e {b} no WhatsApp. Para qual dos dois?", opcoes=opcoes)
    if melhor is None:
        return _falha(f"Não achei {contato} no WhatsApp.", vistos=nomes[:3] or None)

    # abre a conversa clicando no nome certo. O título aberto tem que ser IGUAL ao nome:
    # em 07/12/2026 "Mãe" abriu "Mãe da Bia Souza" (começa igual) e a mensagem foi
    # para a pessoa errada.
    snap_itens = nt.ler_snapshot(snapshot().get("snapshot", ""))
    alvo_nome = normalizar(melhor["nome"])
    linhas = [i for i in snap_itens if i["papel"] not in ("textbox", "searchbox", "combobox")
              and normalizar(i["nome"]).startswith(alvo_nome)]
    linhas.sort(key=lambda i: normalizar(i["nome"]) != alvo_nome)    # o nome exato primeiro
    aberta = False
    for linha in linhas[:4] or [None]:
        if linha:
            agir({"kind": "click", "ref": linha["ref"]})
        else:
            agir({"kind": "press", "key": "Enter"})      # abre o primeiro resultado
        time.sleep(1.0)
        aberto = avaliar(_TITULO_CONVERSA) or ""
        if nt.titulo_normal(aberto) == nt.titulo_normal(melhor["nome"]):
            aberta = True
            break
    if not aberta:
        return _falha(f"Não consegui abrir a conversa com {melhor['nome']}. Não enviei nada.")

    caixa = _caixa_mensagem(nt.ler_snapshot(snapshot().get("snapshot", "")))
    if not caixa:
        return _falha("Não achei a caixa de mensagem. Não enviei nada.")
    agir({"kind": "type", "ref": caixa["ref"], "text": texto, "submit": True})
    time.sleep(1.0)
    ultima = avaliar(_ULTIMA_ENVIADA) or ""
    certo = normalizar(texto)[:40] in normalizar(ultima)
    _esquecer_mapa()
    if not certo:
        return _ok(f"Mandei para {melhor['nome']}, mas não consegui conferir.", contato=melhor["nome"])
    return _ok(f"Mandei para {melhor['nome']}.", contato=melhor["nome"], verificado=True)


# ===========================================================================
# Lista para o Haiku
# ===========================================================================

def _f(nome, descricao, props, obrig, nivel, funcao, tempo=20):
    return Ferramenta(nome=nome, descricao=descricao,
                      parametros={"type": "object", "properties": props, "required": obrig},
                      nivel=nivel, funcao=funcao, tempo_maximo=tempo, tags=["navegador"])


_REF = {"type": "integer", "description": "Número do elemento, tirado da última ler_pagina."}

FERRAMENTAS = [
    _f("abrir_navegador",
       "Abre o navegador PRÓPRIO do Atlas (escondido, onde ele mexe nas páginas e onde o usuário "
       "já entrou nas contas). Só para quando VOCÊ precisa pesquisar, ler ou ver um site. Se o "
       "usuário pedir \"abre o Chrome\"/\"abre o navegador\", é o Chrome DELE: use abrir_app.",
       {"endereco": {"type": "string", "description": "Opcional: site ou nome (youtube, netflix...)."}},
       [], Nivel.LIVRE, abrir_navegador, 50),
    _f("ir_para", "Vai para um site no Chrome do Atlas (endereço ou nome conhecido).",
       {"endereco": {"type": "string"}}, ["endereco"], Nivel.LIVRE, ir_para, 50),
    _f("ler_pagina",
       "Lê a página aberta no Chrome do Atlas: lista curta e numerada de links, botões e campos. "
       "Use os números em clicar/digitar. Leia de novo depois que a página mudar.",
       {"filtro": {"type": "string", "description": "Opcional: só itens com estas palavras."},
        "com_texto": {"type": "boolean", "description": "Também traz um trecho do texto da página."}},
       [], Nivel.LIVRE, ler_pagina, 25),
    _f("clicar",
       "Clica num link ou botão pelo número da ler_pagina. Botões de enviar, comprar, pagar, "
       "assinar ou apagar não são clicados aqui: use clicar_confirmando.",
       {"ref": _REF}, ["ref"], Nivel.LIVRE, clicar),
    _f("clicar_confirmando",
       "Clica num botão de enviar, comprar, pagar, assinar, confirmar ou apagar. Precisa do sim "
       "do usuário: diga em que vai clicar e pergunte 'posso?'.",
       {"ref": _REF}, ["ref"], Nivel.CONFIRMA, clicar_confirmando),
    _f("digitar",
       "Escreve num campo da página pelo número da ler_pagina; enter=true aperta Enter (buscar). "
       "Nunca escreve senha, cartão ou código.",
       {"ref": _REF, "texto": {"type": "string"}, "enter": {"type": "boolean"}},
       ["ref", "texto"], Nivel.LIVRE, digitar),
    _f("rolar", "Rola a página do Chrome do Atlas.",
       {"direcao": {"type": "string", "enum": ["baixo", "cima", "inicio", "fim"]}},
       [], Nivel.LIVRE, rolar, 10),
    _f("voltar", "Volta para a página anterior no Chrome do Atlas.", {}, [], Nivel.LIVRE, voltar, 10),
    _f("pausar_video", "Pausa ou continua o vídeo/filme que está tocando no Chrome do Atlas.",
       {}, [], Nivel.LIVRE, pausar_video, 10),
    _f("tela_cheia_video", "Liga ou desliga a tela cheia do vídeo no Chrome do Atlas (para a janela inteira de qualquer app, use tela_cheia).",
       {}, [], Nivel.LIVRE, tela_cheia, 10),
    _f("fechar_aba", "Fecha a aba atual do Chrome do Atlas.", {}, [], Nivel.LIVRE, fechar_aba, 10),
    _f("fechar_navegador",
       "Fecha o navegador do Atlas inteiro (\"fecha o teu Chrome\"). Não mexe no Chrome do usuário.",
       {}, [], Nivel.LIVRE, fechar_navegador, 15),
    _f("assistir",
       "Coloca um filme, série ou vídeo para tocar NO PC (só quando o usuário pedir no PC ou no computador; o padrão é a TV, com assistir_na_tv): busca no serviço, acha o título certo e dá "
       "play. O áudio do usuário vem com erro de transcrição: passe o título OFICIAL corrigido "
       "em português (ex.: 'divertida mente dois' -> 'Divertida Mente 2') e, se souber, o "
       "original. onde=auto tenta os streamings na ordem e o YouTube por último.",
       {"titulo": {"type": "string"},
        "onde": {"type": "string",
                 "enum": ["auto", "netflix", "prime", "disney", "max", "globoplay", "youtube"]},
        "titulo_original": {"type": "string", "description": "Opcional: título original (inglês)."}},
       ["titulo"], Nivel.LIVRE, assistir, 60),
    _f("enviar_whatsapp",
       "Manda uma mensagem no WhatsApp Web do Chrome do Atlas: abre a conversa pelo nome do "
       "contato, escreve e envia. Se o usuário pediu para mandar, MANDE DIRETO, sem perguntar "
       "'posso?' (o pedido dele já é o sim); depois diga curto para quem foi. Só pergunte antes "
       "se não souber o contato ou o que mandar. Escreva o texto NO JEITO DO USUÁRIO com aquela "
       "pessoa: antes, abra ler_memoria('pessoas/contatos-whatsapp.md').",
       {"contato": {"type": "string",
                    "description": "Como o contato está salvo, do jeito que o usuário falou "
                                   "('Mãe', 'Pai', 'Vó'). Nunca troque pelo nome completo da "
                                   "pessoa que está na memória."},
        "texto": {"type": "string"}},
       ["contato", "texto"], Nivel.AVISA, enviar_whatsapp, 60),
]
