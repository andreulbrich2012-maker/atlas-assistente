# SPDX-License-Identifier: MIT
"""Pacote Advogado: prazos processuais em dias úteis, audiências, modelos de peças e
jurisprudência sempre com fonte.

- Prazo (CPC art. 219, 220 e 224; CLT art. 775 e 775-A; CPP art. 798): exclui o dia do começo,
  inclui o do vencimento, pula fim de semana, feriados nacionais, os forenses da justiça
  escolhida, os feriados locais configurados e o recesso de 20/12 a 20/01. Na contagem corrida
  (penal) só o começo e o fim vão para o dia útil seguinte.
- Jurisprudência: o plugin NUNCA inventa julgado. Ele abre a busca oficial do tribunal e
  guarda só o que vier com tribunal, número e link.
- Tudo fica no PC, na pasta do plugin. Não substitui a conferência do(a) advogado(a).
"""
from __future__ import annotations

import urllib.parse
import webbrowser
from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "escritorio.json",
                {"prazos": [], "audiencias": [], "julgados": [], "seq": 0, "aviso_em": ""})

AVISO_CONFERIR = "Confira no calendário do tribunal."


# ------------------------------------------------------------------ calendário forense

def feriados_forenses(ano: int) -> dict:
    justica = plugin.configuracao("justica", "estadual")
    f = b.feriados_nacionais(ano, moveis_facultativos=True)
    if justica in ("federal", "trabalho"):
        # Lei 5.010/1966, art. 62 (vale para a Justiça Federal e a do Trabalho)
        p = b.pascoa(ano)
        f[p - timedelta(days=4)] = "Quarta-feira Santa"
        f[p - timedelta(days=3)] = "Quinta-feira Santa"
        f[date(ano, 8, 11)] = "Dia dos Cursos Jurídicos"
        f[date(ano, 11, 1)] = "Todos os Santos"
        f[date(ano, 12, 8)] = "Dia da Justiça"
    f.update(b.ler_feriados_extras(plugin.configuracao("feriados_locais", ""), ano))
    if plugin.configuracao("recesso", True):
        d = date(ano, 1, 1)
        while d <= date(ano, 1, 20):
            f.setdefault(d, "recesso forense")
            d += timedelta(days=1)
        d = date(ano, 12, 20)
        while d.year == ano:
            f.setdefault(d, "recesso forense")
            d += timedelta(days=1)
    return f


def calcular_prazo(inicio: date, dias: int, contagem: str) -> tuple[date, list]:
    """(vencimento, dias sem expediente que foram pulados)."""
    pulados = []
    if contagem == "corridos":
        sem_recesso = lambda ano: {d: n for d, n in feriados_forenses(ano).items()  # noqa: E731
                                   if n != "recesso forense"}
        comeco = b.proximo_dia_util(inicio + timedelta(days=1), sem_recesso)
        fim = comeco + timedelta(days=dias - 1)
        venc = b.proximo_dia_util(fim, sem_recesso)
        d = inicio + timedelta(days=1)
        while d <= venc:
            nome = sem_recesso(d.year).get(d)
            if nome:
                pulados.append((d, nome))
            d += timedelta(days=1)
        return venc, pulados
    venc = b.somar_dias_uteis(inicio, dias, feriados_forenses)
    d = inicio + timedelta(days=1)
    while d < venc:
        nome = feriados_forenses(d.year).get(d)
        if nome and d.weekday() < 5:
            pulados.append((d, nome))
        d += timedelta(days=1)
    return venc, pulados


# ------------------------------------------------------------------ prazos

@plugin.ferramenta(
    descricao=("Calcula o vencimento de um prazo processual (advogado). Dias úteis por padrão "
               "(CPC, CLT): exclui o dia da intimação, pula fins de semana, feriados nacionais, "
               "forenses, locais e o recesso de 20/12 a 20/01. 'corridos' para prazo penal. "
               "Se disser o processo, guarda o prazo para avisar depois."),
    parametros={
        "data": {"type": "string", "description": "Dia da intimação ou da publicação: 'hoje', '15/03', '2027-03-15'."},
        "dias": {"type": "integer", "minimum": 1, "maximum": 365},
        "contagem": {"type": "string", "enum": ["uteis", "corridos"]},
        "disponibilizado_no_dje": {"type": "boolean", "description": "True se a data é a da disponibilização no Diário eletrônico (a publicação é o dia útil seguinte)."},
        "processo": {"type": "string", "description": "Número ou apelido do processo/cliente, para guardar."},
        "descricao": {"type": "string", "description": "O que vence: contestação, recurso, manifestação..."},
    },
    obrigatorios=["data", "dias"])
def prazo_processual(data: str, dias: int, contagem: str = "uteis",
                     disponibilizado_no_dje: bool = False, processo: str = "",
                     descricao: str = "") -> Resultado:
    inicio = b.ler_data(data)
    if not inicio:
        return Resultado(False, "Não entendi a data da intimação. Diga, por exemplo, 15 de março.")
    if disponibilizado_no_dje:
        inicio = b.somar_dias_uteis(inicio, 1, feriados_forenses)       # data da publicação
    contagem = "corridos" if contagem == "corridos" else "uteis"
    venc, pulados = calcular_prazo(inicio, int(dias), contagem)
    tipo = "dias úteis" if contagem == "uteis" else "dias corridos"
    o_que = descricao.strip() or "O prazo"
    msg = f"{o_que[0].upper() + o_que[1:]} de {dias} {tipo} vence {b.data_falada(venc)}."
    if venc < b.hoje():
        msg = f"{o_que[0].upper() + o_que[1:]} de {dias} {tipo} venceu {b.data_falada(venc)}."
    dados = {"inicio": inicio.isoformat(), "vencimento": venc.isoformat(), "contagem": contagem,
             "pulados": [(d.isoformat(), n) for d, n in pulados]}
    if processo.strip():
        with banco.mudar() as d:
            d["prazos"].append({"id": banco.novo_id(d), "processo": processo.strip(),
                                "descricao": descricao.strip() or "prazo", "vence": venc.isoformat(),
                                "dias": dias, "contagem": contagem, "feito": False})
        msg += f" Guardei no processo {processo.strip()}."
    plugin.mostrar(f"⚖️ Vence {b.data_curta(venc)} ({dias} {tipo})")
    return Resultado(True, f"{msg} {AVISO_CONFERIR}", dados=dados)


@plugin.ferramenta(
    descricao=("Lista os prazos e audiências guardados que vencem nos próximos dias, e os "
               "prazos já vencidos sem baixa. Use para 'o que vence esta semana?'."),
    parametros={"dias": {"type": "integer", "minimum": 1, "maximum": 90},
                "processo": {"type": "string", "description": "Só deste processo/cliente."}})
def prazos_proximos(dias: int = 7, processo: str = "") -> Resultado:
    d = banco.ler()
    hj = b.hoje()
    ate = hj + timedelta(days=int(dias))
    filtro = b.normal(processo)
    itens = []
    for p in d["prazos"]:
        if p.get("feito") or (filtro and filtro not in b.normal(p["processo"])):
            continue
        v = date.fromisoformat(p["vence"])
        if v <= ate:
            itens.append((v, "", f"{p['descricao']} do {p['processo']}", v < hj))
    for a in d["audiencias"]:
        if filtro and filtro not in b.normal(a["processo"]):
            continue
        v = date.fromisoformat(a["data"])
        if hj <= v <= ate:
            itens.append((v, a["hora"], f"audiência {a['tipo']} do {a['processo']}".replace("  ", " "), False))
    if not itens:
        return Resultado(True, f"Nada vence nos próximos {dias} dias.")
    itens.sort()
    partes = []
    for v, h, texto, atrasado in itens[:6]:
        quando = b.data_falada(v) + (f" às {b.hora_falada(h)}" if h else "")
        partes.append(f"{texto}: {'VENCIDO ' if atrasado else ''}{quando}")
    extra = f" e mais {len(itens) - 6}" if len(itens) > 6 else ""
    return Resultado(True, "; ".join(partes) + extra + ".", dados=[i[2] for i in itens])


@plugin.ferramenta(
    descricao="Dá baixa num prazo guardado (já protocolado/cumprido).",
    parametros={"processo": {"type": "string"},
                "descricao": {"type": "string", "description": "Qual prazo, se o processo tiver mais de um."}},
    obrigatorios=["processo"], nivel="avisa")
def prazo_cumprido(processo: str, descricao: str = "") -> Resultado:
    with banco.mudar() as d:
        abertos = [p for p in d["prazos"] if not p.get("feito")
                   and b.normal(processo) in b.normal(p["processo"])]
        if descricao:
            abertos = [p for p in abertos if b.normal(descricao) in b.normal(p["descricao"])] or abertos
        if not abertos:
            return Resultado(False, f"Não achei prazo aberto do processo {processo}.")
        abertos.sort(key=lambda p: p["vence"])
        abertos[0]["feito"] = True
        p = abertos[0]
    return Resultado(True, f"Baixa dada: {p['descricao']} do {p['processo']}.")


# ------------------------------------------------------------------ audiências

@plugin.ferramenta(
    descricao="Marca uma audiência ou sessão de julgamento de um processo, com dia, hora e local.",
    parametros={"processo": {"type": "string"}, "data": {"type": "string"},
                "hora": {"type": "string", "description": "14h, 14:30"},
                "tipo": {"type": "string", "description": "conciliação, instrução, una, sustentação oral..."},
                "local": {"type": "string", "description": "Vara/fórum ou 'virtual'."}},
    obrigatorios=["processo", "data", "hora"])
def audiencia_marcar(processo: str, data: str, hora: str, tipo: str = "",
                     local: str = "") -> Resultado:
    dia, h = b.ler_data(data), b.ler_hora(hora)
    if not dia or not h:
        return Resultado(False, "Preciso do dia e da hora da audiência.")
    with banco.mudar() as d:
        batida = b.conflito(d["audiencias"], dia.isoformat(), h, 60)
        d["audiencias"].append({"id": banco.novo_id(d), "processo": processo.strip(),
                                "data": dia.isoformat(), "hora": h, "duracao": 60,
                                "tipo": tipo.strip(), "local": local.strip()})
    msg = f"Audiência {tipo + ' ' if tipo else ''}do {processo} marcada para {b.data_falada(dia)} às {b.hora_falada(h)}."
    if batida:
        msg += f" Atenção: bate com a do {batida['processo']} às {b.hora_falada(batida['hora'])}."
    return Resultado(True, msg.replace("  ", " "))


# ------------------------------------------------------------------ modelos

MODELOS = {
    "procuracao": ("Procuração ad judicia et extra", """PROCURAÇÃO AD JUDICIA ET EXTRA

OUTORGANTE: {cliente}, [nacionalidade], [estado civil], [profissão], inscrito(a) no CPF sob o nº [CPF], residente e domiciliado(a) em [endereço].

OUTORGADO(A): {advogado}, advogado(a), inscrito(a) na OAB/[UF] sob o nº [número], com escritório em [endereço profissional].

PODERES: pelo presente instrumento, o(a) outorgante nomeia e constitui o(a) outorgado(a) seu(sua) procurador(a), conferindo-lhe os poderes da cláusula ad judicia et extra, para o foro em geral, em qualquer juízo, instância ou tribunal, podendo propor as ações competentes e defendê-lo(a) nas contrárias, seguindo umas e outras até final decisão, usando os recursos legais e acompanhando-os, conferindo-lhe ainda poderes especiais para confessar, desistir, transigir, firmar compromissos ou acordos, receber e dar quitação, agindo em conjunto ou separadamente, podendo ainda substabelecer esta a outrem, com ou sem reservas de iguais poderes, especialmente para {objeto}.

{cidade}, {data}.

______________________________
{cliente}
"""),
    "substabelecimento": ("Substabelecimento", """SUBSTABELECIMENTO

Substabeleço, {reserva} reserva de iguais poderes, na pessoa de [nome do(a) advogado(a)], OAB/[UF] nº [número], os poderes que me foram conferidos por {cliente} nos autos do processo nº {processo}.

{cidade}, {data}.

______________________________
{advogado} – OAB/[UF] [número]
"""),
    "juntada": ("Petição de juntada", """EXCELENTÍSSIMO(A) SENHOR(A) DOUTOR(A) JUIZ(A) DE DIREITO DA [__] VARA [__] DA COMARCA DE [__]

Processo nº {processo}

{cliente}, já qualificado(a) nos autos em epígrafe, por seu(sua) advogado(a) que esta subscreve, vem, respeitosamente, à presença de Vossa Excelência, requerer a juntada de {objeto}, para os devidos fins.

Termos em que pede deferimento.

{cidade}, {data}.

______________________________
{advogado} – OAB/[UF] [número]
"""),
    "notificacao": ("Notificação extrajudicial", """NOTIFICAÇÃO EXTRAJUDICIAL

NOTIFICANTE: {cliente}, [qualificação].
NOTIFICADO(A): [nome], [qualificação e endereço].

Pela presente, o(a) notificante, por seu(sua) advogado(a), vem NOTIFICAR Vossa Senhoria acerca de {objeto}, concedendo o prazo de [__] dias, a contar do recebimento desta, para [providência], sob pena de serem adotadas as medidas judiciais cabíveis.

{cidade}, {data}.

______________________________
{advogado} – OAB/[UF] [número]
"""),
    "honorarios": ("Contrato de honorários advocatícios", """CONTRATO DE PRESTAÇÃO DE SERVIÇOS ADVOCATÍCIOS

CONTRATANTE: {cliente}, [qualificação].
CONTRATADO(A): {advogado}, OAB/[UF] nº [número], [endereço profissional].

CLÁUSULA 1ª – DO OBJETO: o(a) contratado(a) prestará serviços advocatícios para {objeto}.
CLÁUSULA 2ª – DOS HONORÁRIOS: pelos serviços, o(a) contratante pagará [valor/percentual], da seguinte forma: [forma de pagamento]. Os honorários de sucumbência pertencem ao(à) advogado(a) (Lei 8.906/1994, art. 23).
CLÁUSULA 3ª – DAS DESPESAS: custas, emolumentos e demais despesas correm por conta do(a) contratante.
CLÁUSULA 4ª – DA RESCISÃO: [condições].
CLÁUSULA 5ª – DO FORO: fica eleito o foro da comarca de [__].

{cidade}, {data}.

______________________________          ______________________________
{cliente}                                {advogado}
"""),
    "hipossuficiencia": ("Declaração de hipossuficiência", """DECLARAÇÃO DE HIPOSSUFICIÊNCIA

Eu, {cliente}, [qualificação], declaro, para os fins do art. 99 do Código de Processo Civil, que não tenho condições de arcar com as custas do processo e os honorários advocatícios sem prejuízo do meu sustento e de minha família.

{cidade}, {data}.

______________________________
{cliente}
"""),
}


@plugin.ferramenta(
    descricao=("Cria um modelo de peça ou documento para o(a) advogado(a) revisar: procuração, "
               "substabelecimento, petição de juntada, notificação extrajudicial, contrato de "
               "honorários ou declaração de hipossuficiência. Os campos que faltam ficam [entre colchetes]."),
    parametros={"tipo": {"type": "string", "enum": list(MODELOS)},
                "cliente": {"type": "string"}, "processo": {"type": "string"},
                "objeto": {"type": "string", "description": "Para quê: a ação, o documento a juntar, o assunto da notificação..."},
                "sem_reserva": {"type": "boolean", "description": "Substabelecimento sem reserva de poderes."}},
    obrigatorios=["tipo"])
def modelo_peca(tipo: str, cliente: str = "", processo: str = "", objeto: str = "",
                sem_reserva: bool = False) -> Resultado:
    if tipo not in MODELOS:
        return Resultado(False, "Tenho modelos de procuração, substabelecimento, juntada, notificação, honorários e hipossuficiência.")
    titulo, texto = MODELOS[tipo]
    hj = b.hoje()
    preenchido = texto.format(
        cliente=cliente.strip() or "[NOME DO CLIENTE]",
        advogado=plugin.configuracao("advogado", "") or "[NOME DO(A) ADVOGADO(A)]",
        processo=processo.strip() or "[número do processo]",
        objeto=objeto.strip() or "[objeto]",
        cidade=plugin.configuracao("cidade", "") or plugin.usuario.get("cidade") or "[cidade]",
        data=f"{hj.day} de {b.MESES[hj.month - 1]} de {hj.year}",
        reserva="sem" if sem_reserva else "com")
    aviso = "<!-- Modelo gerado pelo Atlas. Revise tudo antes de usar: não substitui o trabalho do(a) advogado(a). -->\n\n"
    destino = b.salvar_texto(plugin.pasta / "modelos", f"{titulo} {cliente}", aviso + preenchido)
    plugin.mostrar(f"📄 {destino}")
    faltam = preenchido.count("[")
    return Resultado(True, f"{titulo} pronto, com {faltam} campos para completar. Está na pasta de modelos do Atlas.",
                     dados={"arquivo": str(destino)})


# ------------------------------------------------------------------ jurisprudência

BUSCAS = {
    "stf": "https://jurisprudencia.stf.jus.br/pages/search?base=acordaos&queryString={q}",
    "stj": "https://scon.stj.jus.br/SCON/pesquisar.jsp?livre={q}",
    "tst": "https://jurisprudencia.tst.jus.br/?q={q}",
    "cjf": "https://www2.cjf.jus.br/jurisprudencia/unificada/?q={q}",
}


@plugin.ferramenta(
    descricao=("Pesquisa jurisprudência COM FONTE: primeiro nos julgados que o(a) advogado(a) já "
               "guardou e depois abre a busca oficial do tribunal (STF, STJ, TST ou CJF) no "
               "navegador. Nunca cite julgado de memória: use esta ferramenta."),
    parametros={"tema": {"type": "string"},
                "tribunal": {"type": "string", "enum": list(BUSCAS)}},
    obrigatorios=["tema"])
def jurisprudencia_pesquisar(tema: str, tribunal: str = "stj") -> Resultado:
    palavras = [p for p in b.normal(tema).split() if len(p) > 3]
    guardados = [j for j in banco.ler()["julgados"]
                 if palavras and all(p in b.normal(j["tema"] + " " + j["resumo"]) for p in palavras)]
    url = BUSCAS.get(tribunal, BUSCAS["stj"]).format(q=urllib.parse.quote(tema))
    aberto = webbrowser.open(url)
    msg = ""
    if guardados:
        g = guardados[:3]
        msg = "Você já guardou: " + "; ".join(f"{j['tribunal'].upper()} {j['numero']} ({j['resumo'][:80]})" for j in g) + ". "
    msg += f"Abri a busca oficial do {tribunal.upper()}." if aberto else f"Busca oficial: {url}"
    return Resultado(True, msg, dados={"url": url, "guardados": guardados[:3]})


@plugin.ferramenta(
    descricao=("Guarda um julgado na biblioteca do escritório. Só aceita com tribunal, número do "
               "processo/acórdão e link da fonte oficial."),
    parametros={"tribunal": {"type": "string"}, "numero": {"type": "string"},
                "tema": {"type": "string"}, "resumo": {"type": "string", "description": "A tese em uma ou duas frases."},
                "link": {"type": "string"}},
    obrigatorios=["tribunal", "numero", "tema", "link"])
def jurisprudencia_guardar(tribunal: str, numero: str, tema: str, link: str,
                           resumo: str = "") -> Resultado:
    if not link.strip().lower().startswith(("http://", "https://")):
        return Resultado(False, "Só guardo julgado com o link da fonte oficial.")
    with banco.mudar() as d:
        d["julgados"].append({"tribunal": tribunal.strip(), "numero": numero.strip(),
                              "tema": tema.strip(), "resumo": resumo.strip(), "link": link.strip(),
                              "guardado": b.hoje().isoformat()})
    return Resultado(True, f"Guardei o {tribunal.upper()} {numero} sobre {tema}.")


# ------------------------------------------------------------------ aviso do dia

@plugin.ao("acordou")
def aviso_do_dia(**_):
    """Uma vez por dia, na ilha (sem falar): prazos que vencem hoje ou amanhã."""
    if not plugin.configuracao("avisar_prazos", True):
        return
    hj = b.hoje()
    with banco.mudar() as d:
        if d.get("aviso_em") == hj.isoformat():
            return
        d["aviso_em"] = hj.isoformat()
        perto = [p for p in d["prazos"] if not p.get("feito")
                 and date.fromisoformat(p["vence"]) <= hj + timedelta(days=1)]
    if perto:
        plugin.mostrar("⚖️ Prazos: " + ", ".join(
            f"{p['processo']} {b.data_falada(date.fromisoformat(p['vence']))}" for p in perto[:3]))
