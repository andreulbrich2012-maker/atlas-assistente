"""Plugin Tradutor: MyMemory e a leitura da janela de mentira."""
import urllib.parse

import pytest

from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    rede = {"urls": [], "offline": False}

    def pedir(url):
        rede["urls"].append(url)
        if rede["offline"]:
            raise m_.SemInternet("x")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        return {"responseData": {"translatedText": f"[{q['langpair'][0]}] {q['q'][0]}"},
                "responseStatus": 200, "quotaFinished": False}

    m_ = None

    def antes(m):
        nonlocal m_
        m_ = m
        monkeypatch.setattr(m, "pedir", pedir)
        monkeypatch.setattr(m, "ler_janela", lambda: ("Wikipedia", ["Black hole", "Black hole",
                                                                     "A black hole is a region.",
                                                                     "ok"]))
        m._interprete["idioma"] = ""

    a = ligar("tradutor", tmp_path, monkeypatch, antes=antes)
    a.rede = rede
    yield a
    a.desligar()


def test_manifesto(amb):
    info = manifesto("tradutor")
    assert set(info.permissoes) == {"internet", "tela"}
    assert set(amb.ferramentas) == {"traduzir", "traduzir_tela", "modo_interprete"}


def test_traduzir_padrao_e_para_portugues(amb):
    r = amb.rodar("traduzir", texto="Onde fica o banheiro?")
    assert r.mensagem == "Em inglês: [pt-BR|en-US] Onde fica o banheiro?"
    assert amb.ilha[-1].startswith("🌐 [pt-BR|en-US]")
    amb.configurar(idioma="es")
    assert "espanhol" in amb.rodar("traduzir", texto="bom dia").mensagem
    r = amb.rodar("traduzir", texto="I'm starving", de="en")
    assert r.mensagem == "Em português: [en-US|pt-BR] I'm starving"
    assert not amb.rodar("traduzir", texto="oi", de="pt", para="pt").ok


def test_texto_grande_vai_em_pedacos(amb):
    texto = ". ".join(["Esta é uma frase de teste bem comprida para cortar"] * 30)
    amb.rodar("traduzir", texto=texto)
    assert len(amb.rede["urls"]) > 3
    for u in amb.rede["urls"]:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)["q"][0]
        assert len(q.encode()) <= 480


def test_sem_internet_o_haiku_traduz(amb):
    amb.rede["offline"] = True
    r = amb.rodar("traduzir", texto="bom dia")
    assert r.ok and "traduza você mesmo para inglês" in r.mensagem


def test_traduzir_tela(amb):
    r = amb.rodar("traduzir_tela")
    assert 'janela "Wikipedia"' in r.mensagem and "português" in r.mensagem
    assert r.mensagem.count("Black hole") == 1 and "\nok" not in r.mensagem


def test_modo_interprete_muda_o_prompt(amb):
    assert amb.car.filtrar("prompt", "base") == "base"
    assert amb.rodar("modo_interprete", ligar=True, idioma="es").ok
    assert "MODO INTÉRPRETE LIGADO (espanhol)" in amb.car.filtrar("prompt", "base")
    assert not amb.rodar("modo_interprete", ligar=True, idioma="pt").ok
    amb.rodar("modo_interprete", ligar=False)
    assert amb.car.filtrar("prompt", "base") == "base"
    amb.rodar("modo_interprete", ligar=True)
    amb.desligar()
    assert amb.m._interprete["idioma"] == ""


def test_texto_sem_ponto_em_japones_cabe_no_limite(amb):
    amb.rodar("traduzir", texto="猫" * 600, de="ja")
    for u in amb.rede["urls"]:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)["q"][0]
        assert len(q.encode()) <= 480
