"""Plugin Google (plugins/exemplos/google), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de os servidores *mcp.googleapis.com."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "google")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("google")


def test_sem_app_explica_o_passo_a_passo(amb):
    r = amb.ligar("google")
    assert not r.ok and "Falta criar o app de Gmail" in amb.car.plugins["google"].erro
    assert amb.servidor.chamadas == []                          # nem foi à internet


def test_app_proprio_login_unico_e_produtos(amb):
    amb.servidor.dcr = False
    amb.servidor.tokens = {"Bearer ninguem"}
    r = amb.ligar("google", config={"cliente_id": "123.apps.googleusercontent.com", "docs": True},
                  tokens={"google_app": "segredo-do-app"})
    assert r.ok, amb.car.plugins["google"].erro
    assert "google_entrar_na_conta" in amb.ferramentas("google")
    r = amb.registro.executar("google_entrar_na_conta", {})
    assert r.ok, r.mensagem
    troca = amb.servidor.trocas[-1]
    assert troca["client_id"] == "123.apps.googleusercontent.com"
    assert troca["client_secret"] == "segredo-do-app"
    assert amb.ligar("google").ok                                # religou: já com o token
    nomes = amb.ferramentas("google")
    for produto in ("gmail", "drive", "agenda", "docs"):
        assert f"google_{produto}_search_items" in nomes, nomes
    assert not any("planilhas" in n for n in nomes)              # desligada
    r = amb.registro.executar("google_agenda_search_items", {"q": "amanhã"})
    assert r.mensagem.startswith("/mcp/v1self:search_items"), r.mensagem
