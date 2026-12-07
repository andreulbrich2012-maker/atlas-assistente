"""Testes da amizade (Tamagotchi) com relógio simulado e banco numa pasta temporária.

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_amizade.py
"""
import datetime as dt

import pytest

from amizade import amizade as mod
from amizade.amizade import Amizade, nivel_de, perda_do_dia


def dia(n: int, hora: int = 12) -> float:
    """Instante do dia n (1 = 1º de dezembro de 2026), na hora local pedida."""
    return dt.datetime(2026, 12, 1, hora) .timestamp() + (n - 1) * 86400


class Relogio:
    def __init__(self, agora):
        self.agora = agora

    def __call__(self):
        return self.agora


@pytest.fixture
def rel():
    return Relogio(dia(1))


@pytest.fixture
def a(tmp_path, rel):
    return Amizade(tmp_path / "atlas.db", relogio=rel)


def _pontos(a):
    return a.estado()["pontos"]


# ----------------------------------------------------------------- ganho
def test_primeira_conversa_do_dia_vale_mais(a):
    g1 = a.registrar("conversa")
    assert g1["pontos"] == 2                   # primeira do dia
    g2 = a.registrar("conversa")
    assert g2["pontos"] == 1                   # as seguintes valem menos
    assert _pontos(a) == 3


def test_limites_diarios_por_tipo(a, rel):
    for _ in range(10):
        a.registrar("conversa")
    assert _pontos(a) == 2 + 2                 # primeira + no máximo 2 das seguintes
    for _ in range(5):
        a.registrar("fato_novo")
    assert _pontos(a) == 6                     # fatos: no máximo 2 por dia
    rel.agora = dia(2)
    g = a.registrar("fato_novo", quantidade=5)
    assert g["pontos"] == 2                    # vários fatos de uma vez também respeitam o limite


def test_teto_diario_total(a):
    a.registrar("conversa")                    # 2
    a.registrar("conversa")                    # 1
    a.registrar("fato_novo", 2)                # 2
    a.registrar("xadrez_comecou")              # 1
    a.registrar("xadrez_terminou", detalhe="vitória")   # só sobra 1 do teto de 7
    a.registrar("junto", detalhe="vou_sair")   # 0
    assert _pontos(a) == mod.TETO_DIA == 7


def test_xadrez_e_coisas_juntos(a):
    assert a.registrar("xadrez_comecou")["pontos"] == 1
    assert a.registrar("xadrez_comecou")["pontos"] == 0     # 1 por dia
    assert a.registrar("xadrez_terminou", detalhe="derrota")["pontos"] == 2   # terminar vale mais
    assert a.registrar("junto", detalhe="vou_sair")["pontos"] == 1


def test_bonus_de_sequencia(a, rel):
    ganhos = []
    for n in range(1, 9):
        rel.agora = dia(n)
        ganhos.append(a.registrar("conversa")["pontos"])
    assert ganhos[:2] == [2, 2]                # dias 1 e 2: sem bônus
    assert ganhos[2:6] == [3, 3, 3, 3]         # do 3º dia: +1
    assert ganhos[6:] == [4, 4]                # do 7º dia: +2
    assert a.estado()["sequencia"] == 8


def test_ganho_lento_nao_enche_em_dois_dias(a, rel):
    for n in (1, 2):
        rel.agora = dia(n)
        for _ in range(20):
            for t in ("conversa", "fato_novo", "xadrez_comecou", "xadrez_terminou", "junto"):
                a.registrar(t)
    assert _pontos(a) <= 2 * mod.TETO_DIA
    assert nivel_de(_pontos(a)) == "Conhecido"


def test_maximo_cem(a):
    con = a._conectar()
    with con:
        a._gravar(con, "pontos", 99)
    con.close()
    a.registrar("conversa")
    assert _pontos(a) == 100


# ----------------------------------------------------------------- perda
def test_perda_aumenta_a_cada_dia(a, rel):
    assert [perda_do_dia(k) for k in range(1, 10)] == [3, 4, 5, 6, 7, 8, 9, 10, 10]
    con = a._conectar()
    with con:
        a._gravar(con, "pontos", 50)
    con.close()
    a.registrar("junto")                      # contato no dia 1 (51)
    rel.agora = dia(2)
    assert _pontos(a) == 51                    # o dia 1 teve contato; o dia 2 ainda não acabou
    rel.agora = dia(3)
    assert _pontos(a) == 51 - 3                # dia 2 inteiro sem falar
    rel.agora = dia(5)
    assert _pontos(a) == 51 - 3 - 4 - 5        # dias 3 e 4: perda maior
    assert a.estado()["dias_sem_falar"] == 3


def test_nao_desconta_o_mesmo_dia_duas_vezes(a, rel):
    con = a._conectar()
    with con:
        a._gravar(con, "pontos", 40)
    con.close()
    a.registrar("junto")                      # 41
    rel.agora = dia(3, hora=8)
    assert _pontos(a) == 38
    for hora in (9, 13, 20, 23):               # várias leituras no mesmo dia
        rel.agora = dia(3, hora)
        a.estado()
        a.contexto()
    assert _pontos(a) == 38
    a.registrar("junto")                      # voltou no dia 3: nada mais é descontado
    rel.agora = dia(4)
    assert _pontos(a) == 39


def test_minimo_zero(a, rel):
    a.registrar("conversa")                    # 2 pontos
    rel.agora = dia(30)
    e = a.estado()
    assert e["pontos"] == 0
    assert e["humor"] == "chateado"
    perdas = [ev for ev in e["ultimos"] if ev["tipo"] == "saudade"]
    assert perdas[0]["pontos"] == -2           # só perdeu o que tinha


def test_sem_contato_nunca_nao_perde(a, rel):
    rel.agora = dia(10)
    assert _pontos(a) == 0
    assert a.estado()["dias_sem_falar"] == 0


def test_volta_depois_de_sumir_zera_sequencia(a, rel):
    for n in (1, 2, 3):
        rel.agora = dia(n)
        a.registrar("conversa")
    rel.agora = dia(6)
    assert a.estado()["sequencia"] == 0
    a.registrar("conversa")
    assert a.estado()["sequencia"] == 1


# ----------------------------------------------------------------- níveis e conquistas
def test_niveis():
    assert nivel_de(0) == "Conhecido"
    assert nivel_de(15) == "Colega"
    assert nivel_de(34) == "Colega"
    assert nivel_de(35) == "Amigo"
    assert nivel_de(60) == "Parceiro"
    assert nivel_de(85) == "Melhor amigo"
    assert nivel_de(100) == "Melhor amigo"


def test_subir_de_nivel_avisa_uma_vez(a):
    con = a._conectar()
    with con:
        a._gravar(con, "pontos", 14)
    con.close()
    avisos = []
    a.ouvintes.append(avisos.append)
    g = a.registrar("conversa")
    assert g["subiu"] == "Colega"
    assert mod.texto_para_ilha(g) == ("Agora somos: Colega!", True)
    assert avisos and avisos[-1]["subiu"] == "Colega"
    ctx = a.contexto()
    assert "subir para o nível Colega" in ctx
    assert "subir para o nível" not in a.contexto()     # só uma vez
    assert a.registrar("conversa")["subiu"] is None


def test_conquistas_uma_vez_so(a, rel):
    g = a.registrar("conversa")
    assert "Primeira conversa" in g["conquistas"]
    assert "Primeira conversa" not in a.registrar("conversa")["conquistas"]
    g = a.registrar("xadrez_comecou")
    assert g["conquistas"] == ["Primeira partida de xadrez"]
    assert a.registrar("xadrez_terminou", detalhe="vitória")["conquistas"] == ["Primeira vitória no xadrez"]
    for n in range(2, 8):
        rel.agora = dia(n)
        a.registrar("conversa")
    for n in range(8, 16):
        rel.agora = dia(n)
        a.registrar("fato_novo", 2)
    chaves = [c for c, _n, _d in a.estado()["conquistas"]]
    assert "sete_dias" in chaves and "dez_fatos" in chaves and "tres_dias" in chaves
    assert len(chaves) == len(set(chaves))
    con = a._conectar()
    n = con.execute("SELECT COUNT(*) FROM amizade_conquistas WHERE chave='primeira_conversa'").fetchone()[0]
    con.close()
    assert n == 1


def test_trinta_fatos(a, rel):
    for n in range(1, 17):
        rel.agora = dia(n)
        a.registrar("fato_novo", 2)
    assert "trinta_fatos" in [c for c, _n, _d in a.estado()["conquistas"]]


# ----------------------------------------------------------------- prompt e humor
def test_contexto_muda_com_o_nivel(a):
    ctx = a.contexto()
    assert "Nível: Conhecido (0 de 100)" in ctx
    assert "formal" in ctx
    con = a._conectar()
    with con:
        a._gravar(con, "pontos", 90)
    con.close()
    ctx = a.contexto()
    assert "Melhor amigo" in ctx and "piadas internas" in ctx
    assert a.estado()["humor"] == "muito_feliz"


def test_saudade_uma_vez_e_de_leve(a, rel):
    a.registrar("conversa")
    a.contexto()                               # consome o aviso de conquista
    rel.agora = dia(3)
    ctx = a.contexto()
    assert "1 dia sem falar" in ctx and "sentiu falta" in ctx and "sem cobrar" in ctx
    assert "Humor de fundo: com saudade" in ctx
    assert "sentiu falta" not in a.contexto()  # não fica cobrando
    rel.agora = dia(8)
    ctx = a.contexto()
    assert "chateado" in ctx
    a.registrar("conversa")
    assert "chateado" not in a.contexto()      # voltou a conversar: passou


def test_ferramenta_como_esta_nossa_amizade(tmp_path, rel, monkeypatch):
    from executor.registro import Registro
    monkeypatch.setattr(mod, "_atual", Amizade(tmp_path / "atlas.db", relogio=rel))
    mod.avisar("conversa")
    reg = Registro(pasta_dados=tmp_path, modulos=["amizade.ferramentas"])
    assert "como_esta_nossa_amizade" in reg.ferramentas
    res = reg.executar("como_esta_nossa_amizade", {})
    assert res.ok and "2 de 100" in res.mensagem and "Faltam 13 para Colega" in res.mensagem
    assert res.dados["nivel"] == "Conhecido"
    assert "Primeira conversa" in res.dados["conquistas"]


def test_gancho_do_executor_e_desligada(tmp_path, rel, monkeypatch):
    from executor.contrato import Resultado
    monkeypatch.setattr(mod, "_atual", None)
    assert mod.avisar("conversa") is None      # desligada: não faz nada
    assert mod.contexto() == ""
    a = Amizade(tmp_path / "atlas.db", relogio=rel)
    monkeypatch.setattr(mod, "_atual", a)
    mod.ao_executar("vou_sair", {}, Resultado(True, "ok"))
    mod.ao_executar("vou_sair", {}, Resultado(False, "falhou"))      # falhou: não conta
    mod.ao_executar("mudar_volume", {}, Resultado(True, "ok"))       # não é coisa junto
    mod.ao_executar("ferramenta_que_nao_existe", {}, Resultado(True, "ok"))
    assert a.estado()["estatisticas"]["juntos"] == 1


def test_xadrez_conta_fim_uma_vez(tmp_path, rel, monkeypatch):
    from hud.miniapps.xadrez import ferramentas as fx
    a = Amizade(tmp_path / "atlas.db", relogio=rel)
    monkeypatch.setattr(mod, "_atual", a)

    class P:
        terminou = True

        def estado(self):
            return {"motivo": "xeque-mate", "vencedor": "humano"}
    p = P()
    fx._contar_fim(p)
    fx._contar_fim(p)
    est = a.estado()["estatisticas"]
    assert est["terminadas"] == 1 and est["vitorias"] == 1
    q = P()
    q.estado = lambda: {"motivo": "abandono", "vencedor": "atlas"}
    fx._contar_fim(q)
    assert a.estado()["estatisticas"]["terminadas"] == 1


def test_memoria_conta_so_fatos_novos(tmp_path, monkeypatch):
    from config import ajustes
    from memoria import memoria
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    contagem = {}
    memoria.aplicar([{"acao": "adicionar", "arquivo": "perfil.md", "fato": "Bia tem 12 anos."},
                     {"acao": "adicionar", "arquivo": "perfil.md", "fato": "Gosta de xadrez."}], contagem)
    assert contagem["adicionados"] == 2
    memoria.aplicar([{"acao": "adicionar", "arquivo": "perfil.md", "fato": "Bia tem 12 anos."},
                     {"acao": "substituir", "arquivo": "perfil.md", "antigo": "Gosta de xadrez.",
                      "novo": "Gosta muito de xadrez."}], contagem)
    assert contagem["adicionados"] == 0        # repetido e correção não são fatos novos
