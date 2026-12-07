"""Pacote Agro (plugins/exemplos/agro): chuva, geada, pulverização, caderno de campo, cotações.

tests/fixtures/agro/previsao.json é uma resposta real do Open-Meteo (Rio Verde, GO, gravada em
06/12/2026 com past_days=14); geocoding.json segue o formato documentado da busca de cidades.
"""
import copy
import json
from pathlib import Path

import pytest

from _pacotes_trabalho import ligar, manifesto

FIX = Path(__file__).parent / "fixtures" / "agro"
PREVISAO = json.loads((FIX / "previsao.json").read_text(encoding="utf-8"))
GEO = json.loads((FIX / "geocoding.json").read_text(encoding="utf-8"))


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("agro", tmp_path, monkeypatch, config={"local": "-17.80,-50.92"})


@pytest.fixture
def rede(amb, monkeypatch):
    """Troca a rede: devolve a fixture e guarda as URLs pedidas."""
    pedidos = []
    estado = {"previsao": copy.deepcopy(PREVISAO), "falhar": False}

    def baixar(url, tempo=10.0):
        pedidos.append(url)
        if estado["falhar"]:
            raise amb.m.SemInternet("sem rede")
        return GEO if "geocoding" in url else estado["previsao"]
    amb.m._cache.clear()
    monkeypatch.setattr(amb.m, "baixar", baixar)
    estado["pedidos"] = pedidos
    return estado


def test_manifesto():
    info = manifesto("agro")
    assert info.para == ["produtor rural", "agrônomo"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == ["internet"]
    chaves = {c["chave"] for c in info.configuracoes}
    assert {"local", "vento_max", "vento_min", "umidade_min", "geada_limiar"} <= chaves


def test_chuva_acumulada_e_previsao(amb, rede):
    r = amb.rodar("agro_chuva", dias_passados=7, dias_previsao=3)
    assert r.ok and r.dados["acumulado_mm"] == 44.8 and r.dados["dias"] == 7
    assert "choveu 44,8 milímetros" in r.mensagem
    assert "hoje 23,7 milímetros" in r.mensagem and "past_days=31" in rede["pedidos"][0]
    assert "latitude=-17.8" in rede["pedidos"][0]
    r = amb.rodar("agro_chuva", dias_passados=30)
    assert "Só tenho 15 dias" in r.mensagem


def test_geada(amb, rede):
    r = amb.rodar("agro_geada")
    assert r.ok and "Sem risco de geada" in r.mensagem and r.dados["risco"] == []
    mins = rede["previsao"]["daily"]["temperature_2m_min"]
    i = rede["previsao"]["daily"]["time"].index("2026-12-09")
    mins[i], mins[i + 1] = 2.0, -1.5
    amb.m._cache.clear()
    r = amb.rodar("agro_geada")
    assert "quarta (09/12) mínima de 2 graus (risco)" in r.mensagem
    assert "quinta (10/12) mínima de -1,5 graus (risco alto)" in r.mensagem


def test_geada_sem_minimas_nao_quebra(amb, rede):
    """Previsão com as mínimas em branco (null): responde com educação em vez de dar erro."""
    d = rede["previsao"]["daily"]
    d["temperature_2m_min"] = [None] * len(d["temperature_2m_min"])
    r = amb.rodar("agro_geada")
    assert not r.ok and "sem as temperaturas mínimas" in r.mensagem


def test_janela_pulverizacao(amb, rede):
    r = amb.rodar("agro_pulverizacao", horas=24)
    assert r.ok and r.dados["janelas"] == [("2026-12-08T00:00:00", "2026-12-08T06:00:00")]
    assert "amanhã das 0h às 6h (vento até 8,1 km/h)" in r.mensagem and "bula" in r.mensagem
    # mais exigente com chuva depois: 6h e 7h já saíram por causa da garoa das 8h
    amb.m.plugin._contexto.configuracoes["horas_sem_chuva"] = 0
    r = amb.rodar("agro_pulverizacao", horas=24)
    assert r.dados["janelas"] == [("2026-12-08T00:00:00", "2026-12-08T08:00:00")]
    amb.m.plugin._contexto.configuracoes["vento_max"] = 3
    r = amb.rodar("agro_pulverizacao", horas=24)
    assert r.dados["janelas"] == [] and "não vi janela boa" in r.mensagem


def test_sem_internet(amb, rede):
    rede["falhar"] = True
    r = amb.rodar("agro_chuva")
    assert not r.ok and "sem internet" in r.mensagem
    assert not amb.rodar("agro_pulverizacao").ok


def test_cidade_com_estado(amb, rede):
    amb.m.plugin._contexto.configuracoes["local"] = "Rio Verde, GO"
    r = amb.rodar("agro_chuva")
    assert r.ok and "Rio Verde" in r.mensagem
    assert "latitude=-17.7981" in rede["pedidos"][-1]


def test_caderno_de_campo_e_carencia(amb):
    r = amb.rodar("agro_manejo_registrar", talhao="3", atividade="aplicação de fungicida",
                  produto="Fungicida X", dose="0,5 L/ha", data="05/12", carencia_dias=30)
    assert r.ok and r.dados["libera"] == "2027-01-04"
    assert "Colheita liberada a partir de segunda, 04/01/2027" in r.mensagem and "bula" in r.mensagem
    amb.rodar("agro_manejo_registrar", talhao="talhão 3", atividade="adubação de cobertura",
              produto="ureia", dose="150 kg/ha", data="hoje")
    amb.rodar("agro_manejo_registrar", talhao="Baixada", atividade="herbicida", produto="H",
              data="01/11/2026", carencia_dias=7)
    r = amb.rodar("agro_talhao", talhao="3")
    assert r.mensagem.startswith("Talhão 3: hoje: adubação de cobertura com ureia 150 kg/ha")
    assert "liberada só a partir de segunda, 04/01/2027" in r.mensagem
    assert "Carência cumprida" in amb.rodar("agro_talhao", talhao="baixada").mensagem
    r = amb.rodar("agro_talhao")
    assert r.mensagem == "Em carência: talhão 3 até domingo, 03/01/2027 por Fungicida X."
    assert not amb.rodar("agro_talhao", talhao="9").ok
    assert not amb.rodar("agro_manejo_registrar", talhao="1", atividade="x", data="sei lá").ok


def test_cotacao_manual(amb):
    assert "Ainda não tem" in amb.rodar("agro_cotacao", acao="ver").mensagem
    assert not amb.rodar("agro_cotacao", acao="registrar", produto="soja").ok
    amb.rodar("agro_cotacao", acao="registrar", produto="soja", valor=130, unidade="saca de 60 kg", praca="cooperativa")
    amb.rodar("agro_cotacao", acao="registrar", produto="Soja", valor=136.5, unidade="saca de 60 kg", praca="cooperativa")
    r = amb.rodar("agro_cotacao", acao="ver", produto="soja")
    assert "R$ 136,50 a saca de 60 kg em cooperativa" in r.mensagem and "Subiu 5%" in r.mensagem
    amb.rodar("agro_cotacao", acao="registrar", produto="milho", valor=60)
    assert "milho R$ 60,00" in amb.rodar("agro_cotacao", acao="ver").mensagem
