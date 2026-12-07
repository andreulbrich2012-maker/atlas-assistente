"""Diário do usuário: um resumo por dia em ~/.atlas/memoria/diario/AAAA/MM/DD.md.

Roda sozinho (nucleo/principal.py pede ao Agendador): logo depois da meia-noite (00:05) e,
para o caso de o PC ter dormido ou desligado, de hora em hora confere se falta algum dia.

O resumo de um dia junta, só lendo (nada aqui muda os projetos):
  - as conversas do dia com o Atlas        <DADOS>/conversas/AAAA-MM-DD.txt
  - o que foi construído nos projetos       git log do dia em ~/Atlas (e nos repositórios
                                            das sessões do Claude daquele dia)
  - as sessões do app Claude do dia         ~/.config/Claude/claude-code-sessions/*/*/local_*.json
                                            (title, lastActivityAt/createdAt em ms, cwd)
  - o que ele fez com o Atlas               tabela auditoria do atlas.db (xadrez, estudo, TV...)

O Haiku escreve o parágrafo ("Hoje o usuário..."); o código acrescenta as listas (Projetos,
Com o Atlas). Cada projeto que teve trabalho ganha uma linha datada em
projetos/<projeto>/historico.md. Depois o _indice.md e a busca são atualizados.

Regra da memória: nunca guardar telefones, senhas, chaves, documentos, endereços ou emails.
Tudo o que vai para o disco passa por limpar().
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import sqlite3
import subprocess
import threading
from pathlib import Path

from plataforma import sistema as plat_sistema

log = logging.getLogger("atlas.diario")

JANELA_DIAS = 7                  # olha até 7 dias para trás atrás de dia sem diário
HORA_DIARIO = (0, 5)             # 00:05
CONFERIR_A_CADA = 3600.0         # s
MAX_COMMITS_LINHA = 6            # commits citados por projeto numa linha
PASTA_SESSOES = plat_sistema.pasta_config("Claude") / "claude-code-sessions"
REPOS_FIXOS = [Path.home() / "Atlas"]
PASTAS_GENERICAS = {"documentos", "documents", "projetos", "projects", "dev", "code", "src", "git",
                    "repos", "área de trabalho", "area de trabalho", "desktop", "downloads", "home"}

_TRAVA = threading.Lock()
_dias_vazios: set = set()        # dias já conferidos sem nada para contar (não refaz de hora em hora)


# ---------------- privacidade ----------------
_PROIBIDOS = [
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),                                    # email
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),                                  # CPF
    re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b"),                            # CNPJ
    re.compile(r"\+?\(?\b\d{2}\)?[\s.-]?9?\d{4}[\s.-]\d{4}\b"),                    # telefone
    re.compile(r"\+\d{2}[\d\s().-]{8,}\d"),                                         # telefone internacional
    re.compile(r"\b(?:sk|pk|rk|ghp|gho|github_pat|xox[abpr]|AKIA|AIza|glpat)[-_A-Za-z0-9]{10,}"),  # chaves
    re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}\b"),  # token longo
    re.compile(r"(?i)\b(?:senha|password|token|api[_ -]?key)\s*[:=]\s*\S+"),       # senha: xxx
    re.compile(r"(?i)\b(?:rua|r\.|avenida|av\.|travessa|alameda|rodovia|estrada)\s+[^\n,;]{2,40},?\s*(?:n[º°o.]?\s*)?\d{1,5}\b"),  # endereço
    re.compile(r"\b\d{5}-\d{3}\b"),                                                 # CEP
]


def limpar(texto: str) -> str:
    """Tira do texto o que a memória nunca guarda (email, telefone, documento, chave, endereço)."""
    for padrao in _PROIBIDOS:
        texto = padrao.sub("[removido]", texto)
    return texto


# ---------------- projetos ----------------
def _slug(nome: str) -> str:
    from memoria.memoria import _slug as slug
    return slug(nome)


def projetos_conhecidos(raiz: Path) -> dict:
    """{slug: nome curto} a partir de projetos/<slug>.md (título até a primeira vírgula)."""
    nomes = {}
    pasta = raiz / "projetos"
    for p in sorted(pasta.glob("*.md")) if pasta.exists() else []:
        try:
            primeira = next((l.strip("# ").strip() for l in p.read_text(encoding="utf-8").splitlines()
                             if l.strip()), "")
        except OSError:
            primeira = ""
        nomes[p.stem] = (primeira.split(",")[0].strip() or p.stem.replace("-", " ").title())
    for p in sorted(pasta.glob("*/historico.md")) if pasta.exists() else []:
        nomes.setdefault(p.parent.name, p.parent.name.replace("-", " ").title())
    return nomes


def projeto_de(caminho: str | Path | None, conhecidos: dict, casa: Path | None = None) -> str | None:
    """Pasta de trabalho -> slug do projeto (ou None se não é projeto: rascunho, config...).
    ~/Atlas/.claude/worktrees/x -> 'atlas'; ~/Documentos/orion -> 'orion'."""
    if not caminho:
        return None
    casa = Path(casa or Path.home())
    p = Path(str(caminho))
    try:
        partes = p.relative_to(casa).parts
    except ValueError:
        return None
    if not partes or any(x in (".config", "scratch-workspaces", ".cache", ".local") for x in partes):
        return None
    partes = [x for x in partes if x.lower() not in PASTAS_GENERICAS]
    if not partes or partes[0].startswith("."):
        return None
    slug = _slug(partes[0])
    if slug in conhecidos:
        return slug
    plano = slug.replace("-", "")
    for c in conhecidos:
        cp = c.replace("-", "")
        if cp == plano or (len(plano) >= 4 and (cp.startswith(plano) or plano.startswith(cp))):
            return c
    return slug


# ---------------- coleta ----------------
def _limites(dia: dt.date) -> tuple[float, float]:
    inicio = dt.datetime.combine(dia, dt.time.min).astimezone()
    return inicio.timestamp(), (inicio + dt.timedelta(days=1)).timestamp()


def ler_sessoes(pasta: Path = PASTA_SESSOES, desde: float = 0.0) -> list:
    """Sessões do app Claude (só leitura): [{titulo, cwd, ultima, criada}] em segundos.
    Arquivo modificado antes de 'desde' nem é aberto (economiza o PC fraco)."""
    sessoes = []
    if not pasta.exists():
        return sessoes
    for arq in pasta.glob("*/*/local_*.json"):
        try:
            if arq.stat().st_mtime < desde:
                continue
            d = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        titulo = str(d.get("title") or "").strip()
        ultima = d.get("lastActivityAt")
        if not titulo or not isinstance(ultima, (int, float)):
            continue
        criada = d.get("createdAt")
        sessoes.append({"titulo": titulo, "cwd": d.get("cwd") or d.get("originCwd") or "",
                        "ultima": ultima / 1000.0,
                        "criada": criada / 1000.0 if isinstance(criada, (int, float)) else None})
    return sessoes


def sessoes_do_dia(sessoes: list, dia: dt.date) -> list:
    """Sessões com atividade no dia (última atividade ou criação naquele dia)."""
    ini, fim = _limites(dia)
    out, vistos = [], set()
    for s in sorted(sessoes, key=lambda s: s["ultima"]):
        if any(t is not None and ini <= t < fim for t in (s["ultima"], s["criada"])):
            chave = (s["titulo"], s["cwd"])
            if chave not in vistos:
                vistos.add(chave)
                out.append(s)
    return out


def commits_do_dia(repo: Path, dia: dt.date, rodar=None) -> list:
    """Assuntos dos commits do dia (todas as branches, sem merges), do mais antigo ao mais novo."""
    if not (Path(repo) / ".git").exists():
        return []
    ini = f"{dia.isoformat()} 00:00:00"
    fim = f"{(dia + dt.timedelta(days=1)).isoformat()} 00:00:00"
    rodar = rodar or subprocess.run
    try:
        r = rodar(plat_sistema.prioridade_baixa(
                      ["git", "-C", str(repo), "log", "--all", "--no-merges",
                       f"--since={ini}", f"--until={fim}", "--reverse", "--format=%H%x09%s"], 19),
                  capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if getattr(r, "returncode", 1) != 0:
        return []
    vistos, out = set(), []
    for linha in (r.stdout or "").splitlines():
        h, _, assunto = linha.partition("\t")
        assunto = assunto.strip()
        if h and assunto and h not in vistos and assunto not in out:
            vistos.add(h)
            out.append(assunto)
    return out


_JOGO_APP = re.compile(r"minecraft|roblox|steam|xadrez|chess|jogo", re.I)


def atividades_do_dia(banco: Path, dia: dt.date) -> dict:
    """O que ele fez com o Atlas no dia, pela auditoria: {'jogos': [...], 'estudo': [...], 'tv': [...]}."""
    out = {"jogos": [], "estudo": [], "tv": []}
    if not Path(banco).exists():
        return out
    try:
        con = sqlite3.connect(banco, timeout=5)
        try:
            linhas = con.execute("SELECT ferramenta, argumentos, ok FROM auditoria WHERE quando LIKE ?"
                                 " ORDER BY id", (dia.isoformat() + "%",)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return out
    partidas, cards, acertos, assuntos, titulos, apps_tv, jogos = 0, 0, 0, [], [], [], []
    estudou = conversou_tv = False
    for nome, args, ok in linhas:
        try:
            a = json.loads(args or "{}")
        except ValueError:
            a = {}
        if not isinstance(a, dict):
            a = {}
        if nome == "abrir_xadrez" and ok and not a.get("continuar"):
            partidas += 1
        elif nome in ("vamos_estudar", "criar_flashcards", "revisar_flashcards", "marcar_card"):
            estudou = True
            assunto = str(a.get("assunto") or "").strip()
            if assunto and assunto.lower() not in (x.lower() for x in assuntos):
                assuntos.append(assunto)
            if nome == "marcar_card" and ok:
                cards += 1
                acertos += 1 if a.get("acertou") else 0
        elif nome.endswith("_tv") or nome in ("assistir", "o_que_ta_passando"):
            conversou_tv = True
            t = str(a.get("titulo") or a.get("texto") or "").strip()
            if t and t not in titulos:
                titulos.append(t)
            app = str(a.get("app") or a.get("onde") or (a.get("nome") if nome == "abrir_app_tv" else "") or "").strip()
            if app and app.lower() not in (x.lower() for x in apps_tv):
                apps_tv.append(app[:1].upper() + app[1:])
        elif nome == "abrir_app" and ok and _JOGO_APP.search(str(a.get("nome", ""))):
            jogos.append(str(a.get("nome")))
    if partidas:
        out["jogos"].append(f"xadrez com o Atlas ({partidas} partida{'s' if partidas > 1 else ''})")
    for j in dict.fromkeys(jogos):
        out["jogos"].append(j)
    if estudou:
        txt = "flashcards" + (f" de {', '.join(assuntos)}" if assuntos else "")
        if cards:
            txt += f" ({cards} cards, {acertos} certos)"
        out["estudo"].append(txt)
    if conversou_tv:
        txt = ", ".join(titulos) if titulos else "TV"
        out["tv"].append(txt + (f" ({', '.join(apps_tv)})" if apps_tv else ""))
    return out


# ---------------- montagem ----------------
def juntar_dia(dia: dt.date, dados: Path, raiz: Path, sessoes: list | None = None,
               repos: list | None = None, rodar=None, casa: Path | None = None) -> dict:
    """Tudo o que se sabe do dia: conversas, projetos (commits + sessões) e atividades."""
    conhecidos = projetos_conhecidos(raiz)
    arq = Path(dados) / "conversas" / f"{dia.isoformat()}.txt"
    conversas = arq.read_text(encoding="utf-8")[-20000:] if arq.exists() else ""
    if sessoes is None:
        sessoes = ler_sessoes(desde=_limites(dia)[0])
    do_dia = sessoes_do_dia(sessoes, dia)

    projetos: dict = {}           # slug -> {"nome", "commits": [], "sessoes": []}

    def proj(slug):
        return projetos.setdefault(slug, {"nome": conhecidos.get(slug, slug.replace("-", " ").title()),
                                          "commits": [], "sessoes": []})
    outras = []
    repos_por_projeto: dict = {}
    for r in (REPOS_FIXOS if repos is None else repos):
        s = projeto_de(r, conhecidos, casa)
        if s:
            repos_por_projeto.setdefault(s, Path(r))
    for s in do_dia:
        slug = projeto_de(s["cwd"], conhecidos, casa)
        if slug:
            proj(slug)["sessoes"].append(s["titulo"])
            if slug not in repos_por_projeto and s["cwd"]:
                repos_por_projeto[slug] = Path(s["cwd"])
        else:
            outras.append(s["titulo"])
    for slug, repo in repos_por_projeto.items():
        commits = commits_do_dia(repo, dia, rodar)
        if commits:
            proj(slug)["commits"].extend(commits)
    banco = Path(dados) / "atlas.db"
    return {"dia": dia, "conversas": conversas, "projetos": projetos,
            "outras_sessoes": list(dict.fromkeys(outras)), "atividades": atividades_do_dia(banco, dia)}


def tem_algo(info: dict) -> bool:
    a = info["atividades"]
    return bool(info["conversas"].strip() or info["projetos"] or info["outras_sessoes"]
                or any(a.values()))


def _lista(itens: list, n: int) -> str:
    mostrar = itens[:n]
    txt = "; ".join(mostrar)
    return txt + (f"; e mais {len(itens) - n}" if len(itens) > n else "")


def linha_projeto(p: dict) -> str:
    partes = []
    if p["commits"]:
        n = len(p["commits"])
        partes.append(f"{n} commit{'s' if n > 1 else ''}: {_lista(p['commits'], MAX_COMMITS_LINHA)}")
    if p["sessoes"]:
        partes.append("sessões no Claude: " + "; ".join(f"\"{t}\"" for t in p["sessoes"][:6]))
    return ". ".join(partes)


def secoes(info: dict) -> str:
    """As listas que o código escreve abaixo do parágrafo do Haiku."""
    linhas = []
    if info["projetos"] or info["outras_sessoes"]:
        linhas += ["", "## Projetos"]
        for slug, p in sorted(info["projetos"].items(), key=lambda kv: kv[1]["nome"].lower()):
            linhas.append(f"- {p['nome']}: {linha_projeto(p)}.")
        if info["outras_sessoes"]:
            linhas.append("- Outras conversas no Claude: " + "; ".join(f"\"{t}\"" for t in info["outras_sessoes"][:8]) + ".")
    a = info["atividades"]
    if any(a.values()):
        linhas += ["", "## Com o Atlas"]
        for chave, nome in (("jogos", "Jogos"), ("estudo", "Estudo"), ("tv", "TV")):
            if a[chave]:
                linhas.append(f"- {nome}: {'; '.join(a[chave])}.")
    return "\n".join(linhas)


def pedido_haiku(info: dict) -> str:
    partes = ["Resuma em 3 a 6 frases curtas, na terceira pessoa, o dia do usuário: no que trabalhou "
              "(projetos e o que construiu), o que fez com o Atlas (jogos, estudo, TV), o que resolveu, "
              f"o que decidiu e o que ficou pendente. Comece com 'Hoje {_quem()}'. Não cite telefones, "
              "emails, endereços, senhas, chaves nem números de documentos."]
    lista = secoes(info).strip()
    if lista:
        partes.append("O QUE O PC REGISTROU:\n" + lista)
    if info["conversas"].strip():
        partes.append("CONVERSAS COM O ATLAS:\n" + info["conversas"])
    return "\n\n".join(partes)


def _quem() -> str:
    """O nome do perfil, ou "o usuário" sem perfil."""
    try:
        from config import ajustes
        return ajustes.nome_usuario() or "o usuário"
    except Exception:            # noqa: BLE001
        return "o usuário"


def resumo_simples(info: dict) -> str:
    """Sem conversa nem Haiku: uma frase montada pelo código."""
    nomes = [p["nome"] for p in info["projetos"].values()]
    if nomes:
        return f"Hoje {_quem()} trabalhou em " + (", ".join(nomes[:-1]) + " e " + nomes[-1] if len(nomes) > 1
                                              else nomes[0]) + "."
    return f"Hoje {_quem()} usou o PC e o Atlas."


def montar_texto(info: dict, cliente=None, modelo: str | None = None) -> str:
    """Markdown do diário do dia. Chama o Haiku (erro sobe: quem chama tenta de novo depois)."""
    if cliente is None:
        import anthropic
        cliente = anthropic.Anthropic(timeout=60, max_retries=2)
    if modelo is None:
        from config import ajustes
        modelo = ajustes.MODELO_CONVERSA
    r = cliente.messages.create(
        model=modelo, max_tokens=800, thinking={"type": "disabled"},
        messages=[{"role": "user", "content": pedido_haiku(info)}])
    if getattr(r, "usage", None) is not None:
        from gastos import contador
        contador.registrar_anthropic(r, modelo, "diário")
    paragrafo = "".join(b.text for b in r.content if b.type == "text").strip() or resumo_simples(info)
    return limpar(f"# {info['dia'].isoformat()}\n\n{paragrafo}\n{secoes(info)}\n")


def escrever_historicos(info: dict, raiz: Path) -> list:
    """Uma linha datada em projetos/<slug>/historico.md por projeto com trabalho no dia (sem repetir)."""
    feitos = []
    dia = info["dia"].isoformat()
    for slug, p in info["projetos"].items():
        if not (p["commits"] or p["sessoes"]):
            continue
        arq = raiz / "projetos" / slug / "historico.md"
        arq.parent.mkdir(parents=True, exist_ok=True)
        texto = arq.read_text(encoding="utf-8") if arq.exists() else f"# Histórico de {p['nome']}\n\n"
        if any(l.startswith(f"- {dia}:") for l in texto.splitlines()):
            continue
        linhas = texto.rstrip("\n").split("\n")
        linhas.append(limpar(f"- {dia}: {linha_projeto(p)}."))
        # mantém em ordem de data (o hourly pode preencher um dia antigo depois de um novo)
        cab = [l for l in linhas if not l.startswith("- ")]
        datadas = sorted((l for l in linhas if l.startswith("- ")), key=lambda l: l[2:12])
        arq.write_text("\n".join(cab + datadas) + "\n", encoding="utf-8")
        feitos.append(slug)
    return feitos


# ---------------- quais dias ----------------
def dias_candidatos(dados: Path, hoje: dt.date, janela: int = JANELA_DIAS) -> list:
    """Dias antes de hoje que podem precisar de diário: os que têm conversa + os últimos 'janela'."""
    dias = {hoje - dt.timedelta(days=i) for i in range(1, janela + 1)}
    pasta = Path(dados) / "conversas"
    for arq in pasta.glob("*.txt") if pasta.exists() else []:
        try:
            d = dt.date.fromisoformat(arq.stem)
        except ValueError:
            continue
        if d < hoje:
            dias.add(d)
    return sorted(dias)


def destino(raiz: Path, dia: dt.date) -> Path:
    return raiz / "diario" / dia.strftime("%Y/%m/%d.md")


def escrever_pendentes(dados: Path, raiz: Path, cliente=None, hoje: dt.date | None = None,
                       sessoes: list | None = None, repos: list | None = None, rodar=None,
                       modelo: str | None = None, casa: Path | None = None) -> list:
    """Escreve o diário de cada dia que falta. Devolve os dias escritos. Não roda duas vezes junto."""
    if not _TRAVA.acquire(blocking=False):
        return []
    try:
        hoje = hoje or dt.date.today()
        faltam = [d for d in dias_candidatos(dados, hoje)
                  if not destino(raiz, d).exists() and d not in _dias_vazios]
        if not faltam:
            return []
        if sessoes is None:
            sessoes = ler_sessoes(desde=_limites(faltam[0])[0])
        escritos = []
        for dia in faltam:
            try:
                info = juntar_dia(dia, dados, raiz, sessoes=sessoes, repos=repos, rodar=rodar, casa=casa)
                if not tem_algo(info):
                    _dias_vazios.add(dia)
                    continue
                texto = montar_texto(info, cliente, modelo)
                arq = destino(raiz, dia)
                arq.parent.mkdir(parents=True, exist_ok=True)
                arq.write_text(texto, encoding="utf-8")
                escrever_historicos(info, raiz)
                escritos.append(dia)
                log.info("Diário de %s escrito (%d projeto(s)).", dia, len(info["projetos"]))
            except Exception:
                log.exception("Erro no diário de %s; tento de novo na próxima conferência", dia)
        return escritos
    finally:
        _TRAVA.release()
