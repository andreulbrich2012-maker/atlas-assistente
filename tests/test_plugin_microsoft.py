"""Plugin Microsoft (plugins/exemplos/microsoft), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de o Work IQ (Microsoft 365)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "microsoft")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("microsoft")


def test_sem_app_e_com_app(amb):
    assert not amb.ligar("microsoft").ok
    assert "Falta criar o app de Microsoft" in amb.car.plugins["microsoft"].erro
    amb.servidor.dcr = False
    amb.servidor.tokens = {"Bearer ninguem"}
    assert amb.ligar("microsoft", config={"cliente_id": "0000-1111"}).ok
    assert amb.registro.executar("microsoft_entrar_na_conta", {}).ok
    aut = amb.servidor.autorizacoes[-1]
    assert "WorkIQAgent.Ask" in aut["scope"] and "offline_access" in aut["scope"]
    assert amb.ligar("microsoft").ok
    assert "microsoft_search_items" in amb.ferramentas("microsoft")
