# SPDX-License-Identifier: MIT
"""Pacote Programador: situação do git, últimos commits, rodar os testes do projeto, GitHub
(PRs, issues e CI) e pegar o erro copiado ou do último teste para o Atlas explicar.

- Projetos: as pastas da configuração "projetos" (a primeira é a padrão).
- Testes: descobre sozinho (pytest, npm, cargo, go, make), roda com prioridade baixa e
  tempo máximo; a saída fica em ultimo_teste.txt na pasta do plugin.
- GitHub: API pública (sem login, 60 pedidos/hora) ou com token colado em Configurar
  (fica só no PC). Sem internet = resposta educada.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

AGENTE = "Atlas-assistente/1.0"
API = "https://api.github.com"


class SemInternet(Exception):
    pass


# ------------------------------------------------------------------ projetos

def _projetos() -> list[Path]:
    texto = plugin.configuracao("projetos", "") or ""
    pastas = [Path(os.path.expanduser(p.strip())) for p in re.split(r"[,;\n]+", texto) if p.strip()]
    return pastas


def _projeto(nome: str = "") -> Path | None:
    pastas = _projetos()
    if not nome:
        return pastas[0] if pastas else None
    alvo = b.normal(nome)
    for p in pastas:
        if b.normal(p.name) == alvo:
            return p
    for p in pastas:
        if alvo in b.normal(p.name):
            return p
    candidato = Path(os.path.expanduser(nome))
    return candidato if candidato.is_dir() else None


def _sem_projeto(nome: str) -> Resultado:
    if nome:
        return Resultado(False, f"Não achei o projeto {nome}. Ponha a pasta dele em Configurar, no plugin Programador.")
    return Resultado(False, "Qual projeto? Ponha as pastas dos seus projetos em Configurar, no plugin Programador.")


def rodar(cmd: list[str], pasta: Path, tempo: float = 20) -> tuple[int, str]:
    """Roda um comando na pasta (sem shell). Os testes trocam esta função."""
    try:
        p = subprocess.run(cmd, cwd=pasta, capture_output=True, text=True, timeout=tempo,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "CI": "1"})
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        saida = e.stdout or ""                    # no tempo esgotado vem em bytes mesmo com text=True
        if isinstance(saida, bytes):
            saida = saida.decode("utf-8", "replace")
        return 124, f"{saida}\n[tempo esgotado depois de {int(tempo)} s]"
    except FileNotFoundError:
        if not Path(pasta).is_dir():
            return 127, f"a pasta {pasta} não existe"
        return 127, f"{cmd[0]}: não está instalado"
    except OSError as e:                          # pasta sem permissão, não é pasta...
        return 126, str(e)


# ------------------------------------------------------------------ git

@plugin.ferramenta(
    descricao=("Situação do git de um projeto: branch, arquivos mudados, commits para mandar ou "
               "receber e o último commit. Use para 'como está o git?', 'tem coisa sem commit?'."),
    parametros={"projeto": {"type": "string", "description": "Nome da pasta do projeto (vazio = o padrão)."}})
def dev_git_situacao(projeto: str = "") -> Resultado:
    pasta = _projeto(projeto)
    if not pasta:
        return _sem_projeto(projeto)
    cod, saida = rodar(["git", "status", "--porcelain=v1", "--branch"], pasta)
    if cod != 0:
        return Resultado(False, f"{pasta.name} não é um repositório git.")
    linhas = saida.splitlines()
    cab = linhas[0] if linhas and linhas[0].startswith("##") else ""
    arquivos = [l for l in linhas if not l.startswith("##") and l.strip()]
    novos = sum(1 for l in arquivos if l.startswith("??"))
    mudados = len(arquivos) - novos
    branch = re.match(r"## (?:No commits yet on )?(\S+?)(?:\.\.\.|\s|$)", cab)   # 'release-1.2' tem ponto
    frente = re.search(r"ahead (\d+)", cab)
    atras = re.search(r"behind (\d+)", cab)
    _, ultimo = rodar(["git", "log", "-1", "--format=%s|%cr"], pasta)
    partes = [f"{pasta.name}, branch {branch.group(1) if branch else '?'}"]
    if not arquivos:
        partes.append("tudo commitado")
    else:
        if mudados:
            partes.append(f"{mudados} arquivo{'s' if mudados > 1 else ''} mudado{'s' if mudados > 1 else ''}")
        if novos:
            partes.append(f"{novos} novo{'s' if novos > 1 else ''} fora do git")
    if frente:
        partes.append(f"{frente.group(1)} commit(s) para mandar")
    if atras:
        partes.append(f"{atras.group(1)} para receber")
    msg = ", ".join(partes) + "."
    if "|" in ultimo:
        assunto, quando = ultimo.strip().split("|", 1)
        msg += f" Último commit: {assunto} ({_tempo_pt(quando)})."
    return Resultado(True, msg, dados={"arquivos": arquivos[:30]})


TEMPOS = {"seconds": "segundos", "second": "segundo", "minutes": "minutos", "minute": "minuto",
          "hours": "horas", "hour": "hora", "days": "dias", "day": "dia", "weeks": "semanas",
          "week": "semana", "months": "meses", "month": "mês", "years": "anos", "year": "ano"}


def _tempo_pt(texto: str) -> str:
    """'3 hours ago' -> 'há 3 horas'."""
    m = re.match(r"(\d+) (\w+) ago", texto.strip())
    if not m:
        return texto.strip()
    return f"há {m.group(1)} {TEMPOS.get(m.group(2), m.group(2))}"


@plugin.ferramenta(
    descricao="Os últimos commits de um projeto (mensagem, autor e quando).",
    parametros={"projeto": {"type": "string"}, "quantos": {"type": "integer", "minimum": 1, "maximum": 10}})
def dev_commits(projeto: str = "", quantos: int = 3) -> Resultado:
    pasta = _projeto(projeto)
    if not pasta:
        return _sem_projeto(projeto)
    cod, saida = rodar(["git", "log", f"-{int(quantos)}", "--format=%s|%an|%cr"], pasta)
    if cod != 0 or not saida.strip():
        return Resultado(False, f"Não tem commits em {pasta.name}.")
    itens = []
    for linha in saida.strip().splitlines():
        assunto, autor, quando = (linha.split("|") + ["", ""])[:3]
        itens.append(f"{assunto} ({autor}, {_tempo_pt(quando)})")
    return Resultado(True, "; ".join(itens) + ".", dados=itens)


# ------------------------------------------------------------------ testes

def _comando_testes(pasta: Path) -> list[str] | None:
    if (pasta / "pyproject.toml").exists() or (pasta / "pytest.ini").exists() or (pasta / "tests").is_dir():
        py = pasta / ".venv" / "bin" / "python"
        return [str(py) if py.exists() else "python3", "-m", "pytest", "-q", "--no-header", "-x"]
    if (pasta / "package.json").exists():
        try:
            if "test" in json.loads((pasta / "package.json").read_text(encoding="utf-8")).get("scripts", {}):
                return ["npm", "test", "--silent"]
        except Exception:
            pass
    if (pasta / "Cargo.toml").exists():
        return ["cargo", "test", "-q"]
    if (pasta / "go.mod").exists():
        return ["go", "test", "./..."]
    if (pasta / "Makefile").exists() and re.search(r"^test:", (pasta / "Makefile").read_text(errors="ignore"), re.M):
        return ["make", "test"]
    return None


def resumo_testes(saida: str, codigo: int) -> str:
    """Uma frase com o resultado (entende pytest, jest/vitest, cargo e go)."""
    m = re.findall(r"(\d+) (passed|failed|error|errors|skipped)", saida)
    if m:
        cont = {}
        for n, tipo in m:
            cont[tipo.rstrip("s") if tipo == "errors" else tipo] = int(n)
        partes = []
        if cont.get("passed"):
            partes.append(f"{cont['passed']} passaram")
        if cont.get("failed"):
            partes.append(f"{cont['failed']} falharam")
        if cont.get("error"):
            partes.append(f"{cont['error']} com erro")
        return b.lista_falada(partes) or "nenhum teste rodou"
    m = re.search(r"Tests:\s+(?:(\d+) failed, )?(\d+) passed", saida)          # jest
    if m:
        return f"{m.group(2)} passaram" + (f" e {m.group(1)} falharam" if m.group(1) else "")
    m = re.search(r"test result: \w+\. (\d+) passed; (\d+) failed", saida)    # cargo
    if m:
        return f"{m.group(1)} passaram e {m.group(2)} falharam"
    if codigo == 124:
        return "o tempo acabou antes de terminar"
    return "tudo passou" if codigo == 0 else "falhou"


@plugin.ferramenta(
    descricao=("Roda os testes de um projeto (pytest, npm test, cargo, go ou make test) e diz "
               "quantos passaram e falharam. Guarda a saída para explicar o erro depois."),
    parametros={"projeto": {"type": "string"}},
    nivel="avisa", tempo_maximo=900)
def dev_rodar_testes(projeto: str = "") -> Resultado:
    pasta = _projeto(projeto)
    if not pasta:
        return _sem_projeto(projeto)
    cmd = _comando_testes(pasta)
    if not cmd:
        return Resultado(False, f"Não achei como rodar os testes de {pasta.name}.")
    if shutil.which("nice"):
        cmd = ["nice", "-n", "15"] + cmd
    tempo = float(plugin.configuracao("tempo_testes", 300))
    codigo, saida = rodar(cmd, pasta, tempo)
    (plugin.pasta / "ultimo_teste.txt").write_text(saida[-20000:], encoding="utf-8")
    frase = resumo_testes(saida, codigo)
    ok = codigo == 0
    plugin.mostrar(("✅ " if ok else "❌ ") + f"{pasta.name}: {frase}")
    msg = f"Testes de {pasta.name}: {frase}."
    if not ok:
        falhas = re.findall(r"^FAILED (\S+)", saida, re.M)
        if falhas:
            msg += " Primeira falha: " + falhas[0].split("::")[-1] + "."
    return Resultado(ok, msg, dados={"codigo": codigo})


# ------------------------------------------------------------------ erro para explicar

def ler_copiado() -> str:
    """Texto da área de transferência (Wayland ou X11). Os testes trocam esta função."""
    for cmd in (["wl-paste", "-n"], ["xclip", "-o", "-selection", "clipboard"], ["xsel", "-ob"]):
        if shutil.which(cmd[0]):
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
                if p.returncode == 0:
                    return p.stdout
            except Exception:
                continue
    return ""


SINAIS = re.compile(r"(Traceback|Error|Exception|FAILED|error\b|error:|panic|fatal|Erro|undefined|"
                    r"cannot|not found|refused|denied)", re.I)


def trecho_do_erro(texto: str, limite: int = 1500) -> str:
    """O pedaço que importa: do último Traceback (ou primeira linha com cara de erro) até o fim."""
    linhas = [l.rstrip() for l in texto.strip().splitlines()]
    if not linhas:
        return ""
    inicio = None
    for i in range(len(linhas) - 1, -1, -1):
        if linhas[i].startswith("Traceback"):
            inicio = i
            break
    if inicio is None:
        for i, l in enumerate(linhas):
            if SINAIS.search(l):
                inicio = max(0, i - 2)
                break
    trecho = "\n".join(linhas[inicio or 0:])
    if len(trecho) > limite:
        trecho = "…" + trecho[-limite:]
    return trecho


@plugin.ferramenta(
    descricao=("Pega o texto de um erro para você explicar: o que a pessoa COPIOU (Ctrl+C) ou a "
               "saída do último teste que falhou. Depois explique em poucas frases simples o "
               "que deu errado e o que tentar. Para erro só visível na tela, use a ferramenta de "
               "ver a tela do Atlas."),
    parametros={"origem": {"type": "string", "enum": ["copiado", "ultimo_teste"]}})
def dev_pegar_erro(origem: str = "copiado") -> Resultado:
    if origem == "ultimo_teste":
        arq = plugin.pasta / "ultimo_teste.txt"
        texto = arq.read_text(encoding="utf-8") if arq.exists() else ""
        if not texto:
            return Resultado(False, "Ainda não rodei nenhum teste.")
    else:
        texto = ler_copiado()
        if not texto.strip():
            return Resultado(False, "Não tem nada copiado. Selecione o erro, aperte Ctrl+C e peça de novo.")
    trecho = trecho_do_erro(texto)
    return Resultado(True, f"Erro ({origem.replace('_', ' ')}):\n{trecho}", dados={"erro": trecho})


# ------------------------------------------------------------------ GitHub

def baixar(url: str, token: str | None = None):
    """GET na API do GitHub que devolve JSON. Erro de rede vira SemInternet."""
    cab = {"User-Agent": AGENTE, "Accept": "application/vnd.github+json"}
    if token:
        cab["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise LookupError("não encontrado") from e
        if e.code in (401, 403):
            raise PermissionError("sem acesso") from e
        raise SemInternet(str(e)) from e
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def _repo(projeto: str) -> str | None:
    """'dono/repo' da configuração, do texto falado ou do remote origin do projeto."""
    if projeto and re.fullmatch(r"[\w.-]+/[\w.-]+", projeto.strip()):
        return projeto.strip()
    pasta = _projeto(projeto)
    if pasta:
        cod, url = rodar(["git", "remote", "get-url", "origin"], pasta)
        m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?\s*$", url.strip()) if cod == 0 else None
        if m:
            return m.group(1)
    padrao = (plugin.configuracao("repositorio", "") or "").strip()
    return padrao or None


@plugin.ferramenta(
    descricao=("GitHub de um projeto: pull requests abertos, issues abertas ou o resultado do "
               "último CI (GitHub Actions). Só lê; não comenta nem fecha nada."),
    parametros={"o_que": {"type": "string", "enum": ["prs", "issues", "ci"]},
                "projeto": {"type": "string", "description": "Pasta do projeto ou 'dono/repositorio'."}},
    obrigatorios=["o_que"])
def dev_github(o_que: str, projeto: str = "") -> Resultado:
    repo = _repo(projeto)
    if not repo:
        return Resultado(False, "Não sei qual repositório. Diga 'dono/repositório' ou ponha em Configurar.")
    tok = plugin.token("github")
    try:
        if o_que == "ci":
            runs = baixar(f"{API}/repos/{repo}/actions/runs?per_page=1", tok).get("workflow_runs", [])
            if not runs:
                return Resultado(True, f"{repo} não tem CI rodando.")
            r = runs[0]
            estado = {"success": "passou", "failure": "falhou", "cancelled": "foi cancelado",
                      "skipped": "foi pulado", "timed_out": "estourou o tempo"}.get(r.get("conclusion") or "", "")
            if r.get("status") != "completed":
                estado = "ainda está rodando"
            return Resultado(True, f"O último CI de {repo} ({r.get('name', 'CI')}, branch {r.get('head_branch')}) {estado or r.get('conclusion')}.")
        if o_que == "prs":
            itens = baixar(f"{API}/repos/{repo}/pulls?state=open&per_page=20", tok)
            nome, plural = "pull request aberto", "pull requests abertos"
        else:
            itens = [i for i in baixar(f"{API}/repos/{repo}/issues?state=open&per_page=30", tok)
                     if "pull_request" not in i]
            nome, plural = "issue aberta", "issues abertas"
    except SemInternet:
        return Resultado(False, "Estou sem internet para ver o GitHub agora.")
    except LookupError:
        return Resultado(False, f"Não achei o repositório {repo} (se for privado, cole um token em Configurar).")
    except PermissionError:
        return Resultado(False, "O GitHub recusou: o token está errado ou o limite de pedidos acabou.")
    if not itens:
        return Resultado(True, f"{repo} não tem {plural}.")
    titulos = "; ".join(f"#{i['number']} {i['title']}" for i in itens[:3])
    n = len(itens)
    return Resultado(True, f"{repo}: {n} {nome if n == 1 else plural}. {titulos}.",
                     dados=[{"numero": i["number"], "titulo": i["title"]} for i in itens[:10]])
