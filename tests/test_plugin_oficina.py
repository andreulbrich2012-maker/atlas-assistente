"""Pacote Oficina (plugins/exemplos/oficina): OS, itens, status, estoque, revisões, impressão."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("oficina", tmp_path, monkeypatch, config={"oficina": "Auto Center Zé"})


def test_manifesto():
    info = manifesto("oficina")
    assert info.para == ["mecânico", "eletricista", "técnico"] and info.exemplos
    assert not info.obrigatorio and info.permissoes == []
    assert {"oficina", "garantia", "revisao_dias"} <= {c["chave"] for c in info.configuracoes}


def test_abrir_numera_e_total(amb):
    r1 = amb.rodar("oficina_os_abrir", cliente="Carlos", item="Gol 2015 ABC1D23", defeito="barulho na suspensão")
    r2 = amb.rodar("oficina_os_abrir", cliente="Marta", item="geladeira Brastemp")
    assert r1.dados["os"] == 1 and r2.dados["os"] == 2 and "OS número 2" in r2.mensagem
    amb.rodar("oficina_os_item", os="1", tipo="servico", descricao="troca de pastilha", valor=120)
    r = amb.rodar("oficina_os_item", os="OS 1", tipo="peca", descricao="pastilha", valor=45.5, quantidade=4)
    assert r.dados["total"] == 302.0 and "R$ 302,00" in r.mensagem
    r = amb.rodar("oficina_os_listar", cliente="carlos")
    assert "Serviços R$ 120,00, peças R$ 182,00, total R$ 302,00" in r.mensagem
    r = amb.rodar("oficina_os_item", os="carlos", tipo="peca", descricao="pastilha", remover=True)
    assert r.dados["total"] == 120.0


def test_os_inexistente_e_sem_valor(amb):
    assert not amb.rodar("oficina_os_item", os="9", tipo="servico", descricao="x", valor=1).ok
    amb.rodar("oficina_os_abrir", cliente="Ana", item="moto")
    r = amb.rodar("oficina_os_item", os="ana", tipo="peca", descricao="vela")
    assert not r.ok and "Quanto custa" in r.mensagem
    assert not amb.rodar("oficina_os_abrir", cliente=" ", item="x").ok


def test_peca_do_estoque_baixa_e_avisa_minimo(amb):
    amb.rodar("oficina_estoque", acao="entrada", peca="Filtro de óleo", quantidade=3, minimo=2, preco=35)
    amb.rodar("oficina_os_abrir", cliente="Bia", item="Onix")
    r = amb.rodar("oficina_os_item", os="1", tipo="peca", descricao="filtro de oleo")
    assert r.ok and "R$ 35,00" in r.mensagem and "chegou no mínimo" in r.mensagem
    assert "Filtro de óleo (2 de mínimo 2)" in amb.rodar("oficina_estoque", acao="ver").mensagem
    assert "2 no estoque" in amb.rodar("oficina_estoque", acao="ver", peca="filtro").mensagem
    amb.rodar("oficina_estoque", acao="entrada", peca="filtro de óleo", quantidade=10)
    assert "Tudo acima do mínimo" in amb.rodar("oficina_estoque", acao="ver").mensagem
    assert not amb.rodar("oficina_estoque", acao="saida", peca="parafuso", quantidade=1).ok
    r = amb.rodar("oficina_estoque", acao="ajustar", peca="filtro", quantidade=1)
    assert "1 no estoque" in r.mensagem


def test_status_lista_e_entrega_marca_revisao(amb):
    amb.rodar("oficina_os_abrir", cliente="Carlos", item="Gol")
    amb.rodar("oficina_os_abrir", cliente="Marta", item="Uno")
    amb.rodar("oficina_os_item", os="2", tipo="servico", descricao="alinhamento", valor=80)
    r = amb.rodar("oficina_os_status", os="marta", status="pronta")
    assert "pronta" in r.mensagem and "R$ 80,00" in r.mensagem
    assert "1 de Carlos" not in amb.rodar("oficina_os_listar", status="pronta").mensagem
    assert "1 aberta e 1 pronta" in amb.rodar("oficina_os_listar").mensagem
    r = amb.rodar("oficina_os_status", os="2", status="entregue", proxima_revisao="10/12",
                  revisao_o_que="troca de óleo")
    assert "Próxima revisão quinta (10/12)" in r.mensagem
    amb.rodar("oficina_os_status", os="1", status="entregue")       # padrão: 180 dias
    r = amb.rodar("oficina_revisoes", acao="vencendo", dias=7)
    assert r.mensagem == "troca de óleo de Marta (Uno): quinta (10/12)."
    assert len(amb.rodar("oficina_revisoes", acao="vencendo", dias=200).dados) == 2
    assert not amb.rodar("oficina_os_item", os="1", tipo="servico", descricao="x", valor=1).ok
    assert not amb.rodar("oficina_os_status", os="1", status="voando").ok


def test_revisao_manual_atrasada_e_baixa(amb):
    amb.rodar("oficina_revisoes", acao="marcar", cliente="Pedro", item="ar-condicionado", o_que="limpeza", data="01/12/2026")
    r = amb.rodar("oficina_revisoes", acao="vencendo")
    assert "ATRASADA" in r.mensagem and "limpeza de Pedro" in r.mensagem
    assert amb.rodar("oficina_revisoes", acao="feita", cliente="pedro").ok
    assert "Nenhuma revisão" in amb.rodar("oficina_revisoes", acao="vencendo").mensagem
    assert not amb.rodar("oficina_revisoes", acao="marcar", cliente="X", data="quando der").ok


def test_imprimir(amb):
    amb.rodar("oficina_os_abrir", cliente="Carlos", item="Gol", defeito="não liga", telefone="41 99999-0000")
    amb.rodar("oficina_os_item", os="1", tipo="servico", descricao="diagnóstico", valor=100)
    r = amb.rodar("oficina_os_imprimir", os="1")
    texto = open(r.dados["arquivo"], encoding="utf-8").read()
    assert "# Auto Center Zé" in texto and "nº 0001" in texto and "não liga" in texto
    assert "**Total: R$ 100,00**" in texto and "90 dias" in texto and "07/12/2026" in texto
    assert "pasta ordens" in r.mensagem
