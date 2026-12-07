"""Plugin Canva (plugins/exemplos/canva), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de mcp.canva.com."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "canva")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("canva")


def test_login_e_canva_que_recusa(amb):
    amb.servidor.tokens = {"Bearer ninguem"}
    amb.servidor.recusar_registro = True
    assert amb.ligar("canva").ok
    r = amb.registro.executar("canva_entrar_na_conta", {})
    assert not r.ok and "só libera apps aprovados" in r.mensagem
    amb.servidor.recusar_registro = False
    r = amb.registro.executar("canva_entrar_na_conta", {})
    assert r.ok, r.mensagem
    assert amb.ligar("canva").ok
    assert "canva_create_item" in amb.ferramentas("canva")
