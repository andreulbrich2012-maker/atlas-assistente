"""Plugin Contas e números: calculadora segura, porcentagem, unidades, moedas e dividir."""
import pytest

from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    rede = {"offline": False, "n": 0, "t": 1000.0}

    def pedir(url):
        rede["n"] += 1
        if rede["offline"]:
            raise m_.SemInternet("x")
        par = url.rsplit("/", 1)[1]
        valores = {"USD-BRL": "5.7004", "EUR-BRL": "6.1744"}
        return {par.replace("-", ""): {"bid": valores[par]}}

    m_ = None

    def antes(m):
        nonlocal m_
        m_ = m
        monkeypatch.setattr(m, "pedir", pedir)
        monkeypatch.setattr(m, "agora", lambda: rede["t"])

    a = ligar("contas_numeros", tmp_path, monkeypatch, antes=antes)
    a.rede = rede
    yield a
    a.desligar()


def test_manifesto(amb):
    manifesto("contas_numeros")
    assert set(amb.ferramentas) == {"calcular", "porcentagem", "converter_unidade",
                                    "converter_moeda", "dividir_conta"}


@pytest.mark.parametrize("expr,esperado", [
    ("347 * 28", "Dá 9.716."), ("347 x 28", "Dá 9.716."), ("raiz(144)", "Dá 12."),
    ("2 ** 10", "Dá 1.024."), ("2^10", "Dá 1.024."), ("10 / 4", "Dá 2,5."), ("2,5 * 2", "Dá 5."),
    ("sen(30)", "Dá 0,5."), ("fatorial(5)", "Dá 120."), ("(12.5 + 3) * 4", "Dá 62."),
    ("1 / 3", "Dá 0,333333."), ("1234567.891", "Dá 1.234.567,891."),
])
def test_calcular(amb, expr, esperado):
    assert amb.rodar("calcular", expressao=expr).mensagem == esperado


@pytest.mark.parametrize("expr", ["__import__('os')", "open('x')", "9 ** 99999", "a + 1",
                                  "().__class__", "fatorial(1000)", "True + 1"])
def test_calcular_recusa_o_que_nao_e_conta(amb, expr):
    assert not amb.rodar("calcular", expressao=expr).ok


def test_numero_gigante_nao_quebra(amb):
    r = amb.rodar("calcular", expressao="9 ** 999 * 9 ** 999")
    assert not r.ok and "grande demais" in r.mensagem


def test_divisao_por_zero(amb):
    assert amb.rodar("calcular", expressao="5/0").mensagem == "Não dá para dividir por zero."


def test_porcentagem(amb):
    r = amb.rodar("porcentagem", tipo="desconto", valor=250, porcento=15, dinheiro=True)
    assert r.mensagem == "Com 15% de desconto fica R$ 212,50 (desconto de R$ 37,50)."
    assert amb.rodar("porcentagem", tipo="de", valor=200, porcento=15).mensagem == "15% de 200 é 30."
    assert amb.rodar("porcentagem", tipo="quanto_e", valor=30, valor2=200).mensagem == \
        "30 é 15% de 200."
    assert amb.rodar("porcentagem", tipo="variacao", valor=200, valor2=230).mensagem == "Subiu 15%."
    assert amb.rodar("porcentagem", tipo="variacao", valor=200, valor2=150).mensagem == "Caiu 25%."
    assert not amb.rodar("porcentagem", tipo="de", valor=200).ok
    r = amb.rodar("porcentagem", tipo="variacao", valor=200)          # sem o valor final
    assert not r.ok and r.mensagem == "Faltou o valor final."
    assert amb.rodar("porcentagem", tipo="variacao", valor=200, valor2=0).mensagem == "Caiu 100%."


def test_unidades(amb):
    assert amb.rodar("converter_unidade", valor=26, de="milha", para="km").mensagem == \
        "26 milhas são 41,84 quilômetros."
    assert amb.rodar("converter_unidade", valor=350, de="f", para="c").mensagem == \
        "350 graus Fahrenheit são 176,67 graus Celsius."
    assert amb.rodar("converter_unidade", valor=2, de="xicara", para="ml").mensagem == \
        "2 xícaras são 480 mililitros."
    assert not amb.rodar("converter_unidade", valor=2, de="kg", para="km").ok
    assert not amb.rodar("converter_unidade", valor=2, de="kg", para="c").ok


def test_moedas_com_cache_e_sem_internet(amb):
    r = amb.rodar("converter_moeda", valor=50, de="USD")
    assert r.mensagem == "50 dólares dá R$ 285,02."
    r = amb.rodar("converter_moeda", valor=200, de="BRL", para="EUR")
    assert r.mensagem == "R$ 200,00 dá 32,39 euros."
    n = amb.rede["n"]
    amb.rodar("converter_moeda", valor=1, de="USD")
    assert amb.rede["n"] == n                              # cache de 10 min
    amb.rede["offline"], amb.rede["t"] = True, 1000.0 + 5 * 3600
    r = amb.rodar("converter_moeda", valor=10, de="USD")
    assert r.ok and "5 horas atrás, estou sem internet" in r.mensagem
    amb.rede["t"] = 1000.0 + 30 * 60                       # meia hora: não "0 horas"
    r = amb.rodar("converter_moeda", valor=10, de="USD")
    assert "cotação de 30 minutos atrás" in r.mensagem, r.mensagem
    assert not amb.rodar("converter_moeda", valor=10, de="JPY").ok


def test_dividir_conta(amb):
    r = amb.rodar("dividir_conta", total=186, pessoas=4, taxa_servico=10)
    assert r.mensagem == "Fica R$ 51,15 para cada um. Com a taxa, o total é R$ 204,60."
    r = amb.rodar("dividir_conta", total=100, pessoas=3)
    assert r.mensagem == "Fica R$ 33,33 para cada um. Sobra 1 centavo: alguém paga um " \
                         "pouquinho a mais."
