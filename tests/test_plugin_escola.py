"""Plugin oficial "escola": as mesmas ferramentas de antes, agora donas do plugin (sem dobro)."""
import pytest

from ambiente_plugins_estudante import Ambiente
from escola import ferramentas as escola_ferramentas
from escola import proativo
from executor import registro as registro_mod
from plugins import carregador as mod

NOMES = {"como_estao_minhas_notas", "o_que_tem_na_escola", "trabalhos_pendentes",
         "comecar_trabalho", "conteudo_do_livro", "provavel_conteudo"}


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = Ambiente("escola", tmp_path, monkeypatch)
    yield a
    a.fechar()


def test_manifesto(amb):
    assert amb.resultado_ligar.ok, amb.resultado_ligar.mensagem
    i = amb.info
    assert i.oficial and not i.obrigatorio and i.para == ["estudante"]
    assert i.permissoes == ["internet"] and 3 <= len(i.exemplos) <= 5


def test_mesmas_ferramentas_sem_dobro(amb):
    assert set(amb.info.ferramentas) == NOMES
    assert "escola.ferramentas" not in registro_mod.MODULOS        # o núcleo não registra mais
    antes = {f.nome: f for f in escola_ferramentas.FERRAMENTAS}
    for nome in NOMES:
        agora = amb.registro.ferramentas[nome]
        assert agora.parametros == antes[nome].parametros, nome
        assert agora.nivel == antes[nome].nivel, nome
        assert agora.descricao == antes[nome].descricao, nome


def test_aviso_proativo_segue_o_plugin(amb):
    assert proativo.plugin_ligado()                  # ligar gravou no preferencias.json
    assert amb.car.desligar("escola").ok
    assert not proativo.plugin_ligado()
    assert proativo.contexto() == ""                 # desligado: nem a pergunta do trabalho
    assert proativo.conferir_do_dia(lambda t: None) is None    # nem confere o portal


def test_nucleo_com_as_antigas_nao_liga_em_dobro(tmp_path, monkeypatch):
    a = Ambiente("escola", tmp_path, monkeypatch, modulos=["escola.ferramentas"])
    try:
        assert not a.resultado_ligar.ok and a.info.estado == mod.QUEBRADO
    finally:
        a.fechar()
