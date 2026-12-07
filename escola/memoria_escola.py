"""Grava o que foi lido do portal na memória do Atlas (memoria.aplicar), sem duplicar.

  escola/professores.md          "Professor(a) de <matéria>: <nome>" (nada de email/telefone)
  escola/materias-e-periodos.md  turma, períodos do dia, horário de cada dia da semana, matérias,
                                 eletivas e trimestres; marcado com a série e o ano letivo
  escola/notas.md                uma linha por matéria (trimestres, média anual, situação)
  escola/trabalhos.md            uma linha por prova/trabalho/apresentação, com data

Cada fato tem uma "chave" (o começo da linha). Se a linha igual já existe, nada muda; se
existe a chave com outro texto, substitui; senão, adiciona.
"""
import datetime as dt
import logging
import re

from escola import portal

log = logging.getLogger("atlas.escola")

TITULOS = {
    "escola/professores": "Professores do usuário na escola",
    "escola/materias-e-periodos": "Matérias, períodos e horário da escola",
    "escola/notas": "Notas da escola (resumo por matéria e trimestre)",
    "escola/trabalhos": "Trabalhos, provas e apresentações da escola",
}
NOME_CAT = {"prova": "prova", "trabalho": "trabalho", "apresentacao": "apresentação",
            "atividade": "atividade"}
_DATA = re.compile(r"\(\d{4}-\d{2}-\d{2}\)$")


def _memoria():
    from memoria import memoria
    return memoria


def _linhas(arquivo: str) -> list:
    texto = _memoria().ler(arquivo + ".md")
    return [_DATA.sub("", l[2:]).strip() for l in texto.splitlines() if l.startswith("- ")]


def operacoes(arquivo: str, fatos: list, existentes: list | None = None) -> list:
    """fatos: [(chave, fato)] → operações para memoria.aplicar (só o que mudou)."""
    existentes = _linhas(arquivo) if existentes is None else existentes
    baixo = [l.lower() for l in existentes]
    ops = []
    for chave, fato in fatos:
        fato = " ".join(str(fato).split())
        if fato.lower() in baixo:
            continue
        op = {"arquivo": arquivo, "titulo": TITULOS.get(arquivo)}
        if any(l.startswith(chave.lower()) for l in baixo):
            op.update({"acao": "substituir", "antigo": chave, "novo": fato})
        else:
            op.update({"acao": "adicionar", "fato": fato})
        ops.append(op)
    return ops


# ---------------- fatos de cada arquivo ----------------
def fatos_professores(notas: dict) -> list:
    out = []
    for m in notas.get("materias") or []:
        if m.get("professor"):
            out.append((f"Professor(a) de {m['materia']}:",
                        f"Professor(a) de {m['materia']}: {m['professor']}"))
    return out


def _intervalos(pers: list) -> list:
    partes = []
    for i, (n, ini, fim) in enumerate(pers):
        if i and pers[i - 1][2] < ini:
            partes.append(f"intervalo {pers[i - 1][2]}–{ini}")
        partes.append(f"{n}º {ini}–{fim}")
    return partes


def _juntar_seguidas(aulas: list) -> list:
    """[[ini, fim, matéria]] com a mesma matéria colada vira um bloco só."""
    out = []
    for ini, fim, mat in aulas:
        if out and out[-1][2] == mat and out[-1][1] == ini:
            out[-1][1] = fim
        else:
            out.append([ini, fim, mat])
    return out


def fatos_periodos(dados: dict) -> list:
    turma = dados.get("turma") or {}
    ano = turma.get("ano") or ""
    serie = turma.get("ciclo") or ""
    marca = f"{serie} de {ano}".strip()
    out = []
    if turma:
        out.append(("Turma e ano letivo:",
                    f"Turma e ano letivo: {serie} {turma.get('turma', '')}, {turma.get('curso', '')}, "
                    f"turno da {str(turma.get('turno', '')).lower()}, {ano} "
                    f"({turma.get('inicio', '')} a {turma.get('fim', '')}). Tudo deste arquivo é do "
                    f"{marca}; no ano seguinte matérias, horários e professores mudam."))
    pers = portal.periodos(dados.get("cronograma") or {})
    if pers:
        out.append(("Períodos do dia (", f"Períodos do dia ({marca}): " + ", ".join(_intervalos(pers)) + "."))
    regulares = {m["materia"] for m in (dados.get("notas") or {}).get("materias") or []}
    eletivas = []
    for e in dados.get("enturmacoes") or []:
        nome = e.get("disciplina") or e.get("ciclo")
        if not e.get("regular") and e.get("ativa") and nome and nome not in regulares \
                and nome not in [x[0] for x in eletivas]:
            eletivas.append((nome, str(e.get("turno") or "").lower()))
    so_eletivas = {n for n, _ in eletivas}
    grade = portal.grade_semanal((dados.get("agenda") or {}).get("aulas") or [])
    for wd, aulas in grade.items():
        dia = portal.DIAS_SEMANA[int(wd)]
        blocos = "; ".join(f"{i}–{f} {m}" + (" (eletiva)" if m in so_eletivas else "")
                           for i, f, m in _juntar_seguidas([list(a) for a in aulas]))
        out.append((f"Horário de {dia} ", f"Horário de {dia} ({marca}): {blocos}."))
    materias = [m["materia"] for m in (dados.get("notas") or {}).get("materias") or []]
    if materias:
        out.append(("Matérias do ano (", f"Matérias do ano ({marca}): " + ", ".join(materias) + "."))
    if eletivas:
        out.append(("Atividades eletivas (", f"Atividades eletivas ({ano}): "
                    + ", ".join(f"{n} ({t})" for n, t in eletivas) + "."))
    tris = (dados.get("notas") or {}).get("trimestres") or []
    if tris:
        def br(d):
            try:
                return dt.date.fromisoformat(str(d)[:10]).strftime("%d/%m")
            except ValueError:
                return str(d)
        out.append(("Trimestres do ano (", f"Trimestres do ano ({ano}): " + ", ".join(
            f"{t['n']}º {br(t['inicio'])}–{br(t['fim'])}" for t in tris) + "."))
    return out


def fatos_notas(notas: dict) -> list:
    ano = notas.get("ano") or ""
    out = []
    if notas.get("materias"):
        out.append(("Boletim do ano:", f"Boletim do ano: {notas.get('ciclo', '')} {ano}, média para "
                    f"passar {notas.get('media_aprovacao') or '?'}, trimestre atual "
                    f"{notas.get('trimestre_atual') or '?'}º."))
    for m in notas.get("materias") or []:
        partes = [f"{n}º tri {v}" for n, v in sorted(m.get("trimestres", {}).items())]
        if m.get("media_anual"):
            partes.append(f"média anual {m['media_anual']}")
        if m.get("situacao"):
            partes.append(m["situacao"])
        if not partes:
            partes.append("sem nota lançada ainda")
        out.append((f"Notas de {m['materia']} ({ano}):",
                    f"Notas de {m['materia']} ({ano}): " + " · ".join(partes)))
    return out


def linha_trabalho(i: dict) -> tuple:
    try:
        dia = portal.DIAS_SEMANA[dt.date.fromisoformat(i["data"]).weekday()]
    except ValueError:
        dia = ""
    chave = f"{i['data']} · {i.get('materia') or 'escola'} · {i['titulo']}"
    fato = (f"{chave} · {NOME_CAT.get(i['categoria'], i['categoria'])} ({dia}, {i['inicio']})"
            + (f" — {portal.limpar(i['detalhe'], 220)}" if i.get("detalhe") else ""))
    return chave, fato


def fatos_trabalhos(agenda: dict) -> list:
    return [linha_trabalho(i) for i in (agenda or {}).get("itens") or [] if i.get("codigo") == "C"]


# ---------------- tudo junto ----------------
def atualizar(dados: dict) -> int:
    """dados = portal.ler_tudo(...). Devolve quantas operações foram aplicadas."""
    ops = []
    notas = dados.get("notas") or {}
    if notas:
        ops += operacoes("escola/professores", fatos_professores(notas))
        ops += operacoes("escola/notas", fatos_notas(notas))
    ops += operacoes("escola/materias-e-periodos", fatos_periodos(dados))
    ops += operacoes("escola/trabalhos", fatos_trabalhos(dados.get("agenda") or {}))
    if not ops:
        return 0
    n = _memoria().aplicar(ops)
    log.info("escola: %d fato(s) na memória", n)
    return n
