# SPDX-License-Identifier: MIT
"""Pacote Escritório e reuniões: notas durante a reunião, ata com tarefas, tarefas pendentes
por pessoa e horário bom para todos (com fusos).

- Quem escreve o resumo e separa as tarefas é o Haiku: o plugin devolve as notas cruas e
  depois GUARDA a ata (.md) e as tarefas que ele mandar.
- Horário comum: cada participante diz as janelas livres no horário DELE ("9-12, 14-18") e a
  cidade ou fuso; o plugin converte tudo para o fuso do usuário (zoneinfo) e cruza.
- Tudo fica no PC, na pasta do plugin.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "escritorio.json",
                {"reunioes": [], "atual": None, "tarefas": [], "seq": 0})

# cidade (sem acento, minúscula) -> fuso IANA. Só as principais; também aceita o nome IANA.
CIDADES = {
    # Brasil
    "brasilia": "America/Sao_Paulo", "sao paulo": "America/Sao_Paulo",
    "rio de janeiro": "America/Sao_Paulo", "rio": "America/Sao_Paulo",
    "belo horizonte": "America/Sao_Paulo", "curitiba": "America/Sao_Paulo",
    "florianopolis": "America/Sao_Paulo",
    "goiania": "America/Sao_Paulo", "vitoria": "America/Sao_Paulo", "campinas": "America/Sao_Paulo",
    "salvador": "America/Bahia", "recife": "America/Recife", "fortaleza": "America/Fortaleza",
    "natal": "America/Fortaleza", "joao pessoa": "America/Fortaleza", "teresina": "America/Fortaleza",
    "sao luis": "America/Fortaleza", "maceio": "America/Maceio", "aracaju": "America/Maceio",
    "belem": "America/Belem", "macapa": "America/Belem", "palmas": "America/Araguaina",
    "manaus": "America/Manaus", "boa vista": "America/Boa_Vista",
    "porto velho": "America/Porto_Velho", "cuiaba": "America/Cuiaba",
    "campo grande": "America/Campo_Grande", "rio branco": "America/Rio_Branco",
    "fernando de noronha": "America/Noronha", "noronha": "America/Noronha",
    # Américas
    "nova york": "America/New_York", "nova iorque": "America/New_York", "new york": "America/New_York",
    "miami": "America/New_York", "washington": "America/New_York", "boston": "America/New_York",
    "orlando": "America/New_York", "toronto": "America/Toronto", "chicago": "America/Chicago",
    "dallas": "America/Chicago", "houston": "America/Chicago", "denver": "America/Denver",
    "los angeles": "America/Los_Angeles", "sao francisco": "America/Los_Angeles",
    "san francisco": "America/Los_Angeles", "seattle": "America/Los_Angeles",
    "vancouver": "America/Vancouver", "cidade do mexico": "America/Mexico_City",
    "buenos aires": "America/Argentina/Buenos_Aires", "montevideu": "America/Montevideo",
    "santiago": "America/Santiago", "assuncao": "America/Asuncion", "lima": "America/Lima",
    "bogota": "America/Bogota", "caracas": "America/Caracas", "la paz": "America/La_Paz",
    # Europa e África
    "lisboa": "Europe/Lisbon", "porto": "Europe/Lisbon", "londres": "Europe/London",
    "dublin": "Europe/Dublin", "madri": "Europe/Madrid", "madrid": "Europe/Madrid",
    "barcelona": "Europe/Madrid", "paris": "Europe/Paris", "berlim": "Europe/Berlin",
    "munique": "Europe/Berlin", "amsterda": "Europe/Amsterdam", "bruxelas": "Europe/Brussels",
    "zurique": "Europe/Zurich", "genebra": "Europe/Zurich", "roma": "Europe/Rome",
    "milao": "Europe/Rome", "viena": "Europe/Vienna", "varsovia": "Europe/Warsaw",
    "estocolmo": "Europe/Stockholm", "atenas": "Europe/Athens", "istambul": "Europe/Istanbul",
    "moscou": "Europe/Moscow", "luanda": "Africa/Luanda", "maputo": "Africa/Maputo",
    "joanesburgo": "Africa/Johannesburg", "cairo": "Africa/Cairo", "lagos": "Africa/Lagos",
    # Ásia e Oceania
    "dubai": "Asia/Dubai", "tel aviv": "Asia/Jerusalem", "mumbai": "Asia/Kolkata",
    "nova delhi": "Asia/Kolkata", "bangalore": "Asia/Kolkata", "singapura": "Asia/Singapore",
    "hong kong": "Asia/Hong_Kong", "xangai": "Asia/Shanghai", "pequim": "Asia/Shanghai",
    "shenzhen": "Asia/Shanghai", "taipei": "Asia/Taipei", "seul": "Asia/Seoul",
    "toquio": "Asia/Tokyo", "sydney": "Australia/Sydney", "melbourne": "Australia/Melbourne",
    "auckland": "Pacific/Auckland",
}
PADRAO_FUSO = "America/Sao_Paulo"


def ler_fuso(texto):
    """Cidade, nome IANA ('Europe/Lisbon') ou 'UTC-3'/'GMT+1' -> tzinfo. None se não conhece."""
    t = str(texto or "").strip()
    if not t:
        return None
    if "/" in t:
        try:
            return ZoneInfo(t)
        except Exception:
            return None
    n = b.normal(t)
    m = re.fullmatch(r"(?:utc|gmt)\s*([+-]\d{1,2})(?::?(\d{2}))?", n)
    if m:
        h = int(m.group(1))
        mi = int(m.group(2) or 0) * (1 if h >= 0 else -1)
        return timezone(timedelta(hours=h, minutes=mi))
    if n in ("utc", "gmt"):
        return timezone.utc
    if n in CIDADES:
        return ZoneInfo(CIDADES[n])
    n2 = re.split(r"[,(-]", n)[0].strip()             # "lisboa, portugal" -> "lisboa"
    if n2 in CIDADES:
        return ZoneInfo(CIDADES[n2])
    return None


def meu_fuso():
    for t in (plugin.configuracao("cidade_fuso", ""), plugin.usuario.get("cidade", "")):
        z = ler_fuso(t)
        if z:
            return z
    return ZoneInfo(PADRAO_FUSO)


def nome_fuso(z) -> str:
    return getattr(z, "key", None) or str(z)


def ler_janelas(texto) -> list[tuple[int, int]] | None:
    """'9-12, 14h às 18h30' -> [(540, 720), (840, 1110)] em minutos do dia. None se não entendeu."""
    hora = r"(\d{1,2}(?:[h:]\d{2})?h?)"
    t = b.normal(texto).replace("meio-dia", "12").replace("meio dia", "12")
    achadas = re.findall(hora + r"\s*(?:-|–|a|as|ate)\s*" + hora, t)
    if not achadas:
        return None
    janelas = []
    for ini, fim in achadas:
        a = 1440 if re.fullmatch(r"24h?(?:[h:]00)?", ini) else b.ler_hora(ini)
        z = 1440 if re.fullmatch(r"24h?(?:[h:]00)?", fim) else b.ler_hora(fim)
        if a is None or z is None:
            return None
        a = a if isinstance(a, int) else b.minutos(a)
        z = z if isinstance(z, int) else b.minutos(z)
        if z <= a:
            z += 1440                                  # 22-2: vira a noite
        janelas.append((a, z))
    return janelas


def _juntar(intervalos):
    out = []
    for a, z in sorted(intervalos):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], z))
        else:
            out.append((a, z))
    return out


def _cruzar(x, y):
    out, i, j = [], 0, 0
    while i < len(x) and j < len(y):
        a, z = max(x[i][0], y[j][0]), min(x[i][1], y[j][1])
        if a < z:
            out.append((a, z))
        if x[i][1] < y[j][1]:
            i += 1
        else:
            j += 1
    return out


def _hora(dt: datetime, base: date) -> str:
    h = b.hora_falada(dt.strftime("%H:%M"))
    if dt.date() != base:
        h += f" de {b.data_falada(dt.date(), base)}" if abs((dt.date() - base).days) > 1 else \
            (" do dia seguinte" if dt.date() > base else " do dia anterior")
    return h


# ------------------------------------------------------------------ reunião e notas

def _reuniao_atual(d, criar_titulo=None):
    r = next((x for x in d["reunioes"] if x["id"] == d.get("atual")), None)
    if r is None and criar_titulo is not None:
        agora = b.agora()
        r = {"id": banco.novo_id(d), "titulo": criar_titulo or f"Reunião de {b.data_curta(agora.date())}",
             "inicio": agora.isoformat(timespec="minutes"), "notas": [], "participantes": [],
             "ata": ""}
        d["reunioes"].append(r)
        d["atual"] = r["id"]
    return r


@plugin.ferramenta(
    descricao=("Anota um ponto durante uma reunião de trabalho (decisão, ideia, quem vai fazer o "
               "quê). Se não houver reunião aberta, começa uma. Use para 'anota aí', "
               "'começa a reunião de planejamento', 'registra que decidimos X'."),
    parametros={"texto": {"type": "string", "description": "O que anotar, como foi dito."},
                "reuniao": {"type": "string", "description": "Título da reunião, se estiver começando uma."},
                "participantes": {"type": "array", "items": {"type": "string"},
                                  "description": "Quem está na reunião, se disserem."}},
    obrigatorios=[])
def escritorio_anotar(texto: str = "", reuniao: str = "", participantes: list | None = None) -> Resultado:
    with banco.mudar() as d:
        ja_tinha = d.get("atual") is not None
        r = _reuniao_atual(d, criar_titulo=reuniao.strip())
        for p in participantes or []:
            if str(p).strip() and str(p).strip() not in r["participantes"]:
                r["participantes"].append(str(p).strip())
        if texto.strip():
            r["notas"].append({"hora": b.agora().strftime("%H:%M"), "texto": texto.strip()})
        n, titulo = len(r["notas"]), r["titulo"]
    if not texto.strip():
        return Resultado(True, f"{'Reunião já estava aberta' if ja_tinha else 'Comecei a reunião'}: {titulo}. Pode ditar.")
    plugin.mostrar(f"📝 {texto.strip()[:80]}")
    if ja_tinha:
        return Resultado(True, f"Anotado. São {n} notas.")
    return Resultado(True, f"Comecei a {titulo} e anotei.")


@plugin.ferramenta(
    descricao=("Devolve as notas da reunião aberta (ou da última) para VOCÊ resumir. Use quando "
               "a reunião acabar ou pedirem a ata/resumo: leia as notas, escreva o resumo, "
               "separe as tarefas (descrição, responsável, prazo) e chame escritorio_salvar_ata."),
    parametros={})
def escritorio_notas_reuniao() -> Resultado:
    d = banco.ler()
    r = next((x for x in d["reunioes"] if x["id"] == d.get("atual")), None) or \
        (d["reunioes"][-1] if d["reunioes"] else None)
    if not r or not r["notas"]:
        return Resultado(False, "Não tenho notas de reunião. Diga 'anota aí' durante a reunião.")
    linhas = "\n".join(f"[{n['hora']}] {n['texto']}" for n in r["notas"])
    quem = f" Participantes: {', '.join(r['participantes'])}." if r["participantes"] else ""
    msg = (f"Notas da {r['titulo']} ({len(r['notas'])}).{quem}\n{linhas[:6000]}\n"
           "Agora resuma, separe as tarefas e chame escritorio_salvar_ata. Hoje é "
           f"{b.data_curta(b.hoje())}.")
    return Resultado(True, msg, dados={"reuniao": r["id"], "titulo": r["titulo"]})


@plugin.ferramenta(
    descricao=("Salva a ata da reunião num arquivo .md: o resumo que você escreveu e as tarefas "
               "com responsável e prazo. Fecha a reunião aberta e guarda as tarefas para cobrar "
               "depois. Chame depois de escritorio_notas_reuniao."),
    parametros={"resumo": {"type": "string", "description": "Resumo da reunião em poucas frases ou tópicos."},
                "tarefas": {"type": "array", "items": {"type": "object", "properties": {
                    "descricao": {"type": "string"},
                    "responsavel": {"type": "string"},
                    "prazo": {"type": "string", "description": "'sexta', '15/12', 'sem prazo'."}},
                    "required": ["descricao"]}},
                "titulo": {"type": "string"},
                "participantes": {"type": "array", "items": {"type": "string"}}},
    obrigatorios=["resumo"])
def escritorio_salvar_ata(resumo: str, tarefas: list | None = None, titulo: str = "",
                          participantes: list | None = None) -> Resultado:
    if not resumo.strip():
        return Resultado(False, "Preciso do resumo para salvar a ata.")
    hj = b.hoje()
    novas = []
    with banco.mudar() as d:
        r = next((x for x in d["reunioes"] if x["id"] == d.get("atual")), None)
        if r is None:
            r = _reuniao_atual(d, criar_titulo=titulo.strip())
        if titulo.strip():
            r["titulo"] = titulo.strip()
        for p in participantes or []:
            if str(p).strip() and str(p).strip() not in r["participantes"]:
                r["participantes"].append(str(p).strip())
        for t in tarefas or []:
            if not isinstance(t, dict) or not str(t.get("descricao", "")).strip():
                continue
            prazo_txt = str(t.get("prazo", "") or "").strip()
            prazo = b.ler_data(prazo_txt) if prazo_txt else None
            novas.append({"id": banco.novo_id(d), "descricao": str(t["descricao"]).strip(),
                          "responsavel": str(t.get("responsavel", "") or "").strip() or "sem responsável",
                          "prazo": prazo.isoformat() if prazo else "",
                          "prazo_texto": "" if prazo else prazo_txt,
                          "reuniao": r["id"], "feita": False, "criada": hj.isoformat()})
        d["tarefas"].extend(novas)
        linhas = [f"# {r['titulo']}", "",
                  f"Data: {b.data_curta(date.fromisoformat(r['inicio'][:10]))}"]
        if r["participantes"]:
            linhas.append(f"Participantes: {', '.join(r['participantes'])}")
        linhas += ["", "## Resumo", "", resumo.strip(), "", "## Tarefas", ""]
        if novas:
            linhas += ["| Tarefa | Responsável | Prazo |", "|---|---|---|"]
            for t in novas:
                pz = b.data_curta(date.fromisoformat(t["prazo"])) if t["prazo"] else (t["prazo_texto"] or "—")
                linhas.append(f"| {t['descricao']} | {t['responsavel']} | {pz} |")
        else:
            linhas.append("Nenhuma tarefa.")
        if r["notas"]:
            linhas += ["", "## Notas", ""] + [f"- {n['hora']} {n['texto']}" for n in r["notas"]]
        destino = b.salvar_texto(plugin.pasta / "atas", f"{hj.isoformat()} {r['titulo']}",
                                 "\n".join(linhas) + "\n")
        r["ata"] = str(destino)
        r["fim"] = b.agora().isoformat(timespec="minutes")
        d["atual"] = None
        titulo_final = r["titulo"]
    plugin.mostrar(f"📄 Ata: {destino}")
    msg = f"Ata da {titulo_final} salva"
    msg += f", com {len(novas)} {'tarefa' if len(novas) == 1 else 'tarefas'}." if novas else ", sem tarefas."
    return Resultado(True, msg, dados={"arquivo": str(destino), "tarefas": len(novas)})


# ------------------------------------------------------------------ tarefas

@plugin.ferramenta(
    descricao=("Lista as tarefas pendentes das reuniões, agrupadas por pessoa, com prazo e as "
               "atrasadas. Pode filtrar por uma pessoa. Use para 'o que está pendente?', "
               "'o que o Bruno ficou de fazer?'."),
    parametros={"pessoa": {"type": "string", "description": "Só as tarefas desta pessoa."}})
def escritorio_tarefas(pessoa: str = "") -> Resultado:
    hj = b.hoje()
    abertas = [t for t in banco.ler()["tarefas"] if not t.get("feita")]
    if pessoa.strip():
        alvo = b.normal(pessoa)
        abertas = [t for t in abertas if alvo in b.normal(t["responsavel"])
                   or b.normal(t["responsavel"]) in alvo]
    if not abertas:
        return Resultado(True, f"Nada pendente{' com ' + pessoa.strip() if pessoa.strip() else ''}.")
    por_pessoa: dict[str, list] = {}
    for t in sorted(abertas, key=lambda t: (t["prazo"] or "9999", t["id"])):
        por_pessoa.setdefault(t["responsavel"], []).append(t)
    partes = []
    for quem, ts in por_pessoa.items():
        itens = []
        for t in ts[:4]:
            if t["prazo"]:
                pz = date.fromisoformat(t["prazo"])
                quando = ("atrasada desde " if pz < hj else "até ") + b.data_falada(pz)
                itens.append(f"{t['descricao']} ({quando})")
            else:
                itens.append(t["descricao"] + (f" ({t['prazo_texto']})" if t["prazo_texto"] else ""))
        mais = f" e mais {len(ts) - 4}" if len(ts) > 4 else ""
        partes.append(f"{quem}: {'; '.join(itens)}{mais}")
    atrasadas = sum(1 for t in abertas if t["prazo"] and t["prazo"] < hj.isoformat())
    msg = ". ".join(partes) + "."
    if atrasadas:
        msg += f" {atrasadas} {'atrasada' if atrasadas == 1 else 'atrasadas'}."
    return Resultado(True, msg, dados=[{k: t[k] for k in ("id", "descricao", "responsavel", "prazo")}
                                       for t in abertas])


@plugin.ferramenta(
    descricao="Marca como concluída uma tarefa de reunião (pela descrição e/ou pela pessoa).",
    parametros={"descricao": {"type": "string", "description": "Pedaço da tarefa: 'orçamento'."},
                "pessoa": {"type": "string"}},
    obrigatorios=[], nivel="avisa")
def escritorio_concluir_tarefa(descricao: str = "", pessoa: str = "") -> Resultado:
    if not descricao.strip() and not pessoa.strip():
        return Resultado(False, "Qual tarefa? Diga um pedaço dela ou de quem é.")
    with banco.mudar() as d:
        abertas = [t for t in d["tarefas"] if not t.get("feita")]
        if pessoa.strip():
            alvo = b.normal(pessoa)
            abertas = [t for t in abertas if alvo in b.normal(t["responsavel"])]
        if descricao.strip():
            t = b.achar(abertas, descricao, campo="descricao")
            abertas = [t] if t else []
        if not abertas:
            return Resultado(False, "Não achei essa tarefa pendente.")
        if len(abertas) > 1:
            return Resultado(False, f"{pessoa.strip()} tem {len(abertas)} tarefas. Qual delas? " +
                             "; ".join(t["descricao"] for t in abertas[:4]) + ".")
        t = abertas[0]
        t["feita"] = True
        t["concluida"] = b.hoje().isoformat()
    return Resultado(True, f"Concluída: {t['descricao']} ({t['responsavel']}).")


# ------------------------------------------------------------------ horário bom para todos

@plugin.ferramenta(
    descricao=("Acha horários de reunião que servem para todos, mesmo em fusos diferentes. "
               "Cada participante tem as janelas livres no horário LOCAL dele ('9-12, 14-18') e a "
               "cidade ou fuso (vazio = mesmo fuso do usuário). Devolve os horários no fuso do "
               "usuário. Inclua o próprio usuário como participante se ele disser as janelas dele."),
    parametros={"participantes": {"type": "array", "items": {"type": "object", "properties": {
                    "nome": {"type": "string"},
                    "janelas": {"type": "string", "description": "Horas livres no horário dele: '9-12, 14-18'."},
                    "cidade": {"type": "string", "description": "Cidade ou fuso: 'Lisboa', 'Nova York', 'Europe/Lisbon', 'UTC-5'."}},
                    "required": ["nome", "janelas"]}},
                "duracao": {"type": "integer", "minimum": 10, "maximum": 600, "description": "Minutos."},
                "data": {"type": "string", "description": "Dia da reunião: 'amanhã', '15/12'. Padrão: hoje."}},
    obrigatorios=["participantes"])
def escritorio_horario_comum(participantes: list, duracao: int = 60, data: str = "") -> Resultado:
    dia = b.ler_data(data) if data.strip() else b.hoje()
    if not dia:
        return Resultado(False, "Não entendi o dia da reunião.")
    if not participantes:
        return Resultado(False, "Diga quem participa e as horas livres de cada um.")
    meu = meu_fuso()
    zero = datetime.combine(dia, time(0), tzinfo=meu)
    comum = None
    for p in participantes:
        if not isinstance(p, dict):
            return Resultado(False, "Preciso do nome e das horas livres de cada participante.")
        nome = str(p.get("nome", "") or "alguém").strip()
        janelas = ler_janelas(p.get("janelas", ""))
        if not janelas:
            return Resultado(False, f"Não entendi as horas livres de {nome}. Diga assim: 9 às 12 e 14 às 18.")
        cidade = str(p.get("cidade", "") or "").strip()
        z = ler_fuso(cidade) if cidade else meu
        if z is None:
            return Resultado(False, f"Não conheço o fuso de {cidade}. Diga uma cidade grande perto ou o fuso, tipo UTC-5.")
        meia_noite = datetime.combine(dia, time(0), tzinfo=z)
        ints = []
        for a, f in janelas:
            ini = meia_noite + timedelta(minutes=a)
            fim = meia_noite + timedelta(minutes=f)
            ints.append((int((ini - zero).total_seconds() // 60), int((fim - zero).total_seconds() // 60)))
        ints = _juntar(ints)
        comum = ints if comum is None else _cruzar(comum, ints)
    duracao = int(duracao or 60)
    bons = [(a, z) for a, z in (comum or []) if z - a >= duracao]
    # o lugar dito é o que deu o fuso (uma cidade que não conheço vira o horário de Brasília)
    onde = next((str(t).strip() for t in (plugin.configuracao("cidade_fuso", ""),
                                          plugin.usuario.get("cidade", "")) if ler_fuso(t)),
                "Brasília")
    if not bons:
        return Resultado(True, f"Não tem {duracao} minutos em que todos estejam livres {b.data_falada(dia)}. "
                               "Tente outro dia ou janelas maiores.", dados={"horarios": []})
    partes, dados = [], []
    for a, z in bons[:4]:
        ini, fim = zero + timedelta(minutes=a), zero + timedelta(minutes=z)
        ultimo = fim - timedelta(minutes=duracao)
        if ultimo == ini:
            partes.append(f"às {_hora(ini, dia)}")
        else:
            partes.append(f"começando entre {_hora(ini, dia)} e {_hora(ultimo, dia)}")
        dados.append({"inicio": ini.isoformat(), "fim": fim.isoformat()})
    msg = f"Serve para todos {b.data_falada(dia)} {b.lista_falada(partes, 'ou')}, no horário de {onde}."
    # o primeiro horário no relógio de quem está noutro fuso
    ini = zero + timedelta(minutes=bons[0][0])
    outros = []
    for p in participantes:
        cidade = str(p.get("cidade", "") or "").strip()
        z = ler_fuso(cidade) if cidade else meu
        local = ini.astimezone(z)
        if local.utcoffset() != ini.utcoffset():
            outros.append(f"{p.get('nome', '').strip()} {_hora(local.replace(tzinfo=None), dia)}")
    if outros:
        msg += f" Para eles, o primeiro é: {b.lista_falada(outros)}."
    plugin.mostrar("🗓️ " + "; ".join(p for p in partes))
    return Resultado(True, msg, dados={"horarios": dados, "fuso": nome_fuso(meu), "duracao": duracao})
