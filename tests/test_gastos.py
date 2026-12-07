"""Quanto o Atlas gasta: gastos/contador.py, a ferramenta quanto_gastei e o cartão da janela.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_gastos.py
Tudo numa pasta temporária (ajustes.DADOS trocado): nunca toca no ~/.atlas de verdade.
"""
import datetime as dt
import io
import json
import os
import wave
from types import SimpleNamespace as NS

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from config import ajustes
from gastos import contador


@pytest.fixture(autouse=True)
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "GROQ_GRATIS", False, raising=False)   # os testes de preço
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    monkeypatch.setattr(contador, "ao_passar_limite", [])
    return tmp_path


def usage(entrada=0, saida=0, lido=0, gravado=0, c1h=None):
    cc = None if c1h is None else NS(ephemeral_1h_input_tokens=c1h,
                                     ephemeral_5m_input_tokens=gravado - c1h)
    return NS(input_tokens=entrada, output_tokens=saida, cache_read_input_tokens=lido,
              cache_creation_input_tokens=gravado, cache_creation=cc)


# ------------------------------------------------------------------ preços
def test_preco_haiku_conferido():
    # 1 milhão de cada: 0,10 entrada + 0,50 saída (tabela de 06/12/2026)
    assert contador.preco_anthropic("claude-haiku-5-5", 100_000, 0) == pytest.approx(0.01)  # no limite: tabela normal
    assert contador.preco_anthropic("claude-haiku-5-5", 0, 1_000_000) == pytest.approx(0.50)
    usd = contador.preco_anthropic("claude-haiku-5-5", 10_000, 1_000)
    assert usd == pytest.approx((10_000 * 0.10 + 1_000 * 0.50) / 1e6)
    # cache: lido 0,01; gravado 5 min 0,125; 1 h 0,20
    usd = contador.preco_anthropic("claude-haiku-5-5", 0, 0, cache_5m=1000, cache_1h=1000,
                                   cache_lido=1000)
    assert usd == pytest.approx((1000 * 0.125 + 1000 * 0.20 + 1000 * 0.01) / 1e6)


def test_preco_haiku_prompt_longo_usa_a_outra_tabela():
    # 90 mil de cache lido + 20 mil de entrada = 110 mil > 100 mil: tabela cara
    usd = contador.preco_anthropic("claude-haiku-5-5", 20_000, 100, cache_lido=90_000)
    assert usd == pytest.approx((20_000 * 0.50 + 100 * 2.50 + 90_000 * 0.05) / 1e6)


def test_modelo_sem_preco_conta_zero():
    assert contador.preco_anthropic("modelo-que-nao-existe", 1000, 1000) == 0.0


def test_groq_minimo_10_segundos():
    cobrados, usd = contador.preco_groq("whisper-large-v3-turbo", 3.0)
    assert cobrados == 10.0 and usd == pytest.approx(10 / 3600 * 0.04)
    cobrados, usd = contador.preco_groq("whisper-large-v3-turbo", 90.0)
    assert cobrados == 90.0 and usd == pytest.approx(90 / 3600 * 0.04)


def test_duracao_wav():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000 * 3)
    assert contador.duracao_wav(buf.getvalue()) == pytest.approx(3.0)
    assert contador.duracao_wav(b"lixo") == 0.0


# ------------------------------------------------------------------ registrar e somar
def test_registrar_e_resumir(pasta):
    contador.registrar_anthropic(NS(usage=usage(1000, 200, lido=5000, gravado=800, c1h=300)),
                                 "claude-haiku-5-5")
    contador.registrar_anthropic(usage(500, 50), "claude-haiku-5-5")
    contador.registrar_groq(4.0)
    contador.registrar_tts(42)
    dados = json.loads((pasta / "gastos.json").read_text())
    hoje = dados["dias"][dt.date.today().isoformat()]
    assert hoje["haiku"]["chamadas"] == 2
    assert hoje["haiku"]["entrada"] == 1500 and hoje["haiku"]["saida"] == 250
    assert hoje["haiku"]["cache_lido"] == 5000 and hoje["haiku"]["cache_gravado"] == 800
    assert hoje["groq"]["segundos"] == 4.0 and hoje["groq"]["segundos_cobrados"] == 10.0
    assert hoje["tts"]["caracteres"] == 42 and hoje["tts"]["usd"] == 0
    esperado = ((1000 * 0.10 + 200 * 0.50 + 500 * 0.125 + 300 * 0.20 + 5000 * 0.01)
                + (500 * 0.10 + 50 * 0.50)) / 1e6 + 10 / 3600 * 0.04
    p = contador.painel()
    assert p["hoje"] == pytest.approx(esperado, abs=1e-7)
    assert p["mes"] == pytest.approx(esperado, abs=1e-7)
    assert p["por_categoria"]["groq"] == pytest.approx(10 / 3600 * 0.04, abs=1e-7)


def test_respostas_falsas_nao_contam(pasta):
    from unittest.mock import MagicMock
    assert contador.registrar_anthropic(MagicMock()) == 0.0
    assert contador.registrar_anthropic(NS(content=[])) == 0.0
    assert not (pasta / "gastos.json").exists()


def test_resumo_por_periodo(pasta):
    hoje = dt.date(2026, 12, 6)
    dados = contador._vazio()
    dados["dias"] = {"2026-12-06": {"haiku": {"usd": 0.02}},
                     "2026-12-05": {"groq": {"usd": 0.01}},
                     "2026-11-30": {"haiku": {"usd": 0.5}}}
    (pasta / "gastos.json").write_text(json.dumps(dados))
    ini, fim, _ = contador.periodo_datas("ontem", hoje)
    assert contador.resumo(ini, fim)["usd"] == pytest.approx(0.01)
    ini, fim, _ = contador.periodo_datas("mes", hoje)
    assert contador.resumo(ini, fim)["usd"] == pytest.approx(0.03)
    ini, fim, _ = contador.periodo_datas("mes_passado", hoje)
    assert contador.resumo(ini, fim)["usd"] == pytest.approx(0.5)
    p = contador.painel(hoje)
    assert p["media_dia"] == pytest.approx(0.03 / 6)


# ------------------------------------------------------------------ limite mensal
def test_limite_avisa_uma_vez_em_80_e_em_100(pasta):
    avisos = []
    contador.ao_passar_limite.append(lambda pc, g, lim: avisos.append(pc))
    contador.definir_limite(0.001)          # um décimo de centavo
    contador.registrar_anthropic(usage(8000, 0), "claude-haiku-5-5")      # 0,0008 = 80%
    assert avisos == [80]
    contador.registrar_anthropic(usage(100, 0), "claude-haiku-5-5")       # 81%: nada novo
    assert avisos == [80]
    contador.registrar_anthropic(usage(5000, 0), "claude-haiku-5-5")      # passou de 100%
    assert avisos == [80, 100]
    contador.registrar_anthropic(usage(5000, 0), "claude-haiku-5-5")
    assert avisos == [80, 100]
    assert contador.painel()["porcento"] > 100
    contador.definir_limite(0)
    assert contador.painel()["limite"] is None


# ------------------------------------------------------------------ Claude Code
def test_claude_code_soma_cada_rodada_uma_vez(pasta):
    log = pasta / "tarefa.jsonl"
    linhas = [{"type": "system", "subtype": "init"},
              {"type": "assistant", "message": {"content": [{"type": "text", "text": "oi"}]}},
              {"type": "result", "subtype": "success", "total_cost_usd": 0.25, "result": "feito"}]
    log.write_text("\n".join(json.dumps(l) for l in linhas) + "\n")
    tarefas = [{"id": "x", "log": str(log)}, {"id": "y", "log": str(pasta / "nao_existe.jsonl")}]
    assert contador.contar_claude_code(tarefas) == pytest.approx(0.25)
    assert contador.contar_claude_code(tarefas) == 0.0          # já contado
    with open(log, "a") as f:                                    # "continuar": outra rodada
        f.write(json.dumps({"type": "result", "subtype": "success", "total_cost_usd": 0.1,
                            "session_id": "x", "result": "mais"}) + "\n")
    assert contador.contar_claude_code(tarefas) == pytest.approx(0.1)
    hoje = contador.ler()["dias"][dt.date.today().isoformat()]["claude_code"]
    assert hoje["sessoes"] == 2 and hoje["usd"] == pytest.approx(0.35)


# ------------------------------------------------------------------ ferramenta
def test_quanto_gastei(pasta, monkeypatch):
    monkeypatch.setattr(contador, "contar_claude_code", lambda tarefas=None: 0.0)
    contador.registrar_anthropic(usage(200_000, 20_000), "claude-haiku-5-5")   # 0,03 (longo)
    contador.registrar_groq(60)
    from gastos.ferramentas import quanto_gastei
    r = quanto_gastei("hoje")
    assert r.ok and r.mensagem.startswith("Gastei 0,15 dólares hoje")
    assert r.dados["tokens_entrada"] == 200_000 and r.dados["minutos_ouvidos"] == 1.0
    r = quanto_gastei("ontem")
    assert "menos de um centavo" in r.mensagem


def test_ferramenta_no_registro(tmp_path):
    from executor.registro import Registro
    reg = Registro(pasta_dados=tmp_path)
    f = reg.ferramentas["quanto_gastei"]
    assert "Nunca comente" in f.descricao


# ------------------------------------------------------------------ Haiku de verdade conta sozinho
def test_conversa_com_ferramentas_conta_tokens(pasta):
    from cerebro.ferramentas_haiku import conversar_com_ferramentas

    class Fluxo:
        text_stream = ["Oi, Bia, tudo certo por aqui."]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return NS(content=[NS(type="text", text=self.text_stream[0])], stop_reason="end_turn",
                      usage=usage(1234, 56), model="claude-haiku-5-5")

    cliente = NS(messages=NS(stream=lambda **k: Fluxo()))
    registro = NS(tem_pendente=lambda: False, para_api=lambda: [])
    frases = list(conversar_com_ferramentas(cliente, "claude-haiku-5-5", "sistema",
                                            [{"role": "user", "content": "oi"}], registro))
    assert frases
    hoje = contador.ler()["dias"][dt.date.today().isoformat()]["haiku"]
    assert hoje["entrada"] == 1234 and hoje["saida"] == 56


# ------------------------------------------------------------------ janela de ajustes
def test_cartao_na_janela(pasta, monkeypatch):
    monkeypatch.setattr(contador, "contar_claude_code", lambda tarefas=None: 0.0)
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from hud.ajustes import janela as jan
    contador.registrar_anthropic(usage(100_000, 10_000), "claude-haiku-5-5")
    contador.definir_limite(0.02)
    estado = {"ligado": True, "ativo": "active", "texto": "Ligado · dormindo", "dentro": "dormindo",
              "com_o_pc": True, "memoria": "300 MB", "cpu": "5 s", "unidade": "atlas.service"}
    j = jan.JanelaAjustes(ler_estado=lambda: estado, rodar=lambda cmd: None)
    try:
        assert j.gasto_valores["hoje"].text() == "US$ 0,015"
        assert "Haiku" in j.gasto_categorias.text() and "Claude Code" in j.gasto_categorias.text()
        assert j.limite.value() == pytest.approx(0.02)
        assert "75%" in j.gasto_limite.text()
        j.limite.setValue(0.01)
        assert "Passou do limite" in j.gasto_limite.text()
        assert contador.painel()["limite"] == pytest.approx(0.01)
        j.resize(480, 1100)
        destino = os.environ.get("ATLAS_IMAGENS")
        if destino:
            j.grab().save(os.path.join(destino, "ajustes_gastos.png"))
    finally:
        j.close()
        j.deleteLater()
    assert jan.dolar(0.004) == "US$ 0,004" and jan.dolar(3.4) == "US$ 3,40"


def test_groq_gratis_nao_conta(monkeypatch):
    contador.registrar_groq(60, "whisper-large-v3-turbo")
    monkeypatch.setattr(ajustes, "GROQ_GRATIS", True)
    hoje = dt.date.today()
    r = contador.resumo(hoje, hoje)
    assert r["por_categoria"]["groq"] == 0 and r["groq"]["segundos"] == 60
    assert contador.preco_groq("whisper-large-v3-turbo", 60)[1] == 0
