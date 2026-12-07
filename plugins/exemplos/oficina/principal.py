# SPDX-License-Identifier: MIT
"""Pacote Oficina e técnicos: ordens de serviço, peças em estoque e revisões.

- Ordem de serviço (OS) numerada: cliente, veículo ou equipamento, defeito relatado e status
  (aberta, orçamento, aprovada, em serviço, pronta, entregue). Serviços/mão de obra e peças com
  valor; o total sai sozinho. A OS vira um .md para imprimir.
- Estoque simples: quantidade, mínimo e preço de cada peça. Peça usada numa OS sai do estoque.
- Revisões e retornos: ao entregar, marca a próxima revisão por data; o Atlas diz o que vence.
- Tudo fica no PC, na pasta do plugin.
"""
from __future__ import annotations

from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "oficina.json",
                {"ordens": [], "pecas": [], "revisoes": [], "seq": 0, "seq_rev": 0})

STATUS = {"aberta": "aberta", "orcamento": "em orçamento", "aprovada": "aprovada",
          "em_servico": "em serviço", "pronta": "pronta", "entregue": "entregue"}
ORDEM_STATUS = list(STATUS)


def _status(texto: str) -> str | None:
    t = b.normal(texto).replace(" ", "_").replace("-", "_")
    t = {"orcamento": "orcamento", "em_orcamento": "orcamento", "servico": "em_servico",
         "fazendo": "em_servico", "consertando": "em_servico", "pronto": "pronta",
         "entregar": "entregue", "entregou": "entregue", "aprovado": "aprovada",
         "aberto": "aberta", "abertas": "aberta", "prontas": "pronta"}.get(t, t)
    return t if t in STATUS else None


def total(os: dict) -> tuple[float, float, float]:
    """(serviços, peças, total)."""
    serv = sum(i["qtd"] * i["valor"] for i in os["itens"] if i["tipo"] == "servico")
    pecas = sum(i["qtd"] * i["valor"] for i in os["itens"] if i["tipo"] == "peca")
    return round(serv, 2), round(pecas, 2), round(serv + pecas, 2)


_ENCHIMENTO = {"os", "a", "da", "do", "ordem", "de", "servico", "numero", "n", "no", "num"}


def achar_os(d: dict, ref) -> dict | None:
    """Pelo número ('3', 'OS 3', 'número 3') ou pelo cliente/veículo (a mais recente)."""
    t = b.normal(ref).replace("º", "")
    palavras = t.split()
    nums = [w for w in palavras if w.isdigit()]
    if len(nums) == 1 and all(w.isdigit() or w in _ENCHIMENTO for w in palavras):
        return next((o for o in d["ordens"] if o["id"] == int(nums[0])), None)
    abertas = [o for o in reversed(d["ordens"]) if o["status"] != "entregue"]
    for grupo in (abertas, list(reversed(d["ordens"]))):
        o = b.achar(grupo, t, "cliente") or b.achar(grupo, t, "item")
        if o:
            return o
    return None


def _nao_achei(ref) -> Resultado:
    return Resultado(False, f"Não achei a OS {ref}. Diga o número ou o nome do cliente.")


# ------------------------------------------------------------------ ordens de serviço

@plugin.ferramenta(
    descricao=("Abre uma ordem de serviço (OS) numerada na oficina: cliente, veículo ou "
               "equipamento (modelo, placa, número de série) e o defeito que o cliente relatou. "
               "Use para 'abre uma OS', 'chegou o carro do fulano', 'deu entrada a geladeira da cliente'."),
    parametros={"cliente": {"type": "string"},
                "item": {"type": "string", "description": "Veículo ou equipamento: 'Gol 2015 placa ABC1D23', 'notebook Dell'."},
                "defeito": {"type": "string", "description": "O que o cliente relatou."},
                "telefone": {"type": "string", "description": "Contato do cliente (fica só no PC)."},
                "km": {"type": "string", "description": "Quilometragem ou horas de uso na entrada, se houver."}},
    obrigatorios=["cliente", "item"])
def oficina_os_abrir(cliente: str, item: str, defeito: str = "", telefone: str = "",
                     km: str = "") -> Resultado:
    if not cliente.strip() or not item.strip():
        return Resultado(False, "Preciso do cliente e do veículo ou equipamento.")
    hj = b.hoje().isoformat()
    with banco.mudar() as d:
        n = banco.novo_id(d)
        d["ordens"].append({"id": n, "cliente": cliente.strip(), "item": item.strip(),
                            "defeito": defeito.strip(), "telefone": telefone.strip(),
                            "km": km.strip(), "status": "aberta", "abertura": hj,
                            "itens": [], "historico": [[hj, "aberta"]]})
    plugin.mostrar(f"🔧 OS {n}: {cliente.strip()} – {item.strip()}")
    return Resultado(True, f"OS número {n} aberta para {cliente.strip()}, {item.strip()}.",
                     dados={"os": n})


@plugin.ferramenta(
    descricao=("Coloca (ou tira) um serviço/mão de obra ou uma peça numa OS, com valor unitário "
               "e quantidade, e diz o total da OS. Peça que existe no estoque sai do estoque e, "
               "sem valor dito, usa o preço cadastrado."),
    parametros={"os": {"type": "string", "description": "Número da OS ou nome do cliente."},
                "tipo": {"type": "string", "enum": ["servico", "peca"]},
                "descricao": {"type": "string"},
                "valor": {"type": "number", "description": "Valor unitário em reais."},
                "quantidade": {"type": "number", "minimum": 0},
                "remover": {"type": "boolean", "description": "True para tirar este item da OS."}},
    obrigatorios=["os", "tipo", "descricao"])
def oficina_os_item(os: str, tipo: str, descricao: str, valor: float | None = None,
                    quantidade: float = 1, remover: bool = False) -> Resultado:
    tipo = "peca" if b.normal(tipo).startswith("pec") else "servico"
    aviso = ""
    with banco.mudar() as d:
        o = achar_os(d, os)
        if not o:
            return _nao_achei(os)
        if o["status"] == "entregue":
            return Resultado(False, f"A OS {o['id']} já foi entregue. Abra outra se voltou.")
        if remover:
            it = b.achar(o["itens"], descricao, "descricao")
            if not it:
                return Resultado(False, f"Não achei {descricao} na OS {o['id']}.")
            o["itens"].remove(it)
            peca = b.achar(d["pecas"], it["descricao"]) if it["tipo"] == "peca" and it.get("estoque") else None
            if peca:
                peca["qtd"] = round(peca["qtd"] + it["qtd"], 3)
            feito = f"Tirei {it['descricao']} da OS {o['id']}."
        else:
            qtd = float(quantidade or 1)
            peca = b.achar(d["pecas"], descricao) if tipo == "peca" else None
            if valor is None:
                if not peca or not peca.get("preco"):
                    return Resultado(False, f"Quanto custa {descricao}?")
                valor = peca["preco"]
            novo = {"tipo": tipo, "descricao": (peca["nome"] if peca else descricao.strip()),
                    "qtd": qtd, "valor": round(float(valor), 2)}
            if peca:
                novo["estoque"] = True
                peca["qtd"] = round(peca["qtd"] - qtd, 3)
                if peca["qtd"] < 0:
                    aviso = f" O estoque de {peca['nome']} ficou negativo, confira."
                elif peca["qtd"] <= peca.get("minimo", 0):
                    aviso = f" Atenção: {peca['nome']} chegou no mínimo, sobram {b.numero(peca['qtd'])}."
            o["itens"].append(novo)
            qt = f"{b.numero(qtd)} " if qtd != 1 else ""
            feito = f"Coloquei {qt}{novo['descricao']} de {b.reais(novo['valor'])} na OS {o['id']}."
        _, _, t = total(o)
    return Resultado(True, f"{feito} Total: {b.reais(t)}.{aviso}", dados={"os": o["id"], "total": t})


@plugin.ferramenta(
    descricao=("Muda o status de uma OS: aberta, orcamento, aprovada (cliente aprovou o "
               "orçamento), em_servico, pronta ou entregue. Ao entregar, marca a próxima "
               "revisão/retorno (data dita ou o prazo padrão)."),
    parametros={"os": {"type": "string", "description": "Número da OS ou nome do cliente."},
                "status": {"type": "string", "enum": ORDEM_STATUS},
                "proxima_revisao": {"type": "string", "description": "Ao entregar: data da próxima revisão ('15/06', 'daqui a 90 dias')."},
                "revisao_o_que": {"type": "string", "description": "O que revisar: troca de óleo, limpeza do ar..."}},
    obrigatorios=["os", "status"], nivel="avisa")
def oficina_os_status(os: str, status: str, proxima_revisao: str = "",
                      revisao_o_que: str = "") -> Resultado:
    st = _status(status)
    if not st:
        return Resultado(False, "Os status são: aberta, orçamento, aprovada, em serviço, pronta e entregue.")
    rev = None
    if proxima_revisao:
        rev = b.ler_data(proxima_revisao)
        if not rev:
            return Resultado(False, "Não entendi a data da próxima revisão.")
    hj = b.hoje()
    with banco.mudar() as d:
        o = achar_os(d, os)
        if not o:
            return _nao_achei(os)
        o["status"] = st
        o["historico"].append([hj.isoformat(), st])
        _, _, t = total(o)
        msg = f"OS {o['id']} de {o['cliente']} agora está {STATUS[st]}."
        if st in ("orcamento", "pronta") and t:
            msg += f" Total: {b.reais(t)}."
        if st == "entregue":
            o["entrega"] = hj.isoformat()
            dias = int(plugin.configuracao("revisao_dias", 180) or 0)
            if not rev and dias:
                rev = hj + timedelta(days=dias)
            if rev:
                d["revisoes"].append({"id": banco.novo_id(d, "seq_rev"), "cliente": o["cliente"],
                                      "item": o["item"], "telefone": o.get("telefone", ""),
                                      "o_que": revisao_o_que.strip() or "revisão",
                                      "data": rev.isoformat(), "feita": False, "os": o["id"]})
                msg += f" Próxima revisão {b.data_falada(rev)}."
    return Resultado(True, msg, dados={"os": o["id"], "status": st, "total": t})


@plugin.ferramenta(
    descricao=("Lista as ordens de serviço: por status (ex.: as prontas para entregar, as em "
               "serviço, as que esperam aprovação), de um cliente, ou um resumo de quantas há "
               "em cada status. Também diz o total de uma OS."),
    parametros={"status": {"type": "string", "enum": ORDEM_STATUS},
                "cliente": {"type": "string", "description": "Nome do cliente ou número da OS."}})
def oficina_os_listar(status: str = "", cliente: str = "") -> Resultado:
    d = banco.ler()
    if cliente:
        o = achar_os(d, cliente)
        if not o:
            return _nao_achei(cliente)
        s, p, t = total(o)
        msg = (f"OS {o['id']}, {o['cliente']}, {o['item']}: {STATUS[o['status']]}. "
               f"Serviços {b.reais(s)}, peças {b.reais(p)}, total {b.reais(t)}.")
        return Resultado(True, msg, dados=o)
    st = _status(status) if status else None
    if status and not st:
        return Resultado(False, "Os status são: aberta, orçamento, aprovada, em serviço, pronta e entregue.")
    if st:
        achadas = [o for o in d["ordens"] if o["status"] == st]
        if not achadas:
            return Resultado(True, f"Nenhuma OS {STATUS[st]}.")
        partes = [f"{o['id']} de {o['cliente']} ({o['item']})" for o in achadas[:8]]
        extra = f" e mais {len(achadas) - 8}" if len(achadas) > 8 else ""
        return Resultado(True, f"{len(achadas)} {STATUS[st]}: " + "; ".join(partes) + extra + ".",
                         dados=[o["id"] for o in achadas])
    contagem = {}
    for o in d["ordens"]:
        if o["status"] != "entregue":
            contagem[o["status"]] = contagem.get(o["status"], 0) + 1
    if not contagem:
        return Resultado(True, "Nenhuma OS em andamento.")
    partes = [f"{n} {STATUS[s]}" for s in ORDEM_STATUS if (n := contagem.get(s))]
    return Resultado(True, "Em andamento: " + b.lista_falada(partes) + ".", dados=contagem)


@plugin.ferramenta(
    descricao="Salva a OS num arquivo .md pronto para imprimir ou mandar ao cliente (orçamento, recibo).",
    parametros={"os": {"type": "string", "description": "Número da OS ou nome do cliente."}},
    obrigatorios=["os"])
def oficina_os_imprimir(os: str) -> Resultado:
    o = achar_os(banco.ler(), os)
    if not o:
        return _nao_achei(os)
    s, p, t = total(o)
    nome = plugin.configuracao("oficina", "") or "Oficina"
    linhas = [f"# {nome}"]
    if plugin.configuracao("contato", ""):
        linhas.append(plugin.configuracao("contato", ""))
    linhas += ["", f"## Ordem de serviço nº {o['id']:04d}", "",
               f"- **Cliente:** {o['cliente']}" + (f" – {o['telefone']}" if o.get("telefone") else ""),
               f"- **Veículo/equipamento:** {o['item']}" + (f" – {o['km']}" if o.get("km") else ""),
               f"- **Entrada:** {b.data_curta(date.fromisoformat(o['abertura']))}",
               f"- **Status:** {STATUS[o['status']]}",
               f"- **Defeito relatado:** {o['defeito'] or '-'}", "",
               "| Tipo | Descrição | Qtd | Unitário | Subtotal |",
               "|---|---|---:|---:|---:|"]
    for i in o["itens"]:
        linhas.append(f"| {'Serviço' if i['tipo'] == 'servico' else 'Peça'} | {i['descricao']} | "
                      f"{b.numero(i['qtd'], 2)} | {b.reais(i['valor'])} | {b.reais(i['qtd'] * i['valor'])} |")
    linhas += ["", f"- Serviços: {b.reais(s)}", f"- Peças: {b.reais(p)}", f"- **Total: {b.reais(t)}**", "",
               plugin.configuracao("garantia", "") or "", "",
               "Assinatura do cliente: ______________________________", ""]
    destino = b.salvar_texto(plugin.pasta / "ordens", f"OS {o['id']:04d} {o['cliente']}", "\n".join(linhas))
    plugin.mostrar(f"📄 {destino}")
    return Resultado(True, f"OS {o['id']} salva para imprimir, total {b.reais(t)}. Está na pasta ordens do Atlas.",
                     dados={"arquivo": str(destino)})


# ------------------------------------------------------------------ estoque

@plugin.ferramenta(
    descricao=("Estoque de peças da oficina: 'ver' (sem peça = o que está abaixo do mínimo; com "
               "peça = quanto tem), 'entrada' (chegou peça, pode dizer preço e mínimo), 'saida' "
               "(usou sem OS) ou 'ajustar' (contou e corrigiu a quantidade)."),
    parametros={"acao": {"type": "string", "enum": ["ver", "entrada", "saida", "ajustar"]},
                "peca": {"type": "string"},
                "quantidade": {"type": "number", "minimum": 0},
                "minimo": {"type": "number", "minimum": 0},
                "preco": {"type": "number", "description": "Preço de venda unitário em reais."}},
    obrigatorios=["acao"])
def oficina_estoque(acao: str, peca: str = "", quantidade: float | None = None,
                    minimo: float | None = None, preco: float | None = None) -> Resultado:
    if acao == "ver":
        d = banco.ler()
        if peca:
            p = b.achar(d["pecas"], peca)
            if not p:
                return Resultado(True, f"Não tem {peca} no estoque.")
            return Resultado(True, f"{p['nome']}: {b.numero(p['qtd'])} no estoque, mínimo {b.numero(p.get('minimo', 0))}"
                             + (f", {b.reais(p['preco'])} cada" if p.get("preco") else "") + ".", dados=p)
        faltando = [p for p in d["pecas"] if p["qtd"] <= p.get("minimo", 0)]
        if not d["pecas"]:
            return Resultado(True, "O estoque ainda está vazio.")
        if not faltando:
            return Resultado(True, f"Tudo acima do mínimo, {len(d['pecas'])} peças cadastradas.")
        partes = [f"{p['nome']} ({b.numero(p['qtd'])} de mínimo {b.numero(p.get('minimo', 0))})" for p in faltando[:8]]
        return Resultado(True, "Comprar: " + "; ".join(partes) + ".", dados=[p["nome"] for p in faltando])
    if not peca.strip():
        return Resultado(False, "Qual peça?")
    if acao in ("entrada", "saida", "ajustar") and quantidade is None and minimo is None and preco is None:
        return Resultado(False, "Quantas?")
    with banco.mudar() as d:
        p = b.achar(d["pecas"], peca)
        if not p:
            if acao == "saida":
                return Resultado(False, f"Não tem {peca} no estoque.")
            p = {"nome": peca.strip(), "qtd": 0, "minimo": 0, "preco": 0}
            d["pecas"].append(p)
        q = float(quantidade or 0)
        if acao == "entrada":
            p["qtd"] = round(p["qtd"] + q, 3)
        elif acao == "saida":
            p["qtd"] = round(p["qtd"] - q, 3)
        elif quantidade is not None:
            p["qtd"] = round(q, 3)
        if minimo is not None:
            p["minimo"] = float(minimo)
        if preco is not None:
            p["preco"] = round(float(preco), 2)
    msg = f"{p['nome']}: {b.numero(p['qtd'])} no estoque."
    if p["qtd"] <= p.get("minimo", 0):
        msg += f" Está no mínimo ou abaixo ({b.numero(p.get('minimo', 0))})."
    return Resultado(True, msg, dados=p)


# ------------------------------------------------------------------ revisões e retornos

@plugin.ferramenta(
    descricao=("Revisões preventivas e retornos de clientes: 'vencendo' diz o que vence nos "
               "próximos dias (e o que já passou), 'marcar' agenda uma revisão por data para um "
               "cliente e 'feita' dá baixa."),
    parametros={"acao": {"type": "string", "enum": ["vencendo", "marcar", "feita"]},
                "cliente": {"type": "string"},
                "item": {"type": "string", "description": "Veículo ou equipamento."},
                "o_que": {"type": "string", "description": "Troca de óleo, revisão dos 20 mil, limpeza..."},
                "data": {"type": "string", "description": "Quando: '15/06', 'daqui a 180 dias', 'sexta'."},
                "dias": {"type": "integer", "minimum": 1, "maximum": 365, "description": "Janela do 'vencendo' (padrão 30)."}},
    obrigatorios=["acao"])
def oficina_revisoes(acao: str, cliente: str = "", item: str = "", o_que: str = "",
                     data: str = "", dias: int = 30) -> Resultado:
    hj = b.hoje()
    if acao == "marcar":
        quando = b.ler_data(data)
        if not cliente.strip() or not quando:
            return Resultado(False, "Preciso do cliente e da data da revisão.")
        with banco.mudar() as d:
            d["revisoes"].append({"id": banco.novo_id(d, "seq_rev"), "cliente": cliente.strip(),
                                  "item": item.strip(), "o_que": o_que.strip() or "revisão",
                                  "data": quando.isoformat(), "feita": False})
        return Resultado(True, f"Revisão de {cliente.strip()} marcada para {b.data_falada(quando)}.")
    if acao == "feita":
        with banco.mudar() as d:
            pend = [r for r in d["revisoes"] if not r["feita"]]
            r = b.achar(pend, cliente, "cliente") or b.achar(pend, item or cliente, "item")
            if not r:
                return Resultado(False, f"Não achei revisão pendente de {cliente or item}.")
            r["feita"] = True
        return Resultado(True, f"Baixa dada na {r['o_que']} de {r['cliente']}.")
    ate = hj + timedelta(days=int(dias or 30))
    pend = sorted((r for r in banco.ler()["revisoes"] if not r["feita"]
                   and date.fromisoformat(r["data"]) <= ate), key=lambda r: r["data"])
    if cliente:
        pend = [r for r in pend if b.normal(cliente) in b.normal(r["cliente"])]
    if not pend:
        return Resultado(True, f"Nenhuma revisão vence nos próximos {dias} dias.")
    partes = []
    for r in pend[:6]:
        v = date.fromisoformat(r["data"])
        quando = ("ATRASADA desde " if v < hj else "") + b.data_falada(v)
        partes.append(f"{r['o_que']} de {r['cliente']}" + (f" ({r['item']})" if r.get("item") else "") + f": {quando}")
    extra = f" e mais {len(pend) - 6}" if len(pend) > 6 else ""
    return Resultado(True, "; ".join(partes) + extra + ".", dados=pend)
