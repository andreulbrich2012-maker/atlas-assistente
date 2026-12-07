# SPDX-License-Identifier: MIT
"""Pacote Salão e estética: serviços, agenda, clientes, retornos e lembrete pelo WhatsApp.

- Serviços com duração, preço e prazo de retorno (ex.: corte a cada 30 dias).
- Agenda: marca sem deixar bater horário, respeita abertura, fechamento e dias fechados, e diz
  os horários livres do dia para o serviço pedido.
- Clientes: o contato fica SÓ no PC, na pasta do plugin.
- Retornos: quem fez um serviço e já está no prazo de voltar (e não tem horário marcado).
- Lembrete: o Atlas monta a mensagem e abre o WhatsApp (wa.me) no navegador com o texto pronto;
  quem aperta enviar é a pessoa. Sempre pergunta antes.
"""
from __future__ import annotations

import re
import urllib.parse
import webbrowser
from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "salao.json",
                {"servicos": [], "clientes": [], "agenda": [], "seq": 0})


def _abre() -> str:
    return b.ler_hora(plugin.configuracao("abre", "09:00") or "09:00") or "09:00"


def _fecha() -> str:
    return b.ler_hora(plugin.configuracao("fecha", "19:00") or "19:00") or "19:00"


def _fechado(dia: date) -> bool:
    nomes = [b.normal(x).replace("-feira", "").replace(" feira", "").strip()
             for x in re.split(r"[,;/]| e ", str(plugin.configuracao("dias_fechado", "domingo") or ""))]
    return b.normal(b.DIAS[dia.weekday()]) in nomes


def _passo() -> int:
    return int(plugin.configuracao("passo", 30) or 30)


def _servico(d: dict, nome: str) -> dict | None:
    return b.achar(d["servicos"], nome) if nome else None


def _telefone(texto: str) -> str:
    """Só dígitos, com 55 do Brasil quando vier com DDD (10 ou 11 dígitos)."""
    dig = re.sub(r"\D", "", str(texto or ""))
    if len(dig) in (10, 11):
        dig = "55" + dig
    return dig if 12 <= len(dig) <= 15 else ""


def _livres(agenda, dia: date, duracao: int) -> list[str]:
    if _fechado(dia):
        return []
    depois = b.agora().strftime("%H:%M") if dia == b.hoje() else None
    return b.horarios_livres(agenda, dia.isoformat(), _abre(), _fecha(), duracao, _passo(), depois)


def _horas(lista, n=6) -> str:
    return b.lista_falada([b.hora_falada(h) for h in lista[:n]])


# ------------------------------------------------------------------ serviços e clientes

@plugin.ferramenta(
    descricao=("Serviços do salão/estética: 'cadastrar' (ou mudar) um serviço com duração em "
               "minutos, preço e prazo de retorno em dias; 'ver' lista os serviços e preços."),
    parametros={"acao": {"type": "string", "enum": ["cadastrar", "ver"]},
                "nome": {"type": "string"},
                "duracao": {"type": "integer", "minimum": 5, "maximum": 600},
                "preco": {"type": "number", "minimum": 0},
                "retorno_dias": {"type": "integer", "minimum": 0, "maximum": 365,
                                 "description": "Em quantos dias a cliente costuma voltar (0 = sem retorno)."}},
    obrigatorios=["acao"])
def salao_servico(acao: str, nome: str = "", duracao: int | None = None, preco: float | None = None,
                  retorno_dias: int | None = None) -> Resultado:
    if acao == "ver":
        sv = banco.ler()["servicos"]
        if not sv:
            return Resultado(True, "Nenhum serviço cadastrado ainda.")
        if nome:
            s = b.achar(sv, nome)
            if not s:
                return Resultado(False, f"Não tenho o serviço {nome}.")
            sv = [s]
        partes = [f"{s['nome']} {b.reais(s['preco'])}, {s['duracao']} minutos" for s in sv]
        return Resultado(True, "; ".join(partes) + ".", dados=sv)
    if not nome.strip():
        return Resultado(False, "Qual o nome do serviço?")
    with banco.mudar() as d:
        s = next((x for x in d["servicos"] if b.normal(x["nome"]) == b.normal(nome)), None)
        novo = s is None
        if novo:
            if not duracao:
                return Resultado(False, f"Quanto tempo leva {nome}?")
            s = {"nome": nome.strip(), "duracao": 30, "preco": 0, "retorno_dias": 0}
            d["servicos"].append(s)
        if duracao:
            s["duracao"] = int(duracao)
        if preco is not None:
            s["preco"] = round(float(preco), 2)
        if retorno_dias is not None:
            s["retorno_dias"] = int(retorno_dias)
    msg = f"{s['nome']}: {s['duracao']} minutos, {b.reais(s['preco'])}"
    msg += f", retorno em {s['retorno_dias']} dias." if s["retorno_dias"] else "."
    return Resultado(True, ("Cadastrei " if novo else "Atualizei ") + msg)


@plugin.ferramenta(
    descricao=("Cadastra ou atualiza uma cliente do salão com telefone/WhatsApp e observações "
               "(alergia, preferência, cor usada). O contato fica guardado só no PC."),
    parametros={"nome": {"type": "string"}, "telefone": {"type": "string"},
                "observacao": {"type": "string"}},
    obrigatorios=["nome"])
def salao_cliente(nome: str, telefone: str = "", observacao: str = "") -> Resultado:
    if not nome.strip():
        return Resultado(False, "Qual o nome da cliente?")
    tel = ""
    if telefone:
        tel = _telefone(telefone)
        if not tel:
            return Resultado(False, "Esse telefone não parece completo. Diga com DDD.")
    with banco.mudar() as d:
        c = next((x for x in d["clientes"] if b.normal(x["nome"]) == b.normal(nome)), None)
        novo = c is None
        if novo:
            c = {"nome": nome.strip(), "telefone": "", "obs": ""}
            d["clientes"].append(c)
        if tel:
            c["telefone"] = tel
        if observacao.strip():
            c["obs"] = (c["obs"] + "; " if c["obs"] else "") + observacao.strip()
    return Resultado(True, f"{'Cadastrei' if novo else 'Atualizei'} {c['nome']}"
                     + (", com WhatsApp" if c["telefone"] else "") + ". O contato fica só neste computador.")


# ------------------------------------------------------------------ agenda

@plugin.ferramenta(
    descricao=("Marca um horário no salão para uma cliente: serviço, dia e hora. Não deixa bater "
               "com outro atendimento nem cair fora do expediente; se não der, sugere os livres."),
    parametros={"cliente": {"type": "string"}, "servico": {"type": "string"},
                "data": {"type": "string", "description": "'amanhã', 'sexta', '15/12'."},
                "hora": {"type": "string", "description": "'15h', '9:30'."},
                "telefone": {"type": "string", "description": "Se a cliente for nova."}},
    obrigatorios=["cliente", "servico", "data", "hora"])
def salao_marcar(cliente: str, servico: str, data: str, hora: str, telefone: str = "") -> Resultado:
    dia, h = b.ler_data(data), b.ler_hora(hora)
    if not dia or not h:
        return Resultado(False, "Preciso do dia e da hora.")
    if dia < b.hoje():
        return Resultado(False, "Esse dia já passou.")
    if dia == b.hoje() and b.minutos(h) < b.minutos(b.agora().strftime("%H:%M")):
        return Resultado(False, "Esse horário já passou.")
    if _fechado(dia):
        return Resultado(False, f"O salão não abre {b.DIAS[dia.weekday()]}.")
    with banco.mudar() as d:
        s = _servico(d, servico)
        if not s:
            nomes = b.lista_falada([x["nome"] for x in d["servicos"]], "ou") or "nenhum ainda"
            return Resultado(False, f"Não tenho o serviço {servico}. Cadastrados: {nomes}.")
        dur = int(s["duracao"])
        if b.minutos(h) < b.minutos(_abre()) or b.minutos(h) + dur > b.minutos(_fecha()):
            livres = _livres(d["agenda"], dia, dur)
            return Resultado(False, f"Fora do horário do salão. Livres {b.data_falada(dia)}: {_horas(livres) or 'nenhum'}.")
        bate = b.conflito(d["agenda"], dia.isoformat(), h, dur)
        if bate:
            livres = _livres(d["agenda"], dia, dur)
            return Resultado(False, f"Bate com {bate['cliente']} às {b.hora_falada(bate['hora'])}. "
                             f"Livres {b.data_falada(dia)}: {_horas(livres) or 'nenhum'}.")
        c = b.achar(d["clientes"], cliente)
        if c and b.normal(c["nome"]).split()[0] != b.normal(cliente).split()[0]:
            c = None
        if not c:
            c = {"nome": cliente.strip(), "telefone": _telefone(telefone), "obs": ""}
            d["clientes"].append(c)
        elif telefone and _telefone(telefone):
            c["telefone"] = _telefone(telefone)
        d["agenda"].append({"id": banco.novo_id(d), "cliente": c["nome"], "servico": s["nome"],
                            "data": dia.isoformat(), "hora": h, "duracao": dur, "preco": s["preco"],
                            "retorno_dias": s.get("retorno_dias", 0)})
    plugin.mostrar(f"💇 {c['nome']} – {s['nome']} {b.data_curta(dia)} {h}")
    return Resultado(True, f"Marquei {s['nome']} para {c['nome']} {b.data_falada(dia)} às {b.hora_falada(h)}.")


@plugin.ferramenta(
    descricao=("Agenda do salão num dia (padrão hoje): quem vem, a que horas e o quê, mais os "
               "horários livres (para o serviço dito, se disser). Use para 'como está minha "
               "agenda amanhã?', 'tem horário livre sexta para escova?'."),
    parametros={"data": {"type": "string"},
                "servico": {"type": "string", "description": "Para calcular os horários livres com a duração dele."}})
def salao_agenda(data: str = "hoje", servico: str = "") -> Resultado:
    dia = b.ler_data(data or "hoje")
    if not dia:
        return Resultado(False, "Não entendi o dia.")
    if _fechado(dia):
        return Resultado(True, f"O salão não abre {b.DIAS[dia.weekday()]}.")
    d = banco.ler()
    s = _servico(d, servico)
    if servico and not s:
        return Resultado(False, f"Não tenho o serviço {servico}.")
    dur = int(s["duracao"]) if s else _passo()
    marcados = sorted((x for x in d["agenda"] if x["data"] == dia.isoformat() and not x.get("cancelado")),
                      key=lambda x: x["hora"])
    livres = _livres(d["agenda"], dia, dur)
    quando = b.data_falada(dia)
    msg = (f"{quando.capitalize()}: " + "; ".join(f"{b.hora_falada(x['hora'])} {x['cliente']}, {x['servico']}" for x in marcados) + "."
           if marcados else f"Ninguém marcado {quando}.")
    if livres:
        para = f" para {s['nome']}" if s else ""
        msg += f" Livres{para}: {_horas(livres)}" + (f" e mais {len(livres) - 6}" if len(livres) > 6 else "") + "."
    else:
        msg += " Sem horário livre."
    total = sum(x.get("preco", 0) for x in marcados)
    if total:
        msg += f" Previsto: {b.reais(total)}."
    return Resultado(True, msg, dados={"marcados": marcados, "livres": livres})


@plugin.ferramenta(
    descricao="Desmarca o horário de uma cliente no salão (pergunta antes de desmarcar).",
    parametros={"cliente": {"type": "string"}, "data": {"type": "string"},
                "hora": {"type": "string", "description": "Se ela tiver mais de um horário no dia."}},
    obrigatorios=["cliente"], nivel="confirma")
def salao_desmarcar(cliente: str, data: str = "", hora: str = "") -> Resultado:
    dia = b.ler_data(data) if data else None
    if data and not dia:
        return Resultado(False, "Não entendi o dia.")
    h = b.ler_hora(hora) if hora else None
    hj = b.hoje().isoformat()
    with banco.mudar() as d:
        achados = sorted((x for x in d["agenda"] if not x.get("cancelado") and x["data"] >= hj
                          and b.normal(cliente) in b.normal(x["cliente"])
                          and (not dia or x["data"] == dia.isoformat()) and (not h or x["hora"] == h)),
                         key=lambda x: (x["data"], x["hora"]))
        if not achados:
            return Resultado(False, f"Não achei horário marcado de {cliente}.")
        x = achados[0]
        x["cancelado"] = True
    return Resultado(True, f"Desmarquei {x['servico']} de {x['cliente']} "
                     f"{b.data_falada(date.fromisoformat(x['data']))} às {b.hora_falada(x['hora'])}.")


# ------------------------------------------------------------------ retornos

def _retornos(d: dict, dias: int) -> list[dict]:
    hj = b.hoje()
    ate = hj + timedelta(days=dias)
    feitos, futuros = {}, set()
    for x in d["agenda"]:
        if x.get("cancelado"):
            continue
        quando = date.fromisoformat(x["data"])
        chave = b.normal(x["cliente"])
        if quando > hj or (quando == hj and x["hora"] >= b.agora().strftime("%H:%M")):
            futuros.add(chave)
        elif x.get("retorno_dias"):
            if chave not in feitos or x["data"] > feitos[chave]["data"]:
                feitos[chave] = x
    lista = []
    for chave, x in feitos.items():
        if chave in futuros:
            continue
        volta = date.fromisoformat(x["data"]) + timedelta(days=int(x["retorno_dias"]))
        if volta <= ate:
            lista.append({**x, "volta": volta.isoformat()})
    return sorted(lista, key=lambda x: x["volta"])


@plugin.ferramenta(
    descricao=("Clientes que estão no prazo de voltar (retorno do último serviço vencendo nos "
               "próximos dias ou já vencido) e que ainda não têm horário marcado."),
    parametros={"dias": {"type": "integer", "minimum": 0, "maximum": 60, "description": "Padrão 7."}})
def salao_retornos(dias: int = 7) -> Resultado:
    lista = _retornos(banco.ler(), int(dias if dias is not None else 7))
    if not lista:
        return Resultado(True, f"Ninguém para voltar nos próximos {dias} dias.")
    hj = b.hoje()
    partes = []
    for x in lista[:6]:
        volta = date.fromisoformat(x["volta"])
        partes.append(f"{x['cliente']} ({x['servico']}, " + ("já passou, era " if volta < hj else "") + f"{b.data_falada(volta)})")
    extra = f" e mais {len(lista) - 6}" if len(lista) > 6 else ""
    return Resultado(True, "Para voltar: " + "; ".join(partes) + extra + ".", dados=lista)


# ------------------------------------------------------------------ lembrete

@plugin.ferramenta(
    descricao=("Lembrete por WhatsApp para uma cliente: monta a mensagem (do próximo horário "
               "marcado ou convidando para o retorno, ou o texto que o usuário ditar) e abre o "
               "WhatsApp no navegador com ela pronta. Não envia sozinho: a pessoa aperta enviar."),
    parametros={"cliente": {"type": "string"},
                "tipo": {"type": "string", "enum": ["horario", "retorno"]},
                "mensagem": {"type": "string", "description": "Texto pronto, se o usuário ditar."}},
    obrigatorios=["cliente"], nivel="confirma")
def salao_lembrete(cliente: str, tipo: str = "horario", mensagem: str = "") -> Resultado:
    d = banco.ler()
    c = b.achar(d["clientes"], cliente)
    if not c:
        return Resultado(False, f"Não tenho {cliente} nas clientes.")
    if not c.get("telefone"):
        return Resultado(False, f"Não tenho o WhatsApp de {c['nome']}. Me diga o número com DDD que eu guardo.")
    assinatura = plugin.configuracao("nome_salao", "") or ""
    primeiro = c["nome"].split()[0]
    texto = mensagem.strip()
    if not texto:
        hj = b.hoje().isoformat()
        proximo = sorted((x for x in d["agenda"] if not x.get("cancelado") and x["data"] >= hj
                          and b.normal(x["cliente"]) == b.normal(c["nome"])),
                         key=lambda x: (x["data"], x["hora"]))
        if tipo != "retorno" and proximo:
            x = proximo[0]
            dia = date.fromisoformat(x["data"])
            texto = (f"Oi, {primeiro}! Passando para lembrar do seu horário de {x['servico']} "
                     f"{b.data_falada(dia)} às {b.hora_falada(x['hora'])}. Posso confirmar?")
        elif tipo != "retorno":
            return Resultado(False, f"{c['nome']} não tem horário marcado. Quer mandar convite de retorno?")
        else:
            texto = f"Oi, {primeiro}! Já está na hora de renovar o visual. Quer marcar um horário?"
        if assinatura:
            texto += f" {assinatura}"
    url = f"https://wa.me/{c['telefone']}?text={urllib.parse.quote(texto)}"
    aberto = webbrowser.open(url)
    msg = "Abri o WhatsApp com a mensagem pronta; é só conferir e enviar." if aberto else \
        "Não consegui abrir o navegador. A mensagem está na ilha."
    plugin.mostrar(f"💬 {c['nome']}: {texto}")
    return Resultado(True, msg, dados={"url": url, "texto": texto})
