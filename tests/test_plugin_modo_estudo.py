"""Plugin oficial "modo_estudo": Ultron, flashcards e quiz saem do núcleo para o plugin; a
conversa livre ("vamos conversar") continua no núcleo, na mesma janela do mapinha."""
import pytest

from ambiente_plugins_estudante import Ambiente
from hud.miniapps.mapinha import estudo
from hud.miniapps.mapinha import ferramentas as mapinha

NOMES = {"vamos_estudar", "sair_modo_estudo", "criar_flashcards", "revisar_flashcards",
         "marcar_card", "virar_card", "proximo_card", "responder_questao", "modo_jogo_estudo",
         "mostrar_cards", "listar_flashcards"}


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(estudo, "PASTA_DADOS", tmp_path / "dados")
    a = Ambiente("modo_estudo", tmp_path, monkeypatch, modulos=["hud.miniapps.mapinha.ferramentas"])
    yield a
    a.fechar()


def test_liga_junto_com_a_conversa_do_nucleo_sem_dobro(amb):
    assert amb.resultado_ligar.ok, amb.resultado_ligar.mensagem
    assert set(amb.info.ferramentas) == NOMES
    assert {"vamos_conversar", "parar_conversa"} <= set(amb.registro.ferramentas)
    assert {f.nome for f in mapinha.FERRAMENTAS} == {"vamos_conversar", "parar_conversa"}
    antes = {f.nome: f for f in mapinha.FERRAMENTAS_ESTUDO}
    for nome in NOMES:
        assert amb.registro.ferramentas[nome].parametros == antes[nome].parametros, nome
        assert amb.registro.ferramentas[nome].descricao == antes[nome].descricao, nome


def test_manifesto(amb):
    i = amb.info
    assert i.oficial and not i.obrigatorio and i.para == ["estudante"] and i.permissoes == []


def test_ferramentas_funcionam_pelo_plugin(amb, monkeypatch):
    monkeypatch.setattr(mapinha, "_controle", None)
    assert amb.usar("listar_flashcards").mensagem.startswith("Ainda não tem nenhum baralho")
    r = amb.usar("vamos_estudar", assunto="células")
    assert not r.ok and "mapinha não está ligado" in r.mensagem


def test_desligar_no_meio_do_estudo_fecha_o_ultron(amb, monkeypatch):
    saiu = []

    class Falso:
        class modo:
            nome = "estudo"

        def sair(self, motivo):
            saiu.append(motivo)

    monkeypatch.setattr(mapinha, "_controle", Falso())
    assert amb.car.desligar("modo_estudo").ok
    assert saiu == ["pediu"]
    assert "vamos_estudar" not in amb.registro.ferramentas
