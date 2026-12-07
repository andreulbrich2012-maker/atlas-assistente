"""O Atlas usando o Claude Code para fazer as coisas do usuário.

  pedir_ao_claude   abre uma sessão NOVA do Claude Code em segundo plano para uma tarefa
                    (trabalho escolar, PDF, apresentação, Canva, mexer num projeto) e avisa
                    quando ela termina, com um resumo de uma frase.
  ver_sessao        conta como está uma sessão (do app Claude ou aberta pelo Atlas): terminou,
                    está trabalhando, parou e precisa dele, está esperando.
  falar_com_sessao  manda uma mensagem para uma sessão: no app Claude, pela acessibilidade
                    (abre a sessão na barra lateral, escreve no campo e clica em enviar, com o
                    cursor do Atlas); numa sessão aberta pelo Atlas, continua pelo CLI.
  Vigia             avisos leves: "a sessão dos jogos terminou", "a sessão X está te esperando".

COMO A SESSÃO NOVA É ABERTA (escolha e porquê, testado em dez/2026 com o CLI 2.1.327):
  claude -p --output-format stream-json --verbose --session-id <uuid> -n <título>
         --permission-mode auto --permission-prompts none [--remote-control <título>]
         [--append-system-prompt <instruções>] -- <tarefa>
  rodado DESTACADO (start_new_session) com cwd = pasta da tarefa, saída num log .jsonl.
  - `claude --bg` seria o ideal (aparece no `claude agents`, dá para `attach`), mas recusa
    pasta que nunca passou pelo "trust" ("Workspace not trusted. Run `claude` in ... once"),
    e o Atlas não deve mexer no ~/.claude.json para confiar pastas sozinho.
  - claude://code/new?q=...&folder=... (deep link do app) só PREENCHE o campo de uma sessão
    nova no app; alguém ainda tem que apertar enviar e a janela pula na frente do usuário.
  - `claude remote-control --spawn` é um servidor que fica esperando sessões pelo app/celular,
    não abre uma tarefa com prompt.
  - `claude -p` não pede trust, roda sozinho, e o stream-json traz exatamente o que o Atlas
    precisa: "post_turn_summary" (status_category completed/blocked/review_ready,
    status_detail, needs_action) e o "result" final. A transcrição fica em
    ~/.claude/projects/<pasta>/<uuid>.jsonl, então dá para continuar depois com
    `claude -p --resume <uuid>` ou abrir no app com claude://resume?session=<uuid> (o app
    importa a sessão do CLI; ver CLAUDE_ABRIR_NO_APP). NÃO VERIFICADO: se o --remote-control
    num -p chega a aparecer no app/celular (no teste a tarefa acabou em 4 s e o transcript
    registrou remote_session_change com url null).
  Permissão: "auto" (o classificador do Claude Code decide; nunca bypassPermissions) e
  --permission-prompts none: o que pediria permissão é negado sozinho, não fica travado.

COMO SABE QUE TERMINOU: o processo sai e o log tem o "result". Se o Atlas reiniciar no meio,
o Vigia acha a tarefa "rodando" com o pid morto e lê o log do mesmo jeito.

SESSÕES DO APP (~/.config/Claude/claude-code-sessions/*/*/local_*.json, só leitura): os campos
vistos são postTurnSummary {status_category, status_detail, needs_action, summarizes_uuid},
postTurnSummaryFor, turnWrapUp {description} (resumo em português), completedTurns,
lastTurnEdgeAt, lastFocusedAt, interruptedAwaitingPerson (sempre null nos arquivos vistos:
tratamos qualquer valor não vazio como "esperando o usuário"). `claude agents --json` diz se a
sessão está "busy" ou "idle" (pelo cliSessionId).

FALAR COM SESSÃO DO APP — NÃO VERIFICADO na tela: na hora do teste o app estava aberto SEM
--force-renderer-accessibility (árvore vazia), então os nomes do campo de mensagem e do botão
de enviar são palpites (achar_campo/achar_enviar aceitam vários). Nada foi enviado em teste.
"""
import json
import logging
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas import claude_sessoes as cs
from executor.ferramentas._comum import normalizar

log = logging.getLogger("atlas.claude_trabalhos")

RAIZ = Path(__file__).resolve().parent.parent.parent
SKILL_ESCRITA = RAIZ / "config" / "skills" / "escrita-humana.md"
NICE = 19
MAX_RODANDO = 3              # tarefas do Atlas ao mesmo tempo
GUARDAR = 30                 # tarefas guardadas no registro
CAUDA_LOG = 400_000          # bytes do fim do log lidos para achar o resultado
INTERVALO_VIGIA = 20.0       # s entre olhadas nos JSON
COOLDOWN_SESSAO = 10 * 60    # s: a mesma sessão não é avisada de novo antes disso
COOLDOWN_GERAL = 60.0        # s entre dois avisos quaisquer
FOCO_RECENTE = 120.0         # s: sessão que o usuário olhou agora há pouco não é avisada
ESPERA_RESUMO = 45.0         # s esperando o postTurnSummary depois que o turno acabou
ESPERA_ABRIR = 1.5
ESPERA_ENVIO = 3.0
LARGURA_BARRA = 400          # px: o que fica à esquerda disso é a barra lateral do app

# quem fala o aviso: o núcleo chama ligar_vigia(self.avisar). Sem isso, vira notify-send.
AVISAR: Optional[Callable[[str], None]] = None

_trava = threading.Lock()
_trava_fim = threading.Lock()    # o fim de uma tarefa é tratado (e avisado) uma vez só
_processos: dict = {}        # id -> Popen (só os abertos por este processo do Atlas)
_vigia = {"thread": None}


# ------------------------------------------------------------------ ajustes
def _ajuste(nome: str, padrao):
    try:
        from config import ajustes
        return getattr(ajustes, nome, padrao)
    except Exception:      # noqa: BLE001 — sem .env/dotenv nos testes
        return padrao


def _cli() -> str:
    return str(_ajuste("CLAUDE_CLI", Path.home() / ".local/bin/claude"))


def _pasta_trabalhos() -> Path:
    return Path(_ajuste("CLAUDE_TRABALHOS", Path.home() / "Documentos" / "Atlas-trabalhos"))


def _arquivo_registro() -> Path:
    return Path(_ajuste("DADOS", Path.home() / ".atlas")) / "claude_tarefas.json"


def _permissao() -> str:
    modo = str(_ajuste("CLAUDE_PERMISSAO", "auto"))
    return "acceptEdits" if modo in ("bypassPermissions", "") else modo   # nunca bypass


# ------------------------------------------------------------------ registro das tarefas
def ler_registro() -> list:
    try:
        dados = json.loads(_arquivo_registro().read_text(encoding="utf-8"))
        return dados if isinstance(dados, list) else []
    except (OSError, ValueError):
        return []


def _gravar_registro(tarefas: list):
    arq = _arquivo_registro()
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(tarefas[-GUARDAR:], ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def _atualizar(tid: str, **campos) -> Optional[dict]:
    with _trava:
        tarefas = ler_registro()
        for t in tarefas:
            if t["id"] == tid:
                t.update(campos)
                _gravar_registro(tarefas)
                return t
    return None


# ------------------------------------------------------------------ montar o pedido
_ESCOLAR = re.compile(
    r"\b(escola|escolar|professor|professora|redacao|seminario|licao|dever de casa|"
    r"9 ano|nono ano|feira de ciencias|trabalho (de|da|do|sobre|para a escola|pra escola)|"
    r"historia|geografia|ciencias|biologia|fisica|quimica|portugues|matematica|"
    r"filosofia|sociologia|educacao fisica|artes)\b")


def eh_escolar(tarefa: str) -> bool:
    return bool(_ESCOLAR.search(normalizar(tarefa)))


def slug(texto: str, tamanho: int = 40) -> str:
    s = normalizar(texto).replace(" ", "-")[:tamanho].strip("-")
    return s or "tarefa"


def titulo_padrao(tarefa: str) -> str:
    palavras = tarefa.split()
    t = " ".join(palavras[:6])
    return (t[:60].rstrip(" ,.;:") + ("..." if len(palavras) > 6 else "")) or "Tarefa do Atlas"


def instrucoes(pasta: Path, tarefa: str, escolar: bool) -> str:
    """Vai no --append-system-prompt: como trabalhar sozinho e como terminar."""
    t = normalizar(tarefa)
    partes = [
        "Esta sessão foi aberta pelo Atlas, o assistente de voz do usuário (no Brasil). "
        "Ninguém vai responder perguntas no meio: trabalhe sozinho até o fim. Se faltar "
        "informação, escolha o mais razoável e diga no fim o que supôs.",
        f"Pasta de trabalho: {pasta}. Salve nela o que criar, com nomes de arquivo claros.",
        "Não apague nada fora dessa pasta, não faça git push, não envie mensagens ou emails, "
        "não compre nem publique nada e nunca peça ou digite senhas.",
        "Responda em português do Brasil.",
    ]
    if "pdf" in t:
        partes.append("Para PDF, use a skill de pdf do Claude Code se existir "
                      "(ex.: anthropic-skills:pdf); senão Python (reportlab) ou LibreOffice.")
    if re.search(r"\b(apresentacao|slides?|pptx|powerpoint)\b", t):
        partes.append("Para apresentação, use a skill pptx do Claude Code se existir "
                      "(ex.: anthropic-skills:pptx); senão python-pptx.")
    if re.search(r"\b(word|docx|documento)\b", t):
        partes.append("Para Word, use a skill docx do Claude Code se existir "
                      "(ex.: anthropic-skills:docx); senão python-docx.")
    if "canva" in t:
        partes.append("Canva: use o conector do Canva (ferramentas mcp do Canva) se estiver "
                      "disponível e diga o link do design. Se não estiver, diga que o usuário "
                      "precisa entrar no Canva no Chrome do Atlas e pare ali.")
    if escolar:
        try:
            partes.append("Este é um trabalho escolar. Siga estas regras de escrita:\n\n"
                          + SKILL_ESCRITA.read_text(encoding="utf-8"))
        except OSError:
            log.warning("Sem %s", SKILL_ESCRITA)
    partes.append('Na sua última mensagem, a primeira linha tem que ser "Resumo: " e uma frase '
                  "curta em português dizendo o que ficou pronto (vai ser falada em voz alta: "
                  "sem markdown, sem caminho de arquivo longo).")
    return "\n\n".join(partes)


def montar_comando(prompt: str, sessao_id: str, titulo: str, sistema: str = "",
                   retomar: bool = False) -> list:
    cmd = ["nice", "-n", str(NICE), _cli(), "-p", "--output-format", "stream-json", "--verbose",
           "--permission-mode", _permissao(), "--permission-prompts", "none", "-n", titulo]
    cmd += ["--resume", sessao_id] if retomar else ["--session-id", sessao_id]
    if _ajuste("CLAUDE_REMOTE", True):
        cmd += ["--remote-control", titulo]
    if sistema:
        cmd += ["--append-system-prompt", sistema]
    return cmd + ["--", prompt]


def resolver_pasta(pasta: Optional[str], titulo: str) -> Path:
    """Sem pasta: ~/Documentos/Atlas-trabalhos/<data>-<título> (criada). Com pasta: tem que
    existir, dentro da home (ou /tmp), e não pode ser a home inteira. Nome solto ("Atlas")
    é procurado na home e em Documentos. Levanta ValueError com a frase para o usuário."""
    casa = Path.home()
    if not pasta or not pasta.strip():
        p = _pasta_trabalhos() / f"{datetime.now():%Y-%m-%d}-{slug(titulo)}"
        n = 2
        base = p
        while p.exists():
            p = base.with_name(f"{base.name}-{n}")
            n += 1
        p.mkdir(parents=True)
        return p
    bruto = Path(pasta.strip()).expanduser()
    candidatos = [bruto] if bruto.is_absolute() else [casa / bruto, casa / "Documentos" / bruto]
    if not bruto.is_absolute():
        alvo = normalizar(pasta)
        for raiz in (casa, casa / "Documentos", casa / "Documents"):
            try:
                candidatos += [d for d in raiz.iterdir() if d.is_dir() and normalizar(d.name) == alvo]
            except OSError:
                pass
    for c in candidatos:
        if c.is_dir():
            c = c.resolve()
            dentro = c == casa or casa in c.parents or Path("/tmp") in c.parents
            if not dentro:
                raise ValueError("Só abro sessões em pastas dentro da sua pasta pessoal.")
            if c == casa:
                raise ValueError("Não abro uma sessão na sua pasta pessoal inteira; diga qual pasta.")
            return c
    raise ValueError(f"Não achei a pasta {pasta}.")


# ------------------------------------------------------------------ ler o log (stream-json)
def ler_log(caminho) -> dict:
    """{"fim", "ok", "texto", "categoria", "detalhe", "precisa", "custo"} do fim do log."""
    saida = {"fim": False, "ok": False, "texto": "", "categoria": "", "detalhe": "", "precisa": ""}
    try:
        with open(caminho, "rb") as f:
            f.seek(0, os.SEEK_END)
            tamanho = f.tell()
            f.seek(max(0, tamanho - CAUDA_LOG))
            linhas = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return saida
    for linha in linhas:
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        if d.get("type") == "system" and d.get("subtype") == "post_turn_summary":
            saida.update(categoria=d.get("status_category") or "", detalhe=d.get("status_detail") or "",
                         precisa=d.get("needs_action") or "")
        elif d.get("type") == "assistant":
            textos = [b.get("text", "") for b in (d.get("message") or {}).get("content") or []
                      if isinstance(b, dict) and b.get("type") == "text"]
            if any(t.strip() for t in textos):
                saida["texto"] = "\n".join(textos)
        elif d.get("type") == "result":
            saida.update(fim=True, ok=not d.get("is_error") and d.get("subtype") == "success",
                         custo=d.get("total_cost_usd"))
            if isinstance(d.get("result"), str) and d["result"].strip():
                saida["texto"] = d["result"]
    return saida


def _sem_markdown(texto: str) -> str:
    texto = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", texto)          # [nome](link) -> nome
    texto = re.sub(r"[*_`#>]+", "", texto)
    texto = re.sub(r"(~|/home/\w+)?(/[\w.\-]+){2,}/?", "", texto)    # caminhos longos
    return " ".join(texto.split())


def resumo_frase(texto: str, limite: int = 220) -> str:
    """A linha "Resumo: ..." do fim; senão a primeira frase. Sem markdown, curta."""
    if not texto:
        return ""
    m = re.search(r"(?im)^\s*\**resumo\**\s*:\s*(.+)$", texto)
    frase = m.group(1) if m else ""
    if not frase:
        primeira = next((l for l in texto.splitlines() if l.strip()), "")
        frase = re.split(r"(?<=[.!?])\s", primeira.strip(), maxsplit=1)[0]
    frase = _sem_markdown(frase).strip(" .") + "."
    if len(frase) > limite:
        frase = frase[:limite].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return frase


# ------------------------------------------------------------------ avisar
def silencio(agora: Optional[datetime] = None) -> bool:
    """Madrugada: das 23h às 7h (CLAUDE_SILENCIO) o Atlas não fala esses avisos."""
    ini, fim = _ajuste("CLAUDE_SILENCIO", (23, 7))
    h = (agora or datetime.now()).hour
    return h >= ini or h < fim if ini > fim else ini <= h < fim


def _notificar(texto: str):
    try:
        subprocess.run(["notify-send", "--app-name=Atlas", "Claude", texto], check=False,
                       timeout=5, stdin=subprocess.DEVNULL, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


def avisar(texto: str, falar: bool = True):
    """Fala pelo núcleo (se ligado) fora da madrugada; senão só a notificação na tela."""
    if falar and AVISAR is not None and not silencio():
        try:
            AVISAR(texto)
            return
        except Exception:      # noqa: BLE001
            log.exception("Aviso do Claude falhou; vai por notificação")
    _notificar(texto)


# ------------------------------------------------------------------ tarefas do Atlas
def _vivo(pid) -> bool:
    try:
        pid = int(pid)
        os.kill(pid, 0)
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes()
        return b"claude" in cmd
    except (TypeError, ValueError, OSError):
        return False


def _ambiente() -> dict:
    env = os.environ.copy()
    for chave in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT"):
        env.pop(chave, None)          # o Atlas não é uma sessão do Claude: nada de "aninhada"
    for chave in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        env.pop(chave, None)          # a key do .env é do Haiku: as tarefas vão pela assinatura
    caminho = str(Path(_cli()).parent)
    if caminho not in env.get("PATH", "").split(":"):
        env["PATH"] = caminho + ":" + env.get("PATH", "/usr/bin:/bin")
    return env


def _lancar(cmd: list, pasta: Path, log_path: Path) -> subprocess.Popen:
    saida = open(log_path, "ab")
    erro = open(log_path.with_suffix(".err"), "ab")
    try:
        return subprocess.Popen(cmd, cwd=str(pasta), stdin=subprocess.DEVNULL, stdout=saida,
                                stderr=erro, start_new_session=True, close_fds=True,
                                env=_ambiente())
    finally:
        saida.close()
        erro.close()


def _esperar(tid: str, proc: subprocess.Popen):
    try:
        proc.wait()
    finally:
        _processos.pop(tid, None)
        terminou(tid)


def terminou(tid: str, falar: bool = True) -> Optional[dict]:
    """Lê o log da tarefa, marca no registro e avisa (uma vez só)."""
    with _trava_fim:
        return _terminou(tid, falar)


def _terminou(tid: str, falar: bool) -> Optional[dict]:
    tarefa = next((t for t in ler_registro() if t["id"] == tid), None)
    if tarefa is None or tarefa.get("estado") != "rodando":
        return tarefa
    r = ler_log(tarefa["log"])
    resumo = resumo_frase(r["texto"]) or (r["detalhe"] + "." if r["detalhe"] else "")
    if r["fim"] and r["ok"] and r["categoria"] != "blocked":
        estado, frase = "terminou", f"A tarefa {tarefa['titulo']} terminou. {resumo}".strip()
    elif r["fim"] and r["ok"]:
        estado = "travou"
        precisa = f" Precisa de você: {r['precisa']}." if r["precisa"] else ""
        frase = f"A tarefa {tarefa['titulo']} parou no meio. {resumo}{precisa}".strip()
    else:
        estado = "erro"
        frase = f"A tarefa {tarefa['titulo']} deu erro e não terminou."
    tarefa = _atualizar(tid, estado=estado, resumo=resumo, categoria=r["categoria"],
                        precisa=r["precisa"], fim=time.time(), avisado=True)
    log.info("Tarefa do Claude %s: %s (%s)", tid, estado, resumo)
    if falar:
        avisar(frase)
    if _ajuste("CLAUDE_ABRIR_NO_APP", False) and estado != "erro":
        abrir_no_app(tid)
    return tarefa


def abrir_no_app(sessao_id: str) -> bool:
    """O app Claude importa a sessão do CLI pelo deep link claude://resume?session=<uuid>.
    NÃO VERIFICADO na prática (visto no código do app 2026-11)."""
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", sessao_id or ""):
        return False
    try:
        subprocess.Popen(["xdg-open", f"claude://resume?session={sessao_id}"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def conferir_tarefas(falar: bool = True) -> list:
    """Tarefas "rodando" cujo processo já morreu (o Atlas reiniciou no meio): fecha e avisa."""
    fechadas = []
    for t in ler_registro():
        if t.get("estado") == "rodando" and t["id"] not in _processos and not _vivo(t.get("pid")):
            fechadas.append(terminou(t["id"], falar=falar))
    return [f for f in fechadas if f]


def pedir(tarefa: str, pasta: Optional[str] = None, titulo: Optional[str] = None,
          escolar: Optional[bool] = None) -> dict:
    """Abre a sessão. Devolve {"ok", "mensagem", "tarefa"?}."""
    tarefa = (tarefa or "").strip()
    if not tarefa:
        return {"ok": False, "mensagem": "Faltou dizer o que o Claude deve fazer."}
    if not Path(_cli()).exists():
        return {"ok": False, "mensagem": "Não achei o Claude Code neste PC."}
    rodando = [t for t in ler_registro() if t.get("estado") == "rodando"
               and (t["id"] in _processos or _vivo(t.get("pid")))]
    if len(rodando) >= MAX_RODANDO:
        return {"ok": False, "mensagem": f"Já tem {len(rodando)} tarefas do Claude rodando; "
                                         "espera uma terminar."}
    titulo = (titulo or "").strip() or titulo_padrao(tarefa)
    try:
        dir_ = resolver_pasta(pasta, titulo)
    except ValueError as e:
        return {"ok": False, "mensagem": str(e)}
    except OSError:
        return {"ok": False, "mensagem": "Não consegui criar a pasta do trabalho."}
    escolar = eh_escolar(tarefa) if escolar is None else bool(escolar)
    tid = str(uuid.uuid4())
    log_path = dir_ / f".atlas-claude-{tid[:8]}.jsonl"
    cmd = montar_comando(tarefa, tid, titulo, instrucoes(dir_, tarefa, escolar))
    try:
        proc = _lancar(cmd, dir_, log_path)
    except OSError as e:
        log.error("Não abriu o Claude Code: %s", e)
        return {"ok": False, "mensagem": "Não consegui abrir o Claude Code."}
    item = {"id": tid, "titulo": titulo, "tarefa": tarefa[:500], "pasta": str(dir_),
            "log": str(log_path), "pid": proc.pid, "inicio": time.time(), "estado": "rodando",
            "escolar": escolar, "avisado": False}
    with _trava:
        tarefas = ler_registro()
        tarefas.append(item)
        _gravar_registro(tarefas)
    _processos[tid] = proc
    threading.Thread(target=_esperar, args=(tid, proc), daemon=True,
                     name=f"claude-{tid[:8]}").start()
    log.info("Tarefa do Claude %s aberta em %s: %s", tid, dir_, titulo)
    return {"ok": True, "tarefa": item,
            "mensagem": f"Abri uma sessão do Claude para {titulo}; te aviso quando terminar."}


def continuar(tarefa: dict, mensagem: str) -> dict:
    """Manda mais uma mensagem para uma tarefa do Atlas que já parou (claude -p --resume)."""
    if tarefa.get("estado") == "rodando" and (tarefa["id"] in _processos or _vivo(tarefa.get("pid"))):
        return {"ok": False, "mensagem": f"A tarefa {tarefa['titulo']} ainda está trabalhando; "
                                         "espera ela terminar."}
    dir_ = Path(tarefa["pasta"])
    if not dir_.is_dir():
        return {"ok": False, "mensagem": "A pasta dessa tarefa sumiu."}
    cmd = montar_comando(mensagem, tarefa["id"], tarefa["titulo"],
                         instrucoes(dir_, mensagem, bool(tarefa.get("escolar"))), retomar=True)
    try:
        proc = _lancar(cmd, dir_, Path(tarefa["log"]))
    except OSError:
        return {"ok": False, "mensagem": "Não consegui abrir o Claude Code."}
    _atualizar(tarefa["id"], estado="rodando", pid=proc.pid, avisado=False, inicio=time.time())
    _processos[tarefa["id"]] = proc
    threading.Thread(target=_esperar, args=(tarefa["id"], proc), daemon=True).start()
    return {"ok": True, "mensagem": f"Mandei para a tarefa {tarefa['titulo']}; te aviso quando terminar."}


# ------------------------------------------------------------------ sessões do app (JSON)
def sessoes_app() -> list:
    """Sessões do app, não arquivadas, da mais recente, com o que interessa para o estado."""
    saida = []
    for d in cs._ler_todas():
        if d.get("isArchived"):
            continue
        resumo = d.get("postTurnSummary") if isinstance(d.get("postTurnSummary"), dict) else {}
        wrap = d.get("turnWrapUp") if isinstance(d.get("turnWrapUp"), dict) else {}
        saida.append({
            "id": d.get("sessionId", ""), "cli": d.get("cliSessionId", ""),
            "titulo": (d.get("title") or "").strip() or "Sem título",
            "atividade": (d.get("lastActivityAt") or 0) / 1000,
            "foco": (d.get("lastFocusedAt") or 0) / 1000,
            "turnos": d.get("completedTurns") or 0,
            "resumo_de": d.get("postTurnSummaryFor") or resumo.get("summarizes_uuid") or "",
            "categoria": resumo.get("status_category") or "",
            "detalhe": resumo.get("status_detail") or "",
            "precisa": resumo.get("needs_action") or "",
            "fechamento": wrap.get("description") or "",
            "esperando": bool(d.get("interruptedAwaitingPerson")),
            "parado": bool(d.get("lastTurnStopped")),
        })
    saida.sort(key=lambda s: s["atividade"], reverse=True)
    return saida


def status_cli() -> dict:
    """cliSessionId -> "busy"/"idle" (claude agents --json). {} se não deu."""
    try:
        r = subprocess.run([_cli(), "agents", "--json"], capture_output=True, text=True,
                           timeout=10, stdin=subprocess.DEVNULL, env=_ambiente())
        return {a.get("sessionId"): a.get("status") for a in json.loads(r.stdout or "[]")
                if isinstance(a, dict)}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def titulo_curto(titulo: str, palavras: int = 6) -> str:
    """As primeiras palavras do título, sem pontuação solta no fim (vai virar fala)."""
    p = titulo.split()
    return " ".join(p[:palavras]).rstrip(" :,;.—-")


def _sem_repetir(titulos) -> list:
    vistos, saida = set(), []
    for t in titulos:
        if normalizar(t) not in vistos:
            vistos.add(normalizar(t))
            saida.append(t)
    return saida


def _ha_quanto(segundos: float) -> str:
    m = int(max(0, segundos) // 60)
    if m < 1:
        return "agora há pouco"
    if m < 60:
        return f"há {m} minuto{'s' if m > 1 else ''}"
    h = m // 60
    if h < 24:
        return f"há {h} hora{'s' if h > 1 else ''}"
    d = h // 24
    return f"há {d} dia{'s' if d > 1 else ''}"


def frase_estado(s: dict, status: str = "", agora: Optional[float] = None) -> str:
    """Uma ou duas frases sobre a sessão do app, para falar."""
    agora = agora or time.time()
    t = titulo_curto(s["titulo"])
    if status == "busy":
        return f"A sessão {t} está trabalhando agora."
    quando = _ha_quanto(agora - s["atividade"]) if s["atividade"] else ""
    if s["esperando"]:
        base = f"A sessão {t} está te esperando"
    elif s["categoria"] == "blocked":
        base = f"A sessão {t} parou e precisa de você"
    elif s["categoria"] == "review_ready":
        base = f"A sessão {t} terminou e está pronta para você revisar"
    elif s["parado"]:
        base = f"A sessão {t} foi interrompida"
    else:
        base = f"A sessão {t} terminou"
    frase = f"{base}{', ' + quando if quando else ''}."
    extra = s["fechamento"] or s["detalhe"]
    if extra:
        frase += " " + resumo_frase(extra)
    if s["categoria"] == "blocked" and s["precisa"] and not s["fechamento"]:
        frase += f" Falta: {s['precisa'].rstrip('.')}."
    return frase


def frase_tarefa(t: dict) -> str:
    if t.get("estado") == "rodando":
        return f"A tarefa {t['titulo']} ainda está trabalhando, começou {_ha_quanto(time.time() - t['inicio'])}."
    if t.get("estado") == "terminou":
        return f"A tarefa {t['titulo']} terminou. {t.get('resumo') or ''}".strip()
    if t.get("estado") == "travou":
        falta = f" Falta: {t['precisa']}." if t.get("precisa") else ""
        return f"A tarefa {t['titulo']} parou no meio. {t.get('resumo') or ''}{falta}".strip()
    return f"A tarefa {t['titulo']} deu erro."


def _achar(pedido: str):
    """('tarefa', dict) ou ('app', dict) ou (None, None). Tarefa do Atlas ganha no empate."""
    tarefas = [dict(t, titulo=t["titulo"]) for t in reversed(ler_registro())]
    app = sessoes_app()
    t, _ = cs.escolher(pedido, tarefas)
    s, _ = cs.escolher(pedido, app)
    nt = cs.nota_titulo(pedido, t["titulo"]) if t else 0
    ns = cs.nota_titulo(pedido, s["titulo"]) if s else 0
    if t and nt >= ns:
        return "tarefa", t
    if s:
        return "app", s
    return None, None


def ver(sessao: str = "") -> dict:
    """{"ok", "mensagem", "dados"}. Vazio: o que está rodando, esperando ou acabou de terminar."""
    conferir_tarefas(falar=False)
    if not normalizar(sessao):
        return _panorama()
    tipo, s = _achar(sessao)
    if tipo is None:
        return {"ok": False, "mensagem": f"Não achei nenhuma sessão parecida com '{sessao}'."}
    if tipo == "tarefa":
        t = next((x for x in ler_registro() if x["id"] == s["id"]), s)
        return {"ok": True, "mensagem": frase_tarefa(t), "dados": t}
    status = status_cli().get(s["cli"], "")
    return {"ok": True, "mensagem": frase_estado(s, status), "dados": dict(s, status=status)}


def _panorama() -> dict:
    agora = time.time()
    partes = []
    rodando = [t for t in ler_registro() if t.get("estado") == "rodando"]
    if rodando:
        partes.append("Tarefas do Atlas rodando: " + ", ".join(t["titulo"] for t in rodando) + ".")
    app = sessoes_app()
    esperando = [s for s in app if s["esperando"] or s["categoria"] == "blocked"]
    esperando = [s for s in esperando if agora - s["atividade"] < 2 * 86400]
    if esperando:
        nomes = _sem_repetir(titulo_curto(s["titulo"], 5) for s in esperando)
        partes.append("Esperando você: " + ", ".join(nomes[:4]) + ".")
    status = status_cli()
    ocupadas = [s for s in app if status.get(s["cli"]) == "busy"]
    if ocupadas:
        nomes = _sem_repetir(titulo_curto(s["titulo"], 5) for s in ocupadas)
        partes.append("Trabalhando agora: " + ", ".join(nomes[:4]) + ".")
    if not partes:
        recente = app[0] if app else None
        if recente is None:
            return {"ok": False, "mensagem": "Não achei nenhuma sessão do Claude."}
        partes.append("Nenhuma sessão está esperando você. " + frase_estado(recente, agora=agora))
    return {"ok": True, "mensagem": " ".join(partes)}


# ------------------------------------------------------------------ falar com sessão do app
DICAS_CAMPO = ("responder", "resposta", "mensagem", "message", "reply", "pergunte", "digite",
               "escreva", "prompt", "type", "ask", "follow")
NOMES_ENVIAR = ("enviar mensagem", "enviar", "send message", "send", "submit")


def achar_campo(itens: list) -> Optional[dict]:
    """O campo de mensagem da sessão aberta: editável, fora da barra lateral; o que tem cara
    de "Responder..."; senão o mais embaixo (o composer fica no pé da janela)."""
    campos = [it for it in itens if it.get("e") and it.get("x", 0) >= LARGURA_BARRA
              and "senha" not in normalizar(it.get("n", "")) and "password" not in it.get("p", "")]
    if not campos:
        return None
    com_dica = [it for it in campos if any(d in normalizar(it["n"]).split() or
                                          normalizar(it["n"]).startswith(d) for d in DICAS_CAMPO)]
    busca = [it for it in campos if any(p in normalizar(it["n"]) for p in ("buscar", "pesquisar", "search", "filtrar"))]
    escolha = [c for c in (com_dica or campos) if c not in busca] or (com_dica or campos)
    return max(escolha, key=lambda it: (it.get("y", 0), it.get("f", False)))


def achar_enviar(itens: list) -> Optional[dict]:
    clicaveis = [it for it in itens if it.get("a") and it.get("x", 0) >= LARGURA_BARRA]
    for nome in NOMES_ENVIAR:
        achados = [it for it in clicaveis if normalizar(it["n"]) == nome]
        if achados:
            return max(achados, key=lambda it: it.get("y", 0))
    return None


def _enviar_no_app(s: dict, mensagem: str) -> dict:
    from executor.ferramentas import tela
    try:
        leitura = tela.ler(cs.APP, limite=400)
    except tela.ErroTela as e:
        return {"ok": False, "mensagem": str(e)}
    link = cs._link_da_sessao(s["titulo"], leitura["itens"])
    if link is None:
        return {"ok": False, "mensagem": f"Não achei a sessão {titulo_curto(s['titulo'])} na barra lateral do Claude."}
    r = tela.clicar(link["n"], cs.APP, leitura=leitura)
    if not r["ok"]:
        return {"ok": False, "mensagem": r["mensagem"]}
    time.sleep(ESPERA_ABRIR)
    try:
        leitura = tela.ler(cs.APP, limite=400)
    except tela.ErroTela as e:
        return {"ok": False, "mensagem": str(e)}
    campo = achar_campo(leitura["itens"])
    if campo is None:
        return {"ok": False, "mensagem": "Abri a sessão, mas não achei o campo de mensagem."}
    tela._voar_ate(campo, leitura, clicar=True)
    resp = tela.ajudante({"cmd": "digitar", "alvo": leitura["janela"], "c": campo["c"],
                          "n": campo["n"], "texto": mensagem})
    if not resp.get("ok"):
        return {"ok": False, "mensagem": resp.get("mensagem") or "Não consegui escrever a mensagem."}
    time.sleep(0.4)
    try:
        leitura = tela.ler(cs.APP, limite=400)
    except tela.ErroTela as e:
        return {"ok": False, "mensagem": str(e)}
    botao = achar_enviar(leitura["itens"])
    if botao is None:
        return {"ok": False, "mensagem": "Escrevi a mensagem, mas não achei o botão de enviar; "
                                         "é só apertar Enter lá."}
    antes = s["atividade"]
    r = tela.clicar(botao["n"], cs.APP, permitir_arriscado=True, leitura=leitura)
    if not r["ok"]:
        return {"ok": False, "mensagem": r["mensagem"]}
    time.sleep(ESPERA_ENVIO)
    depois = next((x for x in sessoes_app() if x["id"] == s["id"]), None)
    conferido = bool(depois and depois["atividade"] > antes)
    return {"ok": True, "conferido": conferido,
            "mensagem": f"Mandei a mensagem para a sessão {titulo_curto(s['titulo'])}."}


def falar(sessao: str, mensagem: str) -> dict:
    mensagem = (mensagem or "").strip()
    if not mensagem:
        return {"ok": False, "mensagem": "Faltou dizer a mensagem."}
    conferir_tarefas(falar=False)
    tipo, s = _achar(sessao)
    if tipo is None:
        return {"ok": False, "mensagem": f"Não achei nenhuma sessão parecida com '{sessao}'."}
    if tipo == "tarefa":
        t = next((x for x in ler_registro() if x["id"] == s["id"]), s)
        return continuar(t, mensagem)
    return _enviar_no_app(s, mensagem)


# ------------------------------------------------------------------ vigia (avisos proativos)
class Vigia:
    """Olha o mtime dos JSON do app; quando uma sessão termina um turno ou fica esperando o
    usuário, devolve a frase do aviso. A primeira olhada só decora o estado (não fala nada)."""

    def __init__(self):
        self.mtimes: dict = {}
        self.marca: dict = {}        # id -> (turnos, resumo_de, esperando)
        self.pendente: dict = {}     # id -> quando o turno acabou sem resumo ainda
        self.ultimo_aviso: dict = {}
        self.ultimo_geral = 0.0
        self.primeira = True

    def _mudou(self) -> bool:
        atual = {}
        for arq in Path(cs.PASTA).glob("*/*/local_*.json"):
            try:
                atual[str(arq)] = arq.stat().st_mtime
            except OSError:
                pass
        mudou = atual != self.mtimes
        self.mtimes = atual
        return mudou

    def passo(self, agora: Optional[float] = None) -> list:
        agora = agora or time.time()
        if not self._mudou() and not self.pendente:
            return []
        eventos = []
        vistos = set()
        for s in sessoes_app():
            sid = s["id"]
            vistos.add(sid)
            marca = (s["turnos"], s["resumo_de"], s["esperando"])
            antes = self.marca.get(sid)
            self.marca[sid] = marca
            if self.primeira or antes is None:
                continue
            tipo = None
            if s["esperando"] and not antes[2]:
                tipo = "esperando"
            elif s["resumo_de"] and s["resumo_de"] != antes[1]:
                tipo = "turno"
                self.pendente.pop(sid, None)
            elif s["turnos"] > antes[0]:
                self.pendente.setdefault(sid, agora)
            if tipo is None and sid in self.pendente and agora - self.pendente[sid] >= ESPERA_RESUMO:
                tipo = "turno"
                self.pendente.pop(sid)
            if tipo is None:
                continue
            if agora - s["foco"] < FOCO_RECENTE:
                continue                         # ele está olhando para essa sessão
            if agora - self.ultimo_aviso.get(sid, 0) < COOLDOWN_SESSAO:
                continue
            eventos.append((tipo, s))
        for sid in list(self.pendente):
            if sid not in vistos:
                self.pendente.pop(sid)
        self.primeira = False
        if not eventos:
            return []
        if agora - self.ultimo_geral < COOLDOWN_GERAL:
            return []
        for _, s in eventos:
            self.ultimo_aviso[s["id"]] = agora
        self.ultimo_geral = agora
        return [frase_aviso(eventos)]


def frase_aviso(eventos: list) -> str:
    def uma(tipo, s):
        t = titulo_curto(s["titulo"], 5)
        if tipo == "esperando":
            return f"A sessão {t} está te esperando."
        if s["categoria"] == "blocked":
            return f"A sessão {t} parou e precisa de você."
        if s["categoria"] == "review_ready":
            return f"A sessão {t} terminou e está pronta para revisar."
        return f"A sessão {t} terminou."
    if len(eventos) <= 2:
        return " ".join(uma(*e) for e in eventos)
    return f"{len(eventos)} sessões do Claude terminaram ou estão te esperando."


def _laco_vigia(intervalo: float):
    vigia = Vigia()
    while True:
        try:
            conferir_tarefas()
            if _ajuste("CLAUDE_AVISOS", True):
                for frase in vigia.passo():
                    log.info("Aviso do Claude: %s", frase)
                    if not silencio():           # de madrugada nem notificação: o app já avisa
                        avisar(frase)
        except Exception:      # noqa: BLE001 — o vigia nunca derruba o Atlas
            log.exception("Vigia do Claude falhou nesta volta")
        time.sleep(intervalo)


def ligar_vigia(avisar_com: Optional[Callable[[str], None]] = None,
                intervalo: float = INTERVALO_VIGIA) -> bool:
    """O núcleo chama uma vez: ligar_vigia(self.avisar). Idempotente."""
    global AVISAR
    if avisar_com is not None:
        AVISAR = avisar_com
    t = _vigia["thread"]
    if t is not None and t.is_alive():
        return False
    t = threading.Thread(target=_laco_vigia, args=(intervalo,), daemon=True, name="vigia-claude")
    _vigia["thread"] = t
    t.start()
    return True


# ------------------------------------------------------------------ ferramentas do Haiku
def pedir_ao_claude(tarefa: str, pasta: str = "", titulo: str = "", escolar: Optional[bool] = None) -> Resultado:
    r = pedir(tarefa, pasta or None, titulo or None, escolar)
    if r["ok"]:
        ligar_vigia()        # garante que tarefas de um Atlas reiniciado também são fechadas
        t = r["tarefa"]
        return Resultado(True, r["mensagem"], dados={"titulo": t["titulo"], "pasta": t["pasta"],
                                                     "escolar": t["escolar"]}, verificado=True)
    return Resultado(False, r["mensagem"])


def ver_sessao(sessao: str = "") -> Resultado:
    r = ver(sessao)
    return Resultado(r["ok"], r["mensagem"], verificado=r["ok"])


def falar_com_sessao(sessao: str, mensagem: str) -> Resultado:
    r = falar(sessao, mensagem)
    return Resultado(r["ok"], r["mensagem"], verificado=bool(r.get("conferido", r["ok"])))


FERRAMENTAS = [
    Ferramenta(
        nome="pedir_ao_claude",
        descricao="Abre uma sessão NOVA do Claude Code em segundo plano para fazer uma tarefa "
                  "de verdade no PC: trabalho escolar, PDF, apresentação, documento, Canva, "
                  "pesquisa com fontes, mexer num projeto. Responde na hora e avisa sozinho "
                  "quando terminar. Escreva a tarefa completa e detalhada (matéria, tema, "
                  "tamanho, formato, prazo) como o usuário falou. Sem pasta, cria uma em "
                  "Documentos/Atlas-trabalhos.",
        parametros={"type": "object", "properties": {
            "tarefa": {"type": "string", "description": "o pedido completo para o Claude"},
            "pasta": {"type": "string", "description": "pasta do projeto, se for mexer num "
                                                       "projeto existente (caminho ou nome)"},
            "titulo": {"type": "string", "description": "nome curto da tarefa (ex.: 'trabalho "
                                                        "de história sobre a Revolução Francesa')"},
            "escolar": {"type": "boolean", "description": "true se é trabalho da escola (escrita "
                                                          "de aluno do 9º ano, com fontes)"}},
            "required": ["tarefa"]},
        nivel=Nivel.AVISA, funcao=pedir_ao_claude, tempo_maximo=20, tags=["claude"]),
    Ferramenta(
        nome="ver_sessao",
        descricao="Conta como está uma sessão do Claude (do app ou aberta pelo Atlas): se "
                  "terminou, se está trabalhando, se parou e precisa do usuário, e o resumo. "
                  "Vazio = panorama do que está rodando ou esperando.",
        parametros={"type": "object", "properties": {
            "sessao": {"type": "string", "description": "título da sessão como foi falado "
                                                        "(ex.: 'jogos', 'trabalho de história')"}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=ver_sessao, tempo_maximo=20, tags=["claude"]),
    Ferramenta(
        nome="falar_com_sessao",
        descricao="Manda uma mensagem do usuário para uma sessão do Claude que já existe (no app "
                  "Claude, escrevendo no campo e enviando; ou numa tarefa aberta pelo Atlas). "
                  "Leia a mensagem e a sessão antes do 'posso?'.",
        parametros={"type": "object", "properties": {
            "sessao": {"type": "string", "description": "título da sessão como foi falado"},
            "mensagem": {"type": "string", "description": "o texto a mandar, nas palavras do usuário"}},
            "required": ["sessao", "mensagem"]},
        nivel=Nivel.CONFIRMA, funcao=falar_com_sessao, tempo_maximo=60, tags=["claude"]),
]
