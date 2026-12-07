"""Modo privado (microfone mudo): ouvido/privado.py e o que o núcleo faz com ele.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_privado.py
Sem microfone, sem som e sem rede: o núcleo é montado aos pedaços com peças falsas.
"""
import os
import queue
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest

from ouvido import privado


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("frase", ["Atlas, para de ouvir", "modo privado", "Para de me ouvir.",
                                   "liga o modo privado", "pode parar de escutar?",
                                   "desliga o microfone", "fica surdo um pouco"])
def test_pedidos(frase):
    assert privado.e_pedido(frase)


@pytest.mark.parametrize("frase", ["para", "o que é o modo privado?", "toca uma música",
                                   "para o timer", "",
                                   "me conta uma história bem comprida sobre o modo privado de hoje"])
def test_nao_pedidos(frase):
    assert not privado.e_pedido(frase)


# ------------------------------------------------------------------ controle
def test_controle_entrar_sair_e_lembrete():
    eventos = []
    c = privado.ControlePrivado(ao_entrar=lambda m: eventos.append(("entrou", m)),
                                ao_sair=lambda m: eventos.append(("saiu", m)),
                                ao_lembrar=lambda h: eventos.append(("lembrete", h)),
                                lembrete=0.05)
    assert c.entrar("atalho")
    assert not c.entrar("atalho")          # já estava
    time.sleep(0.18)
    lembretes = [e for e in eventos if e[0] == "lembrete"]
    assert lembretes[:2] == [("lembrete", 1), ("lembrete", 2)]   # de hora em hora (aqui, 50 ms)
    assert c.sair("tecla Home")
    n = len(eventos)
    time.sleep(0.12)
    assert len(eventos) == n                # saiu: lembrete cancelado
    assert eventos[0] == ("entrou", "atalho") and ("saiu", "tecla Home") in eventos
    assert c.alternar("celular") is True and c.alternar("celular") is False


def test_ferramenta():
    c = privado.ControlePrivado(lembrete=0)
    privado.ligar_controle(c)
    try:
        r = privado.modo_privado(True)
        assert r.ok and c.ligado and "Parei de ouvir" in r.mensagem
        assert privado.modo_privado(True).mensagem.startswith("Já estou")
        r = privado.modo_privado(False)
        assert r.ok and not c.ligado
    finally:
        privado.ligar_controle(None)
    assert not privado.modo_privado(True).ok


# ------------------------------------------------------------------ núcleo (peças falsas)
class Gravador:
    def __init__(self):
        self.ouvindo = False
        self.falando = False

    def comecar(self):
        self.ouvindo = True

    def processar(self, bloco):
        return "esperando"


class Detector:
    def __init__(self, acerta=False):
        self.acerta = acerta
        self.vistos = 0

    def processar(self, bloco):
        self.vistos += 1
        return self.acerta

    def limpar(self):
        pass

    def medir_fundo(self, bloco):
        pass


class Ilha:
    def __init__(self):
        self.chamadas = []

    def __getattr__(self, nome):
        return lambda *a, **k: self.chamadas.append((nome, a))


class Stream:
    abertos = []

    def __init__(self, **k):
        self.fechado = False
        Stream.abertos.append(self)

    def start(self):
        pass

    def abort(self):
        pass

    def close(self):
        self.fechado = True


class Nada:
    ativo = False
    ligado = False

    def __getattr__(self, nome):
        return lambda *a, **k: None


@pytest.fixture
def atlas(monkeypatch):
    from nucleo import principal
    monkeypatch.setattr(principal.sd, "InputStream", Stream)
    sons = []
    monkeypatch.setattr(principal.sons, "tocar", lambda s: sons.append(s))
    a = principal.Atlas.__new__(principal.Atlas)
    a.orbe = Nada()
    a.ilha = Ilha()
    a.estado = "dormindo"
    a.audio = queue.Queue()
    a.palavra = Detector(acerta=True)       # "Ei, Atlas" dito o tempo todo
    a.palmas = Detector(acerta=True)
    a.corte = Detector(acerta=True)
    a.gravador = Gravador()
    a.modos = Nada()
    a.modos.modo = Nada()
    a.festa = Nada()
    a.chegada = Nada()
    a.chegada.fora_de_casa = False
    a.chegada.animando = False
    a.chegada.esperando_palmas = True
    a.celular = None
    a.haiku = Nada()
    a.haiku.para_arquivar = lambda: []
    a.voz = Nada()
    a.palavra_ligada = True
    a.alarme_tocando = None
    a.evento_tocando = None
    a._texto_alarme = ""
    a.espera_extra = None
    a.ignorar_ate = 0.0
    a.interrompido = False
    a.pedido_acordar = threading.Event()
    a.microfone_livre = threading.Event()
    a.microfone_livre.set()
    a.trava_microfone = threading.Lock()
    a.stream = Stream()
    a.privado = privado.ControlePrivado(ao_entrar=a._entrou_privado, ao_sair=a._saiu_privado,
                                        ao_lembrar=a._lembrete_privado, lembrete=0)
    a.sons = sons
    return a


BLOCO = np.zeros(1280, dtype=np.int16)


def test_mudo_nao_processa_microfone(atlas):
    stream = atlas.stream
    atlas._comando("privado")                       # Super+Shift+M
    assert atlas.mudo and atlas.estado == "mudo"
    assert stream.fechado and atlas.stream is None  # soltou o microfone
    assert ("estado", ("mudo",)) in atlas.ilha.chamadas
    atlas._microfone(np.ones((1280, 1), dtype=np.int16), 1280, None, None)
    assert atlas.audio.empty()                      # o que chegar é jogado fora
    atlas._processar(BLOCO)                         # nem palavra, nem palmas, nem corte
    assert atlas.palavra.vistos == atlas.palmas.vistos == atlas.corte.vistos == 0
    assert atlas.estado == "mudo" and not atlas.gravador.ouvindo


def test_depois_de_falar_volta_a_ficar_mudo(atlas):
    atlas.estado = "falando"                        # pediu pela voz: entra no meio da resposta
    atlas.privado.entrar("voz")
    assert atlas.estado == "falando"                # termina de falar...
    atlas.ouvir(espera=5)                           # ...e o "continua ouvindo" vira mudo
    assert atlas.estado == "mudo" and not atlas.gravador.ouvindo
    atlas.dormir()
    assert atlas.estado == "mudo"
    atlas.acordar("Ei, Atlas")
    assert atlas.estado == "mudo"


def test_home_sai_e_acorda(atlas):
    atlas._comando("privado")
    atlas._comando("acordar")                       # tecla Home
    assert not atlas.mudo and atlas.microfone_livre.is_set()
    assert atlas.estado == "dormindo" and atlas.pedido_acordar.is_set()
    for _ in range(50):                             # religou o microfone (em outra thread)
        if atlas.stream is not None:
            break
        time.sleep(0.01)
    assert isinstance(atlas.stream, Stream) and not atlas.stream.fechado
    atlas._processar(BLOCO)                         # o bloco seguinte acorda de verdade
    assert atlas.estado == "ouvindo"


def test_atalho_alterna_e_voz_nao_tira(atlas):
    atlas._comando("privado")
    assert atlas.mudo
    atlas._processar(BLOCO)                         # "Ei, Atlas" não acorda nem tira do mudo
    assert atlas.mudo
    atlas._comando("privado")
    assert not atlas.mudo and atlas.estado == "dormindo"


def test_despertador_mudo_para_no_clique(atlas, monkeypatch):
    from nucleo import principal
    monkeypatch.setattr(principal.tempo_som, "tocar", lambda d: None)
    monkeypatch.setattr(principal.tempo_som, "tocando", lambda: True)
    monkeypatch.setattr(principal.tempo_som, "parar", lambda: None)
    atlas._comando("privado")
    atlas.tocar_alarme("Hora de acordar", "alarme")
    assert atlas.alarme_tocando == "botao"          # sem palmas: clique na ilha ou Home
    assert ("alarme", ("Hora de acordar", False)) in atlas.ilha.chamadas
    atlas._comando("acordar")                       # Home para o alarme e sai do mudo
    assert atlas.alarme_tocando is None and not atlas.mudo


def test_despertador_tocando_ao_entrar_vira_botao(atlas):
    atlas.alarme_tocando = "palmas"
    atlas._texto_alarme = "Bom dia"
    atlas._comando("privado")
    assert atlas.alarme_tocando == "botao"
    assert ("alarme", ("Bom dia", False)) in atlas.ilha.chamadas


def test_lembrete_so_na_ilha(atlas):
    atlas._lembrete_privado(1)
    nomes = [n for n, _ in atlas.ilha.chamadas]
    assert "acao" in nomes and "amizade" in nomes
    assert any("Ainda estou no modo privado" in str(a) for _, a in atlas.ilha.chamadas)


def test_celular_protocolo_privado(atlas):
    from celular import protocolos
    r = protocolos.executar(atlas, "privado")
    assert r["ok"] and atlas.mudo
    r = protocolos.executar(atlas, "privado")
    assert r["ok"] and not atlas.mudo


def test_ilha_conhece_o_estado_mudo():
    from nucleo import principal
    from hud.ilha import janela
    principal._ilha_conhece_mudo()
    assert "modo privado" in janela.TEXTO_ESTADO["mudo"].lower()
    assert janela.ROSTO_ESTADO["mudo"]


def test_atalho_gnome(monkeypatch):
    from ouvido import atalho
    from plataforma.linux import atalhos as gnome
    chamadas = []

    def gs(*args):
        chamadas.append(args)
        return "['/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/atlas/']" \
            if args[:2] == ("get", gnome.ESQUEMA) else ""
    monkeypatch.setattr(gnome, "_gs", gs)
    atalho.instalar_atalhos()
    lista = [a for a in chamadas if a[:3] == ("set", gnome.ESQUEMA, "custom-keybindings")]
    assert lista and gnome.CAMINHO_PRIVADO in lista[0][3] and gnome.CAMINHO in lista[0][3]
    assert any(a[-1] == "<Super><Shift>m" for a in chamadas)
    assert any(str(a[-1]).endswith("atlas.sh privado") for a in chamadas)
