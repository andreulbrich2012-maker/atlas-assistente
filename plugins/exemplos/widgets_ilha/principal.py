# SPDX-License-Identifier: MIT
"""Plugin Widgets da ilha: quando o Atlas está quieto, a ilha mostra uma linha discreta com
relógio, data e temperatura, e embaixo a contagem regressiva ("faltam 12 dias: férias").

Usa a ilha.widget() do núcleo (hud/ilha/janela.py): a linha só aparece quando não tem nada
mais importante (conversa, alarme, ação recente, música tocando) e não faz a ilha crescer.
Uma thread acorda uma vez por minuto (parada num Event, sem gastar CPU); a temperatura vem do
Open-Meteo a cada 30 min, e sem internet ela só some da linha.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

AGENTE = "Mozilla/5.0 (compatible; Atlas-assistente/1.0)"
URL_GEO = "https://geocoding-api.open-meteo.com/v1/search"
URL_PREVISAO = "https://api.open-meteo.com/v1/forecast"
CLIMA_S = 30 * 60
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
ICONES = [((0,), "☀️"), ((1, 2), "⛅"), ((3, 45, 48), "☁️"), ((71, 73, 75, 77, 85, 86), "❄️"),
          ((95, 96, 99), "⛈️")]
WIDGETS = ("relogio", "data", "clima", "contagem")

_parar = threading.Event()
_acordar = threading.Event()
_thread: threading.Thread | None = None
_clima = {"quando": 0.0, "texto": "", "cidade": ""}


class SemInternet(Exception):
    pass


def baixar(url: str, tempo: float = 8.0):
    """GET que devolve JSON (os testes trocam esta função)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENTE}),
                                    timeout=tempo) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def agora() -> datetime:
    return datetime.now()


def mostrar_na_ilha(principal: str, secundario: str = ""):
    """Os testes trocam esta função."""
    try:
        from hud.ilha.janela import ilha_atual
        ilha = ilha_atual()
    except Exception:
        return
    if ilha is not None and hasattr(ilha, "widget"):
        ilha.widget(principal, secundario)


def _ligado(qual: str) -> bool:
    extra = plugin.config.ler("widgets", {}) or {}
    if qual in extra:                                  # pedido por voz vale até mudar de novo
        return bool(extra[qual])
    return bool(plugin.configuracao(qual, qual != "data"))


def _icone(codigo: int) -> str:
    if codigo in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "🌧️"
    return next((i for codigos, i in ICONES if codigo in codigos), "")


def temperatura() -> str:
    """'24° ☀️' (cache de 30 min) ou '' sem internet/cidade."""
    cidade = (plugin.configuracao("cidade", "") or plugin.usuario.get("cidade") or "").strip()
    if not cidade:
        return ""
    if _clima["cidade"] == cidade and time.time() - _clima["quando"] < CLIMA_S:
        return _clima["texto"]
    try:
        nome = cidade.split(",")[0].strip()
        geo = baixar(f"{URL_GEO}?{urllib.parse.urlencode({'name': nome, 'count': 1, 'language': 'pt'})}")
        lugar = (geo.get("results") or [None])[0]
        if not lugar:
            texto = ""
        else:
            q = urllib.parse.urlencode({"latitude": lugar["latitude"], "longitude": lugar["longitude"],
                                        "current": "temperature_2m,weather_code", "timezone": "auto"})
            atual = baixar(f"{URL_PREVISAO}?{q}")["current"]
            texto = f"{round(atual['temperature_2m'])}° {_icone(int(atual.get('weather_code', -1)))}".strip()
    except (SemInternet, KeyError, TypeError, ValueError):
        texto = ""
    _clima.update(quando=time.time(), texto=texto, cidade=cidade)
    return texto


def contagem_texto(hoje: date) -> str:
    c = plugin.config.ler("contagem")
    if not c:
        return ""
    try:
        alvo = date.fromisoformat(c["data"])
    except (KeyError, ValueError, TypeError):
        return ""
    falta = (alvo - hoje).days
    if falta < 0:
        return ""
    if falta == 0:
        return f"é hoje: {c['nome']}! 🎉"
    if falta == 1:
        return f"amanhã: {c['nome']}"
    return f"faltam {falta} dias: {c['nome']}"


def linha() -> tuple[str, str]:
    agora_ = agora()
    partes = []
    if _ligado("relogio"):
        partes.append(agora_.strftime("%H:%M"))
    if _ligado("data"):
        partes.append(f"{DIAS[agora_.weekday()]}, {agora_.day} {MESES[agora_.month - 1]}")
    if _ligado("clima"):
        t = temperatura()
        if t:
            partes.append(t)
    sub = contagem_texto(agora_.date()) if _ligado("contagem") else ""
    if not partes and sub:
        return sub, ""
    return "  ·  ".join(partes), sub


def atualizar():
    mostrar_na_ilha(*linha())


def _laco():
    while not _parar.is_set():
        try:
            atualizar()
        except Exception:
            pass                                     # um erro aqui não para o relógio
        espera = 60 - agora().second + 0.2           # vira junto com o minuto
        _acordar.wait(espera)
        _acordar.clear()


@plugin.ao_ligar
def _ligar():
    global _thread
    _parar.clear()
    _thread = threading.Thread(target=_laco, daemon=True, name="widgets-ilha")
    _thread.start()


@plugin.ao_desligar
def _desligar():
    _parar.set()
    _acordar.set()
    mostrar_na_ilha("", "")


@plugin.ao_mudar_configuracoes
def _mudou(_novas: dict):
    _clima["quando"] = 0.0
    _acordar.set()


# ------------------------------------------------------------------ ferramentas

@plugin.ferramenta(
    descricao=("Liga ou desliga um widget da ilha (a linha que aparece quando o Atlas está quieto): "
               "relogio, data, clima (temperatura) ou contagem (regressiva)."),
    parametros={"widget": {"type": "string", "enum": list(WIDGETS)}, "ligar": {"type": "boolean"}},
    obrigatorios=["widget", "ligar"], nivel="livre")
def mostrar_widget(widget: str, ligar: bool) -> Resultado:
    if widget not in WIDGETS:
        return Resultado(False, "Esse widget eu não tenho.")
    extra = dict(plugin.config.ler("widgets", {}) or {})
    extra[widget] = bool(ligar)
    plugin.config.salvar(widgets=extra)
    _acordar.set()
    nomes = {"relogio": "o relógio", "data": "a data", "clima": "a temperatura",
             "contagem": "a contagem regressiva"}
    return Resultado(True, f"Coloquei {nomes[widget]} na ilha." if ligar
                     else f"Tirei {nomes[widget]} da ilha.")


@plugin.ferramenta(
    descricao=("Cria uma contagem regressiva na ilha para uma data (férias, aniversário, prova, "
               "viagem) e diz quantos dias faltam. Data no formato AAAA-MM-DD (calcule o ano: a "
               "próxima vez que essa data acontece)."),
    parametros={"nome": {"type": "string", "description": "Ex.: férias, aniversário da Ana"},
                "data": {"type": "string", "description": "AAAA-MM-DD"}},
    obrigatorios=["nome", "data"], nivel="livre")
def criar_contagem(nome: str, data: str) -> Resultado:
    try:
        alvo = date.fromisoformat(str(data).strip())
    except ValueError:
        return Resultado(False, "Não entendi a data. Fala o dia e o mês?")
    hoje = agora().date()
    if alvo < hoje:
        return Resultado(False, "Essa data já passou.")
    nome = (nome or "").strip()[:30] or "o grande dia"
    plugin.config.salvar(contagem={"nome": nome, "data": alvo.isoformat()})
    extra = dict(plugin.config.ler("widgets", {}) or {})
    extra["contagem"] = True
    plugin.config.salvar(widgets=extra)
    _acordar.set()
    falta = (alvo - hoje).days
    if falta == 0:
        return Resultado(True, f"É hoje: {nome}!")
    return Resultado(True, f"Faltam {falta} {'dia' if falta == 1 else 'dias'} para {nome}. "
                           "Deixei a contagem na ilha.")


@plugin.ferramenta(
    descricao="Diz quantos dias faltam na contagem regressiva que está na ilha.",
    nivel="livre")
def quanto_falta_contagem() -> Resultado:
    texto = contagem_texto(agora().date())
    if not texto:
        return Resultado(False, "Não tem contagem regressiva agora. Quer criar uma?")
    return Resultado(True, texto[0].upper() + texto[1:] + ".")


@plugin.ferramenta(
    descricao="Tira a contagem regressiva da ilha.",
    nivel="avisa")
def parar_contagem() -> Resultado:
    if not plugin.config.ler("contagem"):
        return Resultado(False, "Não tinha contagem regressiva.")
    plugin.config.salvar(contagem=None)
    _acordar.set()
    return Resultado(True, "Tirei a contagem regressiva.")
