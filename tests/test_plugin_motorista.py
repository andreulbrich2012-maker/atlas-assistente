"""Pacote Motorista e entregas (plugins/exemplos/motorista)."""
import time
from datetime import datetime

import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("motorista", tmp_path, monkeypatch, config={"apps": "Uber, 99, iFood"})


def test_manifesto():
    info = manifesto("motorista")
    assert info.para == ["motorista", "entregador"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    assert {"pausa_minutos", "apps"} <= {c["chave"] for c in info.configuracoes}


def test_ganhos_e_resumo(amb):
    r = amb.rodar("motorista_ganho", valor=32, app="uber", km=16, minutos=30)
    assert r.ok and "R$ 2,00 por km" in r.mensagem and "Hoje já são R$ 32,00" in r.mensagem
    amb.rodar("motorista_ganho", valor=18, app="ifood", km=4, minutos=30)
    amb.rodar("motorista_ganho", valor=100, app="99", data="ontem")
    r = amb.rodar("motorista_resumo")
    assert "Hoje você fez R$ 50,00 em 2 corridas (Uber R$ 32,00, iFood R$ 18,00)" in r.mensagem
    assert r.dados["reais_km"] == 2.5 and r.dados["reais_hora"] == 50
    assert "R$ 2,50 por km e R$ 50,00 por hora" in r.mensagem
    r = amb.rodar("motorista_resumo", periodo="semana")      # segunda: semana = só hoje
    assert r.dados["total"] == 50
    assert amb.rodar("motorista_resumo", periodo="ontem").dados["total"] == 100
    assert amb.rodar("motorista_resumo", periodo="mes").dados["total"] == 150
    assert not amb.rodar("motorista_ganho", valor=0).ok


def test_resumo_vazio(amb):
    assert "Nenhum ganho" in amb.rodar("motorista_resumo").mensagem


def test_abastecer_consumo_e_custo(amb):
    r = amb.rodar("motorista_abastecer", litros=40, valor=240, odometro=10000)
    assert "próximo tanque cheio" in r.mensagem
    amb.rodar("motorista_abastecer", litros=10, valor=60, odometro=10150, tanque_cheio=False)
    r = amb.rodar("motorista_abastecer", litros=20, valor=120, odometro=10400)
    # 400 km com 30 L (10 + 20) = 13,3 km/L; R$ 180 / 400 km = R$ 0,45/km
    assert r.dados["km_l"] == 13.33 and r.dados["custo_km"] == 0.45
    assert "400 km, 13,3 km por litro, R$ 0,45 por km" in r.mensagem
    assert not amb.rodar("motorista_abastecer", litros=10, valor=60, odometro=9000).ok
    amb.rodar("motorista_ganho", valor=60, km=20)
    r = amb.rodar("motorista_resumo")
    assert r.dados["combustivel"] == 9 and "sobra R$ 51,00" in r.mensagem


def test_etanol_regra_70(amb):
    r = amb.rodar("motorista_etanol_ou_gasolina", preco_etanol=3.99, preco_gasolina=5.89)
    assert r.dados["melhor"] == "etanol" and r.dados["metodo"] == "70%" and "68%" in r.mensagem
    r = amb.rodar("motorista_etanol_ou_gasolina", preco_etanol=4.50, preco_gasolina=5.89)
    assert r.dados["melhor"] == "gasolina"
    assert not amb.rodar("motorista_etanol_ou_gasolina", preco_etanol=0, preco_gasolina=5).ok


def test_etanol_pelo_consumo_medido(amb):
    amb.rodar("motorista_abastecer", litros=40, valor=160, odometro=1000, combustivel="etanol")
    amb.rodar("motorista_abastecer", litros=40, valor=160, odometro=1280, combustivel="etanol")   # 7 km/L
    amb.rodar("motorista_abastecer", litros=40, valor=240, odometro=1700, combustivel="gasolina")  # 10,5 (mistura)
    amb.rodar("motorista_abastecer", litros=40, valor=240, odometro=2100, combustivel="gasolina")  # 10 km/L
    r = amb.rodar("motorista_etanol_ou_gasolina", preco_etanol=4.0, preco_gasolina=5.5)
    # etanol 4/7 = 0,571/km; gasolina 5,5/10,25 = 0,537/km -> gasolina (a regra dos 70% diria etanol)
    assert r.dados["metodo"] == "consumo" and r.dados["melhor"] == "gasolina"


def test_turno_e_aviso_de_pausa(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "SEGUNDOS_POR_MINUTO", 0.01)
    amb.m.plugin._contexto.configuracoes["pausa_minutos"] = 15            # 0,15 s no teste
    r = amb.rodar("motorista_turno", acao="comecar")
    assert "a cada 15 minutos" in r.mensagem and "13.103/2015" in r.mensagem
    assert "já está" in amb.rodar("motorista_turno", acao="comecar").mensagem
    limite = time.time() + 3
    while not amb.voz and time.time() < limite:
        time.sleep(0.05)
    assert amb.voz and "pausa" in amb.voz[0]
    monkeypatch.setattr(amb.base, "agora", lambda: datetime(2026, 12, 7, 14, 30))
    amb.rodar("motorista_ganho", valor=90)
    assert "4h30" in amb.rodar("motorista_turno", acao="status").mensagem
    r = amb.rodar("motorista_turno", acao="encerrar")
    assert "Turno encerrado: 4h30 rodando, R$ 90,00 ganhos, R$ 20,00 por hora" in r.mensagem
    amb.m._thread.join(2)
    assert not amb.m._thread.is_alive()
    assert not amb.rodar("motorista_turno", acao="encerrar").ok
    assert amb.rodar("motorista_resumo").dados["minutos"] == 270


def test_rota(amb, monkeypatch):
    abertos = []
    monkeypatch.setattr(amb.m.webbrowser, "open", lambda url: abertos.append(url) or True)
    r = amb.rodar("motorista_rota", paradas=["Rua A, 10", "Rua B, 20", "Rua C, 30"], origem="Centro")
    assert "3 paradas" in r.mensagem
    url = abertos[0]
    assert url.startswith("https://www.google.com/maps/dir/?api=1")
    assert "destination=Rua%20C%2C%2030" in url and "waypoints=Rua%20A%2C%2010%7CRua%20B%2C%2020" in url
    assert "origin=Centro" in url
    assert not amb.rodar("motorista_rota", paradas=[]).ok
    assert not amb.rodar("motorista_rota", paradas=[str(i) for i in range(11)]).ok
