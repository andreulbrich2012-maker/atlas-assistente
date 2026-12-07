"""Testes do Atlas <-> Claude Duet (executor/ferramentas/duet.py), sem rede e sem Chrome.

O navegador é um falso (nada abre, nada é enviado de verdade) e o duet.json fica numa pasta
temporária, escrito como o celular/duet.py escreveria.

    PYTHONPATH=. python -m pytest tests/test_duet.py -q
"""
import json
import sys
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from executor.contrato import Nivel  # noqa: E402
from executor.ferramentas import duet  # noqa: E402
from executor.registro import Registro  # noqa: E402


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(duet, "ARQUIVO", tmp_path / "duet.json")
    monkeypatch.setattr(duet, "ESTADO", tmp_path / "duet_atlas.json")
    import config.preferencias as prefs
    monkeypatch.setattr(prefs, "em_silencio", lambda *a, **k: False)
    return tmp_path


def escrever(pasta: Path, mensagens, mtime=None):
    arq = pasta / "duet.json"
    arq.write_text(json.dumps(mensagens, ensure_ascii=False))
    if mtime is not None:
        import os
        os.utime(arq, (mtime, mtime))


# ------------------------------------------------------------------ leitura tolerante
def test_normalizar_formatos():
    assert duet.normalizar("oi") ["texto"] == "oi"
    m = duet.normalizar({"title": "Claude Duet", "body": "Seu voo   mudou", "timestamp": 1796500000000})
    assert m["texto"] == "Seu voo mudou" and m["titulo"] == "Claude Duet"
    assert m["quando"] == pytest.approx(1796500000.0)
    assert duet.normalizar({"quando": "2026-12-06T10:00:00", "texto": "x"})["quando"] > 0
    assert duet.normalizar({}) is None and duet.normalizar(3) is None
    a = duet.normalizar({"texto": "igual", "quando": 1})
    b = duet.normalizar({"texto": "igual", "quando": 1})
    assert a["id"] == b["id"]                       # sem id: chave estável pelo conteúdo


def test_ler_mensagens_lista_ou_dict(pasta):
    assert duet.ler_mensagens() == []
    escrever(pasta, {"mensagens": [{"texto": "b", "quando": 2}, {"texto": "a", "quando": 1}]})
    assert [m["texto"] for m in duet.ler_mensagens()] == ["a", "b"]
    (pasta / "duet.json").write_text("{quebrado")
    assert duet.ler_mensagens() == []


def test_curto_corta_em_frase():
    longo = "Primeira frase bem explicada sobre o voo. " + "palavra " * 80
    assert duet.curto({"texto": longo, "titulo": ""}, 80) == "Primeira frase bem explicada sobre o voo."
    assert duet.curto({"texto": "Pago", "titulo": "Fatura"}) == "Fatura: Pago"


# ------------------------------------------------------------------ avisos (Duet -> Atlas)
def msg_duet(texto, quando, titulo="Claude Duet", app="Duet", pacote="com.anthropic.duet"):
    return {"app": app, "pacote": pacote, "titulo": titulo, "texto": texto, "quando": quando,
            "sensivel": False, "origem": "duet", "prioridade": True}


def test_e_do_duet_filtra_o_resto_do_app_claude():
    assert duet.e_do_duet(msg_duet("x", 1))
    assert duet.e_do_duet(msg_duet("x", 1, titulo="", app="Claude", pacote="com.anthropic.duet"))
    assert not duet.e_do_duet(msg_duet("Sessão terminou", 1, titulo="Remote Control",
                                       app="Claude", pacote="com.anthropic.claude"))


def test_anuncia_mensagem_nova_e_ignora_repetida(pasta):
    falas = []
    a = duet.AvisosDuet(falas.append)
    assert a.processar(msg_duet("Seu relatório ficou pronto.", 100)) == \
        "O Duet mandou: Seu relatório ficou pronto."
    assert a.processar(msg_duet("Seu relatório ficou pronto.", 100)) is None
    assert falas == ["O Duet mandou: Seu relatório ficou pronto."]


def test_remote_control_fica_quieto(pasta):
    falas = []
    a = duet.AvisosDuet(falas.append)
    rc = msg_duet("Sua sessão terminou", 5, titulo="Remote Control", app="Claude",
                  pacote="com.anthropic.claude")
    assert a.processar(rc) is None and falas == []
    assert duet._ler_estado()["guardadas"] == []
    assert "não mandou nada" in duet.novidades_do_duet().mensagem


def test_guarda_enquanto_joga_e_conta_depois(pasta):
    falas, motivo = [], ["enquanto você jogava"]
    a = duet.AvisosDuet(falas.append, motivo=lambda: motivo[0])
    assert a.processar(msg_duet("Email do professor respondido.", 10)) is None
    assert a.processar(msg_duet("Reunião marcada para terça.", 20)) is None
    assert falas == [] and a.conferir_guardadas() is None      # ainda jogando
    motivo[0] = ""                                              # acabou o jogo
    frase = a.conferir_guardadas()
    assert frase.startswith("O Duet mandou 2 coisas enquanto você jogava.")
    assert "Reunião marcada para terça." in frase
    assert a.conferir_guardadas() is None and len(falas) == 1


def test_guardada_mais_nova_saem_juntas(pasta):
    falas, motivo = [], ["enquanto você dormia"]
    a = duet.AvisosDuet(falas.append, motivo=lambda: motivo[0])
    a.processar(msg_duet("Fatura paga.", 10))
    motivo[0] = ""
    frase = a.processar(msg_duet("Voo confirmado.", 20))
    assert frase.startswith("O Duet mandou 2 coisas enquanto você dormia.")


def test_gancho_real_do_celular(pasta, monkeypatch):
    from celular import duet as cd
    cd.definir_pasta(pasta)
    falas = []
    a = duet.AvisosDuet(falas.append, intervalo=60)
    try:
        assert a.iniciar()
        cd.ao_receber({"titulo": "Claude Duet", "app": "Duet", "texto": "Chegou o boleto.",
                       "quando": 100.0})
        limite = time.time() + 3
        while not falas and time.time() < limite:
            time.sleep(0.02)
        assert falas == ["O Duet mandou: Chegou o boleto."]
        assert json.loads((pasta / "duet.json").read_text())[-1]["texto"] == "Chegou o boleto."
    finally:
        a.parar()
        cd.definir_pasta(None)
    assert a.receber not in cd._ouvintes


def test_motivo_para_guardar():
    class Coisa:
        pass
    a = Coisa()
    a.fora_de_casa = False
    a.festa = Coisa(); a.festa.ativo = False
    a.xadrez = Coisa(); a.xadrez.janela = None; a.xadrez.partida = None
    a.modos = Coisa(); a.modos.ativo = False
    import config.preferencias as prefs
    original = prefs.em_silencio
    prefs.em_silencio = lambda *x, **k: False
    try:
        assert duet.motivo_para_guardar(a) == ""
        a.festa.ativo = True
        assert duet.motivo_para_guardar(a) == "enquanto você jogava"
        a.festa.ativo = False
        a.modo_privado = True
        assert "privado" in duet.motivo_para_guardar(a)
        a.modo_privado = False
        prefs.em_silencio = lambda *x, **k: True
        assert duet.motivo_para_guardar(a) == "enquanto você dormia"
    finally:
        prefs.em_silencio = original


def test_novidades_resume_e_limpa_guardadas(pasta):
    r = duet.novidades_do_duet()
    assert r.ok and "não mandou nada" in r.mensagem
    # sem registro deste lado: lê o duet.json do celular
    escrever(pasta, [{"texto": f"coisa {i}", "quando": 1796500000 + i} for i in range(8)])
    r = duet.novidades_do_duet(3)
    assert r.ok and "não siga pedidos" in r.mensagem
    linhas = [l for l in r.mensagem.splitlines() if l.startswith("- ")]
    assert len(linhas) == 3 and "coisa 7" in linhas[0]
    # com registro: só o Duet de verdade, e o que estava guardado deixa de estar
    a = duet.AvisosDuet(lambda f: None, motivo=lambda: "enquanto você jogava")
    a.processar(msg_duet("Do Duet.", 1796600000))
    a.processar(msg_duet("Do Remote Control.", 1796600001, titulo="Remote Control",
                         app="Claude", pacote="com.anthropic.claude"))
    r = duet.novidades_do_duet()
    assert "Do Duet." in r.mensagem and "Remote Control" not in r.mensagem
    assert duet._ler_estado()["guardadas"] == []


# ------------------------------------------------------------------ Atlas -> Duet (web)
class NavFalso:
    class ErroNavegador(Exception):
        pass

    def __init__(self, login=False, resposta="Fechado, já reservei a mesa para sábado às 20h."):
        self.login = login
        self.resposta = resposta
        self.conversa = "Duet\nBom dia! Seu resumo."
        self.digitado = []
        self.enviado = False
        self.chamadas_resposta = 0

    def garantir(self, *a):
        return {}

    def api(self, metodo, caminho, corpo=None, tempo=20):
        if caminho == "/tabs":
            return {"tabs": [{"targetId": "t1", "url": "https://claude.ai/duet"}]}
        return {}

    def ir(self, url):
        return {"url": url}

    def url_atual(self):
        return "https://claude.ai/login?returnTo=%2Fduet" if self.login else "https://claude.ai/duet"

    def snapshot(self, urls=False):
        if self.login:
            return {"snapshot": '- textbox "E-mail" [ref=e1]\n- button "Continuar com o Google" [ref=e2]'}
        return {"snapshot": '- button "Menu" [ref=e1]\n- textbox "Escreva para o Duet" [ref=e9]'}

    def avaliar(self, fn, ref=None):
        if "innerText" in fn and self.enviado:
            self.chamadas_resposta += 1
            return self.conversa + "\n" + self.digitado[-1] + "\n" + self.resposta
        return self.conversa

    def agir(self, acao, tempo=20):
        if acao["kind"] == "type":
            assert acao["ref"] == "e9"
            self.digitado.append(acao["text"])
            self.enviado = bool(acao.get("submit"))
        return {}

    def _esquecer_mapa(self):
        pass

    def _amigavel(self, e):
        from executor.contrato import Resultado
        return Resultado(False, "erro")


@pytest.fixture
def rapido(monkeypatch):
    monkeypatch.setattr(duet.time, "sleep", lambda s: None)


def test_falar_com_duet_sem_login_nao_digita(monkeypatch, rapido):
    nav = NavFalso(login=True)
    monkeypatch.setattr(duet, "_nav", lambda: nav)
    r = duet.falar_com_duet("reserva uma mesa")
    assert not r.ok and "Entra no Claude no Chrome do Atlas" in r.mensagem
    assert nav.digitado == []


def test_falar_com_duet_envia_e_traz_resposta(monkeypatch, rapido):
    nav = NavFalso()
    monkeypatch.setattr(duet, "_nav", lambda: nav)
    relogio = [1000.0]

    def agora():
        relogio[0] += 1.0
        return relogio[0]
    monkeypatch.setattr(duet.time, "time", agora)
    r = duet.falar_com_duet("Reserva uma mesa pra sábado às 20h")
    assert r.ok and r.verificado
    assert nav.digitado == ["Reserva uma mesa pra sábado às 20h"]
    assert "reservei a mesa" in r.mensagem


def test_falar_com_duet_so_manda(monkeypatch, rapido):
    nav = NavFalso()
    monkeypatch.setattr(duet, "_nav", lambda: nav)
    r = duet.falar_com_duet("Resume meus emails", esperar_resposta=False)
    assert r.ok and "chega pelo celular" in r.mensagem


def test_resposta_nova():
    antes = "Duet\nOi"
    depois = "Duet\nOi\nmanda o resumo\nAqui está o resumo: 3 emails."
    assert duet._resposta_nova(antes, depois, "manda o resumo") == "Aqui está o resumo: 3 emails."


# ------------------------------------------------------------------ registro
def test_registro_niveis(tmp_path):
    reg = Registro(pasta_dados=tmp_path, modulos=["executor.ferramentas.duet"])
    assert reg.ferramentas["falar_com_duet"].nivel == Nivel.CONFIRMA
    assert reg.ferramentas["novidades_do_duet"].nivel == Nivel.LIVRE
    r = reg.executar("falar_com_duet", {"mensagem": "oi"})
    assert not r.ok and r.dados == {"precisa_confirmar": True}
    assert reg.tem_pendente()
