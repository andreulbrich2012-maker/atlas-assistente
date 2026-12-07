"""Plugin Compras: lista, comparar preço e encomendas (nada é comprado)."""
import pytest

from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    abertos = []
    a = ligar("compras", tmp_path, monkeypatch,
              antes=lambda m: monkeypatch.setattr(m, "abrir", abertos.append))
    a.abertos = abertos
    yield a
    a.desligar()


def test_manifesto_e_niveis(amb):
    manifesto("compras")
    assert {n: f.nivel.value for n, f in amb.ferramentas.items()} == {
        "lista_de_compras": "avisa", "limpar_lista_de_compras": "confirma",
        "comparar_preco": "livre", "encomendas": "avisa"}


def test_lista(amb):
    assert amb.rodar("lista_de_compras", acao="ver").mensagem == "A lista de compras está vazia."
    r = amb.rodar("lista_de_compras", acao="adicionar", itens=["leite", "pão", "ovos"])
    assert r.mensagem == "Pus na lista: leite, pão e ovos. Agora são 3 itens."
    amb.rodar("lista_de_compras", acao="adicionar", itens=["dipirona"], lugar="farmacia")
    assert amb.rodar("lista_de_compras", acao="adicionar", itens=["Leite"]).mensagem == \
        "Já estava tudo na lista."
    assert amb.rodar("lista_de_compras", acao="ver").mensagem == \
        "Mercado: leite, pão e ovos. Farmácia: dipirona."
    assert amb.rodar("lista_de_compras", acao="ver", lugar="farmacia").mensagem == "Na lista: dipirona."
    r = amb.rodar("lista_de_compras", acao="tirar", itens=["o leite", "café"])
    assert r.mensagem == "Risquei leite. Não estava na lista: café."
    assert amb.rodar("limpar_lista_de_compras", lugar="mercado").mensagem == "Apaguei 2 itens da lista."
    assert amb.rodar("lista_de_compras", acao="ver").mensagem == "Na lista: dipirona."
    assert amb.rodar("limpar_lista_de_compras").mensagem == "Apaguei 1 item da lista."
    assert amb.rodar("limpar_lista_de_compras").mensagem == "A lista já estava vazia."
    r = amb.rodar("lista_de_compras", acao="adicionar", itens=["sabão"])
    assert r.mensagem == "Pus na lista: sabão. Agora é 1 item."


def test_comparar_preco_so_abre(amb):
    r = amb.rodar("comparar_preco", produto="fone JBL Tune 520")
    assert r.ok and "Google Shopping" in r.mensagem
    assert amb.abertos[-1] == "https://www.google.com/search?tbm=shop&q=fone+JBL+Tune+520"
    amb.configurar(comparador="buscape")
    amb.rodar("comparar_preco", produto="tênis")
    assert amb.abertos[-1].startswith("https://www.buscape.com.br/search?q=t")


def test_encomendas(amb):
    assert not amb.rodar("encomendas", acao="rastrear").ok
    amb.rodar("encomendas", acao="guardar", nome="fone", codigo="aa 123456789 br")
    amb.rodar("encomendas", acao="guardar", nome="capinha", loja="Shopee")
    assert "fone (AA123456789BR" in amb.rodar("encomendas", acao="ver").mensagem
    r = amb.rodar("encomendas", acao="rastrear", nome="fone")
    assert r.ok and amb.abertos[-1].endswith("objetos=AA123456789BR")
    r = amb.rodar("encomendas", acao="rastrear", nome="capinha")
    assert "Shopee" in r.mensagem and "shopee.com.br" in amb.abertos[-1]
    assert not amb.rodar("encomendas", acao="rastrear").ok              # duas: pergunta qual
    assert amb.rodar("encomendas", acao="chegou", nome="fone").ok
    assert "capinha" in amb.rodar("encomendas", acao="ver").mensagem
