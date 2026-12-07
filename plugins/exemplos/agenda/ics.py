# SPDX-License-Identifier: GPL-3.0-or-later
"""Leitor de agenda .ics (iCalendar), só leitura, sem biblioteca de fora.

Google Agenda, Outlook e Apple (iCloud) exportam um endereço .ics:
  Google   Configurações da agenda → "Endereço secreto no formato iCal"
  Outlook  Configurações → Calendário → Calendários compartilhados → Publicar → link ICS
  Apple    iCloud.com → Calendário → compartilhar → "Calendário público" (webcal://)

ler(texto) devolve uma lista de dicts:
  uid, titulo, inicio (datetime com fuso), duracao (s), lugar, repetir ("0,2" ou "")
Repetição: FREQ=DAILY vira todo dia, FREQ=WEEKLY vira os dias (BYDAY ou o dia do início).
Outras repetições (mensal, anual, a cada 2 semanas) entram só na próxima vez que acontecem.
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")
LIMITE_BYTES = 5_000_000
_DIAS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
# Outlook manda o fuso com nome do Windows
_WINDOWS = {"E. South America Standard Time": "America/Sao_Paulo",
            "SA Eastern Standard Time": "America/Fortaleza",
            "Central Brazilian Standard Time": "America/Cuiaba",
            "SA Western Standard Time": "America/Manaus",
            "UTC": "UTC", "GMT Standard Time": "Europe/London",
            "Eastern Standard Time": "America/New_York",
            "Pacific Standard Time": "America/Los_Angeles"}


def baixar(endereco: str, tempo: float = 20.0) -> str:
    """Lê o .ics de uma URL (http, https ou webcal) ou de um arquivo do PC."""
    endereco = (endereco or "").strip()
    if endereco.startswith("webcal://"):
        endereco = "https://" + endereco[len("webcal://"):]
    if endereco.startswith(("http://", "https://")):
        pedido = urllib.request.Request(endereco, headers={"User-Agent": "Atlas-agenda/1.0"})
        with urllib.request.urlopen(pedido, timeout=tempo) as r:       # noqa: S310 (só http/s)
            dados = r.read(LIMITE_BYTES + 1)
    else:
        caminho = Path(endereco.removeprefix("file://")).expanduser()
        dados = caminho.read_bytes()[:LIMITE_BYTES + 1]
    if len(dados) > LIMITE_BYTES:
        raise ValueError("a agenda .ics é grande demais")
    return dados.decode("utf-8", errors="replace")


def _linhas(texto: str) -> list[str]:
    """Junta as linhas dobradas (as que começam com espaço continuam a anterior)."""
    saida: list[str] = []
    for linha in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if linha[:1] in (" ", "\t") and saida:
            saida[-1] += linha[1:]
        elif linha:
            saida.append(linha)
    return saida


def _texto(v: str) -> str:
    return (v.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",")
            .replace("\\;", ";").replace("\\\\", "\\").strip())


def _fuso(params: dict):
    tzid = params.get("TZID", "").strip('"')
    if not tzid:
        return None
    try:
        return ZoneInfo(_WINDOWS.get(tzid, tzid))
    except Exception:
        return FUSO


def _data(valor: str, params: dict) -> tuple[dt.datetime, bool]:
    """Devolve (datetime local, dia_inteiro)."""
    valor = valor.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", valor):
        d = dt.datetime.strptime(valor[:8], "%Y%m%d")
        return d.replace(tzinfo=FUSO), True
    utc = valor.endswith("Z")
    d = dt.datetime.strptime(valor.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
    if utc:
        d = d.replace(tzinfo=dt.timezone.utc)
    else:
        d = d.replace(tzinfo=_fuso(params) or FUSO)
    return d.astimezone(FUSO), False


def _duracao(valor: str) -> float:
    """'PT1H30M', 'P1D' -> segundos."""
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?",
                     valor.strip())
    if not m:
        return 0.0
    _, sem, dias, h, mi, s = (int(x) if x and x not in "+-" else 0 for x in m.groups())
    return float(sem * 7 * 86400 + dias * 86400 + h * 3600 + mi * 60 + s)


def _repetir(rrule: str, inicio: dt.datetime, agora: dt.datetime) -> tuple[str, bool]:
    """Devolve (repetir, ainda_vale). repetir '' = não sabemos repetir (usa a próxima vez)."""
    partes = dict(p.split("=", 1) for p in rrule.split(";") if "=" in p)
    ate = partes.get("UNTIL")
    if ate:
        try:
            if _data(ate, {})[0] < agora:
                return "", False
        except ValueError:
            pass
    if partes.get("INTERVAL", "1") != "1" or "COUNT" in partes:
        return "", True
    freq = partes.get("FREQ", "")
    if freq == "DAILY":
        return "0,1,2,3,4,5,6", True
    if freq == "WEEKLY":
        dias = sorted({_DIAS[d[-2:]] for d in partes.get("BYDAY", "").split(",") if d[-2:] in _DIAS}
                      or {inicio.weekday()})
        return ",".join(map(str, dias)), True
    return "", True


def ler(texto: str, agora: dt.datetime | None = None, dias_a_frente: int = 60) -> list[dict]:
    """Compromissos do .ics que ainda vão acontecer (os repetidos, pela próxima vez)."""
    agora = agora or dt.datetime.now(FUSO)
    limite = agora + dt.timedelta(days=dias_a_frente)
    eventos, atual = [], None
    for linha in _linhas(texto):
        chave_params, _, valor = linha.partition(":")
        nome, *ps = chave_params.split(";")
        nome = nome.upper()
        params = {}
        for p in ps:
            k, _, v = p.partition("=")
            params[k.upper()] = v
        if nome == "BEGIN" and valor.upper() == "VEVENT":
            atual = {}
        elif nome == "END" and valor.upper() == "VEVENT":
            if atual is not None:
                eventos.append(atual)
            atual = None
        elif atual is not None and nome in ("UID", "SUMMARY", "LOCATION", "DTSTART", "DTEND",
                                            "DURATION", "RRULE", "STATUS", "RECURRENCE-ID"):
            atual.setdefault(nome, (valor, params))

    saida = []
    for e in eventos:
        if "DTSTART" not in e or "RECURRENCE-ID" in e:      # exceção de série: fica a série
            continue
        if e.get("STATUS", ("",))[0].upper() == "CANCELLED":
            continue
        try:
            inicio, dia_inteiro = _data(*e["DTSTART"])
        except ValueError:
            continue
        duracao = 0.0
        if "DTEND" in e:
            try:
                duracao = (_data(*e["DTEND"])[0] - inicio).total_seconds()
            except ValueError:
                pass
        elif "DURATION" in e:
            duracao = _duracao(e["DURATION"][0])
        if dia_inteiro:
            inicio = inicio.replace(hour=9)          # dia inteiro: avisa às nove, como a agenda
        repetir = ""
        if "RRULE" in e:
            repetir, vale = _repetir(e["RRULE"][0], inicio, agora)
            if not vale:
                continue
            if repetir:
                dias = {int(x) for x in repetir.split(",")}
                if inicio <= agora:
                    inicio = _proxima(inicio, dias, agora)
        if inicio <= agora or inicio > limite:
            continue
        uid = _texto(e.get("UID", ("",))[0]) or f"{e['DTSTART'][0]}-{_texto(e.get('SUMMARY', ('',))[0])}"
        saida.append({"uid": uid[:300], "titulo": _texto(e.get("SUMMARY", ("",))[0])[:200] or "Compromisso",
                      "inicio": inicio, "duracao": max(0.0, duracao),
                      "lugar": _texto(e.get("LOCATION", ("",))[0])[:200], "repetir": repetir})
    saida.sort(key=lambda x: x["inicio"])
    return saida


def _proxima(inicio: dt.datetime, dias: set, depois: dt.datetime) -> dt.datetime:
    for i in range(0, 8):
        dia = (depois + dt.timedelta(days=i)).date()
        cand = inicio.replace(year=dia.year, month=dia.month, day=dia.day)
        if cand > depois and cand.weekday() in dias:
            return cand
    return inicio
