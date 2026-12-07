"""Plugin oficial "casa": Home Assistant (API REST falsa, respostas gravadas no formato real)
e Tuya local (tinytuya falso). Sem rede."""
import sys
import types

import pytest
import requests

from aparelhos_comum import ambiente, modulo

ESTADOS = [
    {"entity_id": "light.quarto", "state": "off", "attributes": {"friendly_name": "Luz do quarto"}},
    {"entity_id": "light.sala", "state": "on", "attributes": {"friendly_name": "Luz da sala",
                                                             "brightness": 255}},
    {"entity_id": "switch.tomada_ventilador", "state": "on",
     "attributes": {"friendly_name": "Tomada do ventilador"}},
    {"entity_id": "climate.ar_quarto", "state": "cool",
     "attributes": {"friendly_name": "Ar do quarto", "temperature": 22}},
    {"entity_id": "lock.porta", "state": "locked", "attributes": {"friendly_name": "Fechadura da porta"}},
    {"entity_id": "sensor.temperatura", "state": "25", "attributes": {"friendly_name": "Temperatura"}},
]


class Resposta:
    def __init__(self, dados=None, codigo=200):
        self.dados, self.status_code = dados, codigo

    def json(self):
        return self.dados

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(self.status_code)


@pytest.fixture
def ha(tmp_path, monkeypatch):
    pedidos = []

    def get(url, headers=None, timeout=None):
        pedidos.append(("GET", url, headers))
        return Resposta(ESTADOS)

    def post(url, headers=None, json=None, timeout=None):
        pedidos.append(("POST", url, json))
        return Resposta([])
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(requests, "post", post)
    a = ambiente("casa", tmp_path, monkeypatch, config={"ha_endereco": "10.0.0.10:8123"})
    a.plugin._contexto.token = lambda servico: "tok-de-teste" if servico == "home_assistant" else None
    a.pedidos = pedidos
    yield a
    a.fechar()


def _posts(amb):
    return [(u.split("/api/services/")[1], j) for m, u, j in amb.pedidos if m == "POST"]


def test_liga_e_desliga_pelo_nome(ha):
    r = ha.usar("ligar_aparelho_casa", nome="luz do quarto")
    assert r.ok and r.mensagem == "Liguei Luz do quarto.", r.mensagem
    assert _posts(ha) == [("homeassistant/turn_on", {"entity_id": "light.quarto"})]
    get = next(p for p in ha.pedidos if p[0] == "GET")
    assert get[1] == "http://10.0.0.10:8123/api/states"
    assert get[2]["Authorization"] == "Bearer tok-de-teste"
    assert ha.usar("desligar_aparelho_casa", nome="ventilador").ok
    assert _posts(ha)[-1] == ("homeassistant/turn_off", {"entity_id": "switch.tomada_ventilador"})


def test_fechadura_nunca(ha):
    r = ha.usar("desligar_aparelho_casa", nome="fechadura da porta")
    assert not r.ok and _posts(ha) == []


def test_ajustar_brilho_e_ar(ha):
    assert ha.usar("ajustar_aparelho_casa", nome="luz da sala", brilho=30).ok
    assert ha.usar("ajustar_aparelho_casa", nome="ar do quarto", temperatura=23).ok
    assert _posts(ha) == [("light/turn_on", {"entity_id": "light.sala", "brightness_pct": 30}),
                          ("climate/set_temperature", {"entity_id": "climate.ar_quarto",
                                                       "temperature": 23.0})]


def test_estado(ha):
    assert ha.usar("estado_casa", nome="ar do quarto").mensagem == "Ar do quarto está gelando, em 22 graus."
    tudo = ha.usar("estado_casa")
    assert tudo.ok and "Luz da sala" in tudo.mensagem and "Luz do quarto" not in tudo.mensagem


def test_sem_configuracao(tmp_path, monkeypatch):
    a = ambiente("casa", tmp_path, monkeypatch)
    try:
        r = a.usar("ligar_aparelho_casa", nome="luz")
        assert not r.ok and "Configurar" in r.mensagem
    finally:
        a.fechar()


def test_ha_fora_do_ar(ha, monkeypatch):
    def caiu(*a, **k):
        raise requests.ConnectionError("fora")
    monkeypatch.setattr(requests, "get", caiu)
    r = ha.usar("ligar_aparelho_casa", nome="luz do quarto")
    assert not r.ok and "não respondeu" in r.mensagem


def test_tuya_direto(tmp_path, monkeypatch):
    feitos = []

    class Aparelho:
        def __init__(self, id_, ip, chave):
            self.id = id_

        def set_version(self, v):
            feitos.append(("versao", v))

        def set_socketTimeout(self, t):
            pass

        def turn_on(self):
            feitos.append(("on", self.id))
            return {"dps": {"1": True}}

        def turn_off(self):
            feitos.append(("off", self.id))

        def status(self):
            return {"dps": {"1": True}}
    monkeypatch.setitem(sys.modules, "tinytuya", types.SimpleNamespace(OutletDevice=Aparelho))
    a = ambiente("casa", tmp_path, monkeypatch, config={
        "tuya_aparelhos": "Luz do quarto = abc123, 10.0.0.50, chave1\nTomada = def, 10.0.0.51, k2, 3.4"})
    try:
        assert modulo(a)["tuya_lista"]("x = 1, 2")== []
        assert a.usar("ligar_aparelho_casa", nome="luz do quarto").ok
        assert ("on", "abc123") in feitos and ("versao", 3.3) in feitos
        assert a.usar("estado_casa", nome="luz do quarto").mensagem == "Luz do quarto está ligado."
        assert a.usar("desligar_aparelho_casa", nome="tomada").ok and ("versao", 3.4) in feitos
        # versão escrita errada não derruba a lista; erro do aparelho não vira "desligado"
        assert modulo(a)["tuya_lista"]("Luz = a, 1.2.3.4, k, v3.4")[0]["versao"] == 3.3
        Aparelho.status = lambda self: {"Error": "Network Error: Device Unreachable", "Err": "905"}
        r = a.usar("estado_casa", nome="luz do quarto")
        assert not r.ok and r.mensagem == "Luz do quarto não respondeu."
    finally:
        a.fechar()
