"""Plugin Jira e Linear (plugins/exemplos/jira_linear), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de mcp.atlassian.com e mcp.linear.app."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "jira_linear")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("jira_linear")

import base64  # noqa: E402


def test_jira_com_token_basic_e_linear(amb):
    basic = "Basic " + base64.b64encode(b"eu@empresa.com:tok-jira").decode()
    amb.servidor.tokens = {basic, "Bearer lin-ok"}
    r = amb.ligar("jira_linear", config={"linear": True, "jira_email": "eu@empresa.com"},
                  tokens={"jira": "tok-jira", "linear": "lin-ok"})
    assert r.ok, amb.car.plugins["jira_linear"].erro
    nomes = amb.ferramentas("jira_linear")
    assert "trabalho_jira_search_items" in nomes and "trabalho_linear_create_item" in nomes
    assert amb.registro.executar("trabalho_linear_search_items", {}).ok


def test_jira_sem_token_pede_login(amb):
    amb.servidor.tokens = {"Bearer ninguem"}
    assert amb.ligar("jira_linear").ok
    assert amb.ferramentas("jira_linear") == ["trabalho_entrar_na_conta", "trabalho_ver_conexoes"]
    r = amb.registro.executar("trabalho_ver_conexoes", {})
    assert "entra na minha conta de Jira" in r.mensagem, r.mensagem
