"""Pacote Personal (plugins/exemplos/personal): alunos, treinos, avaliação, aulas, mensalidades."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("personal", tmp_path, monkeypatch)


def test_manifesto():
    info = manifesto("personal")
    assert info.para == ["personal trainer", "academia"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == [] and "avaliação médica" in info.descricao
    assert {"duracao_aula", "intervalo"} <= {c["chave"] for c in info.configuracoes}


def test_cadastro_e_atualizacao(amb):
    r = amb.rodar("personal_aluno", nome="Júlia", objetivo="hipertrofia", mensalidade=250, dia_vencimento=10)
    assert r.mensagem == "Cadastrei Júlia, objetivo hipertrofia, mensalidade de R$ 250,00 todo dia 10."
    r = amb.rodar("personal_aluno", nome="julia", objetivo="emagrecimento")
    assert r.mensagem.startswith("Atualizei Júlia, objetivo emagrecimento")
    assert not amb.rodar("personal_aluno", nome=" ").ok


def test_treinos_e_rodizio(amb):
    amb.rodar("personal_aluno", nome="Marcos")
    assert not amb.rodar("personal_treino_hoje", aluno="Marcos").ok
    r = amb.rodar("personal_treino_montar", aluno="marcos", letra="A", exercicios=[
        {"nome": "Supino reto", "series": 4, "repeticoes": "10", "carga": "40 kg"},
        {"nome": "Prancha", "series": 3, "repeticoes": "30 segundos"}])
    assert "Treino A de Marcos com 2 exercícios" in r.mensagem
    amb.rodar("personal_treino_montar", aluno="marcos", letra="treino b",
              exercicios=[{"nome": "Agachamento", "series": 4, "repeticoes": "12", "carga": "60 kg"}])
    r = amb.rodar("personal_treino_hoje", aluno="Marcos")
    assert r.mensagem.startswith("Hoje Marcos faz o treino A: Supino reto 4 séries de 10 com 40 kg; Prancha 3 séries de 30 segundos.")
    r = amb.rodar("personal_treino_hoje", aluno="Marcos", concluido=True)
    assert "O próximo é o B" in r.mensagem
    assert amb.rodar("personal_treino_hoje", aluno="Marcos").dados["letra"] == "B"
    amb.rodar("personal_treino_hoje", aluno="Marcos", concluido=True)
    assert amb.rodar("personal_treino_hoje", aluno="Marcos").dados["letra"] == "A"
    assert not amb.rodar("personal_treino_hoje", aluno="Marcos", letra="C").ok
    assert not amb.rodar("personal_treino_montar", aluno="Marcos", letra="Z", exercicios=[{"nome": "x"}]).ok
    assert not amb.rodar("personal_treino_montar", aluno="Ninguém", letra="A", exercicios=[{"nome": "x"}]).ok


def test_avaliacao_imc_rcq_e_evolucao(amb):
    amb.rodar("personal_aluno", nome="Marcos", sexo="masculino")
    r = amb.rodar("personal_avaliacao", aluno="Marcos", peso=82, altura=178, cintura=92, quadril=100)
    assert r.dados["imc"] == 25.9 and r.dados["rcq"] == 0.92
    assert r.mensagem == "Marcos: IMC 25,9, sobrepeso, relação cintura-quadril 0,92, risco aumentado."
    r = amb.rodar("personal_avaliacao", aluno="Marcos", peso=79.5, cintura=88, quadril=100)
    assert r.dados["imc"] == 25.1 and "peso caiu 2,5 quilos, cintura caiu 4 centímetros, quadril igual" in r.mensagem
    assert "dentro do recomendado" in r.mensagem
    r = amb.rodar("personal_avaliacao", aluno="Marcos")
    assert r.mensagem.startswith("Última avaliação de Marcos, hoje: IMC 25,1")
    assert not amb.rodar("personal_avaliacao", aluno="Marcos", peso=80, altura=7).ok
    assert amb.m.faixa_imc(17) == "abaixo do peso" and amb.m.faixa_imc(41) == "obesidade grau 3"


def test_aulas_conflito_e_desmarcar(amb):
    amb.rodar("personal_aluno", nome="Júlia")
    r = amb.rodar("personal_aula", acao="marcar", aluno="julia", data="quinta", hora="7h")
    assert r.mensagem == "Aula com Júlia marcada quinta (10/12) às 7h."
    r = amb.rodar("personal_aula", acao="marcar", aluno="Pedro", data="10/12", hora="7:30")
    assert not r.ok and "Bate com a aula de Júlia às 7h" in r.mensagem
    assert amb.rodar("personal_aula", acao="marcar", aluno="Pedro", data="10/12", hora="8h").ok
    amb.m.plugin._contexto.configuracoes["intervalo"] = 15
    assert not amb.rodar("personal_aula", acao="marcar", aluno="Ana", data="10/12", hora="9h").ok
    assert amb.rodar("personal_aula", acao="marcar", aluno="Ana", data="10/12", hora="9:15").ok
    r = amb.rodar("personal_aula", acao="ver", data="quinta")
    assert r.mensagem == "Quinta (10/12): 7h Júlia; 8h Pedro; 9h15 Ana."
    assert amb.car.registro.ferramentas["personal_aula_desmarcar"].nivel == "confirma"
    assert amb.rodar("personal_aula_desmarcar", aluno="pedro", data="10/12").ok
    assert "Pedro" not in amb.rodar("personal_aula", acao="ver", data="10/12").mensagem
    assert not amb.rodar("personal_aula_desmarcar", aluno="pedro", data="10/12").ok


def test_mensalidades(amb):
    amb.rodar("personal_aluno", nome="Júlia", mensalidade=250, dia_vencimento=5)
    amb.rodar("personal_aluno", nome="Marcos", mensalidade=200, dia_vencimento=10)
    with amb.m.banco.mudar() as d:
        d["alunos"][0]["cadastro"] = "2026-10-01"
    r = amb.rodar("personal_mensalidade", acao="ver")
    assert r.mensagem == "Atrasados: Júlia (3 meses, R$ 750,00). Total R$ 750,00."
    r = amb.rodar("personal_mensalidade", acao="pagar", aluno="julia")
    assert r.dados["mes"] == "2026-10" and "Ainda deve novembro e dezembro" in r.mensagem
    amb.rodar("personal_mensalidade", acao="pagar", aluno="julia", mes="novembro")
    amb.rodar("personal_mensalidade", acao="pagar", aluno="julia", mes="12/2026")
    assert "em dia" in amb.rodar("personal_mensalidade", acao="ver", aluno="julia").mensagem
    assert amb.rodar("personal_mensalidade", acao="ver").mensagem == "Ninguém com mensalidade atrasada."
    assert not amb.rodar("personal_mensalidade", acao="pagar", aluno="Zé").ok
