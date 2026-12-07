# SPDX-License-Identifier: MIT
"""Pacote Corretor de imóveis: carteira de imóveis, busca com filtros, visitas e simulação
de financiamento.

- Imóveis: código ou apelido, tipo, bairro, preço, quartos, área, venda ou aluguel. Ficam no
  PC, na pasta do plugin (corretor.json).
- Visitas: cliente, imóvel, dia e hora. Se bate com outra visita, não marca e sugere horários
  livres (a não ser que peça para marcar mesmo assim).
- Financiamento: SAC (amortização constante, parcela cai) e PRICE (parcela fixa). Juros
  efetivos ao ano convertidos para o mês: (1 + a)^(1/12) - 1. É só estimativa: sem seguros
  (MIP/DFI), taxa de administração nem correção pela TR. Quem decide é o banco.
"""
from __future__ import annotations

from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "corretor.json",
                {"imoveis": [], "visitas": [], "seq": 0})

TIPOS = ["apartamento", "casa", "sobrado", "terreno", "sala comercial", "loja", "galpão",
         "kitnet", "cobertura", "chácara", "outro"]
FINALIDADES = ["venda", "aluguel"]
AVISO_SIMULACAO = ("É só uma estimativa, sem seguros, taxas nem correção. "
                   "Quem decide a taxa e a aprovação é o banco.")


def _cfg_num(chave, padrao):
    try:
        return float(plugin.configuracao(chave, padrao))
    except (TypeError, ValueError):
        return float(padrao)


def _achar_imovel(imoveis, texto):
    alvo = b.normal(texto)
    for i in imoveis:
        if b.normal(i["codigo"]) == alvo or (i.get("apelido") and b.normal(i["apelido"]) == alvo):
            return i
    return b.achar(imoveis, texto, "codigo") or b.achar(imoveis, texto, "apelido")


def _resumo_imovel(i) -> str:
    partes = [f"{i['codigo']}, {i['tipo']}"]
    if i.get("bairro"):
        partes[0] += f" no {i['bairro']}"
    if i.get("quartos"):
        partes.append(f"{i['quartos']} quarto{'s' if i['quartos'] != 1 else ''}")
    if i.get("area"):
        partes.append(f"{b.numero(i['area'])} m²")
    preco = b.reais(i["preco"]) + (" por mês" if i["finalidade"] == "aluguel" else "")
    partes.append(preco)
    return ", ".join(partes)


# ------------------------------------------------------------------ imóveis

@plugin.ferramenta(
    descricao=("Cadastra ou atualiza um imóvel na carteira do corretor: código ou apelido, tipo, "
               "bairro, preço, quartos, área em m² e se é venda ou aluguel. Se o código já "
               "existe, atualiza só o que foi dito."),
    parametros={
        "codigo": {"type": "string", "description": "Código ou apelido curto: AP12, casa da Rua das Flores."},
        "tipo": {"type": "string", "enum": TIPOS},
        "bairro": {"type": "string"},
        "preco": {"type": "number", "description": "Em reais. No aluguel, o valor por mês."},
        "finalidade": {"type": "string", "enum": FINALIDADES},
        "quartos": {"type": "integer", "minimum": 0, "maximum": 20},
        "area": {"type": "number", "description": "Área em m²."},
        "vagas": {"type": "integer", "minimum": 0, "maximum": 20},
        "observacao": {"type": "string", "description": "Condomínio, andar, proprietário, chave..."},
    },
    obrigatorios=["codigo"], nivel="avisa")
def corretor_imovel_cadastrar(codigo: str, tipo: str = "", bairro: str = "", preco: float = 0,
                              finalidade: str = "", quartos: int | None = None,
                              area: float = 0, vagas: int | None = None,
                              observacao: str = "") -> Resultado:
    codigo = codigo.strip()
    if not codigo:
        return Resultado(False, "Preciso de um código ou apelido para o imóvel.")
    if preco and float(preco) < 0 or area and float(area) < 0:
        return Resultado(False, "Preço e área não podem ser negativos.")
    with banco.mudar() as d:
        existente = next((i for i in d["imoveis"] if b.normal(i["codigo"]) == b.normal(codigo)), None)
        novo = existente is None
        if novo:
            if not preco:
                return Resultado(False, f"Qual o preço do {codigo}?")
            existente = {"id": banco.novo_id(d), "codigo": codigo, "apelido": "",
                         "tipo": "apartamento", "bairro": "", "preco": 0.0,
                         "finalidade": "venda", "quartos": 0, "area": 0.0, "vagas": 0,
                         "observacao": "", "situacao": "disponível",
                         "cadastrado": b.hoje().isoformat()}
            d["imoveis"].append(existente)
        if tipo:
            existente["tipo"] = tipo if tipo in TIPOS else "outro"
        if bairro.strip():
            existente["bairro"] = bairro.strip()
        if preco:
            existente["preco"] = float(preco)
        if finalidade in FINALIDADES:
            existente["finalidade"] = finalidade
        if quartos is not None:
            existente["quartos"] = int(quartos)
        if area:
            existente["area"] = float(area)
        if vagas is not None:
            existente["vagas"] = int(vagas)
        if observacao.strip():
            existente["observacao"] = observacao.strip()
        imovel = dict(existente)
    verbo = "Cadastrei" if novo else "Atualizei"
    plugin.mostrar(f"🏠 {_resumo_imovel(imovel)}")
    return Resultado(True, f"{verbo}: {_resumo_imovel(imovel)}, para {imovel['finalidade']}.",
                     dados=imovel)


@plugin.ferramenta(
    descricao=("Procura imóveis disponíveis na carteira do corretor com filtros: bairro, preço "
               "máximo, quartos mínimos, tipo, venda ou aluguel e área mínima. Sem filtro, "
               "lista os disponíveis. Use também para 'o que eu tenho no bairro tal?'."),
    parametros={
        "bairro": {"type": "string"},
        "preco_max": {"type": "number", "description": "Preço máximo em reais."},
        "quartos_min": {"type": "integer", "minimum": 0, "maximum": 20},
        "tipo": {"type": "string", "enum": TIPOS},
        "finalidade": {"type": "string", "enum": FINALIDADES},
        "area_min": {"type": "number"},
        "codigo": {"type": "string", "description": "Para ver a ficha de um imóvel só."},
    })
def corretor_imovel_buscar(bairro: str = "", preco_max: float = 0, quartos_min: int = 0,
                           tipo: str = "", finalidade: str = "", area_min: float = 0,
                           codigo: str = "") -> Resultado:
    imoveis = banco.ler()["imoveis"]
    if codigo.strip():
        i = _achar_imovel(imoveis, codigo)
        if not i:
            return Resultado(False, f"Não achei o imóvel {codigo}.")
        extra = f" Situação: {i['situacao']}."
        if i.get("vagas"):
            extra += f" {i['vagas']} vaga{'s' if i['vagas'] > 1 else ''}."
        if i.get("observacao"):
            extra += f" {i['observacao']}."
        return Resultado(True, f"{_resumo_imovel(i)}, para {i['finalidade']}.{extra}", dados=i)
    alvo_bairro = b.normal(bairro)
    achados = []
    for i in imoveis:
        if i.get("situacao") != "disponível":
            continue
        if alvo_bairro and alvo_bairro not in b.normal(i.get("bairro", "")):
            continue
        if preco_max and i["preco"] > float(preco_max):
            continue
        if quartos_min and int(i.get("quartos") or 0) < int(quartos_min):
            continue
        if tipo and i["tipo"] != tipo:
            continue
        if finalidade and i["finalidade"] != finalidade:
            continue
        if area_min and float(i.get("area") or 0) < float(area_min):
            continue
        achados.append(i)
    if not achados:
        if not imoveis:
            return Resultado(True, "Sua carteira ainda está vazia. Me diga um imóvel para cadastrar.")
        return Resultado(True, "Não tenho imóvel disponível com esses filtros.", dados=[])
    achados.sort(key=lambda i: i["preco"])
    falados = "; ".join(_resumo_imovel(i) for i in achados[:5])
    extra = f" E mais {len(achados) - 5}." if len(achados) > 5 else ""
    n = len(achados)
    return Resultado(True, f"{n} imóve{'is' if n > 1 else 'l'}: {falados}.{extra}", dados=achados)


@plugin.ferramenta(
    descricao=("Muda a situação de um imóvel da carteira: vendido, alugado, reservado, "
               "suspenso ou de volta a disponível. Imóvel que não está disponível sai das buscas."),
    parametros={"codigo": {"type": "string"},
                "situacao": {"type": "string",
                             "enum": ["disponível", "reservado", "vendido", "alugado", "suspenso"]}},
    obrigatorios=["codigo", "situacao"], nivel="avisa")
def corretor_imovel_situacao(codigo: str, situacao: str) -> Resultado:
    if situacao not in ("disponível", "reservado", "vendido", "alugado", "suspenso"):
        return Resultado(False, "A situação pode ser disponível, reservado, vendido, alugado ou suspenso.")
    with banco.mudar() as d:
        i = _achar_imovel(d["imoveis"], codigo)
        if not i:
            return Resultado(False, f"Não achei o imóvel {codigo}.")
        i["situacao"] = situacao
    return Resultado(True, f"O {i['codigo']} agora está {situacao}.")


# ------------------------------------------------------------------ visitas

@plugin.ferramenta(
    descricao=("Marca uma visita de cliente a um imóvel, com dia e hora. Se bater com outra "
               "visita, não marca e sugere horários livres; marque mesmo assim só se o "
               "corretor pedir."),
    parametros={
        "imovel": {"type": "string", "description": "Código ou apelido do imóvel."},
        "cliente": {"type": "string", "description": "Nome do cliente (só o nome)."},
        "data": {"type": "string", "description": "'amanhã', 'sexta', '15/12'."},
        "hora": {"type": "string", "description": "15h, 15:30"},
        "duracao": {"type": "integer", "minimum": 10, "maximum": 300, "description": "Minutos, se não for a duração padrão."},
        "mesmo_assim": {"type": "boolean", "description": "Marcar mesmo batendo com outra visita."},
    },
    obrigatorios=["imovel", "cliente", "data", "hora"])
def corretor_visita_marcar(imovel: str, cliente: str, data: str, hora: str,
                           duracao: int = 0, mesmo_assim: bool = False) -> Resultado:
    dia, h = b.ler_data(data), b.ler_hora(hora)
    if not dia or not h:
        return Resultado(False, "Preciso do dia e da hora da visita.")
    if dia < b.hoje() or (dia == b.hoje() and h < b.agora().strftime("%H:%M")):
        return Resultado(False, "Esse horário já passou. Diga outro dia ou hora.")
    duracao = int(duracao or _cfg_num("duracao_visita", 60))
    with banco.mudar() as d:
        im = _achar_imovel(d["imoveis"], imovel)
        nome_imovel = im["codigo"] if im else imovel.strip()
        batida = b.conflito(d["visitas"], dia.isoformat(), h, duracao)
        if batida and not mesmo_assim:
            livres = b.horarios_livres(d["visitas"], dia.isoformat(),
                                       plugin.configuracao("abre", "08:00"),
                                       plugin.configuracao("fecha", "19:00"), duracao, passo=30,
                                       depois_de=b.agora().strftime("%H:%M") if dia == b.hoje() else None)
            sugestao = (" Livres: " + b.lista_falada([b.hora_falada(x) for x in livres[:4]], "ou") + "."
                        if livres else " Não sobrou horário livre nesse dia.")
            return Resultado(False, f"Bate com a visita de {batida['cliente']} no {batida['imovel']} "
                                    f"às {b.hora_falada(batida['hora'])}.{sugestao}",
                             dados={"livres": livres})
        d["visitas"].append({"id": banco.novo_id(d), "imovel": nome_imovel,
                             "cliente": cliente.strip(), "data": dia.isoformat(), "hora": h,
                             "duracao": duracao, "cancelado": False})
    msg = f"Visita de {cliente.strip()} no {nome_imovel} marcada para {b.data_falada(dia)} às {b.hora_falada(h)}."
    if not im:
        msg += " Esse imóvel não está cadastrado."
    elif im.get("situacao") != "disponível":
        msg += f" Atenção: ele está {im['situacao']}."
    if batida:
        msg += f" Ficou junto com a visita de {batida['cliente']}."
    plugin.mostrar(f"🏠 {b.data_curta(dia)} {h} · {cliente.strip()} · {nome_imovel}")
    return Resultado(True, msg)


@plugin.ferramenta(
    descricao=("Lista as visitas marcadas: de um dia ('hoje', 'amanhã', 'sexta') ou dos "
               "próximos dias. Pode filtrar por cliente ou imóvel."),
    parametros={"data": {"type": "string", "description": "Um dia só. Vazio = próximos dias."},
                "dias": {"type": "integer", "minimum": 1, "maximum": 60},
                "cliente": {"type": "string"}, "imovel": {"type": "string"}})
def corretor_visitas(data: str = "", dias: int = 7, cliente: str = "",
                     imovel: str = "") -> Resultado:
    hj = b.hoje()
    if data.strip():
        dia = b.ler_data(data)
        if not dia:
            return Resultado(False, "Não entendi o dia.")
        de, ate = dia, dia
    else:
        de, ate = hj, hj + timedelta(days=int(dias))
    itens = []
    for v in banco.ler()["visitas"]:
        if v.get("cancelado"):
            continue
        dv = date.fromisoformat(v["data"])
        if not (de <= dv <= ate):
            continue
        if cliente and b.normal(cliente) not in b.normal(v["cliente"]):
            continue
        if imovel and b.normal(imovel) not in b.normal(v["imovel"]):
            continue
        itens.append(v)
    quando = b.data_falada(de) if de == ate else f"nos próximos {dias} dias"
    if not itens:
        return Resultado(True, f"Nenhuma visita {quando}.", dados=[])
    itens.sort(key=lambda v: (v["data"], v["hora"]))
    partes = []
    for v in itens[:6]:
        dia_txt = "" if de == ate else b.data_falada(date.fromisoformat(v["data"])) + " "
        partes.append(f"{dia_txt}às {b.hora_falada(v['hora'])}, {v['cliente']} no {v['imovel']}")
    extra = f" E mais {len(itens) - 6}." if len(itens) > 6 else ""
    return Resultado(True, f"Visitas {quando}: " + "; ".join(partes) + "." + extra, dados=itens)


@plugin.ferramenta(
    descricao="Desmarca uma visita marcada, pelo nome do cliente (e o dia, se tiver mais de uma).",
    parametros={"cliente": {"type": "string"}, "data": {"type": "string"},
                "imovel": {"type": "string"}},
    obrigatorios=["cliente"], nivel="avisa")
def corretor_visita_cancelar(cliente: str, data: str = "", imovel: str = "") -> Resultado:
    dia = b.ler_data(data) if data.strip() else None
    with banco.mudar() as d:
        cand = [v for v in d["visitas"] if not v.get("cancelado")
                and b.normal(cliente) in b.normal(v["cliente"])
                and v["data"] >= b.hoje().isoformat()]
        if dia:
            cand = [v for v in cand if v["data"] == dia.isoformat()]
        if imovel:
            cand = [v for v in cand if b.normal(imovel) in b.normal(v["imovel"])] or cand
        if not cand:
            return Resultado(False, f"Não achei visita marcada de {cliente}.")
        cand.sort(key=lambda v: (v["data"], v["hora"]))
        v = cand[0]
        v["cancelado"] = True
    return Resultado(True, f"Desmarquei a visita de {v['cliente']} no {v['imovel']}, "
                           f"{b.data_falada(date.fromisoformat(v['data']))} às {b.hora_falada(v['hora'])}.")


# ------------------------------------------------------------------ financiamento

def taxa_mensal(juros_ano_pct: float) -> float:
    """Taxa efetiva anual em % -> taxa mensal equivalente (fração)."""
    return (1 + juros_ano_pct / 100) ** (1 / 12) - 1


def simular_sac(principal: float, meses: int, i: float) -> dict:
    amort = principal / meses
    primeira = amort + principal * i
    ultima = amort + amort * i
    juros = i * amort * meses * (meses + 1) / 2          # soma dos juros sobre o saldo
    return {"primeira": round(primeira, 2), "ultima": round(ultima, 2),
            "total": round(principal + juros, 2), "juros": round(juros, 2)}


def simular_price(principal: float, meses: int, i: float) -> dict:
    pmt = principal / meses if i == 0 else principal * i / (1 - (1 + i) ** -meses)
    total = pmt * meses
    return {"primeira": round(pmt, 2), "ultima": round(pmt, 2), "total": round(total, 2),
            "juros": round(total - principal, 2)}


@plugin.ferramenta(
    descricao=("Simula um financiamento imobiliário nos sistemas SAC e PRICE: primeira e última "
               "parcela, total pago e renda mínima aproximada. Recebe valor do imóvel (ou o "
               "código de um imóvel cadastrado), entrada, prazo em anos e juros ao ano. É só "
               "estimativa: não tem seguros, taxas nem correção e não substitui a simulação do banco."),
    parametros={
        "valor": {"type": "number", "description": "Valor do imóvel em reais."},
        "imovel": {"type": "string", "description": "Código de um imóvel cadastrado, no lugar do valor."},
        "entrada": {"type": "number", "description": "Entrada em reais."},
        "entrada_percentual": {"type": "number", "description": "Entrada em % do valor, se falar assim."},
        "prazo_anos": {"type": "number", "minimum": 1, "maximum": 35},
        "juros_ano": {"type": "number", "description": "Juros efetivos ao ano, em %. Vazio = o configurado."},
        "sistema": {"type": "string", "enum": ["ambos", "sac", "price"]},
    })
def corretor_financiamento(valor: float = 0, imovel: str = "", entrada: float = 0,
                           entrada_percentual: float = 0, prazo_anos: float = 0,
                           juros_ano: float | None = None, sistema: str = "ambos") -> Resultado:
    if not valor and imovel.strip():
        im = _achar_imovel(banco.ler()["imoveis"], imovel)
        if not im:
            return Resultado(False, f"Não achei o imóvel {imovel}.")
        valor = im["preco"]
    valor = float(valor or 0)
    if valor <= 0:
        return Resultado(False, "Qual o valor do imóvel?")
    if entrada_percentual and not entrada:
        entrada = valor * float(entrada_percentual) / 100
    entrada = float(entrada or 0)
    if entrada < 0 or entrada >= valor:
        return Resultado(False, "A entrada precisa ser menor que o valor do imóvel.")
    anos = float(prazo_anos or _cfg_num("prazo_anos", 30))
    if not 1 <= anos <= 35:
        return Resultado(False, "O prazo precisa ficar entre 1 e 35 anos.")
    juros = _cfg_num("juros_ano", 11.5) if juros_ano is None else float(juros_ano)
    if not 0 <= juros <= 60:
        return Resultado(False, "Essa taxa de juros não parece certa. Diga a taxa ao ano, em porcentagem.")
    meses = int(round(anos * 12))
    principal = valor - entrada
    i = taxa_mensal(juros)
    sac, price = simular_sac(principal, meses, i), simular_price(principal, meses, i)
    comp = _cfg_num("comprometimento", 30) / 100
    partes = [f"Financiando {b.reais(principal)} em {meses} meses a {b.numero(juros, 2)}% ao ano"]
    if sistema in ("ambos", "sac"):
        partes.append(f"No SAC, a primeira parcela é {b.reais(sac['primeira'])}, a última "
                      f"{b.reais(sac['ultima'])} e o total pago {b.reais(sac['total'])}")
    if sistema in ("ambos", "price"):
        partes.append(f"Na PRICE, a parcela fixa é {b.reais(price['primeira'])} e o total pago "
                      f"{b.reais(price['total'])}")
    maior = sac["primeira"] if sistema in ("ambos", "sac") else price["primeira"]
    renda = maior / comp
    partes.append(f"Renda mínima perto de {b.reais(renda)}")
    plugin.mostrar(f"🏦 SAC {b.reais(sac['primeira'])} → {b.reais(sac['ultima'])} · "
                   f"PRICE {b.reais(price['primeira'])} · {meses} meses")
    dados = {"valor": valor, "entrada": entrada, "financiado": principal, "meses": meses,
             "juros_ano": juros, "taxa_mensal": i, "sac": sac, "price": price,
             "renda_minima": round(renda, 2)}
    return Resultado(True, ". ".join(partes) + ". " + AVISO_SIMULACAO, dados=dados)
