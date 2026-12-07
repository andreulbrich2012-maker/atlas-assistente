"""Plugin Música (plugins/exemplos/musica), sem rede e sem tocar nada de verdade."""
import xml.etree.ElementTree as ET

import pytest

from tests._plugin_d import ligar, manifesto

HTML_YT = 'xx "videoRenderer":{"videoId":"abcDEF12345","thumbnail" yy "videoId":"zzzzzzzzzzz"'
RSS = b"""<?xml version="1.0"?><rss><channel><title>Nerdcast</title>
<item><title>Ep 900 - Novo</title><enclosure url="https://x/900.mp3" type="audio/mpeg"/></item>
<item><title>Ep 899 - Velho</title><enclosure url="https://x/899.mp3" type="audio/mpeg"/></item>
</channel></rss>"""


class Proc:
    def __init__(self, cmd):
        self.cmd, self.parado = cmd, False

    def poll(self):
        return 0 if self.parado else None

    def terminate(self):
        self.parado = True

    def wait(self, t=None):
        return 0

    kill = terminate


@pytest.fixture
def amb(tmp_path, monkeypatch):
    rede = {"urls": [], "offline": False}
    abertos, procs = [], []

    def baixar(url, tempo=8.0, como="json"):
        rede["urls"].append(url)
        if rede["offline"]:
            raise m.SemInternet("sem rede")
        if "youtube.com/results" in url:
            return HTML_YT
        if "radio-browser" in url:
            if "name=Atl" in url:
                return [{"name": "Rádio Atlântida", "url_resolved": "https://r/atl.mp3"}]
            if "name=" in url:
                return []
            return [{"name": "Rock Total", "url": "https://r/rock"}]
        if "itunes" in url:
            return {"results": [{"collectionName": "Nerdcast", "feedUrl": "https://f/rss"}]}
        raise AssertionError(url)

    def antes(mod):
        global m
        m = mod
        monkeypatch.setattr(mod, "baixar", baixar)
        monkeypatch.setattr(mod, "abrir", abertos.append)
        monkeypatch.setattr(mod, "pedacos", lambda url, tempo=12: iter([RSS[:100], RSS[100:]]))
        monkeypatch.setattr(mod, "iniciar", lambda cmd: procs.append(Proc(cmd)) or procs[-1])
        monkeypatch.setattr(mod, "tem", lambda p: p in ("cvlc", "ffplay"))

    a = ligar("musica", tmp_path, monkeypatch, antes=antes)
    a.rede, a.abertos, a.procs = rede, abertos, procs
    yield a
    a.desligar()


def test_manifesto():
    info = manifesto("musica")
    assert set(info.permissoes) == {"internet", "controlar_pc"}
    assert {c["chave"] for c in info.configuracoes} == {"servico", "volume", "minutos_dormir"}


def test_ferramentas_sem_duplicar_o_nucleo(amb):
    nomes = set(amb.ferramentas)
    assert nomes == {"tocar_musica", "tocar_radio", "tocar_podcast", "sons_para_relaxar",
                     "parar_som"}
    assert not nomes & {"controlar_midia", "o_que_esta_tocando"}


def test_musica_youtube_music_abre_o_primeiro_video(amb):
    r = amb.rodar("tocar_musica", pedido="Legião Urbana")
    assert r.ok and "YouTube Music" in r.mensagem
    assert amb.abertos == ["https://music.youtube.com/watch?v=abcDEF12345"]


def test_musica_spotify_abre_a_busca(amb):
    amb.configurar(servico="spotify")
    r = amb.rodar("tocar_musica", pedido="Anitta")
    assert r.ok and amb.abertos[-1] == "https://open.spotify.com/search/Anitta"
    r = amb.rodar("tocar_musica", pedido="Anitta", onde="youtube")
    assert amb.abertos[-1] == "https://www.youtube.com/watch?v=abcDEF12345"


def test_radio_por_nome_e_por_estilo(amb):
    r = amb.rodar("tocar_radio", nome="a rádio Atlântida")
    assert r.ok and "Atlântida" in r.mensagem
    cmd = amb.procs[-1].cmd
    assert cmd[0] == "cvlc" and cmd[-1] == "https://r/atl.mp3" and "--gain" in cmd
    r = amb.rodar("tocar_radio", nome="rock")
    assert r.ok and amb.procs[0].parado            # a anterior parou
    assert any("tag=rock" in u for u in amb.rede["urls"])


def test_podcast_mais_novo_e_anterior(amb):
    r = amb.rodar("tocar_podcast", nome="nerdcast")
    assert r.ok and "Ep 900" in r.mensagem and amb.procs[-1].cmd[-1] == "https://x/900.mp3"
    r = amb.rodar("tocar_podcast", nome="nerdcast", numero=2)
    assert "Ep 899" in r.mensagem
    assert not amb.rodar("tocar_podcast", nome="nerdcast", numero=9).ok


def test_sons_gerados_no_pc_funcionam_sem_internet(amb):
    amb.rede["offline"] = True
    r = amb.rodar("sons_para_relaxar", tipo="chuva", para_dormir=True)
    assert r.ok and "45 minutos" in r.mensagem
    cmd = amb.procs[-1].cmd
    assert cmd[0] == "ffplay" and "lavfi" in cmd
    filtro = cmd[cmd.index("-i") + 1]
    assert filtro.startswith("anoisesrc=color=pink:amplitude=0.35:d=2700,")
    assert amb.ilha[-1].startswith("🌙")
    r = amb.rodar("sons_para_relaxar", tipo="lofi")
    assert not r.ok and "sem internet" in r.mensagem


def test_parar_som(amb):
    assert not amb.rodar("parar_som").ok
    amb.rodar("sons_para_relaxar", tipo="ruido_branco", minutos=10)
    r = amb.rodar("parar_som")
    assert r.ok and "Ruído branco" in r.mensagem and amb.procs[-1].parado
    amb.rodar("sons_para_relaxar", tipo="mar")
    amb.desligar()                                # desligar o plugin para o som
    assert amb.procs[-1].parado


def test_sem_internet_respostas_curtas(amb):
    amb.rede["offline"] = True
    for nome, kw in [("tocar_musica", {"pedido": "x"}), ("tocar_radio", {"nome": "x"}),
                     ("tocar_podcast", {"nome": "x"})]:
        r = amb.rodar(nome, **kw)
        assert not r.ok and "internet" in r.mensagem


def test_rss_estranho_nao_quebra(amb, monkeypatch):
    monkeypatch.setattr(amb.m, "_episodios", lambda feed: (_ for _ in ()).throw(ET.ParseError()))
    assert not amb.rodar("tocar_podcast", nome="x").ok
