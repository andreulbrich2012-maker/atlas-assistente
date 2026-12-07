"""Plugin oficial "enem": contagem, formato, o que mais cai e simulado com placar."""
import datetime as dt

import pytest

from ambiente_plugins_estudante import Ambiente


def _q(enunciado, correta, assunto):
    return {"enunciado": enunciado, "alternativas": ["A) 10", "B) 20", "C) 30", "D) 40", "E) 50"],
            "correta": correta, "assunto": assunto, "explicacao": "Porque sim."}


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = Ambiente("enem", tmp_path, monkeypatch)
    monkeypatch.setattr(a.modulo, "_hoje", lambda: dt.date(2026, 12, 6))
    yield a
    a.fechar()


def test_manifesto(amb):
    assert amb.resultado_ligar.ok, amb.resultado_ligar.mensagem
    i = amb.info
    assert i.oficial and not i.obrigatorio and i.para == ["estudante"] and i.permissoes == []


def test_contagem(amb):
    r = amb.usar("quanto_falta_enem")
    assert r.ok and "Ainda não sei a data" in r.mensagem
    amb.configurar(data_enem="2027-11-07", vestibulares="Fuvest 21/11/2027; Velho 2020-01-01; lixo")
    r = amb.usar("quanto_falta_enem")
    assert r.mensagem == ("ENEM (07/11/2027): faltam 336 dias; Fuvest (21/11/2027): faltam 350 dias.")
    amb.configurar(data_enem="2026-12-07", vestibulares="")
    assert "é amanhã" in amb.usar("quanto_falta_enem").mensagem


def test_formato_e_o_que_mais_cai(amb):
    assert "180 questões" in amb.usar("como_e_o_enem").mensagem
    assert "Matemática" in amb.usar("o_que_mais_cai", area="geometria").mensagem   # não humanas
    r = amb.usar("o_que_mais_cai", area="biologia")
    assert "Ciências da Natureza" in r.mensagem and "ecologia" in r.mensagem
    r = amb.usar("o_que_mais_cai")
    assert "Matemática" in r.mensagem and "Linguagens" in r.mensagem


def test_simulado(amb):
    qs = [_q("Quanto é 5 x 2?", "A", "multiplicação"), _q("Quanto é 60 / 2?", "C", "divisão"),
          {"enunciado": "ruim", "alternativas": ["só", "duas"], "correta": "A"},
          _q("Quanto é 25 + 25?", "E", "soma")]
    r = amb.usar("comecar_simulado", area="matematica", questoes=qs)
    assert r.ok and "3 questões" in r.mensagem and "Questão 1 de 3" in r.mensagem
    assert "A) 10" in r.mensagem and "A) A)" not in r.mensagem
    assert "Questão 1/3" in amb.mostrados[-1]
    assert not amb.usar("responder_simulado", resposta="hmm").ok        # não entendeu: repete
    r = amb.usar("responder_simulado", resposta="letra A")
    assert r.mensagem.startswith("Certo!") and "Questão 2 de 3" in r.mensagem
    r = amb.usar("responder_simulado", resposta="acho que é a b")
    assert "Errou: a certa é a C. Porque sim." in r.mensagem
    r = amb.usar("responder_simulado", resposta="a quinta")
    assert "Fim do simulado: 2 de 3" in r.mensagem and "divisão" in r.mensagem
    r = amb.usar("desempenho_enem")
    assert "1 simulados" in r.mensagem and "Matemática: 67% (2 de 3)" in r.mensagem
    assert not amb.usar("responder_simulado", resposta="A").ok


def test_simulado_sem_questao_boa(amb):
    r = amb.usar("comecar_simulado", area="humanas",
                 questoes=[{"enunciado": "x", "alternativas": ["a", "b", "c", "d", "e"], "correta": "Z"}])
    assert not r.ok and "5 alternativas" in r.mensagem
