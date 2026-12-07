"""Testes da escola (escola/): portal GVdasa, memória, proativo, ferramentas e livros.

Tudo com JSON FALSO (aluno, professores e notas inventados): sem Chrome, sem rede,
pasta temporária para dados e memória.
Rodar:  PYTHONPATH=. nice -n 19 /home/user/Atlas/.venv/bin/python -m pytest tests/test_escola.py -q
"""
import datetime as dt
import json

import pytest

from config import ajustes
from escola import ferramentas, livros, memoria_escola, portal, proativo
from executor.contrato import Ferramenta, Nivel, Resultado
from executor.registro import Registro
from tempo import horas

FUSO = horas.FUSO
AGORA = dt.datetime(2026, 11, 2, 6, 50, tzinfo=FUSO)      # uma segunda-feira


# ---------------- dados falsos (o formato que o JS devolve) ----------------
def boletim_falso():
    def disc(nome, notas, media="", situacao=""):
        mods = [{"n": i + 1, "av": [{"t": "2", "v": v}, {"t": "10", "v": "1", "f": "1"}]}
                for i, v in enumerate(notas)]
        mods.append({"n": 0, "av": [{"t": "999", "v": "17,0"}, {"t": "3", "v": media},
                                    {"t": "0", "v": situacao}]})
        return {"nome": nome, "area": "Área", "extra": False, "modulos": mods}
    return [{"media": "6.000",
             "modulos": [{"n": 1, "descricao": "1º Trimestre", "final": False, "tipos": []},
                         {"n": 0, "descricao": "Resultado", "final": True,
                          "tipos": [{"id": "999", "d": "Total Pontos"}, {"id": "3", "d": "MédiaAnual MA"},
                                    {"id": "0", "d": "Resultado"}]}],
             "disciplinas": [disc("Matemática", ["7,5", "5,0", " "]),
                             disc("História", ["9,0", "8,0", "9,5"], "8,8", "Aprovado(a)")]}]


def cru_falso():
    return {
        "turma": {"ano": "2026", "ciclo": "8º Ano", "turma": "T8X", "turno": "Manhã",
                  "curso": "Ensino Fundamental", "inicio": "10/02/2026", "fim": "18/12/2026"},
        "enturmacoes": [{"curso": "Ensino Fundamental", "ciclo": "8º Ano", "turma": "T8X", "turno": "Manhã",
                         "regular": True, "ativa": True, "ano": "2026"},
                        {"curso": "Eletivas", "ciclo": "Esportivas", "disciplina": "Futsal", "turno": "Tarde",
                         "regular": False, "ativa": True, "ano": "2026"}],
        "componentes": [{"materia": "Matemática", "professor": "Prof. Teste Um"},
                        {"materia": "História", "professor": "Prof. Teste Dois"}],
        "ciclo": {"atual": "3", "modulos": [{"n": "1", "descricao": "Trimestre", "inicio": "2026-02-10",
                                             "fim": "2026-05-20"}]},
        "boletim": boletim_falso(),
        "horarios": [
            {"titulo": "Matemática", "ini": "2026-11-02T07:30:00+00:00", "fim": "2026-11-02T08:20:00+00:00",
             "tipo": "N", "materia": "Matemática", "professor": "Prof. Teste Um", "detalhe": None, "id": ""},
            {"titulo": "Matemática", "ini": "2026-11-02T08:20:00+00:00", "fim": "2026-11-02T09:10:00+00:00",
             "tipo": "N", "materia": "Matemática", "professor": "Prof. Teste Um", "detalhe": None, "id": ""},
            {"titulo": "História", "ini": "2026-11-02T09:10:00+00:00", "fim": "2026-11-02T10:00:00+00:00",
             "tipo": "N", "materia": "História", "professor": "Prof. Teste Dois", "detalhe": None, "id": ""},
            {"titulo": "Prova parcial", "ini": "2026-11-03T07:30:00+00:00", "fim": "2026-11-03T08:20:00+00:00",
             "tipo": "C", "materia": "História", "professor": "Prof. Teste Dois",
             "detalhe": "Prova sobre o período regencial, págs 86 a 99.", "id": "p1"},
            {"titulo": "Prova parcial", "ini": "2026-11-03T08:20:00+00:00", "fim": "2026-11-03T09:10:00+00:00",
             "tipo": "C", "materia": "História", "professor": "Prof. Teste Dois",
             "detalhe": "Prova sobre o período regencial, págs 86 a 99.", "id": "p1"},
            {"titulo": "Jornal de época", "ini": "2026-11-06T10:20:00+00:00", "fim": "2026-11-06T11:10:00+00:00",
             "tipo": "C", "materia": "História", "professor": "Prof. Teste Dois",
             "detalhe": "Entregar no email fulano@escola.test ou ligar (51) 99999-1234.", "id": "t1"},
            {"titulo": "Feriado Nacional", "ini": "2026-11-20T07:30:00+00:00", "fim": "2026-11-20T20:00:00+00:00",
             "tipo": "S", "materia": "História", "professor": None, "detalhe": None, "id": ""},
            {"titulo": "Revisão para a prova", "ini": "2026-10-20T07:30:00+00:00",
             "fim": "2026-10-20T08:20:00+00:00", "tipo": "C", "materia": "Matemática",
             "professor": "Prof. Teste Um", "detalhe": "Revisão em folha A4", "id": "r1"},
        ],
        "cronograma": [
            {"data": "2026-11-02", "letivo": True, "feriado": False, "descricaoFeriado": "", "aulas": [
                {"materia": "Matemática", "professor": "Prof. Teste Um", "horario": "Manhã 1º 07:30 - 08:20",
                 "ini": "07:30", "fim": "08:20", "previsto": "Estatística e probabilidade", "realizado": ""},
                {"materia": "Matemática", "professor": "Prof. Teste Um", "horario": "Manhã 2º 08:20 - 09:10",
                 "ini": "08:20", "fim": "09:10", "previsto": "Estatística e probabilidade", "realizado": ""},
                {"materia": "História", "professor": "Prof. Teste Dois", "horario": "Manhã 3º 09:10 - 10:00",
                 "ini": "09:10", "fim": "10:00", "previsto": "", "realizado": ""},
                {"materia": "História", "professor": "Prof. Teste Dois", "horario": "Manhã 4º 10:20 - 11:10",
                 "ini": "10:20", "fim": "11:10", "previsto": "período regencial", "realizado": ""}]}],
    }


LIVROS_CRU = {"total": 3, "livros": [
    {"id": "a", "titulo": "Coleção X - 8º ano - História - Parte 2", "ia": True, "series": ["8º Ano EF"],
     "materias": ["História"], "colecao": "Coleção X",
     "capitulos": [[0, "   "], [69, "História - Unidade 4 - O Brasil monárquico"],
                   [70, "História - Unidade 4 - Capítulo 11 - O Primeiro Reinado"],
                   [86, "História - Unidade 4 - Capítulo 12 - O período regencial"],
                   [100, "História - Unidade 4 - Capítulo 13 - Segundo Reinado: economia"]]},
    {"id": "b", "titulo": "Coleção X - 8º ano - História - Parte 1", "ia": True, "series": ["8º Ano EF"],
     "materias": ["História"], "colecao": "Coleção X",
     "capitulos": [[16, "História - Unidade 1 - Capítulo 1 - O Iluminismo"],
                   [34, "História - Unidade 1 - Capítulo 2 - A Revolução Francesa"]]},
    {"id": "c", "titulo": "Projeto Pack - Algo", "ia": False, "series": ["8º Ano EF"],
     "materias": ["Física"], "colecao": "Pack: Recurso", "capitulos": [[0, "a"], [1, "b"]]},
]}


# ---------------- falsos do navegador ----------------
class NavFalso:
    def __init__(self, resultado, abas=None):
        self.resultado = resultado
        self.abas = abas if abas is not None else []
        self.acoes = []
        self.gateway = False

    def gateway_no_ar(self):
        return self.gateway

    def garantir(self, url="about:blank"):
        self.acoes.append(("garantir",))

    def api(self, metodo, caminho, corpo=None, tempo=20):
        self.acoes.append((metodo, caminho, corpo))
        if caminho == "/tabs":
            return {"tabs": self.abas}
        if caminho == "/tabs/open":
            return {"targetId": "NOVA", "url": corpo["url"]}
        return {}

    def agir(self, acao, tempo=20):
        self.acoes.append(("agir", acao.get("targetId"), acao["fn"][:30]))
        r = self.resultado(acao) if callable(self.resultado) else self.resultado
        return {"result": r}

    def descer_gateway(self):
        self.acoes.append(("descer",))


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    portal.definir_pasta(tmp_path)
    monkeypatch.setattr(portal.time, "sleep", lambda s: None)
    monkeypatch.setenv("ESCOLA_PORTAL", "escola.aluno.gvdasa.com.br")
    monkeypatch.setattr(proativo, "plugin_ligado", lambda: True)   # plugin escola ligado
    yield tmp_path
    portal.definir_pasta(None)


# ---------------- portal: parse ----------------
def test_parse_notas():
    n = portal.parse_notas(cru_falso())
    assert n["ano"] == "2026" and n["turma"] == "T8X" and n["trimestre_atual"] == "3"
    assert n["media_aprovacao"] == "6"
    mat, his = n["materias"]
    assert mat["materia"] == "Matemática" and mat["professor"] == "Prof. Teste Um"
    assert mat["trimestres"] == {"1": "7,5", "2": "5,0"}            # nota em branco não entra
    assert mat["faltas"] == {"1": 1, "2": 1, "3": 1}
    assert his["media_anual"] == "8,8" and his["situacao"] == "Aprovado(a)"


def test_parse_agenda_categorias_e_limpeza():
    ag = portal.parse_agenda(cru_falso())
    por_id = {i["id"]: i for i in ag["itens"]}
    assert por_id["p1"]["categoria"] == "prova"
    assert por_id["p1"]["inicio"] == "07:30" and por_id["p1"]["fim"] == "09:10"   # 2 períodos = 1 item
    assert por_id["t1"]["categoria"] == "trabalho"
    assert "fulano@" not in por_id["t1"]["detalhe"] and "99999" not in por_id["t1"]["detalhe"]
    assert por_id["r1"]["categoria"] == "atividade"                 # revisão não é prova
    feriado = [i for i in ag["itens"] if i["codigo"] == "S"][0]
    assert feriado["categoria"] == "sem_aula" and feriado["materia"] == ""
    assert len(ag["aulas"]) == 3 and ag["aulas"][0][:4] == ["2026-11-02", "07:30", "08:20", "Matemática"]


@pytest.mark.parametrize("titulo,detalhe,esperado", [
    ("Avaliação Parcial 1", "", "prova"), ("Trabalho 1 - Maquete", "", "trabalho"),
    ("Cúpula da Antártida", "debate em grupos", "apresentacao"),
    ("Pesquisa - leis", "Apresentação dos artigos.", "apresentacao"),
    ("Calendário de Advento", "Trazer folha A3", "atividade"),
    ("Exercícios unit 5", "Conteúdo: past continuous", "atividade"),
])
def test_categoria(titulo, detalhe, esperado):
    assert portal.categoria(titulo, detalhe) == esperado


def test_grade_e_periodos():
    ag = portal.parse_agenda(cru_falso())
    grade = portal.grade_semanal(ag["aulas"])
    assert grade == {0: [["07:30", "08:20", "Matemática"], ["08:20", "09:10", "Matemática"],
                         ["09:10", "10:00", "História"]]}
    cr = portal.parse_cronograma(cru_falso())
    assert portal.periodos(cr) == [[1, "07:30", "08:20"], [2, "08:20", "09:10"],
                                   [3, "09:10", "10:00"], [4, "10:20", "11:10"]]


def test_montar_js():
    js = portal.montar_js({"notas": True, "agenda": ["2026-11-01", "2026-11-22"]})
    assert '"notas": true' in js and "2026-11-22" in js and "__PEDIDO__" not in js
    assert "loginservice" in js and "credentials: 'include'" in js


# ---------------- portal: navegador ----------------
def test_consultar_usa_aba_do_portal(pasta):
    abas = [{"targetId": "X1", "url": "https://escola.aluno.gvdasa.com.br/agenda-turma"}]
    nav = NavFalso({"turma": {}, "horarios": []}, abas)
    r = portal.consultar({"agenda": ["a", "b"]}, nav=nav)
    assert r == {"turma": {}, "horarios": []}
    assert any(a[:2] == ("agir", "X1") for a in nav.acoes)
    assert not any(a[0] == "POST" and a[1] == "/tabs/open" for a in nav.acoes)
    assert ("descer",) in nav.acoes                    # o gateway estava desligado


def test_consultar_sem_login_para(pasta):
    nav = NavFalso({"login": True, "url": "https://login.escola.test/loginservice"})
    with pytest.raises(portal.SemLogin) as e:
        portal.consultar({"notas": True}, nav=nav)
    assert str(e.value) == portal.SEM_LOGIN
    assert ("DELETE", "/tabs/NOVA", None) in nav.acoes    # a aba que ele abriu, fecha


def test_consultar_aba_de_login_nem_abre(pasta):
    nav = NavFalso({}, [{"targetId": "L", "url": "https://login.escola.test/loginservice/x"}])
    with pytest.raises(portal.SemLogin):
        portal.consultar({"notas": True}, nav=nav)
    assert not any(a[0] == "agir" for a in nav.acoes)


def test_ler_tudo_grava_cache(pasta):
    nav = NavFalso(cru_falso(), [{"targetId": "X1", "url": "https://escola.aluno.gvdasa.com.br/"}])
    d = portal.ler_tudo(nav=nav, agora=AGORA)
    for nome in ("notas", "agenda", "cronograma"):
        assert (pasta / "escola" / f"{nome}.json").exists()
        assert portal.carregar(nome)["lido_em"].startswith("2026-11-02T06:50")
    assert d["agenda"]["de"] == "2026-11-02"


# ---------------- memória ----------------
def dados_tudo():
    cru = cru_falso()
    ag = portal.parse_agenda(cru)
    ag.update({"turma": cru["turma"], "enturmacoes": cru["enturmacoes"]})
    return {"turma": cru["turma"], "enturmacoes": cru["enturmacoes"], "notas": portal.parse_notas(cru),
            "agenda": ag, "cronograma": portal.parse_cronograma(cru)}


def test_memoria_sem_duplicar_e_substitui(pasta):
    from memoria import memoria
    n1 = memoria_escola.atualizar(dados_tudo())
    assert n1 > 0
    prof = memoria.ler("escola/professores.md")
    assert prof.startswith("# Professores do usuário")
    assert "Professor(a) de Matemática: Prof. Teste Um" in prof
    periodos = memoria.ler("escola/materias-e-periodos.md")
    assert "8º Ano de 2026" in periodos and "no ano seguinte" in periodos
    assert "Horário de segunda (8º Ano de 2026): 07:30–09:10 Matemática; 09:10–10:00 História." in periodos
    assert "intervalo 10:00–10:20" in periodos
    assert "Futsal (tarde)" in periodos
    notas = memoria.ler("escola/notas.md")
    assert "Notas de Matemática (2026): 1º tri 7,5 · 2º tri 5,0" in notas
    trab = memoria.ler("escola/trabalhos.md")
    assert "2026-11-03 · História · Prova parcial · prova (terça, 07:30)" in trab
    assert "@" not in trab and "99999" not in trab
    indice = memoria.indice()
    for arq in ("professores", "materias-e-periodos", "notas", "trabalhos"):
        assert f"escola/{arq}.md" in indice
    # de novo, igual: nada muda
    assert memoria_escola.atualizar(dados_tudo()) == 0
    # nota nova: substitui a linha da matéria (não duplica)
    d = dados_tudo()
    d["notas"]["materias"][0]["trimestres"]["3"] = "8,0"
    assert memoria_escola.atualizar(d) == 1
    notas = memoria.ler("escola/notas.md")
    assert notas.count("Notas de Matemática") == 1 and "3º tri 8,0" in notas


def test_contexto_da_memoria_nao_leva_escola(pasta):
    from memoria import memoria
    memoria_escola.atualizar(dados_tudo())
    assert all("Notas de" not in t for t in memoria._detalhes_curtos())


# ---------------- proativo ----------------
def leitor(agenda_cru):
    def ler(**kw):
        cru = dict(cru_falso())
        cru["horarios"] = agenda_cru
        ag = portal.parse_agenda(cru)
        ag.update({"turma": cru["turma"], "enturmacoes": cru["enturmacoes"]})
        portal.salvar("agenda", ag, kw.get("agora"))
        return {"turma": cru["turma"], "enturmacoes": cru["enturmacoes"], "notas": portal.parse_notas(cru),
                "agenda": ag, "cronograma": portal.parse_cronograma(cru)}
    return ler


def test_verificacao_diaria_e_novidades(pasta):
    base = cru_falso()["horarios"]
    r = proativo.verificacao_diaria(agora=AGORA, ler=leitor(base))
    assert r["ok"] and r["novos"] == []                   # primeira vez: nada é "novo"
    ids = [t["id"] for t in r["itens"]]
    assert ids == ["p1"]                                  # só o que vence em até 3 dias
    assert r["itens"][0]["prazo"].startswith("amanhã")
    # mesmo dia: não lê de novo
    chamado = []
    proativo.verificacao_diaria(agora=AGORA, ler=lambda **k: chamado.append(1))
    assert chamado == []
    # no dia seguinte aparece uma apresentação nova para daqui a 10 dias
    novo = dict(base[5], id="a9", titulo="Seminário sobre a Antártida", ini="2026-11-13T09:10:00+00:00",
                fim="2026-11-13T10:00:00+00:00", detalhe="Apresentação em grupo")
    r2 = proativo.verificacao_diaria(agora=AGORA + dt.timedelta(days=1), ler=leitor(base + [novo]))
    assert r2["novos"] == ["a9"]
    novo_item = [t for t in r2["itens"] if t["id"] == "a9"][0]
    assert novo_item["novo"] and novo_item["categoria"] == "apresentacao"
    texto = proativo.texto_haiku(r2["itens"])
    assert "NOVO apresentação: Seminário sobre a Antártida de História" in texto
    assert "quer que eu já comece" in texto
    ctx = proativo.contexto(AGORA + dt.timedelta(days=1))
    assert "Seminário sobre a Antártida" in ctx and "comecar_trabalho" in ctx


def test_verificacao_sem_login_usa_cache(pasta):
    def sem_login(**kw):
        raise portal.SemLogin(portal.SEM_LOGIN)
    r = proativo.verificacao_diaria(agora=AGORA, ler=sem_login)
    assert not r["ok"] and r["erro"] == portal.SEM_LOGIN and r["itens"] == []
    assert not proativo.ja_verificou_hoje(AGORA)          # tenta de novo mais tarde


def test_conferir_do_dia_avisa_curto(pasta, monkeypatch):
    monkeypatch.setattr(portal, "ler_tudo", leitor(cru_falso()["horarios"]))
    falas = []
    proativo.conferir_do_dia(falas.append, agora=AGORA, silencio=lambda: False)
    assert falas == ["Lembrete da escola: prova de História amanhã."]
    falas.clear()
    proativo.conferir_do_dia(falas.append, agora=AGORA, silencio=lambda: False)
    assert falas == []                                    # já verificou hoje


def test_conferir_respeita_silencio(pasta, monkeypatch):
    monkeypatch.setattr(portal, "ler_tudo", leitor(cru_falso()["horarios"]))
    falas = []
    proativo.conferir_do_dia(falas.append, agora=AGORA, silencio=lambda: True)
    assert falas == []


def test_frase_aviso_pergunta_do_trabalho():
    hoje = AGORA.date()
    it = proativo.item_para_manha({"id": "t", "materia": "História", "categoria": "trabalho",
                                   "titulo": "Jornal", "data": "2026-11-03", "detalhe": ""}, hoje, True)
    f = proativo.frase_aviso([it])
    assert f == "Novidade da escola: trabalho de História amanhã. Quer que eu já comece o trabalho de História?"


# ---------------- gancho do trabalho ----------------
ITEM = {"id": "t1", "materia": "História", "categoria": "trabalho", "titulo": "Jornal de época",
        "data": "2026-11-06", "detalhe": "Primeira página de um jornal do século XIX."}


def test_preparar_trabalho_sem_ferramenta_anota(pasta):
    reg = Registro(pasta_dados=pasta, modulos=[])
    r = proativo.preparar_trabalho(ITEM, registro=reg)
    assert r.ok and r.dados == {"anotado": True}
    anotados = json.loads((pasta / "escola" / "para_comecar.json").read_text(encoding="utf-8"))
    assert anotados[0]["id"] == "t1" and "Jornal de época" in anotados[0]["pedido"]
    proativo.preparar_trabalho(ITEM, registro=reg)       # não duplica
    assert len(json.loads((pasta / "escola" / "para_comecar.json").read_text(encoding="utf-8"))) == 1


def test_preparar_trabalho_chama_pedir_ao_claude(pasta):
    chamadas = []

    def pedir(pedido, titulo=""):
        chamadas.append((pedido, titulo))
        return Resultado(True, "Pedi ao Claude.")
    reg = Registro(pasta_dados=pasta, modulos=[], ferramentas=[Ferramenta(
        nome="pedir_ao_claude", descricao="x", nivel=Nivel.CONFIRMA, funcao=pedir,
        parametros={"type": "object", "properties": {"pedido": {"type": "string"}, "titulo": {"type": "string"}},
                    "required": ["pedido", "titulo"]})])
    r = proativo.preparar_trabalho(ITEM, registro=reg)
    assert r.ok and r.mensagem == "Pedi ao Claude."
    assert "Jornal de época" in chamadas[0][0] and chamadas[0][1].startswith("Escola: História")


def test_registro_atual():
    from executor import registro
    r = Registro(pasta_dados=pytest.importorskip("tempfile").mkdtemp(), modulos=[])
    assert registro.atual() is r


# ---------------- ferramentas ----------------
@pytest.fixture
def com_cache(pasta, monkeypatch):
    monkeypatch.setattr(horas, "agora", lambda: AGORA)
    cru = cru_falso()
    portal.salvar("notas", portal.parse_notas(cru), AGORA)
    ag = portal.parse_agenda(cru)
    ag.update({"de": "2026-10-19", "ate": "2026-11-23"})
    portal.salvar("agenda", ag, AGORA)
    cr = portal.parse_cronograma(cru)
    portal.salvar("cronograma", cr, AGORA)
    portal.salvar("livros", livros.parse_livros(LIVROS_CRU) | {"serie": "8º Ano"}, AGORA)
    return pasta


def test_ferramentas_registradas(pasta):
    reg = Registro(pasta_dados=pasta, modulos=["escola.ferramentas"])
    for nome in ("como_estao_minhas_notas", "o_que_tem_na_escola", "trabalhos_pendentes",
                 "comecar_trabalho", "conteudo_do_livro", "provavel_conteudo"):
        assert nome in reg.ferramentas and reg.ferramentas[nome].nivel == Nivel.LIVRE


def test_notas_do_cache(com_cache):
    r = ferramentas.como_estao_minhas_notas("matemática")
    assert r.ok and "Matemática: 1º tri 7,5, 2º tri 5,0 (abaixo da média!)." in r.mensagem
    assert "História" not in r.mensagem.split("\n", 1)[1]


def test_o_que_tem_hoje_e_amanha(com_cache):
    hoje = ferramentas.o_que_tem_na_escola("hoje").mensagem
    assert "segunda 02/11: aulas: 07:30 Matemática, 09:10 História." in hoje
    assert "Programação: Matemática: Estatística e probabilidade | História: período regencial." in hoje
    amanha = ferramentas.o_que_tem_na_escola("amanha").mensagem
    assert "prova de História: Prova parcial" in amanha
    semana = ferramentas.o_que_tem_na_escola("semana").mensagem
    assert "trabalho de História: Jornal de época" in semana


def test_trabalhos_pendentes(com_cache):
    r = ferramentas.trabalhos_pendentes()
    linhas = r.mensagem.splitlines()
    assert linhas[0].startswith("- prova de História: Prova parcial, amanhã")
    assert linhas[1].startswith("- trabalho de História: Jornal de época, sexta, 06/11 (em 4 dias)")
    assert "Revisão" not in r.mensagem                       # passou e é atividade


def test_comecar_trabalho_acha_pelo_nome(com_cache, monkeypatch):
    feitos = []
    monkeypatch.setattr(proativo, "preparar_trabalho", lambda item: feitos.append(item["id"]) or Resultado(True, "ok"))
    assert ferramentas.comecar_trabalho("o jornal de história").ok
    assert feitos == ["t1"]


# ---------------- livros ----------------
def test_parse_livros_e_paginas():
    d = livros.parse_livros(LIVROS_CRU)
    assert list(d["materias"]) == ["História"]               # o "Pack" fica de fora
    p1, p2 = d["materias"]["História"]
    assert (p1["parte"], p2["parte"]) == (1, 2)
    reg = [c for c in p2["capitulos"] if c["capitulo"] == 12][0]
    assert (reg["de"], reg["ate"], reg["unidade"]) == (86, 99, 4)
    assert reg["nome"] == "Unidade 4 - Capítulo 12 - O período regencial"
    caps = livros.capitulos_nas_paginas(d, "história", 86, 99)
    assert [c["capitulo"] for _, c in caps] == [12]
    assert livros.paginas_no_texto("estudar págs. 40–58") == (40, 58)
    assert livros.paginas_no_texto("página 12") == (12, 12)
    assert livros.achar_materia(d, "Historia") == "História"


def test_palpite_por_paginas_e_por_assunto():
    d = livros.parse_livros(LIVROS_CRU)
    item = {"materia": "História", "titulo": "Prova", "detalhe": "Prova, págs 86 a 99"}
    p = livros.palpite(item, d)
    assert "Capítulo 12 - O período regencial" in p["texto"] and "páginas 86–99" in p["fonte"]
    item2 = {"materia": "História", "titulo": "Prova parcial", "detalhe": ""}
    aulas = [{"materia": "História", "previsto": "Revolução Francesa e o terror", "realizado": ""}]
    p2 = livros.palpite(item2, d, aulas)
    assert p2["capitulos"][0]["capitulo"] == 2 and "últimas aulas" in p2["fonte"]


def test_conteudo_do_livro_ferramenta(com_cache):
    r = ferramentas.conteudo_do_livro("história", "parte 2, 70 a 90")
    assert r.ok and "Capítulo 11 - O Primeiro Reinado" in r.mensagem and "Capítulo 12" in r.mensagem
    s = ferramentas.conteudo_do_livro("história")
    assert s.mensagem.startswith("Livro de História: Parte 1: Capítulo 1 - O Iluminismo (págs. 16–33)")
    assert not ferramentas.conteudo_do_livro("química").ok


def test_provavel_conteudo_ferramenta(com_cache, monkeypatch):
    def sem_portal(*a, **k):
        raise portal.ErroPortal("sem rede no teste")
    monkeypatch.setattr(portal, "consultar", sem_portal)
    r = ferramentas.provavel_conteudo("prova de história")
    assert r.ok and "O período regencial" in r.mensagem and "PALPITE" in r.mensagem


def test_livros_vao_para_memoria(pasta):
    from memoria import memoria
    d = livros.parse_livros(LIVROS_CRU) | {"serie": "8º Ano"}
    assert livros.guardar_na_memoria(d) > 0
    texto = memoria.ler("escola/livros/História.md")
    assert texto.startswith("# Livro de História")
    assert "Parte 2 · Unidade 4 - Capítulo 12 - O período regencial · págs. 86–99" in texto
    assert "escola/livros/história.md" in memoria.indice()
    assert livros.guardar_na_memoria(d) == 0             # sem duplicar


def test_sem_portal_configurado(pasta, monkeypatch):
    monkeypatch.delenv("ESCOLA_PORTAL", raising=False)
    nav = NavFalso({"turma": {}})
    with pytest.raises(portal.SemPortal) as e:
        portal.consultar({"notas": True}, nav=nav)
    assert str(e.value) == portal.SEM_PORTAL and nav.acoes == []   # nem abre o navegador
    r = ferramentas.como_estao_minhas_notas()
    assert not r.ok and "não está configurado" in r.mensagem


def test_livros_guardados(pasta):
    assert livros.livros() is None
    d = livros.guardar_livros(LIVROS_CRU, "8º Ano", AGORA)
    assert livros.livros()["materias"].keys() == d["materias"].keys() == {"História"}


# ---------------- manhã ----------------
def test_manha_usa_a_escola(pasta, monkeypatch):
    from tempo import manha
    monkeypatch.setattr(proativo, "verificacao_diaria", lambda **k: {
        "ok": True, "erro": None, "novos": ["t1"],
        "itens": [proativo.item_para_manha({**ITEM}, AGORA.date(), True)]})
    itens = manha.ler_escola(olhar_portal=True, agora=AGORA)
    texto = manha.texto_para_haiku({"agenda": [], "whatsapp": {}, "escola": itens})
    assert "NOVO trabalho: Jornal de época de História para sexta, 06/11 (em 4 dias)" in texto
    monkeypatch.setattr(proativo, "verificacao_diaria", lambda **k: {
        "ok": False, "erro": portal.SEM_LOGIN, "novos": [], "itens": []})
    texto = manha.texto_para_haiku({"agenda": [], "whatsapp": {}, "escola": manha.ler_escola(agora=AGORA)})
    assert portal.SEM_LOGIN in texto


def test_chaves_sao_o_comeco_do_fato():
    d = dados_tudo()
    fatos = (memoria_escola.fatos_professores(d["notas"]) + memoria_escola.fatos_periodos(d)
             + memoria_escola.fatos_notas(d["notas"]) + memoria_escola.fatos_trabalhos(d["agenda"]))
    for chave, fato in fatos:
        assert fato.startswith(chave) and len(chave) > 12, chave


def test_eletiva_muda_sem_duplicar(pasta):
    from memoria import memoria
    memoria_escola.atualizar(dados_tudo())
    d = dados_tudo()
    d["enturmacoes"].append({"disciplina": "Xadrez", "turno": "Manhã", "regular": False, "ativa": True})
    assert memoria_escola.atualizar(d) == 1
    texto = memoria.ler("escola/materias-e-periodos.md")
    assert texto.count("Atividades eletivas") == 1 and "Xadrez (manhã)" in texto
