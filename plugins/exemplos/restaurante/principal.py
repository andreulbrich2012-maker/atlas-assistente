# SPDX-License-Identifier: MIT
"""Pacote Restaurante e cozinha profissional: pedidos, estoque, fichas técnicas e preço.

- Pedidos por mesa ou cliente: anotado -> preparando -> pronto -> entregue (ou cancelado).
- Estoque em g, kg, ml, l ou unidade, com mínimo, custo por unidade (vem das entradas) e lista
  do que está acabando.
- Ficha técnica: ingredientes com quantidade, unidade e custo, e rendimento em porções. O custo
  que faltar vem do estoque. Preço sugerido por margem sobre o preço ou por markup
  (configurável), sem impostos, taxas de aplicativo nem mão de obra.
- Quando um pedido vira "entregue", dá baixa dos ingredientes do prato no estoque (se o prato
  tem ficha e a opção estiver ligada).
"""
from __future__ import annotations

import re

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "restaurante.json",
                {"pedidos": [], "estoque": [], "fichas": [], "seq": 0})

STATUS = ["anotado", "preparando", "pronto", "entregue", "cancelado"]
ABERTOS = ("anotado", "preparando", "pronto")
AVISO_PRECO = "O preço sugerido conta só os ingredientes, sem impostos, taxas nem mão de obra: confira."

UNIDADES = {"g": "g", "grama": "g", "gramas": "g", "gr": "g",
            "kg": "kg", "quilo": "kg", "quilos": "kg", "kilo": "kg", "kilos": "kg",
            "ml": "ml", "mililitro": "ml", "mililitros": "ml",
            "l": "l", "litro": "l", "litros": "l", "lt": "l",
            "un": "un", "und": "un", "unidade": "un", "unidades": "un", "u": "un",
            "": "un"}
BASE = {"g": ("massa", 1), "kg": ("massa", 1000), "ml": ("volume", 1), "l": ("volume", 1000),
        "un": ("unidade", 1)}
PRECO_POR = {"g": (1000, "kg"), "kg": (1, "kg"), "ml": (1000, "litro"), "l": (1, "litro"),
             "un": (1, "unidade")}
NUMEROS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5,
           "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "meia": 0.5, "meio": 0.5}


def ler_unidade(texto) -> str | None:
    return UNIDADES.get(b.normal(texto).rstrip("."))


def converter(qtd: float, de: str, para: str) -> float | None:
    """Converte entre g/kg, ml/l; None se não dá (massa x volume x unidade)."""
    if de not in BASE or para not in BASE or BASE[de][0] != BASE[para][0]:
        return None
    return qtd * BASE[de][1] / BASE[para][1]


def qtd_falada(qtd: float, un: str) -> str:
    nomes = {"un": "unidade", "kg": "kg", "g": "g", "l": "litro", "ml": "ml"}
    n = b.numero(qtd, 2)
    nome = nomes.get(un, un)
    if un in ("un", "l") and abs(qtd) != 1:
        nome += "s"
    return f"{n} {nome}"


def _cfg_num(chave, padrao):
    try:
        return float(plugin.configuracao(chave, padrao))
    except (TypeError, ValueError):
        return float(padrao)


# ------------------------------------------------------------------ pedidos

def ler_itens(itens) -> list[dict]:
    """Lista de {item, quantidade, obs} ou texto '2 x-salada, 1 suco sem gelo'."""
    saida = []
    if isinstance(itens, str):
        partes = [p.strip() for p in re.split(r",|;|\s+e\s+(?=\d|um |uma |dois |duas |tr)", itens) if p.strip()]
        for p in partes:
            m = re.match(r"(\d+(?:[.,]\d+)?|[a-zA-Zêé]+)\s*(?:x\s+)?(.+)", p)
            qtd = 1
            nome = p
            if m:
                n = m.group(1)
                if n.replace(",", ".").replace(".", "", 1).isdigit():
                    qtd, nome = float(n.replace(",", ".")), m.group(2)
                elif b.normal(n) in NUMEROS:
                    qtd, nome = NUMEROS[b.normal(n)], m.group(2)
            saida.append({"item": nome.strip(), "quantidade": qtd, "obs": ""})
        return saida
    for i in itens or []:
        if isinstance(i, str):
            saida.extend(ler_itens(i))
        elif isinstance(i, dict) and str(i.get("item", "")).strip():
            saida.append({"item": str(i["item"]).strip(),
                          "quantidade": float(i.get("quantidade") or 1),
                          "obs": str(i.get("obs") or "").strip()})
    return saida


def _itens_falados(itens) -> str:
    return b.lista_falada([f"{b.numero(i['quantidade'])} {i['item']}"
                           + (f" ({i['obs']})" if i.get("obs") else "") for i in itens])


@plugin.ferramenta(
    descricao=("Anota um pedido da cozinha/salão: mesa ou nome do cliente e os itens com "
               "quantidade e observação (sem cebola, ao ponto). O pedido começa como 'anotado'."),
    parametros={
        "mesa": {"type": "string", "description": "Número da mesa, comanda ou nome do cliente/viagem."},
        "itens": {"type": "array", "items": {"type": "object", "properties": {
            "item": {"type": "string"}, "quantidade": {"type": "number"},
            "obs": {"type": "string"}}, "required": ["item"]}},
        "observacao": {"type": "string", "description": "Do pedido todo: para viagem, alergia..."},
    },
    obrigatorios=["mesa", "itens"], nivel="avisa")
def restaurante_pedido_anotar(mesa: str, itens, observacao: str = "") -> Resultado:
    lista = ler_itens(itens)
    if not lista:
        return Resultado(False, "Quais itens do pedido?")
    mesa = str(mesa).strip()
    if not mesa:
        return Resultado(False, "Qual a mesa ou o nome do cliente?")
    with banco.mudar() as d:
        n = banco.novo_id(d)
        d["pedidos"].append({"id": n, "mesa": mesa, "itens": lista, "obs": observacao.strip(),
                             "status": "anotado", "hora": b.agora().strftime("%H:%M"),
                             "data": b.hoje().isoformat(), "historico": []})
    onde = f"mesa {mesa}" if mesa.isdigit() else mesa
    plugin.mostrar(f"🧾 #{n} {onde}: {_itens_falados(lista)}")
    return Resultado(True, f"Pedido {n} da {onde} anotado: {_itens_falados(lista)}.",
                     dados={"id": n, "itens": lista})


def _baixa_no_estoque(d: dict, pedido: dict) -> tuple[list, list]:
    """(ingredientes baixados, nomes que ficaram abaixo do mínimo)."""
    baixados, acabando = [], []
    for it in pedido["itens"]:
        ficha = b.achar(d["fichas"], it["item"], "prato")
        if not ficha or not ficha.get("rendimento"):
            continue
        porcoes = float(it["quantidade"])
        for ing in ficha["ingredientes"]:
            est = b.achar(d["estoque"], ing["nome"])
            if not est:
                continue
            usado = converter(ing["quantidade"] / ficha["rendimento"] * porcoes,
                              ing["unidade"], est["unidade"])
            if usado is None:
                continue
            antes = est["quantidade"]
            est["quantidade"] = round(max(0.0, antes - usado), 4)
            baixados.append(est["nome"])
            if est.get("minimo") and est["quantidade"] <= est["minimo"]:
                acabando.append(est["nome"])
    return list(dict.fromkeys(baixados)), list(dict.fromkeys(acabando))


@plugin.ferramenta(
    descricao=("Muda o andamento de um pedido pelo número ou pela mesa: preparando, pronto, "
               "entregue ou cancelado. Ao entregar, dá baixa no estoque dos pratos com ficha técnica."),
    parametros={"pedido": {"type": "integer", "description": "Número do pedido."},
                "mesa": {"type": "string", "description": "Mesa ou cliente, se não disser o número."},
                "status": {"type": "string", "enum": STATUS[1:]}},
    obrigatorios=["status"], nivel="avisa")
def restaurante_pedido_status(status: str, pedido: int = 0, mesa: str = "") -> Resultado:
    if status not in STATUS[1:]:
        return Resultado(False, "O pedido pode ficar preparando, pronto, entregue ou cancelado.")
    with banco.mudar() as d:
        if pedido:
            alvo = next((p for p in d["pedidos"] if p["id"] == int(pedido)), None)
        else:
            if not str(mesa).strip():
                return Resultado(False, "Qual pedido ou qual mesa?")
            abertos = [p for p in d["pedidos"] if p["status"] in ABERTOS
                       and b.normal(p["mesa"]) == b.normal(mesa)]
            if not abertos:
                abertos = [p for p in d["pedidos"] if p["status"] in ABERTOS
                           and b.normal(mesa) in b.normal(p["mesa"])]
            alvo = min(abertos, key=lambda p: p["id"]) if abertos else None
        if not alvo:
            return Resultado(False, "Não achei esse pedido em aberto.")
        if alvo["status"] in ("entregue", "cancelado"):
            return Resultado(False, f"O pedido {alvo['id']} já está {alvo['status']}.")
        alvo["historico"].append([alvo["status"], b.agora().strftime("%H:%M")])
        alvo["status"] = status
        baixados, acabando = [], []
        if status == "entregue" and plugin.configuracao("baixa_estoque", True):
            baixados, acabando = _baixa_no_estoque(d, alvo)
        pid, onde = alvo["id"], alvo["mesa"]
    onde = f"mesa {onde}" if str(onde).isdigit() else onde
    msg = f"Pedido {pid} da {onde}: {status}."
    if baixados:
        msg += " Dei baixa no estoque."
    if acabando:
        msg += f" Ficou abaixo do mínimo: {b.lista_falada(acabando)}."
    plugin.mostrar(f"🧾 #{pid} {status}")
    return Resultado(True, msg, dados={"id": pid, "baixados": baixados, "acabando": acabando})


@plugin.ferramenta(
    descricao=("Mostra os pedidos em aberto (anotados, preparando e prontos), por ordem de "
               "chegada, ou só os de um andamento ou de uma mesa. Use para 'o que falta sair?'."),
    parametros={"status": {"type": "string", "enum": STATUS},
                "mesa": {"type": "string"}})
def restaurante_pedidos(status: str = "", mesa: str = "") -> Resultado:
    hj = b.hoje().isoformat()
    itens = [p for p in banco.ler()["pedidos"]
             if (p["status"] == status if status else p["status"] in ABERTOS)
             and (not mesa or b.normal(mesa) == b.normal(p["mesa"]))
             and (p["status"] in ABERTOS or p["data"] == hj)]
    if not itens:
        return Resultado(True, "Nenhum pedido " + (status or "em aberto") + ".", dados=[])
    itens.sort(key=lambda p: p["id"])
    partes = []
    for p in itens[:6]:
        onde = f"mesa {p['mesa']}" if p["mesa"].isdigit() else p["mesa"]
        partes.append(f"{p['id']}, {onde}, {p['status']} desde {p['historico'][-1][1] if p['historico'] else p['hora']}: "
                      f"{_itens_falados(p['itens'])}")
    extra = f" E mais {len(itens) - 6}." if len(itens) > 6 else ""
    return Resultado(True, "; ".join(partes) + "." + extra, dados=itens)


# ------------------------------------------------------------------ estoque

@plugin.ferramenta(
    descricao=("Mexe no estoque da cozinha: entrada (compra que chegou, com o custo pago), "
               "saída (uso, perda), ajuste (contagem) ou mudar o mínimo de um item. Unidades: "
               "g, kg, ml, l ou unidade. Item novo entra no estoque na primeira entrada."),
    parametros={
        "acao": {"type": "string", "enum": ["entrada", "saida", "ajuste", "minimo"]},
        "item": {"type": "string"},
        "quantidade": {"type": "number", "minimum": 0},
        "unidade": {"type": "string", "enum": ["g", "kg", "ml", "l", "un"]},
        "custo": {"type": "number", "description": "Na entrada: quanto pagou por essa quantidade toda, em reais."},
        "minimo": {"type": "number", "description": "Quantidade mínima, na unidade do item."},
    },
    obrigatorios=["acao", "item"], nivel="avisa")
def restaurante_estoque(acao: str, item: str, quantidade: float = 0, unidade: str = "",
                        custo: float = 0, minimo: float | None = None) -> Resultado:
    item = item.strip()
    if not item:
        return Resultado(False, "Qual item do estoque?")
    un = ler_unidade(unidade) if unidade else None
    if unidade and not un:
        return Resultado(False, "Use g, kg, ml, litro ou unidade.")
    qtd = float(quantidade or 0)
    if acao in ("entrada", "saida") and qtd <= 0:
        return Resultado(False, "Quanto?")          # antes do banco: não cria item vazio
    with banco.mudar() as d:
        est = next((e for e in d["estoque"] if b.normal(e["nome"]) == b.normal(item)), None) \
            or b.achar(d["estoque"], item)
        if not est:
            if acao not in ("entrada", "ajuste", "minimo"):
                return Resultado(False, f"{item} não está no estoque.")
            est = {"nome": item, "quantidade": 0.0, "unidade": un or "un", "minimo": 0.0,
                   "custo_unitario": 0.0}
            d["estoque"].append(est)
        if un and acao in ("entrada", "saida", "ajuste"):
            q = converter(qtd, un, est["unidade"])
            if q is None:
                return Resultado(False, f"{est['nome']} está em {est['unidade']}; não dá para usar {un}.")
            qtd = q
        if acao == "entrada":
            if custo:
                total_antes = est["quantidade"] * est.get("custo_unitario", 0)
                novo_total = est["quantidade"] + qtd
                # custo médio ponderado
                est["custo_unitario"] = round((total_antes + float(custo)) / novo_total, 6) \
                    if est["quantidade"] > 0 and est.get("custo_unitario") else round(float(custo) / qtd, 6)
            est["quantidade"] = round(est["quantidade"] + qtd, 4)
        elif acao == "saida":
            if qtd > est["quantidade"] + 1e-9:
                return Resultado(False, f"Só tem {qtd_falada(est['quantidade'], est['unidade'])} de {est['nome']}.")
            est["quantidade"] = round(est["quantidade"] - qtd, 4)
        elif acao == "ajuste":
            est["quantidade"] = round(qtd, 4)
        if minimo is not None:
            m = converter(float(minimo), un, est["unidade"]) if un else float(minimo)
            est["minimo"] = round(m if m is not None else float(minimo), 4)
        elif acao == "minimo":
            if not qtd:
                return Resultado(False, "Qual o mínimo?")
            est["minimo"] = round(qtd, 4)
        e = dict(est)
    msg = f"{e['nome']}: {qtd_falada(e['quantidade'], e['unidade'])} no estoque"
    if e.get("custo_unitario"):
        fator, por = PRECO_POR[e["unidade"]]
        msg += f", custando {b.reais(e['custo_unitario'] * fator)} por {por}"
    msg += "."
    if e.get("minimo") and e["quantidade"] <= e["minimo"]:
        msg += f" Está abaixo do mínimo de {qtd_falada(e['minimo'], e['unidade'])}."
    return Resultado(True, msg, dados=e)


@plugin.ferramenta(
    descricao=("Consulta o estoque: quanto tem de um item ou, sem item, o que está acabando "
               "(no mínimo ou abaixo dele) para a lista de compras."),
    parametros={"item": {"type": "string"}})
def restaurante_estoque_ver(item: str = "") -> Resultado:
    estoque = banco.ler()["estoque"]
    if item.strip():
        e = b.achar(estoque, item)
        if not e:
            return Resultado(False, f"{item} não está no estoque.")
        msg = f"Tem {qtd_falada(e['quantidade'], e['unidade'])} de {e['nome']}"
        if e.get("minimo"):
            msg += f"; mínimo {qtd_falada(e['minimo'], e['unidade'])}"
        return Resultado(True, msg + ".", dados=e)
    if not estoque:
        return Resultado(True, "O estoque ainda está vazio.", dados=[])
    acabando = sorted((e for e in estoque if e.get("minimo") and e["quantidade"] <= e["minimo"]),
                      key=lambda e: e["quantidade"] / e["minimo"])
    if not acabando:
        return Resultado(True, "Nada abaixo do mínimo.", dados=[])
    partes = [f"{e['nome']} ({qtd_falada(e['quantidade'], e['unidade'])})" for e in acabando[:8]]
    extra = f" E mais {len(acabando) - 8}." if len(acabando) > 8 else ""
    plugin.mostrar("🛒 Acabando: " + ", ".join(e["nome"] for e in acabando))
    return Resultado(True, f"Acabando: {b.lista_falada(partes)}.{extra}", dados=acabando)


# ------------------------------------------------------------------ fichas técnicas

def custo_ficha(ficha: dict, estoque: list) -> tuple[float, list]:
    """(custo total da receita, ingredientes sem custo conhecido)."""
    total, sem = 0.0, []
    for ing in ficha["ingredientes"]:
        if ing.get("custo"):
            total += float(ing["custo"])
            continue
        est = b.achar(estoque, ing["nome"])
        q = converter(ing["quantidade"], ing["unidade"], est["unidade"]) if est else None
        if est and q is not None and est.get("custo_unitario"):
            total += q * est["custo_unitario"]
        else:
            sem.append(ing["nome"])
    return round(total, 4), sem


def preco_sugerido(custo_porcao: float, metodo: str, margem: float, markup: float) -> float:
    if metodo == "markup":
        return round(custo_porcao * markup, 2)
    margem = min(max(margem, 0), 95) / 100
    return round(custo_porcao / (1 - margem), 2)


@plugin.ferramenta(
    descricao=("Salva ou troca a ficha técnica de um prato: ingredientes com quantidade, "
               "unidade (g, kg, ml, l, un) e custo dessa quantidade (se não disser, uso o custo "
               "do estoque) e o rendimento em porções."),
    parametros={
        "prato": {"type": "string"},
        "rendimento": {"type": "number", "minimum": 1, "description": "Quantas porções a receita rende."},
        "ingredientes": {"type": "array", "items": {"type": "object", "properties": {
            "nome": {"type": "string"}, "quantidade": {"type": "number"},
            "unidade": {"type": "string", "enum": ["g", "kg", "ml", "l", "un"]},
            "custo": {"type": "number", "description": "Reais gastos nessa quantidade, se souber."}},
            "required": ["nome", "quantidade", "unidade"]}},
        "modo_de_preparo": {"type": "string"},
    },
    obrigatorios=["prato", "rendimento", "ingredientes"], nivel="avisa")
def restaurante_ficha_salvar(prato: str, rendimento: float, ingredientes: list,
                             modo_de_preparo: str = "") -> Resultado:
    lista = []
    for i in ingredientes or []:
        if not isinstance(i, dict) or not str(i.get("nome", "")).strip():
            continue
        un = ler_unidade(i.get("unidade", ""))
        try:
            q = float(i.get("quantidade") or 0)
        except (TypeError, ValueError):
            q = 0
        if not un or q <= 0:
            return Resultado(False, f"Faltou quantidade ou unidade certa de {i.get('nome')}.")
        lista.append({"nome": str(i["nome"]).strip(), "quantidade": q, "unidade": un,
                      "custo": float(i.get("custo") or 0)})
    if not prato.strip() or not lista:
        return Resultado(False, "Preciso do prato e dos ingredientes com quantidade.")
    if not rendimento or float(rendimento) <= 0:
        return Resultado(False, "Quantas porções a receita rende?")
    with banco.mudar() as d:
        d["fichas"] = [f for f in d["fichas"] if b.normal(f["prato"]) != b.normal(prato)]
        ficha = {"prato": prato.strip(), "rendimento": float(rendimento), "ingredientes": lista,
                 "preparo": modo_de_preparo.strip(), "atualizada": b.hoje().isoformat()}
        d["fichas"].append(ficha)
        total, sem = custo_ficha(ficha, d["estoque"])
    porcao = total / ficha["rendimento"]
    msg = (f"Ficha do {ficha['prato']} salva: {len(lista)} ingredientes, rende "
           f"{b.numero(ficha['rendimento'])} porções, custo de {b.reais(porcao)} por porção.")
    if sem:
        msg += f" Sem custo: {b.lista_falada(sem)}."
    return Resultado(True, msg, dados={"custo_total": total, "custo_porcao": round(porcao, 2), "sem_custo": sem})


@plugin.ferramenta(
    descricao=("Calcula o custo de um prato pela ficha técnica: custo da receita, custo por "
               "porção e preço de venda sugerido por margem ou markup (o configurado, ou o "
               "que disser agora). Sem prato, lista as fichas salvas."),
    parametros={"prato": {"type": "string"},
                "margem": {"type": "number", "minimum": 5, "maximum": 95, "description": "Margem em %, só desta vez."},
                "markup": {"type": "number", "minimum": 1, "maximum": 10, "description": "Markup, só desta vez."}})
def restaurante_ficha_custo(prato: str = "", margem: float = 0, markup: float = 0) -> Resultado:
    d = banco.ler()
    if not prato.strip():
        if not d["fichas"]:
            return Resultado(True, "Nenhuma ficha técnica salva ainda.", dados=[])
        nomes = sorted(f["prato"] for f in d["fichas"])
        return Resultado(True, f"Fichas: {b.lista_falada(nomes)}.", dados=nomes)
    ficha = b.achar(d["fichas"], prato, "prato")
    if not ficha:
        return Resultado(False, f"Não tenho ficha do {prato}.")
    total, sem = custo_ficha(ficha, d["estoque"])
    porcao = total / ficha["rendimento"]
    if markup:
        metodo, valor = "markup", float(markup)
    elif margem:
        metodo, valor = "margem", float(margem)
    else:
        metodo = plugin.configuracao("metodo", "margem")
        valor = _cfg_num("markup", 3.0) if metodo == "markup" else _cfg_num("margem", 70)
    preco = preco_sugerido(porcao, metodo, valor if metodo == "margem" else 0,
                           valor if metodo == "markup" else 0)
    como = f"markup {b.numero(valor, 2)}" if metodo == "markup" else f"margem de {b.numero(valor)}%"
    msg = (f"{ficha['prato']}: receita custa {b.reais(total)}, porção {b.reais(porcao)}. "
           f"Com {como}, preço sugerido {b.reais(preco)}.")
    if sem:
        msg += f" Faltou o custo de {b.lista_falada(sem)}, então o valor está baixo."
    msg += " " + AVISO_PRECO
    plugin.mostrar(f"🍲 {ficha['prato']}: porção {b.reais(porcao)} → {b.reais(preco)}")
    return Resultado(True, msg, dados={"custo_total": round(total, 2), "custo_porcao": round(porcao, 2),
                                       "preco": preco, "metodo": metodo, "sem_custo": sem})
