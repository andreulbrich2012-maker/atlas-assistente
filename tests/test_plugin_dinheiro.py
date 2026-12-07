"""Plugin Dinheiro: gastos, pagamentos com aviso e cotações (sem rede)."""
from datetime import date, datetime

import pytest

from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = {"agora": datetime(2026, 12, 6, 10, 0), "offline": False}

    def pedir(url):
        if s["offline"]:
            raise m_.SemInternet("x")
        return {"USDBRL": {"bid": "5.7004", "pctChange": "-0.0526"},
                "EURBRL": {"bid": "6.1744", "pctChange": "0.1947"},
                "BTCBRL": {"bid": "512345.5", "pctChange": "-2.31"}}

    m_ = None

    def antes(m):
        nonlocal m_
        m_ = m
        monkeypatch.setattr(m, "agora", lambda: s["agora"])
        monkeypatch.setattr(m, "pedir", pedir)
        m._parar.set()                                   # sem thread de aviso no teste

    a = ligar("dinheiro", tmp_path, monkeypatch, antes=antes)
    a.s = s
    yield a
    a.desligar()


def test_manifesto_sem_nome_repetido_com_contas_da_casa(amb):
    manifesto("dinheiro")
    nomes = set(amb.ferramentas)
    assert nomes == {"anotar_gasto", "gastos_do_mes", "apagar_gasto", "anotar_pagamento",
                     "pagamentos_pendentes", "marcar_pago", "ver_cotacoes"}
    assert "contas_a_pagar" not in nomes and "quanto_gastei" not in nomes


def test_gastos_e_limite(amb):
    amb.configurar(limite_mes=100)
    assert amb.rodar("anotar_gasto", valor=35, categoria="comida", descricao="lanche").mensagem \
        == "Anotei R$ 35,00 em comida. No mês: R$ 35,00."
    r = amb.rodar("anotar_gasto", valor=50, categoria="jogos", descricao="skin")
    assert r.mensagem.endswith("Já foi 85% do limite; sobram R$ 15,00.")
    r = amb.rodar("anotar_gasto", valor=20, categoria="comida", descricao="sorvete")
    assert r.mensagem.endswith("Passou do limite de R$ 100,00.")
    amb.rodar("anotar_gasto", valor=10, categoria="comida", data="2026-11-30")
    r = amb.rodar("gastos_do_mes")
    assert r.mensagem == ("Este mês: R$ 105,00. Mais em comida R$ 55,00, jogos R$ 50,00. "
                          "Passou R$ 5,00 do limite.")
    r = amb.rodar("gastos_do_mes", categoria="comida")
    assert r.mensagem.startswith("Comida este mês: R$ 55,00 em 2 gastos. Maiores: R$ 35,00 lanche")
    assert amb.rodar("gastos_do_mes", mes="2026-11").mensagem.startswith("Novembro: R$ 10,00")
    assert amb.rodar("apagar_gasto", descricao="skin").ok
    assert "R$ 55,00" in amb.rodar("gastos_do_mes").mensagem


def test_pagamentos_parcelas_e_aviso(amb):
    r = amb.rodar("anotar_pagamento", nome="fatura do cartão", valor=420, vencimento="7")
    assert r.mensagem == "Anotei fatura do cartão de R$ 420,00: vence amanhã. Aviso um dia antes."
    amb.rodar("anotar_pagamento", nome="parcela do celular", valor=150, vencimento="2026-12-20",
              parcelas=3)
    r = amb.rodar("pagamentos_pendentes")
    assert r.mensagem.startswith("fatura do cartão R$ 420,00, vence amanhã; parcela do celular")
    assert "Total nos próximos 30 dias: R$ 570,00." in r.mensagem
    assert amb.m.conferir_vencimentos() == ["fatura do cartão de R$ 420,00 vence amanhã"]
    assert amb.voz[-1].startswith("Lembrete de pagamento: fatura")
    assert amb.m.conferir_vencimentos() == []                  # uma vez por dia
    r = amb.rodar("marcar_pago", nome="celular", anotar_como_gasto=True)
    assert r.mensagem.startswith("Marquei parcela do celular")
    assert "O próximo vence 20/01. Faltam 2 parcelas." in r.mensagem
    assert "R$ 150,00" in amb.rodar("gastos_do_mes").mensagem
    assert amb.rodar("marcar_pago", nome="fatura").mensagem == "Marquei fatura do cartão como pago."
    assert not amb.rodar("marcar_pago", nome="aluguel").ok


def test_mensal_dia_31_volta_a_31_depois_de_fevereiro(amb):
    amb.rodar("anotar_pagamento", nome="aluguel", valor=900, vencimento="31", mensal=True)
    vencimentos = []
    for _ in range(3):                                        # dez -> jan -> fev -> mar
        amb.rodar("marcar_pago", nome="aluguel")
        vencimentos.append(amb.m._ler("pagamentos")[0]["vencimento"])
    assert vencimentos == ["2027-01-31", "2027-02-28", "2027-03-31"]


def test_ultima_parcela_no_singular(amb):
    amb.rodar("anotar_pagamento", nome="parcela da TV", valor=100, vencimento="2026-12-20",
              parcelas=2)
    assert amb.rodar("marcar_pago", nome="TV").mensagem.endswith("Falta 1 parcela.")


def test_vencimento_dia_que_ja_passou_vai_para_o_mes_que_vem(amb):
    assert amb.m._vencimento("3") == date(2027, 1, 3)
    assert amb.m._vencimento("31") == date(2026, 12, 31)


def test_cotacoes(amb):
    r = amb.rodar("ver_cotacoes")
    assert r.mensagem == ("Dólar R$ 5,70 (caiu 0,1% hoje); Euro R$ 6,17 (subiu 0,2% hoje).")
    r = amb.rodar("ver_cotacoes", moedas=["BTC"])
    assert r.mensagem == "Bitcoin R$ 512.345,50 (caiu 2,3% hoje)."
    amb.s["offline"] = True
    assert not amb.rodar("ver_cotacoes").ok
