"""Modo assinatura do ChatGPT: o Codex CLI da conta da pessoa, com as ferramentas do PC por MCP.

Igual ao Claude Code da assinatura (cerebro/claude_code.py), mas com o `codex exec`:

    codex exec --json --ephemeral --skip-git-repo-check --sandbox read-only
               -m <modelo> -c forced_login_method="chatgpt" -c features.shell_tool=false
               -c web_search="disabled" -c mcp_servers.atlas.command=... -c mcp_servers.atlas.args=[...]
               -- <prompt>

  * sem OPENAI_API_KEY / CODEX_API_KEY no ambiente e forced_login_method="chatgpt": usa o login
    da assinatura (o `codex login` com a conta do ChatGPT), nunca a chave paga da API;
  * sem shell e com o sandbox só de leitura: as únicas ações são as ferramentas do Atlas
    (o servidor MCP "atlas", que passa pelo Registro e pelo "posso?" de sempre);
  * --json solta uma linha JSON por evento; a fala é o "text" do item "agent_message".
    O Codex não manda a fala aos pedaços: ela chega inteira no fim (é mais lento que o
    Claude Code, que manda aos pedaços).

Flags conferidas na documentação do Codex em 06/12/2026 (learn.chatgpt.com/codex/...). O Codex
não estava instalado no PC de desenvolvimento nesse dia: os testes usam um processo falso.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from config import ajustes

log = logging.getLogger("atlas.codex")

TEMPO_MAXIMO = 120
CHAVES_DA_API = ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL")

SISTEMA = """
Você está respondendo pelo Codex da assinatura do ChatGPT do usuário. As ferramentas do PC são
as do servidor "atlas": use do mesmo jeito, direto, sem anunciar antes. Você não tem terminal.
Se uma ferramenta disser que precisa do sim, pergunte em uma frase curta terminando com
"posso?" e pare; o sim chega na próxima fala.
Responda curto, para ser falado. Comece com a emoção entre colchetes, como sempre."""


def _cli() -> str:
    return str(getattr(ajustes, "CODEX_CLI", "") or shutil.which("codex") or
               Path.home() / ".local/bin/codex")


def instalado() -> bool:
    return Path(_cli()).exists() or shutil.which("codex") is not None


def ambiente() -> dict:
    """Sem chave da API da OpenAI: o Codex tem de usar a conta do ChatGPT."""
    env = os.environ.copy()
    for chave in CHAVES_DA_API:
        env.pop(chave, None)
    return env


def _toml(valor) -> str:
    """Valor para o -c do Codex (TOML): strings e listas de strings entre aspas duplas."""
    return json.dumps(valor, ensure_ascii=False)


def montar_comando(sistema: str, prompt: str, modelo: str | None = None,
                   ferramentas=None) -> list:
    modelo = modelo or getattr(ajustes, "MODELO_CODEX", "")
    cmd = [_cli(), "exec", "--json", "--ephemeral", "--skip-git-repo-check",
           "--sandbox", "read-only",
           "-c", 'forced_login_method="chatgpt"',
           "-c", "features.shell_tool=false",
           "-c", 'web_search="disabled"']
    if modelo:
        cmd += ["-m", modelo]
    if ferramentas:
        ponte = Path(__file__).resolve().parent / "mcp_ponte.py"
        cmd += ["-c", "mcp_servers.atlas.command=" + _toml(sys.executable),
                "-c", "mcp_servers.atlas.args=" + _toml([str(ponte), str(ferramentas)])]
    # o Codex não tem --system-prompt: as instruções vão no começo do pedido
    return cmd + ["--", sistema.strip() + "\n\n---\n\n" + prompt]


def textos_do_json(linhas):
    """A fala do Codex nas linhas do --json. Levanta RuntimeError em turn.failed/error."""
    for linha in linhas:
        if isinstance(linha, bytes):
            linha = linha.decode("utf-8", "replace")
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        tipo = d.get("type")
        if tipo == "item.completed":
            item = d.get("item") or {}
            if item.get("type") in ("agent_message", "assistant_message") and item.get("text"):
                yield item["text"]
            elif item.get("type") == "mcp_tool_call":
                log.info("Codex usou a ferramenta %s", item.get("tool") or item.get("name"))
        elif tipo in ("turn.failed", "error"):
            erro = d.get("error") or d.get("message") or d
            if isinstance(erro, dict):
                erro = erro.get("message") or json.dumps(erro)[:200]
            raise RuntimeError(f"Codex: {erro}")
        elif tipo == "turn.completed":
            uso = d.get("usage") or {}
            log.info("Codex respondeu (%s tokens de entrada, %s do cache)",
                     uso.get("input_tokens"), uso.get("cached_input_tokens"))


def responder(sistema: str, historico: list, pergunta: str, popen=None,
              tempo: float = TEMPO_MAXIMO, modelo: str | None = None, ferramentas=None):
    from cerebro.claude_code import montar_prompt
    cmd = montar_comando(sistema, montar_prompt(historico, pergunta), modelo, ferramentas)
    popen = popen or subprocess.Popen
    proc = popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                 env=ambiente(), cwd=str(Path(ajustes.DADOS)))
    relogio = threading.Timer(tempo, lambda: proc.kill())
    relogio.daemon = True
    relogio.start()
    try:
        yield from textos_do_json(iter(proc.stdout.readline, b""))
    finally:
        relogio.cancel()
        try:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass


def testar(rodar=subprocess.run) -> tuple[bool, str]:
    """Pede um "ok" ao Codex pela conta do ChatGPT (sem chave de API)."""
    if not instalado():
        return False, ("O Codex CLI não está instalado. Instale (learn.chatgpt.com/codex), rode "
                       "'codex login' uma vez e entre com a sua conta do ChatGPT.")
    cmd = montar_comando("Responda só a palavra ok.", "ok?")
    try:
        r = rodar(cmd, capture_output=True, text=True, timeout=90, env=ambiente(),
                  stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, "O Codex demorou demais para responder."
    except OSError as e:
        return False, f"Não consegui abrir o Codex ({e.strerror})."
    try:
        texto = " ".join(textos_do_json((r.stdout or "").splitlines())).lower()
    except RuntimeError as e:
        texto, erro = "", str(e).lower()
    else:
        erro = (r.stderr or "").lower()
    if r.returncode == 0 and "ok" in texto:
        return True, "Sua assinatura do ChatGPT respondeu."
    if "login" in erro or "auth" in erro or "logged" in erro:
        return False, "Falta entrar na sua conta: rode 'codex login' no terminal e entre com o ChatGPT."
    return False, "O Codex não respondeu. Rode 'codex' no terminal para ver o que houve."
