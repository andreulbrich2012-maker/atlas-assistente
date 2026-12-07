"""Plugin oficial "relogio": recado no pulso, ver se está conectado e escolher se os avisos
do Atlas vibram no relógio."""
import pytest

from aparelhos_comum import ambiente
from celular import servidor
from test_plugin_celular import _eventos


class Aparelhos:
    def __init__(self, lista):
        self.lista = lista

    def listar(self):
        return self.lista


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ambiente("relogio", tmp_path, monkeypatch)
    ev, filas = _eventos()

    class Servidor:
        eventos = ev
        aparelhos = Aparelhos([{"nome": "Galaxy Watch", "aparelho": "relogio", "visto": "x"}])

        def aviso(self, texto, so=None):
            return ev.aviso(texto, so)
    a.servidor, a.filas = Servidor(), filas
    monkeypatch.setattr(servidor, "servidor_atual", lambda: a.servidor)
    yield a
    a.fechar()
    servidor.AVISOS_NO_RELOGIO = True


def test_recado_so_no_relogio(amb):
    r = amb.usar("mandar_no_relogio", texto="comprar pão")
    assert r.ok, r.mensagem
    assert amb.filas["relogio"] == [{"tipo": "aviso", "texto": "comprar pão"}]
    assert amb.filas["celular"] == []


def test_relogio_conectado(amb):
    assert "conectado" in amb.usar("relogio_conectado").mensagem
    amb.servidor.eventos.sair(*next(iter(amb.servidor.eventos._filas)))
    amb.servidor.eventos.sair(*next(iter(amb.servidor.eventos._filas)))
    assert "não está conectado" in amb.usar("relogio_conectado").mensagem
    assert not amb.usar("mandar_no_relogio", texto="oi").ok


def test_avisos_fora_do_pulso(amb):
    amb.configurar(avisos_no_relogio=False)
    assert servidor.AVISOS_NO_RELOGIO is False
    amb.servidor.eventos.aviso("Alarme!")
    assert amb.filas["celular"] and not amb.filas["relogio"]
    amb.car.desligar("relogio")
    assert servidor.AVISOS_NO_RELOGIO is True
