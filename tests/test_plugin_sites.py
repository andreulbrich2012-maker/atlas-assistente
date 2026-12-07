"""Plugin Sites simples (plugins/exemplos/sites): monta o site sem rede e nunca publica."""
import pytest

from _ajuda_plugins_ij import desligar, ligar

SECOES = [{"titulo": "Sobre", "texto": "Bolos caseiros desde 2010.\nFeitos com carinho."},
          {"titulo": "Encomendas", "texto": "Peça com 2 dias de antecedência."}]


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("sites", tmp_path, monkeypatch, config={"pasta": str(tmp_path / "sites")})
    a.abertos = []
    monkeypatch.setattr(a.m, "abrir", a.abertos.append)
    yield a
    desligar(a)


def test_manifesto(amb):
    assert amb.info.permissoes == ["arquivos"]
    assert {"criar_site", "como_publicar_site"} <= set(amb.ferramentas)
    assert amb.ferramentas["criar_site"].nivel == "avisa"


def test_cria_site_com_contato(amb, tmp_path):
    r = amb.rodar("criar_site", nome="Doces da Vó", tipo="negocio", frase="Bolo bom é bolo de vó",
                  secoes=SECOES, contato={"whatsapp": "(11) 99999-0000", "instagram": "@docesdavo",
                                          "email": "nao é email"}, cores="doce")
    assert r.ok and "só no seu PC" in r.mensagem
    arq = tmp_path / "sites" / "doces-da-vo" / "index.html"
    html = arq.read_text(encoding="utf-8")
    assert "Doces da Vó" in html and "Feitos com carinho." in html and "🏪" in html
    assert "https://wa.me/5511999990000" in html and "instagram.com/docesdavo" in html
    assert "mailto:" not in html                       # e-mail inválido não entra
    assert 'name="viewport"' in html and "#e2557a" in html
    assert amb.abertos == [arq]


def test_refazer_guarda_o_anterior(amb, tmp_path):
    amb.rodar("criar_site", nome="Eu", secoes=SECOES)
    amb.rodar("criar_site", nome="Eu", secoes=[{"titulo": "Novo", "texto": "oi"}])
    pasta = tmp_path / "sites" / "eu"
    assert "Novo" in (pasta / "index.html").read_text() and "Sobre" in (pasta / "index.anterior.html").read_text()


def test_escapa_html(amb, tmp_path):
    amb.rodar("criar_site", nome="X", secoes=[{"titulo": "<b>", "texto": "<img src=x onerror=alert(1)>"}])
    html = (tmp_path / "sites" / "x" / "index.html").read_text()
    assert "<img src=x" not in html and "&lt;img" in html


def test_como_publicar_nao_publica(amb):
    r = amb.rodar("como_publicar_site")
    assert r.ok and "netlify" in r.mensagem.lower() and "não publico" in r.mensagem
    amb.rodar("criar_site", nome="Eu", secoes=SECOES)
    amb.abertos.clear()
    r = amb.rodar("como_publicar_site")
    assert r.mensagem.startswith("Abri a pasta") and amb.abertos[0].name == "eu"


def test_whatsapp_com_ddd_55(amb):
    links = amb.m._links_contato
    assert links({"whatsapp": "(55) 99123-4567"}) == [("WhatsApp", "https://wa.me/5555991234567")]
    assert links({"whatsapp": "+55 11 99999-0000"}) == [("WhatsApp", "https://wa.me/5511999990000")]
