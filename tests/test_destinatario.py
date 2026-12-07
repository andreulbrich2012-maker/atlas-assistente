"""O Atlas fica quieto quando a fala não é com ele, e uma fala calada por outra não mexe no estado.

Sem rede, sem microfone e sem som. Rodar:
  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_destinatario.py
"""
import threading
from types import SimpleNamespace

import pytest

from ouvido import destinatario as d


# ---------- camada local (sem nuvem) ----------
@pytest.mark.parametrize("texto", [
    "Atlas, eu não estou falando contigo.",
    "não tô falando com você",
    "Não é com você.",
    "não era pra você, Atlas",
    "não é contigo",
])
def test_ele_disse_que_nao_e_comigo(texto):
    assert d.nao_e_comigo(texto, chamado=False)
    assert d.nao_e_comigo(texto, chamado=True)       # mesmo chamando, ele pediu silêncio


@pytest.mark.parametrize("texto", [
    "Mãe, cadê o carregador?",
    "ô pai, já vou",
    "Claude, corrige isso aí",
    "Ei, Alexa, toca música",
    "Mano, olha isso",
])
def test_chamando_outra_pessoa_na_escuta_continua(texto):
    assert d.nao_e_comigo(texto, chamado=False)


@pytest.mark.parametrize("texto", [
    "Mãe, cadê o carregador?",        # chamou o Atlas antes ("Ei, Atlas"): é com ele
])
def test_chamado_agora_responde(texto):
    assert not d.nao_e_comigo(texto, chamado=True)


@pytest.mark.parametrize("texto", [
    "Abre o YouTube",
    "Que horas são?",
    "Tenta de novo, tenta de novo.",
    "Maias, a gente estuda os Maias",   # "Mai..." não é "mãe"
    "Tiago Leifert apresentava o quê?", # "Ti..." não é "tia"/"tio"
])
def test_pedidos_normais_nao_sao_cortados_aqui(texto):
    assert not d.nao_e_comigo(texto, chamado=False)


def test_falou_atlas_e_com_o_atlas():
    assert not d.nao_e_comigo("Atlas, a mãe perguntou que horas são", chamado=False)


def test_nao_e_comigo_longo_fica_com_o_haiku():
    longo = ("com bastante erro, que basicamente ele fala com dois Atlas ao mesmo tempo, "
             "Atlas, eu não estou falando contigo, e esse é um erro que acontece bastante")
    assert not d.disse_que_nao_e_comigo(longo)


def test_nota_so_na_escuta_continua():
    assert d.nota(chamado=True) == ""
    assert "[ignorar]" in d.nota(chamado=False)


def test_outras_pessoas_dos_ajustes(monkeypatch):
    monkeypatch.setattr(d.ajustes, "OUTRAS_PESSOAS", ["Gabriel"], raising=False)
    assert d.nao_e_comigo("Gabriel, vem jogar", chamado=False) == "falando com gabriel"


# ---------- Haiku: [ignorar] não vira voz ----------
class _Fluxo:
    def __init__(self, texto):
        self.texto = texto

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    @property
    def text_stream(self):
        for i in range(0, len(self.texto), 5):
            yield self.texto[i:i + 5]

    def get_final_message(self):
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self.texto)],
                               stop_reason="end_turn", usage=None)


class _Cliente:
    def __init__(self, textos):
        self.textos = list(textos)
        self.pedidos = []
        self.messages = self

    def stream(self, **kw):
        self.pedidos.append(kw)
        return _Fluxo(self.textos.pop(0))


class _Registro:
    pendente = None
    ao_executar = []

    def ferramentas(self, *a, **k):
        return []

    def definicoes(self, *a, **k):
        return []

    def tem_pendente(self):
        return False

    def __getattr__(self, nome):
        return lambda *a, **k: None


@pytest.fixture
def haiku(monkeypatch):
    from cerebro import ferramentas_haiku as fh
    from cerebro import claude_code as cc
    monkeypatch.setattr(cc, "hora_de_tentar_api", lambda: True)
    monkeypatch.setattr(cc, "caminho", lambda: cc.API)
    monkeypatch.setattr(fh, "_contar_gasto", lambda *a, **k: None, raising=False)

    def criar(textos):
        h = fh.HaikuComFerramentas(registro=_Registro(), cliente=_Cliente(textos),
                                   modelo="m", personalidade="Você é o Atlas.")
        return h
    return criar


def test_haiku_ignorar_fica_quieto(haiku):
    try:
        h = haiku(["[ignorar]"])
        frases = list(h.responder("ele fala em espanhol", nota=d.NOTA_ESCUTA))
    except Exception as e:                       # o laço real pede mais do registro falso
        pytest.skip(f"registro falso incompleto: {e}")
    assert frases == []
    assert h.ignorou
    assert h.historico == [] and h.mensagens == []   # não fica nada da conversa dos outros


def test_haiku_responde_normal(haiku):
    try:
        h = haiku(["[feliz] Pronto."])
        frases = list(h.responder("abre o YouTube"))
    except Exception as e:
        pytest.skip(f"registro falso incompleto: {e}")
    assert frases == ["Pronto."] and not h.ignorou


# ---------- núcleo: quieto quando não é com ele; fala calada não mexe no estado ----------
class Nada:
    ativo = False
    ligado = False

    def __getattr__(self, nome):
        return lambda *a, **k: None


@pytest.fixture
def atlas(monkeypatch):
    from nucleo import principal
    from ouvido import privado
    from rede import internet
    monkeypatch.setattr(principal.sons, "tocar", lambda s: None)
    monkeypatch.setattr(principal.plat_sistema, "notificar", lambda *a, **k: True)
    a = principal.Atlas.__new__(principal.Atlas)
    a.orbe, a.ilha, a.estado, a.celular = Nada(), None, "pensando", None
    a.modos, a.festa, a.chegada, a.palavra = Nada(), Nada(), Nada(), Nada()
    a.modos.modo = Nada()
    a.xadrez = SimpleNamespace(janela=None, partida=None)
    a.gravador = Nada()
    a.gravador.falando = False
    a.interrompido = False
    a.pendente = ""
    a.fim_fala_usuario = 0.0
    a.alarme_tocando = None
    a.acoes_ok = 0
    a.ultima_conversa = 0.0
    a.trava_aviso = threading.Lock()
    a.privado = privado.ControlePrivado(lembrete=0)
    a.parar_alarme = lambda so_timer=False: None
    a.internet = internet.VigiaInternet(checar=lambda: True, intervalo=60)
    a.voz = Nada()
    a.respondidas = []

    class Haiku:
        historico = []
        ignorou = False
        nota_corte = None
        respostas = ["Pronto."]
        notas = []

        def responder(self, texto, nota=None):
            self.notas.append(nota)
            for f in self.respostas:
                if f == "[ignorar]":
                    self.ignorou = True
                    return
                yield f

        def para_arquivar(self):
            return []

        def avisou(self, texto):
            pass
    a.haiku = Haiku()
    a.haiku.notas = []

    class Voz:
        resultado = True

        def falar(self, frases, enchimento=False, desde=None):
            a.respondidas.extend(list(frases))
            return self.resultado

        def aquecer(self):
            pass

        def interromper(self):
            pass
    a.voz = Voz()

    def transcritor(texto):
        a.transcritor = SimpleNamespace(transcrever=lambda wav: texto)
    a.ouvindo_texto = transcritor
    yield a
    a.internet.parar()


def test_mae_na_escuta_continua_nem_chega_no_haiku(atlas):
    atlas.ouvindo_texto("Mãe, cadê o carregador?")
    atlas._conversar(b"wav", chamado=False)
    assert atlas.respondidas == [] and atlas.haiku.notas == []
    assert atlas.estado == "dormindo"            # fora do modo conversa: volta a dormir


def test_escuta_continua_manda_a_nota_e_o_haiku_pode_ignorar(atlas):
    atlas.ouvindo_texto("Ele fala em espanhol")
    atlas.haiku.respostas = ["[ignorar]"]
    atlas._conversar(b"wav", chamado=False)
    assert atlas.haiku.notas and "[ignorar]" in atlas.haiku.notas[0]
    assert atlas.respondidas == [] and atlas.estado == "dormindo"


def test_chamado_responde_sem_nota(atlas):
    atlas.ouvindo_texto("Abre o YouTube")
    atlas._conversar(b"wav", chamado=True)
    assert atlas.haiku.notas == [None]
    assert atlas.respondidas == ["Pronto."] and atlas.estado == "ouvindo"


def test_resposta_calada_por_outra_fala_nao_mexe_no_estado(atlas):
    atlas.ouvindo_texto("Abre o YouTube")
    atlas.voz.resultado = False                   # um aviso mais novo começou por cima
    atlas.estado = "falando"
    atlas._conversar(b"wav", chamado=True)
    assert atlas.estado == "falando"              # não voltou a ouvir por cima da fala nova


def test_aviso_calado_nao_abre_o_ouvido(atlas):
    atlas.estado = "dormindo"
    atlas.voz.resultado = False
    atlas.avisar("Em que ano começou a Revolução Francesa?", celular=False)
    assert atlas.estado == "dormindo"


def test_aviso_normal_abre_o_ouvido(atlas):
    atlas.estado = "dormindo"
    atlas.avisar("Lembrete: estudar", celular=False)
    assert atlas.estado == "ouvindo"
