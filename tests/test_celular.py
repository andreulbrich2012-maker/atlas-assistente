"""Testes do servidor do celular (FastAPI) sem chamar API nenhuma de verdade.

Roda com:  PYTHONPATH=. python -m pytest tests/test_celular.py
O Haiku, o transcritor e a voz são falsos; os dados ficam numa pasta temporária.
"""
import io
import ipaddress
import json
import sys
import threading
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from fastapi.testclient import TestClient                      # noqa: E402

from celular import aparelhos as mod_aparelhos                 # noqa: E402
from celular.aparelhos import Aparelhos                         # noqa: E402
from celular.ferramentas import conteudo_qr                     # noqa: E402
from celular.ponte import PonteAtlas                            # noqa: E402
from celular.servidor import Eventos, criar_app, ip_permitido   # noqa: E402


class HaikuFalso:
    def __init__(self):
        self.ouvidas = []
        self.humor_da_frase = {}

    def responder(self, texto):
        self.ouvidas.append(texto)
        frase = f"Você disse {texto}."
        self.humor_da_frase[frase] = "feliz"
        yield frase


class TranscritorFalso:
    def __init__(self):
        self.recebidos = []

    def transcrever(self, wav):
        self.recebidos.append(wav)
        return "que horas são"


class VozFalsa:
    def _sintetizar(self, frase):
        return np.zeros(24000 // 2, dtype=np.int16)       # meio segundo de silêncio


def atlas_falso():
    return SimpleNamespace(estado="dormindo", trava_conversa=threading.Lock(), haiku=HaikuFalso(),
                           transcritor=TranscritorFalso(), voz=VozFalsa(), ilha=None)


@pytest.fixture
def montagem(tmp_path, monkeypatch):
    from tempo import banco
    banco.definir_pasta(tmp_path)                        # nada aponta para ~/.atlas
    atlas = atlas_falso()
    ponte = PonteAtlas(atlas)
    ap = Aparelhos(tmp_path)
    ev = Eventos()
    cliente = TestClient(criar_app(ponte, ap, ev, filtrar_ip=False))
    yield SimpleNamespace(atlas=atlas, ponte=ponte, aparelhos=ap, eventos=ev, cliente=cliente,
                          pasta=tmp_path)
    banco.definir_pasta(tmp_path)


def parear(m, nome="Galaxy"):
    codigo = m.aparelhos.gerar_codigo()
    r = m.cliente.post("/api/parear", json={"codigo": codigo, "aparelho": "celular", "nome": nome})
    assert r.status_code == 200
    return r.json()["token"]


def cab(token):
    return {"Authorization": f"Bearer {token}"}


def wav_sintetico() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(44100)
        t = np.arange(44100) / 44100
        w.writeframes((np.sin(2 * np.pi * 440 * t) * 8000).astype(np.int16).tobytes())
    return buf.getvalue()


# ---------------------------------------------------------------- testes
def test_ping_sem_token(montagem):
    assert montagem.cliente.get("/api/ping").json() == {"atlas": True, "versao": 1}


def test_parear_e_token_guardado_como_hash(montagem):
    token = parear(montagem)
    dados = json.loads((montagem.pasta / "aparelhos.json").read_text())
    assert dados[0]["nome"] == "Galaxy" and token not in json.dumps(dados)
    # o código vale uma vez só
    r = montagem.cliente.post("/api/parear", json={"codigo": "000000", "aparelho": "relogio"})
    assert r.status_code == 403


def test_codigo_errado_cinco_vezes_cancela(montagem):
    codigo = montagem.aparelhos.gerar_codigo()
    errado = "999999" if codigo != "999999" else "111111"
    for _ in range(mod_aparelhos.TENTATIVAS):
        assert montagem.aparelhos.parear(errado, "celular", "x") is None
    assert montagem.aparelhos.parear(codigo, "celular", "x") is None


def test_codigo_vencido(montagem, monkeypatch):
    codigo = montagem.aparelhos.gerar_codigo()
    montagem.aparelhos._codigo[1] = 0
    assert montagem.aparelhos.parear(codigo, "celular", "x") is None


def test_token_invalido(montagem):
    c = montagem.cliente
    assert c.get("/api/estado").status_code == 401
    assert c.get("/api/estado", headers=cab("inventado")).status_code == 401
    assert c.post("/api/texto", json={"texto": "oi"}, headers=cab("x")).status_code == 401


def test_texto_usa_o_haiku_e_devolve_audio(montagem):
    token = parear(montagem)
    r = montagem.cliente.post("/api/texto", json={"texto": "oi Atlas"}, headers=cab(token))
    assert r.status_code == 200
    j = r.json()
    assert j["ouvido"] == "oi Atlas" and j["resposta"] == "Você disse oi Atlas."
    assert j["humor"] == "feliz" and j["audio"].startswith("/api/audio/")
    mp3 = montagem.cliente.get(j["audio"], headers=cab(token))
    assert mp3.status_code == 200 and mp3.headers["content-type"] == "audio/mpeg"
    assert len(mp3.content) > 100
    assert montagem.cliente.get(j["audio"]).status_code == 401          # áudio também pede token
    assert montagem.cliente.get("/api/audio/nada.mp3", headers=cab(token)).status_code == 404


def test_falar_com_wav(montagem):
    token = parear(montagem)
    r = montagem.cliente.post("/api/falar", headers=cab(token),
                              files={"audio": ("fala.wav", wav_sintetico(), "audio/wav")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ouvido"] == "que horas são" and j["resposta"] == "Você disse que horas são."
    wav = montagem.atlas.transcritor.recebidos[0]
    with wave.open(io.BytesIO(wav)) as w:                # o ffmpeg converteu para 16 kHz mono
        assert w.getframerate() == 16000 and w.getnchannels() == 1


def test_falar_com_lixo(montagem):
    token = parear(montagem)
    r = montagem.cliente.post("/api/falar", headers=cab(token),
                              files={"audio": ("x.ogg", b"isso nao e audio" * 10, "audio/ogg")})
    assert r.status_code == 400


def test_ocupado_no_pc_responde_409(montagem):
    token = parear(montagem)
    montagem.atlas.estado = "falando"
    r = montagem.cliente.post("/api/texto", json={"texto": "oi"}, headers=cab(token))
    assert r.status_code == 409 and "PC" in r.json()["detail"]
    montagem.atlas.estado = "dormindo"
    montagem.atlas.trava_conversa.acquire()              # o microfone do PC pegou a trava
    try:
        r = montagem.cliente.post("/api/texto", json={"texto": "oi"}, headers=cab(token))
        assert r.status_code == 409
    finally:
        montagem.atlas.trava_conversa.release()
    assert montagem.atlas.haiku.ouvidas == []


def test_sim_pelo_celular_confirma_o_posso(tmp_path):
    """O 'sim' mandado pelo celular passa pelo mesmo Haiku e confirma a ação pendente."""
    from cerebro.ferramentas_haiku import HaikuComFerramentas
    from executor.contrato import Ferramenta, Nivel, Resultado
    from executor.registro import Registro
    feito = []
    reg = Registro(tmp_path, modulos=[], ferramentas=[Ferramenta(
        nome="desligar_pc", descricao="x", parametros={"type": "object", "properties": {}},
        nivel=Nivel.CONFIRMA, funcao=lambda: feito.append(1) or Resultado(True, "Desligando."))])
    reg.executar("desligar_pc", {})                       # o Haiku pediu: ficou pendente
    haiku = HaikuComFerramentas(registro=reg, cliente=object(), personalidade="Você é o Atlas.")
    haiku.ultima = __import__("time").time()
    atlas = atlas_falso()
    atlas.haiku = haiku
    ponte = PonteAtlas(atlas)
    r = ponte.conversar("sim")
    assert feito == [1] and r["resposta"] == "Desligando."


def test_estado(montagem):
    token = parear(montagem)
    j = montagem.cliente.get("/api/estado", headers=cab(token)).json()
    assert set(j) == {"estado", "humor", "tocando", "proximo_evento"}
    assert j["estado"] == "dormindo" and j["proximo_evento"] is None


def test_websocket_recebe_aviso(montagem):
    token = parear(montagem)
    with pytest.raises(Exception):
        with montagem.cliente.websocket_connect("/api/eventos?token=errado") as ws:
            ws.receive_json()
    with montagem.cliente.websocket_connect(f"/api/eventos?token={token}") as ws:
        assert ws.receive_json()["tipo"] == "estado"
        threading.Thread(target=montagem.eventos.aviso, args=("Seu timer acabou.",)).start()
        assert ws.receive_json() == {"tipo": "aviso", "texto": "Seu timer acabou."}
        montagem.eventos.publicar({"tipo": "estado", "estado": "falando"})
        assert ws.receive_json()["estado"] == "falando"
    assert montagem.eventos.conectados == 0


def test_remover_revoga(montagem):
    token = parear(montagem, nome="Relógio do usuário")
    assert montagem.cliente.get("/api/estado", headers=cab(token)).status_code == 200
    fora = montagem.aparelhos.remover("relógio do usuário")
    assert len(fora) == 1
    assert montagem.cliente.get("/api/estado", headers=cab(token)).status_code == 401


def test_filtro_de_ip():
    for ok in ("10.0.0.50", "100.64.0.7", "127.0.0.1", str(ipaddress.ip_address(0xC0A80032))):
        assert ip_permitido(ok)
    for ruim in ("8.8.8.8", "11.0.0.5", "172.17.0.1", "100.200.0.1", "testclient", None):
        assert not ip_permitido(ruim)


def test_filtro_recusa_cliente_de_fora(tmp_path):
    app = criar_app(PonteAtlas(atlas_falso()), Aparelhos(tmp_path), Eventos())
    assert TestClient(app).get("/api/ping").status_code == 403          # "testclient" não é IP
    de_casa = TestClient(app, client=("10.0.0.20", 5555))
    assert de_casa.get("/api/ping").status_code == 200


def test_conteudo_do_qr():
    texto = conteudo_qr("123456", {"lan": "http://10.0.0.5:8765",
                                   "tailscale": "http://100.64.0.7:8765"})
    assert json.loads(texto) == {"atlas": 1, "lan": "http://10.0.0.5:8765",
                                 "tailscale": "http://100.64.0.7:8765", "codigo": "123456"}


# ---------------------------------------------------------------- sessões do Claude
class SessoesFalsas:
    """Faz o papel de executor.ferramentas.claude_sessoes (o módulo de verdade é de outro agente)."""

    def __init__(self):
        self.ligadas = []
        self.sessoes = [
            {"title": "Atlas: app do celular", "lastActivityAt": "2026-12-05T10:00:00Z",
             "remoteControlUserEnabled": True, "id": "a"},
            {"title": "Projeto Mapa", "lastActivityAt": 1_796_400_000_000,
             "remoteControlUserEnabled": False, "id": "b"},
            {"title": "", "lastActivityAt": None, "id": "c"},
        ]

    def listar(self):
        return self.sessoes

    def ligar_remote(self, titulo):
        self.ligadas.append(titulo)
        if titulo == "não existe":
            return {"ok": False, "mensagem": "Não achei essa sessão."}
        return {"ok": True, "mensagem": f"Remote Control ligado em {titulo}."}


@pytest.fixture
def sessoes_falsas(monkeypatch):
    import executor.ferramentas as pacote
    falso = SessoesFalsas()
    monkeypatch.setitem(sys.modules, "executor.ferramentas.claude_sessoes", falso)
    monkeypatch.setattr(pacote, "claude_sessoes", falso, raising=False)
    return falso


def test_sessoes_pedem_token(montagem, sessoes_falsas):
    c = montagem.cliente
    assert c.get("/api/sessoes").status_code == 401
    assert c.post("/api/sessoes/remote", json={"sessao": "todas"}).status_code == 401
    assert sessoes_falsas.ligadas == []


def test_sessoes_lista_resumida(montagem, sessoes_falsas):
    token = parear(montagem)
    r = montagem.cliente.get("/api/sessoes", headers=cab(token))
    assert r.status_code == 200
    lista = r.json()["sessoes"]
    assert [s["titulo"] for s in lista] == ["Atlas: app do celular", "Projeto Mapa", "Sem título"]
    assert [s["remote"] for s in lista] == [True, False, False]
    assert lista[0]["atividade_em"] == 1_796_464_800.0           # ISO -> epoch s
    assert lista[1]["atividade_em"] == 1_796_400_000.0           # ms -> s
    assert lista[2]["atividade_em"] is None


def test_sessoes_ligar_uma(montagem, sessoes_falsas):
    token = parear(montagem)
    c = montagem.cliente
    r = c.post("/api/sessoes/remote", json={"sessao": "Projeto Mapa"}, headers=cab(token))
    assert r.json() == {"ok": True, "mensagem": "Remote Control ligado em Projeto Mapa."}
    r = c.post("/api/sessoes/remote", json={"sessao": "não existe"}, headers=cab(token))
    assert r.status_code == 200 and r.json()["ok"] is False
    assert c.post("/api/sessoes/remote", json={"sessao": "  "}, headers=cab(token)).status_code == 400


def test_sessoes_ligar_todas_so_as_desligadas(montagem, sessoes_falsas):
    token = parear(montagem)
    r = montagem.cliente.post("/api/sessoes/remote", json={"sessao": "todas"}, headers=cab(token))
    j = r.json()
    assert j["ok"] is True and len(j["resultados"]) == 2
    assert sessoes_falsas.ligadas == ["Projeto Mapa", "Sem título"]


def test_sessoes_sem_modulo_da_503(montagem, monkeypatch):
    import executor.ferramentas as pacote
    monkeypatch.delattr(pacote, "claude_sessoes", raising=False)
    monkeypatch.setitem(sys.modules, "executor.ferramentas.claude_sessoes", None)  # import falha
    token = parear(montagem)
    assert montagem.cliente.get("/api/sessoes", headers=cab(token)).status_code == 503
    r = montagem.cliente.post("/api/sessoes/remote", json={"sessao": "todas"}, headers=cab(token))
    assert r.status_code == 503


def test_sessoes_modulo_com_erro_da_502(montagem, sessoes_falsas, monkeypatch):
    def quebra():
        raise RuntimeError("claude fora do ar")
    monkeypatch.setattr(sessoes_falsas, "listar", quebra)
    token = parear(montagem)
    assert montagem.cliente.get("/api/sessoes", headers=cab(token)).status_code == 502


# ---------------------------------------------------------------- protocolos (sem o Haiku)
from executor.contrato import Ferramenta, Nivel, Resultado     # noqa: E402
from executor.registro import Registro                          # noqa: E402


class ChegadaFalsa:
    def __init__(self):
        self.estado = "em_casa"
        self.vezes = 0

    @property
    def animando(self):
        return self.estado == "chegando"

    def dormir_tela(self):
        self.estado = "noite"
        return True

    def chegar_agora(self):
        self.vezes += 1
        self.estado = "chegando"
        return True


class NucleoFalso:
    """O pedaço do nucleo/principal.py que os protocolos usam, com um registro de verdade
    (auditoria numa pasta temporária) e ferramentas falsas."""

    def __init__(self, pasta, com_festa=False, tv_tocando=True):
        self.chamadas = []
        self.falas = []
        self.estado = "dormindo"
        self.modo_conversa = False
        self.trava_aviso = threading.Lock()
        self.trava_conversa = threading.Lock()
        self.gravador = SimpleNamespace(falando=False)
        self.voz = SimpleNamespace(falar=lambda frases: self.falas.extend(frases))
        self.chegada = ChegadaFalsa()
        self.modos = SimpleNamespace(ativo=False,
                                     sair=lambda motivo: self.chamadas.append("sair_modo"))
        self.ouviu = 0
        self.ilha = None

        def f(nome, resultado):
            def funcao(**kw):
                self.chamadas.append((nome, kw))
                return resultado
            props = {"botao": {"type": "string"}} if nome == "apertar_botao_tv" else {}
            return Ferramenta(nome=nome, descricao=nome, nivel=Nivel.LIVRE, funcao=funcao,
                              parametros={"type": "object", "properties": props, "required": []})
        ferramentas = [
            f("vou_sair", Resultado(True, "Tela apagada. Responda só: 'Até mais'.")),
            f("vamos_estudar", Resultado(True, "Modo Ultron ligado: pergunte o assunto.")),
            f("o_que_ta_passando", Resultado(True, "Está no YouTube, tocando.",
                                             dados={"app": "YouTube",
                                                    "estado": "play" if tv_tocando else "pause"})),
            f("apertar_botao_tv", Resultado(True, "Apertei.")),
            f("bloquear_tela", Resultado(True, "Tela bloqueada.")),
        ]
        if com_festa:
            ferramentas.append(f("abrir_modo_festa", Resultado(True, "Festa!")))
        self.haiku = SimpleNamespace(registro=Registro(pasta, modulos=[], ferramentas=ferramentas),
                                     avisou=lambda texto: None)

    def nomes(self):
        return [c[0] if isinstance(c, tuple) else c for c in self.chamadas]

    def ouvir(self, espera=None):
        self.ouviu += 1
        self.estado = "ouvindo"

    def dormir(self):
        self.chamadas.append("dormir")
        self.estado = "dormindo"


@pytest.fixture
def protocolo(tmp_path, monkeypatch):
    """Servidor com a PonteAtlas de verdade em cima do núcleo falso; o que roda em segundo
    plano (voz, TV, bloqueio) roda na hora, para o teste ver."""
    from celular import protocolos
    import hud.chegada.ferramentas as saida
    monkeypatch.setattr(protocolos, "_em_fundo", lambda funcao, nome: funcao())
    pausados = []
    monkeypatch.setattr(saida, "pausar_midia", lambda: pausados.append(True))

    def montar(**kw):
        nucleo = NucleoFalso(tmp_path, **kw)
        ap = Aparelhos(tmp_path)
        cliente = TestClient(criar_app(PonteAtlas(nucleo), ap, Eventos(), filtrar_ip=False))
        r = cliente.post("/api/parear", json={"codigo": ap.gerar_codigo(), "aparelho": "relogio",
                                              "nome": "Watch7"})
        return SimpleNamespace(nucleo=nucleo, cliente=cliente, cab=cab(r.json()["token"]),
                               pausados=pausados)
    return montar


def rodar(m, nome):
    return m.cliente.post("/api/protocolo", json={"nome": nome}, headers=m.cab)


def test_protocolos_lista_os_cinco(protocolo):
    m = protocolo()
    assert m.cliente.get("/api/protocolos").status_code == 401
    lista = m.cliente.get("/api/protocolos", headers=m.cab).json()["protocolos"]
    assert [p["nome"] for p in lista] == ["cheguei", "sair", "dormir", "festa", "ultron", "privado"]
    assert all(p["titulo"] and p["emoji"] and p["descricao"] for p in lista)


def test_protocolo_pede_token_e_nome_conhecido(protocolo):
    m = protocolo()
    assert m.cliente.post("/api/protocolo", json={"nome": "sair"}).status_code == 401
    assert rodar(m, "explodir").status_code == 404
    assert m.nucleo.chamadas == []


def test_protocolo_cheguei_roda_a_chegada_sem_palmas(protocolo):
    m = protocolo()
    r = rodar(m, "cheguei").json()
    assert r["ok"] is True and r["nome"] == "cheguei" and r["humor"] == "muito_feliz"
    assert m.nucleo.chegada.vezes == 1 and m.nucleo.chegada.animando
    r = rodar(m, "Cheguei").json()                   # de novo durante a animação: não repete
    assert r["ok"] is True and m.nucleo.chegada.vezes == 1


def test_protocolo_sair_usa_vou_sair_e_fala(protocolo):
    m = protocolo()
    r = rodar(m, "sair").json()
    assert r["ok"] is True and "palmas" in r["mensagem"]
    assert m.nucleo.nomes() == ["vou_sair"]
    assert m.nucleo.falas == ["Até mais. Bate três palmas quando voltar."]
    assert m.nucleo.ouviu == 0
    auditoria = m.nucleo.haiku.registro.ultimas_auditorias(5)
    assert auditoria[0]["ferramenta"] == "vou_sair" and auditoria[0]["confirmado"] == 1


def test_protocolo_dormir_pausa_tudo_fala_e_apaga_as_telas(protocolo):
    m = protocolo()
    m.nucleo.estado = "ouvindo"
    m.nucleo.modos.ativo = True
    r = rodar(m, "dormir").json()
    assert r == {"ok": True, "mensagem": "Boa noite! Apagando tudo.", "humor": "dormindo",
                 "nome": "dormir"}
    assert m.pausados == [True]
    assert m.nucleo.nomes() == ["o_que_ta_passando", "apertar_botao_tv", "sair_modo", "dormir"]
    assert m.nucleo.chegada.estado == "noite"         # tela preta do Atlas, não o bloqueio do GNOME
    assert m.nucleo.chamadas[1] == ("apertar_botao_tv", {"botao": "Play"})
    assert m.nucleo.falas and m.nucleo.falas[0].startswith("Boa noite")
    assert m.nucleo.estado == "dormindo" and m.nucleo.ouviu == 0


def test_protocolo_dormir_nao_aperta_play_com_a_tv_pausada(protocolo):
    m = protocolo(tv_tocando=False)
    rodar(m, "dormir")
    assert "apertar_botao_tv" not in m.nucleo.nomes()


def test_protocolo_festa_ainda_nao_pronto(protocolo):
    m = protocolo()
    r = rodar(m, "festa").json()
    assert r["ok"] is False and "ainda não está pronto" in r["mensagem"]


def test_protocolo_festa_chama_a_ferramenta_quando_existe(protocolo):
    m = protocolo(com_festa=True)
    r = rodar(m, "festa").json()
    assert r["ok"] is True and m.nucleo.nomes() == ["abrir_modo_festa"]


def test_protocolo_ultron_liga_estudo_e_abre_o_ouvido(protocolo):
    m = protocolo()
    r = rodar(m, "ultron").json()
    assert r["ok"] is True and m.nucleo.nomes() == ["vamos_estudar"]
    assert m.nucleo.falas == ["Modo Ultron ligado. O que vamos estudar?"]
    assert m.nucleo.ouviu == 1


def test_protocolo_com_erro_no_pc_da_502(protocolo, monkeypatch):
    from celular import protocolos
    m = protocolo()

    def quebra(atlas):
        raise RuntimeError("deu ruim")
    monkeypatch.setitem(protocolos.ACOES, "sair", quebra)
    assert rodar(m, "sair").status_code == 502


def test_chegar_agora_sem_vou_sair(monkeypatch):
    """O gancho novo do ControleChegada: começa a animação mesmo estando em casa."""
    pytest.importorskip("PySide6")
    from hud.chegada import controle as mod
    c = mod.ControleChegada.__new__(mod.ControleChegada)    # sem Qt: só a máquina de estados
    c.estado, c.saiu_em, c._trava = "em_casa", 123.0, threading.Lock()
    preparados = []
    monkeypatch.setattr(mod.threading, "Thread", lambda target, args, **kw: SimpleNamespace(
        start=lambda: preparados.append(args)))
    assert c.chegar_agora() is True
    assert c.estado == "chegando" and c.saiu_em is None and len(preparados) == 1
    assert c.chegar_agora() is False                        # já está chegando


# ---------------------------------------------------------------- notificações do celular
def _notif(**kw):
    import time
    base = {"app": "WhatsApp", "pacote": "com.whatsapp", "titulo": "Mãe", "texto": "Vem jantar?",
            "quando": time.time() - 120, "sensivel": False}
    base.update(kw)
    return base


def test_notificacoes_pedem_token(montagem):
    r = montagem.cliente.post("/api/notificacoes", json={"notificacoes": [_notif()]})
    assert r.status_code == 401
    assert len(montagem.cliente.app.state.notificacoes) == 0


def test_notificacoes_guardadas_so_na_memoria(montagem):
    token = parear(montagem)
    r = montagem.cliente.post("/api/notificacoes",
                              json={"notificacoes": [_notif(), _notif(titulo="Pai", quando=None)]},
                              headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json() == {"ok": True, "guardadas": 2}
    caixa = montagem.cliente.app.state.notificacoes
    assert [n["titulo"] for n in caixa.listar()] == ["Pai", "Mãe"]      # mais nova primeiro
    # nada no disco: a pasta de dados não ganhou arquivo de notificação
    assert not [p for p in montagem.pasta.rglob("*") if "notific" in p.name.lower()]


def test_notificacoes_demais_de_uma_vez(montagem):
    token = parear(montagem)
    r = montagem.cliente.post("/api/notificacoes", json={"notificacoes": [_notif()] * 51},
                              headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 413


def test_notificacoes_guardam_so_as_ultimas_50():
    import time
    from celular.notificacoes import CaixaNotificacoes
    caixa = CaixaNotificacoes()
    agora = time.time()
    caixa.guardar([_notif(titulo=f"P{i}", quando=agora - 1000 + i) for i in range(70)])
    lista = caixa.listar()
    assert len(lista) == 50
    assert lista[0]["titulo"] == "P69" and lista[-1]["titulo"] == "P20"


def test_notificacoes_sensiveis_perdem_o_conteudo():
    from celular.notificacoes import CaixaNotificacoes, resumir
    caixa = CaixaNotificacoes()
    caixa.guardar([
        _notif(app="Nubank", pacote="com.nu.production", titulo="Compra", texto="R$ 30 na padaria"),
        _notif(app="Mensagens", pacote="com.samsung.android.messaging", titulo="Banco",
               texto="Seu código é 482913"),
        _notif(app="Gmail", pacote="com.google.android.gm", titulo="Conta", texto="Sua senha mudou"),
        _notif(app="App X", pacote="com.qualquer", sensivel=True, titulo="oi", texto="oi"),
        _notif(app="SMS", pacote="com.android.mms", titulo="Uber", texto="OTP 9981"),
    ])
    for n in caixa.listar():
        assert n["sensivel"] and n["titulo"] == "" and n["texto"] == ""
    texto = resumir(caixa.listar())
    assert "chegou uma notificação do Nubank" in texto
    for segredo in ("482913", "padaria", "senha", "9981", "Compra"):
        assert segredo not in texto


def test_ferramenta_le_e_filtra_por_app(montagem, monkeypatch):
    from celular import notificacoes, servidor
    caixa = montagem.cliente.app.state.notificacoes
    monkeypatch.setattr(servidor, "servidor_atual", lambda: SimpleNamespace(notificacoes=caixa))
    vazio = notificacoes.notificacoes_do_celular()
    assert vazio.ok and "nenhuma" in vazio.mensagem
    caixa.guardar([_notif(), _notif(app="Gmail", pacote="com.google.android.gm", titulo="Loja",
                                     texto="Seu pedido saiu")])
    r = notificacoes.notificacoes_do_celular()
    assert r.ok and "2 notificações" in r.mensagem and "Mãe" in r.mensagem and "Loja" in r.mensagem
    so_zap = notificacoes.notificacoes_do_celular(app="whatsapp")
    assert "Mãe: Vem jantar?" in so_zap.mensagem and "Loja" not in so_zap.mensagem
    assert "nenhuma notificação do Telegram" in notificacoes.notificacoes_do_celular(app="Telegram").mensagem


def test_ferramenta_sem_servidor(monkeypatch):
    from celular import notificacoes, servidor
    monkeypatch.setattr(servidor, "servidor_atual", lambda: None)
    assert not notificacoes.notificacoes_do_celular().ok


def test_ferramenta_registrada_e_livre(tmp_path):
    from executor.contrato import Nivel
    from executor.registro import MODULOS, Registro
    from celular.notificacoes import FERRAMENTAS
    assert "celular.notificacoes" not in MODULOS          # quem registra é o plugin "celular"
    f = {f.nome: f for f in FERRAMENTAS}["notificacoes_do_celular"]
    assert f.nivel == Nivel.LIVRE and f.parametros["required"] == []
    reg = Registro(pasta_dados=tmp_path, modulos=["celular.notificacoes"])
    assert "notificacoes_do_celular" in [t["name"] for t in reg.para_api()]


@pytest.fixture
def duet_pasta(tmp_path):
    from celular import duet
    duet.definir_pasta(tmp_path)
    antigos = list(duet._ouvintes)
    duet._ouvintes.clear()
    yield duet
    duet._ouvintes[:] = antigos
    duet.definir_pasta(None)


def test_duet_anuncia_na_hora_e_guarda_em_disco(montagem, duet_pasta):
    recebidas = []
    duet_pasta.ouvir(recebidas.append)
    token = parear(montagem)
    longo = "Amanhã às 1830 tem dentista; leve o documento. " + "Mais um detalhe. " * 20
    r = montagem.cliente.post("/api/notificacoes", json={"notificacoes": [
        _notif(app="Claude", pacote="com.anthropic.claude", titulo="Duet", texto=longo,
               origem="duet", prioridade=True),
        _notif(),                                             # comum: ninguém anuncia
    ]}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert len(recebidas) == 1
    m = recebidas[0]
    assert m["texto"] == " ".join(longo.split()) and m["prioridade"] and m["origem"] == "duet"
    salvo = json.loads((duet_pasta.arquivo()).read_text(encoding="utf-8"))
    assert salvo == [{"texto": m["texto"], "quando": m["quando"]}]   # só texto e hora


def test_duet_reconhecido_pelo_pacote_mesmo_sem_marca(duet_pasta):
    from celular.notificacoes import CaixaNotificacoes
    recebidas = []
    duet_pasta.ouvir(recebidas.append)
    CaixaNotificacoes().guardar([_notif(app="Claude", pacote="com.anthropic.claude",
                                        titulo="Duet", texto="Sua reunião começa em 10 min")])
    assert [m["texto"] for m in recebidas] == ["Sua reunião começa em 10 min"]


def test_duet_com_codigo_esconde_o_conteudo(duet_pasta):
    from celular.notificacoes import CaixaNotificacoes
    recebidas = []
    duet_pasta.ouvir(recebidas.append)
    CaixaNotificacoes().guardar([_notif(pacote="com.anthropic.claude", origem="duet",
                                        texto="Seu código de verificação é 482913")])
    assert "482913" not in recebidas[0]["texto"] and "código ou senha" in recebidas[0]["texto"]
    assert "482913" not in duet_pasta.arquivo().read_text(encoding="utf-8")


def test_duet_guarda_so_as_ultimas_30_e_ouvinte_com_erro_nao_quebra(duet_pasta):
    def quebrado(_m):
        raise RuntimeError("falhou")
    recebidas = []
    duet_pasta.ouvir(quebrado)
    duet_pasta.ouvir(recebidas.append)
    for i in range(35):
        duet_pasta.ao_receber({"texto": f"msg {i}", "quando": 1000 + i})
    lista = duet_pasta.ultimas()
    assert len(lista) == 30 and lista[0]["texto"] == "msg 5" and lista[-1]["texto"] == "msg 34"
    assert len(recebidas) == 35
    duet_pasta.parar_de_ouvir(recebidas.append)
    duet_pasta.ao_receber({"texto": "depois", "quando": 2000})
    assert len(recebidas) == 35


def test_notificacao_com_hora_maluca_usa_a_hora_que_chegou():
    from celular.notificacoes import limpar
    n = limpar(_notif(quando=9e12), agora=1000.0)
    assert n["quando"] == 1000.0
    assert limpar({"titulo": "sem app"}) is None


def test_palmas_na_tela_da_noite_rodam_a_chegada():
    from hud.chegada.controle import ControleChegada
    c = ControleChegada.__new__(ControleChegada)
    import threading
    c._trava = threading.Lock()
    c.estado = "em_casa"
    c._sinal_sair = type("S", (), {"emit": lambda self: None})()
    c._sinal_fechar = type("S", (), {"emit": lambda self: None})()
    assert c.dormir_tela() is True
    assert c.de_noite and c.fora_de_casa and not c.esperando_palmas
    c.chegar = lambda dados=None: setattr(c, "estado", "chegando") or True
    assert c.acordar_da_noite() is True and c.estado == "chegando"   # palmas: animação


def test_protocolo_dormir_termina_dormindo_mesmo_depois_de_falar(protocolo):
    """Só dormindo o núcleo conta as palmas: depois do boa noite não pode ficar 'falando'."""
    m = protocolo()
    m.nucleo.estado = "dormindo"
    from celular import protocolos
    m.nucleo.voz = type("V", (), {"falar": lambda self, f: setattr(m.nucleo, "estado", "falando")})()
    protocolos.falar(m.nucleo, "Boa noite.")
    assert m.nucleo.estado == "dormindo"


def test_cheguei_na_tela_da_noite_roda_a_chegada(protocolo):
    m = protocolo()
    c = m.nucleo.chegada
    c.estado = "noite"
    c.de_noite = True
    c.acordar_da_noite = lambda: setattr(c, "estado", "chegando") or True
    r = rodar(m, "cheguei").json()
    assert r["ok"] is True and c.estado == "chegando"
