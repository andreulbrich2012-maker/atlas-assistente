"""Plugin oficial Clima (plugins/exemplos/clima), sem rede: respostas do Open-Meteo gravadas
em tests/fixtures/clima (Florianópolis, 06/12/2026 às 23h)."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from config import ajustes                                   # noqa: E402
from executor.registro import Registro                       # noqa: E402
from plugins import carregador as mod                        # noqa: E402

FIX = RAIZ / "tests" / "fixtures" / "clima"
EXEMPLOS = RAIZ / "plugins" / "exemplos"
AGORA = datetime(2026, 12, 7, 2, 10, tzinfo=timezone.utc)       # 23h10 em Brasília


def fixture(nome):
    return json.loads((FIX / nome).read_text(encoding="utf-8"))


class Rede:
    """Troca o baixar() do plugin: responde com as fixtures e conta as chamadas."""

    def __init__(self, m):
        self.m, self.urls, self.offline = m, [], False
        self.previsao = fixture("previsao_florianopolis.json")

    def __call__(self, url, tempo=8.0):
        self.urls.append(url)
        if self.offline:
            raise self.m.SemInternet("sem rede no teste")
        if "geocoding" in url:
            return fixture("geocoding_florianopolis.json")
        if "forecast" in url:
            return json.loads(json.dumps(self.previsao))
        raise AssertionError(url)


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(mod, "_usuario", lambda: {"nome": "Ana", "cidade": "Florianópolis, SC"})
    ilha, voz = [], []
    car = mod.Carregador(Registro(pasta_dados=tmp_path, modulos=[]),
                         pasta_plugins=tmp_path / "plugins", pasta_dados=tmp_path / "dados",
                         mostrar=lambda t: ilha.append(t) or True, pastas_oficiais=[EXEMPLOS])
    car.avisar_voz = voz.append
    assert car.ligar("clima").ok, car.plugins["clima"].erro
    m = sys.modules["atlas_plugins_clima.principal"]
    rede = Rede(m)
    monkeypatch.setattr(m, "baixar", rede)
    monkeypatch.setattr(m, "_agora", lambda: AGORA)
    m._cache.clear()

    class A:
        pass
    a = A()
    a.car, a.m, a.rede, a.ilha, a.voz = car, m, rede, ilha, voz
    a.rodar = lambda nome, **kw: car.registro.ferramentas[nome].funcao(**kw)
    yield a
    for info in car.plugins.values():
        if info.estado == mod.LIGADO:
            car._desligar(info)


def test_manifesto_oficial_obrigatorio():
    info = mod.ler_manifesto(EXEMPLOS / "clima", oficial=True)
    assert info.estado != mod.QUEBRADO, info.erro
    assert info.obrigatorio and info.para == ["todos"] and info.exemplos
    assert info.permissoes == ["internet"]
    chaves = {c["chave"]: c for c in info.configuracoes}
    assert chaves["unidade"]["tipo"] == "escolha" and chaves["unidade"]["padrao"] == "c"
    assert chaves["avisar_chuva"]["tipo"] == "liga_desliga"
    assert chaves["cidade"]["tipo"] == "texto"


def test_ferramentas_registradas(amb):
    nomes = {"clima_agora", "clima_hoje", "previsao_dias", "vai_chover", "nascer_por_do_sol",
             "fase_da_lua"}
    assert nomes <= set(amb.car.registro.ferramentas)


def test_agora(amb):
    r = amb.rodar("clima_agora")
    assert r.ok and r.mensagem == "Em Florianópolis: 22 graus, garoa."
    assert amb.ilha[-1].startswith("🌡️ 22°C")
    assert r.dados["fonte"] == "Open-Meteo"


def test_hoje_com_chuva_agora(amb):
    r = amb.rodar("clima_hoje")
    assert r.mensagem == "Hoje em Florianópolis: garoa, de 21 a 26 graus. Chuva agora (39%)."


def test_proximos_dias_e_um_dia_da_semana(amb):
    r = amb.rodar("previsao_dias", dias=2)
    assert r.mensagem.startswith("Em Florianópolis. Amanhã: trovoada, 21 a 29, chuva 97%. Terça:")
    r = amb.rodar("previsao_dias", dia_da_semana="sábado")
    assert r.ok and "Sábado:" in r.mensagem and r.mensagem.count(":") == 1


def test_vai_chover_ja_chovendo_diz_quando_para(amb):
    r = amb.rodar("vai_chover")
    assert r.mensagem == "Está chovendo em Florianópolis. Deve parar lá pelas 9h."


def test_vai_chover_hora_a_hora(amb, monkeypatch):
    amb.rede.previsao["current"].update(weather_code=3, precipitation=0)
    monkeypatch.setattr(amb.m, "_agora", lambda: datetime(2026, 12, 7, 3, 10, tzinfo=timezone.utc))
    r = amb.rodar("vai_chover", horas=6)                    # 0h10: a chuva vem à 1h
    assert r.mensagem == "Sim, deve chover lá pelas 1h (63% de chance)."
    amb.m._cache.clear()
    monkeypatch.setattr(amb.m, "_agora", lambda: datetime(2026, 12, 7, 4, 10, tzinfo=timezone.utc))
    assert amb.rodar("vai_chover").mensagem == "Sim, pode chover a qualquer momento (63% de chance)."
    amb.rede.previsao["hourly"]["precipitation_probability"] = [0] * 168
    amb.rede.previsao["hourly"]["precipitation"] = [0] * 168
    amb.rede.previsao["hourly"]["weather_code"] = [0] * 168
    amb.m._cache.clear()
    assert amb.rodar("vai_chover").mensagem == "Não deve chover nas próximas 12 horas."


def test_vai_chover_depois_de_amanha_diz_o_dia(amb):
    """Olhando 48 h, chuva só depois de amanhã: diz o dia, não só a hora."""
    amb.rede.previsao["current"].update(weather_code=3, precipitation=0)
    h = amb.rede.previsao["hourly"]
    n = len(h["time"])
    h["precipitation_probability"], h["precipitation"], h["weather_code"] = [0] * n, [0] * n, [0] * n
    i = h["time"].index("2026-12-08T15:00")                  # agora é domingo, 06/12, 23h10
    h["precipitation_probability"][i], h["precipitation"][i], h["weather_code"][i] = 80, 2.0, 63
    r = amb.rodar("vai_chover", horas=48)
    assert r.mensagem == "Sim, deve chover terça lá pelas 15h (80% de chance).", r.mensagem


def test_sol(amb):
    assert amb.rodar("nascer_por_do_sol").mensagem == \
        "Hoje o sol nasce às 5h12 e se põe às 19h10."
    assert amb.rodar("nascer_por_do_sol", amanha=True).mensagem == \
        "Amanhã o sol nasce às 5h12 e se põe às 19h11."


def test_lua_sem_internet(amb):
    amb.rede.offline = True
    r = amb.rodar("fase_da_lua", data="2025-01-13")          # lua cheia de verdade
    assert r.ok and r.mensagem.startswith("Nesse dia a lua está cheia.")
    assert amb.rodar("fase_da_lua", data="2025-01-29").dados["fase"] == "nova"
    assert amb.rodar("fase_da_lua", data="2025-01-21").dados["fase"] == "quarto minguante"
    assert amb.rede.urls == []
    assert amb.rodar("fase_da_lua").ok


def test_cache_de_10_minutos(amb):
    amb.rodar("clima_agora")
    amb.rodar("clima_hoje")
    amb.rodar("vai_chover")
    assert sum("forecast" in u for u in amb.rede.urls) == 1
    assert sum("geocoding" in u for u in amb.rede.urls) == 1      # cidade fica guardada


def test_sem_internet_nao_quebra(amb):
    amb.rede.offline = True
    r = amb.rodar("clima_agora")
    assert not r.ok and "sem internet" in r.mensagem


def test_sem_internet_usa_previsao_recente(amb, monkeypatch):
    amb.rodar("clima_agora")
    url, (quando, dados) = next((u, v) for u, v in amb.m._cache.items() if "forecast" in u)
    amb.m._cache[url] = (quando - 20 * 60, dados)               # 20 min atrás
    amb.rede.offline = True
    r = amb.rodar("clima_agora")
    assert r.ok and "sem internet; previsão de 20 min atrás" in r.mensagem


def test_sem_cidade_pergunta_e_guarda(amb, monkeypatch):
    monkeypatch.setattr(mod, "_usuario", lambda: {"nome": "", "cidade": ""})
    amb.car._desligar(amb.car.plugins["clima"])               # obrigatório: desliga à força
    assert amb.car.ligar("clima").ok
    m = sys.modules["atlas_plugins_clima.principal"]
    monkeypatch.setattr(m, "baixar", amb.rede)
    monkeypatch.setattr(m, "_agora", lambda: AGORA)
    r = amb.rodar("clima_agora")
    assert not r.ok and r.mensagem == "Qual é a sua cidade? Me fala que eu guardo."
    assert amb.rodar("clima_agora", cidade="Florianópolis").ok
    assert m.cidade_padrao() == "Florianópolis"


def test_fahrenheit(amb):
    assert amb.car.salvar_config("clima", {"unidade": "f"}).ok
    amb.rodar("clima_agora")
    assert "temperature_unit=fahrenheit" in amb.rede.urls[-1]
    assert "°F" in amb.ilha[-1]


def test_aviso_de_chuva_chegando(amb, monkeypatch):
    prev = amb.rede.previsao
    prev["current"].update(weather_code=0, precipitation=0)
    i = prev["hourly"]["time"].index("2026-12-07T15:00")
    prev["hourly"]["weather_code"][i], prev["hourly"]["precipitation"][i] = 61, 1.0
    # 14h20 em Brasília
    monkeypatch.setattr(amb.m, "_agora", lambda: datetime(2026, 12, 7, 17, 20, tzinfo=timezone.utc))
    assert amb.m.checar_chuva() == "Vai chover lá pelas 15h em Florianópolis."
    assert amb.voz == ["Vai chover lá pelas 15h em Florianópolis."]
    assert amb.ilha[-1] == "Vai chover lá pelas 15h em Florianópolis."
    assert amb.m.checar_chuva() == ""                                  # não repete
    assert len(amb.voz) == 1


def test_aviso_de_chuva_de_noite_so_na_ilha(amb, monkeypatch):
    amb.rede.previsao["current"].update(weather_code=3, precipitation=0)
    # 1h10 em Brasília = 4h10 UTC: noite -> não fala, só mostra
    monkeypatch.setattr(amb.m, "_agora", lambda: datetime(2026, 12, 7, 4, 10, tzinfo=timezone.utc))
    assert amb.m.checar_chuva() == "Vai chover lá pelas 2h em Florianópolis."
    assert amb.ilha[-1].startswith("🌧️") and amb.voz == []


def test_aviso_de_chuva_desligado(amb):
    assert amb.car.salvar_config("clima", {"avisar_chuva": False}).ok
    assert amb.m.checar_chuva() == ""
    assert amb.rede.urls == []
