# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Cozinha.

- Despensa: o que tem em casa (<dados>/despensa.json).
- Ideias de receita: o Haiku sugere receitas brasileiras simples com o que tem; o TheMealDB
  (grátis, sem chave, em inglês) entra como ideia extra e para receitas de fora.
- Cozinhando: a receita fica guardada em passos (o Haiku manda os passos em português, ou vêm
  do TheMealDB traduzidos por ele); "próximo", "repete", "volta" andam sem precisar das mãos.
  Passo com tempo ("asse por 30 minutos") -> o Haiku usa criar_timer do plugin Lembretes.
- O que falta vai para a lista do plugin Compras (o mesmo arquivo: <dados de compras>/lista.json).
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

MEALDB = "https://www.themealdb.com/api/json/v1/1/"


class SemInternet(Exception):
    pass


def pedir(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Atlas/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def _falar(itens: list) -> str:
    itens = list(itens)
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


_trava = threading.Lock()
_receita: dict = {}           # {"nome", "passos": [...], "i": índice do passo atual}


def _ler_despensa() -> list:
    try:
        d = json.loads((plugin.pasta / "despensa.json").read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _gravar_despensa(itens: list):
    (plugin.pasta / "despensa.json").write_text(json.dumps(itens, ensure_ascii=False),
                                                encoding="utf-8")


def arquivo_lista():
    """A lista do plugin Compras (mesmo arquivo, mesmo formato)."""
    return plugin.pasta.parent / "compras" / "lista.json"


# ------------------------------------------------------------------ despensa
@plugin.ferramenta(
    descricao="O que tem em casa para cozinhar: adicionar ('tenho ovo, leite e farinha'), "
              "tirar ('acabou o leite') ou ver ('o que tem na despensa?').",
    parametros={"acao": {"type": "string", "enum": ["adicionar", "tirar", "ver"]},
                "itens": {"type": "array", "items": {"type": "string"}}},
    obrigatorios=["acao"], nivel="avisa", tempo_maximo=3)
def despensa(acao: str, itens: list | None = None) -> Resultado:
    itens = [i.strip().lower() for i in (itens or []) if i and i.strip()]
    with _trava:
        atual = _ler_despensa()
        if acao == "ver":
            if not atual:
                return Resultado(True, "Não sei o que tem na despensa ainda.", verificado=True)
            return Resultado(True, f"Em casa tem: {_falar(atual)}.", verificado=True)
        if not itens:
            return Resultado(False, "Quais itens?")
        normais = {_normal(x): x for x in atual}
        if acao == "adicionar":
            for i in itens:
                if _normal(i) not in normais:
                    atual.append(i)
                    normais[_normal(i)] = i
            _gravar_despensa(atual)
            return Resultado(True, f"Anotei: {_falar(itens)}.", verificado=True)
        tirar = {_normal(i) for i in itens}
        atual = [x for x in atual if _normal(x) not in tirar]
        _gravar_despensa(atual)
    return Resultado(True, f"Tirei da despensa: {_falar(itens)}.", verificado=True)


# ------------------------------------------------------------------ ideias
@plugin.ferramenta(
    descricao="Ideias de receita com o que tem em casa ('o que eu faço com frango e arroz?', "
              "'o que dá para fazer para o jantar?'). Junta a despensa com os ingredientes "
              "ditos. ingrediente_ingles: o principal em inglês (chicken, egg, rice...) para "
              "buscar ideias no TheMealDB. Depois sugira 2 ou 3 receitas SIMPLES e brasileiras "
              "quando der, dizendo o que falta.",
    parametros={"ingredientes": {"type": "array", "items": {"type": "string"}},
                "ingrediente_ingles": {"type": "string"}},
    tempo_maximo=12)
def ideias_de_receita(ingredientes: list | None = None, ingrediente_ingles: str = "") -> Resultado:
    tem = list(dict.fromkeys([*(ingredientes or []), *_ler_despensa()]))
    extras = ""
    if ingrediente_ingles:
        chave = re.sub(r"\s+", "_", ingrediente_ingles.strip().lower())
        try:
            d = pedir(MEALDB + "filter.php?" + urllib.parse.urlencode({"i": chave}))
            nomes = [m["strMeal"] for m in (d or {}).get("meals") or []][:6]
            if nomes:
                extras = " Ideias do TheMealDB (em inglês; traduza o nome se sugerir): " + \
                         "; ".join(nomes) + "."
        except SemInternet:
            extras = " (Sem internet para buscar ideias: sugira você.)"
    base = f"Ingredientes em casa: {_falar(tem)}." if tem else "Não sei o que tem em casa."
    return Resultado(True, base + extras + " Sugira 2 ou 3 receitas simples e diga o que falta.",
                     verificado=True)


# ------------------------------------------------------------------ cozinhando
def _passos_mealdb(texto: str) -> list:
    partes = [p.strip() for p in re.split(r"\r?\n+|(?<=\.)\s+(?=[A-Z])", texto or "") if p.strip()]
    partes = [re.sub(r"^(step\s*)?\d+[.)]?\s*", "", p, flags=re.I) for p in partes]
    return [p for p in partes if len(p) > 3]


@plugin.ferramenta(
    descricao="Busca uma receita de fora (em inglês) no TheMealDB pelo nome em inglês "
              "(pancakes, lasagne, brownies...) com ingredientes e modo de fazer. Traduza para o "
              "português ao falar. Para receitas brasileiras (brigadeiro, feijoada...), use o "
              "que você sabe e comece com comecar_receita.",
    parametros={"nome_ingles": {"type": "string"}}, obrigatorios=["nome_ingles"],
    tempo_maximo=12)
def buscar_receita(nome_ingles: str) -> Resultado:
    try:
        d = pedir(MEALDB + "search.php?" + urllib.parse.urlencode({"s": nome_ingles.strip()}))
    except SemInternet:
        return Resultado(False, "Sem internet para buscar a receita: ensine você mesmo, se "
                                "souber, e use comecar_receita.")
    meals = (d or {}).get("meals") or []
    if not meals:
        return Resultado(False, f"Não achei {nome_ingles}. Se você souber a receita, ensine e "
                                "use comecar_receita.")
    m = meals[0]
    ingredientes = []
    for i in range(1, 21):
        ing, medida = (m.get(f"strIngredient{i}") or "").strip(), (m.get(f"strMeasure{i}") or "").strip()
        if ing:
            ingredientes.append(f"{medida} {ing}".strip())
    passos = _passos_mealdb(m.get("strInstructions", ""))
    return Resultado(True, f"Receita {m['strMeal']} (em inglês: traduza). Ingredientes: "
                           f"{'; '.join(ingredientes)}. Passos: " + " | ".join(passos) +
                     " -- Para cozinhar junto, chame comecar_receita com os passos em português.",
                     dados={"nome": m["strMeal"], "ingredientes": ingredientes},
                     verificado=True)


@plugin.ferramenta(
    descricao="Começa o modo cozinhando: guarda a receita em passos curtos EM PORTUGUÊS e fala o "
              "primeiro. Depois o usuário diz 'próximo', 'repete', 'volta' (passo_da_receita). "
              "Também diga os ingredientes antes. Se um passo tem tempo, ofereça um timer.",
    parametros={"nome": {"type": "string"},
                "passos": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "ingredientes": {"type": "array", "items": {"type": "string"}}},
    obrigatorios=["nome", "passos"], tempo_maximo=3)
def comecar_receita(nome: str, passos: list, ingredientes: list | None = None) -> Resultado:
    passos = [p.strip() for p in passos if p and p.strip()]
    if not passos:
        return Resultado(False, "Faltaram os passos.")
    with _trava:
        _receita.clear()
        _receita.update(nome=nome.strip(), passos=passos, i=0,
                        ingredientes=[i.strip() for i in (ingredientes or []) if i.strip()],
                        quando=datetime.now().isoformat(timespec="minutes"))
    plugin.mostrar(f"🍳 {nome}: passo 1 de {len(passos)}")
    return Resultado(True, f"{nome}, {len(passos)} passos. Passo 1: {passos[0]}",
                     verificado=True)


@plugin.ferramenta(
    descricao="Anda na receita do modo cozinhando: 'próximo passo', 'repete', 'volta um', "
              "'qual era o passo 3?', 'quantos passos faltam?'. Se o passo tem tempo (assar 30 "
              "min), ofereça criar_timer.",
    parametros={"acao": {"type": "string", "enum": ["proximo", "repetir", "anterior", "ir_para"]},
                "numero": {"type": "integer", "minimum": 1}},
    obrigatorios=["acao"], tempo_maximo=3)
def passo_da_receita(acao: str, numero: int = 0) -> Resultado:
    with _trava:
        if not _receita:
            return Resultado(False, "Não tem receita começada. Qual receita?")
        passos, i = _receita["passos"], _receita["i"]
        if acao == "proximo":
            if i + 1 >= len(passos):
                return Resultado(True, f"Acabou! Esse era o último passo de {_receita['nome']}. "
                                       "Bom apetite!",
                                 verificado=True)
            i += 1
        elif acao == "anterior":
            i = max(0, i - 1)
        elif acao == "ir_para":
            if not 1 <= int(numero or 0) <= len(passos):
                return Resultado(False, f"A receita tem {len(passos)} passos.")
            i = int(numero) - 1
        _receita["i"] = i
    ultimo = " (último passo)" if i == len(passos) - 1 else ""
    plugin.mostrar(f"🍳 Passo {i + 1} de {len(passos)}")
    return Resultado(True, f"Passo {i + 1}{ultimo}: {passos[i]}", verificado=True)


@plugin.ferramenta(
    descricao="Põe na lista de compras o que falta para uma receita ('põe o que falta na "
              "lista'). itens = os ingredientes que faltam (você sabe pela despensa e pela "
              "receita). Usa a mesma lista do plugin Compras.",
    parametros={"itens": {"type": "array", "items": {"type": "string"}, "minItems": 1}},
    obrigatorios=["itens"], nivel="avisa", tempo_maximo=3)
def faltou_para_receita(itens: list) -> Resultado:
    itens = [i.strip() for i in itens if i and i.strip()]
    if not itens:
        return Resultado(False, "Quais itens?")
    arq = arquivo_lista()
    arq.parent.mkdir(parents=True, exist_ok=True)
    with _trava:
        try:
            lista = json.loads(arq.read_text(encoding="utf-8"))
            if not isinstance(lista, list):
                lista = []
        except Exception:
            lista = []
        ja = {_normal(x.get("item", "")) for x in lista}
        novos = [i for i in itens if _normal(i) not in ja]
        for i in novos:
            lista.append({"item": i, "lugar": "mercado",
                          "quando": datetime.now().isoformat(timespec="minutes")})
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(arq)
    if not novos:
        return Resultado(True, "Já estava tudo na lista de compras.", verificado=True)
    return Resultado(True, f"Pus na lista de compras: {_falar(novos)}.", verificado=True)
