"""Plugin Apple iCloud (plugins/exemplos/apple_icloud): servidor MCP local que fala CalDAV com
o iCloud. Sem rede: as respostas do iCloud são gravadas aqui (formato real do CalDAV)."""
import importlib.util
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

from mcp_falso import EXEMPLOS, conferir_manifesto           # noqa: E402

spec = importlib.util.spec_from_file_location("icloud_srv", EXEMPLOS / "apple_icloud" / "servidor.py")
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)

SP = ZoneInfo("America/Sao_Paulo")
AGORA = datetime(2026, 12, 7, 10, 0, tzinfo=SP)              # segunda, 07/12/2026, 10h
CASA = "https://p05-caldav.icloud.com:443/123/calendars/"

PRINCIPAL = """<?xml version="1.0"?><multistatus xmlns="DAV:"><response><href>/</href><propstat><prop>
<current-user-principal><href>/123/principal/</href></current-user-principal></prop></propstat></response></multistatus>"""
HOME_SET = f"""<?xml version="1.0"?><multistatus xmlns="DAV:"><response><href>/123/principal/</href><propstat><prop>
<calendar-home-set xmlns="urn:ietf:params:xml:ns:caldav"><href xmlns="DAV:">{CASA}</href></calendar-home-set>
</prop></propstat></response></multistatus>"""
CALENDARIOS = """<?xml version="1.0"?><multistatus xmlns="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">
<response><href>/123/calendars/</href><propstat><prop><resourcetype><collection/></resourcetype></prop></propstat></response>
<response><href>/123/calendars/home/</href><propstat><prop><displayname>Casa</displayname>
<resourcetype><collection/><C:calendar/></resourcetype>
<C:supported-calendar-component-set><C:comp name="VEVENT"/></C:supported-calendar-component-set></prop></propstat></response>
<response><href>/123/calendars/tasks/</href><propstat><prop><displayname>Lembretes</displayname>
<resourcetype><collection/><C:calendar/></resourcetype>
<C:supported-calendar-component-set><C:comp name="VTODO"/></C:supported-calendar-component-set></prop></propstat></response>
</multistatus>"""


def multistatus(*ics):
    partes = "".join(f"<response><href>/x{i}.ics</href><propstat><prop><C:calendar-data>{t}"
                     f"</C:calendar-data></prop></propstat></response>" for i, t in enumerate(ics))
    return f'<multistatus xmlns="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">{partes}</multistatus>'


EVENTOS = multistatus(
    "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nDTSTART;TZID=America/Sao_Paulo:20261208T150000\n"
    "SUMMARY:Dentista\nLOCATION:Rua A\\, 10\nEND:VEVENT\nEND:VCALENDAR",
    "BEGIN:VCALENDAR\nBEGIN:VTIMEZONE\nTZID:X\nBEGIN:STANDARD\nDTSTART:19700101T000000\nEND:STANDARD\n"
    "END:VTIMEZONE\nBEGIN:VEVENT\nUID:2\nDTSTART:20250106T213000Z\nRRULE:FREQ=WEEKLY\n"
    "SUMMARY:Inglês\nBEGIN:VALARM\nTRIGGER:-PT10M\nSUMMARY:alarme\nEND:VALARM\nEND:VEVENT\nEND:VCALENDAR")
TAREFAS = multistatus(
    "BEGIN:VCALENDAR\nBEGIN:VTODO\nUID:3\nSUMMARY:Comprar pão\nDUE:20261207T200000Z\nEND:VTODO\nEND:VCALENDAR",
    "BEGIN:VCALENDAR\nBEGIN:VTODO\nUID:4\nSUMMARY:Feito já\nSTATUS:COMPLETED\nEND:VTODO\nEND:VCALENDAR",
    "BEGIN:VCALENDAR\nBEGIN:VTODO\nUID:5\nSUMMARY:Ler livro\nEND:VTODO\nEND:VCALENDAR")


class ICloudFalso:
    def __init__(self, status=207):
        self.pedidos, self.status = [], status

    def __call__(self, metodo, url, corpo, cab):
        self.pedidos.append((metodo, url, corpo, cab))
        if self.status != 207:
            return self.status, ""
        if metodo == "PROPFIND" and url == "https://caldav.icloud.com/":
            return 207, PRINCIPAL
        if metodo == "PROPFIND" and url.endswith("/principal/"):
            return 207, HOME_SET
        if metodo == "PROPFIND" and url == CASA:
            return 207, CALENDARIOS
        if metodo == "REPORT" and url.endswith("/home/"):
            return 207, EVENTOS
        if metodo == "REPORT" and url.endswith("/tasks/"):
            return 207, TAREFAS
        if metodo == "PUT":
            return 201, ""
        raise AssertionError((metodo, url))


def servidor(pedir, so_ler=False):
    return srv.Servidor(srv.ICloud("eu@icloud.com", "abcd-efgh-ijkl-mnop", pedir=pedir),
                        so_ler, agora=lambda: AGORA)


def test_manifesto():
    conferir_manifesto("apple_icloud")


def test_agenda_com_repeticao():
    falso = ICloudFalso()
    r = servidor(falso).chamar("ver_agenda", {"dias": 1})
    assert r.splitlines() == ["- hoje às 18h30: Inglês", "- amanhã às 15h: Dentista (Rua A, 10)"], r
    assert falso.pedidos[0][3]["Authorization"].startswith("Basic ")


def test_lembretes_pendentes():
    r = servidor(ICloudFalso()).chamar("ver_lembretes", {})
    assert r == "2 lembrete(s):\n- Comprar pão (até hoje às 17h)\n- Ler livro", r


def test_criar_lembrete_e_evento():
    falso = ICloudFalso()
    s = servidor(falso)
    r = s.chamar("criar_lembrete", {"texto": "Levar, a régua", "prazo": "2026-12-08T07:00"})
    assert r == "Criei o lembrete \"Levar, a régua\" na lista Lembretes do iCloud."
    metodo, url, corpo, cab = falso.pedidos[-1]
    assert metodo == "PUT" and url.startswith(CASA + "tasks/") and url.endswith(".ics")
    assert cab["If-None-Match"] == "*"                          # nunca sobrescreve
    assert "SUMMARY:Levar\\, a régua" in corpo and "DUE:20261208T100000Z" in corpo
    r = s.chamar("marcar_na_agenda", {"titulo": "Futebol", "inicio": "2026-12-11T16:00",
                                      "duracao_min": 90, "lugar": "Quadra"})
    assert r == "Marquei \"Futebol\" sexta 11/12 às 16h na agenda Casa do iCloud."
    corpo = falso.pedidos[-1][2]
    assert "DTSTART:20261211T190000Z" in corpo and "DTEND:20261211T203000Z" in corpo


def test_erros_e_so_ler():
    with pytest.raises(srv.Erro, match="senha de app"):
        servidor(ICloudFalso(status=401)).chamar("ver_lembretes", {})
    s = servidor(ICloudFalso(), so_ler=True)
    assert [f["name"] for f in s.ferramentas()] == ["ver_agenda", "ver_lembretes"]
    with pytest.raises(srv.Erro, match="só ler"):
        s.chamar("criar_lembrete", {"texto": "x"})
    sem = srv.Servidor(srv.ICloud("", ""))
    assert "Apple ID" in srv.tratar(sem, {"id": 1, "method": "tools/list"})["error"]["message"]

    def sem_rede(*a):
        raise srv.Erro("Sem conexão com o iCloud agora. Veja a internet.")
    r = srv.tratar(servidor(sem_rede), {"id": 2, "method": "tools/call",
                                       "params": {"name": "ver_agenda", "arguments": {}}})
    assert r["result"]["isError"] and "Sem conexão" in r["result"]["content"][0]["text"]
