# SPDX-License-Identifier: MIT
"""Pacote Streamer: OBS pelo obs-websocket v5 e chat da Twitch (leitura anônima por IRC).

- OBS: uma conexão curta por pedido (abre, identifica, pede, fecha). Autenticação do v5:
  segredo = base64(sha256(senha + salt)); resposta = base64(sha256(segredo + challenge)).
  A senha é um login (servico "obs"), nunca vai para o log nem para a ilha.
- Twitch: uma thread conecta em irc.chat.twitch.tv:6667 como justinfan (anônimo, só leitura),
  entra no canal e guarda as últimas mensagens. Reconecta sozinha, esperando cada vez mais.
- OBS fechado ou sem rede = resposta educada, nunca erro.
"""
from __future__ import annotations

import base64
import collections
import hashlib
import json
import re
import socket
import threading
import uuid

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

TEMPO = 4.0


# ------------------------------------------------------------------ OBS (obs-websocket v5)

class ErroObs(Exception):
    """Erro já com a frase educada para falar."""


def resposta_auth(senha: str, salt: str, challenge: str) -> str:
    segredo = base64.b64encode(hashlib.sha256((senha + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((segredo + challenge).encode()).digest()).decode()


def abrir_obs(url: str):
    """Abre o WebSocket (os testes trocam por um falso). Precisa de send(str), recv(timeout), close()."""
    from websockets.sync.client import connect
    return connect(url, open_timeout=TEMPO, close_timeout=1, max_size=4 * 1024 * 1024)


SEM_OBS = ("Não consegui falar com o OBS. Ele está aberto, com o servidor WebSocket ativado em "
           "Ferramentas, Configurações do servidor WebSocket?")


class Obs:
    def __init__(self):
        host = (plugin.configuracao("endereco", "localhost") or "localhost").strip()
        host = re.sub(r"^wss?://", "", host).rstrip("/")
        porta = int(plugin.configuracao("porta", 4455) or 4455)
        self.url = f"ws://{host}" if ":" in host else f"ws://{host}:{porta}"
        self.ws = None

    def __enter__(self):
        try:
            self.ws = abrir_obs(self.url)
            hello = json.loads(self.ws.recv(timeout=TEMPO))
        except Exception as e:
            self.fechar()
            raise ErroObs(SEM_OBS) from e
        if hello.get("op") != 0:
            self.fechar()
            raise ErroObs(SEM_OBS)
        d = {"rpcVersion": 1, "eventSubscriptions": 0}
        auth = (hello.get("d") or {}).get("authentication")
        if auth:
            senha = plugin.token("obs")
            if not senha:
                self.fechar()
                raise ErroObs("O OBS pede senha. Cole a senha do WebSocket em Configurar, no plugin Streamer.")
            d["authentication"] = resposta_auth(senha, auth["salt"], auth["challenge"])
        try:
            self.ws.send(json.dumps({"op": 1, "d": d}))
            ok = json.loads(self.ws.recv(timeout=TEMPO))
        except Exception:
            ok = {}
        if ok.get("op") != 2:
            self.fechar()
            raise ErroObs("O OBS recusou a senha. Confira a senha do WebSocket em Configurar."
                          if auth else SEM_OBS)
        return self

    def __exit__(self, *_):
        self.fechar()
        return False

    def fechar(self):
        if self.ws is not None:
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None

    def pedir(self, tipo: str, dados: dict | None = None) -> dict:
        rid = uuid.uuid4().hex
        msg = {"op": 6, "d": {"requestType": tipo, "requestId": rid}}
        if dados:
            msg["d"]["requestData"] = dados
        try:
            self.ws.send(json.dumps(msg))
            for _ in range(200):                           # pula eventos (op 5)
                r = json.loads(self.ws.recv(timeout=TEMPO))
                if r.get("op") == 7 and r["d"].get("requestId") == rid:
                    break
            else:
                raise TimeoutError
        except ErroObs:
            raise
        except Exception as e:
            raise ErroObs("O OBS parou de responder.") from e
        st = r["d"].get("requestStatus") or {}
        if not st.get("result"):
            raise ErroObs(f"O OBS não fez: {st.get('comment') or tipo}.")
        return r["d"].get("responseData") or {}


def com_obs(funcao):
    """Roda funcao(obs) e transforma qualquer erro em frase educada."""
    try:
        with Obs() as obs:
            return funcao(obs)
    except ErroObs as e:
        return Resultado(False, str(e))


def cenas(obs) -> tuple[list[str], str]:
    r = obs.pedir("GetSceneList")
    lista = [s["sceneName"] for s in sorted(r.get("scenes", []), key=lambda s: -s.get("sceneIndex", 0))]
    return lista, r.get("currentProgramSceneName", "")


def tempo_falado(timecode: str) -> str:
    """'01:23:45.678' -> '1 hora e 23 minutos'."""
    m = re.match(r"(\d+):(\d+):(\d+)", timecode or "")
    if not m:
        return ""
    h, mi = int(m.group(1)), int(m.group(2))
    if h:
        return f"{h} hora{'s' if h > 1 else ''}" + (f" e {mi} minuto{'s' if mi != 1 else ''}" if mi else "")
    return f"{mi} minuto{'s' if mi != 1 else ''}" if mi else "menos de um minuto"


# ------------------------------------------------------------------ ferramentas do OBS

@plugin.ferramenta(
    descricao="Diz se o streamer está ao vivo e/ou gravando no OBS, há quanto tempo, e a cena atual.",
    parametros={})
def streamer_status() -> Resultado:
    def fazer(obs):
        live = obs.pedir("GetStreamStatus")
        grav = obs.pedir("GetRecordStatus")
        _, atual = cenas(obs)
        partes = []
        if live.get("outputActive"):
            t = tempo_falado(live.get("outputTimecode", ""))
            partes.append("Ao vivo" + (f" há {t}" if t else ""))
        else:
            partes.append("Fora do ar")
        if grav.get("outputActive"):
            t = tempo_falado(grav.get("outputTimecode", ""))
            partes.append("gravação pausada" if grav.get("outputPaused") else
                          "gravando" + (f" há {t}" if t else ""))
        else:
            partes.append("sem gravar")
        msg = ", ".join(partes) + (f". Cena: {atual}." if atual else ".")
        return Resultado(True, msg, dados={
            "ao_vivo": bool(live.get("outputActive")), "gravando": bool(grav.get("outputActive")),
            "cena": atual})
    return com_obs(fazer)


@plugin.ferramenta(descricao="Lista as cenas do OBS e diz qual está no ar.", parametros={})
def streamer_cenas() -> Resultado:
    def fazer(obs):
        lista, atual = cenas(obs)
        if not lista:
            return Resultado(True, "O OBS não tem cenas.")
        return Resultado(True, f"{len(lista)} cenas: {b.lista_falada(lista)}. No ar: {atual}.",
                         dados={"cenas": lista, "atual": atual})
    return com_obs(fazer)


@plugin.ferramenta(
    descricao="Troca a cena que está no ar no OBS (ex.: 'jogo', 'só câmera', 'já volto').",
    parametros={"cena": {"type": "string"}},
    obrigatorios=["cena"], nivel="avisa")
def streamer_cena(cena: str) -> Resultado:
    def fazer(obs):
        lista, atual = cenas(obs)
        achada = b.achar([{"nome": n} for n in lista], cena)
        if not achada:
            return Resultado(False, f"Não achei a cena {cena}. Tenho: {b.lista_falada(lista)}.")
        nome = achada["nome"]
        if nome == atual:
            return Resultado(True, f"A cena {nome} já está no ar.")
        obs.pedir("SetCurrentProgramScene", {"sceneName": nome})
        return Resultado(True, f"Cena {nome} no ar.", dados={"cena": nome})
    return com_obs(fazer)


APELIDOS_AUDIO = {"mic1": ("microfone", "mic", "minha voz"),
                  "desktop1": ("audio do pc", "som do pc", "desktop", "audio da area de trabalho", "jogo", "som do jogo")}


@plugin.ferramenta(
    descricao=("Muta ou desmuta uma fonte de áudio do OBS (microfone, áudio do PC, música...). "
               "Sem dizer mutar ou desmutar, inverte."),
    parametros={"fonte": {"type": "string", "description": "'microfone', 'áudio do PC' ou o nome da fonte no OBS."},
                "mutar": {"type": "boolean", "description": "true muta, false desmuta."}},
    obrigatorios=["fonte"], nivel="avisa")
def streamer_audio(fonte: str, mutar: bool | None = None) -> Resultado:
    def fazer(obs):
        nomes = [i["inputName"] for i in obs.pedir("GetInputList").get("inputs", [])]
        achada = None
        alvo = b.normal(fonte)
        exatas = [n for n in nomes if b.normal(n) == alvo]
        if exatas:
            achada = exatas[0]
        else:
            for chave, apelidos in APELIDOS_AUDIO.items():
                if any(a in alvo for a in apelidos):
                    especiais = obs.pedir("GetSpecialInputs")
                    achada = especiais.get(chave) or None
                    break
        if not achada:
            a = b.achar([{"nome": n} for n in nomes], fonte)
            achada = a["nome"] if a else None
        if not achada:
            return Resultado(False, f"Não achei a fonte {fonte}. Tenho: {b.lista_falada(nomes[:8])}.")
        if mutar is None:
            mudo = obs.pedir("ToggleInputMute", {"inputName": achada}).get("inputMuted")
        else:
            obs.pedir("SetInputMute", {"inputName": achada, "inputMuted": bool(mutar)})
            mudo = bool(mutar)
        return Resultado(True, f"{achada} {'mutado' if mudo else 'com som'}.",
                         dados={"fonte": achada, "mudo": mudo})
    return com_obs(fazer)


@plugin.ferramenta(
    descricao="Começa ou para a gravação no OBS.",
    parametros={"acao": {"type": "string", "enum": ["comecar", "parar"]}},
    obrigatorios=["acao"], nivel="avisa")
def streamer_gravacao(acao: str) -> Resultado:
    def fazer(obs):
        ativo = obs.pedir("GetRecordStatus").get("outputActive")
        if acao == "comecar":
            if ativo:
                return Resultado(True, "Já está gravando.")
            obs.pedir("StartRecord")
            return Resultado(True, "Gravando.")
        if not ativo:
            return Resultado(True, "Não estava gravando.")
        r = obs.pedir("StopRecord")
        caminho = r.get("outputPath", "")
        if caminho:
            plugin.mostrar(f"🎥 {caminho}")
        return Resultado(True, "Gravação parada e salva.", dados={"arquivo": caminho})
    if acao not in ("comecar", "parar"):
        return Resultado(False, "Diga se é para começar ou parar a gravação.")
    return com_obs(fazer)


@plugin.ferramenta(
    descricao="Começa ou encerra a transmissão ao vivo (live) no OBS. Sempre confirme antes.",
    parametros={"acao": {"type": "string", "enum": ["comecar", "parar"]}},
    obrigatorios=["acao"], nivel="confirma")
def streamer_live(acao: str) -> Resultado:
    def fazer(obs):
        ativo = obs.pedir("GetStreamStatus").get("outputActive")
        if acao == "comecar":
            if ativo:
                return Resultado(True, "A live já está no ar.")
            obs.pedir("StartStream")
            return Resultado(True, "Live começando. Boa transmissão!")
        if not ativo:
            return Resultado(True, "Você não está ao vivo.")
        obs.pedir("StopStream")
        return Resultado(True, "Live encerrada.")
    if acao not in ("comecar", "parar"):
        return Resultado(False, "Diga se é para começar ou encerrar a live.")
    return com_obs(fazer)


# ------------------------------------------------------------------ chat da Twitch

IRC = ("irc.chat.twitch.tv", 6667)
RE_PRIVMSG = re.compile(r"^(?:@\S+ )?:(\w+)!\S+ PRIVMSG #(\w+) :(.*)$")


def abrir_socket(endereco, tempo):
    """Os testes trocam por um falso. Precisa de sendall(bytes), recv(n), close()."""
    return socket.create_connection(endereco, timeout=tempo)


def palavras_alerta() -> list[str]:
    return [b.normal(p) for p in re.split(r"[,;]", plugin.configuracao("palavras_alerta", "") or "")
            if b.normal(p)]


class Chat:
    def __init__(self):
        self.mensagens = collections.deque(maxlen=100)
        self.canal = ""
        self.conectado = False
        self._parar = threading.Event()
        self._thread = None
        self._sock = None

    def iniciar(self, canal: str):
        canal = re.sub(r"^.*twitch\.tv/", "", (canal or "").strip()).strip("#/ ").lower()
        if not re.fullmatch(r"\w{2,25}", canal):
            return False
        if self._thread and self._thread.is_alive() and canal == self.canal:
            return True
        self.parar()
        self.canal = canal
        self.mensagens.clear()
        self._parar = threading.Event()
        self._thread = threading.Thread(target=self._rodar, args=(self._parar,),
                                        name="atlas-twitch-chat", daemon=True)
        self._thread.start()
        return True

    def parar(self):
        self._parar.set()
        self.conectado = False
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._thread = None

    def _rodar(self, parar: threading.Event):
        espera = 2
        while not parar.is_set():
            try:
                self._sock = abrir_socket(IRC, 360)
                self._sock.sendall(f"NICK justinfan{12345}\r\nJOIN #{self.canal}\r\n".encode())
                espera = 2
                self.conectado = True
                resto = b""
                while not parar.is_set():
                    pedaco = self._sock.recv(4096)
                    if not pedaco:
                        break
                    resto += pedaco
                    *linhas, resto = resto.split(b"\r\n")
                    for linha in linhas:
                        resposta = self.processar_linha(linha.decode("utf-8", "replace"))
                        if resposta:
                            self._sock.sendall(resposta.encode())
            except Exception:
                pass
            finally:
                self.conectado = False
                if self._sock is not None:
                    try:
                        self._sock.close()
                    except Exception:
                        pass
                    self._sock = None
            parar.wait(espera)                           # sem rede: espera cada vez mais
            espera = min(espera * 2, 120)

    def processar_linha(self, linha: str) -> str | None:
        """Guarda a mensagem; devolve o que responder (PONG) ou None."""
        if linha.startswith("PING"):
            return "PONG" + linha[4:] + "\r\n"
        m = RE_PRIVMSG.match(linha)
        if not m:
            return None
        nick, texto = m.group(1), m.group(3).strip()
        self.mensagens.append({"hora": b.agora().strftime("%H:%M"), "nick": nick, "texto": texto})
        alvo = b.normal(texto)
        if any(re.search(rf"\b{re.escape(p)}\b", alvo) for p in palavras_alerta()):
            plugin.mostrar(f"💬 {nick}: {texto[:140]}")
        return None


chat = Chat()


@plugin.ferramenta(
    descricao=("Lê as últimas mensagens do chat da Twitch do canal configurado (o que o pessoal "
               "falou). Leitura anônima, não manda mensagem."),
    parametros={"quantas": {"type": "integer", "minimum": 1, "maximum": 20}})
def streamer_chat(quantas: int = 5) -> Resultado:
    canal = plugin.configuracao("canal_twitch", "") or ""
    if not canal.strip():
        return Resultado(False, "Diga o nome do seu canal da Twitch em Configurar, no plugin Streamer.")
    if not chat.iniciar(canal):
        return Resultado(False, "O nome do canal da Twitch em Configurar não parece certo.")
    ultimas = list(chat.mensagens)[-int(quantas or 5):]
    if not ultimas:
        if not chat.conectado:
            return Resultado(True, "Estou conectando no chat da Twitch. Pergunte de novo daqui a pouco.")
        return Resultado(True, "O chat está quieto, ninguém falou nada ainda.")
    texto = "; ".join(f"{m['nick']}: {m['texto'][:120]}" for m in ultimas)
    return Resultado(True, texto + ".", dados=ultimas)


@plugin.ao_ligar
def _ligar():
    canal = plugin.configuracao("canal_twitch", "") or ""
    if canal.strip():
        chat.iniciar(canal)


@plugin.ao_desligar
def _desligar():
    chat.parar()


@plugin.ao_mudar_configuracoes
def _mudou(novas: dict):
    canal = (novas.get("canal_twitch") or "").strip()
    if canal:
        chat.iniciar(canal)
    else:
        chat.parar()
