"""Pacote Criador de conteúdo (plugins/exemplos/criador_conteudo)."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("criador_conteudo", tmp_path, monkeypatch)


def test_manifesto():
    info = manifesto("criador_conteudo")
    assert info.para == ["criador de conteúdo"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    assert {"plataforma", "palavras_por_minuto"} <= {c["chave"] for c in info.configuracoes}


def test_ideias_por_plataforma(amb):
    assert "1 ideia esperando" in amb.rodar("conteudo_ideia", ideia="Testei o celular mais barato",
                                            plataforma="YouTube").mensagem
    amb.rodar("conteudo_ideia", ideia="Receita de pão de queijo", plataforma="reels do insta")
    amb.rodar("conteudo_ideia", ideia="Bastidores", plataforma="")            # padrão: youtube
    assert amb.rodar("conteudo_ideias", plataforma="youtube").dados == ["Bastidores", "Testei o celular mais barato"]
    assert "(Reels)" in amb.rodar("conteudo_ideias").mensagem
    assert not amb.rodar("conteudo_ideia", ideia=" ").ok


def test_roteiro_tempo_estimado(amb):
    texto = " ".join(["palavra"] * 300)
    r = amb.rodar("conteudo_roteiro", titulo="Celular barato", texto=texto, plataforma="reels", duracao_alvo=60)
    assert r.dados["segundos"] == 120 and "2 minutos" in r.mensagem and "corte umas 150 palavras" in r.mensagem
    md = open(r.dados["arquivo"], encoding="utf-8").read()
    assert "**Plataforma:** Reels" in md and texto in md
    assert not amb.rodar("conteudo_roteiro", titulo="x", texto="oi").ok


def test_agendar_semana_e_publicar(amb):
    amb.rodar("conteudo_ideia", ideia="Receita de pão de queijo", plataforma="reels")
    r = amb.rodar("conteudo_agendar", titulo="Receita de pão de queijo", data="quinta", hora="19h")
    assert "no Reels para quinta (10/12) às 19h" in r.mensagem
    assert amb.rodar("conteudo_ideias").dados == []                         # ideia virou post
    amb.rodar("conteudo_agendar", titulo="Vlog", plataforma="youtube", data="08/12", hora="12:00")
    amb.rodar("conteudo_agendar", titulo="Antigo", plataforma="tiktok", data="01/12")
    amb.rodar("conteudo_agendar", titulo="Semana que vem", plataforma="x", data="15/12")
    r = amb.rodar("conteudo_semana")
    assert r.dados == ["Vlog", "Receita de pão de queijo"]
    assert "terça 12h, Vlog no YouTube" in r.mensagem and "Ficaram para trás: Antigo" in r.mensagem
    assert amb.rodar("conteudo_semana", data="daqui a 7 dias").dados == ["Semana que vem"]
    assert amb.rodar("conteudo_agendar", titulo="vlog", publicado=True).ok
    assert "Vlog no YouTube (publicado)" in amb.rodar("conteudo_semana").mensagem
    assert not amb.rodar("conteudo_agendar", titulo="Sem data").ok


def test_aviso_do_dia(amb):
    amb.rodar("conteudo_agendar", titulo="Live", data="hoje", hora="20h")
    amb.m.aviso_do_dia()
    amb.m.aviso_do_dia()
    assert [t for t in amb.ilha if t.startswith("📅")] == ["📅 Para postar hoje: Live 20h"]


def test_conferir_textos(amb):
    r = amb.rodar("conteudo_conferir_texto", texto="a" * 281, tipo="x_post")
    assert not r.dados["cabe"] and "Corte 1" in r.mensagem
    r = amb.rodar("conteudo_conferir_texto", texto="veja " + "https://exemplo.com/" + "x" * 300, tipo="x_post")
    assert r.dados["caracteres"] == 28 and r.dados["cabe"]                    # link = 23
    r = amb.rodar("conteudo_conferir_texto", texto="T" * 101, tipo="youtube_titulo")
    assert not r.dados["cabe"]
    tags = " ".join(f"#tag{i}" for i in range(31))
    r = amb.rodar("conteudo_conferir_texto", texto="Legenda " + tags, tipo="instagram_legenda")
    assert r.dados["hashtags"] == 31 and "Acima de 30" in r.mensagem
    r = amb.rodar("conteudo_conferir_texto", texto="Bolo #receita #Receita #bolo #doce #cozinha #fit #fácil",
                  tipo="instagram_legenda")
    assert "no máximo 5" in r.mensagem and "1 repetida" in r.mensagem
    assert amb.rodar("conteudo_conferir_texto", texto="x" * 2200, tipo="instagram_legenda").dados["cabe"]


def test_thumbnail(amb):
    r = amb.rodar("conteudo_thumbnail", plataforma="YouTube")
    assert "1280 por 720" in r.mensagem and any("☐" in t for t in amb.ilha)
    assert "1080 por 1920" in amb.rodar("conteudo_thumbnail", plataforma="tiktok").mensagem
