"""Plugin Música com IA (plugins/exemplos/musica_ia): compositor local e ElevenLabs de mentira."""
import json
import wave

import numpy as np
import pytest

from _ajuda_plugins_ij import desligar, ligar


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("musica_ia", tmp_path, monkeypatch, config={"pasta": str(tmp_path / "mus")})
    a.abertos, a.pedidos = [], []
    monkeypatch.setattr(a.m, "abrir", a.abertos.append)

    def baixar(url, dados, cabecalhos, tempo=150.0):
        a.pedidos.append((url, json.loads(dados), cabecalhos))
        return b"ID3" + b"\x00" * 5000, "audio/mpeg"
    monkeypatch.setattr(a.m, "baixar", baixar)
    yield a
    desligar(a)


def test_manifesto(amb):
    assert set(amb.info.permissoes) == {"internet", "arquivos"} and amb.info.exemplos
    assert {"criar_musica", "tocar_ultima_musica"} <= set(amb.ferramentas)


def test_compor_e_deterministico_e_limpo(amb):
    m = amb.m
    a = m.compor("study music", "calma", 12)
    b = m.compor("study music", "calma", 12)
    c = m.compor("party", "festa", 12)
    assert np.array_equal(a, b) and not np.array_equal(a[:1000], c[:1000])
    assert a.dtype == np.float32 and np.max(np.abs(a)) <= 0.86 and abs(a[-1]) < 0.01
    assert 10 < len(a) / m.TAXA < 20


def test_cria_local_wav(amb, tmp_path):
    r = amb.rodar("criar_musica", descricao="calm piano to study", estilo="calma", segundos=15)
    assert r.ok, r.mensagem
    arq = next((tmp_path / "mus").iterdir())
    assert arq.suffix == ".wav" and "musica-calm-piano" in arq.name
    with wave.open(str(arq)) as w:
        assert w.getframerate() == 22050 and 13 < w.getnframes() / 22050 < 22
    assert amb.abertos == [arq] and amb.pedidos == []


def test_jingle_curto(amb, tmp_path):
    r = amb.rodar("criar_musica", descricao="cake shop", estilo="alegre", jingle=True)
    assert r.ok and "jingle" in r.mensagem
    arq = next((tmp_path / "mus").iterdir())
    with wave.open(str(arq)) as w:
        assert w.getnframes() / 22050 < 14


def test_letra_sem_eleven_avisa(amb):
    r = amb.rodar("criar_musica", descricao="birthday", letra="parabéns pra você")
    assert r.ok and "ElevenLabs" in r.mensagem


def test_recusa_imitar_artista(amb):
    r = amb.rodar("criar_musica", descricao="song like Taylor Swift")
    assert not r.ok and "original" in r.mensagem


def test_elevenlabs_com_chave(amb, tmp_path):
    from plugins import segredos
    assert amb.car.salvar_config("musica_ia", {"servico": "elevenlabs"}).ok
    r = amb.rodar("criar_musica", descricao="epic trailer", estilo="epica", segundos=20)
    assert not r.ok and "chave da ElevenLabs" in r.mensagem
    segredos.guardar("musica_ia", "elevenlabs", "xi-teste")
    r = amb.rodar("criar_musica", descricao="epic trailer", estilo="epica", segundos=20)
    assert r.ok and r.dados["arquivo"].endswith(".mp3")
    url, corpo, cab = amb.pedidos[0]
    assert url.endswith("/v1/music") and cab["xi-api-key"] == "xi-teste"
    assert corpo["music_length_ms"] == 20000 and "Instrumental" in corpo["prompt"]


def test_eleven_sem_internet_faz_no_pc(amb, monkeypatch):
    from plugins import segredos
    amb.car.salvar_config("musica_ia", {"servico": "elevenlabs"})
    segredos.guardar("musica_ia", "elevenlabs", "xi-teste")

    def caiu(*a, **k):
        raise amb.m.SemInternet("x")
    monkeypatch.setattr(amb.m, "baixar", caiu)
    r = amb.rodar("criar_musica", descricao="rain", estilo="calma", segundos=8)
    assert r.ok and r.mensagem.startswith("Sem internet") and r.dados["arquivo"].endswith(".wav")


def test_tocar_ultima(amb):
    assert not amb.rodar("tocar_ultima_musica").ok
    amb.rodar("criar_musica", descricao="x", segundos=5)
    amb.abertos.clear()
    assert amb.rodar("tocar_ultima_musica").ok and len(amb.abertos) == 1
