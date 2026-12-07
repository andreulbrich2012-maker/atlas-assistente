"""API sem crédito → Claude Code da assinatura (cerebro/claude_code.py) e a volta para a API.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_cerebro_reserva.py
Nada chama a API nem o claude de verdade: cliente falso e subprocesso falso (não gasta crédito).
"""
import io
import json
import os
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from cerebro import claude_code as cc
from config import ajustes


class ErroAPI(Exception):
    def __init__(self, status, mensagem):
        super().__init__(mensagem)
        self.status_code = status
        self.message = mensagem
        self.body = {"type": "error", "error": {"message": mensagem}}


SEM_CREDITO = ErroAPI(400, "Your credit balance is too low to access the Anthropic API. "
                           "Please go to Plans & Billing to upgrade or purchase credits.")


@pytest.fixture(autouse=True)
def limpo(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(cc, "ao_trocar", [])
    cc.reiniciar_estado()
    from amizade import amizade
    from memoria import memoria
    monkeypatch.setattr(amizade, "avisar", lambda *a, **k: None)
    monkeypatch.setattr(amizade, "contexto", lambda: "")
    monkeypatch.setattr(memoria, "contexto", lambda: "")
    yield
    cc.reiniciar_estado()


def test_quais_erros_sao_falta_de_credito():
    assert cc.e_sem_credito(SEM_CREDITO)
    assert cc.e_sem_credito(ErroAPI(429, "You have reached your specified API usage limits."))
    assert cc.e_sem_credito(ErroAPI(403, "billing: organization has no active plan"))
    assert not cc.e_sem_credito(ErroAPI(429, "Number of request tokens has exceeded your "
                                             "per-minute rate limit"))
    assert not cc.e_sem_credito(ErroAPI(500, "credit balance"))     # erro do servidor
    assert not cc.e_sem_credito(ConnectionError("sem rede"))
    assert not cc.e_sem_credito(None)


def test_ambiente_sem_a_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-teste")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "tok")
    monkeypatch.setenv("CLAUDECODE", "1")
    env = cc.ambiente()
    assert "ANTHROPIC_API_KEY" not in env and "ANTHROPIC_AUTH_TOKEN" not in env
    assert "CLAUDECODE" not in env and os.environ["ANTHROPIC_API_KEY"] == "sk-teste"
    # as tarefas grandes do Claude Code também vão pela assinatura
    from executor.ferramentas import claude_trabalhos
    assert "ANTHROPIC_API_KEY" not in claude_trabalhos._ambiente()


def test_comando():
    cmd = cc.montar_comando("sistema", "oi")
    assert cmd[1] == "-p" and cmd[cmd.index("--model") + 1] == "opus"
    assert cmd[cmd.index("--output-format") + 1] == "stream-json"
    assert cmd[cmd.index("--tools") + 1] == ""                 # sem ferramentas do Claude Code
    assert cmd[-2:] == ["--", "oi"]


def linhas_stream(texto, parcial=True, erro=False):
    saida = [{"type": "system", "subtype": "init"}]
    if parcial:
        for pedaco in (texto[:10], texto[10:]):
            saida.append({"type": "stream_event", "event": {
                "type": "content_block_delta", "delta": {"type": "text_delta", "text": pedaco}}})
    saida.append({"type": "assistant", "message": {"content": [{"type": "text", "text": texto}]}})
    saida.append({"type": "result", "subtype": "error_during_execution" if erro else "success",
                  "is_error": erro, "total_cost_usd": 0.01, "result": texto})
    return [(json.dumps(l) + "\n").encode() for l in saida]


def test_textos_do_stream():
    assert "".join(cc.textos_do_stream(linhas_stream("[feliz] Oi, Bia, tudo bem?"))) == \
        "[feliz] Oi, Bia, tudo bem?"
    assert "".join(cc.textos_do_stream(linhas_stream("Só a mensagem inteira.", parcial=False))) \
        == "Só a mensagem inteira."
    with pytest.raises(RuntimeError):
        list(cc.textos_do_stream(linhas_stream("x", erro=True)))


class PopenFalso:
    chamadas = []

    def __init__(self, texto):
        self.texto = texto

    def __call__(self, cmd, **k):
        PopenFalso.chamadas.append((cmd, k))
        proc = NS(stdout=io.BytesIO(b"".join(linhas_stream(self.texto))),
                  poll=lambda: 0, wait=lambda timeout=None: 0, kill=lambda: None)
        return proc


def test_responder_pelo_subprocesso(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-teste")
    PopenFalso.chamadas = []
    historico = [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "Opa."}]
    texto = "".join(cc.responder("sis", historico, "tudo bem?", popen=PopenFalso("Tudo ótimo.")))
    assert texto == "Tudo ótimo."
    cmd, k = PopenFalso.chamadas[0]
    assert "ANTHROPIC_API_KEY" not in k["env"]
    assert "Usuário: oi" in cmd[-1] and "Você: Opa." in cmd[-1] and "tudo bem?" in cmd[-1]


# ------------------------------------------------------------------ o Haiku troca sozinho
class Fluxo:
    def __init__(self, texto):
        self.text_stream = [texto]
        self.texto = texto

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return NS(content=[NS(type="text", text=self.texto)], stop_reason="end_turn", usage=None)


class Cliente:
    def __init__(self):
        self.sem_credito = True
        self.pedidos = 0

    def _stream(self, **k):
        self.pedidos += 1
        if self.sem_credito:
            raise SEM_CREDITO
        return Fluxo("[feliz] Voltei pela API, tudo certo.")

    @property
    def messages(self):
        return NS(stream=self._stream)


def test_cai_para_o_claude_code_e_volta(monkeypatch):
    from cerebro.ferramentas_haiku import HaikuComFerramentas
    monkeypatch.setattr(cc.subprocess, "Popen", PopenFalso("[pensando] Pela assinatura agora, Bia."))
    trocas = []
    cc.ao_trocar.append(lambda caminho, motivo: trocas.append(caminho))
    cliente = Cliente()
    reg = NS(tem_pendente=lambda: False, para_api=lambda: [], pendente=None)
    h = HaikuComFerramentas(registro=reg, cliente=cliente, modelo="claude-haiku-5-5",
                            personalidade="Você é o Atlas.")
    frases = list(h.responder("oi"))
    assert frases == ["Pela assinatura agora, Bia."]
    assert h.humor_da_frase.get(frases[0]) == "pensando"
    assert cc.caminho() == cc.CLAUDE_CODE and trocas == [cc.CLAUDE_CODE]
    assert cc.ler_arquivo()["caminho"] == cc.CLAUDE_CODE          # a janela de Ajustes vê
    assert h.mensagens[-1] == {"role": "assistant", "content": "[pensando] Pela assinatura agora, Bia."}
    # dentro dos 5 min nem tenta a API (não gasta tempo esperando o erro)
    list(h.responder("e aí?"))
    assert cliente.pedidos == 1 and trocas == [cc.CLAUDE_CODE]
    # passou o tempo e a API voltou: troca de volta, avisando uma vez
    monkeypatch.setattr(cc, "VOLTAR_A_CADA", 0)
    cliente.sem_credito = False
    frases = list(h.responder("e agora?"))
    assert frases == ["Voltei pela API, tudo certo."]
    assert cc.caminho() == cc.API and trocas == [cc.CLAUDE_CODE, cc.API]


def test_outro_erro_nao_troca():
    from cerebro.ferramentas_haiku import HaikuComFerramentas

    class Quebrado:
        @property
        def messages(self):
            def stream(**k):
                raise ErroAPI(500, "Overloaded")
            return NS(stream=stream)
    reg = NS(tem_pendente=lambda: False, para_api=lambda: [], pendente=None)
    h = HaikuComFerramentas(registro=reg, cliente=Quebrado(), modelo="m", personalidade="x")
    with pytest.raises(ErroAPI):
        list(h.responder("oi"))
    assert cc.caminho() == cc.API


def test_nucleo_avisa_uma_vez(monkeypatch):
    from nucleo import principal
    a = principal.Atlas.__new__(principal.Atlas)
    a.ilha = None
    falas = []
    a._aviso_em_thread = falas.append
    a._trocou_cerebro(cc.CLAUDE_CODE, "sem crédito")
    a._trocou_cerebro(cc.API, "")
    assert falas == ["Os créditos da API acabaram, tô usando o Claude Code.",
                     "A API voltou, saí do Claude Code."]


def test_ajustes_mostra_o_caminho(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from gastos import contador
    from hud.ajustes import janela as jan
    monkeypatch.setattr(contador, "contar_claude_code", lambda tarefas=None: 0.0)
    estado = {"ligado": False, "ativo": "inactive", "texto": "Desligado", "dentro": None,
              "com_o_pc": False, "memoria": "—", "cpu": "—"}
    j = jan.JanelaAjustes(ler_estado=lambda: estado, rodar=lambda cmd: None)
    try:
        assert j.cerebro.text() == "Cérebro: API (Haiku)"
        cc.trocar(cc.CLAUDE_CODE, "sem crédito")
        j.atualizar()
        assert j.cerebro.text().startswith("Cérebro: Claude Code (assinatura) desde ")
    finally:
        j.close()
        j.deleteLater()
