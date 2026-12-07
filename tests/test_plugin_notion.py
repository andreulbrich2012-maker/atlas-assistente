"""Plugin Notion (plugins/exemplos/notion), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de mcp.notion.com."""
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
    a = Ambiente(tmp_path, monkeypatch, s, "notion")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("notion")


def test_com_token(amb):
    r = amb.ligar("notion", tokens={"notion": "tok-ok"})
    assert r.ok, amb.car.plugins["notion"].erro
    assert amb.ferramentas("notion") == ["notion_create_item", "notion_delete_item", "notion_search_items"]
    f = amb.registro.ferramentas
    assert f["notion_delete_item"].nivel == Nivel.CONFIRMA
    assert f["notion_search_items"].nivel == Nivel.LIVRE
    r = amb.registro.executar("notion_search_items", {"q": "prova"})
    assert r.ok and r.mensagem == '/mcp:search_items:{"q": "prova"}'


def test_entra_pelo_navegador_e_so_ler(amb):
    amb.servidor.tokens = {"Bearer ninguem"}
    assert amb.ligar("notion").ok, amb.car.plugins["notion"].erro
    assert amb.ferramentas("notion") == ["notion_entrar_na_conta", "notion_ver_conexoes"]
    r = amb.registro.executar("notion_entrar_na_conta", {})
    assert r.ok and "entrei na sua conta de Notion" in r.mensagem, r.mensagem
    assert amb.ligar("notion", config={"so_ler": True}).ok
    assert amb.ferramentas("notion") == ["notion_entrar_na_conta", "notion_search_items"]
