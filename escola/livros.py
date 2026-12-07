"""Livros da escola: o sumário (capítulos e páginas) e o conteúdo provável de provas e trabalhos.

O sumário fica em <DADOS>/escola/livros.json e na memória escola/livros/<matéria>.md (um
capítulo por linha, com as páginas). Quem grava é guardar_livros(), com os livros no formato
{"livros": [{"titulo", "materias": [...], "colecao", "capitulos": [[página, nome], ...]}]}
(um leitor de plataforma de livros pode ser feito como plugin). Sem sumário guardado, as
ferramentas dizem que ainda não têm os livros.
"""
import logging
import re

from escola import portal
from tempo import horas

log = logging.getLogger("atlas.escola")

ULTIMO_CAPITULO = 30          # o último capítulo do livro não tem fim conhecido: ~30 páginas


# ---------------- sumário ----------------
def _sem(t: str) -> str:
    return horas.sem_acento(str(t or "")).lower().strip()


_PARTE = re.compile(r"parte\s*(\d+)", re.I)


def parse_livros(cru: dict) -> dict:
    """{"materias": {"História": [{"titulo","parte","ia","capitulos":[{nome,unidade,capitulo,de,ate}]}]}}"""
    materias = {}
    for l in cru.get("livros") or []:
        if "pack" in _sem(l.get("colecao")) or "projeto" in _sem(l.get("titulo"))[:12]:
            continue
        materia = (l.get("materias") or [""])[0] or l.get("titulo", "")
        m = _PARTE.search(l.get("titulo") or "")
        caps = sorted([(int(p or 0), n) for p, n in l.get("capitulos") or [] if int(p or 0) > 0])
        lista = []
        for i, (pag, nome) in enumerate(caps):
            prox = caps[i + 1][0] if i + 1 < len(caps) else None
            limpo = re.sub(rf"^{re.escape(materia)}\s*-\s*", "", nome).strip()
            un = re.search(r"Unidade\s*(\d+)", limpo)
            cap = re.search(r"Cap[ií]tulo\s*(\d+)", limpo)
            lista.append({"nome": limpo, "unidade": int(un.group(1)) if un else None,
                          "capitulo": int(cap.group(1)) if cap else None,
                          "de": pag, "ate": (prox - 1) if prox and prox > pag else None})
        # a abertura da unidade (1 ou 2 páginas) termina onde o 1º capítulo começa: ok assim
        materias.setdefault(materia, []).append({"titulo": l.get("titulo"), "id": l.get("id"),
                                                 "parte": int(m.group(1)) if m else 1,
                                                 "ia": bool(l.get("ia")), "capitulos": lista})
    for livros in materias.values():
        livros.sort(key=lambda x: x["parte"])
    return {"materias": materias}


def livros(agora=None) -> dict | None:
    """O sumário guardado (<DADOS>/escola/livros.json); None se ainda não tem."""
    return portal.carregar("livros")


def guardar_livros(cru: dict, serie: str = "", agora=None) -> dict:
    """Grava o sumário (no formato de entrada de parse_livros) no cache e na memória."""
    dados = parse_livros(cru)
    dados["serie"] = serie
    dados = portal.salvar("livros", dados, agora)
    try:
        guardar_na_memoria(dados)
    except Exception:            # noqa: BLE001
        log.exception("escola: erro gravando os livros na memória")
    return dados


def achar_materia(dados: dict | None, materia: str) -> str | None:
    """'ciências naturais' → 'Ciências'; 'português' → 'Língua Portuguesa'."""
    if not dados:
        return None
    alvo = _sem(materia)
    apelidos = {"portugues": "lingua portuguesa", "mat": "matematica", "ciencias naturais": "ciencias",
                "historia": "historia", "geo": "geografia"}
    alvo = apelidos.get(alvo, alvo)
    for nome in dados.get("materias") or {}:
        n = _sem(nome)
        if n == alvo or n in alvo or alvo in n:
            return nome
    return None


def _faixa(c: dict) -> str:
    return f"págs. {c['de']}–{c['ate']}" if c.get("ate") else f"pág. {c['de']} em diante"


def guardar_na_memoria(dados: dict) -> int:
    from escola import memoria_escola
    from memoria import memoria
    ops = []
    for materia, lista in (dados.get("materias") or {}).items():
        arquivo = f"escola/livros/{materia}"
        fatos = []
        for l in lista:
            fatos.append((f"Livro parte {l['parte']}:",
                          f"Livro parte {l['parte']}: {l['titulo']}"))
            for c in l["capitulos"]:
                fatos.append((f"Parte {l['parte']} · {c['nome']}",
                              f"Parte {l['parte']} · {c['nome']} · {_faixa(c)}"))
        serie = f" ({dados['serie']})" if dados.get("serie") else ""
        memoria_escola.TITULOS[arquivo] = f"Livro de {materia}{serie}: sumário com páginas"
        ops += memoria_escola.operacoes(arquivo, fatos)
    return memoria.aplicar(ops) if ops else 0


# ---------------- páginas → capítulos ----------------
_PAGINAS = re.compile(r"p[áa]g(?:ina)?s?\.?\s*(\d{1,3})(?:\s*(?:a|-|–|até|ate|e)\s*(\d{1,3}))?", re.I)


_FAIXA = re.compile(r"(\d{1,3})\s*(?:a|-|–|até|ate)\s*(\d{1,3})|(\d{1,3})")


def faixa_de_paginas(texto: str):
    """'parte 2, 70 a 90' → (70, 90); '12' → (12, 12). Ignora o número da parte."""
    t = _PARTE.sub(" ", texto or "")
    m = _FAIXA.search(t)
    if not m:
        return None
    if m.group(3):
        return (int(m.group(3)), int(m.group(3)))
    a, b = int(m.group(1)), int(m.group(2))
    return (min(a, b), max(a, b))


def paginas_no_texto(texto: str):
    """'págs 40–58' → (40, 58); 'página 12' → (12, 12); nada → None."""
    m = _PAGINAS.search(texto or "")
    if not m:
        return None
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    return (min(a, b), max(a, b))


def capitulos_nas_paginas(dados: dict, materia: str, de: int, ate: int, parte: int | None = None) -> list:
    """[(parte, capítulo)] que cruzam as páginas (as duas partes, se não disser qual)."""
    nome = achar_materia(dados, materia)
    out = []
    for l in (dados.get("materias") or {}).get(nome, []) if nome else []:
        if parte and l["parte"] != parte:
            continue
        for c in l["capitulos"]:
            fim = c["ate"] if c.get("ate") else c["de"] + ULTIMO_CAPITULO
            if c["de"] <= ate and fim >= de:
                out.append((l["parte"], c))
    return out


def _palavras(texto: str) -> set:
    return {w for w in re.findall(r"[a-z]{5,}", _sem(texto))
            if w not in {"sobre", "capitulo", "unidade", "parte", "avaliacao", "prova", "trabalho",
                         "conteudo", "conteudos", "revisao", "alunos", "habilidades", "parcial",
                         "trimestral", "recuperacao", "atividade", "folha", "trazer", "livro"}}


def capitulos_por_assunto(dados: dict, materia: str, texto: str, maximo: int = 3) -> list:
    """Capítulos cujo nome tem palavras do texto (o detalhe da prova, o conteúdo das aulas)."""
    nome = achar_materia(dados, materia)
    if not nome:
        return []
    alvo = _palavras(texto)
    notas = []
    for l in dados["materias"][nome]:
        for c in l["capitulos"]:
            comum = alvo & _palavras(c["nome"])
            if comum:
                notas.append((len(comum), l["parte"], c))
    notas.sort(key=lambda x: (-x[0], x[1], x[2]["de"]))
    return [(p, c) for _, p, c in notas[:maximo]]


def descrever(caps: list) -> str:
    return "; ".join(f"Parte {p}, {c['nome']} ({_faixa(c)})" for p, c in caps)


def sumario(dados: dict, materia: str) -> str:
    nome = achar_materia(dados, materia)
    if not nome:
        return ""
    linhas = []
    for l in dados["materias"][nome]:
        caps = [c for c in l["capitulos"] if c.get("capitulo")] or l["capitulos"]
        linhas.append(f"Parte {l['parte']}: " + "; ".join(f"{c['nome'].split(' - ', 1)[-1] if c.get('capitulo') else c['nome']} ({_faixa(c)})" for c in caps))
    return f"Livro de {nome}: " + " | ".join(linhas)


# ---------------- palpite do conteúdo de uma prova/trabalho ----------------
def palpite(item: dict, dados_livros: dict | None, aulas: list | None = None) -> dict:
    """item: um compromisso da agenda. aulas: [{"data","materia","previsto","realizado"}] recentes.
    Devolve {"fonte", "texto", "capitulos"} — sempre um PALPITE para o usuário confirmar."""
    materia = item.get("materia") or ""
    base = f"{item.get('titulo', '')} {item.get('detalhe', '')}"
    caps, fonte = [], ""
    pags = paginas_no_texto(base)
    if pags and dados_livros:
        parte = None
        m = _PARTE.search(base)
        if m:
            parte = int(m.group(1))
        caps = capitulos_nas_paginas(dados_livros, materia, pags[0], pags[1], parte)
        fonte = f"páginas {pags[0]}–{pags[1]} citadas no portal"
    if not caps and dados_livros:
        caps = capitulos_por_assunto(dados_livros, materia, base)
        fonte = "o que o professor escreveu no portal" if caps else ""
    conteudos = []
    for a in aulas or []:
        if portal.horas.sem_acento(a.get("materia", "")).lower() != portal.horas.sem_acento(materia).lower():
            continue
        txt = a.get("realizado") or a.get("previsto") or ""
        if txt and not re.search(r"^(-\s*)?(revis|prova|avalia|recupera)", _sem(txt)):
            conteudos.append(txt)
    if not caps and dados_livros and conteudos:
        caps = capitulos_por_assunto(dados_livros, materia, " ".join(conteudos[-6:]))
        fonte = "o conteúdo das últimas aulas" if caps else ""
    partes = []
    if item.get("detalhe"):
        partes.append(f"O portal diz: {portal.limpar(item['detalhe'], 200)}")
    if conteudos:
        partes.append("Últimas aulas: " + " / ".join(portal.limpar(c, 120) for c in conteudos[-3:]))
    if caps:
        partes.append(f"No livro ({fonte}): {descrever(caps)}")
    return {"fonte": fonte, "capitulos": [{"parte": p, **c} for p, c in caps],
            "texto": ". ".join(partes) if partes else ""}
