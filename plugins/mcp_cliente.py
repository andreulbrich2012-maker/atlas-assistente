"""Cliente MCP mínimo: o Atlas USA servidores MCP (sem dependência nova).

Fala JSON-RPC 2.0 de dois jeitos:
  - stdio: sobe o servidor como processo (uma mensagem JSON por linha);
  - HTTP "streamable": POST na URL; a resposta vem em JSON ou em SSE (text/event-stream).

Uso:
    c = cliente(comando="python", args=["servidor.py"])   # ou cliente(url="https://...")
    c.iniciar()                      # initialize + notifications/initialized
    for t in c.listar(): ...         # tools/list (com paginação)
    ok, texto = c.chamar("somar", {"a": 1, "b": 2})
    c.fechar()
"""
from __future__ import annotations

import collections
import itertools
import json
import logging
import os
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from typing import Optional

from plataforma import sistema as plat_sistema

log = logging.getLogger("atlas.plugins.mcp")

VERSAO = "2025-06-18"
CLIENTE = {"name": "atlas", "version": "1"}


class ErroMCP(RuntimeError):
    pass


class _Base:
    def __init__(self, tempo: float = 30):
        self.tempo = tempo
        self._ids = itertools.count(1)
        self.info_servidor: dict = {}

    def pedir(self, metodo: str, params: Optional[dict] = None, tempo: Optional[float] = None):
        raise NotImplementedError

    def avisar(self, metodo: str, params: Optional[dict] = None):
        raise NotImplementedError

    def iniciar(self) -> dict:
        r = self.pedir("initialize", {"protocolVersion": VERSAO, "capabilities": {},
                                      "clientInfo": CLIENTE})
        self.info_servidor = r if isinstance(r, dict) else {}
        self.avisar("notifications/initialized")
        return self.info_servidor

    def listar(self) -> list:
        ferramentas, cursor = [], None
        for _ in range(50):                     # paginação (com limite, por segurança)
            r = self.pedir("tools/list", {"cursor": cursor} if cursor else {}) or {}
            ferramentas += [t for t in r.get("tools") or [] if isinstance(t, dict) and t.get("name")]
            cursor = r.get("nextCursor")
            if not cursor:
                break
        return ferramentas

    def chamar(self, nome: str, argumentos: Optional[dict] = None,
               tempo: Optional[float] = None) -> tuple:
        """(ok, texto). O texto junta as partes de texto da resposta."""
        r = self.pedir("tools/call", {"name": nome, "arguments": argumentos or {}}, tempo) or {}
        partes = []
        for c in r.get("content") or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "text":
                partes.append(str(c.get("text", "")))
            elif c.get("type") == "resource":
                rec = c.get("resource") or {}
                partes.append(str(rec.get("text") or rec.get("uri") or ""))
            else:
                partes.append(f"[{c.get('type', 'conteúdo')}]")
        if not partes and r.get("structuredContent") is not None:
            partes.append(json.dumps(r["structuredContent"], ensure_ascii=False))
        return not r.get("isError", False), "\n".join(p for p in partes if p).strip()

    def fechar(self):
        pass

    @staticmethod
    def _resultado(msg: dict):
        if "error" in msg:
            e = msg["error"] or {}
            raise ErroMCP(str(e.get("message") or e))
        return msg.get("result")


class ClienteStdio(_Base):
    """Servidor MCP como processo filho."""

    def __init__(self, comando: str, args: Optional[list] = None, env: Optional[dict] = None,
                 cwd: Optional[str] = None, tempo: float = 30):
        super().__init__(tempo)
        ambiente = dict(os.environ)
        ambiente.update({str(k): str(v) for k, v in (env or {}).items()})
        # shutil.which acha também o npx.cmd/uvx.exe do Windows (o Popen sozinho não acha .cmd)
        programa = shutil.which(comando, path=ambiente.get("PATH")) or comando
        try:
            self.proc = subprocess.Popen(
                [programa, *[str(a) for a in (args or [])]], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=ambiente,
                **plat_sistema.opcoes_destacado())
        except OSError as e:
            raise ErroMCP(f"não consegui rodar {comando}: {e.strerror or e}") from e
        self._esperando: dict = {}
        self._trava = threading.Lock()
        self.erros = collections.deque(maxlen=20)          # últimas linhas do stderr
        threading.Thread(target=self._ler, daemon=True, name="mcp-stdout").start()
        threading.Thread(target=self._ler_erros, daemon=True, name="mcp-stderr").start()

    def _ler(self):
        for linha in self.proc.stdout:
            try:
                msg = json.loads(linha)
            except ValueError:
                continue
            if not isinstance(msg, dict) or "id" not in msg or "method" in msg:
                if isinstance(msg, dict) and "method" in msg and "id" in msg:
                    self._mandar({"jsonrpc": "2.0", "id": msg["id"],        # ex.: ping
                                  "result": {}} if msg["method"] == "ping" else
                                 {"jsonrpc": "2.0", "id": msg["id"],
                                  "error": {"code": -32601, "message": "não suportado"}})
                continue
            espera = self._esperando.pop(msg["id"], None)
            if espera is not None:
                espera[1].append(msg)
                espera[0].set()
        for evento, caixa in list(self._esperando.values()):   # processo morreu
            evento.set()

    def _ler_erros(self):
        for linha in self.proc.stderr:
            self.erros.append(linha.decode("utf-8", "replace").rstrip()[:300])

    def _mandar(self, msg: dict):
        dados = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        with self._trava:
            try:
                self.proc.stdin.write(dados)
                self.proc.stdin.flush()
            except (OSError, ValueError) as e:
                raise ErroMCP("o servidor MCP fechou") from e

    def pedir(self, metodo, params=None, tempo=None):
        if self.proc.poll() is not None:
            raise ErroMCP(self._motivo_morte())
        ident = next(self._ids)
        evento, caixa = threading.Event(), []
        self._esperando[ident] = (evento, caixa)
        msg = {"jsonrpc": "2.0", "id": ident, "method": metodo}
        if params is not None:
            msg["params"] = params
        self._mandar(msg)
        if not evento.wait(tempo or self.tempo):
            self._esperando.pop(ident, None)
            raise ErroMCP(f"o servidor MCP não respondeu a {metodo}")
        if not caixa:
            raise ErroMCP(self._motivo_morte())
        return self._resultado(caixa[0])

    def avisar(self, metodo, params=None):
        msg = {"jsonrpc": "2.0", "method": metodo}
        if params is not None:
            msg["params"] = params
        self._mandar(msg)

    def _motivo_morte(self) -> str:
        fim = self.erros[-1] if self.erros else ""
        return "o servidor MCP parou" + (f": {fim}" if fim else "")

    @property
    def vivo(self) -> bool:
        return self.proc.poll() is None

    def fechar(self):
        if self.proc.poll() is not None:
            return
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(2)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(2)


class ClienteHttp(_Base):
    """Servidor MCP remoto (transporte HTTP streamable)."""

    def __init__(self, url: str, cabecalhos: Optional[dict] = None, tempo: float = 30):
        super().__init__(tempo)
        if not url.startswith(("https://", "http://127.0.0.1", "http://localhost", "http://[::1]")):
            raise ErroMCP("a URL do MCP precisa ser https (ou local)")
        self.url = url
        self.cabecalhos = {str(k): str(v) for k, v in (cabecalhos or {}).items()}
        self.sessao: Optional[str] = None

    def _post(self, msg: dict, tempo: Optional[float]):
        cab = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream",
               "MCP-Protocol-Version": VERSAO, **self.cabecalhos}
        if self.sessao:
            cab["Mcp-Session-Id"] = self.sessao
        pedido = urllib.request.Request(self.url, data=json.dumps(msg).encode("utf-8"),
                                        headers=cab, method="POST")
        try:
            r = urllib.request.urlopen(pedido, timeout=tempo or self.tempo)
        except urllib.error.HTTPError as e:
            raise ErroMCP(f"o servidor MCP respondeu {e.code}") from e
        except OSError as e:
            raise ErroMCP(f"não consegui falar com o servidor MCP ({e})") from e
        with r:
            self.sessao = r.headers.get("Mcp-Session-Id") or self.sessao
            tipo = r.headers.get("Content-Type", "")
            if "id" not in msg:
                return None
            if "text/event-stream" in tipo:
                dados = []
                for linha in r:
                    linha = linha.decode("utf-8", "replace").rstrip("\r\n")
                    if linha.startswith("data:"):
                        dados.append(linha[5:].strip())
                    elif not linha and dados:
                        m = json.loads("\n".join(dados))
                        dados = []
                        if isinstance(m, dict) and m.get("id") == msg["id"]:
                            return m
                if dados:
                    m = json.loads("\n".join(dados))
                    if isinstance(m, dict) and m.get("id") == msg["id"]:
                        return m
                raise ErroMCP("o servidor MCP não respondeu")
            corpo = r.read().decode("utf-8")
        m = json.loads(corpo) if corpo.strip() else {}
        if isinstance(m, list):
            m = next((x for x in m if isinstance(x, dict) and x.get("id") == msg["id"]), {})
        return m

    def pedir(self, metodo, params=None, tempo=None):
        msg = {"jsonrpc": "2.0", "id": next(self._ids), "method": metodo}
        if params is not None:
            msg["params"] = params
        return self._resultado(self._post(msg, tempo) or {})

    def avisar(self, metodo, params=None):
        msg = {"jsonrpc": "2.0", "method": metodo}
        if params is not None:
            msg["params"] = params
        self._post(msg, None)

    def fechar(self):
        if not self.sessao:
            return
        try:
            pedido = urllib.request.Request(self.url, method="DELETE",
                                            headers={"Mcp-Session-Id": self.sessao, **self.cabecalhos})
            urllib.request.urlopen(pedido, timeout=3).close()
        except Exception:
            pass
        self.sessao = None


def cliente(comando: str = "", args: Optional[list] = None, url: str = "",
            env: Optional[dict] = None, cwd: Optional[str] = None,
            cabecalhos: Optional[dict] = None, tempo: float = 30) -> _Base:
    if url:
        return ClienteHttp(url, cabecalhos, tempo)
    if comando:
        return ClienteStdio(comando, args, env, cwd, tempo)
    raise ErroMCP("falta o comando ou a URL do servidor MCP")
