"""Pacote Advogado (plugins/exemplos/advogado): prazos, audiências, modelos, jurisprudência."""
import pytest

from _pacotes_trabalho import ligar, manifesto


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("advogado", tmp_path, monkeypatch)


@pytest.fixture
def navegador(amb, monkeypatch):
    abertos = []
    monkeypatch.setattr(amb.m.webbrowser, "open", lambda url: abertos.append(url) or True)
    return abertos


def test_manifesto():
    info = manifesto("advogado")
    assert info.para == ["advogado"] and info.exemplos and not info.obrigatorio
    assert info.permissoes == []
    chaves = {c["chave"] for c in info.configuracoes}
    assert {"justica", "feriados_locais", "recesso"} <= chaves


def test_prazo_dias_uteis_simples(amb):
    r = amb.rodar("prazo_processual", data="01/03/2027", dias=15)
    assert r.ok and r.dados["vencimento"] == "2027-03-22"
    assert "vence segunda, 22/03/2027" in r.mensagem and "calendário do tribunal" in r.mensagem


def test_semana_santa_estadual_e_federal(amb):
    r = amb.rodar("prazo_processual", data="15/03/2027", dias=10)
    assert r.dados["vencimento"] == "2027-03-30"           # pula só a Sexta-feira Santa
    amb.m.plugin._contexto.configuracoes["justica"] = "federal"
    r = amb.rodar("prazo_processual", data="15/03/2027", dias=10)
    assert r.dados["vencimento"] == "2027-04-01"           # Lei 5.010: quarta e quinta santas


def test_recesso_suspende(amb):
    r = amb.rodar("prazo_processual", data="15/12/2026", dias=5)
    assert r.dados["vencimento"] == "2027-01-22"
    amb.m.plugin._contexto.configuracoes["recesso"] = False
    r = amb.rodar("prazo_processual", data="15/12/2026", dias=5)
    assert r.dados["vencimento"] == "2026-12-22"


def test_feriado_local_e_consciencia_negra(amb):
    # 19/11/2026 (quinta) + 2 dias úteis: 20/11 é feriado nacional -> 23 (seg) e 24 (ter)
    assert amb.rodar("prazo_processual", data="19/11/2026", dias=2).dados["vencimento"] == "2026-11-24"
    amb.m.plugin._contexto.configuracoes["feriados_locais"] = "23/11, lixo, 99/99"
    assert amb.rodar("prazo_processual", data="19/11/2026", dias=2).dados["vencimento"] == "2026-11-25"


def test_corridos_penal_termina_no_util(amb):
    r = amb.rodar("prazo_processual", data="01/03/2027", dias=5, contagem="corridos")
    assert r.dados["vencimento"] == "2027-03-08"           # cairia no sábado 06/03


def test_dje_publicacao_no_dia_util_seguinte(amb):
    r = amb.rodar("prazo_processual", data="05/03/2027", dias=1, disponibilizado_no_dje=True)
    assert r.dados["inicio"] == "2027-03-08" and r.dados["vencimento"] == "2027-03-09"


def test_guardar_listar_e_dar_baixa(amb):
    amb.rodar("prazo_processual", data="hoje", dias=3, processo="Maria x Banco", descricao="réplica")
    amb.rodar("audiencia_marcar", processo="João", data="amanhã", hora="14h", tipo="conciliação")
    r = amb.rodar("prazos_proximos", dias=7)
    assert "audiência conciliação do João: amanhã às 14h" in r.mensagem
    assert "réplica do Maria x Banco: quinta (10/12)" in r.mensagem
    assert amb.rodar("prazo_cumprido", processo="maria").ok
    assert "Maria" not in amb.rodar("prazos_proximos").mensagem


def test_audiencia_conflito(amb):
    amb.rodar("audiencia_marcar", processo="A", data="10/12", hora="14h")
    r = amb.rodar("audiencia_marcar", processo="B", data="10/12", hora="14:30")
    assert "bate com a do A" in r.mensagem


def test_data_ruim(amb):
    assert not amb.rodar("prazo_processual", data="no dia que der", dias=5).ok


def test_modelo_procuracao(amb):
    amb.m.plugin._contexto.configuracoes["advogado"] = "Dra. Ana Souza"
    r = amb.rodar("modelo_peca", tipo="procuracao", cliente="João Silva", objeto="ação de cobrança")
    texto = open(r.dados["arquivo"], encoding="utf-8").read()
    assert "João Silva" in texto and "Dra. Ana Souza" in texto and "ação de cobrança" in texto
    assert "Curitiba, 7 de dezembro de 2026" in texto and "não substitui" in texto
    assert "campos para completar" in r.mensagem


def test_jurisprudencia_so_com_fonte(amb, navegador):
    assert not amb.rodar("jurisprudencia_guardar", tribunal="stj", numero="REsp 1",
                         tema="dano moral", link="de cabeça").ok
    assert amb.rodar("jurisprudencia_guardar", tribunal="stj", numero="REsp 1.234.567/SP",
                     tema="dano moral negativação indevida", resumo="Dano in re ipsa.",
                     link="https://scon.stj.jus.br/x").ok
    r = amb.rodar("jurisprudencia_pesquisar", tema="dano moral", tribunal="stj")
    assert "REsp 1.234.567/SP" in r.mensagem and navegador[0].startswith("https://scon.stj.jus.br/")


def test_aviso_uma_vez_por_dia(amb):
    amb.rodar("prazo_processual", data="04/12/2026", dias=1, processo="Pedro")   # vence hoje
    amb.m.aviso_do_dia()
    amb.m.aviso_do_dia()
    assert [t for t in amb.ilha if t.startswith("⚖️ Prazos")] == ["⚖️ Prazos: Pedro hoje"]
