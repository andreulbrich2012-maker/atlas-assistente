"""Plugin Filmes e séries, sem rede: respostas do JustWatch e do TVmaze gravadas em
tests/fixtures/filmes_series (06/12/2026)."""
import json
from datetime import date

import pytest

from tests._plugin_d import RAIZ, ligar, manifesto

FIX = RAIZ / "tests" / "fixtures" / "filmes_series"


def fx(nome):
    return json.loads((FIX / nome).read_text(encoding="utf-8"))


@pytest.fixture
def amb(tmp_path, monkeypatch):
    rede = {"offline": False, "pedidos": []}
    abertos = []

    def pedir(url, corpo=None, tempo=8.0):
        rede["pedidos"].append((url, corpo))
        if rede["offline"]:
            raise amb_m.SemInternet("sem rede")
        if "justwatch" in url:
            texto = corpo["variables"]["texto"].lower()
            for nome in ("the last of us", "vale tudo", "divertida mente 2"):
                if nome in texto:
                    return fx(f"jw_{nome.replace(' ', '_')}.json")
            return {"data": {"popularTitles": {"edges": []}}}
        if "tvmaze" in url:
            url = url.lower()
            if "stranger" in url:
                return fx("tvmaze_stranger_things.json")
            if "last" in url:
                return fx("tvmaze_the_last_of_us.json")
            return None
        raise AssertionError(url)

    amb_m = None

    def antes(m):
        nonlocal amb_m
        amb_m = m
        monkeypatch.setattr(m, "pedir", pedir)
        monkeypatch.setattr(m, "abrir", abertos.append)
        monkeypatch.setattr(m, "hoje", lambda: date(2026, 12, 6))

    a = ligar("filmes_series", tmp_path, monkeypatch, antes=antes)
    a.rede, a.abertos = rede, abertos
    yield a
    a.desligar()


def test_manifesto():
    info = manifesto("filmes_series")
    assert info.permissoes == ["internet"]
    assert {c["chave"] for c in info.configuracoes} == {"netflix", "prime", "disney", "max",
                                                         "globoplay"}


def test_onde_assistir(amb):
    r = amb.rodar("onde_assistir", titulo="The Last of Us")
    assert r.ok
    assert r.mensagem.startswith("The Last of Us (2023) está na HBO Max")
    assert "alugar ou comprar: Amazon Video" in r.mensagem
    assert "Você assina" not in r.mensagem                   # padrão: só Netflix
    amb.configurar(max=True)
    assert "Você assina HBO Max" in amb.rodar("onde_assistir", titulo="the last of us").mensagem
    assert not amb.rodar("onde_assistir", titulo="xyz inexistente").ok


def test_assistir_abre_so_no_que_ele_assina(amb):
    r = amb.rodar("abrir_no_streaming", titulo="Divertida Mente 2")
    assert not r.ok and "Disney+" in r.mensagem and not amb.abertos
    amb.configurar(disney=True)
    r = amb.rodar("abrir_no_streaming", titulo="Divertida Mente 2")
    assert r.ok and amb.abertos and "disneyplus" in amb.abertos[-1]


def test_assistir_sem_achar_abre_a_busca(amb):
    r = amb.rodar("abrir_no_streaming", titulo="Filme Desconhecido")
    assert r.ok and amb.abertos[-1] == "https://www.netflix.com/search?q=Filme+Desconhecido"


def test_marcar_e_continuar_serie_vira_a_temporada(amb):
    amb.rodar("marcar_episodio", serie="Stranger Things", temporada=1, episodio=8)
    r = amb.rodar("continuar_serie")
    assert "temporada 2, episódio 1, Chapter One: MADMAX" in r.mensagem
    # Stranger Things não está nas fixtures do JustWatch: abre a busca na Netflix
    assert r.ok and "netflix.com/search" in amb.abertos[-1]
    amb.rodar("marcar_episodio", serie="stranger things", episodio=9, temporada=99)
    r = amb.rodar("continuar_serie", serie="stranger")
    assert "já viu tudo" in r.mensagem


def test_continuar_sem_internet_ainda_ajuda(amb):
    amb.rodar("marcar_episodio", serie="The Last of Us", temporada=2, episodio=3)
    amb.rede["offline"] = True
    r = amb.rodar("continuar_serie", serie="the last of us")
    assert r.ok and "episódio 3" in r.mensagem and "próximo é o 4" in r.mensagem
    assert not amb.rodar("continuar_serie", serie="Lost").ok


def test_proximo_episodio(amb):
    r = amb.rodar("proximo_episodio", serie="Stranger Things")
    assert r.ok and "já acabou" in r.mensagem
    assert not amb.rodar("proximo_episodio", serie="nada").ok
    assert amb.m._data_falada("2026-12-07") == "amanhã"
    assert amb.m._data_falada("2027-03-02") == "em 2 de março de 2027"


def test_lista_para_assistir(amb):
    assert "vazia" in amb.rodar("lista_para_assistir", acao="ver").mensagem
    amb.rodar("lista_para_assistir", acao="adicionar", titulo="Duna")
    amb.rodar("lista_para_assistir", acao="adicionar", titulo="Matrix")
    assert "já está" in amb.rodar("lista_para_assistir", acao="adicionar", titulo="duna").mensagem
    assert amb.rodar("lista_para_assistir", acao="ver").mensagem == "Na sua lista: Duna e Matrix."
    assert amb.rodar("lista_para_assistir", acao="tirar", titulo="duna").ok
    assert not amb.rodar("lista_para_assistir", acao="tirar", titulo="Avatar").ok
