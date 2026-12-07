"""Memória do Atlas: uma árvore de arquivos Markdown com um índice, em ~/.atlas/memoria.

  _indice.md            uma linha por arquivo: o que tem lá
  perfil.md             sempre carregado: nome, idade, rotina, preferências
  pessoas/<nome>.md     um arquivo por amigo ou familiar
  projetos/<nome>.md    jogos, sites, escola, trabalho...
  rotina/<nome>.md      horários, hábitos
  decisoes/AAAA-MM.md   o que ele decidiu e quando
  diario/AAAA/MM/DD.md  resumo de cada dia (memoria/diario.py: Haiku + commits + sessões + atividades)
  projetos/<nome>/historico.md  uma linha por dia em que o projeto teve trabalho
  escola/<nome>.md      professores, períodos, notas, trabalhos (escola/memoria_escola.py)
  escola/livros/<matéria>.md  sumário de cada livro (escola/livros.py)

Lendo: o Haiku recebe perfil.md, o índice e o resumo de ontem em toda conversa.
Escrevendo: quando uma conversa termina, um processo em segundo plano manda a conversa
ao Haiku, que devolve só os fatos novos/corrigidos/esquecidos; o código grava (o modelo
nunca escolhe caminhos fora destas pastas). Ninguém espera por isso.
Busca rápida: índice SQLite FTS5 de todos os arquivos, sem IA.
"""
import datetime as dt
import json
import logging
import re
import sqlite3
import threading
from pathlib import Path

import anthropic

from config import ajustes

log = logging.getLogger("atlas.memoria")
PASTAS_OK = ("pessoas", "projetos", "rotina", "decisoes", "escola")
TRAVA = threading.Lock()


def raiz() -> Path:
    r = ajustes.DADOS / "memoria"
    for p in PASTAS_OK + ("diario",):
        (r / p).mkdir(parents=True, exist_ok=True)
    if not (r / "perfil.md").exists():
        (r / "perfil.md").write_text("# Perfil do usuário\n\n", encoding="utf-8")
    return r


def _slug(nome: str) -> str:
    nome = nome.lower().strip()
    nome = re.sub(r"[^a-z0-9áàâãéêíóôõúç _-]", "", nome)
    return re.sub(r"[\s_]+", "-", nome)[:40] or "geral"


def caminho_seguro(rel: str) -> Path | None:
    """Só aceita perfil.md ou <pasta permitida>/<nome>.md. Nada de '..' ou caminho absoluto."""
    rel = rel.strip().strip("/")
    if rel == "perfil.md":
        return raiz() / rel
    partes = rel.split("/")
    if len(partes) == 2 and partes[0] in PASTAS_OK:
        return raiz() / partes[0] / (_slug(partes[1].removesuffix(".md")) + ".md")
    if len(partes) == 3 and partes[:2] == ["escola", "livros"]:
        (raiz() / "escola" / "livros").mkdir(parents=True, exist_ok=True)
        return raiz() / "escola" / "livros" / (_slug(partes[2].removesuffix(".md")) + ".md")
    return None


# ---------------- leitura ----------------
_HISTORICO = re.compile(r"^projetos/[a-z0-9áàâãéêíóôõúç-]+/historico\.md$")


def ler(rel: str) -> str:
    rel = rel.strip().strip("/")
    p = caminho_seguro(rel) or (raiz() / rel if (rel.startswith("diario/") or _HISTORICO.match(rel))
                                and ".." not in rel else None)
    return p.read_text(encoding="utf-8") if p and p.exists() else ""


def indice() -> str:
    return (raiz() / "_indice.md").read_text(encoding="utf-8") if (raiz() / "_indice.md").exists() else ""


def contexto() -> str:
    """O que vai no prompt de toda conversa: perfil + índice + resumo de ontem e de hoje."""
    partes = ["## O que você sabe do usuário (memória de longo prazo)", ler("perfil.md").strip()]
    if indice().strip():
        partes += ["## Outros arquivos da memória (peça detalhes se precisar)", indice().strip()]
        partes += _detalhes_curtos()
    hoje = dt.date.today()
    for dia, nome in ((hoje - dt.timedelta(days=1), "Ontem"), (hoje, "Hoje mais cedo")):
        d = raiz() / "diario" / dia.strftime("%Y/%m/%d.md")
        if d.exists():
            partes += [f"## {nome}", d.read_text(encoding="utf-8").strip()[:1500]]
    return "\n\n".join(p for p in partes if p)


def _detalhes_curtos(limite=2500) -> list:
    """Enquanto não há ferramenta abrir_memoria, junta os arquivos pequenos ao contexto."""
    out, total = [], 0
    for p in sorted(raiz().glob("*/*.md")):
        if p.parent.name in ("diario", "escola"):     # escola: o Haiku abre com ler_memoria
            continue
        txt = p.read_text(encoding="utf-8").strip()
        if total + len(txt) > limite:
            break
        out.append(txt)
        total += len(txt)
    return out


# ---------------- escrita ----------------
def _atualizar_indice():
    linhas = ["# Índice da memória", ""]
    for p in sorted(raiz().glob("*/*.md")) + sorted(raiz().glob("escola/livros/*.md")):
        if p.parent.name == "diario":
            continue
        primeira = next((l.strip("# ").strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip()), "")
        linhas.append(f"- {p.relative_to(raiz())}: {primeira}")
    for p in sorted(raiz().glob("projetos/*/historico.md")):
        linhas.append(f"- projetos/{p.parent.name}/historico.md: o que foi feito em "
                      f"{p.parent.name} dia a dia")
    (raiz() / "_indice.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")


def aplicar(operacoes: list, contagem: dict | None = None) -> int:
    """Aplica operações vindas do Haiku: adicionar / remover / substituir um fato num arquivo.
    contagem (opcional) recebe {"adicionados": n}: quantos fatos novos entraram."""
    feitas = 0
    adicionados = 0
    hoje = dt.date.today().isoformat()
    with TRAVA:
        for op in operacoes:
            p = caminho_seguro(str(op.get("arquivo", "")))
            acao = op.get("acao")
            fato = str(op.get("fato") or op.get("novo") or op.get("antigo") or "").strip()
            if not p or not fato or acao not in ("adicionar", "remover", "substituir"):
                continue
            texto = p.read_text(encoding="utf-8") if p.exists() else f"# {op.get('titulo') or p.stem.replace('-', ' ').title()}\n\n"
            linhas = texto.rstrip("\n").split("\n")
            alvo = str(op.get("antigo") or fato).lower()
            achou = [i for i, l in enumerate(linhas) if l.startswith("- ") and _parecido(alvo, l)]
            if acao == "adicionar":
                if any(_parecido(fato.lower(), l) for l in linhas if l.startswith("- ")):
                    continue
                linhas.append(f"- {fato} ({hoje})")
                adicionados += 1
            elif acao == "remover" and achou:
                del linhas[achou[0]]
            elif acao == "substituir":
                novo = f"- {str(op.get('novo') or fato).strip()} ({hoje})"
                if achou:
                    linhas[achou[0]] = novo
                else:
                    linhas.append(novo)
            else:
                continue
            p.write_text("\n".join(linhas) + "\n", encoding="utf-8")
            feitas += 1
        if feitas:
            _atualizar_indice()
            indexar_busca()
    if contagem is not None:
        contagem["adicionados"] = adicionados
    return feitas


def _parecido(a: str, linha: str) -> bool:
    linha = re.sub(r"\(\d{4}-\d{2}-\d{2}\)$", "", linha[2:].strip()).strip().lower()
    a = a.strip().lower()
    return a == linha or (len(a) > 12 and (a in linha or linha in a))


# ---------------- arquivar conversas ----------------
PEDIDO_ARQUIVAR = """Você cuida da memória de longo prazo do Atlas, assistente de voz do usuário.
Abaixo estão a memória atual e uma conversa que acabou. Devolva SÓ um JSON:
{"operacoes": [ {"acao": "adicionar|remover|substituir", "arquivo": "...", "fato": "...", "antigo": "...", "novo": "...", "titulo": "..."} ]}

Arquivos possíveis: "perfil.md" (sobre o usuário: idade, escola, gostos, rotina, jeito de falar),
"pessoas/<nome>" (amigos, família), "projetos/<nome>", "rotina/<assunto>", "decisoes/<AAAA-MM>".
Regras:
- Guarde só fatos duradouros e úteis que o USUÁRIO disse ou confirmou. Nada de conversa fiada, nada que o Atlas disse sozinho.
- "fato": uma frase curta na terceira pessoa ("Gosta de jogar xadrez.").
- Se ele corrigir algo, use "substituir" com "antigo" (texto do fato antigo) e "novo".
- Se ele pedir para esquecer, use "remover" com "fato" igual ao fato guardado. Se for só uma parte
  de um fato, use "substituir" deixando o resto.
- "titulo" só ao criar arquivo novo (ex.: "Lucas, amigo da escola").
- Nada novo? {"operacoes": []}
Nunca guarde senhas, números de documentos ou de cartão."""


def _transcricao(mensagens) -> str:
    linhas = []
    for m in mensagens:
        conteudo = m["content"]
        if not isinstance(conteudo, str):
            conteudo = " ".join(getattr(b, "text", "") or (b.get("text", "") if isinstance(b, dict) else "")
                                for b in conteudo)
        if conteudo.strip():
            linhas.append(("Usuário: " if m["role"] == "user" else "Atlas: ") + conteudo.strip())
    return "\n".join(linhas)


def guardar_transcricao(mensagens):
    """Guarda a conversa do dia (texto) para o resumo da noite."""
    arq = ajustes.DADOS / "conversas" / (dt.date.today().isoformat() + ".txt")
    arq.parent.mkdir(parents=True, exist_ok=True)
    with open(arq, "a", encoding="utf-8") as f:
        f.write(f"\n[{dt.datetime.now():%H:%M}]\n{_transcricao(mensagens)}\n")


def arquivar(mensagens, cliente=None):
    """Roda em segundo plano depois de uma conversa."""
    if not mensagens:
        return
    try:
        guardar_transcricao(mensagens)
        cliente = cliente or anthropic.Anthropic(timeout=60, max_retries=2)
        memoria_atual = ler("perfil.md") + "\n\n" + "\n\n".join(_detalhes_curtos(6000))
        r = cliente.messages.create(
            model=ajustes.MODELO_CONVERSA, max_tokens=2000, thinking={"type": "disabled"},
            system=PEDIDO_ARQUIVAR,
            messages=[{"role": "user", "content":
                       f"MEMÓRIA ATUAL:\n{memoria_atual}\n\nCONVERSA:\n{_transcricao(mensagens)}"}])
        if getattr(r, "usage", None) is not None:
            from gastos import contador
            contador.registrar_anthropic(r, ajustes.MODELO_CONVERSA, "memória")
        texto = "".join(b.text for b in r.content if b.type == "text")
        m = re.search(r"\{.*\}", texto, re.S)
        ops = json.loads(m.group(0)).get("operacoes", []) if m else []
        contagem = {}
        n = aplicar(ops, contagem)
        if n:
            log.info("Memória: %d fato(s) guardado(s)/atualizado(s).", n)
        if contagem.get("adicionados"):
            from amizade import amizade         # cada fato novo sobre ele aproxima os dois
            amizade.avisar("fato_novo", contagem["adicionados"])
    except Exception:
        log.exception("Erro ao arquivar a memória")


def arquivar_em_segundo_plano(mensagens):
    threading.Thread(target=arquivar, args=(list(mensagens),), daemon=True, name="memoria").start()


# ---------------- resumo do dia ----------------
def resumir_dias_pendentes(cliente=None, hoje=None) -> list:
    """Escreve diario/AAAA/MM/DD.md de cada dia que falta (conversas, commits, sessões do Claude e
    o que ele fez com o Atlas) e o historico.md dos projetos. Roda ao ligar, às 00:05 e de hora em
    hora (nucleo/principal.py); se não falta nada, não faz quase nada."""
    from memoria import diario
    escritos = diario.escrever_pendentes(ajustes.DADOS, raiz(), cliente=cliente, hoje=hoje)
    if escritos:
        with TRAVA:
            _atualizar_indice()
        indexar_busca()
    return escritos


# ---------------- busca (FTS5, sem IA) ----------------
def _banco():
    con = sqlite3.connect(ajustes.DADOS / "atlas.db")
    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memoria_busca USING fts5(arquivo, texto)")
    return con


def indexar_busca():
    with _banco() as con:
        con.execute("DELETE FROM memoria_busca")
        for p in raiz().rglob("*.md"):
            con.execute("INSERT INTO memoria_busca VALUES (?, ?)",
                        (str(p.relative_to(raiz())), p.read_text(encoding="utf-8")))


def buscar(termos: str, limite=5) -> list:
    consulta = " OR ".join(re.findall(r"\w{3,}", termos.lower())) or termos
    with _banco() as con:
        try:
            return con.execute("SELECT arquivo, snippet(memoria_busca, 1, '', '', '…', 12) FROM memoria_busca "
                               "WHERE memoria_busca MATCH ? ORDER BY rank LIMIT ?", (consulta, limite)).fetchall()
        except sqlite3.OperationalError:
            return []
