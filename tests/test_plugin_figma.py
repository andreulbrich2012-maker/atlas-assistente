"""Plugin Figma (plugins/exemplos/figma), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de o servidor do Figma para computador (127.0.0.1:3845) e mcp.figma.com."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "figma")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("figma")


def test_local_e_so_ler_por_padrao(amb):
    amb.servidor.tokens = set()                     # o servidor do app não pede login
    assert amb.ligar("figma").ok, amb.car.plugins["figma"].erro
    assert amb.ferramentas("figma") == ["figma_search_items"]


def test_remoto_pede_login(amb):
    amb.servidor.tokens = {"Bearer ninguem"}
    assert amb.ligar("figma", config={"modo": "remoto"}).ok
    assert "figma_entrar_na_conta" in amb.ferramentas("figma")
