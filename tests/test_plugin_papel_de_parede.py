"""Plugin Papel de parede vivo (plugins/exemplos/papel_de_parede): gsettings e Open-Meteo de
mentira; o desenho é feito de verdade, pequeno."""
import struct
import zlib
from datetime import datetime

import numpy as np
import pytest

from _ajuda_plugins_ij import GSettingsFalso, desligar, ligar

F = "org.gnome.desktop.background"
ANTES = {(F, "picture-uri"): "file:///home/x/fundo.png", (F, "picture-uri-dark"): "file:///home/x/fundo.png",
         (F, "picture-options"): "zoom"}


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("papel_de_parede", tmp_path, monkeypatch)
    a.gs = GSettingsFalso(ANTES)
    monkeypatch.setattr(a.m, "gsettings", a.gs)
    monkeypatch.setattr(a.m.sys, "platform", "linux")
    monkeypatch.setattr(a.m, "agora", lambda: datetime(2026, 12, 6, 21, 15))
    monkeypatch.setattr(a.m, "LARGURA", 160)
    monkeypatch.setattr(a.m, "ALTURA", 90)
    desenhar = a.m.desenhar
    monkeypatch.setattr(a.m, "desenhar", lambda per, clima="limpo", semente=7: desenhar(per, clima, semente, 160, 90))
    a.codigo = 63                                              # chuva

    def baixar(url, tempo=8.0):
        if "geocoding" in url:
            return {"results": [{"latitude": -30, "longitude": -51}]}
        return {"current": {"weather_code": a.codigo}}
    monkeypatch.setattr(a.m, "baixar", baixar)
    yield a
    desligar(a)


def ler_png(caminho):
    dados = caminho.read_bytes()
    assert dados[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = struct.unpack(">II", dados[16:24])
    idat = dados[dados.index(b"IDAT") + 4:dados.index(b"IEND") - 8]
    cru = zlib.decompress(idat)
    return w, h, np.frombuffer(cru, np.uint8).reshape(h, 1 + w * 3)[:, 1:].reshape(h, w, 3)


def test_manifesto(amb):
    assert set(amb.info.permissoes) == {"internet", "controlar_pc"}
    assert {"atualizar_papel_de_parede", "voltar_papel_de_parede"} <= set(amb.ferramentas)


def test_periodos(amb):
    assert [amb.m.periodo(h) for h in (3, 6, 9, 14, 18, 21)] == \
        ["madrugada", "amanhecer", "manha", "tarde", "por_do_sol", "noite"]


def test_troca_segue_hora_e_clima_e_volta(amb):
    r = amb.rodar("atualizar_papel_de_parede")
    assert r.ok and r.mensagem == "Pronto, papel de parede de noite com chuva."
    uri = amb.gs.v[(F, "picture-uri")]
    assert uri.startswith("file://") and uri.endswith("papel_a.png") and amb.gs.v[(F, "picture-uri-dark")] == uri
    w, h, img = ler_png(amb.dados / "papel_a.png")
    assert (w, h) == (160, 90) and img[:20].mean() < 120                      # céu de noite
    amb.codigo = 0
    amb.rodar("atualizar_papel_de_parede", periodo="manha")
    assert amb.gs.v[(F, "picture-uri")].endswith("papel_b.png")               # nome novo: GNOME recarrega
    _, _, dia = ler_png(amb.dados / "papel_b.png")
    assert dia[:20].mean() > img[:20].mean()
    r = amb.rodar("voltar_papel_de_parede")
    assert r.ok and all(amb.gs.v[k] == v for k, v in ANTES.items())
    assert amb.m.plugin.config.ler("pausado") is True
    assert not amb.rodar("voltar_papel_de_parede").ok


def test_sem_internet_segue_so_a_hora(amb, monkeypatch):
    def caiu(*a, **k):
        raise amb.m.SemInternet("x")
    monkeypatch.setattr(amb.m, "baixar", caiu)
    assert amb.m.clima_agora() == "limpo"
    assert amb.rodar("atualizar_papel_de_parede").mensagem == "Pronto, papel de parede de noite."


def test_fora_do_gnome(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "gsettings", lambda *a: (False, ""))
    r = amb.rodar("atualizar_papel_de_parede")
    assert not r.ok and "GNOME" in r.mensagem


def test_desligar_volta_o_de_antes(amb):
    amb.rodar("atualizar_papel_de_parede")
    desligar(amb)
    assert all(amb.gs.v[k] == v for k, v in ANTES.items())


@pytest.mark.parametrize("clima", ["limpo", "nublado", "chuva", "neve", "tempestade"])
def test_todos_os_climas_desenham(amb, clima):
    for per in amb.m.PERIODOS:
        img = amb.m.desenhar(per, clima)
        assert img.shape == (90, 160, 3) and img.dtype == np.uint8


def test_mensagem_com_ceu_nublado(amb):
    amb.codigo = 3                                             # nublado
    r = amb.rodar("atualizar_papel_de_parede")
    assert r.ok and r.mensagem == "Pronto, papel de parede de noite com céu nublado."
