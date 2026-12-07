# SPDX-License-Identifier: MIT
"""Pacote Vendas e pequeno negócio: clientes, retornos (follow-up), vendas, meta do mês e
orçamentos numerados.

- Meta: quanto já vendeu no mês, quanto falta e a média por dia de venda que sobra (hoje
  conta; fins de semana conforme a configuração; feriados nacionais não contam).
- Orçamento: itens (quantidade x valor), desconto em % ou em reais, validade e número
  sequencial do ano (2026-001). Fica em .md na pasta de orçamentos. Aceito = vira venda.
- Tudo fica no PC, na pasta do plugin.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "vendas.json",
                {"clientes": [], "retornos": [], "vendas": [], "orcamentos": [],
                 "seq": 0, "seq_orcamento": {}, "aviso_em": ""})


# ------------------------------------------------------------------ ajudas

def achar_cliente(d, nome, criar=False):
    """Igual; senão o único que começa com o nome ('Maria' -> 'Maria Souza'); senão parecido."""
    alvo = b.normal(nome)
    if not alvo:
        return None
    iguais = [c for c in d["clientes"] if b.normal(c["nome"]) == alvo]
    if iguais:
        return iguais[0]
    comeca = [c for c in d["clientes"] if b.normal(c["nome"]).startswith(alvo + " ")]
    if len(comeca) == 1:
        return comeca[0]
    if not comeca and not criar:
        c = b.achar(d["clientes"], nome)
        if c:
            return c
    if not criar:
        return None
    c = {"id": banco.novo_id(d), "nome": nome.strip(), "notas": [], "desde": b.hoje().isoformat()}
    d["clientes"].append(c)
    return c


def dia_de_venda(d: date) -> bool:
    modo = plugin.configuracao("dias_trabalho", "seg_sex")
    limite = {"seg_sex": 5, "seg_sab": 6}.get(modo, 7)
    return d.weekday() < limite and d not in b.feriados_nacionais(d.year)


def vendas_do_mes(d, ano, mes):
    return [v for v in d["vendas"] if v["data"][:7] == f"{ano:04d}-{mes:02d}"]


def _valor(v) -> float | None:
    """350, '350,50', 'R$ 1.200,00' -> float."""
    try:
        if isinstance(v, str):
            t = v.replace("R$", "").strip()
            if "," in t:
                t = t.replace(".", "").replace(",", ".")
            elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):        # '1.200' = mil e duzentos
                t = t.replace(".", "")
            return round(float(t), 2)
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ clientes e retornos

@plugin.ferramenta(
    descricao=("Ficha de um cliente: quanto já comprou, última compra, orçamentos em aberto, "
               "próximo retorno e anotações. Com 'anotacao', guarda uma observação (o que ele "
               "procura, preferências). Não guarde telefone, documento nem endereço."),
    parametros={"cliente": {"type": "string"},
                "anotacao": {"type": "string", "description": "Observação para guardar na ficha."}},
    obrigatorios=["cliente"], nivel="avisa")
def vendas_cliente(cliente: str, anotacao: str = "") -> Resultado:
    with banco.mudar() as d:
        c = achar_cliente(d, cliente, criar=bool(anotacao.strip()))
        if not c:
            return Resultado(False, f"Não tenho o cliente {cliente}.")
        if anotacao.strip():
            c["notas"].append({"data": b.hoje().isoformat(), "texto": anotacao.strip()})
            return Resultado(True, f"Anotei na ficha de {c['nome']}.")
        compras = [v for v in d["vendas"] if v["cliente_id"] == c["id"]]
        abertos = [o for o in d["orcamentos"] if o["cliente_id"] == c["id"] and o["status"] == "aberto"]
        rets = sorted((r for r in d["retornos"] if r["cliente_id"] == c["id"] and not r["feito"]),
                      key=lambda r: r["data"])
    partes = [c["nome"] + ":"]
    if compras:
        ult = max(compras, key=lambda v: v["data"])
        partes.append(f"{len(compras)} {'compra' if len(compras) == 1 else 'compras'}, "
                      f"{b.reais(sum(v['valor'] for v in compras))} no total, a última "
                      f"{b.data_falada(date.fromisoformat(ult['data']))}.")
    else:
        partes.append("ainda não comprou.")
    if abertos:
        partes.append(f"Orçamento em aberto: {b.lista_falada(o['numero'] + ' de ' + b.reais(o['total']) for o in abertos)}.")
    if rets:
        partes.append(f"Retorno {b.data_falada(date.fromisoformat(rets[0]['data']))}: {rets[0]['assunto']}.")
    if c["notas"]:
        partes.append("Anotações: " + "; ".join(n["texto"] for n in c["notas"][-3:]) + ".")
    return Resultado(True, " ".join(partes), dados={"cliente": c["nome"], "compras": len(compras)})


@plugin.ferramenta(
    descricao=("Marca um retorno (follow-up) com um cliente numa data: ligar, mandar proposta, "
               "visitar. Com feito=true, dá baixa nos retornos abertos desse cliente (e, se vier "
               "data, já marca o próximo)."),
    parametros={"cliente": {"type": "string"},
                "data": {"type": "string", "description": "'amanhã', 'quinta', '15/12', 'daqui a 7 dias'."},
                "assunto": {"type": "string", "description": "Sobre o quê: 'proposta do sofá'."},
                "feito": {"type": "boolean"}},
    obrigatorios=["cliente"], nivel="avisa")
def vendas_retorno(cliente: str, data: str = "", assunto: str = "", feito: bool = False) -> Resultado:
    dia = b.ler_data(data) if data else None
    if data and not dia:
        return Resultado(False, "Não entendi a data do retorno.")
    if not feito and not dia:
        return Resultado(False, f"Para quando é o retorno com {cliente}?")
    msg = []
    with banco.mudar() as d:
        c = achar_cliente(d, cliente, criar=not feito)
        if not c:
            return Resultado(False, f"Não tenho o cliente {cliente}.")
        if feito:
            abertos = [r for r in d["retornos"] if r["cliente_id"] == c["id"] and not r["feito"]]
            for r in abertos:
                r["feito"] = True
            msg.append(f"Baixa em {len(abertos)} retorno{'s' if len(abertos) != 1 else ''} de {c['nome']}."
                       if abertos else f"{c['nome']} não tinha retorno aberto.")
        if dia:
            d["retornos"].append({"id": banco.novo_id(d), "cliente_id": c["id"], "cliente": c["nome"],
                                  "data": dia.isoformat(), "assunto": assunto.strip() or "retorno",
                                  "feito": False})
            msg.append(f"Retorno com {c['nome']} {b.data_falada(dia)}"
                       + (f": {assunto.strip()}." if assunto.strip() else "."))
    return Resultado(True, " ".join(msg))


@plugin.ferramenta(
    descricao=("Lista os retornos (follow-ups) que vencem hoje e os atrasados; com 'dias', "
               "também os dos próximos dias. Use para 'quem eu tenho que ligar hoje?'."),
    parametros={"dias": {"type": "integer", "minimum": 0, "maximum": 60}})
def vendas_retornos(dias: int = 0) -> Resultado:
    hj = b.hoje()
    ate = hj + timedelta(days=int(dias or 0))
    abertos = sorted((r for r in banco.ler()["retornos"]
                      if not r["feito"] and date.fromisoformat(r["data"]) <= ate),
                     key=lambda r: r["data"])
    if not abertos:
        return Resultado(True, "Nenhum retorno para hoje." if not dias
                         else f"Nenhum retorno nos próximos {dias} dias.")
    partes = []
    for r in abertos[:8]:
        dt = date.fromisoformat(r["data"])
        quando = "ATRASADO desde " + b.data_falada(dt) if dt < hj else b.data_falada(dt)
        partes.append(f"{r['cliente']} ({r['assunto']}), {quando}")
    extra = f" e mais {len(abertos) - 8}" if len(abertos) > 8 else ""
    return Resultado(True, f"{len(abertos)} retorno{'s' if len(abertos) > 1 else ''}: "
                     + "; ".join(partes) + extra + ".", dados=[r["cliente"] for r in abertos])


# ------------------------------------------------------------------ vendas e meta

def _registrar(d, c, total, descricao, dia, orcamento=""):
    d["vendas"].append({"id": banco.novo_id(d), "cliente_id": c["id"] if c else 0,
                        "cliente": c["nome"] if c else "", "valor": round(total, 2),
                        "descricao": descricao, "data": dia.isoformat(), "orcamento": orcamento})


@plugin.ferramenta(
    descricao="Registra uma venda feita: valor, cliente (opcional), o que vendeu e o dia (padrão hoje).",
    parametros={"valor": {"type": "number", "description": "Total da venda em reais."},
                "cliente": {"type": "string"}, "descricao": {"type": "string"},
                "data": {"type": "string"}},
    obrigatorios=["valor"], nivel="avisa")
def vendas_registrar(valor, cliente: str = "", descricao: str = "", data: str = "hoje") -> Resultado:
    v = _valor(valor)
    if v is None or v <= 0:
        return Resultado(False, "Qual foi o valor da venda?")
    dia = b.ler_data(data or "hoje")
    if not dia:
        return Resultado(False, "Não entendi o dia da venda.")
    with banco.mudar() as d:
        c = achar_cliente(d, cliente, criar=True) if cliente.strip() else None
        _registrar(d, c, v, descricao.strip(), dia)
        mes = sum(x["valor"] for x in vendas_do_mes(d, dia.year, dia.month))
    msg = f"Venda de {b.reais(v)}" + (f" para {c['nome']}" if c else "") + " registrada."
    msg += f" No mês: {b.reais(mes)}."
    return Resultado(True, msg, dados={"valor": v, "total_mes": round(mes, 2)})



def calcular_meta(meta: float, vendido: float, hj: date) -> dict:
    ultimo = date(hj.year, hj.month, calendar.monthrange(hj.year, hj.month)[1])
    dias = [hj + timedelta(days=i) for i in range((ultimo - hj).days + 1)]
    restantes = sum(1 for x in dias if dia_de_venda(x))
    falta = max(0.0, meta - vendido)
    return {"meta": meta, "vendido": round(vendido, 2), "falta": round(falta, 2),
            "dias_restantes": restantes,
            "por_dia": round(falta / restantes, 2) if restantes and falta else 0.0,
            "porcentagem": round(100 * vendido / meta, 1) if meta else 0.0}


@plugin.ferramenta(
    descricao=("Diz quanto vendeu no mês, quanto falta para a meta e quanto precisa vender por "
               "dia de venda que sobra (hoje conta). Também quantas vendas e o ticket médio."),
    parametros={"meta": {"type": "number", "description": "Só se disser outra meta agora; o padrão é a configurada."}})
def vendas_meta(meta: float = 0) -> Resultado:
    hj = b.hoje()
    do_mes = vendas_do_mes(banco.ler(), hj.year, hj.month)
    vendido = sum(v["valor"] for v in do_mes)
    meta = float(meta or plugin.configuracao("meta_mensal", 0) or 0)
    msg = f"Este mês: {b.reais(vendido)} em {len(do_mes)} {'venda' if len(do_mes) == 1 else 'vendas'}"
    if do_mes:
        msg += f", ticket médio de {b.reais(vendido / len(do_mes))}"
    msg += "."
    if not meta:
        return Resultado(True, msg + " Você não tem meta configurada.", dados={"vendido": vendido})
    c = calcular_meta(meta, vendido, hj)
    if not c["falta"]:
        msg += f" Meta de {b.reais(meta)} batida, {b.numero(c['porcentagem'])}%!"
    elif c["dias_restantes"]:
        msg += (f" Faltam {b.reais(c['falta'])} para a meta de {b.reais(meta)}: "
                f"{b.reais(c['por_dia'])} por dia nos {c['dias_restantes']} dias de venda que sobram.")
    else:
        msg += f" Faltaram {b.reais(c['falta'])} para a meta de {b.reais(meta)}, e não sobra dia de venda no mês."
    return Resultado(True, msg, dados=c)


# ------------------------------------------------------------------ orçamentos

@plugin.ferramenta(
    descricao=("Faz um orçamento/proposta numerado para um cliente: itens com quantidade e valor "
               "unitário, desconto em % ou em reais, validade em dias. Salva em arquivo .md e "
               "diz o total."),
    parametros={"cliente": {"type": "string"},
                "itens": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"descricao": {"type": "string"}, "quantidade": {"type": "number"},
                                   "valor_unitario": {"type": "number"}},
                    "required": ["descricao", "valor_unitario"]}},
                "desconto_porcentagem": {"type": "number", "minimum": 0, "maximum": 100},
                "desconto_reais": {"type": "number", "minimum": 0},
                "validade_dias": {"type": "integer", "minimum": 1, "maximum": 365},
                "observacoes": {"type": "string"}},
    obrigatorios=["cliente", "itens"], nivel="avisa")
def vendas_orcamento(cliente: str, itens, desconto_porcentagem: float = 0, desconto_reais: float = 0,
                     validade_dias: int = 0, observacoes: str = "") -> Resultado:
    linhas = []
    for i, it in enumerate(itens or [], 1):
        if not isinstance(it, dict) or not str(it.get("descricao", "")).strip():
            return Resultado(False, f"O item {i} está sem descrição.")
        q, u = _valor(it.get("quantidade", 1) or 1), _valor(it.get("valor_unitario"))
        if q is None or q <= 0 or u is None or u < 0:
            return Resultado(False, f"Confira a quantidade e o valor de {it['descricao']}.")
        linhas.append((str(it["descricao"]).strip(), q, u, round(q * u, 2)))
    if not linhas:
        return Resultado(False, "O orçamento precisa de pelo menos um item.")
    subtotal = round(sum(x[3] for x in linhas), 2)
    desconto = round(subtotal * float(desconto_porcentagem or 0) / 100 + float(desconto_reais or 0), 2)
    if desconto > subtotal:
        return Resultado(False, f"O desconto de {b.reais(desconto)} passa do subtotal de {b.reais(subtotal)}.")
    total = round(subtotal - desconto, 2)
    hj = b.hoje()
    validade = hj + timedelta(days=int(validade_dias or plugin.configuracao("validade_orcamento", 7) or 7))
    with banco.mudar() as d:
        c = achar_cliente(d, cliente, criar=True)
        seq = int(d["seq_orcamento"].get(str(hj.year), 0)) + 1
        d["seq_orcamento"][str(hj.year)] = seq
        numero = f"{hj.year}-{seq:03d}"
        empresa = plugin.configuracao("empresa", "") or ""
        md = [f"# Orçamento nº {numero}", ""]
        if empresa:
            md.append(f"**{empresa}**  ")
        md += [f"**Cliente:** {c['nome']}  ", f"**Data:** {b.data_curta(hj)}  ",
               f"**Válido até:** {b.data_curta(validade)}", "",
               "| Item | Qtd. | Valor unitário | Total |", "|---|---:|---:|---:|"]
        md += [f"| {n.replace('|', '/')} | {b.numero(q, 2)} | {b.reais(u)} | {b.reais(t)} |" for n, q, u, t in linhas]
        md += ["", f"**Subtotal:** {b.reais(subtotal)}  "]
        if desconto:
            pct = f" ({b.numero(desconto_porcentagem, 2)}%)" if desconto_porcentagem and not desconto_reais else ""
            md.append(f"**Desconto{pct}:** -{b.reais(desconto)}  ")
        md += [f"**Total:** {b.reais(total)}", ""]
        cond = plugin.configuracao("condicoes", "") or ""
        if observacoes.strip():
            md += [f"**Observações:** {observacoes.strip()}", ""]
        if cond:
            md += [f"**Condições:** {cond}", ""]
        destino = b.salvar_texto(plugin.pasta / "orcamentos", f"orcamento {numero} {c['nome']}", "\n".join(md))
        d["orcamentos"].append({"numero": numero, "cliente_id": c["id"], "cliente": c["nome"],
                                "itens": [list(x) for x in linhas], "subtotal": subtotal,
                                "desconto": desconto, "total": total, "data": hj.isoformat(),
                                "validade": validade.isoformat(), "status": "aberto",
                                "arquivo": str(destino)})
    plugin.mostrar(f"🧾 {destino}")
    msg = f"Orçamento {numero} para {c['nome']}: {b.reais(total)}"
    if desconto:
        msg += f", já com {b.reais(desconto)} de desconto"
    msg += f". Vale até {b.data_falada(validade)}."
    return Resultado(True, msg, dados={"numero": numero, "subtotal": subtotal, "desconto": desconto,
                                       "total": total, "arquivo": str(destino)})


@plugin.ferramenta(
    descricao=("Marca um orçamento como aceito pelo cliente: ele vira uma venda registrada hoje. "
               "Diga o número (2026-001) ou o cliente (pega o último orçamento aberto dele)."),
    parametros={"numero": {"type": "string"}, "cliente": {"type": "string"}},
    nivel="avisa")
def vendas_orcamento_aceito(numero: str = "", cliente: str = "") -> Resultado:
    hj = b.hoje()
    with banco.mudar() as d:
        abertos = [o for o in d["orcamentos"] if o["status"] == "aberto"]
        o = None
        if numero.strip():
            alvo = numero.strip().lstrip("nº").strip()
            o = next((x for x in abertos if x["numero"] == alvo or x["numero"].endswith("-" + alvo.zfill(3))), None)
        elif cliente.strip():
            c = achar_cliente(d, cliente)
            dele = [x for x in abertos if c and x["cliente_id"] == c["id"]]
            o = dele[-1] if dele else None
        if not o:
            if not abertos:
                return Resultado(False, "Não tem orçamento em aberto.")
            return Resultado(False, "Não achei esse orçamento em aberto. Abertos: "
                             + b.lista_falada(f"{x['numero']} de {x['cliente']}" for x in abertos[-4:]) + ".")
        o["status"] = "aceito"
        o["aceito_em"] = hj.isoformat()
        c = next(x for x in d["clientes"] if x["id"] == o["cliente_id"])
        _registrar(d, c, o["total"], f"orçamento {o['numero']}", hj, orcamento=o["numero"])
        mes = sum(x["valor"] for x in vendas_do_mes(d, hj.year, hj.month))
    aviso = " Ele já tinha vencido; confira os preços." if o["validade"] < hj.isoformat() else ""
    return Resultado(True, f"Orçamento {o['numero']} de {o['cliente']} aceito: venda de "
                     f"{b.reais(o['total'])} registrada. No mês: {b.reais(mes)}.{aviso}",
                     dados={"numero": o["numero"], "total": o["total"]})


# ------------------------------------------------------------------ aviso do dia

@plugin.ao("acordou")
def aviso_do_dia(**_):
    """Uma vez por dia, na ilha (sem falar): retornos de hoje e atrasados."""
    if not plugin.configuracao("avisar_retornos", True):
        return
    hj = b.hoje()
    with banco.mudar() as d:
        if d.get("aviso_em") == hj.isoformat():
            return
        d["aviso_em"] = hj.isoformat()
        hoje_ = [r["cliente"] for r in d["retornos"] if not r["feito"] and r["data"] <= hj.isoformat()]
    if hoje_:
        plugin.mostrar("📞 Retornos de hoje: " + ", ".join(hoje_[:4])
                       + (f" e mais {len(hoje_) - 4}" if len(hoje_) > 4 else ""))
