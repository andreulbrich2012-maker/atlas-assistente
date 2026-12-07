"""Servidor do celular e do relógio: FastAPI na porta 8765, numa thread do Atlas.

Escuta SÓ no IP da rede de casa (faixa privada de LAN), no do Tailscale (100.64.0.0/10) e no
127.0.0.1 — nunca em 0.0.0.0. Mesmo assim, um filtro recusa qualquer cliente de fora
dessas redes. Parado, não gasta CPU (o laço do asyncio só acorda quando chega pedido).

API (o app Android depende destes nomes; não mudar):
  GET  /api/ping                    sem token -> {"atlas": true, "versao": 1}
  POST /api/parear                  {"codigo", "aparelho", "nome"} -> {"token"}
  POST /api/falar   (multipart)     campo "audio" (wav/ogg/m4a/amr/opus) -> resposta
  POST /api/texto                   {"texto"} -> resposta
       resposta = {"ouvido", "resposta", "humor", "audio": "/api/audio/<id>.mp3"}
  GET  /api/audio/<id>.mp3          a voz da Thalita (guardada 10 min)
  GET  /api/estado                  {"estado", "humor", "tocando", "proximo_evento"}
  WS   /api/eventos?token=...       {"tipo": "aviso", "texto"} e {"tipo": "estado", ...}
  GET  /api/sessoes                 sessões do Claude no PC ->
       {"sessoes": [{"titulo", "atividade_em" (epoch s ou null), "remote" (bool)}]}
  POST /api/sessoes/remote          {"sessao": "<título>" | "todas"} -> {"ok", "mensagem", ...}
       (503 se o módulo executor.ferramentas.claude_sessoes ainda não existir)
  GET  /api/protocolos              {"protocolos": [{"nome", "titulo", "emoji", "cor", "descricao"}]}
  POST /api/protocolo               {"nome": "cheguei|sair|dormir|festa|ultron"} ->
       {"ok", "mensagem", "humor", "nome"}  (404 se o nome não existe; sem passar pelo Haiku)
  POST /api/notificacoes            {"notificacoes": [{"app", "pacote", "titulo", "texto",
       "quando" (epoch s), "sensivel", ["origem": "duet", "prioridade": true]}]}
       -> {"ok", "guardadas"}  (só na RAM, últimas 50; celular/notificacoes.py; o Atlas só lê
       quando o usuário pergunta — menos as do Claude Duet, que vão na hora para celular/duet.py)
Todas, menos ping e parear, pedem "Authorization: Bearer <token>".

A "ponte" é quem fala com o Atlas de verdade (celular/ponte.py); nos testes, uma falsa.
Ela precisa ter: conversar(texto) -> {"resposta", "humor"} (ou levantar Ocupado),
transcrever(wav) -> str, mp3(texto) -> bytes, estado() -> dict e protocolo(nome) -> dict.
"""
import asyncio
import ipaddress
import json
import logging
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

from fastapi import FastAPI, File, Header, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from celular.aparelhos import Aparelhos
from celular.notificacoes import CaixaNotificacoes

log = logging.getLogger("atlas.celular")

PORTA = 8765
VERSAO = 1
AUDIO_VALIDADE = 10 * 60
AUDIO_MAXIMO = 15 * 1024 * 1024          # 15 MB de gravação no máximo
# redes de casa (as faixas privadas dos roteadores: 192.168/16 e 10/8; a 172.16/12 fica de fora
# porque é a do Docker), o Tailscale e o próprio PC
REDES_LAN = [ipaddress.ip_network((0xC0A80000, 16)), ipaddress.ip_network("10.0.0.0/8")]
REDE_TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
REDES = REDES_LAN + [REDE_TAILSCALE, ipaddress.ip_network("127.0.0.1/32")]
IP_FREEBIND = getattr(socket, "IP_FREEBIND", 15)    # deixa ligar num IP que ainda não subiu


class Ocupado(Exception):
    """O Atlas já está numa conversa (pelo microfone do PC ou por outro aparelho)."""


def ip_permitido(host) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except (ValueError, TypeError):
        return False
    return any(ip in rede for rede in REDES)


# ---------------------------------------------------------------- rede
def enderecos() -> dict:
    """IPs deste PC agora: {"lan": "10.0.0.5", "tailscale": "100.64.0.7"} (pode faltar)."""
    achados = {}
    try:
        saida = subprocess.run(["ip", "-j", "-4", "addr"], capture_output=True, text=True,
                               timeout=3).stdout
        for interface in json.loads(saida or "[]"):
            for a in interface.get("addr_info", []):
                ip = ipaddress.ip_address(a.get("local", "0.0.0.0"))
                if ip in REDE_TAILSCALE:
                    achados.setdefault("tailscale", str(ip))
                elif any(ip in rede for rede in REDES_LAN):
                    achados.setdefault("lan", str(ip))
    except Exception:
        log.exception("Não consegui ler os IPs")
    if "tailscale" not in achados:
        try:
            ip = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True,
                                timeout=3).stdout.split()
            if ip and ip_permitido(ip[0]):
                achados["tailscale"] = ip[0]
        except Exception:
            pass
    return achados


def urls(porta: int = PORTA, ips: dict | None = None) -> dict:
    ips = enderecos() if ips is None else ips
    return {nome: f"http://{ip}:{porta}" for nome, ip in ips.items()}


# ---------------------------------------------------------------- eventos (websocket)
AVISOS_NO_RELOGIO = True     # o plugin "relogio" pode tirar os avisos do Atlas do pulso


class Eventos:
    """Empurra mensagens para os celulares/relógios conectados; publicar() vale de qualquer thread."""

    def __init__(self):
        self._filas = set()          # (asyncio.Queue, laço dela)
        self._tipos = {}             # (fila, laço) -> "celular" | "relogio"
        self._trava = threading.Lock()

    def entrar(self, fila, laco, tipo: str = ""):
        with self._trava:
            self._filas.add((fila, laco))
            self._tipos[(fila, laco)] = tipo

    def sair(self, fila, laco):
        with self._trava:
            self._filas.discard((fila, laco))
            self._tipos.pop((fila, laco), None)

    @property
    def conectados(self) -> int:
        return len(self._filas)

    def conectados_tipo(self, tipo: str) -> int:
        with self._trava:
            return sum(1 for t in self._tipos.values() if t == tipo)

    def publicar(self, mensagem: dict, so: str | None = None, menos: str | None = None):
        """so="relogio" manda só para os relógios; menos="relogio" para todos menos eles."""
        with self._trava:
            filas = [(f, l) for f, l in self._filas
                     if (so is None or self._tipos.get((f, l)) == so)
                     and (menos is None or self._tipos.get((f, l)) != menos)]
        for fila, laco in filas:
            if laco.is_closed():
                continue
            try:
                laco.call_soon_threadsafe(_por, fila, mensagem)
            except RuntimeError:
                pass

    def aviso(self, texto: str, so: str | None = None) -> int:
        """Manda o aviso (o aparelho vibra e mostra). Devolve para quantos foi."""
        menos = None if (so or AVISOS_NO_RELOGIO) else "relogio"
        self.publicar({"tipo": "aviso", "texto": texto}, so=so, menos=menos)
        with self._trava:
            return sum(1 for t in self._tipos.values()
                       if (so is None or t == so) and (menos is None or t != menos))


def _por(fila, mensagem):
    if fila.full():
        fila.get_nowait()            # celular lento: perde a mais velha
    fila.put_nowait(mensagem)


# ---------------------------------------------------------------- app
class Pareamento(BaseModel):
    codigo: str
    aparelho: str = "celular"
    nome: str = ""


class Texto(BaseModel):
    texto: str


class SessaoRemote(BaseModel):
    sessao: str


class Protocolo(BaseModel):
    nome: str


class Notificacoes(BaseModel):
    notificacoes: list[dict] = []


# ---------------------------------------------------------------- sessões do Claude
def _modulo_sessoes():
    """executor.ferramentas.claude_sessoes, importado só na hora (outro pedaço do Atlas o cria)."""
    try:
        from executor.ferramentas import claude_sessoes
    except ImportError:
        raise HTTPException(503, "As sessões do Claude ainda não estão disponíveis no PC.")
    return claude_sessoes


def _epoch(valor) -> float | None:
    """lastActivityAt pode vir em segundos, milissegundos ou texto ISO; devolve epoch em segundos."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor) / 1000 if valor > 1e11 else float(valor)
    if isinstance(valor, str) and valor.strip():
        from datetime import datetime, timezone
        try:
            d = datetime.fromisoformat(valor.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    return None


def resumir_sessao(s: dict) -> dict:
    """Só o que o app mostra: título, última atividade e se o Remote Control está ligado."""
    titulo = (s.get("title") or s.get("titulo") or "").strip() or "Sem título"
    return {"titulo": titulo,
            "atividade_em": _epoch(s.get("lastActivityAt")),
            "remote": bool(s.get("remoteControlUserEnabled"))}


def converter_para_wav(dados: bytes) -> bytes:
    """Qualquer áudio que o ffmpeg entenda -> wav 16 kHz mono (o que o Whisper gosta)."""
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000",
                        "-f", "wav", "pipe:1"], input=dados, capture_output=True, timeout=30)
    if r.returncode != 0 or len(r.stdout) < 100:
        raise ValueError("áudio inválido")
    return r.stdout


def criar_app(ponte, aparelhos: Aparelhos, eventos: Eventos, filtrar_ip: bool = True,
              notificacoes: CaixaNotificacoes | None = None) -> FastAPI:
    app = FastAPI(title="Atlas", docs_url=None, redoc_url=None, openapi_url=None)
    caixa = notificacoes if notificacoes is not None else CaixaNotificacoes()
    app.state.notificacoes = caixa
    audios = {}                       # id -> (quando, bytes do mp3)
    trava_audios = threading.Lock()

    def autorizar(authorization: str | None) -> dict:
        token = ""
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        a = aparelhos.conferir(token)
        if a is None:
            raise HTTPException(401, "Token inválido. Pareie de novo.")
        return a

    def guardar_audio(mp3: bytes) -> str:
        agora = time.time()
        ident = secrets.token_urlsafe(12)
        with trava_audios:
            for k in [k for k, (t, _) in audios.items() if agora - t > AUDIO_VALIDADE]:
                del audios[k]
            audios[ident] = (agora, mp3)
        return f"/api/audio/{ident}.mp3"

    def responder(ouvido: str) -> dict:
        try:
            r = ponte.conversar(ouvido)
        except Ocupado as e:
            raise HTTPException(409, str(e) or "O Atlas está ocupado. Tenta daqui a pouco.")
        except Exception:
            log.exception("Conversa pelo celular falhou")
            raise HTTPException(502, "Tive um problema para falar com a nuvem.")
        resposta = r.get("resposta", "")
        audio = None
        if resposta:
            try:
                mp3 = ponte.mp3(resposta)
                if mp3:
                    audio = guardar_audio(mp3)
            except Exception:
                log.exception("Voz para o celular falhou")
        return {"ouvido": ouvido, "resposta": resposta, "humor": r.get("humor") or "neutro",
                "audio": audio}

    if filtrar_ip:
        @app.middleware("http")
        async def so_de_casa(request, chamar):
            host = request.client.host if request.client else None
            if not ip_permitido(host):
                return JSONResponse({"detail": "Fora da rede."}, status_code=403)
            return await chamar(request)

    @app.get("/api/ping")
    def ping():
        return {"atlas": True, "versao": VERSAO}

    @app.post("/api/parear")
    def parear(p: Pareamento):
        token = aparelhos.parear(p.codigo, p.aparelho, p.nome)
        if not token:
            raise HTTPException(403, "Código errado ou vencido. Peça ao Atlas para parear de novo.")
        return {"token": token}

    @app.post("/api/texto")
    def texto(t: Texto, authorization: str | None = Header(None)):
        autorizar(authorization)
        frase = t.texto.strip()
        if not frase:
            raise HTTPException(400, "Texto vazio.")
        return responder(frase[:2000])

    @app.post("/api/falar")
    def falar(audio: UploadFile = File(...), authorization: str | None = Header(None)):
        autorizar(authorization)
        dados = audio.file.read(AUDIO_MAXIMO + 1)
        if len(dados) > AUDIO_MAXIMO:
            raise HTTPException(413, "Áudio grande demais.")
        try:
            wav = converter_para_wav(dados)
        except Exception:
            raise HTTPException(400, "Não consegui abrir esse áudio.")
        try:
            ouvido = (ponte.transcrever(wav) or "").strip()
        except Exception:
            log.exception("Transcrição do celular falhou")
            raise HTTPException(502, "Não consegui entender o áudio agora.")
        if not ouvido:
            return {"ouvido": "", "resposta": "Não ouvi nada. Fala de novo?", "humor": "confuso",
                    "audio": None}
        return responder(ouvido)

    @app.get("/api/audio/{nome}")
    def audio_mp3(nome: str, authorization: str | None = Header(None)):
        autorizar(authorization)
        ident = nome.removesuffix(".mp3")
        with trava_audios:
            item = audios.get(ident)
        if not item or time.time() - item[0] > AUDIO_VALIDADE:
            raise HTTPException(404, "Esse áudio já expirou.")
        return Response(item[1], media_type="audio/mpeg")

    @app.get("/api/estado")
    def estado(authorization: str | None = Header(None)):
        autorizar(authorization)
        return ponte.estado()

    @app.get("/api/sessoes")
    def sessoes(authorization: str | None = Header(None)):
        autorizar(authorization)
        mod = _modulo_sessoes()
        try:
            lista = mod.listar() or []
        except Exception:
            log.exception("Não consegui listar as sessões do Claude")
            raise HTTPException(502, "Não consegui ler as sessões do Claude agora.")
        resumo = [resumir_sessao(s) for s in lista if isinstance(s, dict)]
        resumo.sort(key=lambda s: s["atividade_em"] or 0, reverse=True)
        return {"sessoes": resumo}

    @app.post("/api/sessoes/remote")
    def sessoes_remote(p: SessaoRemote, authorization: str | None = Header(None)):
        autorizar(authorization)
        alvo = p.sessao.strip()
        if not alvo:
            raise HTTPException(400, "Diga qual sessão (ou \"todas\").")
        mod = _modulo_sessoes()
        try:
            if alvo.lower() != "todas":
                r = mod.ligar_remote(alvo) or {}
                return {"ok": bool(r.get("ok")), "mensagem": r.get("mensagem") or ""}
            titulos = [resumir_sessao(s)["titulo"] for s in (mod.listar() or [])
                       if isinstance(s, dict) and not s.get("remoteControlUserEnabled")]
            resultados = []
            for t in titulos:
                r = mod.ligar_remote(t) or {}
                resultados.append({"titulo": t, "ok": bool(r.get("ok")),
                                   "mensagem": r.get("mensagem") or ""})
        except Exception:
            log.exception("Não consegui ligar o Remote Control")
            raise HTTPException(502, "Não consegui ligar o Remote Control agora.")
        if not titulos:
            return {"ok": True, "mensagem": "Todas as sessões já estão com o Remote Control ligado.",
                    "resultados": []}
        certos = sum(r["ok"] for r in resultados)
        if certos == len(resultados):
            msg = f"Remote Control ligado em {certos} sessão(ões)."
        else:
            msg = f"Liguei em {certos} de {len(resultados)} sessões."
        return {"ok": certos == len(resultados), "mensagem": msg, "resultados": resultados}

    @app.get("/api/protocolos")
    def protocolos(authorization: str | None = Header(None)):
        autorizar(authorization)
        from celular.protocolos import PROTOCOLOS
        return {"protocolos": [dict(p) for p in PROTOCOLOS]}

    @app.post("/api/protocolo")
    def protocolo(p: Protocolo, authorization: str | None = Header(None)):
        autorizar(authorization)
        from celular.protocolos import NOMES
        nome = p.nome.strip().lower()
        if nome not in NOMES:
            raise HTTPException(404, "Não conheço esse protocolo.")
        try:
            r = ponte.protocolo(nome) or {}
        except Exception:
            log.exception("Protocolo %s falhou", nome)
            raise HTTPException(502, "O protocolo deu erro no PC.")
        return {"ok": bool(r.get("ok")), "mensagem": r.get("mensagem") or "",
                "humor": r.get("humor") or "neutro", "nome": nome}

    @app.post("/api/notificacoes")
    def receber_notificacoes(n: Notificacoes, authorization: str | None = Header(None)):
        autorizar(authorization)
        if len(n.notificacoes) > 50:
            raise HTTPException(413, "Notificações demais de uma vez.")
        return {"ok": True, "guardadas": caixa.guardar(n.notificacoes)}

    @app.websocket("/api/eventos")
    async def ws_eventos(ws: WebSocket, token: str = ""):
        host = ws.client.host if ws.client else None
        aparelho = None if (filtrar_ip and not ip_permitido(host)) else aparelhos.conferir(token)
        if aparelho is None:
            await ws.close(code=4401)
            return
        await ws.accept()
        laco = asyncio.get_running_loop()
        fila = asyncio.Queue(maxsize=50)
        eventos.entrar(fila, laco, aparelho.get("aparelho", ""))
        try:
            try:
                inicial = await laco.run_in_executor(None, ponte.estado)
                await ws.send_json({"tipo": "estado", **inicial})
            except Exception:
                log.exception("estado inicial do websocket")

            async def enviar():
                while True:
                    await ws.send_json(await fila.get())

            async def receber():          # só para saber quando o aparelho desconectou
                while True:
                    await ws.receive_text()

            tarefas = [asyncio.ensure_future(enviar()), asyncio.ensure_future(receber())]
            _, pendentes = await asyncio.wait(tarefas, return_when=asyncio.FIRST_COMPLETED)
            for t in pendentes:
                t.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            eventos.sair(fila, laco)

    return app


# ---------------------------------------------------------------- servidor em thread
_servidor = None


def servidor_atual() -> "ServidorCelular | None":
    """O servidor ligado pelo núcleo (as ferramentas usam)."""
    return _servidor


class ServidorCelular:
    def __init__(self, ponte, pasta: Path | None = None, porta: int = PORTA):
        if pasta is None:
            from config import ajustes
            pasta = ajustes.DADOS
        self.pasta = Path(pasta)
        self.porta = porta
        self.ponte = ponte
        self.aparelhos = Aparelhos(self.pasta)
        self.eventos = Eventos()
        self.notificacoes = CaixaNotificacoes()       # só na RAM (celular/notificacoes.py)
        self.app = criar_app(ponte, self.aparelhos, self.eventos, notificacoes=self.notificacoes)
        self.ips = {}
        self._uvicorn = None
        self._thread = None

    def _ips_conhecidos(self) -> dict:
        """IPs de agora + os da última vez (o Tailscale pode subir depois do Atlas)."""
        arquivo = self.pasta / "rede_celular.json"
        try:
            antigos = json.loads(arquivo.read_text(encoding="utf-8"))
        except Exception:
            antigos = {}
        agora = enderecos()
        try:
            arquivo.write_text(json.dumps({**antigos, **agora}), encoding="utf-8")
        except Exception:
            pass
        juntos = {k: v for k, v in {**antigos, **agora}.items() if ip_permitido(v)}
        return juntos

    def _soquete(self, ip: str):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.setsockopt(socket.IPPROTO_IP, IP_FREEBIND, 1)
        except OSError:
            pass
        s.bind((ip, self.porta))
        s.setblocking(False)
        return s

    def iniciar(self):
        global _servidor
        import uvicorn
        self.ips = self._ips_conhecidos()
        soquetes = []
        for ip in sorted(set(self.ips.values()) | {"127.0.0.1"}):
            try:
                soquetes.append(self._soquete(ip))
            except OSError as e:
                log.warning("Celular: não consegui escutar em %s:%d (%s)", ip, self.porta, e)
        if not soquetes:
            raise OSError("nenhum endereço livre para o servidor do celular")
        config = uvicorn.Config(self.app, log_level="warning", lifespan="off",
                                ws_ping_interval=25, ws_ping_timeout=20, access_log=False)
        self._uvicorn = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._uvicorn.run, kwargs={"sockets": soquetes},
                                        daemon=True, name="servidor-celular")
        self._thread.start()
        _servidor = self
        log.info("Servidor do celular em %s", ", ".join(f"{s.getsockname()[0]}:{self.porta}"
                                                         for s in soquetes))

    def parar(self):
        if self._uvicorn is not None:
            self._uvicorn.should_exit = True

    def urls(self) -> dict:
        return urls(self.porta)

    # chamados pelo núcleo, de qualquer thread
    def aviso(self, texto: str, so: str | None = None) -> int:
        return self.eventos.aviso(texto, so)

    def estado_mudou(self, estado: str):
        if self.eventos.conectados:
            try:
                self.eventos.publicar({"tipo": "estado", **self.ponte.estado()})
            except Exception:
                log.exception("estado para o celular")
