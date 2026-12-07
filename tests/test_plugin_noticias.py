"""Plugin Notícias: as mesmas ferramentas de hud/noticias, agora do plugin (sem dobro no
núcleo), e as configurações de cidade e assuntos."""
import pytest

from config import ajustes
from executor import registro
from hud.noticias import ferramentas as f
from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "NOTICIAS_LOCAL", "Curitiba")
    monkeypatch.setattr(ajustes, "NOTICIAS_INTERESSES", ["Xadrez"])
    a = ligar("noticias", tmp_path, monkeypatch)
    yield a
    a.desligar()


def test_manifesto_nao_obrigatorio():
    info = manifesto("noticias")
    assert info.permissoes == ["internet"] and "todos" in info.para


def test_mesmas_ferramentas_de_antes(amb):
    antes = {x.nome: x for x in f.FERRAMENTAS}
    assert set(amb.ferramentas) == set(antes)
    for nome, x in antes.items():
        novo = amb.ferramentas[nome]
        assert novo.descricao == x.descricao and novo.parametros == x.parametros
        assert novo.nivel == x.nivel and novo.tempo_maximo == x.tempo_maximo
    assert "hud.noticias.ferramentas" not in registro.MODULOS


def test_sem_controle_responde_igual(amb, monkeypatch):
    import hud.noticias.controle as c
    monkeypatch.setattr(c, "controle", lambda: None)
    r = amb.rodar("ver_noticias")
    assert not r.ok and r.mensagem == "As notícias não estão ligadas agora."


def test_configuracoes_vazias_nao_mudam_nada(amb):
    assert ajustes.NOTICIAS_LOCAL == "Curitiba"
    assert ajustes.NOTICIAS_INTERESSES == ["Xadrez"]


def test_cidade_e_assuntos(amb):
    amb.configurar(cidade="São Paulo", assuntos="Astronomia, Fórmula 1 ,")
    assert ajustes.NOTICIAS_LOCAL == "São Paulo"
    assert ajustes.NOTICIAS_INTERESSES == ["Astronomia", "Fórmula 1"]
    amb.configurar(cidade="", assuntos="")
    assert ajustes.NOTICIAS_LOCAL == "Curitiba"
    amb.configurar(cidade="Recife")
    amb.desligar()
    assert ajustes.NOTICIAS_LOCAL == "Curitiba"
