"""Plugin Airtable (plugins/exemplos/airtable), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de mcp.airtable.com."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from executor.contrato import Nivel                                       # noqa: E402
from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "airtable")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("airtable")


def test_com_token(amb):
    assert amb.ligar("airtable", tokens={"airtable": "tok-ok"}).ok, amb.car.plugins["airtable"].erro
    assert "airtable_search_items" in amb.ferramentas("airtable")
    assert amb.registro.ferramentas["airtable_delete_item"].nivel == Nivel.CONFIRMA


def test_token_errado(amb):
    r = amb.ligar("airtable", tokens={"airtable": "velho"})
    assert not r.ok and "não aceitou o token" in amb.car.plugins["airtable"].erro
