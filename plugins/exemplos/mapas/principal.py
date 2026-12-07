# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Mapas e trânsito.

- Onde fica: Nominatim (OpenStreetMap; grátis, pede User-Agent e no máximo 1 pedido por
  segundo). Procura primeiro perto da cidade de partida.
- Quanto tempo: OSRM (router.project-osrm.org para carro; routing.openstreetmap.de para a pé e
  bicicleta). É o tempo SEM trânsito: para o trânsito de agora, o Atlas abre o Google Maps.
- Abrir rota: link oficial do Google Maps (maps/dir/?api=1), no navegador.
Os lugares achados ficam num cache em <dados>/lugares.json (não pergunta duas vezes).
O ponto de partida é o que o usuário escreveu em Configurar (pode ser um bairro) ou a cidade do
perfil; o Atlas não guarda endereço de casa na memória.
"""
from __future__ import annotations

import json
import math
import subprocess
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

AGENTE = "Atlas-assistente/1.0 (plugin mapas)"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
ROTAS = {"carro": "https://router.project-osrm.org/route/v1/driving/",
         "a_pe": "https://routing.openstreetmap.de/routed-foot/route/v1/driving/",
         "bicicleta": "https://routing.openstreetmap.de/routed-bike/route/v1/driving/"}
MODO_GOOGLE = {"carro": "driving", "a_pe": "walking", "bicicleta": "bicycling",
               "onibus": "transit"}
FALADO = {"carro": "de carro", "a_pe": "a pé", "bicicleta": "de bicicleta",
          "onibus": "de ônibus"}


class SemInternet(Exception):
    pass


_ultimo_pedido = [0.0]
_trava_rede = threading.Lock()


def pedir(url: str):
    """GET JSON respeitando 1 pedido/s no Nominatim. Os testes trocam."""
    with _trava_rede:
        espera = 1.05 - (time.monotonic() - _ultimo_pedido[0])
        if "nominatim" in url and espera > 0:
            time.sleep(espera)
        _ultimo_pedido[0] = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE,
                                               "Accept-Language": "pt-BR,pt"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def abrir(url: str):
    subprocess.Popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


# ------------------------------------------------------------------ lugares
_trava = threading.Lock()


def _cache() -> dict:
    try:
        return json.loads((plugin.pasta / "lugares.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _guardar(chave: str, lugar: dict):
    with _trava:
        c = _cache()
        c[chave] = lugar
        if len(c) > 300:
            c = dict(list(c.items())[-300:])
        (plugin.pasta / "lugares.json").write_text(json.dumps(c, ensure_ascii=False),
                                                   encoding="utf-8")


def _cidade() -> str:
    return (plugin.usuario.get("cidade") or "").strip()


def _partida_texto() -> str:
    return (plugin.configuracao("partida", "") or "").strip() or _cidade()


def _curto(display: str) -> str:
    partes = [p.strip() for p in display.split(",")]
    sem = [p for p in partes if p not in ("Brasil", "Região Sul", "Região Sudeste",
                                          "Região Nordeste", "Região Norte",
                                          "Região Centro-Oeste") and not p[:5].isdigit()]
    return ", ".join(sem[:4])


def geocodificar(texto: str, perto: bool = True) -> dict | None:
    """{"nome", "lat", "lon"} ou None. Tenta "<lugar>, <cidade>" antes de só "<lugar>"."""
    texto = (texto or "").strip()
    if not texto:
        return None
    cidade = _cidade()
    tentativas = []
    if perto and cidade and _normal(cidade.split(",")[0]) not in _normal(texto):
        tentativas.append(f"{texto}, {cidade}")
    tentativas.append(texto)
    for q in tentativas:
        chave = _normal(q)
        guardado = _cache().get(chave)
        if guardado:
            return guardado
        achados = pedir(NOMINATIM + "?" + urllib.parse.urlencode(
            {"q": q, "format": "jsonv2", "limit": 1, "countrycodes": "br",
             "accept-language": "pt-BR"}))
        if achados:
            a = achados[0]
            lugar = {"nome": _curto(a.get("display_name", q)), "lat": float(a["lat"]),
                     "lon": float(a["lon"])}
            _guardar(chave, lugar)
            return lugar
    return None


def _distancia_km(a: dict, b: dict) -> float:
    r = 6371.0
    f1, f2 = math.radians(a["lat"]), math.radians(b["lat"])
    df, dl = f2 - f1, math.radians(b["lon"] - a["lon"])
    h = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _km(km: float) -> str:
    if km < 1:
        return f"{int(round(km * 1000, -1))} metros"
    return f"{km:.1f} km".replace(".", ",") if km < 10 else f"{round(km)} km"


def _tempo(seg: float) -> str:
    minutos = max(1, round(seg / 60))
    if minutos < 60:
        return f"{minutos} minutos" if minutos > 1 else "1 minuto"
    h, m = divmod(minutos, 60)
    if h >= 24:
        d, h = divmod(h, 24)
        dias = f"{d} dia{'s' if d > 1 else ''}"
        return f"{dias} e {h} hora{'s' if h > 1 else ''}" if h else dias
    return f"{h}h{m:02d}" if m else f"{h} hora{'s' if h > 1 else ''}"


# ------------------------------------------------------------------ ferramentas
@plugin.ferramenta(
    descricao="Diz onde fica um lugar (endereço, bairro, cidade) e a que distância está do "
              "ponto de partida ('onde fica a rodoviária?', 'onde é o centro?'). Procura perto da "
              "cidade do usuário primeiro.",
    parametros={"lugar": {"type": "string"}}, obrigatorios=["lugar"], tempo_maximo=20)
def onde_fica(lugar: str) -> Resultado:
    try:
        achado = geocodificar(lugar)
        partida = geocodificar(_partida_texto(), perto=False) if _partida_texto() else None
    except SemInternet:
        return Resultado(False, "Estou sem internet para procurar no mapa.")
    if not achado:
        return Resultado(False, f"Não achei {lugar} no mapa. Pergunte com o nome da cidade.")
    longe = ""
    if partida:
        km = _distancia_km(partida, achado)
        longe = f" Fica a uns {_km(km)} em linha reta daqui." if km >= 0.2 else " É bem aqui perto."
    return Resultado(True, f"{achado['nome']}.{longe}", dados=achado, verificado=True)


def _rota(origem: dict, destino: dict, modo: str) -> tuple[float, float] | None:
    url = ROTAS[modo] + f"{origem['lon']},{origem['lat']};{destino['lon']},{destino['lat']}" \
                        "?overview=false"
    d = pedir(url)
    if not d or d.get("code") != "Ok" or not d.get("routes"):
        return None
    r = d["routes"][0]
    return float(r["duration"]), float(r["distance"])


@plugin.ferramenta(
    descricao="Quanto tempo leva e quantos km até um lugar, de carro, a pé ou de bicicleta "
              "('quanto tempo até Torres?', 'dá para ir a pé até a praia?'). origem vazia = o "
              "ponto de partida das configurações. É o tempo sem trânsito; se ele perguntar do "
              "trânsito agora, use abrir_rota.",
    parametros={"destino": {"type": "string"}, "origem": {"type": "string"},
                "modo": {"type": "string", "enum": ["carro", "a_pe", "bicicleta"]}},
    obrigatorios=["destino"], tempo_maximo=30)
def quanto_tempo_ate(destino: str, origem: str = "", modo: str = "") -> Resultado:
    modo = modo or plugin.configuracao("modo", "carro")
    if modo not in ROTAS:
        modo = "carro"
    origem_txt = (origem or "").strip() or _partida_texto()
    if not origem_txt:
        return Resultado(False, "De onde? Diga a partida, ou escreva o ponto de partida nas "
                                "configurações do plugin Mapas.")
    try:
        a = geocodificar(origem_txt, perto=bool(origem))
        b = geocodificar(destino)
        if not a or not b:
            falta = origem_txt if not a else destino
            return Resultado(False, f"Não achei {falta} no mapa.")
        rota = _rota(a, b, modo)
    except SemInternet:
        return Resultado(False, "Estou sem internet para calcular a rota.")
    if rota is None:
        return Resultado(False, f"Não achei caminho {FALADO[modo]} até {b['nome']}.")
    seg, metros = rota
    aviso = " sem contar o trânsito" if modo == "carro" else ""
    return Resultado(True, f"Até {b['nome'].split(',')[0]}: {_tempo(seg)} {FALADO[modo]} "
                           f"({_km(metros / 1000)}),{aviso}.".replace(",.", "."),
                     dados={"segundos": seg, "metros": metros, "modo": modo}, verificado=True)


@plugin.ferramenta(
    descricao="Abre a rota no Google Maps no navegador, com o trânsito de agora ('abre a rota "
              "até o shopping', 'como está o trânsito para o centro?', 'me mostra no "
              "mapa'). Sem destino de rota (só 'mostra onde fica X'), abre o lugar.",
    parametros={"destino": {"type": "string"}, "origem": {"type": "string"},
                "modo": {"type": "string", "enum": list(MODO_GOOGLE)},
                "so_mostrar": {"type": "boolean", "description": "Só mostrar o lugar, sem rota."}},
    obrigatorios=["destino"], tempo_maximo=5)
def abrir_rota(destino: str, origem: str = "", modo: str = "", so_mostrar: bool = False) -> Resultado:
    destino = (destino or "").strip()
    if not destino:
        return Resultado(False, "Para onde?")
    if so_mostrar:
        abrir("https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(destino))
        return Resultado(True, f"Abri {destino} no mapa.")
    modo = modo or plugin.configuracao("modo", "carro")
    params = {"api": "1", "destination": destino, "travelmode": MODO_GOOGLE.get(modo, "driving")}
    origem = (origem or "").strip() or (plugin.configuracao("partida", "") or "").strip()
    if origem:                    # sem origem o Google usa a localização do navegador
        params["origin"] = origem
    abrir("https://www.google.com/maps/dir/?" + urllib.parse.urlencode(params))
    transito = " com o trânsito de agora" if MODO_GOOGLE.get(modo) == "driving" else ""
    return Resultado(True, f"Abri a rota até {destino} no Google Maps{transito}.")
