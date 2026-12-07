"""Plano do Atlas: conta no servidor (falso), token no .env, avisos de 80% e 100%."""
import json
import os

import httpx
import pytest

from config import ajustes, plano, primeiro_uso as pu


@pytest.fixture(autouse=True)
def pastas(tmp_path, monkeypatch):
    monkeypatch.setattr(ajustes, "DADOS", tmp_path / "dados")
    monkeypatch.setattr(ajustes, "RAIZ", tmp_path)
    for nome in pu.NOMES_CHAVES + ("ANTHROPIC_BASE_URL", "GROQ_BASE_URL"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setattr(plano, "ao_passar", [])
    yield tmp_path


class Servidor:
    """Imita o conta.php."""
    def __init__(self, porcento=10, plano_="3x"):
        self.porcento, self.plano, self.pedidos = porcento, plano_, []

    def __call__(self, req: httpx.Request):
        acao = req.url.params["acao"]
        self.pedidos.append((acao, req.headers.get("x-api-key")))
        if acao == "entrar":
            corpo = json.loads(req.content)
            if corpo["senha"] != "certa123":
                return httpx.Response(401, json={"erro": "Email ou senha errados."})
            return httpx.Response(200, json={"token": "atl_" + "a" * 48, "plano": self.plano,
                                             "porcento": self.porcento, "renova_em_dias": 9})
        if acao == "uso":
            return httpx.Response(200, json={"plano": self.plano, "porcento": self.porcento,
                                             "renova_em_dias": 9})
        return httpx.Response(200, json={"ok": True})


def test_entrar_guarda_o_token_no_env_e_nunca_devolve(pastas):
    s = Servidor()
    t = httpx.MockTransport(s)
    with pytest.raises(plano.ErroPlano, match="errados"):
        plano.entrar("a@b.com", "errada", transporte=t)
    d = plano.entrar("a@b.com", "certa123", transporte=t)
    assert "token" not in d and d["plano"] == "3x"
    assert "ATLAS_PLANO_TOKEN=atl_" in (pastas / ".env").read_text()
    assert plano.ler()["porcento"] == 10
    plano.sair(transporte=t)
    assert not pu.tem_chave(pu.CHAVE_PLANO) and plano.ler() == {}
    assert s.pedidos[-1] == ("sair", "atl_" + "a" * 48)


def test_modo_plano_troca_o_endereco_dos_sdks(monkeypatch):
    pu.salvar_chave(pu.CHAVE_PLANO, "atl_" + "b" * 48)
    assert not plano.aplicar()                      # modo chaves: não mexe em nada
    assert "ANTHROPIC_BASE_URL" not in os.environ
    monkeypatch.setattr(pu, "EM_BREVE", set())
    pu.definir_cerebro("plano")
    assert plano.aplicar()
    assert os.environ["ANTHROPIC_BASE_URL"] == plano.PROXY
    assert os.environ["GROQ_BASE_URL"] == plano.PROXY + "/groq"
    assert os.environ["ANTHROPIC_API_KEY"] == os.environ["GROQ_API_KEY"] == "atl_" + "b" * 48


def test_avisa_80_e_100_uma_vez_por_mes(monkeypatch):
    pu.salvar_chave(pu.CHAVE_PLANO, "atl_" + "c" * 48)
    avisos = []
    plano.ao_passar.append(avisos.append)
    s = Servidor(porcento=50)
    t = httpx.MockTransport(s)
    assert plano.conferir(t) == 50 and avisos == []
    s.porcento = 83
    plano.conferir(t)
    plano.conferir(t)
    assert avisos == [80]
    s.porcento = 100
    plano.conferir(t)
    assert avisos == [80, 100]


def test_frases_e_barra():
    assert "acabou" in plano.frase_do_erro(Exception("atlas_plano_limite: x"))
    assert plano.frase_do_erro(Exception("outra coisa")) is None
    assert plano.texto_uso({"plano": "3x", "porcento": 37, "renova_em_dias": 12}) == \
        "Uso do mês: 37%  ▓▓▓▓░░░░░░  renova em 12 dias"
    assert plano.texto_uso({}) == "Sem plano ainda."
