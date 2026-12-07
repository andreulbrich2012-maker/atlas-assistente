"""Plugin oficial "cameras": só mostra (ffplay falso), nunca grava, e a senha do endereço
não vai para o log."""
import logging
import subprocess

import pytest

from aparelhos_comum import ambiente, modulo

CONFIG = {"camera1_nome": "porta", "camera1_endereco": "rtsp://admin:segredo@10.0.0.40:554/s1",
          "camera2_nome": "quintal", "camera2_endereco": "http://10.0.0.41/video.mjpg",
          "camera3_nome": "ruim", "camera3_endereco": "ftp://x", "fechar_apos_s": 30}


class Processo:
    abertos = []

    def __init__(self, cmd, **k):
        self.cmd, self.vivo = cmd, True
        Processo.abertos.append(self)

    def poll(self):
        return None if self.vivo else 0

    def wait(self, tempo=None):
        if self.vivo:
            raise subprocess.TimeoutExpired(self.cmd, tempo)
        return 0

    def terminate(self):
        self.vivo = False

    def kill(self):
        self.vivo = False


@pytest.fixture
def amb(tmp_path, monkeypatch):
    Processo.abertos = []
    monkeypatch.setattr(subprocess, "Popen", Processo)
    a = ambiente("cameras", tmp_path, monkeypatch, config=CONFIG)
    yield a
    a.fechar()


def test_lista_so_enderecos_validos(amb):
    lista = modulo(amb)["cameras"](CONFIG)
    assert [c["nome"] for c in lista] == ["porta", "quintal"]


def test_ver_e_fechar(amb, caplog):
    with caplog.at_level(logging.INFO):
        r = amb.usar("ver_camera", nome="câmera da porta")
    assert r.ok, r.mensagem
    cmd = Processo.abertos[0].cmd
    assert cmd[0] == "ffplay" and cmd[-1] == CONFIG["camera1_endereco"] and "-an" in cmd
    assert not any(x in cmd for x in ("-f", "-c", "-dump", "-record"))    # ffplay só toca
    assert "segredo" not in caplog.text and "***@10.0.0.40" in caplog.text
    assert "📷 porta" in amb.mostrados
    # abrir outra fecha a primeira
    assert amb.usar("ver_camera", nome="quintal").ok
    assert not Processo.abertos[0].vivo and Processo.abertos[1].vivo
    assert amb.usar("fechar_camera").mensagem == "Fechei a câmera."
    assert amb.usar("fechar_camera").mensagem == "Nenhuma câmera aberta."


def test_camera_que_nao_responde(amb, monkeypatch):
    class Morre(Processo):
        def __init__(self, cmd, **k):
            super().__init__(cmd)
            self.vivo = False
    monkeypatch.setattr(subprocess, "Popen", Morre)
    r = amb.usar("ver_camera", nome="porta")
    assert not r.ok and "não respondeu" in r.mensagem


def test_sem_camera(tmp_path, monkeypatch):
    a = ambiente("cameras", tmp_path, monkeypatch)
    try:
        assert "Configurar" in a.usar("ver_camera").mensagem
    finally:
        a.fechar()
