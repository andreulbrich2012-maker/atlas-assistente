"""Pacote Arquitetura e engenharia (plugins/exemplos/arquitetura)."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("arquitetura", tmp_path, monkeypatch)


def test_manifesto():
    info = manifesto("arquitetura")
    assert info.para == ["arquiteto", "engenheiro"] and info.exemplos and info.permissoes == []
    assert {"perda", "rendimento_tinta", "trabalha_sabado"} <= {c["chave"] for c in info.configuracoes}


def test_areas(amb):
    assert amb.rodar("obra_area", forma="retangulo", largura=3.5, comprimento=4.2).mensagem == \
        "Dá 14,7 metros quadrados."
    assert amb.rodar("obra_area", forma="circulo", raio=1).dados["area_m2"] == pytest.approx(3.1416, abs=1e-3)
    assert amb.rodar("obra_area", forma="trapezio", largura=10, base_menor=6, altura=5).dados["area_m2"] == 40
    r = amb.rodar("obra_area", forma="comodos", comodos=[[3, 4], [2.5, 3]])
    assert r.mensagem == "Somando 2 cômodos: 19,5 metros quadrados."
    assert not amb.rodar("obra_area", forma="triangulo", largura=3).ok


def test_parede_desconta_vaos(amb):
    r = amb.rodar("obra_area_parede", largura=3, comprimento=4, pe_direito=2.5)
    assert r.dados["bruta_m2"] == 35 and r.dados["area_m2"] == pytest.approx(35 - 1.68 - 1.2)


def test_conversoes(amb):
    r = amb.rodar("obra_converter", valor=3, de="alqueires paulistas", para="hectares")
    assert r.dados["resultado"] == pytest.approx(7.26) and r.mensagem == "3 alqueires paulistas dá 7,26 hectares."
    assert amb.rodar("obra_converter", valor=25, de="MPa", para="kgf/cm²").dados["resultado"] == \
        pytest.approx(254.93, abs=0.01)
    assert amb.rodar("obra_converter", valor=10, de="pés", para="metros").dados["resultado"] == pytest.approx(3.048)
    assert not amb.rodar("obra_converter", valor=1, de="m", para="litro").ok
    assert not amb.rodar("obra_converter", valor=1, de="braça", para="m").ok


def test_materiais(amb):
    r = amb.rodar("obra_materiais", material="tinta", area=80)
    assert r.dados["latas"] == 1 and r.dados["galoes"] == 0 and "responsável técnico" in r.mensagem
    r = amb.rodar("obra_materiais", material="tinta", area=30, demaos=2)    # 6,3 L
    assert r.dados["latas"] == 0 and r.dados["galoes"] == 2
    r = amb.rodar("obra_materiais", material="concreto", volume=2)
    assert r.dados["sacos"] == 16 and "16 sacos de cimento" in r.mensagem
    assert "metros cúbicos de areia" in amb.rodar("obra_materiais", material="concreto", volume=4).mensagem
    assert amb.rodar("obra_materiais", material="bloco", area=10).dados["unidades"] == 275
    r = amb.rodar("obra_materiais", material="piso", area=20, m2_por_caixa=2.5)
    assert r.dados["caixas"] == 9 and "22 metros quadrados" in r.mensagem
    amb.m.plugin._contexto.configuracoes["perda"] = 0
    assert amb.rodar("obra_materiais", material="piso", area=20, m2_por_caixa=2.5).dados["caixas"] == 8
    assert not amb.rodar("obra_materiais", material="concreto").ok


def test_cronograma_pula_natal_e_fim_de_semana(amb):
    r = amb.rodar("obra_etapa", obra="Casa do Centro", etapa="fundação", dias=10, inicio="hoje")
    assert r.dados == {"inicio": "2026-12-07", "fim": "2026-12-18"}
    r = amb.rodar("obra_etapa", obra="casa do centro", etapa="alvenaria", dias=5, depois_de="fundacao")
    assert r.dados == {"inicio": "2026-12-21", "fim": "2026-12-28"}
    r = amb.rodar("obra_cronograma")
    assert r.mensagem == "Obra Casa do Centro. Agora: fundação. Termina segunda, 28/12/2026."
    assert amb.rodar("obra_etapa_concluida", etapa="fundação").ok
    assert not amb.rodar("obra_etapa", obra="x", etapa="y", dias=2, depois_de="nada").ok
    assert amb.rodar("obra_cronograma").mensagem.startswith("Obra Casa do Centro.")  # sem obra "x" vazia


def test_sabado_e_atraso(amb):
    amb.m.plugin._contexto.configuracoes["trabalha_sabado"] = True
    r = amb.rodar("obra_etapa", obra="Galpão", etapa="telhado", dias=3, inicio="03/12/2026")
    assert r.dados == {"inicio": "2026-12-03", "fim": "2026-12-05"}
    assert "Atrasada: telhado" in amb.rodar("obra_cronograma", obra="galpao").mensagem
