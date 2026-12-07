# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Idiomas (inglês e espanhol).

- Prática de conversa: praticar_idioma liga um estado; enquanto ele vale, um filtro "prompt"
  diz ao Haiku para conversar no idioma, no nível escolhido, corrigindo com gentileza.
  parar_pratica_idioma desliga (ou 30 min sem usar, para o Atlas não ficar preso no inglês).
- Pronúncia: sempre escrita do jeito que um brasileiro lê (o ouvido e a voz do Atlas são em
  português; o filtro avisa isso ao Haiku).
- Vocabulário: caderno com caixas de Leitner (1, 2, 4, 8, 16, 30 dias). aprender_palavras
  tira palavras novas da lista local (palavras.py), anotar_palavra põe as que ele quiser,
  revisar_vocabulario pergunta as que vencem hoje e responder_vocabulario confere.
"""
from __future__ import annotations

import datetime as dt
import time
import unicodedata

from atlas_sdk import Plugin, Resultado

from . import palavras

plugin = Plugin()

INTERVALOS = [0, 1, 2, 4, 8, 16, 30]       # dias até revisar de novo, por caixa
PRATICA_MAXIMA = 30 * 60                    # segundos sem usar até a prática desligar sozinha
NIVEIS = {"iniciante": "frases bem curtas e simples, sempre com a tradução em português entre parênteses",
          "intermediario": "frases simples; traduza só palavras difíceis",
          "avancado": "só no idioma, com naturalidade"}
_hoje = lambda: dt.date.today()             # noqa: E731  (os testes trocam)
_agora = time.time


def _idioma(pedido: str = "") -> str:
    p = _sem_acento(pedido)
    if p.startswith(("esp", "span", "cast")):
        return "espanhol"
    if p.startswith(("ing", "engl")):
        return "ingles"
    cfg = plugin.configuracao("idioma", "ingles")
    return cfg if cfg in palavras.IDIOMAS else "ingles"


def _nome(idioma: str) -> str:
    return palavras.IDIOMAS[idioma][0]


def _sem_acento(t: str) -> str:
    t = unicodedata.normalize("NFD", (t or "").lower().strip())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _comparar(resposta: str, certa: str) -> bool:
    def limpa(t):
        t = _sem_acento(t)
        for artigo in ("to ", "the ", "a ", "an ", "el ", "la ", "los ", "las ", "un ", "una "):
            if t.startswith(artigo):
                t = t[len(artigo):]
        return "".join(c for c in t if c.isalnum() or c == " ").strip()
    opcoes = [limpa(o) for o in certa.split("/")]
    return limpa(resposta) in opcoes or any(o and o in limpa(resposta).split() for o in opcoes)


# ---------------------------------------------------------------- prática de conversa

def _praticando() -> dict | None:
    p = plugin.config.ler("pratica")
    if not p:
        return None
    if _agora() - p.get("ultima", 0) > PRATICA_MAXIMA:
        plugin.config.salvar(pratica=None)
        return None
    return p


@plugin.filtro("prompt")
def no_idioma(texto: str) -> str:
    extra = ("\n\n## Idiomas\nPronúncia de inglês ou espanhol: escreva do jeito que um brasileiro "
             "lê (ex.: 'thought' = 'tót'); sua voz e o microfone são em português.")
    p = _praticando()
    if p:
        nome = _nome(p["idioma"])
        nivel = NIVEIS.get(plugin.configuracao("nivel", "iniciante"), NIVEIS["iniciante"])
        corrige = ("Se ele errar, mostre o jeito certo em uma frase gentil antes de seguir."
                   if plugin.configuracao("corrigir", True) else "Não corrija os erros dele.")
        assunto = f" Assunto: {p['assunto']}." if p.get("assunto") else ""
        extra += (f"\nAGORA vocês estão praticando {nome}: responda em {nome}, {nivel}, e termine "
                  f"com uma pergunta para ele continuar.{assunto} {corrige} O microfone entende "
                  "português, então o que ele falar em outro idioma pode chegar meio errado: "
                  "entenda a intenção. Ele sai com 'chega de " + nome + "' (parar_pratica_idioma).")
        plugin.config.salvar(pratica={**p, "ultima": _agora()})
    return texto + extra


@plugin.ferramenta(
    descricao="Começa a praticar conversa em inglês ou espanhol ('vamos praticar inglês', "
              "'conversa comigo em espanhol'). Depois disso, responda no idioma até ele parar.",
    parametros={"idioma": {"type": "string", "enum": ["ingles", "espanhol", ""]},
                "assunto": {"type": "string", "description": "Opcional: ex. 'viagem', 'escola'."}},
    nome="praticar_idioma")
def praticar_idioma(idioma: str = "", assunto: str = "") -> Resultado:
    i = _idioma(idioma)
    plugin.config.salvar(pratica={"idioma": i, "assunto": (assunto or "")[:80], "ultima": _agora()})
    plugin.mostrar(f"🗣️ Praticando {_nome(i)}")
    return Resultado(True, f"Prática de {_nome(i)} ligada. Cumprimente no idioma e faça uma "
                           "pergunta simples para começar.", verificado=True)


@plugin.ferramenta(descricao="Para a prática de conversa em outro idioma ('chega de inglês', "
                             "'volta pro português').", nome="parar_pratica_idioma")
def parar_pratica_idioma() -> Resultado:
    plugin.config.salvar(pratica=None)
    return Resultado(True, "Prática desligada; voltei ao português.", verificado=True)


# ---------------------------------------------------------------- caderno de vocabulário

def _caderno(idioma: str) -> dict:
    return dict((plugin.config.ler("caderno", {}) or {}).get(idioma) or {})


def _salvar_caderno(idioma: str, caderno: dict):
    tudo = dict(plugin.config.ler("caderno", {}) or {})
    tudo[idioma] = caderno
    plugin.config.salvar(caderno=tudo)


def _vence(item: dict) -> bool:
    return item.get("revisar", "") <= _hoje().isoformat()


@plugin.ferramenta(
    descricao="Ensina palavras novas de inglês ou espanhol (com a pronúncia) e põe no caderno "
              "para revisar depois. Sem quantidade = o que ele escolheu nas configurações.",
    parametros={"idioma": {"type": "string", "enum": ["ingles", "espanhol", ""]},
                "quantidade": {"type": "integer", "minimum": 1, "maximum": 15}},
    nome="aprender_palavras")
def aprender_palavras(idioma: str = "", quantidade: int | None = None) -> Resultado:
    i = _idioma(idioma)
    n = int(quantidade or plugin.configuracao("por_vez", 5))
    cad = _caderno(i)
    novas = [e for e in palavras.entradas(i) if e[0] not in cad][:n]
    if not novas:
        return Resultado(True, f"Ele já tem todas as palavras da minha lista de {_nome(i)}. "
                               "Dá para anotar outras com anotar_palavra.")
    for pt, palavra, pron in novas:
        cad[pt] = {"palavra": palavra, "pronuncia": pron, "caixa": 0,
                   "revisar": (_hoje() + dt.timedelta(days=1)).isoformat()}
    _salvar_caderno(i, cad)
    linhas = [f"{pt} = {palavra} ({pron})" for pt, palavra, pron in novas]
    plugin.mostrar("📒 " + " · ".join(linhas))
    return Resultado(True, f"Palavras novas de {_nome(i)}: " + "; ".join(linhas)
                     + ". Amanhã elas entram na revisão.", verificado=True)


@plugin.ferramenta(
    descricao="Anota no caderno de vocabulário uma palavra que ele quer aprender (português, "
              "a palavra no idioma e como se fala).",
    parametros={"portugues": {"type": "string"}, "palavra": {"type": "string"},
                "pronuncia": {"type": "string", "description": "Como um brasileiro lê."},
                "idioma": {"type": "string", "enum": ["ingles", "espanhol", ""]}},
    obrigatorios=["portugues", "palavra"], nome="anotar_palavra")
def anotar_palavra(portugues: str, palavra: str, pronuncia: str = "", idioma: str = "") -> Resultado:
    i = _idioma(idioma)
    cad = _caderno(i)
    chave = portugues.strip().lower()[:60]
    cad[chave] = {"palavra": palavra.strip()[:60], "pronuncia": pronuncia.strip()[:60], "caixa": 0,
                  "revisar": (_hoje() + dt.timedelta(days=1)).isoformat()}
    _salvar_caderno(i, cad)
    return Resultado(True, f"Anotei: {chave} = {palavra}. Revisa amanhã.", verificado=True)


@plugin.ferramenta(
    descricao="Revisa o vocabulário: pergunta, uma por vez, as palavras do caderno que vencem "
              "hoje ('como se diz X em inglês?'). Ele responde falando e você chama "
              "responder_vocabulario.",
    parametros={"idioma": {"type": "string", "enum": ["ingles", "espanhol", ""]}},
    nome="revisar_vocabulario")
def revisar_vocabulario(idioma: str = "") -> Resultado:
    i = _idioma(idioma)
    cad = _caderno(i)
    if not cad:
        return Resultado(True, f"O caderno de {_nome(i)} está vazio. Quer aprender palavras novas?")
    fila = [pt for pt, item in cad.items() if _vence(item)]
    if not fila:
        prox = min(item["revisar"] for item in cad.values())
        return Resultado(True, f"Nada para revisar hoje em {_nome(i)}. A próxima revisão é em "
                               f"{dt.date.fromisoformat(prox).strftime('%d/%m')}.")
    plugin.config.salvar(revisao={"idioma": i, "fila": fila, "acertos": 0, "erros": 0})
    return _perguntar(i, fila[0], len(fila))


def _perguntar(i: str, pt: str, faltam: int) -> Resultado:
    plugin.mostrar(f"📒 Como se diz \"{pt}\" em {_nome(i)}?")
    return Resultado(True, f"Pergunte: como se diz \"{pt}\" em {_nome(i)}? ({faltam} para revisar)",
                     verificado=True)


@plugin.ferramenta(
    descricao="Confere a resposta da revisão de vocabulário que está acontecendo e passa para a "
              "próxima palavra. Passe o que ele falou ('não sei' conta como erro).",
    parametros={"resposta": {"type": "string"}}, obrigatorios=["resposta"],
    nome="responder_vocabulario")
def responder_vocabulario(resposta: str) -> Resultado:
    r = plugin.config.ler("revisao")
    if not r or not r.get("fila"):
        return Resultado(False, "Não tem revisão acontecendo. Use revisar_vocabulario.")
    i, pt = r["idioma"], r["fila"][0]
    cad = _caderno(i)
    item = cad.get(pt)
    if item is None:                     # apagaram no meio: só pula
        r["fila"].pop(0)
        plugin.config.salvar(revisao=r)
        return Resultado(True, "Pulei essa.")
    certo = _comparar(resposta, item["palavra"])
    item["caixa"] = min(item.get("caixa", 0) + 1, len(INTERVALOS) - 1) if certo else 0
    dias = INTERVALOS[item["caixa"]] if certo else 0
    item["revisar"] = (_hoje() + dt.timedelta(days=dias)).isoformat()
    cad[pt] = item
    _salvar_caderno(i, cad)
    r["fila"].pop(0)
    r["acertos" if certo else "erros"] += 1
    repetidas = r.setdefault("repetidas", [])
    if not certo and pt not in repetidas:
        r["fila"].append(pt)             # errou: volta UMA vez no fim da revisão de hoje
        repetidas.append(pt)
    pron = f" ({item['pronuncia']})" if item.get("pronuncia") else ""
    inicio = (f"Certo! {item['palavra']}{pron}. " if certo
              else f"Não: \"{pt}\" é {item['palavra']}{pron}. ")
    if not r["fila"]:
        plugin.config.salvar(revisao=None)
        return Resultado(True, inicio + f"Fim da revisão: {r['acertos']} acertos, {r['erros']} erros.",
                         verificado=True)
    plugin.config.salvar(revisao=r)
    seguinte = _perguntar(i, r["fila"][0], len(r["fila"]))
    return Resultado(True, inicio + seguinte.mensagem, verificado=True)
