"""Plugin Tarefas: lista no PC e Todoist de mentira (sem rede)."""
from datetime import date

import pytest

from tests._plugin_d import ligar, manifesto

HOJE = date(2026, 12, 6)          # domingo


@pytest.fixture
def amb(tmp_path, monkeypatch):
    todo = {"tasks": [], "projects": [{"id": "p0", "name": "Inbox"},
                                      {"id": "p1", "name": "Escola"}], "chamadas": [],
            "offline": False}

    def pedir(metodo, caminho, token, corpo=None):
        todo["chamadas"].append((metodo, caminho, corpo))
        if todo["offline"]:
            raise amb_m.SemInternet("x")
        if token != "tok":
            raise amb_m.SemLogin("x")
        if caminho == "/projects" and metodo == "GET":
            return {"results": todo["projects"], "next_cursor": None}
        if caminho == "/projects":
            todo["projects"].append({"id": "p9", "name": corpo["name"]})
            return {"id": "p9"}
        if caminho == "/tasks" and metodo == "GET":
            return {"results": todo["tasks"]}
        if caminho == "/tasks":
            t = {"id": f"t{len(todo['tasks'])}", "content": corpo["content"],
                 "project_id": corpo.get("project_id", "p0"),
                 "due": {"date": corpo["due_date"]} if corpo.get("due_date") else None}
            todo["tasks"].append(t)
            return t
        if caminho.endswith("/close"):
            tid = caminho.split("/")[2]
            todo["tasks"] = [t for t in todo["tasks"] if t["id"] != tid]
            return None
        if metodo == "DELETE":
            todo["tasks"] = [t for t in todo["tasks"] if t["id"] != caminho.split("/")[2]]
            return None
        raise AssertionError(caminho)

    amb_m = None

    def antes(m):
        nonlocal amb_m
        amb_m = m
        monkeypatch.setattr(m, "hoje", lambda: HOJE)
        monkeypatch.setattr(m, "pedir", pedir)
        monkeypatch.setattr(m.plugin, "token", lambda s: todo.get("token"))
        m._ultima_lista.clear()

    a = ligar("tarefas", tmp_path, monkeypatch, antes=antes)
    a.todo = todo
    yield a
    a.desligar()


def test_manifesto_e_niveis(amb):
    manifesto("tarefas")
    niveis = {n: f.nivel.value for n, f in amb.ferramentas.items()}
    assert niveis == {"adicionar_tarefa": "avisa", "ver_tarefas": "livre",
                      "concluir_tarefa": "avisa", "apagar_tarefa": "confirma"}


def test_lista_local_completa(amb):
    r = amb.rodar("adicionar_tarefa", texto="Estudar história.", prazo="2026-12-11",
                  lista="Escola")
    assert r.mensagem == "Anotei na lista escola: Estudar história, para sexta."
    amb.rodar("adicionar_tarefa", texto="arrumar o quarto")
    amb.rodar("adicionar_tarefa", texto="lição de matemática", prazo="2026-12-05")
    r = amb.rodar("ver_tarefas")
    assert r.mensagem.startswith("3 tarefas: 1) lição de matemática (era para ontem); "
                                 "2) Estudar história (para sexta, lista escola); "
                                 "3) arrumar o quarto.")
    hoje = amb.rodar("ver_tarefas", periodo="hoje")
    assert "matemática" in hoje.mensagem and "história" not in hoje.mensagem
    assert "história" in amb.rodar("ver_tarefas", lista="escola").mensagem
    amb.rodar("ver_tarefas")                          # "a 1" é da última lista falada
    r = amb.rodar("concluir_tarefa", qual="1")
    assert r.mensagem == "Feito: lição de matemática. Faltam 2."
    r = amb.rodar("apagar_tarefa", qual="quarto")
    assert r.ok and "arrumar" in r.mensagem
    assert amb.rodar("ver_tarefas").mensagem.startswith("1 tarefa: 1) Estudar história")
    assert not amb.rodar("concluir_tarefa", qual="xadrez").ok


def test_duvida_pergunta_qual(amb):
    amb.rodar("adicionar_tarefa", texto="prova de matemática")
    amb.rodar("adicionar_tarefa", texto="lista de matemática")
    r = amb.rodar("concluir_tarefa", qual="matemática")
    assert not r.ok and r.mensagem.startswith("Qual delas?")
    assert amb.rodar("concluir_tarefa", qual="prova de matemática").ok


def test_todoist(amb):
    amb.configurar(onde="todoist")
    r = amb.rodar("ver_tarefas")
    assert not r.ok and "token" in r.mensagem
    amb.todo["token"] = "tok"
    amb.rodar("adicionar_tarefa", texto="trabalho de ciências", prazo="2026-12-07", lista="escola")
    amb.rodar("adicionar_tarefa", texto="lavar a louça", lista="casa")
    assert ("POST", "/projects", {"name": "Casa"}) in amb.todo["chamadas"]
    r = amb.rodar("ver_tarefas")
    assert "1) trabalho de ciências (para amanhã, lista Escola)" in r.mensagem
    assert amb.rodar("concluir_tarefa", qual="ciências").ok
    assert ("POST", "/tasks/t0/close", None) in amb.todo["chamadas"]
    amb.todo["offline"] = True
    assert "internet" in amb.rodar("ver_tarefas").mensagem
