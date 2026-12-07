# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Compras: lista de compras, comparar preço e rastrear entrega.

NUNCA compra: só anota, abre páginas e mostra.
- Lista: <dados>/lista.json, com o lugar (mercado, farmácia, papelaria...). É a MESMA lista que
  o plugin Cozinha usa para "o que falta da receita" (ele escreve neste arquivo).
- Comparar preço: abre o comparador escolhido (Google Shopping, Buscapé ou Zoom). As APIs de
  preço abertas (Mercado Livre) passaram a pedir login, então o Atlas não lê preço sozinho.
- Rastrear: guarda o código e o nome da encomenda; abre o rastreio dos Correios (ou a página de
  pedidos da loja, quando o código não é dos Correios).
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import unicodedata
import urllib.parse
from datetime import datetime

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

LUGARES = ["mercado", "feira", "farmacia", "padaria", "acougue", "papelaria", "loja", "outro"]
NOMES = {"farmacia": "farmácia", "acougue": "açougue"}
COMPARADORES = {"google": ("Google Shopping", "https://www.google.com/search?tbm=shop&q="),
                "buscape": ("Buscapé", "https://www.buscape.com.br/search?q="),
                "zoom": ("Zoom", "https://www.zoom.com.br/search?q=")}
CORREIOS = re.compile(r"^[A-Z]{2}\d{9}[A-Z]{2}$")
RASTREIO_CORREIOS = "https://rastreamento.correios.com.br/app/index.php?objetos="
LOJAS = {"mercado livre": "https://myaccount.mercadolivre.com.br/my_purchases/list",
         "shopee": "https://shopee.com.br/user/purchase",
         "amazon": "https://www.amazon.com.br/gp/css/order-history",
         "aliexpress": "https://www.aliexpress.com/p/order/index.html",
         "shein": "https://br.shein.com/user/orders/list",
         "magalu": "https://www.magazineluiza.com.br/meus-pedidos/"}


def abrir(url: str):
    subprocess.Popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


_trava = threading.Lock()


def _ler(nome: str) -> list:
    try:
        d = json.loads((plugin.pasta / f"{nome}.json").read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _gravar(nome: str, lista: list):
    arq = plugin.pasta / f"{nome}.json"
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def _falar_lista(itens: list) -> str:
    itens = list(itens)
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


# ------------------------------------------------------------------ lista
@plugin.ferramenta(
    descricao="A lista de compras: adicionar itens ('põe leite e pão na lista'), ver ('o que "
              "tem na lista?', 'o que comprar na farmácia?'), tirar/riscar ('já comprei o "
              "leite'). lugar: onde se compra (mercado, farmácia...). quantidade junto do item "
              "('2 litros de leite'). Para apagar a lista inteira, limpar_lista_de_compras.",
    parametros={"acao": {"type": "string", "enum": ["adicionar", "ver", "tirar"]},
                "itens": {"type": "array", "items": {"type": "string"}},
                "lugar": {"type": "string", "enum": LUGARES}},
    obrigatorios=["acao"], nivel="avisa", tempo_maximo=3)
def lista_de_compras(acao: str, itens: list | None = None, lugar: str = "") -> Resultado:
    itens = [i.strip() for i in (itens or []) if i and i.strip()]
    with _trava:
        lista = _ler("lista")
        if acao == "ver":
            mostrar = [x for x in lista if not lugar or x["lugar"] == lugar]
            if not mostrar:
                if lugar:
                    return Resultado(True, f"Nada na lista para {NOMES.get(lugar, lugar)}.",
                                     verificado=True)
                return Resultado(True, "A lista de compras está vazia.", verificado=True)
            por: dict = {}
            for x in mostrar:
                por.setdefault(x["lugar"], []).append(x["item"])
            if len(por) == 1:
                return Resultado(True, f"Na lista: {_falar_lista(next(iter(por.values())))}.",
                                 verificado=True)
            partes = [f"{NOMES.get(l, l).capitalize()}: {_falar_lista(v)}" for l, v in por.items()]
            return Resultado(True, ". ".join(partes) + ".", verificado=True)
        if not itens:
            return Resultado(False, "Quais itens?")
        if acao == "adicionar":
            ja = {_normal(x["item"]) for x in lista}
            novos = [i for i in itens if _normal(i) not in ja]
            for i in novos:
                lista.append({"item": i, "lugar": lugar or "mercado",
                              "quando": datetime.now().isoformat(timespec="minutes")})
            _gravar("lista", lista)
            if not novos:
                return Resultado(True, "Já estava tudo na lista.", verificado=True)
            total = "Agora é 1 item." if len(lista) == 1 else f"Agora são {len(lista)} itens."
            return Resultado(True, f"Pus na lista: {_falar_lista(novos)}. {total}", verificado=True)
        tirados, nao = [], []
        for i in itens:
            alvo = _normal(i)
            x = next((x for x in lista if _normal(x["item"]) == alvo), None) or \
                next((x for x in lista if alvo in _normal(x["item"])
                      or _normal(x["item"]) in alvo), None)
            if x:
                lista.remove(x)
                tirados.append(x["item"])
            else:
                nao.append(i)
        _gravar("lista", lista)
    msg = f"Risquei {_falar_lista(tirados)}." if tirados else ""
    if nao:
        msg += f" Não estava na lista: {_falar_lista(nao)}."
    if tirados and not lista:
        msg += " A lista acabou!"
    return Resultado(bool(tirados), msg.strip(), verificado=True)


@plugin.ferramenta(
    descricao="Apaga a lista de compras inteira (ou só a de um lugar) depois que ele fez as "
              "compras ('limpa a lista', 'já fiz o mercado').",
    parametros={"lugar": {"type": "string", "enum": ["", *LUGARES]}},
    nivel="confirma", tempo_maximo=3)
def limpar_lista_de_compras(lugar: str = "") -> Resultado:
    with _trava:
        lista = _ler("lista")
        fica = [x for x in lista if lugar and x["lugar"] != lugar]
        _gravar("lista", fica)
    n = len(lista) - len(fica)
    if not n:
        return Resultado(True, "A lista já estava vazia.", verificado=True)
    return Resultado(True, "Apaguei 1 item da lista." if n == 1 else f"Apaguei {n} itens da lista.",
                     verificado=True)


# ------------------------------------------------------------------ preço
@plugin.ferramenta(
    descricao="Abre a comparação de preços de um produto no navegador ('compara o preço do "
              "fone JBL', 'onde está mais barato o tênis X?'). Só abre a página: o Atlas nunca "
              "compra. Mande o nome do produto bem específico (marca e modelo).",
    parametros={"produto": {"type": "string"},
                "onde": {"type": "string", "enum": ["", *COMPARADORES]}},
    obrigatorios=["produto"], tempo_maximo=5)
def comparar_preco(produto: str, onde: str = "") -> Resultado:
    produto = (produto or "").strip()
    if not produto:
        return Resultado(False, "Qual produto?")
    nome, url = COMPARADORES.get(onde or plugin.configuracao("comparador", "google"),
                                 COMPARADORES["google"])
    abrir(url + urllib.parse.quote_plus(produto))
    return Resultado(True, f"Abri os preços de {produto} no {nome}. Confere o frete e se a "
                           "loja é confiável antes de comprar.")


# ------------------------------------------------------------------ entregas
@plugin.ferramenta(
    descricao="Encomendas: guardar um código de rastreio com um nome ('guarda o código "
              "AA123456789BR, é o fone'), ver as guardadas, abrir o rastreio ('onde está o "
              "fone?') ou tirar quando chegou.",
    parametros={"acao": {"type": "string", "enum": ["guardar", "ver", "rastrear", "chegou"]},
                "nome": {"type": "string", "description": "O que é a encomenda."},
                "codigo": {"type": "string"},
                "loja": {"type": "string", "description": "Mercado Livre, Shopee, Amazon..."}},
    obrigatorios=["acao"], nivel="avisa", tempo_maximo=5)
def encomendas(acao: str, nome: str = "", codigo: str = "", loja: str = "") -> Resultado:
    codigo = re.sub(r"\s+", "", codigo or "").upper()
    with _trava:
        lista = _ler("encomendas")
        if acao == "guardar":
            if not codigo and not loja:
                return Resultado(False, "Qual é o código de rastreio (ou a loja)?")
            lista.append({"nome": (nome or "encomenda").strip(), "codigo": codigo,
                          "loja": (loja or "").strip(),
                          "quando": datetime.now().date().isoformat()})
            _gravar("encomendas", lista)
            return Resultado(True, f"Guardei a encomenda {nome or codigo}.", verificado=True)
        if acao == "ver":
            if not lista:
                return Resultado(True, "Nenhuma encomenda guardada.", verificado=True)
            return Resultado(True, "Encomendas: " + "; ".join(
                f"{e['nome']} ({e['codigo'] or e['loja']}, desde {e['quando'][8:10]}/"
                f"{e['quando'][5:7]})" for e in lista) + ".", verificado=True)
        alvo = _normal(nome or codigo)
        e = None
        if alvo:
            e = next((x for x in lista if alvo in _normal(x["nome"]) or alvo == _normal(x["codigo"])),
                     None)
        elif len(lista) == 1:
            e = lista[0]
        if e is None and acao == "rastrear" and codigo:
            e = {"nome": codigo, "codigo": codigo, "loja": loja}
        if e is None:
            if not lista:
                return Resultado(False, "Não tenho nenhuma encomenda guardada. Qual é o código?")
            return Resultado(False, "Qual encomenda? " + _falar_lista([x["nome"] for x in lista]) + ".")
        if acao == "chegou":
            lista.remove(e)
            _gravar("encomendas", lista)
            return Resultado(True, f"Oba! Tirei {e['nome']} das encomendas.", verificado=True)
    if e["codigo"] and CORREIOS.match(e["codigo"]):
        abrir(RASTREIO_CORREIOS + e["codigo"])
        return Resultado(True, f"Abri o rastreio dos Correios de {e['nome']}.")
    loja_url = next((u for n, u in LOJAS.items() if n in _normal(e.get("loja", ""))), None)
    if loja_url:
        abrir(loja_url)
        return Resultado(True, f"Abri seus pedidos na {e['loja']}: o rastreio de {e['nome']} "
                               "está lá.")
    if e["codigo"]:
        abrir("https://www.google.com/search?q=" + urllib.parse.quote_plus("rastreio " + e["codigo"]))
        return Resultado(True, f"Esse código não é dos Correios; abri a busca do rastreio de "
                               f"{e['nome']}.")
    return Resultado(False, "Não tenho código nem loja dessa encomenda.")
