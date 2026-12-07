"""Pacote Vendas (plugins/exemplos/vendas): clientes, retornos, vendas, meta e orçamentos."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("vendas", tmp_path, monkeypatch, config={"meta_mensal": 10000})


def test_manifesto():
    info = manifesto("vendas")
    assert info.para == ["vendedor", "pequeno negócio"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    assert {"meta_mensal", "dias_trabalho", "validade_orcamento"} <= {c["chave"] for c in info.configuracoes}


def test_venda_e_meta_por_dia_util(amb):
    amb.rodar("vendas_registrar", valor=400, cliente="Maria Souza", data="hoje")
    amb.rodar("vendas_registrar", valor="600,00", data="01/12")
    amb.rodar("vendas_registrar", valor=999, data="30/11")                # mês passado
    r = amb.rodar("vendas_meta")
    # dezembro/2026 a partir de seg 07: 18 dias úteis (25/12 é Natal) -> 9000 / 18
    assert r.dados["vendido"] == 1000 and r.dados["dias_restantes"] == 18 and r.dados["por_dia"] == 500
    assert "Faltam R$ 9.000,00" in r.mensagem and "R$ 500,00 por dia" in r.mensagem
    assert "ticket médio de R$ 500,00" in r.mensagem
    amb.m.plugin._contexto.configuracoes["dias_trabalho"] = "seg_sab"
    assert amb.rodar("vendas_meta").dados["dias_restantes"] == 21
    assert "batida" in amb.rodar("vendas_meta", meta=800).mensagem
    assert not amb.rodar("vendas_registrar", valor=0).ok


def test_sem_meta(amb):
    amb.m.plugin._contexto.configuracoes["meta_mensal"] = 0
    assert "não tem meta" in amb.rodar("vendas_meta").mensagem


def test_retornos_hoje_atrasados_e_baixa(amb):
    amb.rodar("vendas_retorno", cliente="Carlos", data="04/12", assunto="sofá")
    amb.rodar("vendas_retorno", cliente="Dona Rita", data="hoje", assunto="proposta")
    amb.rodar("vendas_retorno", cliente="Zé", data="quinta")
    r = amb.rodar("vendas_retornos")
    assert r.dados == ["Carlos", "Dona Rita"] and "ATRASADO" in r.mensagem
    assert "Zé" in amb.rodar("vendas_retornos", dias=7).mensagem
    r = amb.rodar("vendas_retorno", cliente="carlos", feito=True, data="15/12", assunto="entrega")
    assert "Baixa em 1 retorno de Carlos" in r.mensagem and "15/12/2026" in r.mensagem
    assert amb.rodar("vendas_retornos").dados == ["Dona Rita"]
    assert not amb.rodar("vendas_retorno", cliente="Carlos").ok             # sem data


def test_aviso_do_dia_uma_vez(amb):
    amb.rodar("vendas_retorno", cliente="Ana", data="hoje")
    amb.m.aviso_do_dia()
    amb.m.aviso_do_dia()
    assert [t for t in amb.ilha if t.startswith("📞")] == ["📞 Retornos de hoje: Ana"]


def test_orcamento_numerado_desconto_e_aceite(amb):
    itens = [{"descricao": "Caixa de pão", "quantidade": 10, "valor_unitario": 25},
             {"descricao": "Entrega", "valor_unitario": 30}]
    r = amb.rodar("vendas_orcamento", cliente="Padaria Sol", itens=itens, desconto_porcentagem=5)
    assert r.ok and r.dados["numero"] == "2026-001" and r.dados["subtotal"] == 280
    assert r.dados["desconto"] == 14 and r.dados["total"] == 266
    assert "R$ 266,00" in r.mensagem and "segunda, 14/12/2026" in r.mensagem
    texto = open(r.dados["arquivo"], encoding="utf-8").read()
    assert "Orçamento nº 2026-001" in texto and "| Caixa de pão | 10 | R$ 25,00 | R$ 250,00 |" in texto
    assert "-R$ 14,00" in texto
    r2 = amb.rodar("vendas_orcamento", cliente="Bar do Zé", itens=[{"descricao": "x", "valor_unitario": 10}],
                   desconto_reais=2, validade_dias=1)
    assert r2.dados["numero"] == "2026-002" and r2.dados["total"] == 8
    r = amb.rodar("vendas_orcamento_aceito", cliente="padaria sol")
    assert r.ok and "R$ 266,00" in r.mensagem
    assert amb.rodar("vendas_meta").dados["vendido"] == 266
    assert not amb.rodar("vendas_orcamento_aceito", numero="2026-001").ok       # já aceito
    assert amb.rodar("vendas_orcamento_aceito", numero="2").ok
    ficha = amb.rodar("vendas_cliente", cliente="Padaria Sol")
    assert "1 compra, R$ 266,00" in ficha.mensagem


def test_orcamento_erros(amb):
    assert not amb.rodar("vendas_orcamento", cliente="A", itens=[]).ok
    assert not amb.rodar("vendas_orcamento", cliente="A",
                         itens=[{"descricao": "x", "valor_unitario": 10}], desconto_reais=50).ok
    assert not amb.rodar("vendas_orcamento", cliente="A",
                         itens=[{"descricao": "x", "quantidade": -1, "valor_unitario": 10}]).ok


def test_cliente_anotacao_e_nome_parecido(amb):
    amb.rodar("vendas_cliente", cliente="Maria Souza", anotacao="Gosta de sofá retrátil")
    r = amb.rodar("vendas_cliente", cliente="maria")
    assert "Maria Souza" in r.mensagem and "sofá retrátil" in r.mensagem and "ainda não comprou" in r.mensagem
    assert not amb.rodar("vendas_cliente", cliente="Joaquim").ok


def test_valor_com_ponto_de_milhar(amb):
    v = amb.m._valor
    assert [v("1.200"), v("R$ 1.200,50"), v("12.500.000"), v("3.5"), v("350"), v("abc")] == \
        [1200.0, 1200.5, 12500000.0, 3.5, 350.0, None]
