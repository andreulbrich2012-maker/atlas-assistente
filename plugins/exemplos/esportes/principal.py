# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Esportes (placar do seu time, jogos de hoje, Fórmula 1, aviso de gol).

Fonte: o placar público da ESPN (site.api.espn.com), grátis e sem chave. A ESPN às vezes
responde em gzip mesmo sem pedir: baixar() descompacta. Sem internet, responde com calma e usa
o último placar guardado (até 30 min) quando tiver.
O aviso de gol só consulta a ESPN perto da hora do jogo do time (a cada 30 min fora disso).
"""
import datetime as dt
import gzip
import json
import threading
import time
import unicodedata
import urllib.request

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
BASE = "https://site.api.espn.com/apis/site/v2/sports"
AGENTE = "Mozilla/5.0 (X11; Linux x86_64) AtlasAssistente/1.0"
NOMES_LIGA = {"bra.1": "Brasileirão", "bra.2": "Série B", "bra.copa_do_brazil": "Copa do Brasil",
              "conmebol.libertadores": "Libertadores", "conmebol.sudamericana": "Sul-Americana",
              "uefa.champions": "Champions", "eng.1": "Premier League", "esp.1": "La Liga",
              "ita.1": "Serie A italiana"}
APELIDOS = {"inter": "internacional", "galo": "atletico-mg", "verdao": "palmeiras",
            "timao": "corinthians", "mengao": "flamengo", "tricolor gaucho": "gremio",
            "peixe": "santos", "fogao": "botafogo", "furacao": "athletico-pr",
            "bragantino": "red bull bragantino", "vasco": "vasco da gama", "tricolor paulista": "sao paulo"}
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
_cache: dict = {}
_parar = threading.Event()


def sem_acento(t) -> str:
    t = unicodedata.normalize("NFD", str(t or ""))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def baixar(url: str, tempo: float = 10.0) -> dict:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
    with urllib.request.urlopen(pedido, timeout=tempo) as r:
        corpo = r.read()
    if corpo[:2] == b"\x1f\x8b":
        corpo = gzip.decompress(corpo)
    return json.loads(corpo.decode("utf-8"))


def _pegar(caminho: str, validade: float = 60.0) -> dict:
    """GET com cache curto; sem internet devolve o último (até 30 min) ou levanta OSError."""
    agora = time.time()
    velho = _cache.get(caminho)
    if velho and agora - velho[0] < validade:
        return velho[1]
    try:
        dados = baixar(f"{BASE}/{caminho}")
    except Exception as e:
        if velho and agora - velho[0] < 1800:
            return velho[1]
        raise OSError(str(e)) from e
    _cache[caminho] = (agora, dados)
    return dados


# ---------------------------------------------------------------- leitura dos jogos

def _placar(c: dict) -> str:
    s = c.get("score")
    if isinstance(s, dict):
        s = s.get("displayValue")
    return str(s) if s not in (None, "") else ""


def _quando(iso: str) -> dt.datetime:
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()


def _dia_falado(quando: dt.datetime, agora: dt.datetime) -> str:
    dias = (quando.date() - agora.date()).days
    hora = f"{quando.hour}h" + (f"{quando.minute:02d}" if quando.minute else "")
    if dias == 0:
        return f"hoje às {hora}"
    if dias == 1:
        return f"amanhã às {hora}"
    if dias == -1:
        return "ontem"
    if 1 < dias < 7:
        return f"{DIAS[quando.weekday()]} às {hora}"
    return f"dia {quando.day}/{quando.month}" + (f" às {hora}" if dias > 0 else "")


def jogo(evento: dict) -> dict:
    """Um evento da ESPN → {casa, fora, placar_casa, placar_fora, estado, detalhe, quando}."""
    comp = (evento.get("competitions") or [{}])[0]
    times = {c.get("homeAway"): c for c in comp.get("competitors", [])}
    casa, fora = times.get("home", {}), times.get("away", {})
    status = comp.get("status") or evento.get("status") or {}
    tipo = status.get("type", {})

    def nome(c):
        t = c.get("team", {})
        return t.get("shortDisplayName") or t.get("displayName") or "?"

    return {"id": evento.get("id"), "casa": nome(casa), "fora": nome(fora),
            "nomes": [sem_acento(c.get("team", {}).get(k, "")) for c in (casa, fora)
                      for k in ("displayName", "shortDisplayName", "abbreviation", "name")],
            "placar_casa": _placar(casa), "placar_fora": _placar(fora),
            "estado": tipo.get("state", "pre"), "detalhe": tipo.get("shortDetail", ""),
            "relogio": status.get("displayClock", ""), "periodo": status.get("period", 0),
            "quando": _quando(evento.get("date") or comp.get("date"))}


def _e_do_time(j: dict, time_: str) -> bool:
    alvo = sem_acento(time_)
    alvo = APELIDOS.get(alvo, alvo)
    return any(alvo and (alvo == n or (len(alvo) >= 4 and alvo in n)) for n in j["nomes"])


def frase(j: dict, agora: dt.datetime = None) -> str:
    agora = agora or dt.datetime.now().astimezone()
    if j["estado"] == "in":
        quando = {1: "no primeiro tempo", 2: "no segundo tempo"}.get(j["periodo"], "ao vivo")
        if "HT" in j["detalhe"] or "Half" in j["detalhe"]:
            quando = "no intervalo"
        relogio = f", {j['relogio'].rstrip(chr(39))} minutos" if j["relogio"] and quando not in ("no intervalo",) else ""
        return f"Agora: {j['casa']} {j['placar_casa']} x {j['placar_fora']} {j['fora']}, {quando}{relogio}."
    if j["estado"] == "post":
        return (f"{j['casa']} {j['placar_casa']} x {j['placar_fora']} {j['fora']}, "
                f"{_dia_falado(j['quando'], agora)}.")
    return f"{j['casa']} x {j['fora']}, {_dia_falado(j['quando'], agora)}."


def _liga(liga: str) -> str:
    liga = liga if liga in NOMES_LIGA else plugin.configuracao("liga", "bra.1")
    return liga if liga in NOMES_LIGA else "bra.1"


def _jogos(liga: str, data: str = "", validade: float = 60.0) -> list:
    caminho = f"soccer/{liga}/scoreboard" + (f"?dates={data}" if data else "")
    return [jogo(e) for e in _pegar(caminho, validade).get("events", [])]


def _agenda_do_time(liga: str, time_: str) -> list:
    times = _pegar(f"soccer/{liga}/teams", validade=86400)
    for t in times.get("sports", [{}])[0].get("leagues", [{}])[0].get("teams", []):
        info = t.get("team", {})
        fingido = {"nomes": [sem_acento(info.get(k, "")) for k in
                             ("displayName", "shortDisplayName", "abbreviation", "name")]}
        if _e_do_time(fingido, time_):
            sched = _pegar(f"soccer/{liga}/teams/{info['id']}/schedule", validade=600)
            return [jogo(e) for e in sched.get("events", [])]
    return []


# ---------------------------------------------------------------- ferramentas

SEM_NET = "Não consegui ver o placar agora. Pode ser a internet."


@plugin.ferramenta(
    descricao="Placar e jogos de um time de futebol: se está jogando agora (placar ao vivo), o "
              "último resultado e o próximo jogo. Sem time = o time do usuário nas configurações.",
    parametros={"time": {"type": "string", "description": "ex.: Flamengo, Palmeiras; vazio = o meu time"},
                "liga": {"type": "string", "enum": ["", *NOMES_LIGA],
                         "description": "vazio = o campeonato das configurações"}},
    tempo_maximo=20)
def placar_do_time(time: str = "", liga: str = "") -> Resultado:
    time_ = (time or plugin.configuracao("time", "") or "").strip()
    if not time_:
        return Resultado(False, "Qual é o seu time? Dá para escolher em Configurar, no plugin Esportes.")
    liga = _liga(liga)
    agora = dt.datetime.now().astimezone()
    try:
        rodada = [j for j in _jogos(liga) if _e_do_time(j, time_)]
        hoje = [j for j in _jogos(liga, agora.strftime("%Y%m%d")) if _e_do_time(j, time_)]
    except OSError:
        return Resultado(False, SEM_NET)
    for j in hoje + rodada:
        if j["estado"] == "in":
            plugin.mostrar(f"⚽ {j['casa']} {j['placar_casa']}x{j['placar_fora']} {j['fora']}")
            return Resultado(True, frase(j, agora), dados={"jogo": _publico(j)})
    try:
        todos = {j["id"]: j for j in rodada + hoje + _agenda_do_time(liga, time_)}.values()
    except OSError:
        todos = rodada + hoje
    feitos = sorted((j for j in todos if j["estado"] == "post"), key=lambda j: j["quando"])
    proximos = sorted((j for j in todos if j["estado"] == "pre" and j["quando"] > agora),
                      key=lambda j: j["quando"])
    if not feitos and not proximos:
        return Resultado(False, f"Não achei jogos do {time_} no {NOMES_LIGA[liga]}.")
    partes = []
    if feitos:
        partes.append("Último jogo: " + frase(feitos[-1], agora))
    if proximos:
        partes.append("Próximo: " + frase(proximos[0], agora))
    elif feitos:
        partes.append(f"Não tem próximo jogo marcado no {NOMES_LIGA[liga]}.")
    if feitos:
        u = feitos[-1]
        plugin.mostrar(f"⚽ {u['casa']} {u['placar_casa']}x{u['placar_fora']} {u['fora']}")
    return Resultado(True, " ".join(partes),
                     dados={"ultimo": _publico(feitos[-1]) if feitos else None,
                            "proximo": _publico(proximos[0]) if proximos else None})


def _publico(j: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, dt.datetime) else v) for k, v in j.items()
            if k != "nomes"}


@plugin.ferramenta(
    descricao="Jogos de futebol de hoje num campeonato (ao vivo, encerrados e os que ainda vão "
              "começar), com placar.",
    parametros={"liga": {"type": "string", "enum": ["", *NOMES_LIGA]}},
    tempo_maximo=20)
def jogos_de_hoje(liga: str = "") -> Resultado:
    liga = _liga(liga)
    agora = dt.datetime.now().astimezone()
    try:
        jogos = [j for j in _jogos(liga, agora.strftime("%Y%m%d"))
                 if j["quando"].date() == agora.date()]
    except OSError:
        return Resultado(False, SEM_NET)
    if not jogos:
        return Resultado(True, f"Hoje não tem jogo do {NOMES_LIGA[liga]}.", dados={"jogos": []})
    jogos.sort(key=lambda j: ({"in": 0, "pre": 1, "post": 2}.get(j["estado"], 3), j["quando"]))
    falas = []
    for j in jogos[:6]:
        if j["estado"] == "pre":
            falas.append(f"{j['casa']} x {j['fora']} às {j['quando'].hour}h"
                         + (f"{j['quando'].minute:02d}" if j["quando"].minute else ""))
        else:
            falas.append(f"{j['casa']} {j['placar_casa']} x {j['placar_fora']} {j['fora']}"
                         + (" (ao vivo)" if j["estado"] == "in" else ""))
    resto = f" e mais {len(jogos) - 6}" if len(jogos) > 6 else ""
    return Resultado(True, f"{NOMES_LIGA[liga]} hoje: " + "; ".join(falas) + resto + ".",
                     dados={"jogos": [_publico(j) for j in jogos]})


@plugin.ferramenta(
    descricao="Fórmula 1: o resultado da última corrida (pódio) ou quando é a próxima, e se "
              "tem treino ou corrida acontecendo agora.",
    tempo_maximo=20)
def formula_1() -> Resultado:
    try:
        dados = _pegar("racing/f1/scoreboard", validade=300)
    except OSError:
        return Resultado(False, SEM_NET)
    eventos = dados.get("events") or []
    if not eventos:
        return Resultado(False, "Não achei corrida de Fórmula 1 agora.")
    agora = dt.datetime.now().astimezone()
    e = eventos[0]
    nome = e.get("shortName") or e.get("name") or "a corrida"
    nome = nome.replace("Grand Prix", "GP")
    sessoes = e.get("competitions") or []
    corrida = next((c for c in sessoes if c.get("type", {}).get("abbreviation") == "Race"),
                   sessoes[-1] if sessoes else {})
    estado = corrida.get("status", {}).get("type", {}).get("state", "pre")
    ao_vivo = next((c for c in sessoes if c.get("status", {}).get("type", {}).get("state") == "in"), None)
    if ao_vivo is not None:
        sessao = {"FP1": "o treino 1", "FP2": "o treino 2", "FP3": "o treino 3",
                  "Qual": "a classificação", "Race": "a corrida", "Sprint": "a sprint"}.get(
            ao_vivo.get("type", {}).get("abbreviation"), "uma sessão")
        lider = _pilotos(ao_vivo)[:1]
        return Resultado(True, f"Está rolando {sessao} do {nome} agora"
                         + (f", {lider[0]} na frente." if lider else "."))
    if estado == "post":
        podio = _pilotos(corrida)[:3]
        if not podio:                       # a ESPN ainda não pôs o resultado
            return Resultado(True, f"O {nome} já acabou, mas o resultado ainda não saiu.",
                             dados={"podio": [], "corrida": nome})
        plugin.mostrar("🏁 " + " · ".join(podio))
        return Resultado(True, f"No {nome}, ganhou {podio[0]}"
                         + (f", depois {podio[1]} e {podio[2]}." if len(podio) == 3 else "."),
                         dados={"podio": podio, "corrida": nome})
    quando = _quando(corrida.get("date") or e.get("date"))
    return Resultado(True, f"A próxima é o {nome}, {_dia_falado(quando, agora)}.",
                     dados={"corrida": nome, "quando": quando.isoformat()})


def _pilotos(sessao: dict) -> list:
    pilotos = sorted(sessao.get("competitors") or [], key=lambda c: c.get("order", 99))
    return [c.get("athlete", {}).get("displayName", "?") for c in pilotos]


# ---------------------------------------------------------------- aviso de gol

def _noite() -> bool:
    h = dt.datetime.now().hour
    return h >= 22 or h < 7


def vigiar_uma_vez(estado: dict) -> float:
    """Olha o jogo do time; avisa gol e fim. Devolve quantos segundos esperar até a próxima."""
    time_ = (plugin.configuracao("time", "") or "").strip()
    if not time_ or not plugin.configuracao("avisar_gols", False):
        return 1800
    liga = _liga("")
    agora = dt.datetime.now().astimezone()
    try:
        jogos = [j for j in _jogos(liga, agora.strftime("%Y%m%d"), validade=0)
                 if _e_do_time(j, time_)]
    except OSError:
        return 600
    perto = None
    for j in jogos:
        visto = estado.get(j["id"])
        placar = (j["placar_casa"], j["placar_fora"])
        if j["estado"] == "in":
            perto = 60
            if visto and visto.get("placar") != placar and visto.get("estado") == "in":
                texto = f"Gol! {j['casa']} {placar[0]} x {placar[1]} {j['fora']}."
                plugin.mostrar("⚽ " + texto) if _noite() else plugin.avisar(texto)
        elif j["estado"] == "post" and visto and visto.get("estado") == "in":
            texto = f"Acabou: {j['casa']} {placar[0]} x {placar[1]} {j['fora']}."
            plugin.mostrar("⚽ " + texto) if _noite() else plugin.avisar(texto)
        elif j["estado"] == "pre":
            falta = (j["quando"] - agora).total_seconds()
            if falta < 1800:
                perto = min(perto or 600, max(60, falta))
        estado[j["id"]] = {"estado": j["estado"], "placar": placar}
    return perto or 1800


def _vigia():
    estado: dict = {}
    while not _parar.wait(15):
        try:
            espera = vigiar_uma_vez(estado)
        except Exception:
            espera = 1800
        if _parar.wait(espera):
            break


@plugin.ao_ligar
def ligou():
    _parar.clear()
    threading.Thread(target=_vigia, daemon=True, name="esportes-gols").start()


@plugin.ao_desligar
def desligou():
    _parar.set()
