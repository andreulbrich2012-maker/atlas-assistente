"""TV Roku pela rede de casa (ECP, porta 8060).

Na TV é preciso ligar: Configurações → Sistema → Configurações avançadas →
Controle por apps móveis → Acesso à rede (padrão ou permissivo).

A TV é achada por SSDP (ST: roku:ecp) e o IP fica em <DADOS>/tv.json; dá para pôr o IP
na mão (definir_ip). Se o IP guardado parar de responder, procura de novo uma vez.
"""
import json
import logging
import socket
import time
import urllib.parse
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from pathlib import Path

import requests

from executor.ferramentas._comum import normalizar

log = logging.getLogger("atlas.tv")

PORTA = 8060
SSDP = ("239.255.255.250", 1900)
TEMPO = 4.0
ESPERA_ACORDAR = 2.0     # segundos entre o 1º pedido (que acorda a TV) e o 2º

SEM_TV = ("A TV não respondeu. Liga a TV e confere se está ativado em Configurações, Sistema, "
          "Configurações avançadas, Controle por apps móveis.")
RECUSOU = ("A TV recusou o comando. Em Configurações, Sistema, Configurações avançadas, "
           "Controle por apps móveis, deixa o acesso à rede como padrão ou permissivo.")

# nomes falados -> nome do app na Roku
APELIDOS = {
    "prime": "Prime Video", "amazon": "Prime Video", "prime video": "Prime Video",
    "disney": "Disney Plus", "disney plus": "Disney Plus", "disney+": "Disney Plus",
    "globo": "Globoplay", "globoplay": "Globoplay", "youtube": "YouTube",
    "netflix": "Netflix", "max": "Max", "hbo": "Max", "hbo max": "Max",
    "spotify": "Spotify", "crunchyroll": "Crunchyroll", "paramount": "Paramount Plus",
    "apple": "Apple TV", "pluto": "Pluto TV", "twitch": "Twitch",
    # entradas HDMI (a Roku lista como apps "tvin"): o Nintendo está na HDMI 1
    "nintendo": "Nintendo Switch", "switch": "Nintendo Switch", "nintendo switch": "Nintendo Switch",
    "videogame": "Nintendo Switch", "video game": "Nintendo Switch", "console": "Nintendo Switch",
    "hdmi do nintendo": "Nintendo Switch", "hdmi 1": "Nintendo Switch", "hdmi1": "Nintendo Switch",
    "tv aberta": "TV ao vivo", "tv ao vivo": "TV ao vivo", "antena": "TV ao vivo",
}

# botões que a Roku aceita em /keypress (com apelidos em português)
BOTOES = {
    "home": "Home", "inicio": "Home", "voltar": "Back", "back": "Back", "ok": "Select",
    "select": "Select", "selecionar": "Select", "cima": "Up", "up": "Up", "baixo": "Down",
    "down": "Down", "esquerda": "Left", "left": "Left", "direita": "Right", "right": "Right",
    "play": "Play", "pause": "Play", "pausar": "Play", "tocar": "Play", "avancar": "Fwd",
    "fwd": "Fwd", "rev": "Rev", "retroceder": "Rev", "voltar replay": "InstantReplay",
    "replay": "InstantReplay", "info": "Info", "opcoes": "Info", "asterisco": "Info",
    "volumeup": "VolumeUp", "volumedown": "VolumeDown", "volumemute": "VolumeMute",
    "mute": "VolumeMute", "mudo": "VolumeMute", "poweron": "PowerOn", "poweroff": "PowerOff",
    "power": "Power", "apagar": "Backspace", "backspace": "Backspace", "buscar": "Search",
    "search": "Search", "enter": "Enter", "canal acima": "ChannelUp", "canal abaixo": "ChannelDown",
    "channelup": "ChannelUp", "channeldown": "ChannelDown",
}


class SemTV(Exception):
    """A TV não respondeu (desligada, fora da rede ou sem o controle por apps)."""


class Recusou(Exception):
    """A TV respondeu 403: o 'Controle por apps móveis' está limitado ou desligado."""


def descobrir(tempo: float = 3.0) -> list:
    """Procura Rokus: primeiro por SSDP; se nada (o roteador de casa bloqueia multicast),
    varre a /24 da rede de casa procurando a porta 8060. Devolve 'ip:porta' de cada uma."""
    achadas = descobrir_ssdp(tempo)
    return achadas or varrer_lan()


def _ips_da_lan() -> list:
    """Redes /24 de casa deste PC: ["10.0.0.5", ...] (os IPs deste PC)."""
    try:
        from celular.servidor import enderecos
        ip = enderecos().get("lan")
        return [ip] if ip else []
    except Exception:
        return []


def _e_roku(endereco: str) -> bool:
    try:
        r = requests.get(f"http://{endereco}/query/device-info", timeout=1.5)
        raiz = ET.fromstring(r.content)
    except Exception:
        return False
    return raiz.tag == "device-info" and (
        "roku" in (raiz.findtext("vendor-name") or "").lower()
        or raiz.find("is-tv") is not None or raiz.find("friendly-device-name") is not None)


def varrer_lan(meus_ips: list | None = None, porta: int = PORTA, tempo: float = 0.5,
               threads: int = 32) -> list:
    """Testa TCP na porta 8060 em toda a /24 (timeout curto) e confirma com /query/device-info."""
    from concurrent.futures import ThreadPoolExecutor
    meus_ips = _ips_da_lan() if meus_ips is None else meus_ips
    candidatos = []
    for meu in meus_ips:
        base = meu.rsplit(".", 1)[0]
        candidatos += [f"{base}.{i}" for i in range(1, 255) if f"{base}.{i}" != meu]

    def porta_aberta(ip):
        try:
            with socket.create_connection((ip, porta), timeout=tempo):
                return ip
        except OSError:
            return None

    with ThreadPoolExecutor(threads) as grupo:
        abertos = [ip for ip in grupo.map(porta_aberta, candidatos) if ip]
    return [f"{ip}:{porta}" for ip in abertos if _e_roku(f"{ip}:{porta}")]


def descobrir_ssdp(tempo: float = 3.0) -> list:
    """Procura Rokus na rede por SSDP. Devolve 'ip:porta' de cada uma achada."""
    pedido = ("M-SEARCH * HTTP/1.1\r\nHost: 239.255.255.250:1900\r\n"
              "Man: \"ssdp:discover\"\r\nST: roku:ecp\r\nMX: 2\r\n\r\n").encode()
    achadas = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        s.settimeout(0.5)
        s.sendto(pedido, SSDP)
        fim = time.time() + tempo
        while time.time() < fim:
            try:
                dados, _ = s.recvfrom(2048)
            except socket.timeout:
                continue
            for linha in dados.decode(errors="ignore").splitlines():
                if linha.lower().startswith("location:"):
                    url = urllib.parse.urlparse(linha.split(":", 1)[1].strip())
                    if url.netloc and url.netloc not in achadas:
                        achadas.append(url.netloc)
    finally:
        s.close()
    return achadas


class Roku:
    def __init__(self, endereco: str):
        endereco = endereco.strip().removeprefix("http://").rstrip("/")
        if ":" not in endereco:
            endereco += f":{PORTA}"
        self.endereco = endereco
        self.base = f"http://{endereco}"

    # ---------- HTTP ----------
    def _pedir(self, metodo: str, caminho: str, **kw) -> requests.Response:
        try:
            r = requests.request(metodo, self.base + caminho, timeout=TEMPO, **kw)
        except requests.RequestException as e:
            raise SemTV(str(e)) from e
        if r.status_code == 403:
            raise Recusou()
        if r.status_code >= 400:
            raise SemTV(f"HTTP {r.status_code}")
        return r

    def _xml(self, caminho: str) -> ET.Element:
        r = self._pedir("GET", caminho)
        try:
            return ET.fromstring(r.content)
        except ET.ParseError as e:
            raise SemTV("resposta estranha") from e

    # ---------- consultas ----------
    def info(self) -> dict:
        raiz = self._xml("/query/device-info")
        return {f.tag: (f.text or "") for f in raiz}

    def apps(self) -> list:
        """[{"id": "12", "nome": "Netflix", "tipo": "appl"}, ...]"""
        return [{"id": a.get("id"), "nome": (a.text or "").strip(), "tipo": a.get("type", "")}
                for a in self._xml("/query/apps").findall("app")]

    def app_ativo(self) -> dict | None:
        app = self._xml("/query/active-app").find("app")
        if app is None:
            return None
        return {"id": app.get("id"), "nome": (app.text or "").strip(), "tipo": app.get("type", "")}

    def tocador(self) -> dict:
        p = self._xml("/query/media-player")
        dados = {"estado": p.get("state", "")}
        plugin = p.find("plugin")
        if plugin is not None:
            dados["app"] = plugin.get("name", "")
        for campo in ("position", "duration"):
            el = p.find(campo)
            if el is not None and el.text:
                try:
                    dados[campo] = int(el.text.split()[0]) / 1000.0
                except ValueError:
                    pass
        return dados

    # ---------- comandos ----------
    def apertar(self, botao: str):
        self._pedir("POST", "/keypress/" + urllib.parse.quote(botao, safe=""))

    def abrir(self, app_id: str, parametros: dict | None = None):
        self._pedir("POST", f"/launch/{urllib.parse.quote(str(app_id), safe='')}",
                    params=parametros or None)

    def buscar_e_abrir(self, titulo: str, provedores: list, tipo: str = "",
                       temporada: int = 0):
        """Busca pela Roku e abre o título no primeiro app da lista que tiver ele
        (provider-id com vários ids + launch=true: a Roku sabe onde cada título está)."""
        params = {"keyword": titulo, "title": titulo, "launch": "true",
                  "provider-id": ",".join(str(p) for p in provedores)}
        if tipo:
            params["type"] = tipo                      # "movie" ou "tv-show"
        if temporada:
            params["season"] = str(temporada)
        self._pedir("POST", "/search/browse", params=params)

    def buscar(self, texto: str, provedor: str | None = None):
        params = {"keyword": texto}
        if provedor:
            params["provider-id"] = provedor
            params["launch"] = "true"
        self._pedir("POST", "/search/browse", params=params)

    def digitar(self, texto: str):
        for letra in texto:
            self.apertar("Lit_" + letra)

    # ---------- nomes ----------
    def achar_app(self, nome: str) -> dict | None:
        return achar_app(nome, self.apps())


def achar_app(nome: str, apps: list) -> dict | None:
    """Nome aproximado: 'prime' -> Prime Video, 'disnei' -> Disney Plus."""
    alvo = normalizar(nome)
    if not alvo:
        return None
    oficial = normalizar(APELIDOS.get(alvo, APELIDOS.get(nome.strip().lower(), alvo)))
    melhor, nota_melhor = None, 0.0
    for app in apps:
        n = normalizar(app["nome"])
        if n in (alvo, oficial):
            return app
        if n.startswith(oficial) or oficial in n.split() or (len(alvo) >= 3 and alvo in n):
            nota = 0.9
        else:
            primeira = n.split()[0] if n else ""
            nota = max(SequenceMatcher(None, alvo, n).ratio(), SequenceMatcher(None, oficial, n).ratio(),
                       SequenceMatcher(None, alvo, primeira).ratio() - 0.05)
        if nota > nota_melhor:
            melhor, nota_melhor = app, nota
    return melhor if nota_melhor >= 0.6 else None


# ---------------------------------------------------------------- endereço guardado
def _arquivo(pasta: Path | None = None) -> Path:
    if pasta is None:
        from config import ajustes
        pasta = ajustes.DADOS
    return Path(pasta) / "tv.json"


def endereco_guardado(pasta: Path | None = None) -> str | None:
    try:
        return json.loads(_arquivo(pasta).read_text(encoding="utf-8")).get("ip") or None
    except Exception:
        return None


def guardar_endereco(endereco: str, pasta: Path | None = None):
    arq = _arquivo(pasta)
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps({"ip": endereco}), encoding="utf-8")


def tv(pasta: Path | None = None, procurar: bool = True) -> Roku:
    """A Roku guardada; se não tem, procura na rede (e guarda)."""
    endereco = endereco_guardado(pasta)
    if endereco:
        return Roku(endereco)
    if procurar:
        achadas = descobrir()
        if achadas:
            guardar_endereco(achadas[0], pasta)
            log.info("TV Roku achada em %s", achadas[0])
            return Roku(achadas[0])
    raise SemTV("nenhuma TV achada")


def com_tv(acao, pasta: Path | None = None):
    """Roda acao(roku). Se o IP guardado não responde, procura a TV de novo uma vez."""
    roku = tv(pasta)
    try:
        return acao(roku)
    except SemTV:
        pass
    # TV em descanso: o 1º pedido acorda o Wi-Fi dela e o 2º já vai (visto várias vezes no
    # log: "A TV não respondeu" e o "tenta de novo" dava certo)
    time.sleep(ESPERA_ACORDAR)
    try:
        return acao(roku)
    except SemTV:
        achadas = descobrir(1.5)
        novas = [a for a in achadas if a != roku.endereco]
        if not novas:
            raise
        guardar_endereco(novas[0], pasta)
        log.info("TV Roku mudou de endereço: %s", novas[0])
        return acao(Roku(novas[0]))
