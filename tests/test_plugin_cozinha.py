"""Plugin Cozinha: TheMealDB gravado em tests/fixtures/cozinha e lista dividida com Compras."""
import json

import pytest

from tests._plugin_d import RAIZ, ligar, manifesto

FIX = RAIZ / "tests" / "fixtures" / "cozinha"


@pytest.fixture
def amb(tmp_path, monkeypatch):
    rede = {"offline": False, "urls": []}

    def pedir(url):
        rede["urls"].append(url)
        if rede["offline"]:
            raise m_.SemInternet("x")
        if "filter.php" in url:
            return json.loads((FIX / "filtro_frango.json").read_text(encoding="utf-8"))
        if "search.php?s=pancakes" in url:
            return json.loads((FIX / "busca_pancakes.json").read_text(encoding="utf-8"))
        return {"meals": None}

    m_ = None

    def antes(m):
        nonlocal m_
        m_ = m
        monkeypatch.setattr(m, "pedir", pedir)
        m._receita.clear()

    a = ligar("cozinha", tmp_path, monkeypatch, antes=antes)
    a.rede = rede
    yield a
    a.desligar()


def test_manifesto(amb):
    manifesto("cozinha")
    assert set(amb.ferramentas) == {"despensa", "ideias_de_receita", "buscar_receita",
                                    "comecar_receita", "passo_da_receita", "faltou_para_receita"}


def test_despensa_e_ideias(amb):
    amb.rodar("despensa", acao="adicionar", itens=["Ovo", "leite", "farinha"])
    amb.rodar("despensa", acao="tirar", itens=["leite"])
    assert amb.rodar("despensa", acao="ver").mensagem == "Em casa tem: ovo e farinha."
    r = amb.rodar("ideias_de_receita", ingredientes=["frango"], ingrediente_ingles="chicken breast")
    assert r.mensagem.startswith("Ingredientes em casa: frango, ovo e farinha.")
    assert "Ideias do TheMealDB" in r.mensagem and "i=chicken_breast" in amb.rede["urls"][-1]
    amb.rede["offline"] = True
    assert "Sem internet" in amb.rodar("ideias_de_receita", ingrediente_ingles="egg").mensagem


def test_buscar_receita_de_fora(amb):
    r = amb.rodar("buscar_receita", nome_ingles="pancakes")
    assert r.ok and "Receita Pancakes" in r.mensagem and "Flour" in r.mensagem
    assert " | " in r.mensagem
    assert not amb.rodar("buscar_receita", nome_ingles="feijoada").ok


def test_modo_cozinhando(amb):
    assert not amb.rodar("passo_da_receita", acao="proximo").ok
    r = amb.rodar("comecar_receita", nome="Brigadeiro",
                  passos=["Junte leite condensado, chocolate e manteiga.",
                          "Mexa no fogo baixo por 10 minutos.", "Espere esfriar e enrole."])
    assert r.mensagem == "Brigadeiro, 3 passos. Passo 1: Junte leite condensado, chocolate e manteiga."
    assert amb.rodar("passo_da_receita", acao="proximo").mensagem.startswith("Passo 2: Mexa")
    assert amb.rodar("passo_da_receita", acao="repetir").mensagem.startswith("Passo 2:")
    assert amb.rodar("passo_da_receita", acao="ir_para", numero=3).mensagem.startswith(
        "Passo 3 (último passo):")
    assert amb.rodar("passo_da_receita", acao="proximo").mensagem == \
        "Acabou! Esse era o último passo de Brigadeiro. Bom apetite!"   # sem "Lasanha pronto"
    assert amb.rodar("passo_da_receita", acao="anterior").mensagem.startswith("Passo 2:")
    assert amb.ilha[-1] == "🍳 Passo 2 de 3"


def test_faltou_vai_para_a_lista_do_plugin_compras(amb):
    assert amb.rodar("faltou_para_receita", itens=["leite condensado", "chocolate"]).ok
    assert amb.rodar("faltou_para_receita", itens=["Chocolate"]).mensagem == \
        "Já estava tudo na lista de compras."
    # o plugin Compras, ligado no mesmo Atlas, lê a mesma lista
    assert amb.car.ligar("compras", aceitar_permissoes=True).ok
    r = amb.rodar("lista_de_compras", acao="ver")
    assert r.mensagem == "Na lista: leite condensado e chocolate."
