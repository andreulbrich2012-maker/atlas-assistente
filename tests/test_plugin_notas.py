"""Plugin Notas e ideias (tudo local)."""
from datetime import datetime

import pytest

from tests._plugin_d import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    relogio = {"agora": datetime(2026, 12, 4, 10, 0)}

    def antes(m):
        monkeypatch.setattr(m, "agora", lambda: relogio["agora"])
        m._ultima_lista.clear()

    a = ligar("notas", tmp_path, monkeypatch, antes=antes)
    a.relogio = relogio
    yield a
    a.desligar()


def encher(amb):
    amb.rodar("anotar", texto="Ideia de vídeo sobre buracos negros", etiqueta="vídeo")
    amb.relogio["agora"] = datetime(2026, 12, 5, 9, 0)
    amb.rodar("anotar", texto="Trabalho de ciências: maquete do sistema solar", etiqueta="escola")
    amb.relogio["agora"] = datetime(2026, 12, 6, 20, 0)
    amb.rodar("anotar", texto="Outra ideia: vídeos curtos de curiosidades")


def test_manifesto(amb):
    info = manifesto("notas")
    assert info.permissoes == []
    assert {n: f.nivel.value for n, f in amb.ferramentas.items()} == {
        "anotar": "avisa", "buscar_notas": "livre", "juntar_ideias": "livre",
        "completar_nota": "avisa", "apagar_nota": "confirma"}


def test_anotar_e_buscar_por_palavra_e_plural(amb):
    assert "Você ainda não tem" in amb.rodar("buscar_notas").mensagem
    encher(amb)
    r = amb.rodar("buscar_notas", termos="vídeos")
    assert r.mensagem.startswith("2 notas:")
    assert "Trabalho" not in r.mensagem
    r = amb.rodar("buscar_notas", termos="trabalho de ciência")
    assert r.mensagem == "1 nota:\n1) ontem: Trabalho de ciências: maquete do sistema solar"
    assert amb.ilha[0].startswith("📝 Ideia de vídeo")


def test_buscar_por_data(amb):
    encher(amb)
    r = amb.rodar("buscar_notas", desde="2026-12-04", ate="2026-12-04")
    assert "1 nota" in r.mensagem and "há 2 dias" in r.mensagem
    assert amb.rodar("buscar_notas").mensagem.startswith("3 notas:\n1) hoje às 20:00: Outra")
    assert not amb.rodar("buscar_notas", desde="ontem").ok


def test_juntar_ideias(amb):
    encher(amb)
    r = amb.rodar("juntar_ideias", assunto="ideias de vídeo")
    assert r.mensagem.startswith("2 notas sobre ideias de vídeo")
    assert "buracos negros" in r.mensagem and "curiosidades" in r.mensagem


def test_completar_e_apagar(amb):
    encher(amb)
    assert amb.rodar("completar_nota", qual="trabalho", texto="entregar em PDF").ok
    assert "solar. entregar em PDF" in amb.rodar("buscar_notas", termos="maquete").mensagem
    r = amb.rodar("apagar_nota", qual="vídeo")
    assert not r.ok and r.mensagem.startswith("Qual delas?")
    amb.rodar("buscar_notas", termos="vídeo")
    assert amb.rodar("apagar_nota", qual="2").ok
    assert amb.rodar("apagar_nota", qual="a última").ok
    assert amb.rodar("buscar_notas").mensagem.startswith("1 nota:")


def test_arquivo_md(amb):
    amb.configurar(arquivo_md=True)
    amb.rodar("anotar", texto="comprar pilha", etiqueta="casa")
    md = (amb.m.plugin.pasta / "notas.md").read_text(encoding="utf-8")
    assert "#casa — comprar pilha" in md
