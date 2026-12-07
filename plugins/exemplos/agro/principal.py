# SPDX-License-Identifier: MIT
"""Pacote Agro: tempo na lavoura, caderno de campo por talhão e cotações anotadas.

- Tempo (Open-Meteo, grátis e sem chave): chuva acumulada nos últimos dias (past_days),
  previsão de chuva, risco de geada (mínima baixa) e janela de pulverização nas próximas horas
  (vento, chuva, temperatura e umidade com critérios configuráveis). Sem internet, usa o que
  buscou há pouco ou responde com educação.
- Caderno de campo: atividade, produto, dose e data por talhão; com a carência do produto, diz
  a partir de quando a colheita está liberada.
- Cotações: não há fonte oficial grátis, estável e sem chave para consultar por aqui; o
  produtor anota o preço que viu (cooperativa, CEPEA, cerealista) e o Atlas compara.
- Não substitui o agrônomo, a bula nem o receituário agronômico.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

URL_GEO = "https://geocoding-api.open-meteo.com/v1/search"
URL_PREVISAO = "https://api.open-meteo.com/v1/forecast"
AGENTE = "Mozilla/5.0 (compatible; Atlas-assistente/1.0)"
CACHE_S = 30 * 60
VELHO_MAX_S = 6 * 3600
DIAS_PASSADOS = 31

CONFIRA = "Confira a bula e o receituário."

banco = b.Banco(lambda: plugin.pasta / "lavoura.json",
                {"manejos": [], "cotacoes": [], "seq": 0})


class SemInternet(Exception):
    pass


# ------------------------------------------------------------------ rede

def baixar(url: str, tempo: float = 10.0):
    """GET que devolve JSON. Erro de rede vira SemInternet (os testes trocam esta função)."""
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


_cache: dict = {}
_trava = threading.Lock()


def _buscar(url: str):
    agora = time.time()
    with _trava:
        guardado = _cache.get(url)
    if guardado and agora - guardado[0] < CACHE_S:
        return guardado[1]
    try:
        dados = baixar(url)
    except SemInternet:
        if guardado and agora - guardado[0] < VELHO_MAX_S:
            return guardado[1]
        raise
    with _trava:
        _cache[url] = (agora, dados)
    return dados


UFS = {"ac": "acre", "al": "alagoas", "ap": "amapa", "am": "amazonas", "ba": "bahia",
       "ce": "ceara", "df": "distrito federal", "es": "espirito santo", "go": "goias",
       "ma": "maranhao", "mt": "mato grosso", "ms": "mato grosso do sul", "mg": "minas gerais",
       "pa": "para", "pb": "paraiba", "pr": "parana", "pe": "pernambuco", "pi": "piaui",
       "rj": "rio de janeiro", "rn": "rio grande do norte", "rs": "rio grande do sul",
       "ro": "rondonia", "rr": "roraima", "sc": "santa catarina", "sp": "sao paulo",
       "se": "sergipe", "to": "tocantins"}


def _local() -> tuple[dict | None, str]:
    """({nome, lat, lon}, erro)."""
    texto = (str(plugin.configuracao("local", "") or "").strip()
             or str(plugin.usuario.get("cidade") or "").strip())
    if not texto:
        return None, "Qual é o local da lavoura? Coloque a cidade ou as coordenadas em Configurar."
    m = re.fullmatch(r"\s*(-?\d{1,2}(?:[.,]\d+)?)\s*[;,\s]\s*(-?\d{1,3}(?:[.,]\d+)?)\s*", texto)
    if m and texto.count(",") <= 3:
        lat, lon = (float(x.replace(",", ".")) for x in m.groups())
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return {"nome": "", "lat": lat, "lon": lon}, ""
    achadas = plugin.config.ler("locais", {}) or {}
    chave = b.normal(texto)
    if chave in achadas:
        return achadas[chave], ""
    nome, _, dica = texto.partition(",")
    q = urllib.parse.urlencode({"name": nome.strip(), "count": 10, "language": "pt", "format": "json"})
    opcoes = _buscar(f"{URL_GEO}?{q}").get("results") or []
    if not opcoes:
        return None, f"Não achei {texto}. Tente as coordenadas da lavoura em Configurar."
    escolhida = opcoes[0]
    dica = b.normal(dica)
    if dica:
        dica = UFS.get(dica, dica)
        for o in opcoes:
            if dica in (b.normal(o.get("admin1")), b.normal(o.get("country_code"))):
                escolhida = o
                break
    loc = {"nome": escolhida.get("name") or nome.strip(), "lat": escolhida["latitude"],
           "lon": escolhida["longitude"]}
    achadas[chave] = loc
    plugin.config.salvar(locais=dict(list(achadas.items())[-10:]))
    return loc, ""


def _tempo(dias_passados: int = DIAS_PASSADOS):
    """(dados, local, None) ou (None, None, Resultado de erro)."""
    try:
        loc, erro = _local()
        if not loc:
            return None, None, Resultado(False, erro)
        q = {"latitude": round(loc["lat"], 4), "longitude": round(loc["lon"], 4), "timezone": "auto",
             "past_days": max(1, min(92, dias_passados)), "forecast_days": 7,
             "daily": "precipitation_sum,temperature_2m_min,temperature_2m_max,precipitation_probability_max",
             "hourly": "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_gusts_10m,"
                       "precipitation,precipitation_probability"}
        return _buscar(f"{URL_PREVISAO}?{urllib.parse.urlencode(q)}"), loc, None
    except SemInternet:
        return None, None, Resultado(False, "Estou sem internet agora; não consigo ver o tempo da lavoura.")
    except (KeyError, TypeError, ValueError):
        return None, None, Resultado(False, "O serviço do tempo respondeu algo estranho. Tente daqui a pouco.")


def _diario(dados) -> list[dict]:
    d = dados.get("daily") or {}
    dias = d.get("time") or []
    return [{k: (v[i] if i < len(v) else None) for k, v in d.items()} | {"dia": date.fromisoformat(t)}
            for i, t in enumerate(dias)]


def _onde(loc) -> str:
    return f"em {loc['nome']}" if loc.get("nome") else "na lavoura"


def _mm(v) -> str:
    return f"{b.numero(v or 0)} milímetro" + ("" if round(float(v or 0), 1) == 1 else "s")


# ------------------------------------------------------------------ chuva

@plugin.ferramenta(
    descricao=("Chuva na lavoura: quanto choveu (acumulado) nos últimos N dias e a previsão de "
               "chuva para os próximos dias, no local configurado. Use para 'quanto choveu na "
               "semana?', 'vai chover para plantar?'."),
    parametros={"dias_passados": {"type": "integer", "minimum": 1, "maximum": 92, "description": "Padrão 7."},
                "dias_previsao": {"type": "integer", "minimum": 1, "maximum": 7, "description": "Padrão 5."}})
def agro_chuva(dias_passados: int = 7, dias_previsao: int = 5) -> Resultado:
    n = int(dias_passados or 7)
    dados, loc, erro = _tempo(DIAS_PASSADOS if n <= DIAS_PASSADOS else 92)
    if erro:
        return erro
    hj = b.hoje()
    dias = _diario(dados)
    passados = [x for x in dias if hj - timedelta(days=n) <= x["dia"] < hj]
    soma = round(sum(x.get("precipitation_sum") or 0 for x in passados), 1)
    futuros = [x for x in dias if x["dia"] >= hj][: int(dias_previsao or 5)]
    msg = f"Nos últimos {len(passados)} dias choveu {_mm(soma)} {_onde(loc)}."
    if len(passados) < n:
        msg = f"Só tenho {len(passados)} dias para trás: choveu {_mm(soma)} {_onde(loc)}."
    com_chuva = [x for x in futuros if (x.get("precipitation_sum") or 0) >= 1]
    if com_chuva:
        partes = [f"{b.data_falada(x['dia'])} {_mm(x['precipitation_sum'])}" for x in com_chuva[:5]]
        total = sum(x.get("precipitation_sum") or 0 for x in futuros)
        msg += f" Previsão: {'; '.join(partes)}, cerca de {_mm(round(total, 1))} em {len(futuros)} dias."
    else:
        msg += f" Sem chuva que conte nos próximos {len(futuros)} dias."
    plugin.mostrar(f"🌧️ {b.numero(soma)} mm em {len(passados)} dias")
    return Resultado(True, msg, dados={"acumulado_mm": soma, "dias": len(passados),
                                       "previsao": [(x["dia"].isoformat(), x.get("precipitation_sum")) for x in futuros]})


# ------------------------------------------------------------------ geada

@plugin.ferramenta(
    descricao=("Risco de geada na lavoura nos próximos dias, pela temperatura mínima prevista "
               "(limiar configurável). Use para 'vai gear?', 'tem risco de geada esta semana?'."),
    parametros={"dias": {"type": "integer", "minimum": 1, "maximum": 7}})
def agro_geada(dias: int = 7) -> Resultado:
    dados, loc, erro = _tempo()
    if erro:
        return erro
    hj = b.hoje()
    limiar = float(plugin.configuracao("geada_limiar", 3))
    futuros = [x for x in _diario(dados) if x["dia"] >= hj][: int(dias or 7)]
    if not futuros:
        return Resultado(False, "A previsão veio sem os próximos dias. Tente daqui a pouco.")
    frios = [x for x in futuros if x.get("temperature_2m_min") is not None and x["temperature_2m_min"] <= limiar]
    menor = min(futuros, key=lambda x: x.get("temperature_2m_min") if x.get("temperature_2m_min") is not None else 99)
    if menor.get("temperature_2m_min") is None:
        return Resultado(False, "A previsão veio sem as temperaturas mínimas. Tente daqui a pouco.")
    if not frios:
        return Resultado(True, f"Sem risco de geada {_onde(loc)} nos próximos {len(futuros)} dias. "
                         f"A menor mínima é {b.numero(menor['temperature_2m_min'])} graus, {b.data_falada(menor['dia'])}.",
                         dados={"risco": []})
    partes = []
    for x in frios:
        t = x["temperature_2m_min"]
        nivel = "risco alto" if t <= 0 else "risco"
        partes.append(f"{b.data_falada(x['dia'])} mínima de {b.numero(t)} graus ({nivel})")
    plugin.mostrar("❄️ Geada: " + ", ".join(f"{x['dia'].day:02d}/{x['dia'].month:02d} {b.numero(x['temperature_2m_min'])}°" for x in frios[:4]))
    return Resultado(True, "Atenção à geada: " + "; ".join(partes) +
                     ". Perto do chão e nas baixadas costuma fazer mais frio.",
                     dados={"risco": [(x["dia"].isoformat(), x["temperature_2m_min"]) for x in frios]})


# ------------------------------------------------------------------ pulverização

def _criterios() -> dict:
    c = plugin.configuracao
    return {"vento_max": float(c("vento_max", 10)), "vento_min": float(c("vento_min", 3)),
            "temp_max": float(c("temp_max", 30)), "umidade_min": float(c("umidade_min", 55)),
            "chuva_prob_max": float(c("chuva_prob_max", 30)), "horas_sem_chuva": int(c("horas_sem_chuva", 2))}


def _motivo(h: dict, cr: dict) -> str | None:
    """None se a hora serve; senão o motivo principal."""
    if (h["chuva"] or 0) > 0 or (h["prob"] or 0) > cr["chuva_prob_max"]:
        return "chuva"
    if h["vento"] is None or h["vento"] > cr["vento_max"]:
        return "vento forte"
    if h["vento"] < cr["vento_min"]:
        return "pouco vento"
    if h["temp"] is not None and h["temp"] > cr["temp_max"]:
        return "calor"
    if h["umidade"] is not None and h["umidade"] < cr["umidade_min"]:
        return "ar seco"
    return None


@plugin.ferramenta(
    descricao=("Janela de pulverização na lavoura nas próximas horas: horários com vento entre o "
               "mínimo e o máximo, sem chuva (nem logo depois), temperatura e umidade adequadas "
               "(critérios configuráveis). Use para 'dá para pulverizar hoje?', 'qual o melhor "
               "horário para aplicar?'."),
    parametros={"horas": {"type": "integer", "minimum": 3, "maximum": 72, "description": "Quantas horas olhar à frente (padrão 24)."}})
def agro_pulverizacao(horas: int = 24) -> Resultado:
    dados, loc, erro = _tempo()
    if erro:
        return erro
    cr = _criterios()
    hh = dados.get("hourly") or {}

    def col(nome, i):
        v = hh.get(nome) or []
        return v[i] if i < len(v) else None

    todas = [{"t": datetime.fromisoformat(t), "temp": col("temperature_2m", i),
              "umidade": col("relative_humidity_2m", i), "vento": col("wind_speed_10m", i),
              "rajada": col("wind_gusts_10m", i), "chuva": col("precipitation", i),
              "prob": col("precipitation_probability", i)} for i, t in enumerate(hh.get("time") or [])]
    agora = b.agora().replace(minute=0, second=0, microsecond=0)
    fim = agora + timedelta(hours=int(horas or 24))
    idx = [i for i, h in enumerate(todas) if agora <= h["t"] < fim]
    if not idx:
        return Resultado(False, "A previsão por hora não cobre essas horas. Tente daqui a pouco.")
    boas, motivos = [], {}
    for i in idx:
        mot = _motivo(todas[i], cr)
        if not mot:
            depois = todas[i + 1: i + 1 + cr["horas_sem_chuva"]]
            if any((x["chuva"] or 0) > 0 or (x["prob"] or 0) > cr["chuva_prob_max"] for x in depois):
                mot = "chuva logo depois"
        if mot:
            motivos[mot] = motivos.get(mot, 0) + 1
        else:
            boas.append(todas[i])
    janelas = []
    for h in boas:
        if janelas and h["t"] - janelas[-1][-1]["t"] == timedelta(hours=1):
            janelas[-1].append(h)
        else:
            janelas.append([h])
    if not janelas:
        principal = max(motivos, key=motivos.get) if motivos else "tempo"
        return Resultado(True, f"Nas próximas {horas} horas não vi janela boa para pulverizar; o problema é mais {principal}. {CONFIRA}",
                         dados={"janelas": [], "motivos": motivos})
    partes = []
    for j in janelas[:3]:
        ini, ult = j[0]["t"], j[-1]["t"] + timedelta(hours=1)
        dia = b.data_falada(ini.date())
        vmax = max(x["vento"] for x in j)
        partes.append(f"{dia} das {b.hora_falada(ini.strftime('%H:%M'))} às {b.hora_falada(ult.strftime('%H:%M'))} "
                      f"(vento até {b.numero(vmax)} km/h)")
    rajada = max((x["rajada"] or 0) for j in janelas for x in j)
    msg = "Dá para pulverizar " + "; ".join(partes) + "."
    if rajada > cr["vento_max"] * 1.5:
        msg += f" Rajadas de até {b.numero(rajada)} km/h."
    plugin.mostrar("🚜 " + " | ".join(p.split(" (")[0] for p in partes))
    return Resultado(True, f"{msg} {CONFIRA}",
                     dados={"janelas": [(j[0]["t"].isoformat(), (j[-1]["t"] + timedelta(hours=1)).isoformat()) for j in janelas],
                            "motivos": motivos, "criterios": cr})


# ------------------------------------------------------------------ caderno de campo

def _talhao_nome(t: str) -> str:
    t = t.strip()
    return f"talhão {t}" if t.isdigit() else t


@plugin.ferramenta(
    descricao=("Anota no caderno de campo uma atividade num talhão: aplicação (produto, dose, "
               "carência em dias), plantio, adubação, colheita... Com a carência, diz a data em "
               "que a colheita fica liberada. A carência vem da bula/receituário: pergunte se não souber."),
    parametros={"talhao": {"type": "string", "description": "Nome ou número do talhão."},
                "atividade": {"type": "string", "description": "aplicação de fungicida, plantio, adubação de cobertura..."},
                "produto": {"type": "string"},
                "dose": {"type": "string", "description": "Ex.: '2 L/ha', '300 kg/ha'."},
                "data": {"type": "string", "description": "Padrão hoje. 'ontem', '05/12'."},
                "carencia_dias": {"type": "integer", "minimum": 0, "maximum": 365,
                                  "description": "Intervalo de segurança do produto, em dias (da bula)."},
                "area_ha": {"type": "number", "minimum": 0}},
    obrigatorios=["talhao", "atividade"], nivel="avisa")
def agro_manejo_registrar(talhao: str, atividade: str, produto: str = "", dose: str = "",
                          data: str = "hoje", carencia_dias: int | None = None,
                          area_ha: float | None = None) -> Resultado:
    dia = b.ler_data(data or "hoje")
    if not dia:
        return Resultado(False, "Não entendi a data. Diga hoje, ontem ou o dia e o mês.")
    if not talhao.strip() or not atividade.strip():
        return Resultado(False, "Preciso do talhão e da atividade.")
    reg = {"talhao": _talhao_nome(talhao), "atividade": atividade.strip(), "produto": produto.strip(),
           "dose": dose.strip(), "data": dia.isoformat(), "area_ha": area_ha}
    msg = f"Anotei no {reg['talhao']}: {reg['atividade']}"
    msg += f" com {reg['produto']}" if reg["produto"] else ""
    msg += f", {reg['dose']}" if reg["dose"] else ""
    msg += f", {b.data_falada(dia)}."
    if carencia_dias is not None:
        libera = dia + timedelta(days=int(carencia_dias))
        reg["carencia_dias"] = int(carencia_dias)
        reg["libera"] = libera.isoformat()
        msg += f" Colheita liberada a partir de {b.data_falada(libera)}. {CONFIRA}"
    with banco.mudar() as d:
        reg["talhao"] = next((r["talhao"] for r in d["manejos"]
                              if b.normal(r["talhao"]) == b.normal(reg["talhao"])), reg["talhao"])
        reg["id"] = banco.novo_id(d)
        d["manejos"].append(reg)
    return Resultado(True, msg, dados=reg)


@plugin.ferramenta(
    descricao=("Mostra o histórico de manejo de um talhão e se a colheita já está liberada pela "
               "carência dos produtos aplicados. Sem talhão, diz quais talhões ainda estão em carência."),
    parametros={"talhao": {"type": "string"},
                "quantos": {"type": "integer", "minimum": 1, "maximum": 20}})
def agro_talhao(talhao: str = "", quantos: int = 5) -> Resultado:
    hj = b.hoje()
    manejos = banco.ler()["manejos"]
    if not talhao.strip():
        em = {}
        for r in manejos:
            if r.get("libera") and date.fromisoformat(r["libera"]) > hj:
                atual = em.get(r["talhao"])
                if not atual or r["libera"] > atual["libera"]:
                    em[r["talhao"]] = r
        if not em:
            return Resultado(True, "Nenhum talhão em carência agora." if manejos else "O caderno de campo ainda está vazio.")
        partes = [f"{t} até {b.data_falada(date.fromisoformat(r['libera']) - timedelta(days=1))} por {r['produto'] or r['atividade']}"
                  for t, r in sorted(em.items(), key=lambda x: x[1]["libera"])]
        return Resultado(True, "Em carência: " + "; ".join(partes) + ".", dados=list(em))
    alvo = b.normal(_talhao_nome(talhao))
    nomes = {b.normal(r["talhao"]): r["talhao"] for r in manejos}
    if alvo in nomes:
        achado = {"nome": alvo}
    elif any(c.isdigit() for c in alvo):
        achado = None                       # "talhão 9" não é o "talhão 3"
    else:
        achado = b.achar([{"nome": n} for n in nomes], alvo)
    if not achado:
        return Resultado(False, f"Não tenho nada anotado no {_talhao_nome(talhao)}.")
    nome = nomes[achado["nome"]]
    regs = sorted((r for r in manejos if r["talhao"] == nome), key=lambda r: (r["data"], r["id"]))
    partes = [f"{b.data_falada(date.fromisoformat(r['data']))}: {r['atividade']}"
              + (f" com {r['produto']}" if r["produto"] else "") + (f" {r['dose']}" if r["dose"] else "")
              for r in regs[-int(quantos or 5):][::-1]]
    msg = f"{nome[0].upper() + nome[1:]}: " + "; ".join(partes) + "."
    carencias = [r for r in regs if r.get("libera")]
    if carencias:
        ultima = max(carencias, key=lambda r: r["libera"])
        libera = date.fromisoformat(ultima["libera"])
        if libera > hj:
            msg += f" Colheita liberada só a partir de {b.data_falada(libera)}, pela carência do {ultima['produto'] or ultima['atividade']}."
        else:
            msg += " Carência cumprida, colheita liberada."
    return Resultado(True, msg, dados={"talhao": nome, "registros": regs,
                                       "libera": max((r["libera"] for r in carencias), default=None)})


# ------------------------------------------------------------------ cotações

@plugin.ferramenta(
    descricao=("Cotações agrícolas anotadas pelo produtor (não há fonte oficial grátis e sem "
               "chave para buscar sozinho): 'registrar' guarda o preço que ele viu (soja, milho, "
               "boi, café...) com unidade e praça; 'ver' diz a última e quanto mudou desde a anterior."),
    parametros={"acao": {"type": "string", "enum": ["registrar", "ver"]},
                "produto": {"type": "string"},
                "valor": {"type": "number", "description": "Preço em reais."},
                "unidade": {"type": "string", "description": "saca de 60 kg, arroba, tonelada..."},
                "praca": {"type": "string", "description": "Onde: cooperativa, cidade, CEPEA/Paranaguá..."}},
    obrigatorios=["acao"])
def agro_cotacao(acao: str, produto: str = "", valor: float | None = None, unidade: str = "",
                 praca: str = "") -> Resultado:
    if acao == "registrar":
        if not produto.strip() or valor is None:
            return Resultado(False, "Diga o produto e o preço que você viu.")
        with banco.mudar() as d:
            d["cotacoes"].append({"produto": produto.strip(), "valor": round(float(valor), 2),
                                  "unidade": unidade.strip() or "saca", "praca": praca.strip(),
                                  "data": b.hoje().isoformat()})
        return Resultado(True, f"Anotei {produto.strip()} a {b.reais(valor)} a {unidade.strip() or 'saca'}"
                         + (f" em {praca.strip()}" if praca.strip() else "") + ".")
    cot = banco.ler()["cotacoes"]
    if not cot:
        return Resultado(True, "Ainda não tem cotação anotada. Me diga o preço que viu que eu guardo.")
    if produto.strip():
        alvo = b.achar([{"nome": c["produto"]} for c in cot], produto)
        if not alvo:
            return Resultado(True, f"Não tenho cotação de {produto} anotada.")
        mesmas = [c for c in cot if b.normal(c["produto"]) == b.normal(alvo["nome"])]
        if praca.strip():
            mesmas = [c for c in mesmas if b.normal(praca) in b.normal(c["praca"])] or mesmas
        ult = mesmas[-1]
        msg = (f"{ult['produto']}: {b.reais(ult['valor'])} a {ult['unidade']}"
               + (f" em {ult['praca']}" if ult["praca"] else "")
               + f", anotado {b.data_falada(date.fromisoformat(ult['data']))}.")
        if len(mesmas) > 1:
            ant = mesmas[-2]
            dif = ult["valor"] - ant["valor"]
            if ant["valor"]:
                pct = dif / ant["valor"] * 100
                sentido = "subiu" if dif > 0 else "caiu" if dif < 0 else "ficou igual"
                msg += f" {sentido.capitalize()}" + (f" {b.numero(abs(pct))}%" if dif else "") + \
                       f" desde {b.data_falada(date.fromisoformat(ant['data']))}."
        return Resultado(True, msg, dados=ult)
    ultimas = {}
    for c in cot:
        ultimas[b.normal(c["produto"])] = c
    partes = [f"{c['produto']} {b.reais(c['valor'])}" for c in ultimas.values()]
    return Resultado(True, "Últimas anotadas: " + "; ".join(partes) + ".", dados=list(ultimas.values()))
