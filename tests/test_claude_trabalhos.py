"""Testes do Claude Code fazendo as coisas do usuário (claude_trabalhos.py), com dados falsos.

Nada aqui abre sessão de verdade, lê ~/.config/Claude ou mexe na tela: o Popen, a pasta das
sessões, o registro e a tela.py são trocados por falsos.

    PYTHONPATH=. python -m pytest tests/test_claude_trabalhos.py -q
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from executor.ferramentas import claude_sessoes as cs  # noqa: E402
from executor.ferramentas import claude_trabalhos as ct  # noqa: E402
from executor.ferramentas import tela  # noqa: E402

AGORA = 1796500000.0


def sessao_app(pasta: Path, n: int, titulo: str, quando: float, **extra):
    d = {"sessionId": f"local_{n}", "cliSessionId": f"cli-{n}", "title": titulo,
         "isArchived": False, "lastActivityAt": int(quando * 1000),
         "lastFocusedAt": int((quando - 3600) * 1000), "completedTurns": 3}
    d.update(extra)
    arq = pasta / "conta" / "org" / f"local_{n}.json"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(d, ensure_ascii=False))
    return arq


def log_falso(caminho: Path, texto: str, categoria="completed", erro=False):
    linhas = [
        {"type": "system", "subtype": "init", "session_id": "x"},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Write"}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": texto}]}},
        {"type": "system", "subtype": "post_turn_summary", "status_category": categoria,
         "status_detail": "made the thing", "needs_action": "logar no Canva" if categoria == "blocked" else ""},
        {"type": "result", "subtype": "error_during_execution" if erro else "success",
         "is_error": erro, "result": texto, "total_cost_usd": 0.4},
    ]
    caminho.write_text("\n".join(json.dumps(l, ensure_ascii=False) for l in linhas) + "\n", encoding="utf-8")


class ProcFalso:
    pid = 999999

    def __init__(self):
        self.esperou = False

    def wait(self):
        self.esperou = True
        return 0


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    sessoes = tmp_path / "sessoes"
    sessoes.mkdir()
    monkeypatch.setattr(cs, "PASTA", sessoes)
    monkeypatch.setattr(ct, "_arquivo_registro", lambda: tmp_path / "dados" / "claude_tarefas.json")
    monkeypatch.setattr(ct, "_pasta_trabalhos", lambda: tmp_path / "trabalhos")
    cli = tmp_path / "claude"
    cli.write_text("#!/bin/sh\n")
    monkeypatch.setattr(ct, "_cli", lambda: str(cli))
    monkeypatch.setattr(ct.time, "sleep", lambda s: None)
    monkeypatch.setattr(ct, "status_cli", lambda: {})
    falados = []
    monkeypatch.setattr(ct, "avisar", lambda texto, falar=True: falados.append(texto))
    lancados = []

    def lancar(cmd, pasta, log_path):
        lancados.append({"cmd": cmd, "pasta": pasta, "log": log_path})
        return ProcFalso()
    monkeypatch.setattr(ct, "_lancar", lancar)

    class SemThread:          # roda o "esperar" na hora, sem thread
        def __init__(self, target=None, args=(), **kw):
            self.target, self.args = target, args

        def start(self):
            pass
    monkeypatch.setattr(ct.threading, "Thread", SemThread)
    monkeypatch.setattr(ct, "ligar_vigia", lambda *a, **k: True)
    monkeypatch.setattr(ct, "_ajuste", lambda nome, padrao: {"CLAUDE_REMOTE": True,
                                                             "CLAUDE_PERMISSAO": "auto",
                                                             "CLAUDE_ABRIR_NO_APP": False}.get(nome, padrao))
    ct._processos.clear()
    return {"tmp": tmp_path, "sessoes": sessoes, "falados": falados, "lancados": lancados}


# ------------------------------------------------------------------ montar o pedido
def test_escolar_detectado():
    assert ct.eh_escolar("faz um trabalho de história sobre a Revolução Francesa")
    assert ct.eh_escolar("redação para a professora de português")
    assert not ct.eh_escolar("arruma o bug do mapinha no projeto Atlas")


def test_comando_seguro_e_sem_bypass(monkeypatch):
    monkeypatch.setattr(ct, "_cli", lambda: "/x/claude")
    monkeypatch.setattr(ct, "_ajuste", lambda n, p: "bypassPermissions" if n == "CLAUDE_PERMISSAO" else p)
    cmd = ct.montar_comando("-faz isso", "id-1", "Título", "sistema extra")
    assert cmd[:3] == ["nice", "-n", "19"] and "/x/claude" in cmd and "-p" in cmd
    i = cmd.index("--permission-mode")
    assert cmd[i + 1] == "acceptEdits"                       # bypass nunca passa
    assert "bypassPermissions" not in cmd and "--dangerously-skip-permissions" not in cmd
    assert cmd[cmd.index("--permission-prompts") + 1] == "none"
    assert cmd[cmd.index("--session-id") + 1] == "id-1"
    assert cmd[-2:] == ["--", "-faz isso"]                   # prompt com hífen não vira opção
    assert cmd[cmd.index("--append-system-prompt") + 1] == "sistema extra"
    retomar = ct.montar_comando("mais", "id-1", "T", retomar=True)
    assert "--resume" in retomar and "--session-id" not in retomar


def test_instrucoes_escolar_levam_a_skill(tmp_path):
    texto = ct.instrucoes(tmp_path, "trabalho de geografia em PDF e apresentação no Canva", True)
    assert str(tmp_path) in texto
    assert "Em suma" in texto and "série dele" in texto          # a skill de escrita humana foi junto
    assert "skill de pdf" in texto and "pptx" in texto and "Canva" in texto
    assert "Resumo:" in texto
    simples = ct.instrucoes(tmp_path, "arruma o README", False)
    assert "Em suma" not in simples


def test_skill_escrita_existe_e_tem_o_principal():
    t = ct.SKILL_ESCRITA.read_text(encoding="utf-8")
    for trecho in ("série dele", "Em suma", "travessão", "Referências", "Nunca invente fonte"):
        assert trecho in t


def test_resumo_frase():
    texto = "Pronto!\n\nResumo: Fiz o **trabalho** em PDF com 4 páginas.\n\nDetalhes..."
    assert ct.resumo_frase(texto) == "Fiz o trabalho em PDF com 4 páginas."
    assert ct.resumo_frase("Criei o `ola.txt` nesta pasta. Mais nada.") == "Criei o ola.txt nesta pasta."
    assert ct.resumo_frase("Salvei em /home/bia/Documentos/x/y.pdf agora.") == "Salvei em agora."
    assert len(ct.resumo_frase("palavra " * 100)) <= 224


def test_pasta_padrao_e_pasta_dada(ambiente, monkeypatch):
    monkeypatch.setattr(ct.Path, "home", classmethod(lambda c: ambiente["tmp"]))
    p = ct.resolver_pasta(None, "Trabalho de História!")
    assert p.parent == ambiente["tmp"] / "trabalhos" and p.name.endswith("trabalho-de-historia")
    p2 = ct.resolver_pasta("", "Trabalho de História!")
    assert p2 != p and p2.name.endswith("-2")
    (ambiente["tmp"] / "Documentos" / "Jogos Steam").mkdir(parents=True)
    assert ct.resolver_pasta("jogos steam", "x").name == "Jogos Steam"
    with pytest.raises(ValueError):
        ct.resolver_pasta("não existe", "x")
    with pytest.raises(ValueError):
        ct.resolver_pasta(str(ambiente["tmp"]), "x")         # a home inteira, não
    with pytest.raises(ValueError):
        ct.resolver_pasta("/etc", "x")


# ------------------------------------------------------------------ pedir e terminar
def test_pedir_abre_registra_e_avisa_no_fim(ambiente):
    r = ct.pedir("trabalho de história sobre a Revolução Francesa, 2 páginas em PDF",
                 titulo="trabalho de história")
    assert r["ok"] and "te aviso" in r["mensagem"]
    lan = ambiente["lancados"][0]
    assert lan["pasta"].is_dir() and "trabalhos" in str(lan["pasta"])
    sistema = lan["cmd"][lan["cmd"].index("--append-system-prompt") + 1]
    assert "Em suma" in sistema                               # escolar detectado sozinho
    t = ct.ler_registro()[0]
    assert t["estado"] == "rodando" and t["escolar"] and t["titulo"] == "trabalho de história"
    log_falso(Path(t["log"]), "Resumo: Fiz o trabalho em PDF com duas páginas e fontes.")
    ct.terminou(t["id"])
    t = ct.ler_registro()[0]
    assert t["estado"] == "terminou" and t["avisado"]
    assert ambiente["falados"] == ["A tarefa trabalho de história terminou. Fiz o trabalho em PDF "
                                   "com duas páginas e fontes."]
    ct.terminou(t["id"])                                      # não avisa duas vezes
    assert len(ambiente["falados"]) == 1


def test_tarefa_travada_e_com_erro(ambiente):
    ct.pedir("faz um post no Canva", titulo="post")
    t = ct.ler_registro()[0]
    log_falso(Path(t["log"]), "Resumo: Não consegui entrar no Canva.", categoria="blocked")
    ct.terminou(t["id"])
    assert ct.ler_registro()[0]["estado"] == "travou"
    assert "logar no Canva" in ambiente["falados"][-1]
    ct.pedir("outra", titulo="outra")
    t2 = ct.ler_registro()[-1]
    log_falso(Path(t2["log"]), "deu ruim", erro=True)
    ct.terminou(t2["id"])
    assert ct.ler_registro()[-1]["estado"] == "erro" and "deu erro" in ambiente["falados"][-1]


def test_atlas_reiniciou_tarefa_com_pid_morto_e_fechada(ambiente, monkeypatch):
    ct.pedir("faz uma coisa", titulo="coisa")
    ct._processos.clear()                                     # como se fosse outro processo
    monkeypatch.setattr(ct, "_vivo", lambda pid: False)
    t = ct.ler_registro()[0]
    log_falso(Path(t["log"]), "Resumo: Feito.")
    fechadas = ct.conferir_tarefas()
    assert len(fechadas) == 1 and ct.ler_registro()[0]["estado"] == "terminou"


def test_limite_de_tarefas_e_tarefa_vazia(ambiente, monkeypatch):
    monkeypatch.setattr(ct, "_vivo", lambda pid: True)
    for i in range(ct.MAX_RODANDO):
        assert ct.pedir(f"tarefa {i}")["ok"]
    assert not ct.pedir("mais uma")["ok"]
    assert not ct.pedir("  ")["ok"]


def test_ferramenta_pedir_ao_claude(ambiente):
    r = ct.pedir_ao_claude("crie ola.txt", pasta="", titulo="olá")
    assert r.ok and r.dados["titulo"] == "olá" and r.dados["escolar"] is False


# ------------------------------------------------------------------ ver
def test_ver_sessao_do_app(ambiente):
    sessao_app(ambiente["sessoes"], 1, "Jogos para Steam com Blender", time.time() - 600,
               postTurnSummary={"status_category": "blocked", "status_detail": "x",
                                "needs_action": "instalar o Blender 4"},
               turnWrapUp={"description": "O modelo do herói ficou pronto, falta a textura."})
    sessao_app(ambiente["sessoes"], 2, "Atlas: assistente de voz para PC", time.time() - 60,
               postTurnSummary={"status_category": "completed", "status_detail": "ok"})
    r = ct.ver_sessao("jogos")
    assert r.ok
    assert r.mensagem.startswith("A sessão Jogos para Steam com Blender parou e precisa de você, há 10 minutos.")
    assert "O modelo do herói ficou pronto" in r.mensagem
    r = ct.ver_sessao("atlas")
    assert "terminou" in r.mensagem
    assert not ct.ver_sessao("receita de bolo").ok


def test_ver_sessao_ocupada_e_esperando(ambiente, monkeypatch):
    sessao_app(ambiente["sessoes"], 1, "Jogos para Steam", time.time() - 30)
    sessao_app(ambiente["sessoes"], 2, "Mapa do Reino", time.time() - 30,
               interruptedAwaitingPerson={"motivo": "permissão"})
    monkeypatch.setattr(ct, "status_cli", lambda: {"cli-1": "busy"})
    assert ct.ver_sessao("jogos").mensagem == "A sessão Jogos para Steam está trabalhando agora."
    assert "está te esperando" in ct.ver_sessao("mapa do reino").mensagem
    panorama = ct.ver_sessao("").mensagem
    assert "Esperando você: Mapa do Reino" in panorama and "Trabalhando agora: Jogos" in panorama


def test_ver_tarefa_do_atlas_ganha(ambiente):
    sessao_app(ambiente["sessoes"], 1, "Outra coisa", time.time())
    ct.pedir("trabalho de ciências sobre vulcões", titulo="trabalho de ciências")
    r = ct.ver_sessao("trabalho de ciências")
    assert "ainda está trabalhando" in r.mensagem


# ------------------------------------------------------------------ falar com sessão
def test_falar_com_tarefa_do_atlas_continua_pelo_cli(ambiente, monkeypatch):
    ct.pedir("trabalho de artes sobre Tarsila", titulo="trabalho de artes")
    t = ct.ler_registro()[0]
    r = ct.falar("trabalho de artes", "agora faz uma versão menor")
    assert not r["ok"] and "ainda está trabalhando" in r["mensagem"]
    log_falso(Path(t["log"]), "Resumo: pronto.")
    ct.terminou(t["id"])
    ct._processos.clear()
    monkeypatch.setattr(ct, "_vivo", lambda pid: False)
    r = ct.falar("trabalho de artes", "agora faz uma versão menor")
    assert r["ok"]
    cmd = ambiente["lancados"][-1]["cmd"]
    assert cmd[cmd.index("--resume") + 1] == t["id"] and cmd[-1] == "agora faz uma versão menor"
    assert ct.ler_registro()[0]["estado"] == "rodando"


def item(n, p="push button", x=500, y=100, a=True, e=False, c=None, f=False, k=False):
    return {"n": n, "p": p, "x": x, "y": y, "w": 40, "h": 20, "a": a, "e": e,
            "c": c or [1, len(n)], "f": f, "k": k}


def test_achar_campo_e_enviar():
    itens = [item("Buscar sessões", p="entry", x=20, y=50, a=False, e=True),
             item("Pesquisar no chat", p="entry", x=600, y=40, a=False, e=True),
             item("Responder...", p="entry", x=600, y=900, a=False, e=True),
             item("Enviar", x=1200, y=905), item("Enviar feedback", x=600, y=10),
             item("Enviar", x=100, y=5)]
    assert ct.achar_campo(itens)["n"] == "Responder..."
    sem_nome_bom = [item("Pesquisar", p="entry", x=600, y=40, a=False, e=True),
                    item("Campo", p="entry", x=600, y=880, a=False, e=True)]
    assert ct.achar_campo(sem_nome_bom)["n"] == "Campo"
    b = ct.achar_enviar(itens)
    assert b["n"] == "Enviar" and b["x"] == 1200
    assert ct.achar_enviar([item("Send message", x=900)])["n"] == "Send message"
    assert ct.achar_enviar([item("Enviar", x=100)]) is None              # barra lateral não
    assert ct.achar_campo([item("Buscar", p="entry", x=20, e=True)]) is None


def test_falar_com_sessao_do_app_pela_tela(ambiente, monkeypatch):
    sessao_app(ambiente["sessoes"], 1, "Jogos para Steam com Blender", time.time() - 600)
    passos = []
    telas = [
        [item("Jogos para Steam com Blender Remote Control · Conectado", p="link", x=20, y=200)],
        [item("Responder...", p="entry", x=600, y=900, a=False, e=True)],
        [item("Responder...", p="entry", x=600, y=900, a=False, e=True), item("Enviar", x=1200, y=905)],
    ]

    def ler(app=None, limite=120):
        return {"janela": {"app": "claude-desktop"}, "itens": telas.pop(0) if telas else [], "pos": None}

    def clicar(nome, app=None, permitir_arriscado=False, leitura=None):
        passos.append(("clicar", nome, permitir_arriscado))
        if nome == "Enviar":       # o app grava a atividade nova no JSON
            sessao_app(ambiente["sessoes"], 1, "Jogos para Steam com Blender", time.time() + 5)
        return {"ok": True, "mensagem": f"Cliquei em {nome}."}

    def ajudante(pedido, tempo=8.0):
        passos.append(("digitar", pedido["n"], pedido["texto"]))
        return {"ok": True, "conferido": True}
    monkeypatch.setattr(tela, "ler", ler)
    monkeypatch.setattr(tela, "clicar", clicar)
    monkeypatch.setattr(tela, "ajudante", ajudante)
    monkeypatch.setattr(tela, "_voar_ate", lambda it, l, clicar=True: passos.append(("voar", it["n"])))
    r = ct.falar_com_sessao("jogos", "pode seguir com a textura")
    assert r.ok and r.verificado and "Mandei" in r.mensagem
    assert passos == [("clicar", "Jogos para Steam com Blender Remote Control · Conectado", False),
                      ("voar", "Responder..."),
                      ("digitar", "Responder...", "pode seguir com a textura"),
                      ("clicar", "Enviar", True)]


def test_falar_sem_campo_ou_sem_tela(ambiente, monkeypatch):
    sessao_app(ambiente["sessoes"], 1, "Jogos para Steam", time.time())
    monkeypatch.setattr(tela, "ler", lambda app=None, limite=120: (_ for _ in ()).throw(
        tela.ErroTela("O app do Claude não mostra os botões")))
    r = ct.falar("jogos", "oi")
    assert not r["ok"] and "não mostra" in r["mensagem"]
    assert not ct.falar("jogos", "  ")["ok"]


def test_falar_com_sessao_pede_confirmacao():
    f = next(f for f in ct.FERRAMENTAS if f.nome == "falar_com_sessao")
    assert f.nivel.value == "confirma"


# ------------------------------------------------------------------ vigia
def test_vigia_avisa_turno_novo_com_cooldown(ambiente):
    p = ambiente["sessoes"]
    sessao_app(p, 1, "Jogos para Steam com Blender", AGORA - 100, completedTurns=3,
               postTurnSummaryFor="u1", postTurnSummary={"status_category": "completed"})
    sessao_app(p, 2, "Atlas: assistente de voz", AGORA - 100, completedTurns=8)
    v = ct.Vigia()
    assert v.passo(AGORA) == []                      # primeira olhada só decora
    assert v.passo(AGORA + 20) == []                 # nada mudou
    sessao_app(p, 1, "Jogos para Steam com Blender", AGORA + 30, completedTurns=4,
               postTurnSummaryFor="u2", postTurnSummary={"status_category": "completed"})
    assert v.passo(AGORA + 40) == ["A sessão Jogos para Steam com Blender terminou."]
    sessao_app(p, 1, "Jogos para Steam com Blender", AGORA + 50, completedTurns=5,
               postTurnSummaryFor="u3", postTurnSummary={"status_category": "completed"})
    assert v.passo(AGORA + 200) == []                # cooldown da sessão


def test_vigia_esperando_bloqueado_e_foco(ambiente):
    p = ambiente["sessoes"]
    sessao_app(p, 1, "Mapa do Reino", AGORA, completedTurns=1)
    sessao_app(p, 2, "Shorts Canal de Receitas", AGORA, completedTurns=1, postTurnSummaryFor="a")
    sessao_app(p, 3, "Atlas", AGORA, completedTurns=1, postTurnSummaryFor="a")
    v = ct.Vigia()
    v.passo(AGORA)
    sessao_app(p, 1, "Mapa do Reino", AGORA + 5, completedTurns=1, interruptedAwaitingPerson=True)
    sessao_app(p, 2, "Shorts Canal de Receitas", AGORA + 5, completedTurns=2, postTurnSummaryFor="b",
               postTurnSummary={"status_category": "blocked"})
    # o usuário está olhando para a sessão do Atlas agora: não avisa
    sessao_app(p, 3, "Atlas", AGORA + 5, completedTurns=2, postTurnSummaryFor="b",
               lastFocusedAt=int((AGORA + 4) * 1000))
    frases = v.passo(AGORA + 20)
    assert frases == ["A sessão Mapa do Reino está te esperando. "
                      "A sessão Shorts Canal de Receitas parou e precisa de você."]


def test_vigia_turno_sem_resumo_espera_um_pouco(ambiente):
    p = ambiente["sessoes"]
    sessao_app(p, 1, "Roblox", AGORA, completedTurns=1)
    v = ct.Vigia()
    v.passo(AGORA)
    sessao_app(p, 1, "Roblox", AGORA + 5, completedTurns=2)
    assert v.passo(AGORA + 10) == []                 # espera o postTurnSummary
    assert v.passo(AGORA + 10 + ct.ESPERA_RESUMO) == ["A sessão Roblox terminou."]


def test_vigia_muitas_sessoes_numa_frase(ambiente):
    p = ambiente["sessoes"]
    for i in range(3):
        sessao_app(p, i, f"Sessão {i}", AGORA, completedTurns=1, postTurnSummaryFor="a")
    v = ct.Vigia()
    v.passo(AGORA)
    for i in range(3):
        sessao_app(p, i, f"Sessão {i}", AGORA + 1, completedTurns=2, postTurnSummaryFor="b")
    assert v.passo(AGORA + 20) == ["3 sessões do Claude terminaram ou estão te esperando."]


def test_silencio_de_madrugada(monkeypatch):
    monkeypatch.setattr(ct, "_ajuste", lambda n, p: p)
    assert ct.silencio(datetime(2026, 12, 6, 2, 0))
    assert ct.silencio(datetime(2026, 12, 6, 23, 30))
    assert not ct.silencio(datetime(2026, 12, 6, 15, 0))
    assert not ct.silencio(datetime(2026, 12, 6, 7, 0))


def test_avisar_usa_o_nucleo_ou_notificacao(monkeypatch):
    falou, notificou = [], []
    monkeypatch.setattr(ct, "_notificar", notificou.append)
    monkeypatch.setattr(ct, "AVISAR", falou.append)
    monkeypatch.setattr(ct, "silencio", lambda agora=None: False)
    ct.avisar("A sessão X terminou.")
    monkeypatch.setattr(ct, "silencio", lambda agora=None: True)
    ct.avisar("A tarefa Y terminou.")
    assert falou == ["A sessão X terminou."] and notificou == ["A tarefa Y terminou."]


def test_ler_log_de_verdade_do_formato_stream_json(tmp_path):
    """Formato visto no teste real (claude -p --output-format stream-json --verbose)."""
    arq = tmp_path / "log.jsonl"
    linhas = [
        {"type": "system", "subtype": "init", "cwd": "/tmp/x", "permissionMode": "acceptEdits"},
        {"type": "assistant", "message": {"content": [{"type": "text",
                                                       "text": "Criei o `ola.txt` nesta pasta com o conteúdo \"oi\"."}]}},
        {"type": "system", "subtype": "post_turn_summary", "status_category": "completed",
         "status_detail": "created ola.txt with content 'oi'", "needs_action": ""},
        {"type": "result", "subtype": "success", "is_error": False, "result":
            "Criei o `ola.txt` nesta pasta com o conteúdo \"oi\".", "total_cost_usd": 0.43},
    ]
    arq.write_text("\n".join(json.dumps(l) for l in linhas) + "\nlixo\n")
    r = ct.ler_log(arq)
    assert r["fim"] and r["ok"] and r["categoria"] == "completed"
    assert ct.resumo_frase(r["texto"]) == "Criei o ola.txt nesta pasta com o conteúdo \"oi\"."
    assert ct.ler_log(tmp_path / "nao-existe")["fim"] is False


def test_ferramentas_registradas(tmp_path):
    from executor.registro import Registro
    r = Registro(pasta_dados=tmp_path, modulos=["executor.ferramentas.claude_trabalhos"])
    nomes = {t["name"] for t in r.para_api()}
    assert {"pedir_ao_claude", "ver_sessao", "falar_com_sessao"} <= nomes
