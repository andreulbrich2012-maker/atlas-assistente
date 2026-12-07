# SPDX-License-Identifier: MIT
"""Pacote Contador: calendário de obrigações com dia útil, clientes, checklist do mês, notas
fiscais e alerta do limite do MEI.

- As obrigações ficam em obrigacoes.toml (fácil de editar; uma cópia na pasta de dados do
  plugin tem prioridade). Dia sem expediente: prorroga ou antecipa conforme cada obrigação,
  com os feriados nacionais e os locais configurados. Sempre: "confira na Receita".
- Não guarda CNPJ/CPF nem senhas: só nome, regime e se tem funcionários.
- Não substitui o trabalho e a conferência do(a) contador(a).
"""
from __future__ import annotations

import calendar
import re
import tomllib
from datetime import date, timedelta
from pathlib import Path

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "contador.json",
                {"clientes": [], "entregas": [], "notas": [], "alertas_mei": [], "seq": 0})

REGIMES = {"mei": "MEI", "simples": "Simples Nacional", "presumido": "Lucro Presumido",
           "real": "Lucro Real"}
CONFIRA = "Confira na Receita."


# ------------------------------------------------------------------ obrigações

def obrigacoes() -> list[dict]:
    for arq in (plugin.pasta / "obrigacoes.toml", Path(__file__).with_name("obrigacoes.toml")):
        try:
            return tomllib.loads(arq.read_text(encoding="utf-8")).get("obrigacao", [])
        except (OSError, tomllib.TOMLDecodeError):
            continue
    return []


def feriados(ano: int) -> dict:
    f = b.feriados_nacionais(ano)
    f.update(b.ler_feriados_extras(plugin.configuracao("feriados_locais", ""), ano))
    return f


def vencimento(o: dict, ano: int, mes: int) -> date | None:
    """Data do vencimento já com a regra de dia útil. None se não vale neste mês."""
    if o.get("meses") and mes not in o["meses"]:
        return None
    if o.get("dia_util"):
        return b.somar_dias_uteis(date(ano, mes, 1) - timedelta(days=1), int(o["dia_util"]), feriados)
    ultimo = calendar.monthrange(ano, mes)[1]
    d = date(ano, mes, min(int(o.get("dia", ultimo)), ultimo))
    ajuste = o.get("ajuste", "nenhum")
    if ajuste == "prorroga":
        d = b.proximo_dia_util(d, feriados)
    elif ajuste == "antecipa":
        d = b.proximo_dia_util(d, feriados, para_tras=True)
    return d


def ler_mes(texto: str) -> tuple[int, int] | None:
    hj = b.hoje()
    t = b.normal(texto)
    if t in ("", "este mes", "esse mes", "mes atual", "agora"):
        return hj.year, hj.month
    if t in ("proximo mes", "mes que vem"):
        return (hj.year + 1, 1) if hj.month == 12 else (hj.year, hj.month + 1)
    if t in ("mes passado",):
        return (hj.year - 1, 12) if hj.month == 1 else (hj.year, hj.month - 1)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", t)
    if m:
        a, mm = int(m.group(1)), int(m.group(2))
        return (a, mm) if 1 <= mm <= 12 else None
    m = re.fullmatch(r"(\d{1,2})/(\d{2,4})", t)
    if m:
        mm, a = int(m.group(1)), int(m.group(2))
        a = a + 2000 if a < 100 else a
        return (a, mm) if 1 <= mm <= 12 else None
    m = re.fullmatch(r"([a-z]+)(?: de (\d{4}))?", t)
    nomes = [b.normal(x) for x in b.MESES]
    if m and m.group(1) in nomes:
        mm = nomes.index(m.group(1)) + 1
        a = int(m.group(2)) if m.group(2) else (hj.year if mm >= hj.month - 2 else hj.year + 1)
        return a, mm
    return None


def _vale_para(o: dict, cliente: dict) -> bool:
    if cliente["regime"] not in o.get("regimes", []):
        return False
    return not o.get("funcionarios") or cliente.get("funcionarios")


def _nome_mes(ano, mes):
    return f"{b.MESES[mes - 1]} de {ano}"


@plugin.ferramenta(
    descricao=("Calendário de obrigações fiscais e trabalhistas de um mês (DAS, PGDAS-D, FGTS "
               "Digital, DCTFWeb, salários, 13º, DEFIS, DASN-SIMEI...), com a data já ajustada "
               "para dia útil. Pode filtrar por regime (mei, simples, presumido, real)."),
    parametros={"mes": {"type": "string", "description": "'este mês', 'próximo mês', 'janeiro', '01/2027'."},
                "regime": {"type": "string", "enum": list(REGIMES)}})
def contador_calendario(mes: str = "", regime: str = "") -> Resultado:
    am = ler_mes(mes)
    if not am:
        return Resultado(False, "Não entendi o mês. Diga, por exemplo, janeiro ou 01/2027.")
    ano, m = am
    itens = []
    for o in obrigacoes():
        if regime and regime not in o.get("regimes", []):
            continue
        v = vencimento(o, ano, m)
        if v:
            itens.append((v, o["nome"]))
    if not itens:
        return Resultado(True, f"Nenhuma obrigação na lista para {_nome_mes(ano, m)}. {CONFIRA}")
    itens.sort()
    partes = [f"{n} dia {v.day:02d}" + (f" ({b.DIAS[v.weekday()]})" if v.weekday() >= 5 else "")
              for v, n in itens]
    plugin.mostrar("🧾 " + "; ".join(f"{v.day:02d} {n}" for v, n in itens))
    return Resultado(True, f"Em {_nome_mes(ano, m)}: {'; '.join(partes)}. {CONFIRA}",
                     dados=[{"obrigacao": n, "vencimento": v.isoformat()} for v, n in itens])


# ------------------------------------------------------------------ clientes

@plugin.ferramenta(
    descricao=("Cadastra ou atualiza um cliente do escritório de contabilidade com o regime "
               "(mei, simples, presumido, real) e se tem funcionários. Não guarda CNPJ nem senha."),
    parametros={"nome": {"type": "string"}, "regime": {"type": "string", "enum": list(REGIMES)},
                "funcionarios": {"type": "boolean"}},
    obrigatorios=["nome", "regime"])
def contador_cliente(nome: str, regime: str, funcionarios: bool = False) -> Resultado:
    regime = b.normal(regime)
    if regime not in REGIMES:
        return Resultado(False, "Regime: MEI, Simples, Presumido ou Real.")
    if not nome.strip():
        return Resultado(False, "Qual o nome do cliente?")
    with banco.mudar() as d:
        c = next((x for x in d["clientes"] if b.normal(x["nome"]) == b.normal(nome)), None)
        novo = c is None
        if novo:
            c = {"id": banco.novo_id(d), "nome": nome.strip()}
            d["clientes"].append(c)
        c["regime"], c["funcionarios"] = regime, bool(funcionarios)
    obs = [o["nome"] for o in obrigacoes() if _vale_para(o, c) and not o.get("meses")]
    todo_mes = f" Todo mês: {b.lista_falada(obs)}." if obs else ""
    return Resultado(True, f"{'Cadastrei' if novo else 'Atualizei'} {c['nome']}, {REGIMES[regime]}"
                           f"{', com funcionários' if funcionarios else ''}.{todo_mes}")


def _cliente(d, nome):
    return b.achar(d["clientes"], nome)


@plugin.ferramenta(
    descricao=("Checklist do mês do escritório: para cada cliente, as obrigações entregues e as "
               "pendentes, com as atrasadas primeiro. Pode ser de um cliente só."),
    parametros={"mes": {"type": "string"}, "cliente": {"type": "string"}})
def contador_checklist(mes: str = "", cliente: str = "") -> Resultado:
    am = ler_mes(mes)
    if not am:
        return Resultado(False, "Não entendi o mês.")
    ano, m = am
    comp = f"{ano:04d}-{m:02d}"
    d = banco.ler()
    clientes = d["clientes"]
    if cliente.strip():
        c = _cliente(d, cliente)
        if not c:
            return Resultado(False, f"Não achei o cliente {cliente}.")
        clientes = [c]
    if not clientes:
        return Resultado(False, "Nenhum cliente cadastrado ainda.")
    feitas = {(e["cliente"], e["obrigacao"]) for e in d["entregas"] if e["competencia"] == comp}
    hj = b.hoje()
    pend, total, entregues = [], 0, 0
    for c in clientes:
        for o in obrigacoes():
            if not _vale_para(o, c):
                continue
            v = vencimento(o, ano, m)
            if not v:
                continue
            total += 1
            if (c["id"], o["nome"]) in feitas:
                entregues += 1
            else:
                pend.append((v, c["nome"], o["nome"]))
    if not total:
        return Resultado(True, f"Nenhuma obrigação na lista para {_nome_mes(ano, m)}.")
    if not pend:
        return Resultado(True, f"Tudo entregue em {_nome_mes(ano, m)}: {total} de {total}.")
    pend.sort()
    partes = [f"{n} do {c} ({'ATRASADO ' if v < hj else ''}dia {v.day:02d})" for v, c, n in pend[:6]]
    extra = f" e mais {len(pend) - 6}" if len(pend) > 6 else ""
    msg = (f"{_nome_mes(ano, m).capitalize()}: {entregues} de {total} entregues. Faltam: "
           f"{'; '.join(partes)}{extra}.")
    return Resultado(True, msg, dados={"pendentes": [{"cliente": c, "obrigacao": n, "vence": v.isoformat()}
                                                     for v, c, n in pend],
                                       "entregues": entregues, "total": total})


@plugin.ferramenta(
    descricao="Marca uma obrigação de um cliente como entregue/paga no mês (ou desfaz).",
    parametros={"cliente": {"type": "string"}, "obrigacao": {"type": "string", "description": "DAS, FGTS, DCTFWeb..."},
                "mes": {"type": "string"}, "desfazer": {"type": "boolean"}},
    obrigatorios=["cliente", "obrigacao"], nivel="avisa")
def contador_entregue(cliente: str, obrigacao: str, mes: str = "", desfazer: bool = False) -> Resultado:
    am = ler_mes(mes)
    if not am:
        return Resultado(False, "Não entendi o mês.")
    comp = f"{am[0]:04d}-{am[1]:02d}"
    with banco.mudar() as d:
        c = _cliente(d, cliente)
        if not c:
            return Resultado(False, f"Não achei o cliente {cliente}.")
        dele = [{"nome": o["nome"]} for o in obrigacoes() if _vale_para(o, c)]
        o = b.achar(dele, obrigacao)
        if not o:
            return Resultado(False, f"{c['nome']} não tem {obrigacao} na lista. Tem: {b.lista_falada([x['nome'] for x in dele])}.")
        d["entregas"] = [e for e in d["entregas"] if not (e["cliente"] == c["id"]
                         and e["obrigacao"] == o["nome"] and e["competencia"] == comp)]
        if not desfazer:
            d["entregas"].append({"cliente": c["id"], "obrigacao": o["nome"], "competencia": comp,
                                  "em": b.hoje().isoformat()})
    if desfazer:
        return Resultado(True, f"{o['nome']} do {c['nome']} voltou para pendente.")
    return Resultado(True, f"{o['nome']} do {c['nome']} marcado como entregue em {_nome_mes(*am)}.")


# ------------------------------------------------------------------ notas fiscais e MEI

def _total(d, cliente_id, ano, mes=None) -> float:
    pref = f"{ano:04d}-{mes:02d}" if mes else f"{ano:04d}-"
    return sum(n["valor"] for n in d["notas"] if n["cliente"] == cliente_id and n["data"].startswith(pref))


@plugin.ferramenta(
    descricao=("Registra uma nota fiscal emitida por um cliente (valor e data) e diz o total do "
               "mês e do ano. Para cliente MEI, avisa quando passa de 80% do limite anual."),
    parametros={"cliente": {"type": "string"}, "valor": {"type": "number"},
                "data": {"type": "string", "description": "Padrão: hoje."},
                "numero": {"type": "string", "description": "Número da nota, se disser."}},
    obrigatorios=["cliente", "valor"])
def contador_nota_fiscal(cliente: str, valor: float, data: str = "", numero: str = "") -> Resultado:
    dia = b.ler_data(data) if str(data).strip() else b.hoje()
    if not dia:
        return Resultado(False, "Não entendi a data da nota.")
    if float(valor) <= 0:
        return Resultado(False, "O valor precisa ser maior que zero.")
    limite = float(plugin.configuracao("limite_mei", 81000) or 81000)
    alerta = ""
    with banco.mudar() as d:
        c = _cliente(d, cliente)
        if not c:
            return Resultado(False, f"Não achei o cliente {cliente}. Cadastre antes com o regime.")
        d["notas"].append({"id": banco.novo_id(d), "cliente": c["id"], "valor": round(float(valor), 2),
                           "data": dia.isoformat(), "numero": numero.strip()})
        mes, ano = _total(d, c["id"], dia.year, dia.month), _total(d, c["id"], dia.year)
        if c["regime"] == "mei":
            pct = ano / limite * 100
            chave = f"{c['id']}-{dia.year}-{'100' if pct >= 100 else '80'}"
            if pct >= 80:
                if pct >= 100:
                    alerta = (f" Atenção: {c['nome']} passou do limite do MEI ({b.reais(limite)}) no ano, "
                              f"está em {b.numero(pct, 0)}%. Veja o desenquadramento. {CONFIRA}")
                else:
                    alerta = (f" Atenção: {c['nome']} já faturou {b.numero(pct, 0)}% do limite do MEI "
                              f"no ano. Faltam {b.reais(limite - ano)}.")
                if chave not in d["alertas_mei"]:
                    d["alertas_mei"].append(chave)
                    plugin.mostrar(f"⚠️ MEI {c['nome']}: {b.numero(pct, 0)}% do limite")
    msg = (f"Nota de {b.reais(valor)} do {c['nome']} registrada. No mês, {b.reais(mes)}; "
           f"no ano, {b.reais(ano)}.{alerta}")
    return Resultado(True, msg, dados={"mes": mes, "ano": ano})


@plugin.ferramenta(
    descricao=("Total das notas fiscais por cliente num mês (ou no ano), do maior para o menor. "
               "Use para 'quanto a Padaria faturou em novembro?' ou 'faturamento dos clientes este mês'."),
    parametros={"cliente": {"type": "string"}, "mes": {"type": "string"},
                "ano_inteiro": {"type": "boolean"}})
def contador_faturamento(cliente: str = "", mes: str = "", ano_inteiro: bool = False) -> Resultado:
    am = ler_mes(mes)
    if not am:
        return Resultado(False, "Não entendi o mês.")
    ano, m = am
    d = banco.ler()
    clientes = d["clientes"]
    if cliente.strip():
        c = _cliente(d, cliente)
        if not c:
            return Resultado(False, f"Não achei o cliente {cliente}.")
        clientes = [c]
    totais = [(c, _total(d, c["id"], ano, None if ano_inteiro else m)) for c in clientes]
    totais = [(c, t) for c, t in totais if t] or ([(clientes[0], 0.0)] if cliente.strip() else [])
    quando = f"em {ano}" if ano_inteiro else f"em {_nome_mes(ano, m)}"
    if not totais:
        return Resultado(True, f"Nenhuma nota registrada {quando}.")
    totais.sort(key=lambda x: -x[1])
    partes = [f"{c['nome']} {b.reais(t)}" for c, t in totais[:6]]
    msg = f"Notas {quando}: {'; '.join(partes)}."
    if len(totais) > 1:
        msg += f" Total {b.reais(sum(t for _, t in totais))}."
    return Resultado(True, msg, dados={c["nome"]: t for c, t in totais})
