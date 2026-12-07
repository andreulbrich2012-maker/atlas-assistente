"""Pacote Streamer (plugins/exemplos/streamer): OBS pelo WebSocket v5 (falso) e chat da Twitch."""
import json

import pytest

from _pacotes_trabalho import ligar, manifesto


class ObsFalso:
    """Faz o papel do servidor obs-websocket v5, inclusive a conferência da senha."""

    def __init__(self, auth_de, senha=None):
        self.auth_de = auth_de
        self.senha = senha
        self.saida = []
        self.pedidos = []
        self.fechado = False
        self.cena = "Jogo"
        self.live = False
        self.gravando = False
        self.mudos = {"Mic/Aux": False, "Áudio do PC": False, "Música": False}
        hello = {"obsWebSocketVersion": "5.5.0", "rpcVersion": 1}
        if senha:
            hello["authentication"] = {"challenge": "desafio", "salt": "sal"}
        self.saida.append({"op": 0, "d": hello})

    def send(self, texto):
        m = json.loads(texto)
        d = m["d"]
        if m["op"] == 1:
            if self.senha and d.get("authentication") != self.auth_de(self.senha, "sal", "desafio"):
                self.saida.append(None)                       # fecha a conexão (4009)
                return
            self.saida.append({"op": 2, "d": {"negotiatedRpcVersion": 1}})
            return
        tipo, dados = d["requestType"], d.get("requestData", {})
        self.pedidos.append((tipo, dados))
        ok, resp = True, {}
        if tipo == "GetStreamStatus":
            resp = {"outputActive": self.live, "outputTimecode": "01:23:45.000" if self.live else "00:00:00.000"}
        elif tipo == "GetRecordStatus":
            resp = {"outputActive": self.gravando, "outputPaused": False, "outputTimecode": "00:05:00.000"}
        elif tipo == "GetSceneList":
            resp = {"currentProgramSceneName": self.cena,
                    "scenes": [{"sceneName": "Já volto", "sceneIndex": 0},
                               {"sceneName": "Só câmera", "sceneIndex": 1},
                               {"sceneName": "Jogo", "sceneIndex": 2}]}
        elif tipo == "SetCurrentProgramScene":
            self.cena = dados["sceneName"]
        elif tipo == "GetInputList":
            resp = {"inputs": [{"inputName": n} for n in self.mudos]}
        elif tipo == "GetSpecialInputs":
            resp = {"desktop1": "Áudio do PC", "mic1": "Mic/Aux"}
        elif tipo == "SetInputMute":
            self.mudos[dados["inputName"]] = dados["inputMuted"]
        elif tipo == "ToggleInputMute":
            self.mudos[dados["inputName"]] = not self.mudos[dados["inputName"]]
            resp = {"inputMuted": self.mudos[dados["inputName"]]}
        elif tipo == "StartRecord":
            self.gravando = True
        elif tipo == "StopRecord":
            self.gravando = False
            resp = {"outputPath": "/home/x/Videos/gravacao.mkv"}
        elif tipo == "StartStream":
            self.live = True
        elif tipo == "StopStream":
            self.live = False
        else:
            ok = False
        self.saida.append({"op": 5, "d": {"eventType": "Qualquer"}})     # evento no meio
        self.saida.append({"op": 7, "d": {"requestType": tipo, "requestId": d["requestId"],
                                          "requestStatus": {"result": ok, "code": 100 if ok else 204},
                                          "responseData": resp}})

    def recv(self, timeout=None):
        if not self.saida:
            raise TimeoutError
        m = self.saida.pop(0)
        if m is None:
            raise ConnectionError("fechou")
        return json.dumps(m)

    def close(self):
        self.fechado = True


@pytest.fixture
def amb(tmp_path, monkeypatch):
    yield from ligar("streamer", tmp_path, monkeypatch)


@pytest.fixture
def obs(amb, monkeypatch):
    estado = {"obs": None, "urls": []}

    def abrir(url):
        estado["urls"].append(url)
        estado["obs"] = ObsFalso(amb.m.resposta_auth, senha=estado.get("senha"))
        estado["obs"].cena = estado.get("cena", "Jogo")
        estado["obs"].live = estado.get("live", False)
        estado["obs"].gravando = estado.get("gravando", False)
        estado["obs"].mudos = estado.setdefault("mudos", {"Mic/Aux": False, "Áudio do PC": False, "Música": False})
        return estado["obs"]

    monkeypatch.setattr(amb.m, "abrir_obs", abrir)
    return estado


def test_manifesto():
    info = manifesto("streamer")
    assert info.para == ["streamer"] and info.exemplos and not info.obrigatorio
    assert set(info.permissoes) == {"internet", "controlar_pc"}
    login = next(c for c in info.configuracoes if c["chave"] == "senha_obs")
    assert login["tipo"] == "login" and login["servico"] == "obs" and login["token"] is True


def test_autenticacao_v5(amb):
    import base64
    import hashlib
    segredo = base64.b64encode(hashlib.sha256(b"senhasal").digest()).decode()
    esperado = base64.b64encode(hashlib.sha256((segredo + "desafio").encode()).digest()).decode()
    assert amb.m.resposta_auth("senha", "sal", "desafio") == esperado


def test_status_com_senha_e_url(amb, obs):
    obs["senha"] = "segredo"
    obs["live"] = True
    amb.m.plugin._contexto.token = lambda s: "segredo" if s == "obs" else None
    r = amb.rodar("streamer_status")
    assert r.ok and r.dados == {"ao_vivo": True, "gravando": False, "cena": "Jogo"}
    assert "Ao vivo há 1 hora e 23 minutos" in r.mensagem and "sem gravar" in r.mensagem
    assert obs["urls"] == ["ws://localhost:4455"] and obs["obs"].fechado
    amb.m.plugin._contexto.configuracoes.update({"endereco": "10.0.0.5", "porta": 4460})
    amb.rodar("streamer_status")
    assert obs["urls"][-1] == "ws://10.0.0.5:4460"


def test_senha_faltando_ou_errada(amb, obs):
    obs["senha"] = "segredo"
    r = amb.rodar("streamer_status")
    assert not r.ok and "pede senha" in r.mensagem
    amb.m.plugin._contexto.token = lambda s: "errada"
    r = amb.rodar("streamer_status")
    assert not r.ok and "recusou a senha" in r.mensagem and "errada" not in r.mensagem


def test_obs_desligado(amb, monkeypatch):
    def recusa(url):
        raise ConnectionRefusedError
    monkeypatch.setattr(amb.m, "abrir_obs", recusa)
    for f, kw in [("streamer_status", {}), ("streamer_cena", {"cena": "jogo"}),
                  ("streamer_live", {"acao": "comecar"})]:
        r = amb.rodar(f, **kw)
        assert not r.ok and "Não consegui falar com o OBS" in r.mensagem


def test_cenas_e_trocar(amb, obs):
    r = amb.rodar("streamer_cenas")
    assert r.dados["cenas"] == ["Jogo", "Só câmera", "Já volto"] and "No ar: Jogo" in r.mensagem
    r = amb.rodar("streamer_cena", cena="so camera")
    assert r.ok and r.dados["cena"] == "Só câmera"
    assert ("SetCurrentProgramScene", {"sceneName": "Só câmera"}) in obs["obs"].pedidos
    assert "já está no ar" in amb.rodar("streamer_cena", cena="jogo").mensagem
    assert not amb.rodar("streamer_cena", cena="pescaria").ok


def test_audio_mutar_desmutar_e_alternar(amb, obs):
    r = amb.rodar("streamer_audio", fonte="microfone", mutar=True)
    assert r.dados == {"fonte": "Mic/Aux", "mudo": True} and obs["mudos"]["Mic/Aux"] is True
    r = amb.rodar("streamer_audio", fonte="áudio do PC")
    assert r.dados == {"fonte": "Áudio do PC", "mudo": True}
    r = amb.rodar("streamer_audio", fonte="musica", mutar=False)
    assert "Música com som" in r.mensagem
    assert not amb.rodar("streamer_audio", fonte="xilofone").ok


def test_gravacao_e_live(amb, obs):
    assert amb.rodar("streamer_gravacao", acao="comecar").mensagem == "Gravando."
    obs["gravando"] = True
    assert "Já está" in amb.rodar("streamer_gravacao", acao="comecar").mensagem
    r = amb.rodar("streamer_gravacao", acao="parar")
    assert r.dados["arquivo"].endswith(".mkv") and any("gravacao.mkv" in t for t in amb.ilha)
    assert next(f for f in amb.m.plugin.ferramentas if f.nome == "streamer_live").nivel == "confirma"
    assert "começando" in amb.rodar("streamer_live", acao="comecar").mensagem
    assert ("StartStream", {}) in obs["obs"].pedidos
    assert "não está ao vivo" in amb.rodar("streamer_live", acao="parar").mensagem
    assert not amb.rodar("streamer_live", acao="talvez").ok


def test_chat_sem_canal(amb):
    assert "Configurar" in amb.rodar("streamer_chat").mensagem


def test_chat_processa_linhas_e_alerta(amb, monkeypatch):
    amb.m.plugin._contexto.configuracoes["palavras_alerta"] = "atlas, pergunta"
    c = amb.m.Chat()
    assert c.processar_linha("PING :tmi.twitch.tv") == "PONG :tmi.twitch.tv\r\n"
    c.processar_linha(":ana!ana@ana.tmi.twitch.tv PRIVMSG #canal :oi pessoal")
    c.processar_linha("@badge=1 :beto!beto@beto.tmi.twitch.tv PRIVMSG #canal :Atlas, que jogo é esse?")
    c.processar_linha(":tmi.twitch.tv 001 justinfan12345 :Welcome")
    assert [m["nick"] for m in c.mensagens] == ["ana", "beto"]
    assert amb.ilha == ["💬 beto: Atlas, que jogo é esse?"]


class SocketFalso:
    def __init__(self, dados):
        self.dados = list(dados)
        self.enviado = b""

    def sendall(self, x):
        self.enviado += x

    def recv(self, n):
        return self.dados.pop(0) if self.dados else b""

    def close(self):
        pass


def test_chat_thread_conecta_anonimo_e_le(amb, monkeypatch):
    socks = []

    def abrir(endereco, tempo):
        assert endereco == ("irc.chat.twitch.tv", 6667)
        s = SocketFalso([b":ana!ana@x PRIVMSG #meucanal :primeira\r\n:bia!bia@x PRIVMSG #meu",
                         b"canal :segunda\r\nPING :tmi.twitch.tv\r\n"])
        socks.append(s)
        return s

    monkeypatch.setattr(amb.m, "abrir_socket", abrir)
    amb.m.plugin._contexto.configuracoes["canal_twitch"] = "https://www.twitch.tv/MeuCanal"
    amb.rodar("streamer_chat")
    import time
    for _ in range(100):
        if len(amb.m.chat.mensagens) >= 2:
            break
        time.sleep(0.02)
    amb.m.chat.parar()
    assert b"NICK justinfan12345\r\nJOIN #meucanal\r\n" in socks[0].enviado
    assert b"PONG :tmi.twitch.tv" in socks[0].enviado
    assert [m["texto"] for m in amb.m.chat.mensagens] == ["primeira", "segunda"]
    amb.m.chat.parar()


def test_chat_sem_rede_responde_educado(amb, monkeypatch):
    def sem_rede(endereco, tempo):
        raise OSError("sem rede")
    monkeypatch.setattr(amb.m, "abrir_socket", sem_rede)
    amb.m.plugin._contexto.configuracoes["canal_twitch"] = "meucanal"
    r = amb.rodar("streamer_chat")
    amb.m.chat.parar()
    assert r.ok and "conectando" in r.mensagem
    amb.m.plugin._contexto.configuracoes["canal_twitch"] = "nome com espaço!"
    assert not amb.rodar("streamer_chat").ok
