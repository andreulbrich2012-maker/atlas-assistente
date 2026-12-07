"""Pacote Restaurante (plugins/exemplos/restaurante): pedidos, estoque, fichas técnicas e preço."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("restaurante", tmp_path, monkeypatch)


def _estoque_e_ficha(amb):
    amb.rodar("restaurante_estoque", acao="entrada", item="carne", quantidade=5, unidade="kg", custo=200, minimo=2)
    amb.rodar("restaurante_estoque", acao="entrada", item="creme de leite", quantidade=2, unidade="l", custo=30)
    amb.rodar("restaurante_estoque", acao="entrada", item="arroz", quantidade=10, unidade="kg", custo=60, minimo=1)
    return amb.rodar("restaurante_ficha_salvar", prato="Strogonoff", rendimento=10, ingredientes=[
        {"nome": "carne", "quantidade": 2, "unidade": "kg"},              # 80 do estoque
        {"nome": "creme de leite", "quantidade": 500, "unidade": "ml"},   # 7,50 do estoque
        {"nome": "arroz", "quantidade": 1000, "unidade": "g"},            # 6 do estoque
        {"nome": "temperos", "quantidade": 1, "unidade": "un", "custo": 6.5},
    ])


def test_manifesto():
    info = manifesto("restaurante")
    assert info.para == ["restaurante", "cozinheiro"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    assert {"metodo", "margem", "markup", "baixa_estoque"} <= {c["chave"] for c in info.configuracoes}


def test_ler_itens_e_converter(amb):
    m = amb.m
    assert m.ler_itens("2 x-salada, um suco de laranja e 3 pastel") == [
        {"item": "x-salada", "quantidade": 2.0, "obs": ""},
        {"item": "suco de laranja", "quantidade": 1, "obs": ""},
        {"item": "pastel", "quantidade": 3.0, "obs": ""}]
    assert m.converter(1.5, "kg", "g") == 1500 and m.converter(250, "ml", "l") == 0.25
    assert m.converter(1, "kg", "l") is None
    assert m.preco_sugerido(10, "margem", 70, 0) == 33.33
    assert m.preco_sugerido(10, "markup", 0, 3) == 30


def test_pedido_fluxo(amb):
    r = amb.rodar("restaurante_pedido_anotar", mesa="5", itens=[
        {"item": "x-salada", "quantidade": 2, "obs": "sem cebola"}, {"item": "suco"}])
    assert r.ok and r.mensagem == "Pedido 1 da mesa 5 anotado: 2 x-salada (sem cebola) e 1 suco."
    amb.rodar("restaurante_pedido_anotar", mesa="Viagem João", itens="1 marmita")
    r = amb.rodar("restaurante_pedidos")
    assert [p["id"] for p in r.dados] == [1, 2]
    assert "1, mesa 5, anotado desde 10:00" in r.mensagem
    assert amb.rodar("restaurante_pedido_status", mesa="5", status="preparando").ok
    assert amb.rodar("restaurante_pedido_status", pedido=1, status="pronto").ok
    assert [p["id"] for p in amb.rodar("restaurante_pedidos", status="pronto").dados] == [1]
    r = amb.rodar("restaurante_pedido_status", mesa="5", status="entregue")
    assert r.ok and "entregue" in r.mensagem
    assert not amb.rodar("restaurante_pedido_status", pedido=1, status="pronto").ok
    assert not amb.rodar("restaurante_pedido_status", mesa="9", status="pronto").ok
    assert [p["id"] for p in amb.rodar("restaurante_pedidos").dados] == [2]
    assert not amb.rodar("restaurante_pedido_anotar", mesa="3", itens=[]).ok


def test_estoque(amb):
    r = amb.rodar("restaurante_estoque", acao="entrada", item="farinha", quantidade=10, unidade="kg", custo=50)
    assert r.ok and "10 kg no estoque, custando R$ 5,00 por kg" in r.mensagem
    r = amb.rodar("restaurante_estoque", acao="entrada", item="farinha", quantidade=10, unidade="kg", custo=70)
    assert r.dados["custo_unitario"] == 6.0                                  # custo médio
    r = amb.rodar("restaurante_estoque", acao="saida", item="farinha", quantidade=500, unidade="g")
    assert r.dados["quantidade"] == 19.5
    assert not amb.rodar("restaurante_estoque", acao="saida", item="farinha", quantidade=50, unidade="kg").ok
    assert not amb.rodar("restaurante_estoque", acao="saida", item="farinha", quantidade=1, unidade="l").ok
    assert not amb.rodar("restaurante_estoque", acao="saida", item="sal", quantidade=1).ok
    r = amb.rodar("restaurante_estoque", acao="minimo", item="farinha", quantidade=20)
    assert "abaixo do mínimo" in r.mensagem
    amb.rodar("restaurante_estoque", acao="entrada", item="ovos", quantidade=30, unidade="un", minimo=12)
    amb.rodar("restaurante_estoque", acao="ajuste", item="ovos", quantidade=6)
    r = amb.rodar("restaurante_estoque_ver")
    assert [e["nome"] for e in r.dados] == ["ovos", "farinha"] and "6 unidades" in r.mensagem
    assert "19,5 kg de farinha" in amb.rodar("restaurante_estoque_ver", item="farinha").mensagem
    assert not amb.rodar("restaurante_estoque_ver", item="caviar").ok


def test_ficha_custo_e_preco(amb):
    r = _estoque_e_ficha(amb)
    assert r.ok and r.dados["custo_total"] == 100.0 and r.dados["custo_porcao"] == 10.0
    r = amb.rodar("restaurante_ficha_custo", prato="strogonoff")
    assert r.dados["preco"] == 33.33 and "margem de 70%" in r.mensagem and "impostos" in r.mensagem
    assert amb.rodar("restaurante_ficha_custo", prato="strogonoff", markup=2.5).dados["preco"] == 25.0
    amb.m.plugin._contexto.configuracoes.update(metodo="markup", markup=3)
    assert amb.rodar("restaurante_ficha_custo", prato="strogonoff").dados["preco"] == 30.0
    amb.rodar("restaurante_ficha_salvar", prato="Pudim", rendimento=8, ingredientes=[
        {"nome": "leite condensado", "quantidade": 1, "unidade": "un"}])
    r = amb.rodar("restaurante_ficha_custo", prato="pudim")
    assert r.dados["sem_custo"] == ["leite condensado"] and "Faltou o custo" in r.mensagem
    assert "Pudim e Strogonoff" in amb.rodar("restaurante_ficha_custo").mensagem
    assert not amb.rodar("restaurante_ficha_custo", prato="lasanha").ok
    assert not amb.rodar("restaurante_ficha_salvar", prato="X", rendimento=2,
                         ingredientes=[{"nome": "a", "quantidade": 1, "unidade": "xícara"}]).ok


def test_baixa_no_estoque_ao_entregar(amb):
    _estoque_e_ficha(amb)
    amb.rodar("restaurante_pedido_anotar", mesa="2", itens=[{"item": "strogonoff", "quantidade": 8},
                                                           {"item": "refrigerante", "quantidade": 2}])
    r = amb.rodar("restaurante_pedido_status", pedido=1, status="entregue")
    assert "Dei baixa" in r.mensagem
    estoque = {e["nome"]: e for e in amb.m.banco.ler()["estoque"]}
    assert estoque["carne"]["quantidade"] == 3.4                # 5 - 2 * 8/10
    assert estoque["creme de leite"]["quantidade"] == 1.6
    assert estoque["arroz"]["quantidade"] == 9.2
    amb.rodar("restaurante_pedido_anotar", mesa="3", itens="10 strogonoff")
    r = amb.rodar("restaurante_pedido_status", mesa="3", status="entregue")
    assert r.dados["acabando"] == ["carne"] and "abaixo do mínimo: carne" in r.mensagem
    amb.m.plugin._contexto.configuracoes["baixa_estoque"] = False
    amb.rodar("restaurante_pedido_anotar", mesa="4", itens="1 strogonoff")
    r = amb.rodar("restaurante_pedido_status", mesa="4", status="entregue")
    assert not r.dados["baixados"]


def test_entrada_sem_quantidade_nao_cria_item(amb):
    r = amb.rodar("restaurante_estoque", acao="entrada", item="farinha")
    assert not r.ok and r.mensagem == "Quanto?"
    assert not amb.rodar("restaurante_estoque_ver", item="farinha").ok
