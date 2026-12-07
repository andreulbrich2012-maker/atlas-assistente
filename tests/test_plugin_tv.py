"""Plugin oficial "tv": as ferramentas da Roku saem do núcleo e entram pelo plugin, com as
configurações (IP, streamings, busca rápida). A busca do título está em tests/test_tv.py."""
import pytest

from aparelhos_comum import ambiente, modulo
from executor.registro import MODULOS
from tv import ferramentas as f
from tv import titulos


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ambiente("tv", tmp_path, monkeypatch)
    yield a
    a.fechar()


def test_ferramentas_iguais_e_so_no_plugin(amb):
    assert "tv.ferramentas" not in MODULOS                     # nada em dobro
    assert set(amb.info.ferramentas) == {x.nome for x in f.FERRAMENTAS}
    assert not amb.info.obrigatorio and amb.info.exemplos
    assert "assistir_na_tv" in amb.registro.ferramentas


def test_configuracoes_mudam_a_tv(amb):
    assert f.ORDEM_STREAMINGS == ["netflix", "disney", "prime"]
    amb.configurar(streamings="Prime Video, netflix", busca_rapida=False)
    assert f.ORDEM_STREAMINGS == ["prime", "netflix"]
    assert titulos.LIGADA is False
    assert titulos.buscar_leve("Naruto", "anime", "", ["netflix"]) == {"estado": "nada"}
    amb.car.desligar("tv")
    assert f.ORDEM_STREAMINGS == ["netflix", "disney", "prime"] and titulos.LIGADA is True


def test_ler_streamings(amb):
    streamings = modulo(amb)["streamings"]
    assert streamings("Disney+, amazon; netflix, disney") == ["disney", "prime", "netflix"]
    assert streamings("") == ["netflix", "disney", "prime"]
    assert streamings("globoplay") == ["netflix", "disney", "prime"]


def test_ip_configurado_guarda_a_tv(amb, monkeypatch):
    chamados = []
    monkeypatch.setattr(f, "configurar_tv", lambda ip: chamados.append(ip) or
                        f.Resultado(False, "Isso não é um IP da rede de casa."))
    amb.configurar(ip="10.0.0.106")
    assert chamados == ["10.0.0.106"]
    assert any("TV:" in m for m in amb.mostrados)
