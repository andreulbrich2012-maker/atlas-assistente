"""Plugin Mapas: Nominatim e OSRM gravados em tests/fixtures/mapas (06/12/2026)."""
import json
import urllib.parse

import pytest

from tests._plugin_d import RAIZ, ligar, manifesto

FIX = RAIZ / "tests" / "fixtures" / "mapas"


def fx(nome):
    return json.loads((FIX / nome).read_text(encoding="utf-8"))


@pytest.fixture
def amb(tmp_path, monkeypatch):
    rede = {"urls": [], "offline": False}
    abertos = []

    def pedir(url):
        rede["urls"].append(url)
        if rede["offline"]:
            raise m_.SemInternet("x")
        if "nominatim" in url:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["q"][0].lower()
            if "rodovi" in q and "joinville" in q:
                return fx("nominatim_rodoviaria_joinville.json")
            if q.startswith("florianópolis") or q.startswith("centro, florianópolis"):
                return fx("nominatim_florianopolis.json")
            return []
        if "routed-foot" in url:
            return fx("osrm_ape.json")
        if "project-osrm" in url:
            return fx("osrm_carro.json")
        return {"code": "NoRoute"}

    m_ = None

    def antes(m):
        nonlocal m_
        m_ = m
        monkeypatch.setattr(m, "pedir", pedir)
        monkeypatch.setattr(m, "abrir", abertos.append)

    a = ligar("mapas", tmp_path, monkeypatch, antes=antes,
              usuario={"nome": "Ana", "cidade": "Florianópolis, SC"})
    a.rede, a.abertos = rede, abertos
    yield a
    a.desligar()


def test_manifesto(amb):
    info = manifesto("mapas")
    assert info.permissoes == ["internet"]
    assert set(amb.ferramentas) == {"onde_fica", "quanto_tempo_ate", "abrir_rota"}


def test_onde_fica_com_distancia_e_cache(amb):
    r = amb.rodar("onde_fica", lugar="rodoviária, Joinville")
    assert r.ok and r.mensagem.startswith("Estação Rodoviária Central")
    assert "Fica a uns 1" in r.mensagem and "km em linha reta" in r.mensagem
    n = len(amb.rede["urls"])
    amb.rodar("onde_fica", lugar="rodoviária, Joinville")
    assert len(amb.rede["urls"]) == n                         # veio do cache
    assert not amb.rodar("onde_fica", lugar="lugar que não existe").ok


def test_tempo_de_carro_e_a_pe(amb):
    r = amb.rodar("quanto_tempo_ate", destino="rodoviária, Joinville")
    assert r.mensagem == ("Até Estação Rodoviária Central: 1h50 de carro (142 km), sem contar "
                          "o trânsito.")
    r = amb.rodar("quanto_tempo_ate", destino="rodoviária, Joinville", modo="a_pe")
    assert r.mensagem == "Até Estação Rodoviária Central: 1 dia e 10 horas a pé (157 km)."


def test_partida_das_configuracoes(amb):
    amb.configurar(partida="Centro, Florianópolis")
    assert amb.rodar("quanto_tempo_ate", destino="rodoviária, Joinville").ok
    assert any("Centro%2C+Florian" in u for u in amb.rede["urls"])


def test_sem_internet(amb):
    amb.rede["offline"] = True
    assert "internet" in amb.rodar("quanto_tempo_ate", destino="Itajaí").mensagem
    assert "internet" in amb.rodar("onde_fica", lugar="Itajaí").mensagem


def test_abrir_rota_google_maps(amb):
    r = amb.rodar("abrir_rota", destino="Shopping Central, Joinville")
    assert r.ok and "trânsito de agora" in r.mensagem
    url = amb.abertos[-1]
    assert url.startswith("https://www.google.com/maps/dir/?api=1&destination=Shopping")
    assert "travelmode=driving" in url and "origin" not in url
    amb.rodar("abrir_rota", destino="Blumenau", so_mostrar=True)
    assert amb.abertos[-1] == "https://www.google.com/maps/search/?api=1&query=Blumenau"


def test_tempo_falado_de_dias(amb):
    assert amb.m._tempo(24 * 3600) == "1 dia"
    assert amb.m._tempo(25 * 3600) == "1 dia e 1 hora"
    assert amb.m._tempo(50 * 3600) == "2 dias e 2 horas"
