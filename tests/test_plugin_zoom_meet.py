"""Plugin Zoom e Meet (plugins/exemplos/zoom_meet): abrir reunião pelo link/código/agenda e o
servidor MCP do Zoom opcional (servidor falso em 127.0.0.1, sem rede)."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer ninguem"}, dcr=False).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "zoom_meet")
    yield a
    a.fechar()
    s.fechar()


def modulo():
    return next(m for n, m in sys.modules.items() if n.endswith("zoom_meet.principal"))


def test_manifesto():
    conferir_manifesto("zoom_meet")


def test_sem_zoom_so_as_ferramentas_de_reuniao(amb, monkeypatch):
    assert amb.ligar("zoom_meet").ok, amb.car.plugins["zoom_meet"].erro
    assert amb.ferramentas("zoom_meet") == ["entrar_na_reuniao", "nova_reuniao_meet"]
    m = modulo()
    abertos = []
    monkeypatch.setattr(m, "abrir", abertos.append)
    assert m.link_de("entra na abc-defg-hij") == "https://meet.google.com/abc-defg-hij"
    assert m.link_de("852 1234 5678") == "https://zoom.us/j/85212345678"
    assert m.link_de("https://us02web.zoom.us/j/123?pwd=x") == "https://us02web.zoom.us/j/123?pwd=x"
    assert m.link_de("https://site-malicioso.com/zoom.us") == ""
    r = amb.registro.executar("entrar_na_reuniao", {"endereco": "abc-defg-hij"})
    assert r.ok and abertos == ["https://meet.google.com/abc-defg-hij"]
    r = amb.registro.executar("entrar_na_reuniao", {"endereco": "http://evil.example"})
    assert "Não reconheci" in r.mensagem and len(abertos) == 1
    amb.registro.executar("nova_reuniao_meet", {})
    assert abertos[-1] == "https://meet.google.com/new"


def test_acha_a_reuniao_na_agenda(amb, monkeypatch):
    assert amb.ligar("zoom_meet").ok
    m = modulo()
    abertos = []
    monkeypatch.setattr(m, "abrir", abertos.append)
    from tempo import banco
    agora = time.time()
    monkeypatch.setattr(banco, "pendentes", lambda desde=None, ate=None: [
        {"tipo": "alarme", "texto": "acordar", "quando": agora},
        {"tipo": "compromisso", "texto": "Aula https://meet.google.com/xyz-abcd-efg", "quando": agora + 60}])
    r = amb.registro.executar("entrar_na_reuniao", {})
    assert r.ok and abertos == ["https://meet.google.com/xyz-abcd-efg"]
    monkeypatch.setattr(banco, "pendentes", lambda desde=None, ate=None: [])
    assert "Não achei reunião" in amb.registro.executar("entrar_na_reuniao", {}).mensagem


def test_zoom_conectado(amb):
    r = amb.ligar("zoom_meet", config={"zoom": True})
    assert r.ok, amb.car.plugins["zoom_meet"].erro            # sem app: não quebra o resto
    assert "zoom_ver_conexoes" in amb.ferramentas("zoom_meet")
    assert "Falta criar o app de Zoom" in amb.registro.executar("zoom_ver_conexoes", {}).mensagem
    assert amb.ligar("zoom_meet", config={"zoom_cliente": "zc"}, tokens={"zoom_app": "zs"}).ok
    assert amb.registro.executar("zoom_entrar_na_conta", {}).ok
    assert amb.ligar("zoom_meet").ok
    nomes = amb.ferramentas("zoom_meet")
    assert "zoom_search_items" in nomes and "zoom_delete_item" not in nomes    # só leitura
    assert "entrar_na_reuniao" in nomes
