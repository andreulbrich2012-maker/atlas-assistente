"""Plugin oficial Contas da casa (plugins/exemplos/contas_casa), sem rede."""
import sys
from datetime import datetime
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                   # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402

EXEMPLOS = RAIZ / "plugins" / "exemplos"
NOME = "contas_casa"


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(mod, "_usuario", lambda: {"nome": "Lia", "cidade": ""})
    ilha, voz = [], []
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]),
                         pasta_plugins=tmp_path / "plugins", pasta_dados=tmp_path / "dados",
                         mostrar=lambda t: ilha.append(t) or True, pastas_oficiais=[EXEMPLOS])
    car.avisar_voz = voz.append
    assert car.ligar(NOME, aceitar_permissoes=True).ok, car.plugins[NOME].erro
    m = sys.modules[f"atlas_plugins_{NOME}.principal"]

    class A:
        pass
    a = A()
    a.agora = datetime(2026, 11, 3, 10, 0)
    monkeypatch.setattr(m, "_agora", lambda: a.agora)
    a.car, a.m, a.ilha, a.voz = car, m, ilha, voz
    a.rodar = lambda _f, **kw: car.registro.ferramentas[_f].funcao(**kw)
    yield a
    for info in car.plugins.values():
        if info.estado == mod.LIGADO:
            car._desligar(info)


def test_manifesto():
    info = mod.ler_manifesto(EXEMPLOS / NOME, oficial=True)
    assert info.estado != mod.QUEBRADO, info.erro
    assert not info.obrigatorio and "familia" in info.para and info.permissoes == []


def test_nomes_e_valores(amb):
    m = amb.m
    assert m.chave_da_conta("a conta de energia elétrica") == "luz"
    assert m.chave_da_conta("boleto da Sabesp") == "agua"
    assert m.chave_da_conta("Wi-Fi") != "" and m.chave_da_conta("fibra") == "internet"
    assert m._valor("182,50") == 182.5 and m._valor("1.234") == 1234 and m._valor(99.9) == 99.9
    assert m.reais(1234.5) == "R$ 1.234,50" and m.reais(180) == "R$ 180"


def test_registrar_comparar_e_pagar(amb):
    r = amb.rodar("registrar_conta", conta="luz", valor=160, vencimento="10")
    assert r.ok and "vence dia 10/11" in r.mensagem
    amb.agora = datetime(2026, 12, 2, 10, 0)
    r = amb.rodar("registrar_conta", conta="conta de luz", valor="182,50")   # lembra o dia 10
    assert "vence dia 10/12" in r.mensagem and "Subiu 14%" in r.mensagem and "R$ 22,50 a mais" in r.mensagem
    r = amb.rodar("quanto_subiu_conta", conta="energia")
    assert "R$ 182,50" in r.mensagem and r.dados["anterior"] == 160
    amb.rodar("registrar_conta", conta="internet", valor=99.9, vencimento="2026-12-05")
    r = amb.rodar("contas_a_pagar")
    assert r.mensagem.startswith("luz, R$ 160, atrasada 22 dias")       # novembro em aberto
    assert r.mensagem.index("internet") < r.mensagem.index("luz, R$ 182")      # vence antes
    assert amb.rodar("marcar_conta_paga", conta="luz", mes="2026-11").ok
    assert amb.rodar("marcar_conta_paga", conta="luz").ok
    assert "luz" not in amb.rodar("contas_a_pagar").mensagem
    r = amb.rodar("resumo_contas_do_mes")
    assert "R$ 282,40 em 2 contas" in r.mensagem and "falta R$ 99,90" in r.mensagem


def test_aviso_antes_e_conta_sem_valor(amb):
    amb.rodar("registrar_conta", conta="água", valor=80, vencimento="15")
    amb.rodar("marcar_conta_paga", conta="agua")
    amb.agora = datetime(2026, 12, 13, 8, 0)
    amb.m.checar_aviso()
    assert amb.voz == []                                     # antes das 9h
    amb.agora = datetime(2026, 12, 13, 9, 30)
    amb.m.checar_aviso()
    amb.m.checar_aviso()
    assert amb.voz == ["A conta de água vence em 2 dias."]    # dezembro ainda sem valor
    assert "valor ainda não anotado" in amb.rodar("contas_a_pagar").mensagem


def test_esquecer_pede_confirmacao(amb):
    amb.rodar("registrar_conta", conta="gás", valor=120, vencimento="20")
    assert amb.car.registro.ferramentas["esquecer_conta"].nivel.value == "confirma"
    assert amb.rodar("esquecer_conta", conta="gas").ok
    assert "Ainda não tem" in amb.rodar("contas_a_pagar").mensagem
    r = amb.rodar("quanto_subiu_conta", conta="gás")              # gás é masculino
    assert r.mensagem == "Não tenho a conta de gás anotada."
    amb.rodar("registrar_conta", conta="aluguel", valor=1500, vencimento="5")
    r = amb.rodar("quanto_subiu_conta", conta="aluguel")
    assert r.mensagem.startswith("A conta de aluguel veio R$ 1.500.")
