"""Plugin Viagem: Open-Meteo gravado em tests/fixtures/viagem (06/12/2026)."""
import json
import time
import urllib.parse
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from tests._plugin_d import RAIZ, ligar, manifesto

FIX = RAIZ / "tests" / "fixtures" / "viagem"


def fx(n):
    return json.loads((FIX / n).read_text(encoding="utf-8"))


@pytest.fixture
def amb(tmp_path, monkeypatch):
    rede = {"offline": False, "previsao": True}

    def pedir(url):
        if rede["offline"]:
            raise m_.SemInternet("x")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if "geocoding" in url:
            nome = q["name"][0].lower()
            return fx("geo_campos_do_jordao.json") if "campos do jord" in nome else \
                fx("geo_toquio.json") if "qui" in nome else {}
        if not rede["previsao"]:
            raise m_.SemInternet("x")
        d = fx("previsao_toquio.json")
        return d

    m_ = None

    def antes(m):
        nonlocal m_
        m_ = m
        monkeypatch.setattr(m, "pedir", pedir)
        monkeypatch.setattr(m, "agora", lambda: datetime(2026, 12, 6, 21, 0,
                                                          tzinfo=ZoneInfo("America/Sao_Paulo")))

    a = ligar("viagem", tmp_path, monkeypatch, antes=antes)
    a.rede = rede
    yield a
    a.desligar()


def test_manifesto(amb):
    manifesto("viagem")
    assert set(amb.ferramentas) == {"preparar_viagem", "mala", "ver_viagem", "clima_no_destino",
                                    "fuso_horario", "vigiar_passagem", "passagens"}


def test_viagem_internacional_com_frio_e_chuva(amb):
    r = amb.rodar("preparar_viagem", destino="Tóquio", ida="2026-12-10", dias=5)
    assert r.ok
    assert r.mensagem.startswith("Viagem para Tóquio em 4 dias, 5 dias. Lá vai fazer de 6 a 14 "
                                 "graus, com chance de chuva em 3 dias. Fuso: 12 horas a mais")
    assert "passaporte válido" in r.mensagem and "visto" in r.mensagem
    mala = r.dados["mala"]
    assert {"casaco", "guarda-chuva", "adaptador de tomada", "6 camisetas"} <= set(mala)
    assert "protetor solar" not in mala


def test_mala_e_ver_viagem(amb):
    assert not amb.rodar("mala", acao="ver").ok
    amb.rodar("preparar_viagem", destino="Campos do Jordão, São Paulo", ida="2026-12-10", dias=3)
    r = amb.rodar("mala", acao="marcar", itens=["casaco", "carregador", "skate"])
    assert r.mensagem.startswith("Marquei: casaco e carregador do celular. Não achei na lista: skate.")
    amb.rodar("mala", acao="adicionar", itens=["skate"])
    assert "skate" in amb.rodar("mala", acao="ver").mensagem
    r = amb.rodar("ver_viagem")
    assert r.mensagem.startswith("Viagem para Campos do Jordão: faltam 4 dias (quinta, 10/12). "
                                 "Documentos: RG ou CNH")


def test_menor_de_idade_e_sem_previsao(amb):
    amb.configurar(menor_de_idade=True)
    amb.rede["previsao"] = False
    r = amb.rodar("preparar_viagem", destino="Campos do Jordão", ida="2026-12-20", dias=2)
    assert "autorização de viagem dos pais" in r.mensagem
    assert "A previsão sai uns 15 dias antes." in r.mensagem


def test_clima_e_fuso(amb):
    r = amb.rodar("clima_no_destino", cidade="Tóquio")
    assert r.mensagem.startswith("Tóquio: quinta 7 a 9 graus, 80% de chuva;")
    assert amb.rodar("fuso_horario", cidade="Tóquio").mensagem == \
        "Em Tóquio agora são 09:00 (12 horas a mais que aqui)."
    assert "mesmo horário" in amb.rodar("fuso_horario", cidade="Campos do Jordão").mensagem
    amb.rede["offline"] = True
    assert not amb.rodar("fuso_horario", cidade="Tóquio").ok


# ------------------------------------------------------------ passagem barata
VOO = ("<div>{h1} em sex., 15 de jan.</div><div>–</div><div>{h2}</div><span>{cia}</span>"
       "<div>7 h 25 min</div><div>GRU</div><div>1 parada</div><div>3 h 30 min</div>"
       "<div>216 kg CO2e</div><span>R$\xa0{preco}</span>")


def pagina_voos(*voos):
    return "<html><script>R$ 1</script>" + "".join(
        VOO.format(h1="09:00", h2="16:25", cia=c, preco=p) for c, p in voos) + "</html>"


def test_le_voos_do_google_e_acha_a_cia(amb):
    v = amb.m.ler_voos(pagina_voos(("Gol", "1.018"), ("Azul", "772"), ("Azul", "772")))
    assert v == [{"preco": 772, "cia": "Azul"}, {"preco": 1018, "cia": "Gol"}]
    assert "through+2027-01-22" in amb.m.url_voos("GRU", "Salvador", "2027-01-15", "2027-01-22")


def test_vigia_avisa_so_quando_baixa(amb, monkeypatch):
    precos = ["1.200"]
    monkeypatch.setattr(amb.m, "pagina", lambda url: pagina_voos(("Azul", precos[0])))
    r = amb.rodar("vigiar_passagem", destino="Salvador", ida="2027-01-15", preco_maximo=900,
                  origem="São Paulo")
    assert r.mensagem == ("Agora está R$ 1.200 pela Azul. Vou olhar todo dia e te aviso "
                          "quando ficar abaixo de R$ 900.")
    v = amb.m._vigias()[0]
    v["olhado"] = ""
    precos[0] = "850"
    assert amb.m.olhar(v) == ("Passagem para Salvador baixou: R$ 850 pela Azul, abaixo dos "
                              "R$ 900 que você queria.")
    assert amb.m.olhar(v) == ""                      # mesmo preço: não repete
    precos[0] = "800"
    assert amb.m.olhar(v).startswith("Passagem para Salvador baixou: R$ 800")
    assert "Salvador dia 15/1: R$ 1.200" in amb.rodar("passagens").mensagem
    assert amb.rodar("passagens", parar="salvador").ok
    assert amb.m._vigias() == []


def test_sem_alvo_avisa_queda_de_10_por_cento(amb, monkeypatch):
    precos = ["1.000"]
    monkeypatch.setattr(amb.m, "pagina", lambda url: pagina_voos(("Gol", precos[0])))
    v = {"origem": "GRU", "destino": "Rio", "ida": "2027-02-10", "alvo": 0}
    assert amb.m.olhar(v) == ""
    precos[0] = "950"
    assert amb.m.olhar(v) == ""
    precos[0] = "850"
    assert "o mais barato desde que estou olhando (era R$ 950)" in amb.m.olhar(v)


def test_promocoes_so_do_destino(amb, monkeypatch):
    feed = ("<rss><item><title>Voos para Salvador a partir de R$ 399</title><link>a</link></item>"
            "<item><title>Voos para Dubai por R$ 4.708</title><link>b</link></item>"
            "<item><title>Hotel novo em Salvador</title><link>c</link></item></rss>")
    monkeypatch.setattr(amb.m, "pagina", lambda url: feed)
    amb.configurar(destinos_sonho="Salvador")
    vistas = []
    assert amb.m.promocoes(vistas) == ["Voos para Salvador a partir de R$ 399"]
    assert amb.m.promocoes(vistas) == []


def test_de_noite_nao_olha(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "agora", lambda: datetime(2026, 12, 6, 23, 0,
                                                          tzinfo=ZoneInfo("America/Sao_Paulo")))
    monkeypatch.setattr(amb.m, "pagina", lambda url: 1 / 0)
    assert amb.m.vigiar_uma_vez({}) == []


def test_previsao_com_dia_sem_numero_e_data_passada(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "pedir", lambda url: {"daily": {
        "time": ["2026-12-10", "2026-12-11"], "temperature_2m_max": [14, None],
        "temperature_2m_min": [6, None], "precipitation_probability_max": [80, None]}})
    l = {"lat": 35.7, "lon": 139.7}
    prev = amb.m.previsao(l, date(2026, 12, 10), date(2026, 12, 11))
    assert prev == [{"dia": "2026-12-10", "max": 14, "min": 6, "chuva": 80}]
    assert amb.m._clima_curto(prev).startswith(" Lá vai fazer de 6 a 14 graus")
    r = amb.rodar("preparar_viagem", destino="Tóquio", ida="2026-12-01", dias=5)
    assert not r.ok and "já passou" in r.mensagem
    assert not amb.rodar("preparar_viagem", destino="Tóquio", ida="2026-12-10", dias=0).ok


def test_vigia_olha_a_rede_fora_da_trava(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "pagina", lambda url: pagina_voos(("Azul", "1.200")))
    amb.rodar("vigiar_passagem", destino="Salvador", ida="2027-01-15", origem="São Paulo")
    v = amb.m._vigias()[0]
    v["olhado"] = ""
    amb.m._gravar_vigias([v])
    travada = []

    def pagina(url):
        travada.append(amb.m._trava.locked())
        if len(travada) == 1:                        # vigia nova enquanto a rede demora
            amb.m._gravar_vigias(amb.m._vigias() + [dict(v, destino="Recife", olhado="2026-12-06")])
        return pagina_voos(("Azul", "1.100"))
    monkeypatch.setattr(amb.m, "pagina", pagina)
    amb.m.vigiar_uma_vez({"promos": time.time()})   # promoções já vistas agora
    assert travada and not any(travada)
    vigias = {x["destino"]: x for x in amb.m._vigias()}
    assert set(vigias) == {"Salvador", "Recife"} and vigias["Salvador"]["atual"] == 1100
