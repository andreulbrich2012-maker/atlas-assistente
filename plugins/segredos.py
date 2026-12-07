"""Logins dos plugins (Spotify, Google...): os tokens ficam só no PC.

Arquivo: <DADOS>/plugins_tokens.json, permissão 600 (só o seu usuário lê). Nunca vai para o
preferencias.json, nunca para o git (a pasta de dados fica fora do repositório) e nunca para o
log: as mensagens de log daqui só dizem o nome do plugin e do serviço.

Dois jeitos de entrar:
  - colar um token (o plugin declara token = true no campo login);
  - OAuth no navegador do sistema: abre a página do serviço, a pessoa entra, o serviço volta para
    http://127.0.0.1:<porta livre>/ com um código e o Atlas troca o código pelo token (PKCE).
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import os
import secrets
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("atlas.plugins.login")
_trava = threading.Lock()


def arquivo() -> Path:
    from config import ajustes
    return Path(ajustes.DADOS) / "plugins_tokens.json"


def _ler() -> dict:
    try:
        dados = json.loads(arquivo().read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}


def _gravar(tudo: dict):
    destino = arquivo()
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(destino.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)                       # mesmo se o tmp já existia com outra
        os.write(fd, json.dumps(tudo, ensure_ascii=False).encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(tmp, destino)
    os.chmod(destino, 0o600)


def guardar(plugin: str, servico: str, token: str, **extra):
    """Guarda o token (e refresh_token, expira_em...) do serviço de um plugin."""
    token = (token or "").strip()
    if not token:
        raise ValueError("token vazio")
    with _trava:
        tudo = _ler()
        tudo.setdefault(plugin, {})[servico] = {"token": token, "quando": time.time(),
                                                 **{k: v for k, v in extra.items() if v is not None}}
        _gravar(tudo)
    log.info("Login guardado: plugin %s, serviço %s", plugin, servico)


def esquecer(plugin: str, servico: Optional[str] = None):
    """Sai da conta (servico=None: todos os serviços do plugin)."""
    with _trava:
        tudo = _ler()
        if plugin not in tudo:
            return
        if servico is None:
            tudo.pop(plugin)
        else:
            tudo[plugin].pop(servico, None)
        _gravar(tudo)
    log.info("Login apagado: plugin %s, serviço %s", plugin, servico or "todos")


def conectado(plugin: str, servico: str) -> bool:
    return bool((_ler().get(plugin) or {}).get(servico, {}).get("token"))


def token(plugin: str, servico: str, oauth: Optional[dict] = None) -> Optional[str]:
    """O token do serviço (renova sozinho se venceu e o OAuth deu refresh_token)."""
    item = (_ler().get(plugin) or {}).get(servico) or {}
    if not item.get("token"):
        return None
    vence = item.get("expira_em")
    if vence and time.time() > vence - 60 and item.get("refresh_token") and oauth:
        try:
            novo = _pedir_token(oauth["token_url"], {
                "grant_type": "refresh_token", "refresh_token": item["refresh_token"],
                "client_id": oauth["cliente_id"]})
            _guardar_resposta(plugin, servico, novo, item.get("refresh_token"))
            return novo["access_token"]
        except Exception as e:      # noqa: BLE001
            log.warning("Não renovei o login de %s/%s (%s)", plugin, servico, type(e).__name__)
    return item["token"]


# ---------------------------------------------------------------- OAuth

def _pedir_token(url: str, campos: dict) -> dict:
    corpo = urllib.parse.urlencode(campos).encode()
    pedido = urllib.request.Request(url, data=corpo, headers={
        "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    with urllib.request.urlopen(pedido, timeout=20) as r:
        dados = json.loads(r.read().decode("utf-8"))
    if not isinstance(dados, dict) or not dados.get("access_token"):
        raise ValueError("o serviço não devolveu um token")
    return dados


def _guardar_resposta(plugin: str, servico: str, dados: dict, refresh_antigo=None):
    expira = dados.get("expires_in")
    guardar(plugin, servico, dados["access_token"],
            refresh_token=dados.get("refresh_token") or refresh_antigo,
            expira_em=time.time() + float(expira) if expira else None)


_PAGINA = ("<!doctype html><meta charset=utf-8><title>Atlas</title>"
           "<body style='background:#0b0b0c;color:#eee;font:18px sans-serif;text-align:center;"
           "padding-top:20vh'><h2>{}</h2><p>Pode fechar esta aba e voltar para o Atlas.</p>")


def entrar_oauth(plugin: str, servico: str, oauth: dict,
                 abrir: Optional[Callable[[str], object]] = None,
                 tempo: float = 300) -> tuple:
    """Faz o login no navegador. Bloqueia até voltar (ou `tempo` segundos).
    abrir: como abrir a URL (padrão: webbrowser.open). Devolve (ok, mensagem)."""
    estado = secrets.token_urlsafe(16)
    verificador = secrets.token_urlsafe(48)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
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

    servidor = http.server.HTTPServer(("127.0.0.1", 0), Tratador)   # porta livre
    redirect = f"http://127.0.0.1:{servidor.server_address[1]}/"
    fio = threading.Thread(target=servidor.serve_forever, daemon=True, name="login-oauth")
    fio.start()
    try:
        params = {"response_type": "code", "client_id": oauth["cliente_id"],
                  "redirect_uri": redirect, "state": estado, "code_challenge": desafio,
                  "code_challenge_method": "S256"}
        if oauth.get("escopos"):
            params["scope"] = " ".join(oauth["escopos"])
        sep = "&" if "?" in oauth["autorizar"] else "?"
        url = oauth["autorizar"] + sep + urllib.parse.urlencode(params)
        if abrir is None:
            import webbrowser
            abrir = webbrowser.open
        abrir(url)
        if not pronto.wait(tempo):
            return False, "Demorou demais. Tente entrar de novo."
    finally:
        servidor.shutdown()
        servidor.server_close()
    if volta.get("state") != estado:
        return False, "A resposta do login não era deste pedido."
    if "code" not in volta:
        return False, "O serviço não deixou entrar."
    try:
        dados = _pedir_token(oauth["token_url"], {
            "grant_type": "authorization_code", "code": volta["code"], "redirect_uri": redirect,
            "client_id": oauth["cliente_id"], "code_verifier": verificador})
    except Exception as e:      # noqa: BLE001
        log.warning("Login de %s/%s: troca do código falhou (%s)", plugin, servico, type(e).__name__)
        return False, "Não consegui pegar o token do serviço."
    _guardar_resposta(plugin, servico, dados)
    return True, "Conectado."
