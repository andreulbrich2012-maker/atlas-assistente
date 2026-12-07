# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Dinheiro: gastos do mês, pagamentos que vão vencer e cotações.

Só ANOTA e MOSTRA: nunca paga, compra, transfere nem abre banco; não guarda número de cartão,
conta ou código de barras. Tudo fica no PC (<dados>/gastos.json e pagamentos.json).
- Gastos: valor, categoria e descrição; total do mês por categoria; aviso ao passar de 80% e
  100% do limite (Configurar).
- Pagamentos: boleto, fatura, parcela (com repetição mensal ou N parcelas); uma thread parada
  num Event avisa uma vez por dia, na hora escolhida, o que vence amanhã, hoje ou atrasou.
  Contas fixas da casa (luz, água, internet) são do plugin "Contas da casa".
- Cotações: AwesomeAPI (grátis, sem chave), só para mostrar.
"""
from __future__ import annotations

import calendar
import json
import threading
import unicodedata
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

CATEGORIAS = ["comida", "mercado", "transporte", "lazer", "jogos", "compras", "assinaturas",
              "saude", "escola", "casa", "presentes", "outros"]
NOMES_CAT = {"saude": "saúde"}
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]
URL_COTACAO = "https://economia.awesomeapi.com.br/json/last/"
MOEDAS = {"USD": "Dólar", "EUR": "Euro", "GBP": "Libra", "ARS": "Peso argentino",
          "BTC": "Bitcoin", "ETH": "Ethereum"}


class SemInternet(Exception):
    pass


def agora() -> datetime:
    return datetime.now()


def pedir(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Atlas/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def reais(v: float) -> str:
    t = f"{float(v):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {t}"


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


_trava = threading.RLock()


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


def _mes(texto: str = "") -> str:
    try:
        return datetime.strptime((texto or "")[:7], "%Y-%m").strftime("%Y-%m")
    except ValueError:
        return agora().strftime("%Y-%m")


def _mes_falado(mes: str) -> str:
    a, m = mes.split("-")
    return "este mês" if mes == agora().strftime("%Y-%m") else f"{MESES[int(m) - 1]}"


# ------------------------------------------------------------------ gastos
def _total_mes(gastos: list, mes: str) -> float:
    return sum(g["valor"] for g in gastos if g["data"].startswith(mes))


@plugin.ferramenta(
    descricao="Anota um gasto ('gastei 35 no lanche', 'paguei 60 de Uber', 'comprei um jogo "
              "de 120'). categoria: escolha a que combina. data AAAA-MM-DD se não foi hoje. "
              "Só anota: não paga nada. Gasto do Atlas com IA é o quanto_gastei.",
    parametros={"valor": {"type": "number", "minimum": 0.01},
                "categoria": {"type": "string", "enum": CATEGORIAS},
                "descricao": {"type": "string"},
                "data": {"type": "string", "description": "AAAA-MM-DD; vazio = hoje."}},
    obrigatorios=["valor", "categoria"], nivel="avisa", tempo_maximo=5)
def anotar_gasto(valor: float, categoria: str, descricao: str = "", data: str = "") -> Resultado:
    try:
        dia = date.fromisoformat(data[:10]).isoformat() if data else agora().date().isoformat()
    except ValueError:
        dia = agora().date().isoformat()
    categoria = categoria if categoria in CATEGORIAS else "outros"
    with _trava:
        gastos = _ler("gastos")
        gastos.append({"id": uuid.uuid4().hex[:10], "valor": round(float(valor), 2),
                       "categoria": categoria, "descricao": (descricao or "").strip(),
                       "data": dia})
        _gravar("gastos", gastos)
        mes = dia[:7]
        total = _total_mes(gastos, mes)
    msg = f"Anotei {reais(valor)} em {NOMES_CAT.get(categoria, categoria)}. " \
          f"No mês: {reais(total)}."
    limite = float(plugin.configuracao("limite_mes", 0) or 0)
    if limite and mes == agora().strftime("%Y-%m"):
        antes = total - float(valor)
        if total > limite >= antes:
            msg += f" Passou do limite de {reais(limite)}."
        elif total >= 0.8 * limite > antes:
            msg += f" Já foi {round(total / limite * 100)}% do limite; sobram {reais(limite - total)}."
    return Resultado(True, msg, verificado=True)


@plugin.ferramenta(
    descricao="Diz quanto o usuário gastou num mês e em quê ('quanto eu gastei esse mês?', "
              "'quanto foi de comida?', 'e no mês passado?'). mes AAAA-MM (vazio = este).",
    parametros={"mes": {"type": "string"},
                "categoria": {"type": "string", "enum": ["", *CATEGORIAS]}},
    tempo_maximo=5)
def gastos_do_mes(mes: str = "", categoria: str = "") -> Resultado:
    mes = _mes(mes)
    gastos = [g for g in _ler("gastos") if g["data"].startswith(mes)]
    if categoria:
        gastos = [g for g in gastos if g["categoria"] == categoria]
    quando = _mes_falado(mes)
    if not gastos:
        return Resultado(True, f"Nenhum gasto anotado {'em ' if quando != 'este mês' else ''}"
                               f"{quando}{' em ' + NOMES_CAT.get(categoria, categoria) if categoria else ''}.",
                         verificado=True)
    total = sum(g["valor"] for g in gastos)
    if categoria:
        maiores = sorted(gastos, key=lambda g: -g["valor"])[:3]
        detalhes = "; ".join(f"{reais(g['valor'])} {g['descricao'] or ''}".strip()
                             for g in maiores)
        return Resultado(True, f"{NOMES_CAT.get(categoria, categoria).capitalize()} "
                               f"{quando}: {reais(total)} em {len(gastos)} gastos. Maiores: "
                               f"{detalhes}.", verificado=True)
    por = {}
    for g in gastos:
        por[g["categoria"]] = por.get(g["categoria"], 0) + g["valor"]
    partes = ", ".join(f"{NOMES_CAT.get(c, c)} {reais(v)}"
                       for c, v in sorted(por.items(), key=lambda x: -x[1])[:5])
    msg = f"{quando.capitalize()}: {reais(total)}. Mais em {partes}."
    limite = float(plugin.configuracao("limite_mes", 0) or 0)
    if limite and mes == agora().strftime("%Y-%m"):
        msg += (f" Sobram {reais(limite - total)} do limite." if total <= limite else
                f" Passou {reais(total - limite)} do limite.")
    return Resultado(True, msg, dados=por, verificado=True)


@plugin.ferramenta(
    descricao="Apaga um gasto anotado errado ('apaga o último gasto', 'tira o gasto de 35 do "
              "lanche'). Sem nada = o último.",
    parametros={"valor": {"type": "number"}, "descricao": {"type": "string"}},
    nivel="confirma", tempo_maximo=5)
def apagar_gasto(valor: float = 0, descricao: str = "") -> Resultado:
    with _trava:
        gastos = _ler("gastos")
        candidatos = [g for g in gastos
                      if (not valor or abs(g["valor"] - float(valor)) < 0.005)
                      and (not descricao or _normal(descricao) in _normal(
                          g["descricao"] + " " + g["categoria"]))]
        if not candidatos:
            return Resultado(False, "Não achei esse gasto.")
        g = candidatos[-1]
        _gravar("gastos", [x for x in gastos if x["id"] != g["id"]])
    return Resultado(True, f"Apaguei o gasto de {reais(g['valor'])}"
                           f"{' (' + g['descricao'] + ')' if g['descricao'] else ''}.",
                     verificado=True)


# ------------------------------------------------------------------ pagamentos
def _somar_mes(d: date, n: int = 1) -> date:
    m = d.month - 1 + n
    ano, mes = d.year + m // 12, m % 12 + 1
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def _vencimento(texto: str) -> date | None:
    """'2026-12-15' ou só o dia ('15' = o próximo dia 15)."""
    texto = (texto or "").strip()
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        pass
    if texto.isdigit() and 1 <= int(texto) <= 31:
        hoje = agora().date()
        dia = min(int(texto), calendar.monthrange(hoje.year, hoje.month)[1])
        d = hoje.replace(day=dia)
        return d if d >= hoje else _somar_mes(d)
    return None


def _quando(d: date) -> str:
    dif = (d - agora().date()).days
    if dif < -1:
        return f"atrasado desde {d:%d/%m}"
    return {-1: "venceu ontem", 0: "vence hoje", 1: "vence amanhã"}.get(dif, f"vence {d:%d/%m}")


@plugin.ferramenta(
    descricao="Anota um pagamento para lembrar antes de vencer: boleto, fatura do cartão, "
              "parcela, mensalidade ('a fatura de 420 vence dia 15', 'parcela do celular de 150 "
              "todo dia 10, faltam 6'). vencimento: AAAA-MM-DD ou só o dia do mês. "
              "parcelas = quantas faltam (0 = só uma vez); mensal = repete todo mês sem fim. "
              "Contas da casa (luz, água...) ficam no plugin Contas da casa, se ligado.",
    parametros={"nome": {"type": "string"}, "valor": {"type": "number"},
                "vencimento": {"type": "string"},
                "parcelas": {"type": "integer", "minimum": 0, "maximum": 120},
                "mensal": {"type": "boolean"}},
    obrigatorios=["nome", "vencimento"], nivel="avisa", tempo_maximo=5)
def anotar_pagamento(nome: str, vencimento: str, valor: float = 0, parcelas: int = 0,
                     mensal: bool = False) -> Resultado:
    venc = _vencimento(vencimento)
    if venc is None:
        return Resultado(False, "Não entendi o vencimento. Diga o dia.")
    # o dia pedido fica guardado: "todo dia 31" volta a 31 depois de fevereiro (não fica em 28)
    dia = int(vencimento.strip()) if vencimento.strip().isdigit() else venc.day
    item = {"id": uuid.uuid4().hex[:10], "nome": nome.strip(), "valor": round(float(valor or 0), 2),
            "vencimento": venc.isoformat(), "dia": dia, "parcelas": int(parcelas or 0),
            "mensal": bool(mensal), "avisado": ""}
    with _trava:
        lista = _ler("pagamentos")
        lista.append(item)
        _gravar("pagamentos", lista)
    valor_txt = f" de {reais(valor)}" if valor else ""
    repete = " todo mês" if mensal else (f", {parcelas} parcelas" if parcelas > 1 else "")
    return Resultado(True, f"Anotei {nome}{valor_txt}: {_quando(venc)}{repete}. Aviso um dia "
                           "antes.", verificado=True)


@plugin.ferramenta(
    descricao="Diz os pagamentos anotados que estão para vencer ou atrasados ('o que eu tenho "
              "para pagar?', 'quando vence a fatura?').",
    tempo_maximo=5)
def pagamentos_pendentes() -> Resultado:
    lista = sorted(_ler("pagamentos"), key=lambda p: p["vencimento"])
    if not lista:
        return Resultado(True, "Nenhum pagamento anotado.", verificado=True)
    partes = []
    for p in lista[:8]:
        valor = f" {reais(p['valor'])}" if p["valor"] else ""
        partes.append(f"{p['nome']}{valor}, {_quando(date.fromisoformat(p['vencimento']))}")
    total = sum(p["valor"] for p in lista if
                date.fromisoformat(p["vencimento"]) <= agora().date() + timedelta(days=30))
    soma = f" Total nos próximos 30 dias: {reais(total)}." if total else ""
    return Resultado(True, "; ".join(partes) + "." + soma, verificado=True)


def _proximo(p: dict) -> dict | None:
    """Depois de pago: a próxima parcela/mês, ou None se acabou."""
    if p.get("mensal") or p.get("parcelas", 0) > 1:
        prox = _somar_mes(date.fromisoformat(p["vencimento"]))
        dia = int(p.get("dia") or prox.day)
        prox = prox.replace(day=min(dia, calendar.monthrange(prox.year, prox.month)[1]))
        novo = dict(p, vencimento=prox.isoformat(), avisado="")
        if not p.get("mensal"):
            novo["parcelas"] = p["parcelas"] - 1
        return novo
    return None


@plugin.ferramenta(
    descricao="Marca um pagamento anotado como pago (só anota; não paga nada): 'paguei a "
              "fatura'. Se repete, passa para o próximo mês. Também anota como gasto, se ele "
              "quiser (anotar_como_gasto).",
    parametros={"nome": {"type": "string"},
                "anotar_como_gasto": {"type": "boolean"}},
    obrigatorios=["nome"], nivel="avisa", tempo_maximo=5)
def marcar_pago(nome: str, anotar_como_gasto: bool = False) -> Resultado:
    with _trava:
        lista = sorted(_ler("pagamentos"), key=lambda p: p["vencimento"])
        alvo = _normal(nome)
        p = next((x for x in lista if alvo in _normal(x["nome"]) or _normal(x["nome"]) in alvo),
                 None)
        if p is None:
            return Resultado(False, f"Não achei o pagamento {nome}.")
        lista = [x for x in lista if x["id"] != p["id"]]
        prox = _proximo(p)
        if prox:
            lista.append(prox)
        _gravar("pagamentos", lista)
    if anotar_como_gasto and p["valor"]:
        anotar_gasto(p["valor"], "outros", p["nome"])
    resto = ""
    if prox:
        resto = f" O próximo {_quando(date.fromisoformat(prox['vencimento']))}."
        if not prox.get("mensal"):
            n = prox["parcelas"]
            resto += " Falta 1 parcela." if n == 1 else f" Faltam {n} parcelas."
    return Resultado(True, f"Marquei {p['nome']} como pago.{resto}", verificado=True)


def conferir_vencimentos(hoje: date | None = None) -> list:
    """Avisa (uma vez por dia por pagamento) o que vence amanhã, hoje ou atrasou."""
    hoje = hoje or agora().date()
    frases = []
    with _trava:
        lista = _ler("pagamentos")
        mudou = False
        for p in lista:
            dif = (date.fromisoformat(p["vencimento"]) - hoje).days
            if dif <= 1 and p.get("avisado") != hoje.isoformat():
                valor = f" de {reais(p['valor'])}" if p["valor"] else ""
                frases.append(f"{p['nome']}{valor} {_quando(date.fromisoformat(p['vencimento']))}")
                p["avisado"] = hoje.isoformat()
                mudou = True
        if mudou:
            _gravar("pagamentos", lista)
    if frases:
        plugin.avisar("Lembrete de pagamento: " + "; ".join(frases) + ".")
    return frases


_parar = threading.Event()


def _vigiar():
    while not _parar.wait(60):
        try:
            if not plugin.configuracao("avisar_vencimento", True):
                continue
            hora = plugin.configuracao("hora_aviso", "09:00") or "09:00"
            if agora().strftime("%H:%M") >= hora:
                conferir_vencimentos()
        except Exception:      # noqa: BLE001
            import logging
            logging.getLogger("atlas.plugin.dinheiro").exception("dinheiro: aviso falhou")


def iniciar_vigia():
    _parar.clear()
    threading.Thread(target=_vigiar, name="atlas-dinheiro", daemon=True).start()


@plugin.ao_ligar
def ligar():
    iniciar_vigia()


@plugin.ao_desligar
def desligar():
    _parar.set()


# ------------------------------------------------------------------ cotações
@plugin.ferramenta(
    descricao="Mostra a cotação de hoje em reais e quanto variou no dia ('quanto está o "
              "dólar?', 'e o bitcoin?'). Só mostra: nunca compra nem vende. Não dê conselho de "
              "investimento.",
    parametros={"moedas": {"type": "array", "items": {"type": "string", "enum": list(MOEDAS)},
                           "description": "Vazio = dólar e euro."}},
    tempo_maximo=10)
def ver_cotacoes(moedas: list | None = None) -> Resultado:
    moedas = [m for m in (moedas or ["USD", "EUR"]) if m in MOEDAS] or ["USD", "EUR"]
    try:
        d = pedir(URL_COTACAO + ",".join(f"{m}-BRL" for m in moedas))
    except SemInternet:
        return Resultado(False, "Estou sem internet para ver a cotação.")
    partes = []
    for m in moedas:
        c = (d or {}).get(f"{m}BRL")
        if not c:
            continue
        var = float(c.get("pctChange") or 0)
        sinal = "subiu" if var > 0.05 else "caiu" if var < -0.05 else "ficou estável"
        mudanca = f"{sinal} {abs(var):.1f}%".replace(".", ",") if sinal != "ficou estável" else sinal
        partes.append(f"{MOEDAS[m]} {reais(float(c['bid']))} ({mudanca} hoje)")
    if not partes:
        return Resultado(False, "Não veio a cotação agora.")
    return Resultado(True, "; ".join(partes) + ".", verificado=True)
