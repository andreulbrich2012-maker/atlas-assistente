"""Sem internet: rede/internet.py, rede/frases.py e o que o núcleo faz; e os alarmes/timers/
lembretes, que são locais, funcionando com a rede bloqueada.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_sem_internet.py
Nada usa a rede de verdade (a checagem é falsa) e nada toca som.
"""
import os
import socket
import tempfile
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

from config import ajustes
from rede import frases, internet


@pytest.fixture(autouse=True)
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    return tmp_path


class ErroComResposta(Exception):
    status_code = 500


class APIConnectionError(Exception):       # mesmo nome da classe dos SDKs da Anthropic/Groq
    pass


def test_o_que_e_falha_de_rede():
    assert internet.e_falha_de_rede(socket.gaierror(-3, "Temporary failure in name resolution"))
    assert internet.e_falha_de_rede(ConnectionRefusedError())
    assert internet.e_falha_de_rede(TimeoutError())
    assert internet.e_falha_de_rede(APIConnectionError("Connection error."))
    try:                                    # a causa de verdade embrulhada em outro erro
        try:
            raise OSError(101, "Network is unreachable")
        except OSError as e:
            raise RuntimeError("a voz falhou") from e
    except RuntimeError as e:
        assert internet.e_falha_de_rede(e)
    assert not internet.e_falha_de_rede(ErroComResposta("overloaded"))
    assert not internet.e_falha_de_rede(ValueError("outra coisa"))
    assert not internet.e_falha_de_rede(None)


def test_checar_sem_rede():
    # porta fechada no próprio PC: recusa na hora, sem sair para a internet
    assert internet.checar(alvos=(("127.0.0.1", 9),), tempo=0.5) is False


def test_vigia_cai_e_volta_uma_vez():
    rede = {"ok": False}
    eventos = []
    v = internet.VigiaInternet(ao_cair=lambda: eventos.append("caiu"),
                               ao_voltar=lambda: eventos.append("voltou"),
                               checar=lambda: rede["ok"], intervalo=0.05)
    assert not v.falhou(ErroComResposta())          # servidor respondeu: não é a internet
    assert v.falhou(APIConnectionError())
    assert v.offline and eventos == ["caiu"]
    assert v.falhou(APIConnectionError()) and eventos == ["caiu"]   # não repete
    rede["ok"] = True
    for _ in range(100):
        if not v.offline:
            break
        time.sleep(0.01)
    assert not v.offline and eventos == ["caiu", "voltou"]
    time.sleep(0.12)
    assert eventos == ["caiu", "voltou"]            # voltou uma vez só e parou de checar


def test_vigia_tropeco_de_um_servidor_nao_e_queda():
    v = internet.VigiaInternet(checar=lambda: True)
    assert not v.falhou(APIConnectionError()) and not v.offline


def test_rechecar_antes_dos_30_s():
    rede = {"ok": False}
    v = internet.VigiaInternet(checar=lambda: rede["ok"], intervalo=60)
    v.falhou(APIConnectionError())
    assert v.rechecar() is True
    rede["ok"] = True
    assert v.rechecar() is False and not v.offline
    v.parar()


# ------------------------------------------------------------------ frases guardadas
def test_frases_guardadas_e_postas_na_voz(pasta):
    feitas = []

    def sintetizar(frase):
        feitas.append(frase)
        return np.arange(100, dtype=np.int16)
    assert frases.preparar(sintetizar) == len(frases.FRASES)
    assert frases.preparar(sintetizar) == len(frases.FRASES)
    assert feitas == frases.FRASES                  # só gera uma vez
    assert (pasta / "sons" / "emergencia" / "estou_sem_internet_agora.npy").exists()

    def sem_rede(frase):
        raise ConnectionError("sem internet")
    assert frases.preparar(sem_rede, ["Frase nova."]) == 0   # sem internet: não quebra
    voz = type("Voz", (), {})()
    voz._prontas = {}
    voz._trava_prontas = threading.Lock()
    assert frases.pronta_na_voz(voz, frases.SEM_INTERNET)
    assert len(voz._prontas[frases.SEM_INTERNET]) == 100
    assert not frases.pronta_na_voz(voz, "Frase nova.")


def test_a_voz_fala_a_frase_guardada_sem_nuvem(pasta, monkeypatch):
    """A Thalita acha a frase pronta e nem chama a nuvem (a nuvem aqui explode)."""
    from voz import thalita
    frases.preparar(lambda f: np.full(2400, 1000, dtype=np.int16))
    v = thalita.Thalita.__new__(thalita.Thalita)
    v._prontas, v._trava_prontas = {}, threading.Lock()

    def nuvem(frase):
        raise AssertionError("tentou a nuvem")
    monkeypatch.setattr(v, "_sintetizar_uma", nuvem, raising=False)
    assert frases.pronta_na_voz(v, frases.SEM_INTERNET)
    assert len(v._sintetizar(frases.SEM_INTERNET)) == 2400


# ------------------------------------------------------------------ núcleo
class Ilha:
    def __init__(self):
        self.chamadas = []

    def __getattr__(self, nome):
        return lambda *a, **k: self.chamadas.append((nome, a))


class Nada:
    ativo = False
    ligado = False

    def __getattr__(self, nome):
        return lambda *a, **k: None


@pytest.fixture
def atlas(monkeypatch):
    from nucleo import principal
    from ouvido import privado
    sons = []
    monkeypatch.setattr(principal.sons, "tocar", lambda s: sons.append(s))
    monkeypatch.setattr(principal.plat_sistema, "notificar", lambda *a, **k: True)   # notify-send
    a = principal.Atlas.__new__(principal.Atlas)
    a.orbe, a.ilha, a.estado, a.celular = Nada(), Ilha(), "pensando", None
    a.modos = Nada()
    a.modos.modo = Nada()
    a.festa = Nada()
    a.chegada = Nada()
    a.palavra = Nada()
    a.haiku = Nada()
    a.haiku.para_arquivar = lambda: []
    a.haiku.historico = []
    a.gravador = Nada()
    a.gravador.falando = False
    a.interrompido = False
    a.pendente = ""
    a.alarme_tocando = None
    a.trava_aviso = threading.Lock()
    a.privado = privado.ControlePrivado(lembrete=0)
    a.parar_alarme = lambda so_timer=False: None
    falado = []

    class Voz:
        _prontas = {}
        _trava_prontas = threading.Lock()

        def falar(self, lista, enchimento=False):
            for f in lista:
                if f not in self._prontas:
                    raise ConnectionError("sem internet")   # só a frase guardada sai
                falado.append(f)
    a.voz = Voz()
    a.falado, a.sons = falado, sons
    a.internet = internet.VigiaInternet(checar=lambda: False, intervalo=60)
    return a


def test_conversa_sem_internet_fala_a_frase_guardada(atlas):
    frases.preparar(lambda f: np.ones(10, dtype=np.int16))

    class Transcritor:
        def transcrever(self, wav):
            raise APIConnectionError("Connection error.")
    atlas.transcritor = Transcritor()
    atlas._conversar(b"wav")
    assert atlas.internet.offline
    assert atlas.falado == [frases.SEM_INTERNET] and atlas.estado == "dormindo"
    assert ("acao", ("📡 Sem internet agora",)) in atlas.ilha.chamadas
    # já sabendo que está sem internet: nem tenta transcrever
    atlas.transcritor = None
    atlas.estado = "pensando"
    atlas._conversar(b"wav")
    assert atlas.falado == [frases.SEM_INTERNET] * 2
    atlas.internet.parar()


def test_sem_frase_guardada_toca_um_bipe(atlas):
    from nucleo import principal

    class Transcritor:
        def transcrever(self, wav):
            raise socket.gaierror(-3, "Temporary failure in name resolution")
    atlas.transcritor = Transcritor()
    atlas._conversar(b"wav")
    assert atlas.falado == [] and atlas.sons == [principal.SOM_SEM_INTERNET]
    atlas.internet.parar()


def test_lembrete_sem_internet_vai_para_a_ilha(atlas):
    atlas.estado = "dormindo"
    atlas.internet.falhou(APIConnectionError())
    atlas.avisar("Lembrete: estudar")
    assert ("acao", ("🔔 Lembrete: estudar",)) in atlas.ilha.chamadas
    atlas.internet.parar()


def test_internet_voltou_avisa_uma_vez(atlas, monkeypatch):
    from nucleo import principal
    monkeypatch.setattr(principal.preferencias, "em_silencio", lambda *a, **k: False)
    falas = []
    atlas._aviso_em_thread = falas.append
    atlas.voz._sintetizar = lambda f: np.ones(5, dtype=np.int16)
    atlas._voltou_internet()
    assert falas == [frases.VOLTOU]


# ------------------------------------------------------------------ o que é local continua
def test_timer_e_lembrete_disparam_sem_rede(monkeypatch):
    """Com qualquer conexão de rede proibida, o agendador ainda dispara timer e lembrete."""
    def proibido(*a, **k):
        raise AssertionError("tentou usar a rede")
    monkeypatch.setattr(socket, "create_connection", proibido)
    monkeypatch.setattr(socket.socket, "connect", proibido)
    from tempo import banco
    from tempo import ferramentas as f
    from tempo.agendador import Agendador
    with tempfile.TemporaryDirectory() as pasta_banco:
        banco.definir_pasta(pasta_banco)
        recebidos, chegou = [], threading.Event()
        a = Agendador(lambda ev: (recebidos.append(ev), chegou.set()))
        a.iniciar()
        try:
            assert f.criar_timer(1, "a pizza").ok
            assert chegou.wait(4), "o timer não disparou"
            assert recebidos[0]["mensagem"] == "Acabou o tempo da pizza."
            assert recebidos[0]["tocar_som"]
        finally:
            a.parar()
    from tempo import som
    padrao = som.gerar_padrao()                    # o som do alarme é gerado no PC
    assert padrao.dtype == np.float32 and len(padrao) > 1000
