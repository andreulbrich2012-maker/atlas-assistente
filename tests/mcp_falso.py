"""Servidor MCP + OAuth de mentira para os testes dos conectores (só 127.0.0.1, sem rede).

    s = ServidorFalso(tokens={"Bearer tok-ok"}, ferramentas=[...]).iniciar()
    s.url("/mcp")         # http://127.0.0.1:<porta>/mcp
    s.chamadas            # [(caminho, cabeçalho Authorization, corpo)]
    s.fechar()

Também tem: plugin_de_teste() — copia um plugin oficial para uma pasta temporária, troca as
URLs https dos servidores pelas do servidor falso e põe a ponte (qualquer_mcp) ao lado.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import re
import shutil
import sys
import threading
import urllib.parse
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXEMPLOS = RAIZ / "plugins" / "exemplos"
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

FERRAMENTAS = [
    {"name": "search_items", "description": "Search items.",
     "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "create_item", "description": "Create an item.",
     "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}}}},
    {"name": "delete_item", "description": "Delete an item.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}},
     "annotations": {"destructiveHint": True}},
]


class ServidorFalso:
    def __init__(self, tokens=None, ferramentas=None, dcr=True, escopos=("ler", "escrever")):
        self.tokens = set(tokens or [])          # Authorization aceitos (vazio = aberto)
        self.ferramentas = ferramentas or FERRAMENTAS
        self.dcr, self.escopos = dcr, list(escopos)
        self.chamadas: list = []
        self.registros: list = []
        self.autorizacoes: list = []
        self.trocas: list = []
        self._desafios: dict = {}
        self.proximo_token = "tok-oauth-1"
        self.recusar_registro = False

    # -- ciclo
    def iniciar(self):
        falso = self

        class T(http.server.BaseHTTPRequestHandler):
            def _json(self, status, dados, extra=None):
                corpo = json.dumps(dados).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):  # noqa: N802
                u = urllib.parse.urlparse(self.path)
                if u.path.startswith("/.well-known/oauth-protected-resource"):
                    return self._json(200, {"resource": falso.url("/mcp"),
                                            "authorization_servers": [falso.url("")],
                                            "scopes_supported": falso.escopos})
                if u.path == "/.well-known/oauth-authorization-server":
                    meta = {"issuer": falso.url(""), "authorization_endpoint": falso.url("/authorize"),
                            "token_endpoint": falso.url("/token")}
                    if falso.dcr:
                        meta["registration_endpoint"] = falso.url("/register")
                    return self._json(200, meta)
                if u.path == "/authorize":
                    q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
                    falso.autorizacoes.append(q)
                    falso._desafios["cod-1"] = q.get("code_challenge")
                    volta = q["redirect_uri"] + "?" + urllib.parse.urlencode(
                        {"code": "cod-1", "state": q.get("state", "")})
                    self.send_response(302)
                    self.send_header("Location", volta)
                    self.end_headers()
                    return
                self._json(404, {})

            def do_POST(self):  # noqa: N802
                tam = int(self.headers.get("Content-Length", 0))
                corpo = self.rfile.read(tam).decode()
                u = urllib.parse.urlparse(self.path)
                if u.path == "/register":
                    falso.registros.append(json.loads(corpo))
                    if falso.recusar_registro:
                        return self._json(403, {"error": "unapproved_client"})
                    return self._json(201, {"client_id": "cli-dcr"})
                if u.path == "/token":
                    q = {k: v[0] for k, v in urllib.parse.parse_qs(corpo).items()}
                    falso.trocas.append(q)
                    if q.get("grant_type") == "authorization_code":
                        esperado = falso._desafios.get(q.get("code"))
                        feito = base64.urlsafe_b64encode(hashlib.sha256(
                            q.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
                        if esperado != feito:
                            return self._json(400, {"error": "invalid_grant"})
                        falso.tokens.add(f"Bearer {falso.proximo_token}")
                        return self._json(200, {"access_token": falso.proximo_token,
                                                "refresh_token": "ref-1", "expires_in": 3600})
                    if q.get("grant_type") == "refresh_token" and q.get("refresh_token") == "ref-1":
                        falso.tokens.add("Bearer tok-renovado")
                        return self._json(200, {"access_token": "tok-renovado", "expires_in": 3600})
                    return self._json(400, {"error": "invalid_grant"})
                # MCP (qualquer outro caminho)
                autorizacao = self.headers.get("Authorization", "")
                msg = json.loads(corpo or "{}")
                falso.chamadas.append((u.path, autorizacao, msg))
                if falso.tokens and autorizacao not in falso.tokens:
                    return self._json(401, {"error": "invalid_token"},
                                      {"WWW-Authenticate": 'Bearer resource_metadata="x"'})
                if "id" not in msg:
                    self.send_response(202)
                    self.end_headers()
                    return
                m = msg.get("method")
                if m == "initialize":
                    res = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                           "serverInfo": {"name": "falso", "version": "1"}}
                elif m == "tools/list":
                    res = {"tools": falso.ferramentas}
                elif m == "tools/call":
                    p = msg.get("params") or {}
                    texto = f"{u.path}:{p.get('name')}:{json.dumps(p.get('arguments'), sort_keys=True)}"
                    res = {"content": [{"type": "text", "text": texto}], "isError": False}
                else:
                    return self._json(200, {"jsonrpc": "2.0", "id": msg["id"],
                                            "error": {"code": -32601, "message": "?"}})
                self._json(200, {"jsonrpc": "2.0", "id": msg["id"], "result": res},
                           {"Mcp-Session-Id": "s-1"})

            def do_DELETE(self):  # noqa: N802
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), T)
        self.porta = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        return self

    def url(self, caminho: str) -> str:
        return f"http://127.0.0.1:{self.porta}{caminho}"

    def fechar(self):
        self.http.shutdown()
        self.http.server_close()


def abrir_navegador_falso(url: str):
    """Faz o papel da pessoa: abre a página de login e o servidor falso já devolve o código."""
    import urllib.request
    urllib.request.urlopen(url, timeout=10).read()


def plugin_de_teste(nome: str, destino: Path, servidor: ServidorFalso) -> Path:
    """Copia o plugin para destino/<nome>, trocando https://<qualquer>/caminho pelo falso
    (mesmo caminho), e liga destino/qualquer_mcp à ponte de verdade (link simbólico)."""
    destino.mkdir(parents=True, exist_ok=True)
    alvo = destino / nome
    shutil.copytree(EXEMPLOS / nome, alvo, ignore=shutil.ignore_patterns("__pycache__"))
    toml = (alvo / "plugin.toml").read_text(encoding="utf-8")
    toml = re.sub(r'"(?:https://[a-z0-9.-]+|http://127\.0\.0\.1:3845)(/[^"]*)?"',
                  lambda m: f'"{servidor.url(m.group(1) or "/")}"', toml)
    (alvo / "plugin.toml").write_text(toml, encoding="utf-8")
    ponte = destino / "qualquer_mcp"
    if not ponte.exists():
        ponte.symlink_to(EXEMPLOS / "qualquer_mcp", target_is_directory=True)
    return alvo


NAVEGADOR = Path(__file__).resolve().parent / "navegador_falso.py"


class Ambiente:
    """Carregador do Atlas numa pasta temporária, com os plugins copiados por plugin_de_teste()."""

    def __init__(self, tmp: Path, monkeypatch, servidor: ServidorFalso, *nomes):
        from config import ajustes
        from executor.registro import Registro
        from plugins import carregador as mod
        monkeypatch.setattr(ajustes, "DADOS", tmp)
        # a ponte abre o "navegador" pela variável BROWSER: aqui é um script que faz o login
        monkeypatch.setenv("BROWSER", f"{sys.executable} {NAVEGADOR} %s")
        self.mod, self.servidor = mod, servidor
        oficiais = tmp / "oficiais"
        for nome in nomes:
            plugin_de_teste(nome, oficiais, servidor)
        self.car = mod.Carregador(Registro(pasta_dados=tmp, modulos=[]),
                                  pasta_plugins=tmp / "plugins", pasta_dados=tmp / "dados",
                                  mostrar=lambda t: True, pastas_oficiais=[oficiais])
        self.car.descobrir()
        self.registro = self.car.registro

    def ligar(self, nome: str, config=None, tokens=None):
        """Grava config e tokens, (re)liga e devolve o Resultado."""
        if self.car.plugins[nome].estado == self.mod.LIGADO:
            self.car.desligar(nome)
        if config:
            r = self.car.salvar_config(nome, config)
            assert r.ok, r.mensagem
        for servico, token in (tokens or {}).items():
            assert self.car.guardar_token(nome, servico, token).ok
        return self.car.ligar(nome, aceitar_permissoes=True)

    def ferramentas(self, nome: str) -> list:
        return sorted(self.car.plugins[nome].ferramentas)

    def fechar(self):
        for info in list(self.car.plugins.values()):
            self.car._desligar(info)


def conferir_manifesto(nome: str):
    """O plugin oficial lê sem erro, vem desligado, não é obrigatório e tem exemplos."""
    from plugins import carregador as mod
    info = mod.ler_manifesto(EXEMPLOS / nome, True)
    assert info.estado != mod.QUEBRADO, info.erro
    assert not info.obrigatorio and info.mcp is not None
    assert 1 <= len(info.exemplos) <= 5 and info.para
    assert info.descricao and len(info.descricao) < 400
    return info
