"""Plugin oficial "professor": contas exatas passo a passo, exercícios e o jeito de explicar."""
import random

import pytest

from ambiente_plugins_estudante import Ambiente


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = Ambiente("professor", tmp_path, monkeypatch)
    yield a
    a.fechar()


@pytest.fixture
def mat(amb):
    import sys
    from plugins import carregador as mod
    return sys.modules[f"{mod._pacote('professor')}.matematica"]


def test_manifesto(amb):
    assert amb.resultado_ligar.ok, amb.resultado_ligar.mensagem
    i = amb.info
    assert i.oficial and not i.obrigatorio and i.para == ["estudante"] and i.permissoes == []
    assert set(i.ferramentas) == {"resolver_matematica", "exercicio_de_matematica", "conferir_exercicio"}
    assert {c["chave"] for c in i.configuracoes} == {"ano", "jeito"}


@pytest.mark.parametrize("conta,resposta", [
    ("2x + 3 = 11", "x = 4"),
    ("x² - 5x + 6 = 0", "x = 3 ou x = 2"),
    ("3(x+1) = 2x + 7", "x = 4"),
    ("x^2 + 1 = 0", "não tem solução real"),
    ("x² = -4x - 4", "x = -2 (raiz dupla)"),
    ("3/4 + 1/6", "11/12 (mais ou menos 0,917)"),
    ("0,1 + 0,2", "0,3"),
    ("15% de 80", "12"),
    ("mmc 12 e 18", "36"),
    ("mdc 12 18", "6"),
    ("raiz de 49", "7"),
    ("2 elevado a 10", "1024"),
    ("3/4 de 20", "15"),
    ("2 está para 6 assim como 5 está para x", "x = 15"),
])
def test_contas_exatas(mat, conta, resposta):
    r = mat.resolver(conta)
    assert r["ok"], r
    assert r["resposta"] == resposta
    assert r["passos"]


@pytest.mark.parametrize("conta", ["1/0", "__import__('os').system('ls')", "x + y = 2", "",
                                   "2 ** 999999", "abc"])
def test_conta_estranha_nao_quebra(mat, conta):
    r = mat.resolver(conta)
    assert not r["ok"] and r["erro"]


def test_ferramenta_mostra_passos_e_guia(amb):
    r = amb.usar("resolver_matematica", conta="2x + 3 = 11")
    assert r.ok and "x = 4" in r.mensagem and "primeiro passo" in r.mensagem
    assert "Resposta: x = 4" in amb.mostrados[-1]
    amb.configurar(jeito="direto")
    r = amb.usar("resolver_matematica", conta="2x + 3 = 11")
    assert "primeiro passo" not in r.mensagem


def test_exercicio_e_conferir(amb, mat):
    amb.modulo._sorte.seed(7)
    for tipo in mat.TIPOS_EXERCICIO:
        e = mat.exercicio(tipo, random.Random(1))
        r = mat.resolver(e["enunciado"].replace("MMC de", "mmc").replace(" e ", " "))
        assert r["ok"], e
        assert mat.conferir(" e ".join(e["respostas"]), e["respostas"]), e
    r = amb.usar("exercicio_de_matematica", tipo="equacao1")
    assert r.ok and "equação do 1º grau" in r.mensagem
    certas = amb.plugin.config.ler("exercicio")["respostas"]
    r = amb.usar("conferir_exercicio", resposta="deu 999")
    assert "Não é isso" in r.mensagem and "Dica" in r.mensagem
    r = amb.usar("conferir_exercicio", resposta=f"x = {certas[0]}")
    assert r.mensagem.startswith("Acertou!") and "1 acertos, 1 erros" in r.mensagem
    assert not amb.usar("conferir_exercicio", resposta="4").ok        # nada esperando


def test_conferir_por_extenso(mat):
    assert mat.conferir("dois e três", ["2", "3"])
    assert mat.conferir("menos três", ["-3"])
    assert mat.conferir("2,5", ["5/2"])
    assert mat.conferir("deu trinta e seis", ["36"]) and mat.conferir("menos vinte e cinco", ["-25"])
    assert not mat.conferir("5", ["4"])


def test_filtro_do_prompt_segue_as_configuracoes(amb):
    filtro = amb.plugin.filtros["prompt"][0]
    t = filtro("BASE")
    assert t.startswith("BASE") and "6º ao 9º ano" in t and "resolver_matematica" in t
    amb.configurar(ano="medio")
    assert "ensino médio" in filtro("BASE")
