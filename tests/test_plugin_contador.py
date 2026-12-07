"""Pacote Contador (plugins/exemplos/contador): calendário, clientes, checklist, notas, MEI."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("contador", tmp_path, monkeypatch)


def test_manifesto():
    info = manifesto("contador")
    assert info.para == ["contador"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    assert {"limite_mei", "feriados_locais"} <= {c["chave"] for c in info.configuracoes}


def test_obrigacoes_do_arquivo(amb):
    nomes = {o["nome"] for o in amb.m.obrigacoes()}
    assert {"DAS do Simples", "FGTS Digital", "DCTFWeb", "DASN-SIMEI"} <= nomes


def test_calendario_dezembro_prorroga_e_antecipa(amb):
    r = amb.rodar("contador_calendario")
    v = {i["obrigacao"]: i["vencimento"] for i in r.dados}
    assert v["DAS do Simples"] == "2026-12-21"        # 20/12 é domingo: prorroga
    assert v["FGTS Digital"] == "2026-12-18"          # antecipa para sexta
    assert v["13º salário, 2ª parcela"] == "2026-12-18"
    assert v["DCTFWeb"] == "2026-12-15"
    assert v["Salários"] == "2026-12-07"              # 5º dia útil
    assert "DASN-SIMEI" not in v and "Confira na Receita" in r.mensagem
    r = amb.rodar("contador_calendario", mes="maio", regime="mei")
    v = {i["obrigacao"]: i["vencimento"] for i in r.dados}
    assert v["DASN-SIMEI"] == "2027-05-31" and "DAS do Simples" not in v
    assert not amb.rodar("contador_calendario", mes="no dia de são nunca").ok


def test_feriado_local_e_ler_mes(amb):
    amb.m.plugin._contexto.configuracoes["feriados_locais"] = "21/12"
    r = amb.rodar("contador_calendario", mes="12/2026", regime="simples")
    assert {i["obrigacao"]: i["vencimento"] for i in r.dados}["DAS do Simples"] == "2026-12-22"
    assert amb.m.ler_mes("próximo mês") == (2027, 1)
    assert amb.m.ler_mes("2027-03") == (2027, 3)
    assert amb.m.ler_mes("novembro") == (2026, 11)
    assert amb.m.ler_mes("13/2026") is None


def test_clientes_checklist_e_entregue(amb):
    r = amb.rodar("contador_cliente", nome="Padaria Central", regime="simples", funcionarios=True)
    assert "Cadastrei Padaria Central, Simples Nacional, com funcionários" in r.mensagem
    assert "FGTS Digital" in r.mensagem
    amb.rodar("contador_cliente", nome="João MEI", regime="mei")
    assert not amb.rodar("contador_cliente", nome="X", regime="autônomo").ok
    r = amb.rodar("contador_cliente", nome="Escritório Y", regime="presumido")   # nada todo mês
    assert r.mensagem == "Cadastrei Escritório Y, Lucro Presumido.", r.mensagem

    r = amb.rodar("contador_checklist")
    assert r.dados["total"] == 7 and r.dados["entregues"] == 0     # padaria 6 + MEI 1
    assert "Salários do Padaria Central (dia 07)" in r.mensagem

    assert amb.rodar("contador_entregue", cliente="padaria", obrigacao="das").ok
    assert amb.rodar("contador_entregue", cliente="padaria", obrigacao="fgts").ok
    r = amb.rodar("contador_entregue", cliente="joão", obrigacao="FGTS")
    assert not r.ok and "DAS-MEI" in r.mensagem                  # MEI sem funcionário
    r = amb.rodar("contador_checklist", cliente="padaria")
    assert "2 de 6 entregues" in r.mensagem and "FGTS" not in r.mensagem
    amb.rodar("contador_entregue", cliente="padaria", obrigacao="das", desfazer=True)
    assert "1 de 6" in amb.rodar("contador_checklist", cliente="padaria").mensagem
    assert not amb.rodar("contador_checklist", cliente="ninguém").ok


def test_checklist_atrasado(amb, monkeypatch):
    from datetime import datetime
    amb.rodar("contador_cliente", nome="Loja", regime="presumido", funcionarios=True)
    monkeypatch.setattr(amb.base, "agora", lambda: datetime(2026, 12, 16, 9, 0))
    r = amb.rodar("contador_checklist")
    assert "Salários do Loja (ATRASADO dia 07)" in r.mensagem


def test_notas_e_limite_mei(amb):
    amb.rodar("contador_cliente", nome="João MEI", regime="mei")
    amb.rodar("contador_cliente", nome="Padaria", regime="simples")
    assert not amb.rodar("contador_nota_fiscal", cliente="Maria", valor=10).ok
    r = amb.rodar("contador_nota_fiscal", cliente="joão", valor=60000, data="10/11/2026")
    assert "Atenção" not in r.mensagem
    r = amb.rodar("contador_nota_fiscal", cliente="joão", valor=5000)
    assert "No mês, R$ 5.000,00; no ano, R$ 65.000,00" in r.mensagem
    assert "80% do limite" in r.mensagem and "Faltam R$ 16.000,00" in r.mensagem
    assert [t for t in amb.ilha if t.startswith("⚠️ MEI")] == ["⚠️ MEI João MEI: 80% do limite"]
    r = amb.rodar("contador_nota_fiscal", cliente="joão", valor=20000)
    assert "passou do limite" in r.mensagem
    amb.m.plugin._contexto.configuracoes["limite_mei"] = 200000
    assert "Atenção" not in amb.rodar("contador_nota_fiscal", cliente="joão", valor=1).mensagem
    # Simples não tem alerta de MEI
    assert "Atenção" not in amb.rodar("contador_nota_fiscal", cliente="padaria", valor=90000).mensagem

    r = amb.rodar("contador_faturamento")
    assert "Padaria R$ 90.000,00; João MEI R$ 25.001,00" in r.mensagem and "Total R$ 115.001,00" in r.mensagem
    r = amb.rodar("contador_faturamento", cliente="joão", mes="novembro")
    assert "João MEI R$ 60.000,00" in r.mensagem
    r = amb.rodar("contador_faturamento", cliente="joão", ano_inteiro=True)
    assert r.dados["João MEI"] == 85001
    assert "Nenhuma nota" in amb.rodar("contador_faturamento", mes="janeiro").mensagem
