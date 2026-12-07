"""Plugin Apresentações (plugins/exemplos/apresentacoes): monta o HTML sem rede."""
import pytest

from _ajuda_plugins_ij import desligar, ligar

SLIDES = [{"titulo": "O Sol", "topicos": ["É uma estrela", "Fica no centro"]},
          {"titulo": "Planetas", "topicos": ["São 8", "Terra é o 3º"], "nota": "Plutão é anão"},
          {"titulo": "<script>alert(1)</script>", "topicos": ["a & b"]}]


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("apresentacoes", tmp_path, monkeypatch, config={"pasta": str(tmp_path / "ap")})
    a.abertos = []
    monkeypatch.setattr(a.m, "abrir", a.abertos.append)
    yield a
    desligar(a)


def test_manifesto(amb):
    assert amb.info.permissoes == ["arquivos"] and "estudante" in amb.info.para
    assert {"criar_apresentacao", "abrir_ultima_apresentacao"} <= set(amb.ferramentas)


def test_monta_e_abre(amb, tmp_path):
    r = amb.rodar("criar_apresentacao", titulo="Sistema Solar", slides=SLIDES, autor="Ana")
    assert r.ok and "4 slides" in r.mensagem and "Ctrl+P" in r.mensagem
    arq = tmp_path / "ap" / "sistema-solar.html"
    html = arq.read_text(encoding="utf-8")
    assert html.count("<section") == 4 and "Ana" in html and "Plutão é anão" in html
    assert "<script>alert(1)" not in html and "&lt;script&gt;" in html and "a &amp; b" in html
    assert "#ffa0b4" in html                                   # tema gotinha (padrão)
    assert "@media print" in html and "http" not in html.split("<body>")[1]   # nada de fora
    assert amb.abertos == [arq]


def test_tema_e_limites(amb, tmp_path):
    muitos = [{"titulo": f"S{i}", "topicos": [str(k) for k in range(12)]} for i in range(30)]
    r = amb.rodar("criar_apresentacao", titulo="Muitos", slides=muitos, tema="oceano")
    html = (tmp_path / "ap" / "muitos.html").read_text(encoding="utf-8")
    assert r.ok and html.count("<section") == 21 and html.count("<li>") == 20 * 7
    assert "#47c6e8" in html


def test_sem_conteudo(amb):
    assert not amb.rodar("criar_apresentacao", titulo="X", slides=[]).ok


def test_abrir_ultima(amb):
    assert not amb.rodar("abrir_ultima_apresentacao").ok
    amb.rodar("criar_apresentacao", titulo="A", slides=SLIDES)
    amb.abertos.clear()
    assert amb.rodar("abrir_ultima_apresentacao").ok and len(amb.abertos) == 1
