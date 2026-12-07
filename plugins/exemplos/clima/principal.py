# SPDX-License-Identifier: MIT
"""Plugin oficial Clima: agora, hoje, próximos dias, chuva hora a hora, sol e lua.

Dados: Open-Meteo (https://open-meteo.com, grátis e sem chave) para a previsão e para achar
a cidade (geocoding). A fase da lua é calculada aqui mesmo (funciona sem internet).

- Cache de 10 minutos por cidade: perguntar duas vezes não gasta a internet de novo.
- Sem internet: diz que está sem internet (ou usa a previsão de até 3 h atrás, avisando).
- "Avisar chuva chegando": uma olhada a cada 30 min numa thread parada num Event (sem CPU).
"""
from __future__ import annotations

import json
import math
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

FONTE = "Open-Meteo"
URL_GEO = "https://geocoding-api.open-meteo.com/v1/search"
URL_PREVISAO = "https://api.open-meteo.com/v1/forecast"
AGENTE = "Mozilla/5.0 (compatible; Atlas-assistente/1.0)"
CACHE_S = 10 * 60
VELHO_MAX_S = 3 * 3600            # sem internet: aceita previsão de até 3 h atrás
INTERVALO_CHUVA_S = 30 * 60
NOITE = (22, 7)                   # das 22h às 7h o aviso de chuva só aparece na ilha

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

# Códigos WMO do Open-Meteo -> português falado
CEU = {
    0: "céu limpo", 1: "quase sem nuvens", 2: "parcialmente nublado", 3: "nublado",
    45: "neblina", 48: "neblina",
    51: "garoa fraca", 53: "garoa", 55: "garoa forte", 56: "garoa gelada", 57: "garoa gelada",
    61: "chuva fraca", 63: "chuva", 65: "chuva forte", 66: "chuva gelada", 67: "chuva gelada",
    71: "neve fraca", 73: "neve", 75: "neve forte", 77: "neve",
    80: "pancadas de chuva", 81: "pancadas de chuva", 82: "pancadas fortes de chuva",
    85: "neve", 86: "neve forte",
    95: "trovoada", 96: "trovoada com granizo", 99: "trovoada com granizo",
}
CHUVA = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}


class SemInternet(Exception):
    pass


# ------------------------------------------------------------------ rede

def baixar(url: str, tempo: float = 8.0):
    """GET que devolve JSON. Erro de rede vira SemInternet (os testes trocam esta função)."""
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def _agora() -> datetime:
    return datetime.now(timezone.utc)


_cache: dict = {}                 # url -> (quando, dados)
_trava = threading.Lock()


def _buscar(url: str):
    """(dados, idade_em_segundos). Usa o cache de 10 min; sem internet, o de até 3 h."""
    agora = time.time()
    with _trava:
        guardado = _cache.get(url)
    if guardado and agora - guardado[0] < CACHE_S:
        return guardado[1], agora - guardado[0]
    try:
        dados = baixar(url)
    except SemInternet:
        if guardado and agora - guardado[0] < VELHO_MAX_S:
            return guardado[1], agora - guardado[0]
        raise
    with _trava:
        _cache[url] = (agora, dados)
    return dados, 0.0


# ------------------------------------------------------------------ cidade

def _sem_acento(t: str) -> str:
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


UFS = {"ac": "acre", "al": "alagoas", "ap": "amapa", "am": "amazonas", "ba": "bahia",
       "ce": "ceara", "df": "distrito federal", "es": "espirito santo", "go": "goias",
       "ma": "maranhao", "mt": "mato grosso", "ms": "mato grosso do sul", "mg": "minas gerais",
       "pa": "para", "pb": "paraiba", "pr": "parana", "pe": "pernambuco", "pi": "piaui",
       "rj": "rio de janeiro", "rn": "rio grande do norte", "rs": "rio grande do sul",
       "ro": "rondonia", "rr": "roraima", "sc": "santa catarina", "sp": "sao paulo",
       "se": "sergipe", "to": "tocantins"}


def cidade_padrao() -> str:
    """Configuração > a que ele disse numa conversa > a do perfil do Atlas."""
    return (str(plugin.configuracao("cidade", "") or "").strip()
            or str(plugin.config.ler("cidade_dita", "") or "").strip()
            or str(plugin.usuario.get("cidade") or "").strip())


def achar_cidade(texto: str) -> dict | None:
    """'Campinas, SP' -> {nome, lat, lon, estado, pais}. Guarda o que já achou."""
    chave = _sem_acento(texto)
    achadas = plugin.config.ler("cidades", {}) or {}
    if chave in achadas:
        return achadas[chave]
    nome, _, dica = texto.partition(",")
    q = urllib.parse.urlencode({"name": nome.strip(), "count": 10, "language": "pt",
                                "format": "json"})
    dados, _ = _buscar(f"{URL_GEO}?{q}")
    opcoes = dados.get("results") or []
    if not opcoes:
        return None
    escolhida = opcoes[0]
    dica = _sem_acento(dica)
    if dica:
        dica = UFS.get(dica, dica)
        for o in opcoes:
            if dica in (_sem_acento(o.get("admin1")), _sem_acento(o.get("country")),
                        _sem_acento(o.get("country_code"))):
                escolhida = o
                break
    cid = {"nome": escolhida.get("name") or nome.strip(), "lat": escolhida["latitude"],
           "lon": escolhida["longitude"], "estado": escolhida.get("admin1") or "",
           "pais": escolhida.get("country_code") or ""}
    achadas[chave] = cid
    plugin.config.salvar(cidades=dict(list(achadas.items())[-30:]))
    return cid


# ------------------------------------------------------------------ previsão

def _url_previsao(cid: dict) -> str:
    q = {"latitude": cid["lat"], "longitude": cid["lon"], "timezone": "auto", "forecast_days": 7,
         "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,"
                    "wind_speed_10m,precipitation,is_day",
         "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code",
         "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                  "precipitation_probability_max,precipitation_sum,sunrise,sunset"}
    if plugin.configuracao("unidade", "c") == "f":
        q["temperature_unit"] = "fahrenheit"
    return f"{URL_PREVISAO}?{urllib.parse.urlencode(q)}"


class Previsao:
    def __init__(self, cid: dict, dados: dict, idade: float):
        self.cid, self.d, self.idade = cid, dados, idade
        self.desvio = timedelta(seconds=int(dados.get("utc_offset_seconds") or 0))

    def local(self) -> datetime:
        """Agora, na hora da cidade (sem fuso, como os horários do Open-Meteo)."""
        return (_agora() + self.desvio).replace(tzinfo=None)

    def horas(self):
        h = self.d.get("hourly") or {}
        for i, t in enumerate(h.get("time") or []):
            yield (datetime.fromisoformat(t),
                   (h.get("precipitation_probability") or [None] * (i + 1))[i],
                   (h.get("precipitation") or [0] * (i + 1))[i] or 0,
                   (h.get("weather_code") or [None] * (i + 1))[i],
                   (h.get("temperature_2m") or [None] * (i + 1))[i])

    def dia(self, i: int) -> dict:
        d = self.d.get("daily") or {}
        return {k: (v[i] if i < len(v) else None) for k, v in d.items()}

    def indice_hoje(self) -> int:
        hoje = self.local().date().isoformat()
        dias = (self.d.get("daily") or {}).get("time") or []
        return dias.index(hoje) if hoje in dias else 0


def _previsao(cidade: str = ""):
    """(Previsao, None) ou (None, Resultado de erro pronto para falar)."""
    texto = (cidade or "").strip()
    if texto and not cidade_padrao():
        plugin.config.salvar(cidade_dita=texto)          # respondeu "qual é a sua cidade?"
    texto = texto or cidade_padrao()
    if not texto:
        return None, Resultado(False, "Qual é a sua cidade? Me fala que eu guardo.")
    try:
        cid = achar_cidade(texto)
        if cid is None:
            return None, Resultado(False, f"Não achei a cidade {texto}.")
        dados, idade = _buscar(_url_previsao(cid))
    except SemInternet:
        return None, Resultado(False, "Estou sem internet agora, não consegui ver o clima.")
    if not isinstance(dados, dict) or "daily" not in dados:
        return None, Resultado(False, "O serviço do clima não respondeu direito agora.")
    return Previsao(cid, dados, idade), None


def _graus(v) -> str:
    return f"{round(v)} graus" if v is not None else "?"


def _hora(t: datetime) -> str:
    return f"{t.hour}h" if t.minute == 0 else f"{t.hour}h{t.minute:02d}"


def _nome_dia(dia: date, hoje: date) -> str:
    if dia == hoje:
        return "hoje"
    if dia == hoje + timedelta(days=1):
        return "amanhã"
    return DIAS[dia.weekday()]


def _velho(p: Previsao) -> str:
    return f" (sem internet; previsão de {int(p.idade // 60)} min atrás)" if p.idade > CACHE_S else ""


def _ceu(codigo) -> str:
    return CEU.get(codigo, "tempo variado")


PARAM_CIDADE = {"cidade": {"type": "string", "description":
                "Só se ele falar de OUTRA cidade (\"e em São Paulo?\") ou responder qual é a "
                "cidade dele. Vazio = a cidade dele."}}


def _quando_chove(p: Previsao, de: datetime, ate: datetime):
    """Primeira hora com chuva provável (>= 50% ou >= 0,3 mm) entre de e ate."""
    for t, prob, mm, cod, _ in p.horas():
        if t + timedelta(hours=1) <= de or t > ate:
            continue
        if (prob or 0) >= 50 or mm >= 0.3 or (cod in CHUVA and (prob is None or prob >= 40)):
            return t, prob
    return None


# ------------------------------------------------------------------ ferramentas

@plugin.ferramenta(
    descricao="Como está o tempo AGORA: temperatura, sensação e céu. Use para 'como está o "
              "tempo?', 'tá frio lá fora?', 'qual a temperatura?'.",
    parametros=PARAM_CIDADE, tempo_maximo=20)
def clima_agora(cidade: str = "") -> Resultado:
    p, erro = _previsao(cidade)
    if erro:
        return erro
    c = p.d.get("current") or {}
    temp, sens = c.get("temperature_2m"), c.get("apparent_temperature")
    frase = f"Em {p.cid['nome']}: {_graus(temp)}, {_ceu(c.get('weather_code'))}"
    if temp is not None and sens is not None and abs(sens - temp) >= 3:
        frase += f", sensação de {round(sens)}"
    frase += "." + _velho(p)
    unid = "°F" if plugin.configuracao("unidade", "c") == "f" else "°C"
    plugin.mostrar(f"🌡️ {round(temp) if temp is not None else '?'}{unid} · {_ceu(c.get('weather_code'))}")
    return Resultado(True, frase, dados={"fonte": FONTE, "agora": c, "cidade": p.cid})


@plugin.ferramenta(
    descricao="Previsão de HOJE: mínima, máxima e se chove e quando. Use para 'como vai ser o "
              "dia?', 'vai fazer calor hoje?', 'previsão de hoje'.",
    parametros=PARAM_CIDADE, tempo_maximo=20)
def clima_hoje(cidade: str = "") -> Resultado:
    p, erro = _previsao(cidade)
    if erro:
        return erro
    d = p.dia(p.indice_hoje())
    frase = (f"Hoje em {p.cid['nome']}: {_ceu(d.get('weather_code'))}, de "
             f"{round(d['temperature_2m_min'])} a {_graus(d['temperature_2m_max'])}")
    agora = p.local()
    fim = datetime.combine(agora.date(), datetime.max.time())
    chuva = _quando_chove(p, agora, fim)
    if chuva:
        t, prob = chuva
        quando = "agora" if t <= agora else f"lá pelas {_hora(t)}"
        frase += f". Chuva {quando}" + (f" ({prob}%)" if prob else "")
    frase += "." + _velho(p)
    return Resultado(True, frase, dados={"fonte": FONTE, "hoje": d})


@plugin.ferramenta(
    descricao="Previsão dos PRÓXIMOS DIAS (amanhã, fim de semana, a semana). Use para 'e "
              "amanhã?', 'como vai ser a semana?', 'vai chover no sábado?'.",
    parametros={**PARAM_CIDADE,
                "dias": {"type": "integer", "minimum": 1, "maximum": 6,
                         "description": "quantos dias a partir de amanhã (amanhã = 1; semana = 6)"},
                "dia_da_semana": {"type": "string", "description":
                                  "se ele perguntou de um dia só: 'sábado', 'domingo'..."}},
    tempo_maximo=20)
def previsao_dias(cidade: str = "", dias: int = 3, dia_da_semana: str = "") -> Resultado:
    p, erro = _previsao(cidade)
    if erro:
        return erro
    i0 = p.indice_hoje()
    hoje = p.local().date()
    total = len((p.d.get("daily") or {}).get("time") or [])
    escolhidos = list(range(i0 + 1, min(total, i0 + 1 + max(1, min(int(dias or 3), 6)))))
    alvo = _sem_acento(dia_da_semana).replace("-feira", "").strip()
    if alvo:
        escolhidos = [i for i in range(i0, total)
                      if _sem_acento(DIAS[date.fromisoformat(p.dia(i)["time"]).weekday()]) == alvo][:1]
        if not escolhidos:
            return Resultado(False, f"Só tenho previsão até {total - i0 - 1} dias para frente.")
    partes = []
    for i in escolhidos:
        d = p.dia(i)
        dia = date.fromisoformat(d["time"])
        txt = (f"{_nome_dia(dia, hoje).capitalize()}: {_ceu(d.get('weather_code'))}, "
               f"{round(d['temperature_2m_min'])} a {round(d['temperature_2m_max'])}")
        if (d.get("precipitation_probability_max") or 0) >= 40:
            txt += f", chuva {d['precipitation_probability_max']}%"
        partes.append(txt)
    frase = f"Em {p.cid['nome']}. " + ". ".join(partes) + "." + _velho(p)
    return Resultado(True, frase, dados={"fonte": FONTE, "dias": [p.dia(i) for i in escolhidos]})


@plugin.ferramenta(
    descricao="Se VAI CHOVER nas próximas horas, olhando hora a hora (e até quando chove se já "
              "está chovendo). Use para 'vai chover?', 'preciso de guarda-chuva?', 'a chuva "
              "vai parar?'.",
    parametros={**PARAM_CIDADE,
                "horas": {"type": "integer", "minimum": 1, "maximum": 48,
                          "description": "quantas horas olhar (padrão 12)"}},
    tempo_maximo=20)
def vai_chover(cidade: str = "", horas: int = 12) -> Resultado:
    p, erro = _previsao(cidade)
    if erro:
        return erro
    agora = p.local()
    horas = max(1, min(int(horas or 12), 48))
    c = p.d.get("current") or {}
    chovendo = c.get("weather_code") in CHUVA or (c.get("precipitation") or 0) >= 0.1
    if chovendo:
        para = None
        for t, prob, mm, cod, _ in p.horas():
            if t > agora and (prob or 0) < 30 and mm < 0.1 and cod not in CHUVA:
                para = t
                break
        if para and para <= agora + timedelta(hours=horas):
            frase = f"Está chovendo em {p.cid['nome']}. Deve parar lá pelas {_hora(para)}."
        else:
            frase = f"Está chovendo em {p.cid['nome']} e deve continuar nas próximas {horas} horas."
    else:
        chuva = _quando_chove(p, agora, agora + timedelta(hours=horas))
        if chuva:
            t, prob = chuva
            dia = "" if t.date() == agora.date() else f"{_nome_dia(t.date(), agora.date())} "
            quando = "a qualquer momento" if t <= agora else f"{dia}lá pelas {_hora(t)}"
            frase = (f"Sim, pode chover {quando}" if t <= agora else f"Sim, deve chover {quando}") \
                + (f" ({prob}% de chance)." if prob else ".")
        else:
            frase = f"Não deve chover nas próximas {horas} horas."
    return Resultado(True, frase + _velho(p), dados={"fonte": FONTE})


@plugin.ferramenta(
    descricao="Que horas o sol NASCE e SE PÕE (hoje ou amanhã). Use para 'que horas escurece?', "
              "'que horas amanhece?', 'pôr do sol'.",
    parametros={**PARAM_CIDADE,
                "amanha": {"type": "boolean", "description": "true se perguntou de amanhã"}},
    tempo_maximo=20)
def nascer_por_do_sol(cidade: str = "", amanha: bool = False) -> Resultado:
    p, erro = _previsao(cidade)
    if erro:
        return erro
    d = p.dia(p.indice_hoje() + (1 if amanha else 0))
    if not d.get("sunrise") or not d.get("sunset"):
        return Resultado(False, "Não tenho o horário do sol para esse dia.")
    nasce, poe = datetime.fromisoformat(d["sunrise"]), datetime.fromisoformat(d["sunset"])
    quando = "Amanhã o" if amanha else "Hoje o"
    return Resultado(True, f"{quando} sol nasce às {_hora(nasce)} e se põe às {_hora(poe)}.",
                     dados={"fonte": FONTE, "nascer": d["sunrise"], "por": d["sunset"]})


# ------------------------------------------------------------------ lua (sem internet)

SINODICO = 29.530588853
LUA_NOVA_REF = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)


def idade_da_lua(quando: datetime) -> float:
    dias = (quando - LUA_NOVA_REF).total_seconds() / 86400
    return dias % SINODICO


def fase(idade: float) -> str:
    if idade < 1.0 or idade > SINODICO - 1.0:
        return "nova"
    if abs(idade - SINODICO / 2) <= 1.0:
        return "cheia"
    if abs(idade - SINODICO / 4) <= 1.0:
        return "quarto crescente"
    if abs(idade - 3 * SINODICO / 4) <= 1.0:
        return "quarto minguante"
    return "crescente" if idade < SINODICO / 2 else "minguante"


@plugin.ferramenta(
    descricao="FASE DA LUA hoje (ou numa data) e quando é a próxima lua cheia e a próxima nova. "
              "Use para 'qual a lua hoje?', 'quando é lua cheia?'.",
    parametros={"data": {"type": "string", "description": "AAAA-MM-DD, se perguntou de outro dia"}})
def fase_da_lua(data: str = "") -> Resultado:
    agora = _agora()
    if data:
        try:
            agora = datetime.fromisoformat(data).replace(hour=21, tzinfo=timezone.utc)
        except ValueError:
            return Resultado(False, "Não entendi a data.")
    idade = idade_da_lua(agora)
    luz = round((1 - math.cos(2 * math.pi * idade / SINODICO)) / 2 * 100)
    ate_cheia = (SINODICO / 2 - idade) % SINODICO
    ate_nova = (SINODICO - idade) % SINODICO
    nome = fase(idade)
    quando = "Hoje" if not data else "Nesse dia"
    frase = f"{quando} a lua está {nome}"
    if nome not in ("nova", "cheia"):
        frase += f", {luz}% iluminada"
    proximas = []
    if nome != "cheia":
        proximas.append(("cheia", ate_cheia))
    if nome != "nova":
        proximas.append(("nova", ate_nova))
    prox_nome, prox_dias = min(proximas, key=lambda x: x[1])
    dia = (agora + timedelta(days=prox_dias)).astimezone(timezone(timedelta(hours=-3))).date()
    frase += f". Próxima lua {prox_nome} dia {dia.day}."
    plugin.mostrar(f"🌙 Lua {nome} · {luz}%")
    return Resultado(True, frase, dados={"fase": nome, "iluminada": luz, "idade_dias": round(idade, 1)})


# ------------------------------------------------------------------ chuva chegando

_parar = threading.Event()
_thread: threading.Thread | None = None


def checar_chuva() -> str:
    """Uma olhada: se vai chover na próxima hora, avisa (uma vez a cada 3 h). Devolve o aviso."""
    if not plugin.configuracao("avisar_chuva", True) or not cidade_padrao():
        return ""
    p, erro = _previsao()
    if erro:
        return ""
    c = p.d.get("current") or {}
    if c.get("weather_code") in CHUVA or (c.get("precipitation") or 0) >= 0.1:
        return ""                                            # já está chovendo
    agora = p.local()
    chuva = None
    for t, prob, mm, cod, _ in p.horas():
        if agora - timedelta(minutes=59) < t <= agora + timedelta(minutes=75) and \
                (prob or 0) >= 60 and (mm >= 0.5 or cod in CHUVA):
            chuva = (t, prob)
            break
    if not chuva:
        return ""
    ultimo = float(plugin.config.ler("chuva_avisada_em", 0) or 0)
    if time.time() - ultimo < 3 * 3600:
        return ""
    plugin.config.salvar(chuva_avisada_em=time.time())
    t, prob = chuva
    quando = "daqui a pouco" if t <= agora + timedelta(minutes=30) else f"lá pelas {_hora(t)}"
    aviso = f"Vai chover {quando} em {p.cid['nome']}."
    noite = agora.hour >= NOITE[0] or agora.hour < NOITE[1]
    if noite:
        plugin.mostrar(f"🌧️ {aviso}")
    else:
        plugin.avisar(aviso)
    return aviso


def _vigiar():
    if _parar.wait(90):                   # deixa o Atlas terminar de ligar
        return
    while not _parar.is_set():
        try:
            checar_chuva()
        except Exception:
            pass                          # nunca derruba nada; tenta de novo daqui a 30 min
        if _parar.wait(INTERVALO_CHUVA_S):
            return


@plugin.ao_ligar
def _ligar():
    global _thread
    _parar.clear()
    _thread = threading.Thread(target=_vigiar, daemon=True, name="clima-chuva")
    _thread.start()


@plugin.ao_desligar
def _desligar():
    _parar.set()


@plugin.ao_mudar_configuracoes
def _mudou(novas: dict):
    with _trava:
        _cache.clear()                    # mudou cidade ou unidade: busca de novo
