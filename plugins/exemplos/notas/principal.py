# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Notas e ideias: bloco de notas por voz, só no PC (<dados>/notas.json).

Achar: pelas palavras (sem acento, plural vira singular, etiqueta conta em dobro) e/ou pela
data ("ontem", "semana passada" -> o Haiku manda AAAA-MM-DD). "Juntar ideias" devolve todas as
notas de um assunto para o Haiku resumir; se o usuário quiser, o resumo vira uma nota nova.
Diferente da memória do Atlas (o que o Atlas aprende sozinho): aqui é o que o usuário dita.
"""
from __future__ import annotations

import json
import threading
import unicodedata
import uuid
from datetime import date, datetime

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

_trava = threading.Lock()
_ultima_lista: list = []
VAZIAS = {"de", "da", "do", "das", "dos", "a", "o", "as", "os", "e", "em", "no", "na", "nos",
          "nas", "um", "uma", "que", "sobre", "para", "pra", "com", "minha", "minhas", "meu",
          "meus", "nota", "notas", "ideia", "ideias", "anotei", "coisa", "coisas"}


def agora() -> datetime:
    return datetime.now()


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def _raiz(p: str) -> str:
    """Plural simples para singular: 'videos' -> 'video', 'acoes' -> 'aca' ~ 'acao'."""
    for fim, troca in (("oes", "ao"), ("aes", "ao"), ("is", "l"), ("es", ""), ("s", "")):
        if len(p) > 4 and p.endswith(fim):
            return p[: -len(fim)] + troca
    return p


def _palavras(t: str) -> list:
    return [_raiz(p) for p in _normal(t).split() if p not in VAZIAS and len(p) > 1]


def _ler() -> list:
    try:
        d = json.loads((plugin.pasta / "notas.json").read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _gravar(notas: list):
    arq = plugin.pasta / "notas.json"
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(notas, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)
    if plugin.configuracao("arquivo_md", False):
        linhas = ["# Notas do Atlas", ""]
        for n in sorted(notas, key=lambda n: n["quando"], reverse=True):
            tag = f" #{n['etiqueta']}" if n.get("etiqueta") else ""
            linhas.append(f"- **{n['quando'][:16].replace('T', ' ')}**{tag} — "
                          + n["texto"].replace("\n", " "))
        (plugin.pasta / "notas.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")


def _data_falada(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    dif = (agora().date() - d.date()).days
    if dif == 0:
        return f"hoje às {d:%H:%M}"
    if dif == 1:
        return "ontem"
    if dif < 7:
        return f"há {dif} dias"
    return f"em {d:%d/%m/%Y}" if d.year != agora().year else f"em {d:%d/%m}"


def _pontos(n: dict, palavras: list) -> int:
    texto = set(_palavras(n["texto"]))
    etiqueta = set(_palavras(n.get("etiqueta", "")))
    return sum(2 if p in etiqueta else 1 for p in palavras if p in texto or p in etiqueta) + \
        sum(1 for p in palavras if p not in texto and any(t.startswith(p) for t in texto))


def _buscar(termos: str, desde: str = "", ate: str = "") -> list:
    notas = _ler()
    if desde:
        notas = [n for n in notas if n["quando"][:10] >= desde[:10]]
    if ate:
        notas = [n for n in notas if n["quando"][:10] <= ate[:10]]
    palavras = _palavras(termos)
    if palavras:
        com = [(p, n) for n in notas if (p := _pontos(n, palavras))]
        com.sort(key=lambda x: (x[0], x[1]["quando"]), reverse=True)
        return [n for _, n in com]
    return sorted(notas, key=lambda n: n["quando"], reverse=True)


def _datas_validas(*datas: str) -> bool:
    try:
        for d in datas:
            if d:
                date.fromisoformat(d[:10])
        return True
    except ValueError:
        return False


@plugin.ferramenta(
    descricao="Anota uma nota ou ideia que o usuário ditar ('anota aí...', 'tive uma ideia...', "
              "'guarda isso: ...'). Escreva o texto como ele falou, limpo. etiqueta = o assunto "
              "em uma ou duas palavras (escola, vídeo, jogo...), se der para saber. Para lembrar "
              "numa hora, use criar_lembrete; tarefa a fazer, adicionar_tarefa.",
    parametros={"texto": {"type": "string"}, "etiqueta": {"type": "string"}},
    obrigatorios=["texto"], nivel="avisa", tempo_maximo=5)
def anotar(texto: str, etiqueta: str = "") -> Resultado:
    texto = (texto or "").strip()
    if not texto:
        return Resultado(False, "Faltou o que anotar.")
    nota = {"id": uuid.uuid4().hex[:10], "texto": texto,
            "etiqueta": (etiqueta or "").strip().lower(),
            "quando": agora().isoformat(timespec="seconds")}
    with _trava:
        notas = _ler()
        notas.append(nota)
        _gravar(notas)
    plugin.mostrar("📝 " + texto[:60])
    return Resultado(True, "Anotado.", dados={"total": len(notas)}, verificado=True)


@plugin.ferramenta(
    descricao="Acha notas antigas pelas palavras e/ou pela data ('o que eu anotei sobre o "
              "trabalho?', 'as notas de ontem', 'minhas últimas notas'). desde/ate em "
              "AAAA-MM-DD (ontem = desde e ate o dia de ontem). Sem nada = as mais novas. Leia "
              "curto; se tiver muitas, diga quantas e as principais.",
    parametros={"termos": {"type": "string"},
                "desde": {"type": "string", "description": "AAAA-MM-DD"},
                "ate": {"type": "string", "description": "AAAA-MM-DD"}},
    tempo_maximo=5)
def buscar_notas(termos: str = "", desde: str = "", ate: str = "") -> Resultado:
    if not _datas_validas(desde, ate):
        return Resultado(False, "Data estranha: use AAAA-MM-DD.")
    achadas = _buscar(termos, desde, ate)
    _ultima_lista[:] = achadas[:10]
    if not achadas:
        if not _ler():
            return Resultado(True, "Você ainda não tem nenhuma nota.", verificado=True)
        return Resultado(True, "Não achei nenhuma nota assim.", verificado=True)
    linhas = [f"{i}) {_data_falada(n['quando'])}: {n['texto']}"
              for i, n in enumerate(achadas[:10], 1)]
    total = "1 nota" if len(achadas) == 1 else f"{len(achadas)} notas"
    resto = f"\n(e mais {len(achadas) - 10} mais antigas)" if len(achadas) > 10 else ""
    return Resultado(True, f"{total}:\n" + "\n".join(linhas) + resto,
                     dados={"quantas": len(achadas)}, verificado=True)


@plugin.ferramenta(
    descricao="Junta TODAS as notas de um assunto para você resumir as ideias do usuário em "
              "poucos pontos ('junta minhas ideias de vídeo', 'o que eu já pensei sobre o "
              "jogo?'). Depois do resumo, ofereça guardar como nota nova (anotar).",
    parametros={"assunto": {"type": "string"}}, obrigatorios=["assunto"], tempo_maximo=5)
def juntar_ideias(assunto: str) -> Resultado:
    achadas = _buscar(assunto)
    if not achadas:
        return Resultado(True, f"Não achei nenhuma nota sobre {assunto}.", verificado=True)
    corpo = "\n".join(f"- ({n['quando'][:10]}) {n['texto']}" for n in achadas[:40])
    return Resultado(True, f"{len(achadas)} notas sobre {assunto}. Resuma as ideias em poucos "
                           f"pontos, sem inventar nada:\n{corpo}",
                     dados={"quantas": len(achadas)}, verificado=True)


def _achar(qual: str, estrito: bool = False) -> tuple[dict | None, list]:
    """estrito (para apagar): se mais de uma nota combina, pergunta qual."""
    q = (qual or "").strip()
    if q.isdigit() and 1 <= int(q) <= len(_ultima_lista):
        alvo = _ultima_lista[int(q) - 1]["id"]
        return next((n for n in _ler() if n["id"] == alvo), None), []
    if _normal(q) in ("ultima", "a ultima", "ultima nota"):
        notas = sorted(_ler(), key=lambda n: n["quando"])
        return (notas[-1], []) if notas else (None, [])
    achadas = _buscar(q)
    if not achadas:
        return None, []
    palavras = _palavras(q)
    melhor = _pontos(achadas[0], palavras)
    empatadas = achadas if estrito else [n for n in achadas if _pontos(n, palavras) == melhor]
    return (achadas[0], []) if len(empatadas) == 1 else (None, empatadas)


def _duvida(opcoes: list) -> Resultado:
    return Resultado(False, "Qual delas? " + "; ".join(f"{_data_falada(n['quando'])}: "
                                                        f"{n['texto'][:50]}" for n in opcoes[:4]))


@plugin.ferramenta(
    descricao="Acrescenta um texto numa nota que já existe ('acrescenta na nota do trabalho: "
              "entregar em PDF'). qual = número do buscar_notas, 'última' ou palavras da nota.",
    parametros={"qual": {"type": "string"}, "texto": {"type": "string"}},
    obrigatorios=["qual", "texto"], nivel="avisa", tempo_maximo=5)
def completar_nota(qual: str, texto: str) -> Resultado:
    with _trava:
        nota, opcoes = _achar(qual)
        if nota is None:
            return _duvida(opcoes) if opcoes else Resultado(False, "Não achei essa nota.")
        notas = _ler()
        for n in notas:
            if n["id"] == nota["id"]:
                n["texto"] = n["texto"].rstrip(". ") + ". " + texto.strip()
        _gravar(notas)
    return Resultado(True, "Acrescentei na nota.", verificado=True)


@plugin.ferramenta(
    descricao="Apaga uma nota ('apaga a nota da senha do wifi', 'apaga a última nota'). "
              "qual = número do buscar_notas, 'última' ou palavras da nota.",
    parametros={"qual": {"type": "string"}}, obrigatorios=["qual"], nivel="confirma",
    tempo_maximo=5)
def apagar_nota(qual: str) -> Resultado:
    with _trava:
        nota, opcoes = _achar(qual, estrito=True)
        if nota is None:
            return _duvida(opcoes) if opcoes else Resultado(False, "Não achei essa nota.")
        _gravar([n for n in _ler() if n["id"] != nota["id"]])
    return Resultado(True, f"Apaguei a nota: {nota['texto'][:60]}.", verificado=True)
