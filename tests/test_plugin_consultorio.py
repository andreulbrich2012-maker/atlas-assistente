"""Pacote Consultório (plugins/exemplos/consultorio): agenda, livres, retornos, faltas e a
privacidade (modo discreto, sem números, sem campo clínico, regra de não diagnosticar)."""
import json

import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("consultorio", tmp_path, monkeypatch)


def test_manifesto_sem_permissoes():
    info = manifesto("consultorio")
    assert info.permissoes == [] and "médico" in info.para and "psicólogo" in info.para
    assert {"modo_discreto", "abre", "fecha", "intervalo", "duracao"} <= {c["chave"] for c in info.configuracoes}


def test_nenhum_campo_clinico(amb):
    for f in amb.m.plugin.ferramentas:
        props = set(f.parametros["properties"])
        assert not props & {"motivo", "sintoma", "sintomas", "queixa", "diagnostico", "cid",
                            "remedio", "observacao", "anotacao", "notas"}, f.nome


def test_regra_no_prompt(amb):
    texto = amb.car.filtrar("prompt", "Você é o Atlas.")
    assert "Nunca dê diagnóstico" in texto and texto.startswith("Você é o Atlas.")
    assert amb.car.filtrar("prompt", texto).count("Nunca dê diagnóstico") == 1


def test_marcar_discreto_e_listar(amb, tmp_path):
    r = amb.rodar("consulta_marcar", paciente="Maria Souza Lima 123.456.789-00", data="amanhã", hora="9h")
    assert r.ok and r.mensagem == "Primeira consulta de Maria L. marcada para amanhã às 9h."
    amb.rodar("consulta_marcar", paciente="Pedro", data="amanhã", hora="8h", tipo="retorno")
    r = amb.rodar("consultas_do_dia", data="amanhã")
    assert r.mensagem == "2 atendimentos amanhã: 8h Pedro (retorno); 9h Maria L. (primeira consulta)."
    assert "Souza" not in json.dumps(r.dados, ensure_ascii=False)
    guardado = (tmp_path / "dados" / "consultorio" / "consultorio.json").read_text(encoding="utf-8")
    assert "Maria Souza Lima" in guardado and "789" not in guardado


def test_modo_discreto_desligado(amb):
    amb.m.plugin._contexto.configuracoes["modo_discreto"] = False
    r = amb.rodar("consulta_marcar", paciente="Ana Paula Reis", data="amanhã", hora="10h")
    assert "Ana Paula Reis" in r.mensagem


def test_conflito_intervalo_e_sugestao(amb):
    amb.rodar("consulta_marcar", paciente="Pedro Alves", data="09/12", hora="14h")
    r = amb.rodar("consulta_marcar", paciente="Joana Dias", data="09/12", hora="14:30")
    assert not r.ok and r.mensagem == "Esse horário bate com Pedro A. às 14h. O próximo livre é às 14h50."
    r = amb.rodar("consulta_marcar", paciente="Joana Dias", data="09/12", hora="12:15")
    assert not r.ok and r.mensagem.startswith("Esse horário bate com o intervalo.")


def test_horarios_livres(amb):
    amb.m.plugin._contexto.configuracoes.update(duracao=60, abre="08:00", fecha="12:00", intervalo="")
    amb.rodar("consulta_marcar", paciente="Pedro", data="09/12", hora="9h")
    r = amb.rodar("consulta_horarios_livres", data="09/12")
    assert r.dados == ["08:00", "10:00", "11:00"]
    r = amb.rodar("consulta_horarios_livres", data="hoje")           # já são 10h
    assert r.dados == ["10:00", "11:00"]
    assert "não tem atendimento" in amb.rodar("consulta_horarios_livres", data="sábado").mensagem
    assert "não tem atendimento" in amb.rodar("consulta_horarios_livres", data="25/12").mensagem


def test_retorno_some_quando_agenda(amb):
    amb.rodar("consulta_retorno", paciente="Carlos Mota", em_dias=7)
    amb.rodar("consulta_retorno", paciente="Bia", data="01/12/2026")
    r = amb.rodar("consulta_retornos_pendentes")
    assert r.mensagem == "2 retornos para agendar: Bia (atrasado) terça, 01/12/2026; Carlos M. segunda, 14/12/2026."
    r = amb.rodar("consulta_marcar", paciente="Carlos Mota", data="14/12", hora="10h", tipo="retorno")
    assert r.mensagem.startswith("Retorno de Carlos M. marcado para ")
    assert "Carlos" not in amb.rodar("consulta_retornos_pendentes").mensagem


def test_desmarcar_e_faltas(amb):
    amb.rodar("consulta_marcar", paciente="Lia Prado", data="hoje", hora="15h")
    r = amb.rodar("consulta_faltou", paciente="lia")
    assert r.mensagem == "Falta anotada. Lia P. já faltou 1 vez."
    amb.rodar("consulta_marcar", paciente="Lia Prado", data="10/12", hora="15h")
    assert amb.m.plugin.ferramentas[[f.nome for f in amb.m.plugin.ferramentas].index("consulta_desmarcar")].nivel == "confirma"
    r = amb.rodar("consulta_desmarcar", paciente="Lia Prado", data="10/12")
    assert r.ok and "quinta (10/12) às 15h" in r.mensagem
    assert not amb.rodar("consulta_desmarcar", paciente="Ninguém").ok
    # outra paciente com o mesmo primeiro nome não é desmarcada no lugar dela
    amb.rodar("consulta_marcar", paciente="Lia Souza", data="11/12", hora="9h")
    assert not amb.rodar("consulta_desmarcar", paciente="Lia Lima").ok
    assert amb.rodar("consulta_desmarcar", paciente="Lia").ok


def test_resumo_na_ilha_uma_vez(amb):
    amb.rodar("consulta_marcar", paciente="Rui", data="hoje", hora="16h")
    amb.m.resumo_do_dia()
    amb.m.resumo_do_dia()
    assert [t for t in amb.ilha if t.startswith("🩺")] == ["🩺 Hoje: 1 atendimento, o primeiro às 16h"]
