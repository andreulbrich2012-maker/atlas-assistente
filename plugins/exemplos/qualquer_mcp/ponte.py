# SPDX-License-Identifier: MIT
"""Ponte MCP do Atlas: um servidor MCP (stdio) que junta e repassa um ou mais servidores MCP.

Por que existe: a base de plugins fala com servidores MCP, mas os servidores das empresas
pedem login OAuth com "registro dinâmico de cliente" (RFC 7591) ou com um app da própria
pessoa (client_id), e um plugin às vezes junta vários serviços (GitHub e GitLab; Gmail,
Drive e Agenda). A ponte:
  - faz o login no navegador (PKCE), guarda o token só neste PC (pasta de dados do plugin,
    permissão 600) e renova sozinha;
  - aceita token colado (Bearer, ou Basic e-mail:token para a Atlassian);
  - junta as ferramentas de várias conexões (com o nome da conexão na frente);
  - tem o modo "só ler" e explica os erros em português.

Cada --servidor começa uma conexão; as opções seguintes valem para ela:

    python ponte.py --dados PASTA [--so-ler true] [--tempo 30] \\
        --servidor https://api.githubcopilot.com/mcp/ --id github --nome GitHub \\
            --ajuda-token "Crie em github.com/settings/tokens" \\
        --servidor https://gitlab.com/api/v4/mcp --id gitlab --nome GitLab --oauth --se true

  --id ID          nome curto (vai na frente das ferramentas quando há mais de uma conexão)
  --nome NOME      como o Atlas fala do serviço
  --oauth          sem token, dá para entrar pelo navegador (ferramenta entrar_na_conta)
  --cliente-id ID  usa o app da própria pessoa em vez do registro automático
  --grupo G        conexões do mesmo grupo dividem um login (ex.: os produtos do Google)
  --basico EMAIL   manda Authorization: Basic base64(EMAIL:token) em vez de Bearer
  --token-env VAR  servidor-comando: o token vai nesta variável de ambiente
  --se VALOR       "false"/vazio = conexão desligada nas configurações; "a=b" liga se a == b
  --filtro REGEX   só as ferramentas cujo nome casa
  --escopos "a b"  escopos OAuth fixos (senão a ponte pergunta ao servidor)
  --opcional       (geral) nada ligado ou conectado = nenhuma ferramenta, sem erro (para
                   plugin que também tem código próprio)

Tokens e segredos chegam por variáveis (não aparecem no ps): ATLAS_PONTE_TOKEN_<ID>
(ou ATLAS_PONTE_TOKEN) e ATLAS_PONTE_SEGREDO_<ID> (segredo do app, se houver).
Só usa a biblioteca padrão e o plugins/mcp_cliente.py do Atlas.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import re
import secrets
import shlex
import shutil
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# A raiz do Atlas: .../Atlas/plugins/exemplos/qualquer_mcp/ponte.py, ou (cópia em outra pasta)
# a do Python do Atlas (.../Atlas/.venv/bin/python), ou o PYTHONPATH.
for RAIZ in (Path(__file__).resolve().parents[3], Path(sys.executable).absolute().parents[2]):
    if (RAIZ / "plugins" / "mcp_cliente.py").is_file():
        if str(RAIZ) not in sys.path:
            sys.path.insert(0, str(RAIZ))
        break

from plugins import mcp_cliente  # noqa: E402

ENTRAR = "entrar_na_conta"
CONEXOES = "ver_conexoes"
TEMPO_LOGIN = 150                                     # segundos esperando a pessoa entrar
_LEITURA = re.compile(r"^(get|list|read|search|find|fetch|query|describe|show|view|retrieve|"
                      r"ler|listar|buscar|procurar|ver|mostrar|consultar)", re.I)
_PAGINA = ("<!doctype html><meta charset=utf-8><title>Atlas</title>"
           "<body style='background:#0b0b0c;color:#eee;font:18px sans-serif;text-align:center;"
           "padding-top:20vh'><h2>{}</h2><p>Pode fechar esta aba e voltar para o Atlas.</p>")
_LIGADO = ("1", "true", "sim", "yes", "on")


class Falha(Exception):
    """Erro com texto pronto para a pessoa ouvir."""


def _ligado(v) -> bool:
    v = str(v).strip().lower()
    if "=" in v:                                   # "valor=esperado" (uma escolha das configurações)
        valor, esperado = v.split("=", 1)
        return valor.strip() == esperado.strip()
    return v in _LIGADO


def _de(nome: str) -> str:
    """'de Notion', ou 'do servidor MCP' quando o serviço não tem nome."""
    return "do servidor MCP" if nome == "o servidor MCP" else f"de {nome}"


def _maiuscula(texto: str) -> str:
    """'o servidor MCP deu erro' -> 'O servidor MCP deu erro' (começo de frase)."""
    return texto[:1].upper() + texto[1:]


# ---------------------------------------------------------------- HTTP simples

def _http(url: str, dados=None, cabecalhos=None, tempo=20) -> tuple:
    """(status, json|None). Não levanta em 4xx/5xx (levanta OSError sem rede)."""
    corpo = None
    cab = {"Accept": "application/json", "User-Agent": "Atlas-MCP/1"}
    if isinstance(dados, dict) and (cabecalhos or {}).get("Content-Type") == "application/json":
        corpo = json.dumps(dados).encode()
    elif isinstance(dados, dict):
        corpo = urllib.parse.urlencode({k: v for k, v in dados.items() if v is not None}).encode()
        cab["Content-Type"] = "application/x-www-form-urlencoded"
    cab.update(cabecalhos or {})
    pedido = urllib.request.Request(url, data=corpo, headers=cab)
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            status, bruto = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, bruto = e.code, e.read() or b""
    try:
        js = json.loads(bruto.decode("utf-8")) if bruto.strip() else None
    except ValueError:
        js = None
    return status, js


def _poco(url: str, nome: str) -> list:
    """Endereços .well-known/<nome> de uma URL (com e sem o caminho, RFC 8414/9728)."""
    p = urllib.parse.urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    caminho = p.path.rstrip("/")
    lista = [f"{base}/.well-known/{nome}{caminho}"] if caminho else []
    return lista + [f"{base}/.well-known/{nome}"]


# ---------------------------------------------------------------- login (um por grupo)

class Conta:
    """Token OAuth de um grupo de conexões, em <dados>/conta_<grupo>.json (só neste PC)."""

    def __init__(self, dados: Path, grupo: str, urls: list, cliente_id: str = "",
                 segredo: str = "", abrir=None, escopos: str = ""):
        self.escopos_fixos = escopos.split()
        self.arquivo = Path(dados) / f"conta_{re.sub(r'[^a-z0-9_]', '_', grupo.lower())}.json"
        self.urls, self.cliente_id, self.segredo, self.abrir = urls, cliente_id, segredo, abrir
        self.info: dict = {}
        try:
            info = json.loads(self.arquivo.read_text(encoding="utf-8"))
            if isinstance(info, dict) and info.get("servidor") == urls[0] \
                    and info.get("cliente_fixo", "") == cliente_id:
                self.info = info
        except (OSError, ValueError):
            pass

    def salvar(self):
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.arquivo.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({**self.info, "servidor": self.urls[0], "cliente_fixo": self.cliente_id}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.arquivo)

    @property
    def recurso(self):
        return self.urls[0] if len(self.urls) == 1 else None      # RFC 8707 (um servidor só)

    def token(self):
        if not self.info.get("access_token"):
            return None
        vence = self.info.get("expira_em")
        if vence and time.time() > float(vence) - 60:
            self.renovar()
        return self.info.get("access_token")

    def renovar(self) -> bool:
        i = self.info
        if not (i.get("refresh_token") and i.get("token_url") and i.get("client_id")):
            return False
        try:
            status, js = _http(i["token_url"], {
                "grant_type": "refresh_token", "refresh_token": i["refresh_token"],
                "client_id": i["client_id"], "client_secret": i.get("client_secret") or None,
                "resource": self.recurso})
        except OSError:
            return False
        if status != 200 or not isinstance(js, dict) or not js.get("access_token"):
            return False
        self._guardar_token(js)
        return True

    def _guardar_token(self, js: dict):
        self.info["access_token"] = js["access_token"]
        if js.get("refresh_token"):
            self.info["refresh_token"] = js["refresh_token"]
        exp = js.get("expires_in")
        self.info["expira_em"] = time.time() + float(exp) if exp else None
        self.salvar()

    def descobrir(self) -> tuple:
        """(metadados do servidor de autorização, escopos pedidos pelos servidores MCP)."""
        autorizador, escopos = None, []
        for url in self.urls:
            for u in _poco(url, "oauth-protected-resource"):
                try:
                    status, js = _http(u, tempo=10)
                except OSError:
                    continue
                if status == 200 and isinstance(js, dict) and js.get("authorization_servers"):
                    autorizador = autorizador or str(js["authorization_servers"][0])
                    escopos += [str(e) for e in js.get("scopes_supported") or [] if e not in escopos]
                    break
        if not autorizador:
            p = urllib.parse.urlparse(self.urls[0])
            autorizador = f"{p.scheme}://{p.netloc}"
        for nome in ("oauth-authorization-server", "openid-configuration"):
            for u in _poco(autorizador, nome):
                try:
                    status, js = _http(u, tempo=10)
                except OSError:
                    continue
                if status == 200 and isinstance(js, dict) and js.get("authorization_endpoint"):
                    if not escopos and len(js.get("scopes_supported") or []) <= 12:
                        escopos = [str(e) for e in js.get("scopes_supported") or []]
                    return js, escopos
        raise Falha("Esse serviço não mostra como entrar pelo navegador. "
                    "Veja se dá para colar um token em Configurar.")

    def entrar(self, tempo: float = TEMPO_LOGIN) -> None:
        meta, escopos = self.descobrir()
        escopos = self.escopos_fixos or escopos
        estado = secrets.token_urlsafe(16)
        verificador = secrets.token_urlsafe(48)
        desafio = base64.urlsafe_b64encode(
            hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
        volta: dict = {}
        pronto = threading.Event()

        class Tratador(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if "code" not in q and "error" not in q:
                    self.send_response(404)
                    self.end_headers()
                    return
                volta.update({k: v[0] for k, v in q.items()})
                ok = q.get("state", [""])[0] == estado and "code" in q
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(_PAGINA.format("Pronto, entrou!" if ok else "Não deu certo.").encode())
                pronto.set()

            def log_message(self, *_a):           # nada de URL com código no log
                pass

        servidor = http.server.HTTPServer(("127.0.0.1", 0), Tratador)
        redirect = f"http://127.0.0.1:{servidor.server_address[1]}/"
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        try:
            if self.cliente_id:                         # app da própria pessoa
                reg = {"client_id": self.cliente_id, "client_secret": self.segredo or None}
            else:                                       # registro dinâmico (RFC 7591)
                if not meta.get("registration_endpoint"):
                    raise Falha("Esse serviço não deixa o Atlas se registrar sozinho. "
                                "Veja em Configurar como usar um app seu ou um token.")
                status, reg = _http(meta["registration_endpoint"], {
                    "client_name": "Atlas (assistente de voz)", "redirect_uris": [redirect],
                    "grant_types": ["authorization_code", "refresh_token"],
                    "response_types": ["code"], "token_endpoint_auth_method": "none"},
                    {"Content-Type": "application/json"})
                if status not in (200, 201) or not isinstance(reg, dict) or not reg.get("client_id"):
                    raise Falha("O serviço não aceitou o Atlas (ele só libera apps aprovados). "
                                "Veja em Configurar se dá para usar um token ou um app seu.")
            params = {"response_type": "code", "client_id": reg["client_id"],
                      "redirect_uri": redirect, "state": estado, "code_challenge": desafio,
                      "code_challenge_method": "S256", "resource": self.recurso}
            if escopos:
                params["scope"] = " ".join(escopos)
            if "google" in meta["authorization_endpoint"]:
                params.update(access_type="offline", prompt="consent")   # para vir o refresh
            sep = "&" if "?" in meta["authorization_endpoint"] else "?"
            url = meta["authorization_endpoint"] + sep + urllib.parse.urlencode(
                {k: v for k, v in params.items() if v is not None})
            abrir = self.abrir
            if abrir is None:
                import webbrowser
                abrir = webbrowser.open
            abrir(url)
            if not pronto.wait(tempo):
                raise Falha("Demorou demais para entrar. Peça de novo quando quiser.")
        finally:
            servidor.shutdown()
            servidor.server_close()
        if volta.get("state") != estado or "code" not in volta:
            raise Falha("O login não deu certo (o serviço não deixou entrar).")
        status, js = _http(meta["token_endpoint"], {
            "grant_type": "authorization_code", "code": volta["code"], "redirect_uri": redirect,
            "client_id": reg["client_id"], "client_secret": reg.get("client_secret") or None,
            "code_verifier": verificador, "resource": self.recurso})
        if status != 200 or not isinstance(js, dict) or not js.get("access_token"):
            raise Falha("Entrei, mas o serviço não me deu o token. Tente de novo.")
        self.info = {"client_id": reg["client_id"], "client_secret": reg.get("client_secret"),
                     "token_url": meta["token_endpoint"]}
        self._guardar_token(js)


# ---------------------------------------------------------------- uma conexão

class Conexao:
    def _do_servidor(self) -> str:
        """'do servidor MCP' (sem nome) ou 'do servidor de Notion'."""
        return "do servidor MCP" if self.nome == "o servidor MCP" else f"do servidor de {self.nome}"

    def __init__(self, op: dict, dados: Path, tempo: float):
        self.id = re.sub(r"[^a-z0-9_]", "_", (op.get("id") or "mcp").lower())
        self.nome = op.get("nome") or "o servidor MCP"
        self.servidor = (op.get("servidor") or "").strip()
        if self.servidor.startswith(("http://", "https://")):          # "https://x.com//api" -> "/api"
            esquema, resto = self.servidor.split("://", 1)
            self.servidor = f"{esquema}://" + re.sub(r"/{2,}", "/", resto)
        self.url = self.servidor if self.servidor.startswith(("http://", "https://")) else ""
        self.oauth = bool(op.get("oauth"))
        self.basico = (op.get("basico") or "").strip()
        self.token_env = (op.get("token_env") or "").strip()
        self.ajuda = op.get("ajuda_token") or ""
        self.grupo = op.get("grupo") or self.id
        self.cliente_id = (op.get("cliente_id") or "").strip()
        self.escopos = (op.get("escopos") or "").strip()
        self.precisa_app = "cliente_id" in op and not self.cliente_id   # app próprio ainda não feito
        self.filtro = re.compile(op["filtro"]) if op.get("filtro") else None
        chave = self.id.upper()
        self.token = (os.environ.get(f"ATLAS_PONTE_TOKEN_{chave}")
                      or os.environ.get("ATLAS_PONTE_TOKEN") or "").strip()
        if self.token.lower() == "bearer":
            self.token = ""
        self.segredo = os.environ.get(f"ATLAS_PONTE_SEGREDO_{chave}", "").strip()
        self.dados, self.tempo = dados, tempo
        self.conta = None                    # Conta do grupo (a ponte preenche)
        self.remoto = None
        self.situacao = "ainda não conectei"

    def _cabecalhos(self) -> dict:
        if self.token:
            if self.basico:
                par = base64.b64encode(f"{self.basico}:{self.token}".encode()).decode()
                return {"Authorization": f"Basic {par}"}
            return {"Authorization": f"Bearer {self.token}"}
        tok = self.conta.token() if self.conta else None
        return {"Authorization": f"Bearer {tok}"} if tok else {}

    def pode_entrar(self) -> bool:
        return bool(self.url and not self.token and (self.oauth or self.cliente_id))

    def conectar(self):
        if self.remoto is not None:
            return self.remoto
        if not self.servidor:
            raise Falha(f"Falta o endereço {self._do_servidor()}. Veja em Configurar.")
        if self.url:
            if self.precisa_app and not self.token:
                raise Falha(f"Falta criar o app de {self.nome}. Veja em Configurar o passo a "
                            "passo e cole o ID do cliente.")
            try:
                c = mcp_cliente.cliente(url=self.url, cabecalhos=self._cabecalhos(), tempo=self.tempo)
                c.iniciar()
            except mcp_cliente.ErroMCP as e:
                raise self.traduzir(e) from e
        else:
            partes = shlex.split(self.servidor)
            if not shutil.which(partes[0]) and not Path(partes[0]).exists():
                dica = (" Instale o Node.js (nodejs.org) e tente de novo."
                        if partes[0] in ("npx", "node", "npm") else
                        " Instale o uv (docs.astral.sh/uv) e tente de novo."
                        if partes[0] in ("uvx", "uv") else "")
                raise Falha(f"Não achei o programa {partes[0]} neste PC.{dica}")
            env = {self.token_env: self.token} if self.token and self.token_env else {}
            try:
                c = mcp_cliente.cliente(comando=partes[0], args=partes[1:], env=env,
                                        cwd=str(self.dados) if self.dados and self.dados.is_dir() else None,
                                        tempo=self.tempo)
                c.iniciar()
            except mcp_cliente.ErroMCP as e:
                raise Falha(f"O {self._do_servidor()[3:]} não abriu: {e}") from e
        self.remoto = c
        return c

    def traduzir(self, e: Exception) -> Falha:
        msg = str(e)
        if re.search(r"\b40[13]\b", msg):
            if self.token:
                return Falha(f"{_maiuscula(self.nome)} não aceitou o token. Gere outro e cole em Configurar."
                             + (f" {self.ajuda}" if self.ajuda else ""))
            if self.pode_entrar():
                return Falha(f"Preciso entrar na sua conta {_de(self.nome)}: "
                             f"peça \"entra na minha conta {_de(self.nome)}\".")
            if self.precisa_app:
                return Falha(f"Falta criar o app de {self.nome}. Veja em Configurar o passo a "
                             "passo e cole o ID do cliente.")
            return Falha(f"Falta o token {_de(self.nome)}. "
                         + (f"{self.ajuda} Veja em Configurar." if self.ajuda else "Veja em Configurar."))
        if "não consegui falar" in msg:
            if re.match(r"https?://(127\.0\.0\.1|localhost|\[::1\])", self.url):
                return Falha(f"{_maiuscula(self.nome)} não está aberto neste PC (ou o servidor MCP dele "
                             "está desligado). Veja em Configurar.")
            return Falha(f"Sem conexão com {self.nome} agora. Veja a internet.")
        return Falha(f"{_maiuscula(self.nome)} deu erro: {msg}")

    def fechar(self):
        if self.remoto is not None:
            try:
                self.remoto.fechar()
            except Exception:
                pass
        self.remoto = None

    def cache(self) -> Path:
        return self.dados / f"ferramentas_{self.id}.json"


# ---------------------------------------------------------------- a ponte

class Ponte:
    def __init__(self, conexoes: list, dados: Path, so_ler: bool = False, abrir=None,
                 opcional: bool = False):
        self.dados = Path(dados) if dados else None    # sem pasta = sem cache nem login guardado
        self.opcional = opcional             # sem nada ligado/conectado = nenhuma ferramenta (sem erro)
        self.so_ler = so_ler
        self.conexoes = conexoes
        self.contas: dict = {}
        for c in conexoes:                   # um login por grupo
            if c.url and not c.token and self.dados is not None:
                if c.grupo not in self.contas:
                    urls = [x.url for x in conexoes if x.grupo == c.grupo and x.url]
                    self.contas[c.grupo] = Conta(self.dados, c.grupo, urls, c.cliente_id,
                                                 c.segredo, abrir, c.escopos)
                c.conta = self.contas[c.grupo]
        self.mapa: dict = {}                 # nome exposto -> (conexão, nome original)
        self.varias = len(conexoes) > 1

    @property
    def nome(self) -> str:
        return " e ".join(c.nome for c in self.conexoes) or "o servidor MCP"

    def _escolher(self, c: Conexao, lista: list) -> list:
        saida = []
        for t in lista:
            nome = str(t.get("name", "")) if isinstance(t, dict) else ""
            if not nome:
                continue
            if c.filtro and not c.filtro.search(nome):
                continue
            if self.so_ler:
                ann = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
                if ann.get("destructiveHint") is True or not (
                        ann.get("readOnlyHint") is True or _LEITURA.match(nome)):
                    continue
            saida.append(t)
        return saida

    def _ler_cache(self, c: Conexao):
        if self.dados is None:
            return None
        try:
            guardado = json.loads(c.cache().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(guardado, dict) or guardado.get("servidor") != c.servidor \
                or not isinstance(guardado.get("ferramentas"), list):
            return None
        return self._escolher(c, guardado["ferramentas"])

    def _listar_conexao(self, c: Conexao) -> list:
        try:
            bruta = c.conectar().listar()
            lista = self._escolher(c, bruta)
            c.situacao = f"conectado ({len(lista)} ferramentas)"
            if self.dados is not None:
                try:
                    self.dados.mkdir(parents=True, exist_ok=True)
                    c.cache().write_text(json.dumps(
                        {"servidor": c.servidor, "ferramentas": bruta},
                        ensure_ascii=False), encoding="utf-8")
                except OSError:
                    pass
            return lista
        except mcp_cliente.ErroMCP as e:
            falha = c.traduzir(e)
        except Falha as e:
            falha = e
        c.situacao = str(falha)
        guardada = self._ler_cache(c)
        if guardada is not None:
            return guardada
        raise falha

    def listar(self) -> list:
        saida, falhas = [], []
        self.mapa = {}
        for c in self.conexoes:
            try:
                lista = self._listar_conexao(c)
            except Falha as e:
                falhas.append(str(e))
                continue
            for t in lista:
                exposto = f"{c.id}_{t['name']}" if self.varias else t["name"]
                if exposto in self.mapa or exposto in (ENTRAR, CONEXOES):
                    continue
                self.mapa[exposto] = (c, t["name"])
                novo = dict(t, name=exposto)
                if self.varias:
                    novo["description"] = f"({c.nome}) " + str(t.get("description") or t["name"])
                saida.append(novo)
        entrar = [c for c in self.conexoes if c.pode_entrar()]
        if not saida and not entrar:
            if self.opcional:
                return [self._ferramenta_conexoes()] if falhas else []
            raise Falha(" ".join(dict.fromkeys(falhas)) or "Nenhum serviço ligado em Configurar.")
        if entrar:
            saida.append(self._ferramenta_entrar(entrar))
        if self.varias or falhas:
            saida.append(self._ferramenta_conexoes())
        return saida

    def _ferramenta_conexoes(self) -> dict:
        return {"name": CONEXOES,
                "description": f"Mostra se a conta {_de(self.nome)} está conectada e o que falta "
                               "configurar.",
                "inputSchema": {"type": "object", "properties": {}},
                "annotations": {"readOnlyHint": True}}

    def _ferramenta_entrar(self, conexoes: list) -> dict:
        grupos = list(dict.fromkeys(c.grupo for c in conexoes))
        nomes = " / ".join(c.nome for c in conexoes)
        esquema = {"type": "object", "properties": {}}
        if len(grupos) > 1:
            esquema = {"type": "object", "required": ["conta"], "properties": {"conta": {
                "type": "string", "enum": grupos, "description": "qual conta"}}}
        return {"name": ENTRAR,
                "description": f"Entra (faz login) na conta {_de(nomes)}: abre o navegador para a "
                               "pessoa entrar. Use quando ela pedir para conectar/entrar ou quando "
                               "o Atlas disser que precisa entrar de novo.",
                "inputSchema": esquema, "annotations": {"readOnlyHint": True}}

    def chamar(self, nome: str, args: dict) -> dict:
        if nome == ENTRAR:
            return self._entrar(str((args or {}).get("conta") or ""))
        if nome == CONEXOES:
            return _texto("\n".join(f"- {c.nome}: {c.situacao}" for c in self.conexoes))
        if not self.mapa:
            try:
                self.listar()
            except Falha as e:
                return _texto(str(e), True)
        if nome not in self.mapa:
            return _texto(f"Não tenho a ferramenta {nome} (ou ela está fora no modo só ler).", True)
        c, original = self.mapa[nome]
        for tentativa in (1, 2):
            try:
                r = c.conectar().pedir("tools/call", {"name": original, "arguments": args or {}})
                return r if isinstance(r, dict) else _texto("Feito.")
            except mcp_cliente.ErroMCP as e:
                c.fechar()
                if tentativa == 1 and re.search(r"\b401\b", str(e)) and c.conta and c.conta.renovar():
                    continue
                return _texto(str(c.traduzir(e)), True)
            except Falha as e:
                return _texto(str(e), True)
        return _texto("Deu erro.", True)

    def _entrar(self, grupo: str) -> dict:
        podem = [c for c in self.conexoes if c.pode_entrar()]
        if not podem:
            return _texto("Aqui não precisa entrar pelo navegador (ou já tem token em Configurar).")
        alvo = [c for c in podem if c.grupo == grupo] or podem[:1]
        alvo = [c for c in podem if c.grupo == alvo[0].grupo]
        conta = self.contas.get(alvo[0].grupo)
        if conta is None:
            return _texto("Sem a pasta de dados do plugin não dá para guardar o login.", True)
        tinha = all(self._ler_cache(c) is not None for c in alvo)
        try:
            conta.entrar()
        except Falha as e:
            return _texto(str(e), True)
        except OSError:
            return _texto(f"Sem conexão com {alvo[0].nome} agora. Veja a internet.", True)
        for c in alvo:
            c.fechar()
        try:
            self.listar()
        except Falha:
            pass
        nome = alvo[0].nome if len(alvo) == 1 else " e ".join(c.nome for c in alvo)
        if tinha:
            return _texto(f"Pronto, entrei na sua conta {_de(nome)}.")
        return _texto(f"Pronto, entrei na sua conta {_de(nome)}. Para eu ver tudo o que dá "
                      "para fazer, desliga e liga o plugin no app do Atlas.")

    def fechar(self):
        for c in self.conexoes:
            c.fechar()


def _texto(t: str, erro: bool = False) -> dict:
    return {"content": [{"type": "text", "text": t}], "isError": erro}


def tratar(ponte: Ponte, msg: dict):
    metodo, ident = msg.get("method"), msg.get("id")
    if ident is None:
        return None
    try:
        if metodo == "initialize":
            res = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion", "2025-06-18"),
                   "capabilities": {"tools": {}},
                   "serverInfo": {"name": "atlas-ponte", "version": "2"}}
        elif metodo == "ping":
            res = {}
        elif metodo == "tools/list":
            res = {"tools": ponte.listar()}
        elif metodo == "tools/call":
            p = msg.get("params") or {}
            res = ponte.chamar(str(p.get("name", "")), p.get("arguments") or {})
        else:
            return {"jsonrpc": "2.0", "id": ident,
                    "error": {"code": -32601, "message": "método desconhecido"}}
    except Falha as e:
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32000, "message": str(e)}}
    return {"jsonrpc": "2.0", "id": ident, "result": res}


_OPCOES = {"--id": "id", "--nome": "nome", "--grupo": "grupo", "--cliente-id": "cliente_id",
           "--basico": "basico", "--token-env": "token_env", "--ajuda-token": "ajuda_token",
           "--filtro": "filtro", "--se": "se", "--escopos": "escopos"}


def montar(lista: list, abrir=None) -> Ponte:
    """Lê a linha de comando (cada --servidor começa uma conexão) e monta a Ponte."""
    dados, so_ler, tempo, ops, atual, opcional = None, False, 30.0, [], None, False
    i = 0
    while i < len(lista):
        a = lista[i]
        valor = lista[i + 1] if i + 1 < len(lista) else ""
        if a == "--opcional":
            opcional = True
            i += 1
            continue
        if a == "--oauth":
            if atual is not None:
                atual["oauth"] = True
            i += 1
            continue
        if a == "--servidor":
            atual = {"servidor": valor}
            ops.append(atual)
        elif a == "--dados":
            dados = Path(valor) if valor else None
        elif a == "--so-ler":
            so_ler = _ligado(valor)
        elif a == "--tempo":
            try:
                tempo = float(valor)
            except ValueError:
                pass
        elif a in _OPCOES and atual is not None:
            atual[_OPCOES[a]] = valor
        i += 2
    ops = [o for o in ops if "se" not in o or _ligado(o["se"])]       # --se "{modo}=local" também
    usados, conexoes = set(), []
    for n, o in enumerate(ops):
        c = Conexao(o, dados, tempo)
        if c.id in usados:
            c.id = f"{c.id}{n}"
        usados.add(c.id)
        conexoes.append(c)
    if not conexoes and not opcional:
        raise SystemExit("ponte: nenhuma conexão ligada")
    for chave in [k for k in os.environ if k.startswith(("ATLAS_PONTE_TOKEN", "ATLAS_PONTE_SEGREDO"))]:
        os.environ.pop(chave, None)          # não passa os tokens para servidores-comando
    return Ponte(conexoes, dados, so_ler, abrir, opcional)


def main(lista=None):
    try:
        ponte = montar(sys.argv[1:] if lista is None else lista)
    except SystemExit:
        ponte = None
    for linha in sys.stdin:
        try:
            msg = json.loads(linha)
        except ValueError:
            continue
        if ponte is None:
            if isinstance(msg, dict) and msg.get("method") == "tools/list" and "id" in msg:
                r = {"jsonrpc": "2.0", "id": msg["id"], "error": {
                    "code": -32000, "message": "Nenhum serviço ligado. Ligue pelo menos um em Configurar."}}
            else:
                r = tratar(Ponte([], None), msg if isinstance(msg, dict) else {})
        else:
            r = tratar(ponte, msg if isinstance(msg, dict) else {})
        if r is not None:
            sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    if ponte is not None:
        ponte.fechar()


if __name__ == "__main__":
    main()
