"""Plugin Slack (plugins/exemplos/slack), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de mcp.slack.com."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "slack")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("slack")


def test_sem_app(amb):
    assert not amb.ligar("slack").ok
    assert "Falta criar o app de Slack" in amb.car.plugins["slack"].erro


def test_app_interno(amb):
    amb.servidor.dcr = False
    amb.servidor.tokens = {"Bearer ninguem"}
    assert amb.ligar("slack", config={"cliente_id": "111.222"}, tokens={"slack_app": "sec"}).ok
    assert amb.registro.executar("slack_entrar_na_conta", {}).ok
    assert amb.ligar("slack", config={"so_ler": True}).ok
    nomes = amb.ferramentas("slack")
    assert "slack_search_items" in nomes and "slack_create_item" not in nomes
