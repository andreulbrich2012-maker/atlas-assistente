# SPDX-License-Identifier: MIT
"""Servidor MCP local do iCloud (stdio, só a biblioteca padrão): agenda e lembretes por CalDAV.

A Apple não tem servidor MCP oficial nem API pública para Fotos e iCloud Drive. Agenda e
Lembretes falam CalDAV (o mesmo protocolo que o Thunderbird usa), com o e-mail do Apple ID e
uma SENHA DE APP (appleid.apple.com → Iniciar sessão e segurança → Senhas de app). A senha
chega pela variável ATLAS_ICLOUD_SENHA (não aparece no ps) e nunca é gravada aqui.

    python servidor.py --usuario voce@icloud.com [--fuso America/Sao_Paulo] [--so-ler true]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ENTRADA = "https://caldav.icloud.com/"
NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav", "cs": "http://calendarserver.org/ns/"}
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


class Erro(Exception):
    pass


# ---------------------------------------------------------------- HTTP (trocável nos testes)

def _pedir(metodo: str, url: str, corpo: str, cabecalhos: dict) -> tuple:
    """(status, texto). Levanta Erro sem rede."""
    pedido = urllib.request.Request(url, data=corpo.encode("utf-8") if corpo else None,
                                    headers=cabecalhos, method=metodo)
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"").decode("utf-8", "replace")
    except OSError as e:
        raise Erro("Sem conexão com o iCloud agora. Veja a internet.") from e


class ICloud:
    def __init__(self, usuario: str, senha: str, fuso: str = "America/Sao_Paulo", pedir=_pedir):
        self.usuario, self.senha, self.pedir = (usuario or "").strip(), (senha or "").strip(), pedir
        try:
            self.fuso = ZoneInfo(fuso or "America/Sao_Paulo")
        except Exception:       # noqa: BLE001
            self.fuso = ZoneInfo("America/Sao_Paulo")
        self._calendarios = None

    def conferir(self):
        if not self.usuario:
            raise Erro("Falta o e-mail do Apple ID. Veja em Configurar.")
        if not self.senha:
            raise Erro("Falta a senha de app do iCloud. Veja em Configurar como criar.")

    def _http(self, metodo, url, corpo="", profundidade=None, extra=None) -> str:
        self.conferir()
        par = base64.b64encode(f"{self.usuario}:{self.senha}".encode()).decode()
        cab = {"Authorization": f"Basic {par}", "User-Agent": "Atlas-iCloud/1",
               "Content-Type": "application/xml; charset=utf-8"}
        if profundidade is not None:
            cab["Depth"] = str(profundidade)
        cab.update(extra or {})
        status, texto = self.pedir(metodo, url, corpo, cab)
        if status in (401, 403):
            raise Erro("O iCloud não aceitou o login. Confira o e-mail do Apple ID e gere uma "
                       "senha de app nova (não é a senha normal).")
        if status >= 400:
            raise Erro(f"O iCloud respondeu erro {status}.")
        return texto

    @staticmethod
    def _xml(texto: str):
        try:
            return ET.fromstring(texto)
        except ET.ParseError as e:
            raise Erro("O iCloud mandou uma resposta estranha.") from e

    def _href(self, url, corpo, caminho) -> str:
        raiz = self._xml(self._http("PROPFIND", url, corpo, 0))
        h = raiz.find(caminho, NS)
        if h is None or not (h.text or "").strip():
            raise Erro("Não achei a sua agenda no iCloud.")
        return urllib.parse.urljoin(url, h.text.strip())

    def calendarios(self) -> list:
        """[{url, nome, tipos}] — tipos tem VEVENT (agenda) e/ou VTODO (lembretes)."""
        if self._calendarios is not None:
            return self._calendarios
        principal = self._href(ENTRADA, (
            '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/></d:prop></d:propfind>'),
            ".//d:current-user-principal/d:href")
        casa = self._href(principal, (
            '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>'
            '<c:calendar-home-set/></d:prop></d:propfind>'), ".//c:calendar-home-set/d:href")
        raiz = self._xml(self._http("PROPFIND", casa, (
            '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>'
            '<d:displayname/><d:resourcetype/><c:supported-calendar-component-set/>'
            '</d:prop></d:propfind>'), 1))
        saida = []
        for r in raiz.findall("d:response", NS):
            if r.find(".//d:resourcetype/c:calendar", NS) is None:
                continue
            tipos = {c.get("name") for c in r.findall(".//c:supported-calendar-component-set/c:comp", NS)}
            nome = (r.findtext(".//d:displayname", "", NS) or "").strip()
            saida.append({"url": urllib.parse.urljoin(casa, r.findtext("d:href", "", NS).strip()),
                          "nome": nome or "Agenda", "tipos": tipos or {"VEVENT"}})
        self._calendarios = saida
        return saida

    def _consulta(self, url: str, filtro: str) -> list:
        corpo = ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                 '<d:prop><c:calendar-data/></d:prop><c:filter><c:comp-filter name="VCALENDAR">'
                 f'{filtro}</c:comp-filter></c:filter></c:calendar-query>')
        raiz = self._xml(self._http("REPORT", url, corpo, 1))
        return [d.text or "" for d in raiz.findall(".//c:calendar-data", NS)]

    # -- leitura
    def eventos(self, inicio: datetime, fim: datetime) -> list:
        f = lambda d: d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")    # noqa: E731
        filtro = (f'<c:comp-filter name="VEVENT"><c:time-range start="{f(inicio)}" '
                  f'end="{f(fim)}"/></c:comp-filter>')
        saida = []
        for cal in self.calendarios():
            if "VEVENT" not in cal["tipos"]:
                continue
            for ics in self._consulta(cal["url"], filtro):
                for ev in componentes(ics, "VEVENT"):
                    quando = self.data(ev.get("DTSTART"))
                    if quando is None:
                        continue
                    for q in ocorrencias(ev, quando, inicio, fim, self.fuso):
                        saida.append({"quando": q, "titulo": ev.get("SUMMARY", ("", {}))[0] or "(sem título)",
                                      "lugar": ev.get("LOCATION", ("", {}))[0],
                                      "dia_todo": ev["DTSTART"][1].get("VALUE") == "DATE"})
        saida.sort(key=lambda e: e["quando"])
        return saida

    def lembretes(self) -> list:
        filtro = ('<c:comp-filter name="VTODO"><c:prop-filter name="COMPLETED">'
                  '<c:is-not-defined/></c:prop-filter></c:comp-filter>')
        saida = []
        for cal in self.calendarios():
            if "VTODO" not in cal["tipos"]:
                continue
            for ics in self._consulta(cal["url"], filtro):
                for t in componentes(ics, "VTODO"):
                    if t.get("STATUS", ("", {}))[0].upper() == "COMPLETED":
                        continue
                    saida.append({"titulo": t.get("SUMMARY", ("", {}))[0] or "(sem título)",
                                  "lista": cal["nome"], "prazo": self.data(t.get("DUE"))})
        saida.sort(key=lambda t: (t["prazo"] is None, t["prazo"] or datetime.max.replace(tzinfo=timezone.utc)))
        return saida

    def data(self, valor):
        if not valor:
            return None
        texto, params = valor
        try:
            if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", texto):
                d = datetime.strptime(texto[:8], "%Y%m%d")
                return d.replace(tzinfo=self.fuso)
            if texto.endswith("Z"):
                return datetime.strptime(texto, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            fuso = self.fuso
            if params.get("TZID"):
                try:
                    fuso = ZoneInfo(params["TZID"])
                except Exception:       # noqa: BLE001
                    pass
            return datetime.strptime(texto[:15], "%Y%m%dT%H%M%S").replace(tzinfo=fuso)
        except ValueError:
            return None

    # -- escrita (cria; nunca apaga)
    def _cal_de(self, tipo: str, nome: str = "") -> dict:
        cals = [c for c in self.calendarios() if tipo in c["tipos"]]
        if not cals:
            raise Erro("Não achei " + ("lista de lembretes" if tipo == "VTODO" else "agenda")
                       + " no iCloud.")
        if nome:
            alvo = nome.strip().lower()
            for c in cals:
                if c["nome"].lower() == alvo:
                    return c
        return cals[0]

    def _criar(self, cal: dict, corpo_comp: str) -> None:
        uid = f"{uuid.uuid4()}@atlas"
        agora = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Atlas//iCloud//PT\r\n"
               + corpo_comp.replace("{UID}", uid).replace("{AGORA}", agora)
               + "END:VCALENDAR\r\n")
        url = cal["url"].rstrip("/") + f"/{uid.split('@')[0]}.ics"
        self._http("PUT", url, ics, extra={"Content-Type": "text/calendar; charset=utf-8",
                                           "If-None-Match": "*"})

    def criar_lembrete(self, texto: str, prazo, lista: str = "") -> str:
        cal = self._cal_de("VTODO", lista)
        due = f"DUE:{prazo.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}\r\n" if prazo else ""
        self._criar(cal, "BEGIN:VTODO\r\nUID:{UID}\r\nDTSTAMP:{AGORA}\r\n"
                    f"SUMMARY:{_escapar(texto)}\r\n{due}STATUS:NEEDS-ACTION\r\nEND:VTODO\r\n")
        return cal["nome"]

    def criar_evento(self, titulo: str, inicio: datetime, minutos: int, lugar: str = "") -> str:
        cal = self._cal_de("VEVENT")
        f = lambda d: d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")    # noqa: E731
        loc = f"LOCATION:{_escapar(lugar)}\r\n" if lugar else ""
        self._criar(cal, "BEGIN:VEVENT\r\nUID:{UID}\r\nDTSTAMP:{AGORA}\r\n"
                    f"DTSTART:{f(inicio)}\r\nDTEND:{f(inicio + timedelta(minutes=minutos))}\r\n"
                    f"SUMMARY:{_escapar(titulo)}\r\n{loc}END:VEVENT\r\n")
        return cal["nome"]


# ---------------------------------------------------------------- iCalendar mínimo

def _escapar(t: str) -> str:
    t = (t or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return re.sub(r"[\r\n]+", "\\\\n", t)[:500]


def _desescapar(t: str) -> str:
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), t)


def componentes(ics: str, tipo: str) -> list:
    """[{PROPRIEDADE: (valor, {params})}] de cada BEGIN:<tipo> ... END:<tipo>."""
    linhas = re.sub(r"\r?\n[ \t]", "", ics or "").splitlines()
    saida, atual, fundo = [], None, 0
    for l in linhas:
        if l == f"BEGIN:{tipo}":
            atual, fundo = {}, 0
            continue
        if atual is None:
            continue
        if l.startswith("BEGIN:"):
            fundo += 1
            continue
        if l.startswith("END:"):
            if l == f"END:{tipo}" and fundo == 0:
                saida.append(atual)
                atual = None
            else:
                fundo -= 1
            continue
        if fundo or ":" not in l:
            continue
        cabeca, valor = l.split(":", 1)
        nome, *params = cabeca.split(";")
        p = dict(x.split("=", 1) for x in params if "=" in x)
        atual.setdefault(nome.upper(), (_desescapar(valor), p))
    return saida


def ocorrencias(ev: dict, quando: datetime, inicio: datetime, fim: datetime, fuso) -> list:
    """Repetição simples (DAILY/WEEKLY/MONTHLY/YEARLY com INTERVAL e COUNT/UNTIL)."""
    regra = ev.get("RRULE", ("", {}))[0]
    if not regra:
        return [quando] if inicio - timedelta(days=1) < quando < fim else []
    r = dict(x.split("=", 1) for x in regra.split(";") if "=" in x)
    passo = max(1, int(r.get("INTERVAL", "1") or 1))
    limite = min(int(r["COUNT"]), 40000) if r.get("COUNT", "").isdigit() else 40000
    ate = fim
    if r.get("UNTIL"):
        try:
            ate = min(fim, datetime.strptime(r["UNTIL"][:8], "%Y%m%d").replace(tzinfo=fuso) + timedelta(days=1))
        except ValueError:
            pass
    saida, q, n = [], quando, 0
    while q < ate and n < limite and len(saida) < 50:
        if q >= inicio - timedelta(hours=1):
            saida.append(q)
        n += 1
        freq = r.get("FREQ", "")
        if freq == "DAILY":
            q = quando + timedelta(days=passo * n)
        elif freq == "WEEKLY":
            q = quando + timedelta(weeks=passo * n)
        elif freq == "MONTHLY":
            mes = quando.month - 1 + passo * n
            try:
                q = quando.replace(year=quando.year + mes // 12, month=mes % 12 + 1)
            except ValueError:
                continue
        elif freq == "YEARLY":
            try:
                q = quando.replace(year=quando.year + passo * n)
            except ValueError:
                continue
        else:
            break
    return saida


# ---------------------------------------------------------------- ferramentas MCP

def _quando(texto: str, fuso):
    """ISO ("2026-12-07T15:00" ou "2026-12-07") → datetime no fuso; vazio → None."""
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        d = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError as e:
        raise Erro("Não entendi a data; use 2026-12-07T15:00.") from e
    if len(texto) <= 10:
        d = d.replace(hour=9)
    return d if d.tzinfo else d.replace(tzinfo=fuso)


def _falar_data(d: datetime, fuso, hoje: date, dia_todo=False) -> str:
    d = d.astimezone(fuso)
    dias = (d.date() - hoje).days
    dia = ("hoje" if dias == 0 else "amanhã" if dias == 1 else
           f"{DIAS[d.weekday()]} {d.day:02d}/{d.month:02d}")
    return dia if dia_todo else f"{dia} às {d.hour}h" + (f"{d.minute:02d}" if d.minute else "")


FERRAMENTAS = [
    {"name": "ver_agenda",
     "description": "Compromissos da agenda do iCloud (Apple) nos próximos dias.",
     "inputSchema": {"type": "object", "properties": {
         "dias": {"type": "integer", "description": "quantos dias olhar (padrão 1 = hoje e amanhã)"}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "ver_lembretes",
     "description": "Lembretes que ainda não foram feitos no app Lembretes da Apple (iCloud).",
     "inputSchema": {"type": "object", "properties": {}},
     "annotations": {"readOnlyHint": True}},
    {"name": "criar_lembrete",
     "description": "Cria um lembrete no app Lembretes da Apple (aparece no iPhone).",
     "inputSchema": {"type": "object", "properties": {
         "texto": {"type": "string"},
         "prazo": {"type": "string", "description": "data/hora ISO, ex.: 2026-12-07T15:00 (opcional)"},
         "lista": {"type": "string", "description": "nome da lista (opcional)"}},
         "required": ["texto"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False}},
    {"name": "marcar_na_agenda",
     "description": "Marca um compromisso na agenda do iCloud (aparece no iPhone).",
     "inputSchema": {"type": "object", "properties": {
         "titulo": {"type": "string"},
         "inicio": {"type": "string", "description": "data e hora ISO, ex.: 2026-12-07T15:00"},
         "duracao_min": {"type": "integer", "description": "padrão 60"},
         "lugar": {"type": "string"}},
         "required": ["titulo", "inicio"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": False}},
]


class Servidor:
    def __init__(self, icloud: ICloud, so_ler=False, agora=None):
        self.icloud, self.so_ler = icloud, so_ler
        self.agora = agora or (lambda: datetime.now(icloud.fuso))

    def ferramentas(self) -> list:
        return [f for f in FERRAMENTAS if not self.so_ler or f["annotations"]["readOnlyHint"]]

    def chamar(self, nome: str, a: dict) -> str:
        if nome not in {f["name"] for f in self.ferramentas()}:
            raise Erro(f"Não conheço {nome} (ou o modo só ler está ligado).")
        fuso, agora = self.icloud.fuso, self.agora()
        if nome == "ver_agenda":
            dias = max(0, min(int(a.get("dias") or 1), 30))
            inicio = agora.replace(hour=0, minute=0, second=0, microsecond=0)
            evs = self.icloud.eventos(inicio, inicio + timedelta(days=dias + 1))
            evs = [e for e in evs if e["dia_todo"] or e["quando"] >= agora - timedelta(hours=1)]
            if not evs:
                return "Nada na agenda do iCloud " + ("hoje." if dias == 0 else "nesses dias.")
            return "\n".join(f"- {_falar_data(e['quando'], fuso, agora.date(), e['dia_todo'])}: "
                             f"{e['titulo']}" + (f" ({e['lugar']})" if e["lugar"] else "")
                             for e in evs[:15])
        if nome == "ver_lembretes":
            ts = self.icloud.lembretes()
            if not ts:
                return "Nenhum lembrete pendente no iCloud."
            return f"{len(ts)} lembrete(s):\n" + "\n".join(
                f"- {t['titulo']}" + (f" (até {_falar_data(t['prazo'], fuso, agora.date())})"
                                      if t["prazo"] else "") for t in ts[:15])
        if nome == "criar_lembrete":
            texto = str(a.get("texto") or "").strip()
            if not texto:
                raise Erro("Diga o que lembrar.")
            prazo = _quando(str(a.get("prazo") or ""), fuso)
            lista = self.icloud.criar_lembrete(texto, prazo, str(a.get("lista") or ""))
            return f"Criei o lembrete \"{texto}\" na lista {lista} do iCloud."
        if nome == "marcar_na_agenda":
            titulo = str(a.get("titulo") or "").strip()
            inicio = _quando(str(a.get("inicio") or ""), fuso)
            if not titulo or inicio is None:
                raise Erro("Preciso do título e da data e hora.")
            minutos = max(5, min(int(a.get("duracao_min") or 60), 24 * 60))
            cal = self.icloud.criar_evento(titulo, inicio, minutos, str(a.get("lugar") or ""))
            return f"Marquei \"{titulo}\" {_falar_data(inicio, fuso, agora.date())} na agenda {cal} do iCloud."
        raise Erro(f"Não conheço {nome}.")


def tratar(srv: Servidor, msg: dict):
    metodo, ident = msg.get("method"), msg.get("id")
    if ident is None:
        return None
    if metodo == "initialize":
        res = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion", "2025-06-18"),
               "capabilities": {"tools": {}}, "serverInfo": {"name": "atlas-icloud", "version": "1"}}
    elif metodo == "ping":
        res = {}
    elif metodo == "tools/list":
        try:
            srv.icloud.conferir()
        except Erro as e:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32000, "message": str(e)}}
        res = {"tools": srv.ferramentas()}
    elif metodo == "tools/call":
        p = msg.get("params") or {}
        try:
            texto, erro = srv.chamar(str(p.get("name")), p.get("arguments") or {}), False
        except Erro as e:
            texto, erro = str(e), True
        except (ValueError, TypeError) as e:
            texto, erro = f"Não consegui: {e}", True
        res = {"content": [{"type": "text", "text": texto}], "isError": erro}
    else:
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "método desconhecido"}}
    return {"jsonrpc": "2.0", "id": ident, "result": res}


def main(lista=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--usuario", default="")
    ap.add_argument("--fuso", default="America/Sao_Paulo")
    ap.add_argument("--so-ler", dest="so_ler", default="")
    a = ap.parse_args(lista)
    senha = os.environ.pop("ATLAS_ICLOUD_SENHA", "")
    srv = Servidor(ICloud(a.usuario, senha, a.fuso),
                   str(a.so_ler).lower() in ("1", "true", "sim", "on"))
    for linha in sys.stdin:
        try:
            msg = json.loads(linha)
        except ValueError:
            continue
        r = tratar(srv, msg if isinstance(msg, dict) else {})
        if r is not None:
            sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
