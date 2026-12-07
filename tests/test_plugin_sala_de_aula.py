"""Pacote Professor (plugins/exemplos/sala_de_aula): turmas, chamada, notas, correção, planos."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("sala_de_aula", tmp_path, monkeypatch)


@pytest.fixture
def turma(amb):
    r = amb.rodar("sala_turma", turma="7º A", alunos=["Ana Clara", "Ana Paula", "João", "Pedro", "Júlia"])
    assert r.ok and r.dados["alunos"] == 5
    return amb


def test_manifesto():
    info = manifesto("sala_de_aula")
    assert info.para == ["professor"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    chaves = {c["chave"] for c in info.configuracoes}
    assert {"frequencia_minima", "media_minima", "nota_maxima"} <= chaves


def test_turma_juntar_tirar_e_turmas_parecidas(turma):
    r = turma.rodar("sala_turma", turma="sétimo ano A", alunos=["Bruno", "joão"], remover=["Pedro"])
    assert "Turma 7º A com 5 alunos" in r.mensagem and "Entraram 1" in r.mensagem and "Pedro" in r.mensagem
    r = turma.rodar("sala_turma", turma="7º B", alunos=["Zé"])          # não junta no 7º A
    assert r.dados == {"turma": "7º B", "alunos": 1}
    assert not turma.rodar("sala_chamada", turma="8º C").ok


def test_chamada_e_alerta_de_frequencia(turma):
    for dia in ("01/12", "02/12", "03/12"):
        assert turma.rodar("sala_chamada", turma="7A", data=dia, faltaram=[]).ok
    r = turma.rodar("sala_chamada", turma="7º A", faltaram=["Pedro"], data="hoje")
    assert "4 presentes, 1 falta (Pedro)" in r.mensagem and "Atenção" not in r.mensagem   # 75%: no limite
    r = turma.rodar("sala_chamada", turma="7º A", faltaram="Pedro e Júlia", data="08/12", aulas=2)
    assert "Pedro com 50%" in r.mensagem and "Júlia com 67%" in r.mensagem
    assert any("Frequência baixa" in t for t in turma.ilha)
    r = turma.rodar("sala_frequencia", turma="7º A", aluno="pedro")
    assert r.dados["porcentagem"] == 50.0 and "3 faltas em 6 aulas" in r.mensagem
    r = turma.rodar("sala_frequencia", turma="7º A")
    assert "Pedro com 50%" in r.mensagem and "João" not in r.mensagem


def test_chamada_mesmo_dia_substitui_e_nome_ambiguo(turma):
    turma.rodar("sala_chamada", turma="7º A", faltaram=["João"])
    turma.rodar("sala_chamada", turma="7º A", faltaram=[])
    assert turma.rodar("sala_frequencia", turma="7º A", aluno="João").dados["porcentagem"] == 100.0
    r = turma.rodar("sala_chamada", turma="7º A", faltaram=["Ana"])        # duas Anas
    assert not r.ok and "Ana" in r.mensagem
    assert not turma.rodar("sala_chamada", turma="7º A", faltaram=["Fulano"]).ok


def test_notas_e_medias_ponderadas(turma):
    r = turma.rodar("sala_notas", turma="7º A", avaliacao="Prova 1",
                    notas={"Ana Clara": 8, "João": 4, "Pedro": "7,5"})
    assert r.ok and "Lancei 3 notas" in r.mensagem and "João (4)" in r.mensagem
    turma.rodar("sala_notas", turma="7º A", avaliacao="Trabalho", notas="João 10; Ana Clara 6", peso=2)
    r = turma.rodar("sala_notas", turma="7º A", aluno="joao")
    assert r.dados["media"] == 8.0 and "Prova 1 4; Trabalho 10" in r.mensagem
    r = turma.rodar("sala_notas", turma="7º A")
    assert r.dados["medias"]["Ana Clara"] == pytest.approx(6.67, abs=0.01)
    assert not turma.rodar("sala_notas", turma="7º A", avaliacao="P", notas={"João": 11}).ok
    assert not turma.rodar("sala_notas", turma="7º A", avaliacao="P", notas={"Fulano": 5}).ok


def test_corrigir_prova_por_gabarito(turma):
    r = turma.rodar("sala_corrigir_prova", gabarito="A B C D A",
                    respostas={"Ana Clara": "ABCDA", "João": "abcdd", "Pedro": "AB-DB"},
                    turma="7º A", avaliacao="Prova 2")
    assert r.ok and r.dados["notas"] == {"Ana Clara": 10.0, "João": 8.0, "Pedro": 6.0}
    assert "A mais errada foi a 5: 1 de 3" in r.mensagem and "lançadas" in r.mensagem
    assert turma.rodar("sala_notas", turma="7º A", aluno="Pedro").dados["media"] == 6.0


def test_corrigir_anulada_texto_e_erros(amb):
    r = amb.rodar("sala_corrigir_prova", gabarito="AB*D", respostas="Ana: ABCD; Bia: ACAD", valor=5)
    assert r.dados["notas"] == {"Ana": 5.0, "Bia": 3.8}
    assert not amb.rodar("sala_corrigir_prova", gabarito="ABC", respostas={"Ana": "AB"}).ok
    assert not amb.rodar("sala_corrigir_prova", gabarito="", respostas={"Ana": "AB"}).ok
    assert not amb.rodar("sala_corrigir_prova", lista="não existe", respostas={"Ana": "AB"}).ok


ETAPAS = [{"nome": "Aquecimento", "minutos": 10, "descricao": "Pizza dividida"},
          {"nome": "Explicação", "minutos": 20}, {"nome": "Exercícios", "minutos": 20}]


def test_plano_de_aula_confere_minutos(amb):
    r = amb.rodar("sala_plano_aula", tema="Frações", serie="6º ano", duracao=45,
                  objetivos=["Somar frações"], etapas=ETAPAS, avaliacao="Lista")
    assert not r.ok and "somam 50 minutos" in r.mensagem
    amb.m.plugin._contexto.configuracoes["professor"] = "Prof. Lia"
    r = amb.rodar("sala_plano_aula", tema="Frações", serie="6º ano", duracao=50,
                  objetivos=["Somar frações"], etapas=ETAPAS, avaliacao="Lista de exercícios",
                  habilidades_bncc=["EF06MA07"])
    assert r.ok and "50 minutos em 3 etapas" in r.mensagem
    texto = open(r.dados["arquivo"], encoding="utf-8").read()
    assert "| **Total** | **50** |" in texto and "Prof. Lia" in texto and "EF06MA07" in texto
    assert "07/12/2026" in texto
    assert not amb.rodar("sala_plano_aula", tema="x", serie="1", duracao=10, objetivos=["a"],
                         etapas=[{"nome": "a", "minutos": 0}, {"nome": "b", "minutos": 10}],
                         avaliacao="x").ok


def test_questoes_salva_gabarito_e_corrige_depois(amb):
    qs = [{"enunciado": "1/2 + 1/2?", "alternativas": ["1", "2", "1/4"], "resposta": "A"},
          {"enunciado": "Explique fração.", "resposta": "Parte de um todo."},
          {"enunciado": "2/4 é igual a", "alternativas": ["a) 1/3", "b) 1/2"], "resposta": "b"}]
    r = amb.rodar("sala_questoes", titulo="Prova de frações", tema="Frações", serie="6º ano", questoes=qs)
    assert r.ok and r.dados["gabarito"] == "A*B" and "2 de múltipla escolha" in r.mensagem
    texto = open(r.dados["arquivo"], encoding="utf-8").read()
    assert "b) 1/2" in texto and "## Gabarito" in texto and "(discursiva) Parte de um todo." in texto
    assert texto.index("## Gabarito") > texto.index("2/4 é igual a")
    r = amb.rodar("sala_corrigir_prova", lista="prova de fracoes", respostas={"Ana": "A-A"})
    assert r.dados["acertos"] == {"Ana": 2}
    ruim = [{"enunciado": "x", "alternativas": ["1", "2"], "resposta": "D"}]
    assert not amb.rodar("sala_questoes", titulo="r", questoes=ruim).ok
