"""Plugin oficial "celular": parear/listar/remover/notificações saem do núcleo e entram pelo
plugin, mais o "achar o celular" (vibra só no celular, não no relógio)."""
import pytest

from aparelhos_comum import ambiente
from celular import ferramentas as cel
from celular import notificacoes as notif
from celular import servidor
from executor.registro import MODULOS


class LacoFalso:
    def is_closed(self):
        return False

    def call_soon_threadsafe(self, f, *args):
        f(*args)


class FilaFalsa(list):
    __hash__ = object.__hash__                 # as filas de verdade são comparadas por identidade

    def __eq__(self, outro):
        return list.__eq__(self, outro) if isinstance(outro, list) else NotImplemented

    def full(self):
        return False

    def put_nowait(self, m):
        self.append(m)


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ambiente("celular", tmp_path, monkeypatch, config={"texto_achar": "Aqui!"})
    yield a
    a.fechar()


def _eventos():
    ev = servidor.Eventos()
    filas = {"celular": FilaFalsa(), "relogio": FilaFalsa()}
    for tipo, fila in filas.items():
        ev.entrar(fila, LacoFalso(), tipo)
    return ev, filas


def test_ferramentas(amb):
    assert "celular.ferramentas" not in MODULOS and "celular.notificacoes" not in MODULOS
    esperadas = {x.nome for x in [*cel.FERRAMENTAS, *notif.FERRAMENTAS]} | {"achar_celular"}
    assert set(amb.info.ferramentas) == esperadas


def test_achar_celular_vibra_so_o_celular(amb, monkeypatch):
    ev, filas = _eventos()

    class Servidor:
        eventos = ev

        def aviso(self, texto, so=None):
            return ev.aviso(texto, so)
    monkeypatch.setattr(servidor, "servidor_atual", lambda: Servidor())
    r = amb.usar("achar_celular")
    assert r.ok, r.mensagem
    assert filas["celular"] == [{"tipo": "aviso", "texto": "Aqui!"}] and filas["relogio"] == []


def test_achar_celular_sem_conexao(amb, monkeypatch):
    monkeypatch.setattr(servidor, "servidor_atual", lambda: None)
    assert not amb.usar("achar_celular").ok
    ev = servidor.Eventos()

    class Servidor:
        def aviso(self, texto, so=None):
            return ev.aviso(texto, so)
    monkeypatch.setattr(servidor, "servidor_atual", lambda: Servidor())
    r = amb.usar("achar_celular")
    assert not r.ok and "não está conectado" in r.mensagem


def test_aviso_geral_vai_para_todos():
    ev, filas = _eventos()
    assert ev.aviso("Alarme!") == 2
    assert filas["celular"] and filas["relogio"]
    assert ev.conectados_tipo("relogio") == 1
