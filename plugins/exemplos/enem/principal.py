# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: ENEM e vestibular.

- quanto_falta_enem: dias até o ENEM e os vestibulares que ele pôs nas configurações (a data
  do ENEM muda todo ano e só sai no edital do INEP, então ela vem das configurações).
- como_e_o_enem / o_que_mais_cai: conteúdo local (conteudo.py), funciona sem internet.
- Simulado: o Haiku escreve as questões no estilo ENEM (comecar_simulado), o plugin guarda o
  gabarito, mostra uma de cada vez na ilha, confere a letra (responder_simulado) e guarda o
  placar por área e os assuntos errados (desempenho_enem).
"""
from __future__ import annotations

import datetime as dt
import re

from atlas_sdk import Plugin, Resultado

from . import conteudo

plugin = Plugin()
LETRAS = "ABCDE"
_hoje = lambda: dt.date.today()             # noqa: E731  (os testes trocam)


def _data(txt) -> dt.date | None:
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(txt or ""))
    if m:
        try:
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(txt or ""))
    if m:
        try:
            return dt.date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            return None
    return None


def provas() -> list:
    """[(nome, data)] do ENEM e dos vestibulares configurados, por data."""
    lista = []
    d = _data(plugin.configuracao("data_enem", ""))
    if d:
        lista.append(("ENEM", d))
    for parte in str(plugin.configuracao("vestibulares", "") or "").split(";"):
        d = _data(parte)
        nome = re.sub(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4}", "", parte).strip(" -:,")
        if d and nome:
            lista.append((nome[:40], d))
    return sorted(lista, key=lambda p: p[1])


def _dias(n: int) -> str:
    return "é hoje" if n == 0 else ("é amanhã" if n == 1 else f"faltam {n} dias")


@plugin.ferramenta(
    descricao="Quantos dias faltam para o ENEM e para os vestibulares que ele cadastrou.",
    nome="quanto_falta_enem")
def quanto_falta_enem() -> Resultado:
    hoje = _hoje()
    futuras = [(n, d) for n, d in provas() if d >= hoje]
    if not futuras:
        return Resultado(True, "Ainda não sei a data da próxima prova. O INEP divulga a do ENEM "
                               "no edital (normalmente é em novembro); dá para colocar em "
                               "Plugins, ENEM e vestibular, Configurar.")
    partes = [f"{n} ({d.strftime('%d/%m/%Y')}): {_dias((d - hoje).days)}" for n, d in futuras[:4]]
    plugin.mostrar("🎯 " + " · ".join(partes))
    return Resultado(True, "; ".join(partes) + ".", dados=[(n, d.isoformat()) for n, d in futuras],
                     verificado=True)


@plugin.ferramenta(descricao="Explica como é a prova do ENEM: dias, áreas, número de questões, "
                             "tempo, TRI e redação.", nome="como_e_o_enem")
def como_e_o_enem() -> Resultado:
    return Resultado(True, conteudo.FORMATO, verificado=True)


def _area(txt: str) -> str | None:
    t = (txt or "").lower()
    # matemática primeiro: "geometria" tem "geo" e não pode cair em humanas
    for chave, palavras in {"matematica": ("mat", "geometr", "algebr", "álgebr", "estat",
                                           "probab", "trigon", "porcent"),
                            "natureza": ("nat", "bio", "fis", "fís", "quí", "qui"),
                            "humanas": ("hum", "hist", "geo", "filo", "socio"),
                            "linguagens": ("ling", "port", "liter", "ingl", "espan", "arte")}.items():
        if any(p in t for p in palavras):
            return chave
    return None


@plugin.ferramenta(
    descricao="Os assuntos que mais caem no ENEM em uma área (matemática, natureza, humanas, "
              "linguagens) ou em todas.",
    parametros={"area": {"type": "string", "description": "Ex.: 'matemática', 'biologia'. Vazio = todas."}},
    nome="o_que_mais_cai")
def o_que_mais_cai(area: str = "") -> Resultado:
    a = _area(area)
    if a:
        return Resultado(True, f"O que mais cai em {conteudo.AREAS[a]}: "
                               + ", ".join(conteudo.MAIS_CAI[a][:6]) + ".", verificado=True)
    partes = [f"{conteudo.AREAS[k].split(',')[0].split(' e ')[0]}: {', '.join(v[:3])}"
              for k, v in conteudo.MAIS_CAI.items()]
    return Resultado(True, "; ".join(partes) + ".", verificado=True)


# ---------------------------------------------------------------- simulado

@plugin.ferramenta(
    descricao="Começa um simulado no estilo ENEM. ESCREVA você as questões: enunciado curto com "
              "situação-problema, 5 alternativas (A a E) só UMA certa, a letra certa e o assunto. "
              "Quantidade: a das configurações (padrão 5). Depois leia a questão 1 e espere a letra.",
    parametros={
        "area": {"type": "string", "enum": list(conteudo.AREAS)},
        "questoes": {"type": "array", "items": {"type": "object", "properties": {
            "enunciado": {"type": "string"},
            "alternativas": {"type": "array", "items": {"type": "string"}, "minItems": 5, "maxItems": 5},
            "correta": {"type": "string", "enum": list(LETRAS)},
            "assunto": {"type": "string"},
            "explicacao": {"type": "string", "description": "Por que a certa é certa, em 1 frase."}},
            "required": ["enunciado", "alternativas", "correta"]}},
    }, obrigatorios=["area", "questoes"], nome="comecar_simulado", tempo_maximo=15)
def comecar_simulado(area: str, questoes: list) -> Resultado:
    if area not in conteudo.AREAS:
        area = _area(area) or "matematica"
    boas = []
    for q in questoes or []:
        alts = [str(a).strip() for a in (q.get("alternativas") or [])]
        alts = [re.sub(r"^\(?[A-Ea-e][\).:-]\s*", "", a) for a in alts]
        correta = str(q.get("correta", "")).strip().upper()[:1]
        if len(alts) == 5 and all(alts) and correta in LETRAS and str(q.get("enunciado", "")).strip():
            boas.append({"enunciado": str(q["enunciado"]).strip()[:1200], "alternativas": alts,
                         "correta": correta, "assunto": str(q.get("assunto", "") or "")[:80],
                         "explicacao": str(q.get("explicacao", "") or "")[:300]})
    limite = int(plugin.configuracao("questoes", 5))
    boas = boas[:limite]
    if not boas:
        return Resultado(False, "As questões vieram sem 5 alternativas ou sem a letra certa. "
                                "Escreva de novo: 5 alternativas e uma correta (A a E).")
    plugin.config.salvar(simulado={"area": area, "questoes": boas, "atual": 0, "respostas": []})
    return _mostrar(0, boas, f"Simulado de {conteudo.AREAS[area].split(' e ')[0]} com {len(boas)} questões. ")


def _mostrar(i: int, qs: list, antes: str = "") -> Resultado:
    q = qs[i]
    alts = " ".join(f"{LETRAS[k]}) {a}" for k, a in enumerate(q["alternativas"]))
    plugin.mostrar(f"Questão {i + 1}/{len(qs)}: {q['enunciado']}\n{alts}")
    return Resultado(True, f"{antes}Questão {i + 1} de {len(qs)}: {q['enunciado']} {alts}. "
                           "Leia e espere a letra dele.", verificado=True)


def _letra(resposta: str, alternativas: list) -> str | None:
    """'letra C', 'C', 'é a b', 'a segunda', o texto da alternativa. "a" e "e" soltos são
    palavras do português, então só valem com "letra" ou sozinhos."""
    t = (resposta or "").strip().lower()
    m = re.search(r"\bletra\s+([a-e])\b", t) or re.fullmatch(r"\(?([a-e])[\).]?", t)
    if m:
        return m[1].upper()
    for palavra, l in {"primeira": "A", "segunda": "B", "terceira": "C", "quarta": "D",
                       "quinta": "E", "última": "E", "ultima": "E"}.items():
        if palavra in t:
            return l
    for k, a in enumerate(alternativas):
        if len(a) > 2 and a.lower() in t:
            return LETRAS[k]
    m = re.search(r"\b([b-d])\b", t) or re.search(r"\b(?:é|e|era)\s+(?:a\s+)?([a-e])$", t)
    return m[1].upper() if m else None


@plugin.ferramenta(
    descricao="Confere a resposta da questão do simulado ENEM que está na tela e passa para a "
              "próxima. Passe o que ele disse ('letra C', 'a segunda', 'não sei').",
    parametros={"resposta": {"type": "string"}}, obrigatorios=["resposta"],
    nome="responder_simulado")
def responder_simulado(resposta: str) -> Resultado:
    s = plugin.config.ler("simulado")
    if not s:
        return Resultado(False, "Não tem simulado acontecendo. Quer começar um?")
    qs, i = s["questoes"], s["atual"]
    q = qs[i]
    letra = _letra(resposta, q["alternativas"])
    if letra is None and "sei" not in (resposta or "").lower():
        return Resultado(False, "Não entendi a letra. Pergunte de novo: A, B, C, D ou E?")
    certo = letra == q["correta"]
    s["respostas"].append({"letra": letra, "certo": certo, "assunto": q.get("assunto", "")})
    porque = f" {q['explicacao']}" if q.get("explicacao") else ""
    inicio = ("Certo! " if certo else f"Errou: a certa é a {q['correta']}.{porque} ")
    s["atual"] = i + 1
    if s["atual"] >= len(qs):
        plugin.config.salvar(simulado=None)
        return _fim(s, inicio)
    plugin.config.salvar(simulado=s)
    return _mostrar(s["atual"], qs, inicio)


def _fim(s: dict, inicio: str) -> Resultado:
    acertos = sum(r["certo"] for r in s["respostas"])
    total = len(s["respostas"])
    errados = sorted({r["assunto"] for r in s["respostas"] if not r["certo"] and r["assunto"]})
    hist = list(plugin.config.ler("historico", []) or [])[-99:]
    hist.append({"quando": _hoje().isoformat(), "area": s["area"], "acertos": acertos,
                 "total": total, "revisar": errados})
    plugin.config.salvar(historico=hist)
    plugin.mostrar(f"🎯 Simulado: {acertos}/{total}")
    texto = f"{inicio}Fim do simulado: {acertos} de {total}."
    if errados:
        texto += f" Vale revisar: {', '.join(errados)}."
    return Resultado(True, texto, dados={"acertos": acertos, "total": total}, verificado=True)


@plugin.ferramenta(descricao="Como ele está indo nos simulados do ENEM: aproveitamento por área "
                             "e os assuntos que mais errou.", nome="desempenho_enem")
def desempenho_enem() -> Resultado:
    hist = list(plugin.config.ler("historico", []) or [])
    if not hist:
        return Resultado(True, "Ainda não tem nenhum simulado feito.")
    partes = []
    for area, nome in conteudo.AREAS.items():
        h = [r for r in hist if r["area"] == area]
        if h:
            a, t = sum(r["acertos"] for r in h), sum(r["total"] for r in h)
            partes.append(f"{nome.split(' e ')[0]}: {round(100 * a / t)}% ({a} de {t})")
    contagem = {}
    for r in hist[-20:]:
        for assunto in r.get("revisar", []):
            contagem[assunto] = contagem.get(assunto, 0) + 1
    fracos = sorted(contagem, key=contagem.get, reverse=True)[:3]
    texto = f"{len(hist)} simulados. " + "; ".join(partes) + "."
    if fracos:
        texto += f" Mais errou: {', '.join(fracos)}."
    return Resultado(True, texto, verificado=True)
