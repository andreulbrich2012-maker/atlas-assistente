"""Plugin GitHub e GitLab (plugins/exemplos/github_gitlab), sem rede: servidor MCP + OAuth falso em 127.0.0.1
(tests/mcp_falso.py) no lugar de api.githubcopilot.com e gitlab.com."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_falso import Ambiente, ServidorFalso, conferir_manifesto        # noqa: E402


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = ServidorFalso(tokens={"Bearer tok-ok"}).iniciar()
    a = Ambiente(tmp_path, monkeypatch, s, "github_gitlab")
    yield a
    a.fechar()
    s.fechar()


def test_manifesto():
    conferir_manifesto("github_gitlab")


def test_github_e_gitlab_juntos(amb):
    amb.servidor.tokens = {"Bearer gh-ok", "Bearer gl-ok"}
    r = amb.ligar("github_gitlab", config={"gitlab": True},
                  tokens={"github": "gh-ok", "gitlab": "gl-ok"})
    assert r.ok, amb.car.plugins["github_gitlab"].erro
    nomes = amb.ferramentas("github_gitlab")
    assert "git_github_search_items" in nomes and "git_gitlab_delete_item" in nomes
    assert "git_ver_conexoes" in nomes
    r = amb.registro.executar("git_gitlab_search_items", {"q": "mr"})
    assert r.mensagem.startswith("/api/v4/mcp:search_items"), r.mensagem
    vistos = {(c[0], c[1]) for c in amb.servidor.chamadas}
    assert ("/mcp/", "Bearer gh-ok") in vistos and ("/api/v4/mcp", "Bearer gl-ok") in vistos


def test_sem_token_do_github(amb):
    r = amb.ligar("github_gitlab")
    assert not r.ok
    erro = amb.car.plugins["github_gitlab"].erro
    assert "Falta o token de GitHub" in erro and "github.com/settings" in erro
