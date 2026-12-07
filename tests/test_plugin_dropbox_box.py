"""Plugin Dropbox e Box (plugins/exemplos/dropbox_box), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de mcp.dropbox.com e mcp.box.com."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "dropbox_box")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("dropbox_box")


def test_dropbox_com_token_gerado(amb):
    r = amb.ligar("dropbox_box", tokens={"dropbox": "tok-ok"})
    assert r.ok, amb.car.plugins["dropbox_box"].erro
    assert "nuvem_search_items" in amb.ferramentas("dropbox_box")     # uma conexão: sem prefixo


def test_box_sem_app_mostra_o_que_falta(amb):
    r = amb.ligar("dropbox_box", config={"box": True}, tokens={"dropbox": "tok-ok"})
    assert r.ok, amb.car.plugins["dropbox_box"].erro
    assert "nuvem_dropbox_search_items" in amb.ferramentas("dropbox_box")
    r = amb.registro.executar("nuvem_ver_conexoes", {})
    assert "Falta criar o app de Box" in r.mensagem
