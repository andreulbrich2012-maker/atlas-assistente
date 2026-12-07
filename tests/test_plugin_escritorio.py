"""Pacote Escritório (plugins/exemplos/escritorio): notas, ata, tarefas e horário comum."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("escritorio", tmp_path, monkeypatch)


def test_manifesto():
    info = manifesto("escritorio")
    assert info.para == ["escritório"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    assert {c["chave"] for c in info.configuracoes} == {"cidade_fuso"}


def test_anotar_comeca_reuniao_e_devolve_notas(amb):
    r = amb.rodar("escritorio_anotar", texto="Ana manda o orçamento até sexta",
                  participantes=["Ana", "Bruno"])
    assert r.ok and "Comecei a Reunião de 07/12/2026" in r.mensagem
    r = amb.rodar("escritorio_anotar", texto="Bruno revisa o contrato")
    assert "2 notas" in r.mensagem
    r = amb.rodar("escritorio_notas_reuniao")
    assert "[10:00] Ana manda o orçamento" in r.mensagem and "escritorio_salvar_ata" in r.mensagem
    assert "Participantes: Ana, Bruno" in r.mensagem


def test_sem_notas(amb):
    assert not amb.rodar("escritorio_notas_reuniao").ok
    assert not amb.rodar("escritorio_salvar_ata", resumo="  ").ok


def test_ata_tarefas_e_concluir(amb):
    amb.rodar("escritorio_anotar", texto="decidimos lançar em janeiro", reuniao="Planejamento")
    r = amb.rodar("escritorio_salvar_ata", resumo="Lançamento em janeiro.", tarefas=[
        {"descricao": "Mandar o orçamento", "responsavel": "Ana", "prazo": "sexta"},
        {"descricao": "Revisar o contrato", "responsavel": "Bruno", "prazo": "04/12/2026"},
        {"descricao": "Pensar no nome", "responsavel": "Bruno", "prazo": "quando der"},
        {"responsavel": "lixo"}])
    assert r.ok and "Planejamento salva, com 3 tarefas" in r.mensagem
    texto = open(r.dados["arquivo"], encoding="utf-8").read()
    assert "# Planejamento" in texto and "| Mandar o orçamento | Ana | 11/12/2026 |" in texto
    assert "quando der" in texto and "decidimos lançar" in texto
    # a reunião fechou: a próxima nota abre outra
    assert "Comecei" in amb.rodar("escritorio_anotar", texto="x").mensagem

    r = amb.rodar("escritorio_tarefas")
    assert "Ana: Mandar o orçamento (até sexta (11/12))" in r.mensagem
    assert "Revisar o contrato (atrasada desde sexta, 04/12/2026)" in r.mensagem
    assert "1 atrasada" in r.mensagem
    r = amb.rodar("escritorio_tarefas", pessoa="bruno")
    assert "Ana" not in r.mensagem and "Pensar no nome (quando der)" in r.mensagem

    assert not amb.rodar("escritorio_concluir_tarefa", pessoa="Bruno").ok      # tem duas
    r = amb.rodar("escritorio_concluir_tarefa", descricao="orcamento")
    assert r.ok and "Mandar o orçamento" in r.mensagem
    assert "Nada pendente com Ana" in amb.rodar("escritorio_tarefas", pessoa="Ana").mensagem


def test_janelas_e_fusos(amb):
    m = amb.m
    assert m.ler_janelas("9-12, 14h às 18h30") == [(540, 720), (840, 1110)]
    assert m.ler_janelas("22 a 2") == [(1320, 1560)]
    assert m.ler_janelas("de manhã") is None
    assert m.nome_fuso(m.ler_fuso("Nova York")) == "America/New_York"
    assert m.nome_fuso(m.ler_fuso("Lisboa, Portugal")) == "Europe/Lisbon"
    assert m.ler_fuso("UTC-5").utcoffset(None).total_seconds() == -5 * 3600
    assert m.ler_fuso("Atlântida") is None


def test_horario_comum_com_fusos(amb):
    # Curitiba (perfil) = UTC-3; Nova York em dezembro = UTC-5; Lisboa em dezembro = UTC+0
    r = amb.rodar("escritorio_horario_comum", duracao=60, data="08/12", participantes=[
        {"nome": "Ana", "janelas": "9-18"},
        {"nome": "John", "janelas": "9-12", "cidade": "Nova York"},      # 11h-14h no Brasil
        {"nome": "Sofia", "janelas": "13-17", "cidade": "Lisboa"}])     # 10h-14h no Brasil
    assert r.ok
    assert r.dados["horarios"][0]["inicio"].startswith("2026-12-08T11:00")
    assert "começando entre 11h e 13h" in r.mensagem and "Curitiba" in r.mensagem
    assert "John 9h" in r.mensagem and "Sofia 14h" in r.mensagem


def test_horario_comum_sem_vaga_e_erros(amb):
    r = amb.rodar("escritorio_horario_comum", participantes=[
        {"nome": "A", "janelas": "9-10"}, {"nome": "B", "janelas": "10-11"}])
    assert r.ok and not r.dados["horarios"]
    assert not amb.rodar("escritorio_horario_comum", participantes=[
        {"nome": "A", "janelas": "manhã"}]).ok
    assert not amb.rodar("escritorio_horario_comum", participantes=[
        {"nome": "A", "janelas": "9-10", "cidade": "Atlântida"}]).ok


def test_horario_comum_cidade_desconhecida_diz_brasilia(amb):
    amb.m.plugin._contexto.usuario = {"nome": "", "cidade": "Rondonópolis"}
    r = amb.rodar("escritorio_horario_comum", duracao=60, data="08/12", participantes=[
        {"nome": "Ana", "janelas": "9-12"}])
    assert r.ok and "no horário de Brasília" in r.mensagem and "Rondonópolis" not in r.mensagem


def test_horario_comum_vira_o_dia(amb):
    amb.m.plugin._contexto.configuracoes["cidade_fuso"] = "São Paulo"
    # Tóquio (UTC+9) 8h-10h de 09/12 = 20h-22h de 08/12 no Brasil
    r = amb.rodar("escritorio_horario_comum", duracao=30, data="09/12", participantes=[
        {"nome": "Ken", "janelas": "8-10", "cidade": "Tóquio"}])
    assert r.dados["horarios"][0]["inicio"].startswith("2026-12-08T20:00")
    assert "20h do dia anterior" in r.mensagem
