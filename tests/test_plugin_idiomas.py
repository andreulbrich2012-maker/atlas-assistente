"""Plugin oficial "idiomas": prática de conversa (filtro do prompt) e caderno de vocabulário."""
import datetime as dt

import pytest

from ambiente_plugins_estudante import Ambiente


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = Ambiente("idiomas", tmp_path, monkeypatch)
    a.dia = [dt.date(2026, 12, 6)]
    monkeypatch.setattr(a.modulo, "_hoje", lambda: a.dia[0])
    yield a
    a.fechar()


def test_manifesto(amb):
    assert amb.resultado_ligar.ok, amb.resultado_ligar.mensagem
    i = amb.info
    assert i.oficial and not i.obrigatorio and i.para == ["estudante"] and i.permissoes == []
    assert {c["chave"] for c in i.configuracoes} == {"idioma", "nivel", "corrigir", "por_vez"}


def test_pratica_liga_o_filtro_e_desliga(amb, monkeypatch):
    filtro = amb.plugin.filtros["prompt"][0]
    assert "AGORA" not in filtro("BASE") and "pronúncia" in filtro("BASE").lower()
    r = amb.usar("praticar_idioma", idioma="espanhol", assunto="viagem")
    assert r.ok and "espanhol" in r.mensagem
    t = filtro("BASE")
    assert "praticando espanhol" in t and "viagem" in t and "jeito certo" in t
    amb.configurar(corrigir=False, nivel="avancado")
    assert "Não corrija" in filtro("BASE") and "só no idioma" in filtro("BASE")
    amb.usar("parar_pratica_idioma")
    assert "AGORA" not in filtro("BASE")
    # esquecida ligada: depois de 30 min sem uso, desliga sozinha
    amb.usar("praticar_idioma")
    agora = amb.modulo._agora()
    monkeypatch.setattr(amb.modulo, "_agora", lambda: agora + 31 * 60)
    assert "AGORA" not in filtro("BASE")


def test_aprender_e_revisar(amb):
    amb.configurar(por_vez=3)
    r = amb.usar("aprender_palavras")
    assert r.ok and "casa = house (ráus)" in r.mensagem and "cachorro = dog" in r.mensagem
    assert "Nada para revisar hoje" in amb.usar("revisar_vocabulario").mensagem
    amb.dia[0] += dt.timedelta(days=1)
    r = amb.usar("revisar_vocabulario")
    assert "como se diz \"casa\" em inglês" in r.mensagem and "3 para revisar" in r.mensagem
    r = amb.usar("responder_vocabulario", resposta="House")
    assert r.mensagem.startswith("Certo!") and "cachorro" in r.mensagem
    r = amb.usar("responder_vocabulario", resposta="não sei")
    assert "\"cachorro\" é dog" in r.mensagem and "gato" in r.mensagem
    r = amb.usar("responder_vocabulario", resposta="the cat")
    assert r.mensagem.startswith("Certo!") and "cachorro" in r.mensagem       # o errado volta 1 vez
    r = amb.usar("responder_vocabulario", resposta="dog")
    assert "Fim da revisão: 3 acertos, 1 erros" in r.mensagem
    cad = amb.plugin.config.ler("caderno")["ingles"]
    assert cad["casa"]["revisar"] == "2026-12-08" and cad["casa"]["caixa"] == 1
    assert cad["cachorro"]["caixa"] == 1 and cad["cachorro"]["revisar"] == "2026-12-08"
    assert not amb.usar("responder_vocabulario", resposta="dog").ok


def test_espanhol_e_palavra_anotada(amb):
    r = amb.usar("aprender_palavras", idioma="espanhol", quantidade=1)
    assert "casa = casa" in r.mensagem
    r = amb.usar("anotar_palavra", portugues="Abacaxi", palavra="pineapple", pronuncia="páinépol")
    assert r.ok
    amb.dia[0] += dt.timedelta(days=1)
    r = amb.usar("revisar_vocabulario", idioma="ingles")
    assert "abacaxi" in r.mensagem
    assert amb.usar("responder_vocabulario", resposta="pineapple").mensagem.startswith("Certo!")


def test_toda_lista_tem_os_dois_idiomas(amb):
    import sys
    from plugins import carregador as mod
    palavras = sys.modules[f"{mod._pacote('idiomas')}.palavras"]
    assert len(palavras.LISTA) >= 60
    for linha in palavras.LISTA:
        assert len(linha) == 5 and all(linha), linha
    assert len({l[0] for l in palavras.LISTA}) == len(palavras.LISTA)    # sem repetir
