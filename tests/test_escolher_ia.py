"""Fase 2: escolher de onde vem o cérebro, o ouvido e a voz.

Rodar:  nice -n 19 .venv/bin/python -m pytest -q tests/test_escolher_ia.py
Nada aqui chama API de verdade: as respostas da OpenAI, do Gemini e do Groq vêm de um
httpx.MockTransport; o Codex é um processo falso; a Piper é uma voz falsa.
"""
import io
import json
import os
import subprocess
import wave

import httpx
import pytest

from config import primeiro_uso as pu


@pytest.fixture(autouse=True)
def pastas(tmp_path, monkeypatch):
    from config import ajustes
    dados, raiz = tmp_path / "dados", tmp_path / "raiz"
    dados.mkdir()
    raiz.mkdir()
    monkeypatch.setattr(ajustes, "DADOS", dados)
    monkeypatch.setattr(ajustes, "RAIZ", raiz)
    for nome in pu.NOMES_CHAVES:
        monkeypatch.delenv(nome, raising=False)
    yield tmp_path


# ------------------------------------------------------------------ uma API falsa
def sse(*eventos) -> bytes:
    return b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in eventos) + b"data: [DONE]\n\n"


def texto(t, fim=None):
    return {"choices": [{"index": 0, "delta": {"content": t}, "finish_reason": fim}]}


def chamada(i, id_, nome=None, args=""):
    f = {"arguments": args}
    if nome:
        f["name"] = nome
    tc = {"index": i, "function": f}
    if id_:
        tc["id"] = id_
        tc["type"] = "function"
    return {"choices": [{"index": 0, "delta": {"tool_calls": [tc]}, "finish_reason": None}]}


def fim(motivo):
    return {"choices": [{"index": 0, "delta": {}, "finish_reason": motivo}]}


class ApiFalsa:
    """Responde, em ordem, as respostas dadas; guarda os pedidos."""

    def __init__(self, *respostas, status=200):
        self.respostas = list(respostas)
        self.pedidos = []
        self.status = status

    def __call__(self, req: httpx.Request):
        corpo = json.loads(req.content) if req.content and req.method == "POST" and \
            req.headers.get("content-type", "").startswith("application/json") else None
        self.pedidos.append((req, corpo))
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": "nope"}})
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, content=self.respostas.pop(0),
                              headers={"content-type": "text/event-stream"})

    @property
    def transporte(self):
        return httpx.MockTransport(self)


def _registro(tmp_path):
    from executor.contrato import Ferramenta, Nivel, Resultado
    from executor.registro import Registro
    r = Registro(pasta_dados=tmp_path / "reg", modulos=[])
    r.adicionar(Ferramenta("somar", "Soma dois números.",
                           {"type": "object", "properties": {"a": {"type": "number"},
                                                             "b": {"type": "number"}},
                            "required": ["a", "b"], "additionalProperties": False},
                           Nivel.LIVRE, lambda a, b: Resultado(True, f"Deu {a + b}.")))
    r.adicionar(Ferramenta("desligar_pc", "Desliga o PC.", {"type": "object", "properties": {}},
                           Nivel.CONFIRMA, lambda: Resultado(True, "Desligando.")))
    return r


# ------------------------------------------------------------------ conversões
def test_ferramentas_e_historico_viram_formato_openai():
    from cerebro.provedores.compat_openai import ferramentas_openai, mensagens_openai
    tools = ferramentas_openai([{"name": "somar", "description": "Soma.",
                                 "input_schema": {"type": "object", "additionalProperties": False,
                                                  "properties": {"a": {"type": "number"}}}}])
    assert tools == [{"type": "function", "function": {
        "name": "somar", "description": "Soma.",
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": {"a": {"type": "number"}}}}}]
    # o Gemini não aceita additionalProperties: sai
    from cerebro.provedores.compat_openai import _SCHEMA_GEMINI
    g = ferramentas_openai([{"name": "x", "input_schema": {"type": "object",
                                                          "additionalProperties": False,
                                                          "properties": {"a": {"type": "string",
                                                                               "default": "b"}}}}],
                           _SCHEMA_GEMINI)
    assert g[0]["function"]["parameters"] == {"type": "object",
                                              "properties": {"a": {"type": "string"}}}

    sistema = [{"type": "text", "text": "fixo", "cache_control": {"type": "ephemeral"}},
               {"type": "text", "text": "agora"}]
    hist = [
        {"role": "user", "content": "quanto é 2+3?"},
        {"role": "assistant", "content": [
            {"type": "text", "text": "[pensando]"},
            {"type": "tool_use", "id": "c1", "name": "somar", "input": {"a": 2, "b": 3}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1",
                                      "content": "Deu 5.", "is_error": False}]},
        {"role": "assistant", "content": "Cinco."},
    ]
    m = mensagens_openai(sistema, hist)
    assert m[0] == {"role": "system", "content": "fixo\n\nagora"}
    assert m[1] == {"role": "user", "content": "quanto é 2+3?"}
    assert m[2]["role"] == "assistant" and m[2]["content"] == "[pensando]"
    assert m[2]["tool_calls"][0]["id"] == "c1"
    assert json.loads(m[2]["tool_calls"][0]["function"]["arguments"]) == {"a": 2, "b": 3}
    assert m[3] == {"role": "tool", "tool_call_id": "c1", "content": "Deu 5."}
    assert m[4] == {"role": "assistant", "content": "Cinco."}


def test_juntador_monta_chamadas_aos_pedacos():
    from cerebro.provedores.compat_openai import Juntador
    j = Juntador()
    for e in (texto("[feliz] "), chamada(0, "call_a", "somar", '{"a": 2,'),
              chamada(0, None, None, ' "b": 3}'), chamada(1, "call_b", "desligar_pc", ""),
              fim("tool_calls")):
        j.colocar(e)
    p = j.passo()
    assert p.parada == "tool_use"
    assert p.conteudo[1] == {"type": "tool_use", "id": "call_a", "name": "somar",
                             "input": {"a": 2, "b": 3}}
    assert p.conteudo[2]["input"] == {}


# ------------------------------------------------------------------ o laço com cada IA
@pytest.mark.parametrize("ia", ["openai", "gemini", "groq"])
def test_conversa_com_ferramenta_pela_api_compativel(ia, tmp_path, monkeypatch):
    from cerebro import provedores
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    monkeypatch.setenv(provedores.CEREBROS[ia].chave, "chave-falsa-123")
    api = ApiFalsa(
        sse(texto("[pensando]"), chamada(0, "call_1", "somar", '{"a": 2, "b": 3}'),
            fim("tool_calls"), {"choices": [], "usage": {"prompt_tokens": 2000,
                                                          "prompt_tokens_details": {"cached_tokens": 1800},
                                                          "completion_tokens": 9}}),
        sse(texto("[feliz] Deu cinco, "), texto("fácil demais."), fim("stop")))
    p = provedores.criar(ia, transporte=api.transporte)
    mensagens = [{"role": "user", "content": "quanto é 2 mais 3?"}]
    frases = list(conversar_com_ferramentas(p, p.modelo, "Você é o Atlas.", mensagens,
                                            _registro(tmp_path)))
    import re
    assert re.sub(r"\[\w+\]", "", "".join(frases)).strip() == "Deu cinco, fácil demais."
    (req1, c1), (req2, c2) = api.pedidos
    assert req1.url.path.endswith("/chat/completions")
    assert req1.headers["authorization"] == "Bearer chave-falsa-123"
    assert str(req1.url).startswith(provedores.CEREBROS[ia].url_base)
    assert c1["model"] == provedores.modelo(ia) and c1["stream"] is True
    nomes = [t["function"]["name"] for t in c1["tools"]]
    assert nomes == sorted(nomes) and {"desligar_pc", "somar"} <= set(nomes)   # ordem fixa
    assert c2["messages"][-1] == {"role": "tool", "tool_call_id": "call_1", "content": "Deu 5."}
    # o histórico do Atlas continua no formato de sempre
    assert mensagens[1]["content"][-1]["type"] == "tool_use"
    assert mensagens[2]["content"][0]["type"] == "tool_result"
    if ia == "openai":
        assert c1["reasoning_effort"] == "none" and c1["prompt_cache_key"] == "atlas-conversa"
        assert "max_completion_tokens" in c1
    if ia == "gemini":
        assert "additionalProperties" not in json.dumps(c1["tools"])


def test_cache_prefixo_igual_entre_falas(tmp_path, monkeypatch):
    """Sem cache_control, o cache das outras IAs depende do começo do pedido ser idêntico."""
    from cerebro import provedores
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    api = ApiFalsa(sse(texto("Oi."), fim("stop")), sse(texto("Tchau."), fim("stop")))
    p = provedores.criar("openai", transporte=api.transporte)
    reg = _registro(tmp_path)
    msgs = [{"role": "user", "content": "oi"}]
    list(conversar_com_ferramentas(p, p.modelo, "fixo", msgs, reg))
    msgs.append({"role": "user", "content": "tchau"})
    list(conversar_com_ferramentas(p, p.modelo, "fixo", msgs, reg))
    a, b = api.pedidos[0][1], api.pedidos[1][1]
    assert a["tools"] == b["tools"] and b["messages"][:2] == a["messages"][:2]


def test_confirmacao_funciona_igual_na_openai(tmp_path, monkeypatch):
    from cerebro import provedores
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    api = ApiFalsa(sse(chamada(0, "c9", "desligar_pc", "{}"), fim("tool_calls")),
                   sse(texto("Desligo o PC, posso?"), fim("stop")))
    p = provedores.criar("openai", transporte=api.transporte)
    reg = _registro(tmp_path)
    msgs = [{"role": "user", "content": "desliga o pc"}]
    assert list(conversar_com_ferramentas(p, p.modelo, "x", msgs, reg)) == ["Desligo o PC, posso?"]
    assert reg.tem_pendente()
    msgs.append({"role": "user", "content": "pode"})
    assert list(conversar_com_ferramentas(p, p.modelo, "x", msgs, reg)) == ["Desligando."]
    assert len(api.pedidos) == 2                      # o sim não vai para a IA


def test_erro_da_api_sobe_sem_mostrar_a_chave(tmp_path, monkeypatch, caplog):
    from cerebro import provedores
    from cerebro.ferramentas_haiku import conversar_com_ferramentas
    from cerebro.provedores.base import ErroProvedor
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-segredo")
    p = provedores.criar("gemini", transporte=ApiFalsa(status=429).transporte)
    with pytest.raises(ErroProvedor) as e:
        list(conversar_com_ferramentas(p, p.modelo, "x", [{"role": "user", "content": "oi"}],
                                       _registro(tmp_path)))
    assert e.value.status_code == 429
    assert "segredo" not in str(e.value) and "segredo" not in caplog.text


def test_sem_chave_avisa(tmp_path):
    from cerebro import provedores
    from cerebro.provedores.base import ErroProvedor
    p = provedores.criar("groq", transporte=ApiFalsa().transporte)
    with pytest.raises(ErroProvedor):
        list(p.passo("x", [{"role": "user", "content": "oi"}], [], 50))


def test_haiku_com_ferramentas_usa_a_ia_escolhida(tmp_path, monkeypatch):
    """Com o cérebro "chaves + gemini", a conversa e o xadrez vão pelo Gemini."""
    from cerebro import ferramentas_haiku as fh
    from cerebro import provedores
    pu.definir_cerebro("chaves", provedor="gemini")
    assert pu.provedor_cerebro() == "gemini"
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    api = ApiFalsa(sse(texto("[feliz] Oi, tudo certo por aqui."), fim("stop")))
    criar = provedores.criar
    monkeypatch.setattr(provedores, "criar",
                        lambda id, **kw: criar(id, transporte=api.transporte,
                                               **{k: v for k, v in kw.items() if k != "transporte"}))
    h = fh.HaikuComFerramentas(registro=_registro(tmp_path), personalidade="Você é o Atlas.")
    assert h.provedor_id == "gemini" and h.modelo == provedores.modelo("gemini")
    assert list(h.responder("oi")) == ["Oi, tudo certo por aqui."]
    assert h.humor_da_frase["Oi, tudo certo por aqui."] == "feliz"
    corpo = api.pedidos[0][1]
    assert corpo["messages"][0]["role"] == "system" and "Atlas" in corpo["messages"][0]["content"]


def test_xadrez_pela_openai(tmp_path, monkeypatch):
    from cerebro import provedores
    from cerebro.ferramentas_haiku import HaikuComFerramentas

    def responder(req):
        corpo = json.loads(req.content)
        assert corpo["stream"] is False and corpo["messages"][0]["role"] == "system"
        return httpx.Response(200, json={"choices": [{"message": {"content": "[piscadinha] Boa essa."}}]})
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    h = HaikuComFerramentas(registro=_registro(tmp_path), cliente=object(), personalidade="x")
    h.provedor = provedores.criar("openai", transporte=httpx.MockTransport(responder))
    assert h.comentar_xadrez("lance bom") == "Boa essa."
    assert h.humor_da_frase["Boa essa."] == "piscadinha"


# ------------------------------------------------------------------ chaves
def test_testar_chave_lista_modelos_sem_gastar():
    from cerebro import provedores
    api = ApiFalsa()
    ok, msg = provedores.testar_chave("openai", "sk-boa", transporte=api.transporte)
    assert ok and "OpenAI" in msg
    req, _ = api.pedidos[0]
    assert req.method == "GET" and req.url.path.endswith("/models")
    ok, msg = provedores.testar_chave("gemini", "ruim", transporte=ApiFalsa(status=401).transporte)
    assert not ok and msg.startswith("O Google recusou")


def test_salvar_as_chaves_novas_no_env_600():
    import stat
    pu.salvar_chave(pu.CHAVE_OPENAI, "sk-x")
    pu.salvar_chave(pu.CHAVE_GEMINI, "AIza-y")
    assert stat.S_IMODE(pu.arquivo_env().stat().st_mode) == 0o600
    assert pu.tem_chave(pu.CHAVE_OPENAI) and pu.tem_chave(pu.CHAVE_GEMINI)


def test_escolhas_e_o_que_falta(monkeypatch):
    assert pu.provedor_cerebro() == "anthropic" and pu.ouvido() == "groq"
    assert pu.voz_provedor() == "edge"
    pu.definir_cerebro("chaves", provedor="openai")
    pu.definir_ouvido("openai")
    pu.definir_voz("openai", "cedar")
    assert pu.voz_openai() == "cedar"
    # uma chave só da OpenAI serve para as três partes: aparece uma vez
    assert pu.faltando("chaves") == ["a chave da OpenAI"]
    pu.salvar_chave(pu.CHAVE_OPENAI, "sk-x")
    assert pu.faltando("chaves") == []
    pu.definir_cerebro("assinatura", assinatura_="chatgpt")
    assert pu.provedor_cerebro() == "anthropic" and pu.assinatura() == "chatgpt"
    monkeypatch.setattr(pu, "codex_instalado", lambda: False)
    assert pu.faltando("assinatura", so="cerebro") == ["instalar o Codex CLI"]
    with pytest.raises(ValueError):
        pu.definir_cerebro("chaves", provedor="skynet")
    with pytest.raises(ValueError):
        pu.definir_ouvido("telepatia")
    r = pu.resumo_partes()
    assert "ChatGPT" in r["cerebro"][0] and r["ouvido"][0] == "OpenAI"


# ------------------------------------------------------------------ Codex (assinatura do ChatGPT)
def test_comando_do_codex():
    from cerebro import codex
    cmd = codex.montar_comando("Sistema.", "oi", modelo="gpt-6-luna", ferramentas="/tmp/f.sock")
    assert cmd[1:3] == ["exec", "--json"] and "--ephemeral" in cmd
    assert cmd[cmd.index("--sandbox") + 1] == "read-only"
    assert 'forced_login_method="chatgpt"' in cmd and "features.shell_tool=false" in cmd
    args = [c for c in cmd if c.startswith("mcp_servers.atlas.args=")][0]
    assert json.loads(args.split("=", 1)[1])[1] == "/tmp/f.sock"
    assert cmd[-2] == "--" and cmd[-1].startswith("Sistema.") and cmd[-1].endswith("oi")


def test_codex_sem_chave_da_api(monkeypatch):
    from cerebro import codex
    monkeypatch.setenv("OPENAI_API_KEY", "sk-paga")
    monkeypatch.setenv("CODEX_API_KEY", "sk-paga2")
    env = codex.ambiente()
    assert "OPENAI_API_KEY" not in env and "CODEX_API_KEY" not in env


def test_codex_le_o_json():
    from cerebro import codex
    linhas = [json.dumps(x) for x in (
        {"type": "thread.started", "thread_id": "t"},
        {"type": "item.completed", "item": {"id": "1", "type": "mcp_tool_call", "tool": "somar"}},
        {"type": "item.completed", "item": {"id": "2", "type": "agent_message",
                                            "text": "[feliz] Deu cinco."}},
        {"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 8}})]
    assert list(codex.textos_do_json(linhas)) == ["[feliz] Deu cinco."]
    with pytest.raises(RuntimeError):
        list(codex.textos_do_json([json.dumps({"type": "turn.failed",
                                               "error": {"message": "limite"}})]))


def test_codex_testar(monkeypatch):
    from cerebro import codex
    monkeypatch.setattr(codex, "instalado", lambda: True)
    ok_json = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}})
    ok, msg = codex.testar(lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, ok_json, ""))
    assert ok and "ChatGPT" in msg
    ok, msg = codex.testar(lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "Not logged in"))
    assert not ok and "codex login" in msg
    monkeypatch.setattr(codex, "instalado", lambda: False)
    assert not codex.testar()[0]


def test_modo_assinatura_chatgpt_responde_pelo_codex(tmp_path, monkeypatch):
    from cerebro import codex, ponte_ferramentas
    from cerebro.ferramentas_haiku import HaikuComFerramentas
    pu.definir_cerebro("assinatura", assinatura_="chatgpt")
    monkeypatch.setattr(ponte_ferramentas, "garantir", lambda reg: tmp_path / "f.sock")
    chamados = []

    class Proc:
        def __init__(self, cmd, **kw):
            chamados.append((cmd, kw))
            linha = json.dumps({"type": "item.completed",
                                "item": {"type": "agent_message", "text": "[feliz] Pronto, abri."}})
            self.stdout = io.BytesIO((linha + "\n").encode())

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass
    monkeypatch.setattr(codex.subprocess, "Popen", Proc)
    h = HaikuComFerramentas(registro=_registro(tmp_path), cliente=object(), personalidade="Atlas")
    assert list(h.responder("abre o youtube")) == ["Pronto, abri."]
    cmd, kw = chamados[0]
    assert "exec" in cmd and "OPENAI_API_KEY" not in kw["env"]


# ------------------------------------------------------------------ ouvido
def _wav(segundos=0.5) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * int(16000 * segundos))
    return buf.getvalue()


def test_ouvido_openai(monkeypatch):
    from ouvido import transcricao
    pedidos = []

    def responder(req):
        pedidos.append(req)
        return httpx.Response(200, json={"text": "Abre o YouTube."})
    monkeypatch.setenv("OPENAI_API_KEY", "sk-ouvir")
    motor = transcricao._OpenAI(transporte=httpx.MockTransport(responder))
    t = transcricao.Transcritor("openai", motor=motor)
    assert t.transcrever(_wav()) == "Abre o YouTube."
    req = pedidos[0]
    assert req.url.path == "/v1/audio/transcriptions"
    assert b'name="model"' in req.content and b"gpt-transcribe" in req.content
    assert req.headers["authorization"] == "Bearer sk-ouvir"


def test_ouvido_local_e_filtro_de_alucinacao():
    from ouvido import transcricao
    criados = []

    class Seg:
        def __init__(self, t):
            self.text = t

    class ModeloFalso:
        def __init__(self, nome, **kw):
            criados.append((nome, kw))
            self.respostas = [" Que horas são?", " Obrigado."]

        def transcribe(self, audio, **kw):
            assert kw["language"] == "pt"
            return [Seg(self.respostas.pop(0))], None
    t = transcricao.Transcritor("local", motor=transcricao._Local(modelo_cls=ModeloFalso))
    assert t.transcrever(_wav()) == "Que horas são?"
    assert t.transcrever(_wav()) == ""                       # "Obrigado." no silêncio
    assert len(criados) == 1 and criados[0][1]["cpu_threads"] == 4   # carrega uma vez só


def test_ouvido_padrao_e_o_groq(monkeypatch):
    from ouvido import transcricao
    monkeypatch.setenv("GROQ_API_KEY", "gsk_falsa")
    assert isinstance(transcricao.criar_motor("groq"), transcricao._Groq)
    assert isinstance(transcricao.criar_motor("qualquer"), transcricao._Groq)


# ------------------------------------------------------------------ voz e reserva Piper
class VozFalsa:
    def __init__(self, nome, falhas=0, meio=False):
        self.nome, self.falhas, self.meio = nome, falhas, meio
        self.pedidos = []
        self.id_cache = nome

    def aquecer(self):
        pass

    def pedir(self, texto):
        self.pedidos.append(texto)
        if self.meio:
            yield b"ID3-pedaco"
            raise RuntimeError("caiu no meio")
        if self.falhas:
            self.falhas -= 1
            raise RuntimeError("sem resposta")
        yield f"{self.nome}:{texto}".encode()


def test_reserva_piper_depois_de_duas_falhas_seguidas():
    from voz.provedores import VozComReserva
    agora = [1000.0]
    edge, piper = VozFalsa("edge", falhas=2), VozFalsa("piper")
    trocas = []
    v = VozComReserva(edge, piper, limite=2, minutos=3, relogio=lambda: agora[0])
    v.ao_trocar.append(trocas.append)
    assert list(v.pedir("Oi.")) == [b"piper:Oi."]           # 1ª falha tenta de novo; 2ª cai
    assert edge.pedidos == ["Oi.", "Oi."] and v.na_reserva and trocas == [True]
    assert list(v.pedir("Tudo bem?")) == [b"piper:Tudo bem?"]   # enquanto isso, direto na Piper
    assert edge.pedidos == ["Oi.", "Oi."]
    assert "Oi." in v.pela_reserva
    agora[0] += 3 * 60 + 1                                    # passou o tempo: tenta o Edge
    assert list(v.pedir("Voltou?")) == [b"edge:Voltou?"]
    assert not v.na_reserva and v.falhas == 0 and trocas == [True, False]


def test_uma_falha_so_nao_troca():
    from voz.provedores import VozComReserva
    edge, piper = VozFalsa("edge", falhas=1), VozFalsa("piper")
    v = VozComReserva(edge, piper, limite=2)
    assert list(v.pedir("Oi.")) == [b"edge:Oi."] and piper.pedidos == []
    assert v.falhas == 0


def test_falha_no_meio_da_frase_nao_troca():
    from voz.provedores import VozComReserva
    v = VozComReserva(VozFalsa("edge", meio=True), VozFalsa("piper"), limite=2)
    with pytest.raises(RuntimeError):
        list(v.pedir("Uma frase."))


def test_piper_faz_wav(tmp_path):
    from voz.provedores import VozPiper

    class PiperFalsa:
        def synthesize_wav(self, texto, w):
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x10\x00" * 2205)
    v = VozPiper(tmp_path / "x.onnx", carregar=lambda caminho: PiperFalsa())
    dados = b"".join(v.pedir("Oi."))
    assert dados[:4] == b"RIFF" and v.id_cache == "piper:x"


def test_voz_openai_manda_o_pedido_certo(monkeypatch):
    from voz.provedores import ErroVoz, VozOpenAI
    pedidos = []

    def responder(req):
        pedidos.append(json.loads(req.content))
        return httpx.Response(200, content=b"ID3mp3mp3")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-voz")
    v = VozOpenAI("cedar", transporte=httpx.MockTransport(responder))
    assert b"".join(v.pedir("Oi.")) == b"ID3mp3mp3"
    assert pedidos[0]["voice"] == "cedar" and pedidos[0]["response_format"] == "mp3"
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(ErroVoz):
        list(v.pedir("Oi."))


def test_criar_a_voz_escolhida(monkeypatch):
    from voz import provedores as vp
    monkeypatch.setattr(vp, "piper_pronta", lambda: True)
    pu.definir_voz("openai", "nova")
    v = vp.criar()
    assert isinstance(v, vp.VozComReserva) and isinstance(v.principal, vp.VozOpenAI)
    assert v.principal.voz == "nova" and isinstance(v.reserva, vp.VozPiper)
    pu.definir_voz("piper")
    assert isinstance(vp.criar(), vp.VozPiper)
    monkeypatch.setattr(vp, "piper_pronta", lambda: False)
    pu.definir_voz("openai")
    assert isinstance(vp.criar(), vp.VozOpenAI)            # sem Piper, sem reserva


def test_thalita_toca_wav_da_piper_e_nao_guarda_no_cache(tmp_path, monkeypatch):
    """A frase que saiu pela reserva toca (WAV pelo ffmpeg) mas não vira cache do Edge."""
    import shutil

    import numpy as np
    if not shutil.which("ffmpeg"):
        pytest.skip("sem ffmpeg")
    from voz import thalita
    from voz.provedores import VozComReserva

    def wav_tom():
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            t = np.arange(4410) / 22050
            w.writeframes((np.sin(2 * np.pi * 440 * t) * 8000).astype(np.int16).tobytes())
        return buf.getvalue()

    class Piper(VozFalsa):
        def pedir(self, texto):
            yield wav_tom()
    monkeypatch.setattr(thalita, "PASTA_CACHE", tmp_path / "cache")
    nuvem = VozComReserva(VozFalsa("edge", falhas=5), Piper("piper"), limite=2)
    v = thalita.Thalita.__new__(thalita.Thalita)
    v._nuvem, v._prontas, v._parar = nuvem, {}, thalita.threading.Event()
    v.latencia = 0.5
    import queue
    import threading
    fr = thalita._Frase("Pronto.")
    v._produzir(fr, threading.Event(), threading.Event())
    pedacos = []
    while True:
        b = fr.fila.get(timeout=10)
        if b is None:
            break
        assert not isinstance(b, Exception), b
        pedacos.append(b)
    audio = np.concatenate(pedacos)
    assert len(audio) > 0.15 * thalita.TAXA_SAIDA and np.abs(audio).max() > 1000
    assert thalita._ler_cache("Pronto.") is None              # não guardou a voz da reserva
    assert isinstance(queue, object)


# ------------------------------------------------------------------ telas (configurador e Ajustes)
# As fotos vão para $ATLAS_IMAGENS/fase2_*.png (padrão: <tmp>/atlas-ilha).
def _qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _esperar(condicao, tempo=3.0):
    from PySide6.QtCore import QEventLoop, QTimer
    for _ in range(int(tempo / 0.02)):
        if condicao():
            return True
        laco = QEventLoop()
        QTimer.singleShot(20, laco.quit)
        laco.exec()
    return condicao()


def _imagens():
    import tempfile
    from pathlib import Path
    p = Path(os.environ.get("ATLAS_IMAGENS", Path(tempfile.gettempdir()) / "atlas-ilha"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def _foto(w, nome):
    w.show()
    _esperar(lambda: False, 1.4)                    # deixa as ondas e as molas assentarem
    w.grab().save(str(_imagens() / f"fase2_{nome}.png"))


def _conf(**kw):
    _qt()
    from hud.configurador import Configurador
    testes = {"openai": lambda v: (v.startswith("sk-"), "Chave da OpenAI funcionando."
                                   if v.startswith("sk-") else "A OpenAI recusou essa chave."),
              "gemini": lambda v: (True, "Chave do Google funcionando."),
              "groq": lambda v: (True, "Chave do Groq funcionando."),
              "anthropic": lambda v: (True, "ok"),
              "assinatura": lambda: (True, "Sua assinatura do Claude respondeu."),
              "chatgpt": lambda: (True, "Sua assinatura do ChatGPT respondeu.")}
    kw.setdefault("testes", testes)
    kw.setdefault("ligar", lambda: None)
    kw.setdefault("tocar", lambda voz, prov="edge": (True, ""))
    c = Configurador(animar=False, **kw)
    c.resize(1280, 720)
    return c


def test_tela_trocar_para_o_gpt():
    fim = []
    c = _conf(so="cerebro", ao_terminar=lambda: fim.append(1))
    c._escolher("chaves")
    c.escolher_ia("openai")
    assert "OpenAI" in c.campo_cerebro.titulo.text() and "OpenAI" in c.quem_paga_ia.text()
    assert c.campo_cerebro.link.url.startswith("https://platform.openai.com")
    c.campo_cerebro.setText("sk-falsa")
    _foto(c, "1_chaves_gpt")
    c.botao_chaves.click()
    assert _esperar(lambda: fim)
    assert pu.provedor_cerebro() == "openai" and pu.tem_chave(pu.CHAVE_OPENAI)
    assert "sk-falsa" not in pu.arquivo_env().read_text().replace("OPENAI_API_KEY=sk-falsa", "")


def test_tela_gemini_mostra_o_plano_gratis():
    c = _conf(so="cerebro")
    c._escolher("chaves")
    c.escolher_ia("gemini")
    assert "grátis" in c.quem_paga_ia.text() and c.campo_cerebro.placeholderText() == "AIza…"
    _foto(c, "1b_chaves_gemini")


def test_tela_assinatura_do_chatgpt(monkeypatch):
    monkeypatch.setattr(pu, "codex_instalado", lambda: True)
    fim = []
    c = _conf(so="cerebro", ao_terminar=lambda: fim.append(1))
    c._escolher("assinatura")
    c.escolher_assinatura("chatgpt")
    assert _esperar(lambda: c.assinatura_ok)
    assert "Codex" in c.itens_assin["instalado"][1].text() and "ChatGPT" in c.resultado_assin.text()
    _foto(c, "2_assinatura_chatgpt")
    c.botao_assin.click()
    assert _esperar(lambda: fim)
    assert pu.cerebro() == "assinatura" and pu.assinatura() == "chatgpt"


def test_tela_ouvido(monkeypatch):
    monkeypatch.setattr(pu, "local_instalado", lambda m: False)
    fim = []
    c = _conf(so="ouvido", ao_terminar=lambda: fim.append(1))
    assert c.pagina_atual() == "ouvido" and not c.voltar.isVisible()
    c.escolher_ouvido("local")
    assert c.campo_ouvido.isHidden() and "instalar" in c.estado_ouvido.text()
    c.botao_ouvido.click()                            # não instalado: não deixa
    assert not fim and "ainda não está instalado" in c.resultado_ouvido.text()
    _foto(c, "3_ouvido_local")
    c.escolher_ouvido("openai")
    assert not c.campo_ouvido.isHidden() and "OpenAI" in c.campo_ouvido.titulo.text()
    c.campo_ouvido.setText("sk-ouvir")
    _foto(c, "3b_ouvido_openai")
    c.botao_ouvido.click()
    assert _esperar(lambda: fim)
    assert pu.ouvido() == "openai" and pu.tem_chave(pu.CHAVE_OPENAI)


def test_tela_voz(monkeypatch):
    monkeypatch.setattr(pu, "piper_pronta", lambda: True)
    tocados, fim = [], []
    c = _conf(so="voz", ao_terminar=lambda: fim.append(1),
              tocar=lambda voz, prov="edge": tocados.append((prov, voz)) or (True, ""))
    assert c.pagina_atual() == "voz" and c.chips_voz_prov["edge"].isChecked()
    assert "Piper" in c.dica_voz.text()                 # avisa da reserva
    c.escolher_voz_provedor("piper")
    assert not c.caixas_voz["piper"].isHidden() and c.caixas_voz["edge"].isHidden()
    c.escolher_voz("faber", provedor="piper")
    assert _esperar(lambda: ("piper", "faber") in tocados)
    _foto(c, "4_voz_piper")
    c.escolher_voz_provedor("openai")
    assert not c.campo_voz.isHidden() and "OpenAI" in c.quem_paga_voz.text()
    c.escolher_voz("cedar", provedor="openai")
    c._ir_configurar()                                  # sem chave: não salva
    assert not fim and "Falta a chave" in c.resultado_voz.text()
    c.campo_voz.setText("sk-falar")
    _foto(c, "4b_voz_openai")
    c._ir_configurar()
    assert _esperar(lambda: fim)
    assert pu.voz_provedor() == "openai" and pu.voz_openai() == "cedar"


def test_ajustes_mostra_cada_parte_e_quem_paga(monkeypatch):
    _qt()
    from hud.ajustes.janela import JanelaAjustes
    monkeypatch.setattr(pu, "piper_pronta", lambda: True)
    pu.definir_cerebro("chaves", provedor="gemini")
    pu.definir_ouvido("groq")
    pu.definir_voz("edge", "pt-BR-ThalitaMultilingualNeural")
    j = JanelaAjustes(ler_estado=lambda: {"ligado": True, "ativo": "active", "texto": "Ligado",
                                          "dentro": "dormindo", "com_o_pc": True,
                                          "memoria": "300 MB", "cpu": "1 s"},
                      rodar=lambda c: None)
    nome, paga = j.rotulos_partes["cerebro"]
    assert "Gemini" in nome.text() and "Google" in paga.text()
    assert "Groq" in j.rotulos_partes["ouvido"][0].text()
    assert "Grátis" in j.rotulos_partes["voz"][1].text()
    assert "Piper" in j.rotulo_reserva.text()
    j.resize(480, 1400)                                  # alto, para a foto pegar o cartão
    _foto(j, "5_ajustes")
    abertos = []
    import hud.configurador as hc
    monkeypatch.setattr(hc, "Configurador",
                        lambda so=None, ao_terminar=None: abertos.append(so) or
                        type("C", (), {"show": lambda self: None})())
    j._mudar_parte("ouvido")
    assert abertos == ["ouvido"]
    j.close()
