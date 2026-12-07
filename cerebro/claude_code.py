"""Cérebro de reserva: o Claude Code da assinatura do usuário quando a API fica sem crédito.

Quando a API da Anthropic responde que acabou o saldo ou a cota (400 "credit balance is too
low", 402, 403/429 de billing, cota ou limite de gasto), o HaikuComFerramentas passa a
responder por aqui:

    claude -p --model opus --output-format stream-json --verbose --include-partial-messages
           --tools "" --no-session-persistence --strict-mcp-config --system-prompt <...>

O filho roda SEM ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN no ambiente (senão o claude usaria a
key da API, que é justamente a que acabou) e assim cai no login da assinatura.
Sem ferramentas do PC nesse modo: só conversa (o Haiku com ferramentas volta junto com a API).

Volta para a API sozinho: a cada VOLTAR_A_CADA segundos a próxima fala tenta a API primeiro;
se ela responder, troca de volta. Cada troca avisa uma vez (o núcleo fala curto).

O caminho ativo fica em <DADOS>/cerebro.json para a janela de Ajustes mostrar.
Erro de 429 comum (muitas chamadas por minuto) NÃO troca: é só esperar.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from config import ajustes

log = logging.getLogger("atlas.cerebro")

API = "api"
CLAUDE_CODE = "claude_code"
NOMES = {API: "API (Haiku)", CLAUDE_CODE: "Claude Code (assinatura)"}
MODELO = "opus"
VOLTAR_A_CADA = 5 * 60        # s entre tentativas de voltar para a API
TEMPO_MAXIMO = 120            # s no máximo por resposta do Claude Code
CHAVES_DA_API = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL")

_SEM_CREDITO = re.compile(r"credit balance|insufficient (credit|funds|balance)|billing|"
                          r"spend(ing)? limit|usage limit|quota|out of credits|budget|"
                          r"purchase credits|plans? & billing", re.I)

ao_trocar: list = []          # funções(caminho_novo: str, motivo: str)
_trava = threading.Lock()
_estado = {"caminho": API, "desde": 0.0, "motivo": "", "tentou_api": 0.0}


# ------------------------------------------------------------------ erro de crédito
def e_sem_credito(erro: BaseException | None) -> bool:
    """A API recusou por falta de crédito/cota (e não por excesso de chamadas por minuto)?"""
    if erro is None:
        return False
    status = getattr(erro, "status_code", None)
    if status not in (400, 402, 403, 429):
        return False
    texto = str(getattr(erro, "message", "") or "") + " " + str(erro)
    corpo = getattr(erro, "body", None)
    if corpo:
        texto += " " + json.dumps(corpo, default=str)
    return bool(_SEM_CREDITO.search(texto))


# ------------------------------------------------------------------ estado (e o arquivo)
def arquivo() -> Path:
    return Path(ajustes.DADOS) / "cerebro.json"


def ler_arquivo() -> dict:
    """O que a janela de Ajustes mostra (outro processo)."""
    try:
        d = json.loads(arquivo().read_text(encoding="utf-8"))
        if d.get("caminho") in NOMES:
            return d
    except (OSError, ValueError, AttributeError):
        pass
    return {"caminho": API, "desde": 0.0, "motivo": ""}


def _gravar():
    try:
        arquivo().parent.mkdir(parents=True, exist_ok=True)
        tmp = arquivo().with_suffix(".tmp")
        tmp.write_text(json.dumps({k: _estado[k] for k in ("caminho", "desde", "motivo")}),
                       encoding="utf-8")
        tmp.replace(arquivo())
    except OSError:
        log.exception("cerebro.json")


def caminho() -> str:
    return _estado["caminho"]


def trocar(novo: str, motivo: str = ""):
    with _trava:
        if _estado["caminho"] == novo:
            return
        _estado.update(caminho=novo, desde=time.time(), motivo=motivo[:200], tentou_api=time.time())
        _gravar()
    log.warning("Cérebro agora: %s (%s)", NOMES[novo], motivo or "-")
    for f in list(ao_trocar):
        try:
            f(novo, motivo)
        except Exception:
            log.exception("ao_trocar")


def hora_de_tentar_api(agora: float | None = None) -> bool:
    """No Claude Code: já passou o tempo de tentar a API de novo? (marca a tentativa)"""
    agora = agora or time.time()
    with _trava:
        if _estado["caminho"] == API:
            return True
        if agora - _estado["tentou_api"] >= VOLTAR_A_CADA:
            _estado["tentou_api"] = agora
            return True
        return False


def reiniciar_estado():
    """Para os testes."""
    with _trava:
        _estado.update(caminho=API, desde=0.0, motivo="", tentou_api=0.0)


# ------------------------------------------------------------------ o subprocesso
def _cli() -> str:
    return str(getattr(ajustes, "CLAUDE_CLI", Path.home() / ".local/bin/claude"))


def ambiente() -> dict:
    """Ambiente do filho: sem a key da API (para usar a assinatura) e sem cara de sessão aninhada."""
    env = os.environ.copy()
    for chave in CHAVES_DA_API + ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT"):
        env.pop(chave, None)
    pasta = str(Path(_cli()).parent)
    if pasta not in env.get("PATH", "").split(":"):
        env["PATH"] = pasta + ":" + env.get("PATH", "/usr/bin:/bin")
    return env


def config_mcp(socket_ferramentas) -> str:
    """O servidor MCP do Atlas (cerebro/mcp_ponte.py) para o --mcp-config do Claude Code."""
    import sys
    ponte = Path(__file__).resolve().parent / "mcp_ponte.py"
    return json.dumps({"mcpServers": {"atlas": {
        "command": sys.executable, "args": [str(ponte), str(socket_ferramentas)]}}})


def montar_comando(sistema: str, prompt: str, modelo: str = MODELO,
                   ferramentas=None) -> list:
    """ferramentas: caminho do ferramentas.sock; com ele, as ferramentas do PC vão por MCP."""
    cmd = [_cli(), "-p", "--model", modelo, "--output-format", "stream-json", "--verbose",
           "--include-partial-messages", "--tools", "", "--no-session-persistence",
           "--strict-mcp-config"]
    if ferramentas:
        cmd += ["--mcp-config", config_mcp(ferramentas), "--allowedTools", "mcp__atlas"]
    return cmd + ["--system-prompt", sistema, "--", prompt]


def montar_prompt(historico: list, pergunta: str, limite: int = 12) -> str:
    """A conversa recente (só texto) + a fala nova, num prompt só (o -p não guarda sessão)."""
    linhas = []
    for m in historico[-limite:]:
        quem = "Usuário" if m.get("role") == "user" else "Você"
        conteudo = m.get("content")
        if isinstance(conteudo, str) and conteudo.strip():
            linhas.append(f"{quem}: {conteudo.strip()}")
    if linhas:
        return ("Conversa até agora:\n" + "\n".join(linhas)
                + f"\n\nO usuário disse agora: {pergunta}\nResponda só a sua fala.")
    return pergunta


def textos_do_stream(linhas):
    """Pedaços de texto das linhas stream-json (deltas parciais ou mensagens inteiras).
    Levanta RuntimeError se o "result" vier com erro."""
    parcial = False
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
        if tipo == "stream_event":
            ev = d.get("event") or {}
            delta = ev.get("delta") or {}
            if ev.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                parcial = True
                yield delta.get("text", "")
        elif tipo == "assistant" and not parcial:
            for b in (d.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "text" and b.get("text"):
                    yield b["text"]
        elif tipo == "result":
            if d.get("is_error") or d.get("subtype") not in (None, "success"):
                raise RuntimeError(f"Claude Code: {d.get('result') or d.get('subtype')}")
            custo = d.get("total_cost_usd")
            if isinstance(custo, (int, float)) and custo > 0:
                log.info("Claude Code (assinatura) respondeu; custo estimado %.4f US$", custo)
            return


def responder(sistema: str, historico: list, pergunta: str, popen=None,
              tempo: float = TEMPO_MAXIMO, modelo: str = MODELO, ferramentas=None):
    """Gera pedaços de texto da resposta do Claude Code (o chamador corta em frases)."""
    cmd = montar_comando(sistema, montar_prompt(historico, pergunta), modelo, ferramentas)
    popen = popen or subprocess.Popen
    proc = popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                 env=ambiente(), cwd=str(Path(ajustes.DADOS)))
    relogio = threading.Timer(tempo, lambda: proc.kill())
    relogio.daemon = True
    relogio.start()
    try:
        yield from textos_do_stream(iter(proc.stdout.readline, b""))
    finally:
        relogio.cancel()
        try:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass


SISTEMA_EXTRA = """
Agora você está respondendo pelo Claude Code da assinatura do usuário, porque os créditos da API
acabaram. Neste modo você NÃO tem as ferramentas do PC (abrir programas, timers, música, etc.):
se ele pedir uma ação, diga em uma frase que agora não consegue fazer isso, só conversar.
Responda curto, para ser falado. Comece com a emoção entre colchetes, como sempre."""

# Modo "assinatura" escolhido no configurador (config/primeiro_uso.py): o Claude Code é o
# cérebro principal, no Haiku, com as ferramentas do PC pelo MCP do Atlas.
MODELO_ASSINATURA = "haiku"
SISTEMA_ASSINATURA = """
Você está respondendo pelo Claude Code da assinatura do usuário. As ferramentas do PC são as
do servidor "atlas" (mcp__atlas__...): use do mesmo jeito, direto, sem anunciar antes.
Se uma ferramenta disser que precisa do sim, pergunte em uma frase curta terminando com
"posso?" e pare; o sim chega na próxima fala.
Responda curto, para ser falado. Comece com a emoção entre colchetes, como sempre."""

