"""Pacote Corretor de imóveis (plugins/exemplos/corretor): imóveis, visitas, financiamento."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("corretor", tmp_path, monkeypatch)


def _carteira(amb):
    amb.rodar("corretor_imovel_cadastrar", codigo="AP12", tipo="apartamento", bairro="Batel",
              preco=650000, finalidade="venda", quartos=3, area=90)
    amb.rodar("corretor_imovel_cadastrar", codigo="CA3", tipo="casa", bairro="Portão",
              preco=480000, finalidade="venda", quartos=2, area=120)
    amb.rodar("corretor_imovel_cadastrar", codigo="KT1", tipo="kitnet", bairro="Centro",
              preco=1500, finalidade="aluguel", quartos=1, area=30)


def test_manifesto():
    info = manifesto("corretor")
    assert info.para == ["corretor de imóveis"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    assert {"juros_ano", "prazo_anos", "duracao_visita"} <= {c["chave"] for c in info.configuracoes}


def test_cadastrar_e_atualizar(amb):
    r = amb.rodar("corretor_imovel_cadastrar", codigo="AP12", tipo="apartamento", bairro="Batel",
                  preco=650000, quartos=3, area=90)
    assert r.ok and "Cadastrei" in r.mensagem and "R$ 650.000,00" in r.mensagem
    r = amb.rodar("corretor_imovel_cadastrar", codigo="ap12", preco=630000)
    assert "Atualizei" in r.mensagem and r.dados["quartos"] == 3 and r.dados["preco"] == 630000
    assert not amb.rodar("corretor_imovel_cadastrar", codigo="X9").ok      # novo sem preço


def test_busca_filtros(amb):
    _carteira(amb)
    r = amb.rodar("corretor_imovel_buscar", preco_max=500000, quartos_min=2, finalidade="venda")
    assert [i["codigo"] for i in r.dados] == ["CA3"]
    r = amb.rodar("corretor_imovel_buscar", bairro="batel")
    assert [i["codigo"] for i in r.dados] == ["AP12"]
    r = amb.rodar("corretor_imovel_buscar", finalidade="aluguel")
    assert "por mês" in r.mensagem
    assert "Não tenho" in amb.rodar("corretor_imovel_buscar", quartos_min=5).mensagem
    r = amb.rodar("corretor_imovel_buscar", codigo="ca3")
    assert r.ok and "Portão" in r.mensagem


def test_situacao_tira_da_busca(amb):
    _carteira(amb)
    assert amb.rodar("corretor_imovel_situacao", codigo="CA3", situacao="vendido").ok
    assert "CA3" not in [i["codigo"] for i in amb.rodar("corretor_imovel_buscar").dados]
    assert not amb.rodar("corretor_imovel_situacao", codigo="ZZ", situacao="vendido").ok


def test_visitas_conflito_e_lista(amb):
    _carteira(amb)
    r = amb.rodar("corretor_visita_marcar", imovel="AP12", cliente="Carla", data="amanhã", hora="15h")
    assert r.ok and "amanhã às 15h" in r.mensagem
    r = amb.rodar("corretor_visita_marcar", imovel="CA3", cliente="Rui", data="amanhã", hora="15:30")
    assert not r.ok and "Carla" in r.mensagem and "16:00" in r.dados["livres"]
    r = amb.rodar("corretor_visita_marcar", imovel="CA3", cliente="Rui", data="amanhã",
                  hora="15:30", mesmo_assim=True)
    assert r.ok and "junto" in r.mensagem
    r = amb.rodar("corretor_visita_marcar", imovel="Casa nova", cliente="Lia", data="quarta", hora="9h")
    assert "não está cadastrado" in r.mensagem
    r = amb.rodar("corretor_visitas")
    assert r.ok and len(r.dados) == 3 and "amanhã às 15h, Carla no AP12" in r.mensagem
    assert len(amb.rodar("corretor_visitas", data="amanhã").dados) == 2
    assert amb.rodar("corretor_visita_cancelar", cliente="rui").ok
    assert len(amb.rodar("corretor_visitas", data="amanhã").dados) == 1
    assert not amb.rodar("corretor_visita_cancelar", cliente="Ninguém").ok


def test_visita_no_passado(amb):
    assert not amb.rodar("corretor_visita_marcar", imovel="AP12", cliente="A", data="hoje", hora="8h").ok
    assert not amb.rodar("corretor_visita_marcar", imovel="AP12", cliente="A", data="xx", hora="8h").ok


def test_financiamento_contas(amb):
    m = amb.m
    i = m.taxa_mensal(12)
    assert abs(i - 0.0094887929) < 1e-8
    # 100 mil, 10 meses, 1% ao mês
    sac = m.simular_sac(100000, 10, 0.01)
    assert sac["primeira"] == 11000.0 and sac["ultima"] == 10100.0 and sac["total"] == 105500.0
    price = m.simular_price(100000, 10, 0.01)
    assert price["primeira"] == 10558.21 and price["total"] == 105582.08
    assert m.simular_price(1200, 12, 0)["primeira"] == 100


def test_financiamento_ferramenta(amb):
    r = amb.rodar("corretor_financiamento", valor=600000, entrada=120000, prazo_anos=30, juros_ano=12)
    assert r.ok and r.dados["financiado"] == 480000 and r.dados["meses"] == 360
    assert r.dados["sac"]["primeira"] > r.dados["price"]["primeira"] > r.dados["sac"]["ultima"]
    assert r.dados["sac"]["total"] < r.dados["price"]["total"]
    assert "estimativa" in r.mensagem and "banco" in r.mensagem and "SAC" in r.mensagem
    assert "R$ 480.000,00" in r.mensagem
    # juros e prazo da configuração; imóvel cadastrado
    _carteira(amb)
    r = amb.rodar("corretor_financiamento", imovel="AP12", entrada_percentual=20)
    assert r.dados["valor"] == 650000 and r.dados["entrada"] == 130000 and r.dados["juros_ano"] == 11.5
    assert not amb.rodar("corretor_financiamento", valor=100, entrada=200).ok
    assert not amb.rodar("corretor_financiamento").ok
    assert not amb.rodar("corretor_financiamento", valor=1000, prazo_anos=50).ok
