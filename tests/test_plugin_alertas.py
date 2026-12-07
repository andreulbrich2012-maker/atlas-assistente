"""Plugin oficial Alertas (plugins/exemplos/alertas), sem rede: respostas gravadas do INMET
(avisos ativos + RSS), do USGS (terremotos do dia) e do geocoding do Open-Meteo em
tests/fixtures/alertas (06/12/2026 às 23h; havia um aviso amarelo de tempestade para Florianópolis
no dia 07). Os terremotos "perto" são acrescentados pelo teste, marcados como falsos."""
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

FIX = RAIZ / "tests" / "fixtures" / "alertas"
EXEMPLOS = RAIZ / "plugins" / "exemplos"
AGORA = datetime(2026, 12, 7, 2, 10, tzinfo=timezone.utc)       # 23h10 em Brasília (noite)
DIA = datetime(2026, 12, 7, 13, 0, tzinfo=timezone.utc)         # 10h em Brasília
FRASE = "Alerta amarelo de tempestade em Florianópolis, amanhã, o dia todo. Fonte: INMET."


def ler(nome) -> bytes:
    return (FIX / nome).read_bytes()


def terremoto_falso(ident, mag, lat, lon, lugar="teste"):
    return {"type": "Feature", "id": ident,
            "properties": {"mag": mag, "place": lugar, "time": int(AGORA.timestamp() * 1000)},
            "geometry": {"type": "Point", "coordinates": [lon, lat, 10.0]}}


class Rede:
    def __init__(self, m):
        self.m, self.urls, self.fora = m, [], set()
        self.inmet = json.loads(ler("inmet_ativos.json"))
        self.usgs = json.loads(ler("usgs_2.5_day.json"))
        self.rss = ler("inmet_rss.xml")

    def __call__(self, url, tempo=15.0):
        self.urls.append(url)
        if any(f in url for f in self.fora) or "tudo" in self.fora:
            raise self.m.SemInternet("sem rede no teste")
        if "geocoding" in url:
            return ler("geocoding_florianopolis.json")
        if url.endswith("/avisos/rss"):
            return self.rss
        if url.endswith("/avisos/ativos"):
            return json.dumps(self.inmet).encode()
        if "earthquake" in url:
            return json.dumps(self.usgs).encode()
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
    assert car.ligar("alertas").ok, car.plugins["alertas"].erro
    m = sys.modules["atlas_plugins_alertas.principal"]
    rede = Rede(m)
    monkeypatch.setattr(m, "baixar", rede)
    monkeypatch.setattr(m, "_agora", lambda: DIA)
    m._cache.clear()

    class A:
        pass
    a = A()
    a.car, a.m, a.rede, a.ilha, a.voz = car, m, rede, ilha, voz
    a.rodar = lambda **kw: car.registro.ferramentas["tem_alerta"].funcao(**kw)
    yield a
    for info in car.plugins.values():
        if info.estado == mod.LIGADO:
            car._desligar(info)


def test_manifesto_oficial_obrigatorio():
    info = mod.ler_manifesto(EXEMPLOS / "alertas", oficial=True)
    assert info.estado != mod.QUEBRADO, info.erro
    assert info.obrigatorio and info.para == ["todos"] and info.exemplos
    chaves = {c["chave"]: c for c in info.configuracoes}
    assert {"cidade", "tempo_severo", "calor", "terremoto", "de_noite"} <= set(chaves)
    assert chaves["de_noite"]["padrao"] == "graves"


def test_tem_alerta_inmet_com_fonte(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "_agora", lambda: AGORA)
    r = amb.rodar()
    assert r.ok and r.mensagem == FRASE
    assert amb.ilha[-1] == "⚠️ " + FRASE
    assert [a["fonte"] for a in r.dados["alertas"]] == ["INMET"]


def test_aviso_em_andamento_diz_ate_quando(amb):
    r = amb.rodar()            # 10h do dia 07: o aviso já começou
    assert r.mensagem == "Alerta amarelo de tempestade em Florianópolis, até as 23h59. Fonte: INMET."


def test_cidade_sem_aviso_nao_inventa(amb):
    amb.rede.inmet["hoje"], amb.rede.inmet["futuro"] = [], []
    r = amb.rodar()
    assert r.ok and r.mensagem == "Nenhum alerta oficial para Florianópolis agora. Fonte: INMET e USGS."
    assert r.dados["alertas"] == []


def test_aviso_que_ja_acabou_nao_conta(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "_agora", lambda: datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc))
    assert amb.rodar().mensagem.startswith("Nenhum alerta oficial")


def test_poligono_sem_nome_da_cidade(amb):
    cid = {"nome": "Lugar", "uf": "", "lat": -27.59667, "lon": -48.54917, "pais": "BR"}
    assert [a["cor"] for a in amb.m.avisos_inmet(cid)] == ["amarelo"]       # só pelo polígono
    longe = {"nome": "Mar", "uf": "", "lat": 0.0, "lon": -20.0, "pais": "BR"}
    assert amb.m.avisos_inmet(longe) == []


def test_severidade_e_calor(amb):
    aviso = dict(amb.rede.inmet["futuro"][0])
    aviso.update(id=1, id_aviso=1, descricao="Onda de Calor", severidade="Grande Perigo",
                 municipios="Florianópolis - SC (4205407)", poligono="{}",
                 inicio="2026-12-07 00:00", fim="2026-12-09 23:59")
    amb.rede.inmet["hoje"].append(aviso)
    cid = amb.m.achar_cidade("Florianópolis, SC")
    tudo = amb.m.avisos_inmet(cid)
    assert [(a["cor"], a["tipo"]) for a in tudo] == [("vermelho", "calor"), ("amarelo", "tempo_severo")]
    assert [a["tipo"] for a in amb.m.avisos_inmet(cid, {"tempo_severo"})] == ["tempo_severo"]


def test_terremotos_filtrados_por_distancia_e_magnitude(amb):
    f = amb.rede.usgs["features"]
    f.append(terremoto_falso("falso1", 4.1, -26.85, -49.04, "100 km N of Teste"))   # perto, conta
    f.append(terremoto_falso("falso2", 2.8, -27.9, -48.6))                       # fraco, não
    f.append(terremoto_falso("falso3", 5.5, -18.0, -48.5))                       # 1070 km, M5.5: não
    f.append(terremoto_falso("falso4", 7.1, -33.0, -71.0, "Valparaíso, Chile"))  # 2230 km, M7: conta
    cid = amb.m.achar_cidade("Florianópolis, SC")
    t = amb.m.terremotos(cid)
    assert [x["chave"] for x in t] == ["usgs:falso4", "usgs:falso1"]
    assert amb.m.frase(t[1], "Florianópolis") == \
        "Terremoto de magnitude 4,1 a 96 km daqui, em Teste. Fonte: USGS."
    assert t[0]["cor"] == "amarelo"


def test_feed_real_do_usgs_sem_terremoto_perto(amb):
    cid = amb.m.achar_cidade("Florianópolis, SC")
    assert amb.m.terremotos(cid) == []


def test_avisa_uma_vez_so(amb):
    assert amb.m.checar() == ["Alerta amarelo de tempestade em Florianópolis, até as 23h59. Fonte: INMET."]
    assert len(amb.voz) == 1 and "Fonte: INMET" in amb.voz[0]
    amb.m._cache.clear()
    assert amb.m.checar() == []                                    # não repete
    assert len(amb.voz) == 1
    # o INMET subiu a severidade: avisa de novo
    for a in amb.rede.inmet["futuro"]:
        if "Florianópolis - SC" in a["municipios"]:
            a["severidade"] = "Perigo"
    amb.m._cache.clear()
    assert amb.m.checar() == ["Alerta laranja de tempestade em Florianópolis, até as 23h59. Fonte: INMET."]
    assert len(amb.voz) == 2


def test_avisados_ficam_guardados_entre_religadas(amb, monkeypatch):
    amb.m.checar()
    amb.car._desligar(amb.car.plugins["alertas"])
    assert amb.car.ligar("alertas").ok
    m = sys.modules["atlas_plugins_alertas.principal"]
    monkeypatch.setattr(m, "baixar", amb.rede)
    monkeypatch.setattr(m, "_agora", lambda: DIA)
    assert m.checar() == [] and len(amb.voz) == 1


def test_de_noite_amarelo_so_na_ilha(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "_agora", lambda: AGORA)
    assert amb.m.checar() == [FRASE]
    assert amb.voz == [] and amb.ilha[-1] == "⚠️ " + FRASE


def test_de_noite_laranja_fala(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "_agora", lambda: AGORA)
    for a in amb.rede.inmet["futuro"]:
        if "Florianópolis - SC" in a["municipios"]:
            a["severidade"] = "Perigo"
    amb.m.checar()
    assert len(amb.voz) == 1 and amb.voz[0].startswith("Alerta laranja")


def test_de_noite_nenhum(amb, monkeypatch):
    assert amb.car.salvar_config("alertas", {"de_noite": "nenhum"}).ok
    monkeypatch.setattr(amb.m, "_agora", lambda: AGORA)
    for a in amb.rede.inmet["futuro"]:
        a["severidade"] = "Grande Perigo"
    amb.m.checar()
    assert amb.voz == [] and amb.ilha[-1].startswith("⚠️ Alerta vermelho")


def test_tipo_desligado_nao_avisa(amb):
    assert amb.car.salvar_config("alertas", {"tempo_severo": False, "terremoto": False}).ok
    assert amb.m.checar() == []
    assert not any("earthquake" in u for u in amb.rede.urls)


def test_rss_igual_nao_baixa_o_json_grande(amb):
    amb.m.checar()
    antes = sum(u.endswith("/avisos/ativos") for u in amb.rede.urls)
    with amb.m._trava:
        amb.m._cache.pop("inmet")                                  # passou o cache de 10 min
    amb.m.checar()
    assert sum(u.endswith("/avisos/ativos") for u in amb.rede.urls) == antes == 1


def test_sem_internet(amb):
    amb.rede.fora.add("tudo")
    r = amb.rodar()
    assert not r.ok and "sem internet" in r.mensagem
    assert amb.m.checar() == [] and amb.voz == []


def test_uma_fonte_fora_diz_qual(amb):
    amb.rede.fora.add("earthquake")
    r = amb.rodar()
    assert r.ok and r.mensagem.endswith("Não consegui ver o USGS agora.")
    assert "Fonte: INMET" in r.mensagem
