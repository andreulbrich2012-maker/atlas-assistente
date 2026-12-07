# SPDX-License-Identifier: MIT
"""Plugin oficial Alertas: avisos oficiais para a cidade, sem inventar nada.

Fontes (grátis, sem chave):
  - INMET, avisos meteorológicos (https://alertas2.inmet.gov.br): a API pública
    apiprevmet3.inmet.gov.br/avisos/ativos traz cada aviso com polígono, municípios (código
    IBGE), severidade (amarelo/laranja/vermelho), início e fim. O RSS (/avisos/rss) é leve e
    serve para saber se algo mudou antes de baixar o JSON grande (~400 KB).
    O servidor recusa conexões sem User-Agent: mandamos um.
  - USGS, terremotos (https://earthquake.usgs.gov, feed GeoJSON das últimas 24 h, M2.5+),
    filtrados pela distância até a cidade e pela magnitude.
  - Defesa Civil: o "Defesa Civil Alerta" (SMS 40199 e cell broadcast) e a IDAP não têm API
    pública aberta e estável hoje (idap.mdr.gov.br nem resolve). Os avisos de chuva, vento e
    calor da Defesa Civil partem dos do INMET, então ficam cobertos por ele. Se um dia sair
    um feed CAP aberto, entra aqui como mais uma fonte.

A cada 15 min: olha as fontes, avisa (ilha + uma frase curta) o que é novo e guarda o que já
avisou (não repete; só avisa de novo se a severidade subir). Sem internet: fica quieto.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

URL_INMET = "https://apiprevmet3.inmet.gov.br/avisos/ativos"
URL_INMET_RSS = "https://apiprevmet3.inmet.gov.br/avisos/rss"
URL_USGS = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
URL_GEO = "https://geocoding-api.open-meteo.com/v1/search"
AGENTE = "Mozilla/5.0 (compatible; Atlas-assistente/1.0)"
INTERVALO_S = 15 * 60
CACHE_S = 10 * 60
NOITE = (22, 7)
BRASILIA = timezone(timedelta(hours=-3))       # horários do INMET (sem horário de verão)

COR = {"Perigo Potencial": "amarelo", "Perigo": "laranja", "Grande Perigo": "vermelho"}
GRAU = {"amarelo": 1, "laranja": 2, "vermelho": 3}
CALOR = {"onda de calor", "baixa umidade"}

# Terremoto conta se: (distância máxima em km, magnitude mínima)
TERREMOTO = [(300, 3.0), (1000, 5.0), (3000, 6.5)]


class SemInternet(Exception):
    pass


# ------------------------------------------------------------------ rede

def baixar(url: str, tempo: float = 15.0) -> bytes:
    """GET cru. Erro de rede vira SemInternet (os testes trocam esta função)."""
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            return r.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SemInternet(str(e)) from e


def _json(url: str):
    try:
        return json.loads(baixar(url).decode("utf-8"))
    except ValueError as e:
        raise SemInternet(f"resposta estranha de {url}") from e


def _agora() -> datetime:
    return datetime.now(timezone.utc)


_cache: dict = {}
_trava = threading.Lock()


def _guardado(chave: str, idade_max: float):
    with _trava:
        g = _cache.get(chave)
    return g[1] if g and time.time() - g[0] < idade_max else None


def _guardar(chave: str, dados):
    with _trava:
        _cache[chave] = (time.time(), dados)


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
SIGLA = {v: k.upper() for k, v in UFS.items()}


def cidade_padrao() -> str:
    return (str(plugin.configuracao("cidade", "") or "").strip()
            or str(plugin.usuario.get("cidade") or "").strip())


def achar_cidade(texto: str) -> dict | None:
    """'Campinas, SP' -> {nome, lat, lon, uf, pais}. Guarda o que já achou."""
    chave = _sem_acento(texto)
    achadas = plugin.config.ler("cidades", {}) or {}
    if chave in achadas:
        return achadas[chave]
    nome, _, dica = texto.partition(",")
    q = urllib.parse.urlencode({"name": nome.strip(), "count": 10, "language": "pt",
                                "format": "json"})
    opcoes = (_json(f"{URL_GEO}?{q}") or {}).get("results") or []
    if not opcoes:
        return None
    escolhida = opcoes[0]
    dica = UFS.get(_sem_acento(dica), _sem_acento(dica))
    if dica:
        for o in opcoes:
            if dica in (_sem_acento(o.get("admin1")), _sem_acento(o.get("country")),
                        _sem_acento(o.get("country_code"))):
                escolhida = o
                break
    cid = {"nome": escolhida.get("name") or nome.strip(), "lat": escolhida["latitude"],
           "lon": escolhida["longitude"], "pais": escolhida.get("country_code") or "",
           "uf": SIGLA.get(_sem_acento(escolhida.get("admin1")), "")}
    achadas[chave] = cid
    plugin.config.salvar(cidades=dict(list(achadas.items())[-20:]))
    return cid


# ------------------------------------------------------------------ geometria

def distancia_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _dentro_anel(lon, lat, anel) -> bool:
    dentro = False
    j = len(anel) - 1
    for i in range(len(anel)):
        xi, yi = anel[i][0], anel[i][1]
        xj, yj = anel[j][0], anel[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            dentro = not dentro
        j = i
    return dentro


def dentro(lon, lat, geometria: dict) -> bool:
    """Ponto dentro de um Polygon/MultiPolygon GeoJSON (com buracos)."""
    tipo = (geometria or {}).get("type")
    coords = (geometria or {}).get("coordinates") or []
    poligonos = [coords] if tipo == "Polygon" else coords if tipo == "MultiPolygon" else []
    for pol in poligonos:
        if pol and _dentro_anel(lon, lat, pol[0]) and \
                not any(_dentro_anel(lon, lat, buraco) for buraco in pol[1:]):
            return True
    return False


# ------------------------------------------------------------------ INMET

def _inmet_bruto(forcar: bool = False) -> list:
    """Todos os avisos ativos do INMET (hoje + futuros). Baixa o JSON grande só quando o RSS
    mudou (ou o JSON guardado tem mais de 3 h)."""
    guardado = _guardado("inmet", CACHE_S)
    if guardado is not None and not forcar:
        return guardado
    try:
        rss = baixar(URL_INMET_RSS).decode("utf-8", "replace")
        ids = sorted(set(re.findall(r"/avisos/rss/(\d+)", rss)))
    except SemInternet:
        ids = None
    anterior = _guardado("inmet_json", 3 * 3600)
    if ids is not None and anterior is not None and ids == _guardado("inmet_ids", 3 * 3600):
        _guardar("inmet", anterior)
        return anterior
    dados = _json(URL_INMET)
    avisos = []
    for grupo in ("hoje", "futuro"):
        for a in (dados or {}).get(grupo) or []:
            if isinstance(a, dict):
                a = {k: v for k, v in a.items() if k != "icone"}      # imagem base64, inútil
                avisos.append(a)
    _guardar("inmet_json", avisos)
    _guardar("inmet", avisos)
    if ids is not None:
        _guardar("inmet_ids", ids)
    return avisos


def _hora_inmet(texto: str):
    try:
        return datetime.strptime(texto.strip()[:16], "%Y-%m-%d %H:%M").replace(tzinfo=BRASILIA)
    except (ValueError, AttributeError):
        return None


def _na_cidade(aviso: dict, cid: dict) -> bool:
    if cid.get("uf"):
        alvo = _sem_acento(f"{cid['nome']} - {cid['uf']}")
        for m in str(aviso.get("municipios") or "").split(","):
            if _sem_acento(re.sub(r"\s*\(\d+\)\s*$", "", m)) == alvo:
                return True
    try:
        geo = aviso.get("poligono")
        geo = json.loads(geo) if isinstance(geo, str) else geo
        return dentro(cid["lon"], cid["lat"], geo)
    except (ValueError, TypeError, KeyError):
        return False


def avisos_inmet(cid: dict, tipos: set | None = None) -> list:
    """Avisos do INMET que pegam a cidade e ainda não acabaram, do mais grave ao mais leve.
    tipos: {"tempo_severo", "calor"} (None = todos)."""
    agora = _agora()
    saida = []
    for a in _inmet_bruto():
        fim = _hora_inmet(a.get("fim") or "")
        if a.get("encerrado") or (fim and fim < agora) or not _na_cidade(a, cid):
            continue
        evento = str(a.get("descricao") or "aviso").strip()
        tipo = "calor" if _sem_acento(evento) in CALOR else "tempo_severo"
        if tipos is not None and tipo not in tipos:
            continue
        cor = COR.get(str(a.get("severidade") or "").strip(), "amarelo")
        saida.append({"chave": f"inmet:{a.get('id_aviso') or a.get('id')}", "fonte": "INMET",
                      "tipo": tipo, "cor": cor, "evento": evento,
                      "inicio": _hora_inmet(a.get("inicio") or ""), "fim": fim,
                      "riscos": a.get("riscos")})
    saida.sort(key=lambda x: (-GRAU[x["cor"]], x["inicio"] or agora))
    return saida


# ------------------------------------------------------------------ USGS

def terremotos(cid: dict) -> list:
    """Terremotos das últimas 24 h que contam para a cidade (perto ou muito fortes)."""
    dados = _guardado("usgs", CACHE_S)
    if dados is None:
        dados = _json(URL_USGS)
        _guardar("usgs", dados)
    saida = []
    for f in (dados or {}).get("features") or []:
        try:
            p, (lon, lat, *_) = f["properties"], f["geometry"]["coordinates"]
            mag = float(p["mag"])
        except (KeyError, TypeError, ValueError):
            continue
        km = distancia_km(cid["lat"], cid["lon"], lat, lon)
        if not any(km <= dmax and mag >= mmin for dmax, mmin in TERREMOTO):
            continue
        cor = "vermelho" if mag >= 6.5 and km <= 1000 else \
              "laranja" if (mag >= 5.0 and km <= 300) or (mag >= 6.0 and km <= 1000) else "amarelo"
        saida.append({"chave": f"usgs:{f.get('id')}", "fonte": "USGS", "tipo": "terremoto",
                      "cor": cor, "evento": "terremoto", "magnitude": mag, "km": round(km),
                      "lugar": str(p.get("place") or ""),
                      "quando": datetime.fromtimestamp((p.get("time") or 0) / 1000, timezone.utc)})
    saida.sort(key=lambda x: (-x["magnitude"], x["km"]))
    return saida


# ------------------------------------------------------------------ frases

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _hora(t: datetime) -> str:
    return f"{t.hour}h" if t.minute == 0 else f"{t.hour}h{t.minute:02d}"


def _quando(a: dict) -> str:
    hoje = _agora().astimezone(BRASILIA).date()
    ini = a["inicio"].astimezone(BRASILIA) if a.get("inicio") else None
    fim = a["fim"].astimezone(BRASILIA) if a.get("fim") else None
    if ini is None or ini.date() <= hoje and ini <= _agora():
        return f"até {'amanhã às ' if fim and fim.date() > hoje else 'as '}{_hora(fim)}" if fim else "agora"
    dia = "hoje" if ini.date() == hoje else "amanhã" if ini.date() == hoje + timedelta(days=1) \
        else DIAS[ini.weekday()]
    if fim and fim.date() == ini.date() and ini.hour == 0 and fim.hour == 23:
        return f"{dia}, o dia todo"
    return f"{dia}, das {_hora(ini)}" + (f" às {_hora(fim)}" if fim else "")


def _distancia(km: int) -> str:
    return "bem perto daqui" if km < 50 else f"a {km} km daqui"


def frase(a: dict, cidade: str) -> str:
    """Uma frase curta, sempre com a fonte."""
    if a["tipo"] == "terremoto":
        mag = f"{a['magnitude']:.1f}".replace(".", ",")
        lugar = a["lugar"].split(" of ")[-1] if a["lugar"] else ""
        return (f"Terremoto de magnitude {mag} {_distancia(a['km'])}"
                + (f", em {lugar}" if lugar else "") + ". Fonte: USGS.")
    return f"Alerta {a['cor']} de {a['evento'].lower()} em {cidade}, {_quando(a)}. Fonte: INMET."


# ------------------------------------------------------------------ ferramenta

@plugin.ferramenta(
    descricao="Diz se tem ALERTA OFICIAL para a cidade agora: tempo severo, chuva forte, "
              "tempestade, vendaval, calor (INMET, que também é a base dos avisos da Defesa "
              "Civil) e terremotos (USGS). Use para 'tem algum alerta?', 'tem aviso da Defesa "
              "Civil?', 'teve terremoto?'. Fale só o que a ferramenta trouxe, com a fonte.",
    parametros={"cidade": {"type": "string",
                           "description": "só se ele perguntar de OUTRA cidade; vazio = a dele"}},
    tempo_maximo=30)
def tem_alerta(cidade: str = "") -> Resultado:
    texto = (cidade or "").strip() or cidade_padrao()
    if not texto:
        return Resultado(False, "Não sei a sua cidade. Coloque em Configurar, no plugin Alertas.")
    try:
        cid = achar_cidade(texto)
    except SemInternet:
        return Resultado(False, "Estou sem internet agora, não consegui ver os alertas.")
    if cid is None:
        return Resultado(False, f"Não achei a cidade {texto}.")
    achados, falhas = [], []
    if cid.get("pais") == "BR":
        try:
            achados += avisos_inmet(cid)
        except SemInternet:
            falhas.append("INMET")
    try:
        achados += terremotos(cid)
    except SemInternet:
        falhas.append("USGS")
    if len(falhas) == 2 or (falhas == ["USGS"] and cid.get("pais") != "BR"):
        return Resultado(False, "Estou sem internet agora, não consegui ver os alertas.")
    if achados:
        partes = [frase(a, cid["nome"]) for a in achados[:3]]
        if len(achados) > 3:
            partes.append(f"E mais {len(achados) - 3}.")
        msg = " ".join(partes)
        plugin.mostrar("⚠️ " + partes[0])
    else:
        fontes = "INMET e USGS" if cid.get("pais") == "BR" else "USGS (o INMET só cobre o Brasil)"
        fontes = " e ".join(f for f in ("INMET", "USGS") if f not in falhas) \
            if falhas and cid.get("pais") == "BR" else fontes
        msg = f"Nenhum alerta oficial para {cid['nome']} agora. Fonte: {fontes}."
    if falhas and cid.get("pais") == "BR":
        msg += f" Não consegui ver o {' nem o '.join(falhas)} agora."
    return Resultado(True, msg, dados={"alertas": [
        {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in a.items()}
        for a in achados]})


# ------------------------------------------------------------------ vigiar

_parar = threading.Event()


def _noite() -> bool:
    h = _agora().astimezone(BRASILIA).hour
    return h >= NOITE[0] or h < NOITE[1]


def checar() -> list:
    """Uma olhada: avisa o que é novo (ou ficou mais grave). Devolve as frases avisadas."""
    texto = cidade_padrao()
    if not texto:
        return []
    try:
        cid = achar_cidade(texto)
    except SemInternet:
        return []
    if cid is None:
        return []
    achados = []
    tipos = {t for t in ("tempo_severo", "calor") if plugin.configuracao(t, True)}
    if tipos and cid.get("pais") == "BR":
        try:
            achados += avisos_inmet(cid, tipos)
        except SemInternet:
            pass
    if plugin.configuracao("terremoto", True):
        try:
            achados += terremotos(cid)
        except SemInternet:
            pass
    avisados = dict(plugin.config.ler("avisados", {}) or {})
    agora = time.time()
    avisados = {k: v for k, v in avisados.items()
                if isinstance(v, dict) and v.get("ate", 0) > agora}      # esquece os vencidos
    falados = []
    de_noite = plugin.configuracao("de_noite", "graves")
    for a in achados:
        antes = avisados.get(a["chave"])
        if antes and GRAU.get(antes.get("cor"), 0) >= GRAU[a["cor"]]:
            continue                                                 # já avisado (não repete)
        fim = a.get("fim") or (a.get("quando") or _agora()) + timedelta(days=1)
        avisados[a["chave"]] = {"cor": a["cor"], "ate": max(fim.timestamp(), agora) + 86400}
        f = frase(a, cid["nome"])
        falar = not _noite() or de_noite == "todos" or \
            (de_noite == "graves" and GRAU[a["cor"]] >= 2)
        if falar:
            plugin.avisar(f)
        else:
            plugin.mostrar("⚠️ " + f)
        falados.append(f)
    plugin.config.salvar(avisados=avisados)
    return falados


def _vigiar():
    if _parar.wait(120):                 # deixa o Atlas terminar de ligar
        return
    while not _parar.is_set():
        try:
            checar()
        except Exception:
            pass                         # nunca derruba nada; tenta de novo em 15 min
        if _parar.wait(INTERVALO_S):
            return


@plugin.ao_ligar
def _ligar():
    _parar.clear()
    threading.Thread(target=_vigiar, daemon=True, name="alertas").start()


@plugin.ao_desligar
def _desligar():
    _parar.set()


@plugin.ao_mudar_configuracoes
def _mudou(novas: dict):
    with _trava:
        _cache.clear()
