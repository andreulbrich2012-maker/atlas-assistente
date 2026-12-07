"""Testes das sessões do app Claude (claude_sessoes.py) com arquivos falsos.

Nada aqui lê ~/.config/Claude nem clica na tela: a pasta vira uma pasta temporária e a
tela.py é trocada por uma falsa.

    PYTHONPATH=. python -m pytest tests/test_claude_sessoes.py -q
"""
import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from executor.ferramentas import claude_sessoes as cs  # noqa: E402
from executor.ferramentas import tela  # noqa: E402

DIA = 1796500000000      # ms


def sessao(pasta: Path, n: int, titulo: str, quando: int, arquivada=False, remote=None, conta="c1"):
    d = {"sessionId": f"local_{n}", "title": titulo, "cwd": f"/home/x/{n}", "isArchived": arquivada,
         "lastActivityAt": quando, "createdAt": quando - 1000}
    if remote is not None:
        d["remoteControlUserEnabled"] = remote
    arq = pasta / conta / "org" / f"local_{n}.json"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(d, ensure_ascii=False))
    return arq


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "PASTA", tmp_path)
    monkeypatch.setattr(cs.time, "sleep", lambda s: None)
    sessao(tmp_path, 1, "Atlas: assistente de voz para PC", DIA + 900, remote=True)
    sessao(tmp_path, 2, "Ideias inovadoras para servidor Minecraft", DIA + 800)
    sessao(tmp_path, 3, "Canal de Receitas — short das 19h", DIA + 700)
    sessao(tmp_path, 4, "Canal de Receitas — short das 19h", DIA + 100)       # repetida, mais velha
    sessao(tmp_path, 5, "Jogo Roblox com MCP", DIA + 600)
    sessao(tmp_path, 6, "Sessão arquivada", DIA + 999, arquivada=True)
    sessao(tmp_path, 7, "Editor de vídeo Minecraft", DIA + 500, conta="c2")
    (tmp_path / "c1" / "org" / "local_quebrado.json").write_text("{nao é json")
    return tmp_path


# ------------------------------------------------------------------ listar
def test_listar_recentes_sem_arquivadas_e_sem_repetidas(pasta):
    l = cs.listar()
    titulos = [s["titulo"] for s in l]
    assert titulos == ["Atlas: assistente de voz para PC", "Ideias inovadoras para servidor Minecraft",
                       "Canal de Receitas — short das 19h", "Jogo Roblox com MCP", "Editor de vídeo Minecraft"]
    talvez = l[2]
    assert talvez["id"] == "local_3" and talvez["repetidas"] == 2
    assert l[0]["remote_control"] is True and l[1]["remote_control"] is False
    assert l[0]["ultima_atividade"].startswith("2026-")
    json.dumps(l)       # serializável para o celular


def test_listar_limite(pasta):
    assert len(cs.listar(2)) == 2
    assert len(cs.listar(limite=0)) == 5      # 0 = todas


def test_nunca_escreve_nos_arquivos_do_app(pasta):
    antes = {p: p.read_bytes() for p in pasta.rglob("*.json")}
    cs.listar()
    cs.ligar_remote("atlas")
    assert {p: p.read_bytes() for p in pasta.rglob("*.json")} == antes


def test_listar_pasta_vazia(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "PASTA", tmp_path / "nao-existe")
    monkeypatch.setattr(cs, "sessoes_da_barra_lateral", lambda: [])
    assert cs.listar() == []
    assert not cs.sessoes_do_claude().ok
    r = cs.ligar_remote("atlas")
    assert r["ok"] is False and r["sessoes"] == []


# ------------------------------------------------------------------ casar o título falado
@pytest.mark.parametrize("falado,titulo", [
    ("a sessão do Atlas", "Atlas: assistente de voz para PC"),
    ("ideias inovadoras para o servidor", "Ideias inovadoras para servidor Minecraft"),
    ("receitas", "Canal de Receitas — short das 19h"),
    ("editor de videos", "Editor de vídeo Minecraft"),
    ("ROBLOX", "Jogo Roblox com MCP"),
])
def test_escolher(pasta, falado, titulo):
    s, _ = cs.escolher(falado, cs.listar(0))
    assert s is not None and s["titulo"] == titulo


def test_escolher_nao_chuta(pasta):
    assert cs.escolher("jogos para blender", cs.listar(0))[0] is None   # não é o do Roblox
    assert cs.escolher("receita de bolo", cs.listar(0))[0] is None
    assert cs.escolher("", cs.listar(0))[0] is None


def test_titulo_do_link():
    assert cs.titulo_do_link("Jogos para Steam com Blender Em execução Remote Control · Conectado") == \
        "Jogos para Steam com Blender"
    assert cs.titulo_do_link("Pasta de animação Remote Control · Off-line") == "Pasta de animação"
    assert cs.titulo_do_link("Construir o sistema do ÓRION (ponte + relíquias) Iniciado pelo Claude a partir") == \
        "Construir o sistema do ÓRION (ponte + relíquias)"
    assert cs.titulo_do_link("Endereço completo") == "Endereço completo"


# ------------------------------------------------------------------ ligar (tela falsa)
def lk(n, x=8):
    return {"p": "link", "n": n, "a": True, "k": False, "x": x}


class TelaFalsa:
    """Imita tela.ler / tela.clicar: abrir uma sessão faz aparecer o toggle no topo."""

    def __init__(self, links, toggle_ligado=False, vazia=False, com_toggle=True):
        self.links = links
        self.aberta = None
        self.toggle_ligado = toggle_ligado
        self.vazia = vazia
        self.com_toggle = com_toggle
        self.cliques = []

    def ler(self, app=None, limite=120):
        if self.vazia:
            raise tela.ErroTela(tela.SEM_ARVORE_CLAUDE)
        itens = list(self.links)
        if self.aberta and self.com_toggle:
            itens.append({"p": "toggle button", "n": "Remote Control", "a": True,
                          "k": self.toggle_ligado, "x": 1875})
        return {"janela": {"app": "claude-desktop"}, "itens": itens, "pos": None}

    def clicar(self, nome, app=None, permitir_arriscado=False, leitura=None):
        self.cliques.append(nome)
        if nome == "Remote Control":
            self.toggle_ligado = True
        elif nome != self.aberta:
            self.aberta = nome
            self.toggle_ligado = self.toggle_inicial
        return {"ok": True, "mensagem": f"Cliquei em {nome}."}


@pytest.fixture
def tela_falsa(monkeypatch):
    def fazer(**kw):
        f = TelaFalsa(**kw)
        f.toggle_inicial = f.toggle_ligado
        monkeypatch.setattr(tela, "ler", f.ler)
        monkeypatch.setattr(tela, "clicar", f.clicar)
        return f
    return fazer


def test_ja_ligado_pelo_json_nem_olha_a_tela(pasta, tela_falsa):
    f = tela_falsa(links=[], vazia=True)
    r = cs.ligar_remote("a sessão do Atlas")
    assert r["ok"] and "já estava ligado" in r["mensagem"] and f.cliques == []


def test_ligar_abre_a_sessao_e_aciona_o_toggle(pasta, tela_falsa):
    f = tela_falsa(links=[lk("Atlas: assistente de voz para PC Em execução"),
                          lk("Ideias inovadoras para servidor Minecraft")])
    r = cs.ligar_remote("ideias inovadoras para o servidor")
    assert r["ok"], r
    assert f.cliques == ["Ideias inovadoras para servidor Minecraft", "Remote Control"]
    assert r["mensagem"] == "Liguei o Remote Control da sessão Ideias inovadoras para servidor Minecraft."
    assert r["sessoes"][0]["conferido"] is True      # o toggle ficou marcado
    json.dumps(r)


def test_toggle_ja_marcado_nao_clica_de_novo(pasta, tela_falsa):
    f = tela_falsa(links=[lk("Jogo Roblox com MCP")], toggle_ligado=True)
    r = cs.ligar_remote("roblox")
    assert r["ok"] and "já estava" in r["mensagem"]
    assert f.cliques == ["Jogo Roblox com MCP"]


def test_link_diz_que_ja_tem_remote(pasta, tela_falsa):
    f = tela_falsa(links=[lk("Jogo Roblox com MCP Remote Control · Off-line")])
    r = cs.ligar_remote("roblox")
    assert r["ok"] and "off-line" in r["mensagem"] and f.cliques == []


def test_arvore_vazia_devolve_a_mensagem_da_acessibilidade(pasta, tela_falsa):
    tela_falsa(links=[], vazia=True)
    r = cs.ligar_remote("roblox")
    assert not r["ok"] and r["mensagem"] == tela.SEM_ARVORE_CLAUDE


def test_sessao_fora_da_barra_lateral(pasta, tela_falsa):
    tela_falsa(links=[lk("Outra coisa")])
    r = cs.ligar_remote("roblox")
    assert not r["ok"] and "barra lateral" in r["mensagem"]


def test_sem_toggle_depois_de_abrir(pasta, tela_falsa):
    tela_falsa(links=[lk("Jogo Roblox com MCP")], com_toggle=False)
    r = cs.ligar_remote("roblox")
    assert not r["ok"] and "Remote Control" in r["mensagem"]


def test_sessao_so_na_barra_lateral(pasta, tela_falsa):
    """'jogos para Blender' não tem local_*.json (sessão do terminal), mas está na barra lateral."""
    f = tela_falsa(links=[lk("Jogos para Steam com Blender Em execução"), lk("Link longe", x=900)])
    r = cs.ligar_remote("jogos para Blender")
    assert r["ok"], r
    assert f.cliques == ["Jogos para Steam com Blender Em execução", "Remote Control"]


def test_todas(pasta, tela_falsa):
    f = tela_falsa(links=[lk("Ideias inovadoras para servidor Minecraft"),
                          lk("Canal de Receitas — short das 19h"), lk("Jogo Roblox com MCP"),
                          lk("Editor de vídeo Minecraft")])
    r = cs.ligar_remote("todas")
    assert r["ok"] and len(r["sessoes"]) == 5
    assert sum(1 for s in r["sessoes"] if s.get("ja_estava")) == 1     # a do Atlas
    assert f.cliques.count("Remote Control") == 4
    assert r["mensagem"] == "Remote Control ligado em 5 sessões."


def test_todas_para_se_a_tela_nao_da(pasta, tela_falsa):
    tela_falsa(links=[], vazia=True)
    r = cs.ligar_remote("todas")
    assert len(r["sessoes"]) == 2       # a do Atlas (já ligada) e a primeira que falhou
    assert r["sessoes"][-1]["mensagem"] == tela.SEM_ARVORE_CLAUDE


# ------------------------------------------------------------------ ferramentas do Haiku
def test_sessoes_do_claude(pasta):
    r = cs.sessoes_do_claude()
    assert r.ok and r.mensagem.startswith("5 sessões do Claude")
    assert "Atlas: assistente de voz para PC (Remote Control ligado)" in r.mensagem


def test_ligar_remote_control_ferramenta(pasta, tela_falsa):
    tela_falsa(links=[lk("Jogo Roblox com MCP")])
    r = cs.ligar_remote_control("roblox")
    assert r.ok and r.verificado


def test_ferramentas_registradas(tmp_path):
    from executor.registro import Registro
    reg = Registro(pasta_dados=tmp_path, modulos=["executor.ferramentas.claude_sessoes"])
    assert {"sessoes_do_claude", "ligar_remote_control"} <= set(reg.ferramentas)
