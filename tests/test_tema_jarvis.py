"""Tema Jarvis: o plugin troca o chamado, o visual (orbe no lugar da ilha) e o nome."""
import importlib.util
import sys
from pathlib import Path

import pytest

from config import tema

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _tema_limpo():
    tema._zerar_para_testes()
    yield
    tema._zerar_para_testes()


def test_mudar_avisa_quem_ouve_e_ignora_tema_desconhecido():
    vistos = []
    tema.ouvir(vistos.append)
    assert tema.mudar("jarvis") and tema.atual() == "jarvis"
    assert tema.mudar("jarvis")                     # o mesmo de novo: não avisa outra vez
    assert not tema.mudar("homem_de_ferro")
    assert tema.mudar("atlas")
    assert vistos == ["jarvis", "atlas"]


def test_jarvis_tem_o_modelo_que_vem_no_openwakeword():
    caminho = tema.caminho_modelo("jarvis")
    assert caminho is not None and caminho.name in ("ei_jarvis.onnx", "hey_jarvis_v0.1.onnx")
    assert tema.caminho_modelo("atlas") is None


class _Orbe:
    def __init__(self):
        self.ligado, self.estados = False, []

    def estado(self, nome):
        self.estados.append(nome)


class _Ilha:
    def __init__(self):
        self.sumiu = None

    def esconder_pelo_tema(self, sumir):
        self.sumiu = sumir


def _atlas():
    from nucleo.principal import Atlas
    a = Atlas.__new__(Atlas)
    a.orbe, a.ilha, a.orbe_nas_prefs = _Orbe(), _Ilha(), False
    a.palavra = None
    return a


def test_nucleo_troca_chamado_orbe_e_ilha_e_volta():
    a = _atlas()
    a._mudou_tema("jarvis")
    assert a.palavra.ativo and a.palavra.nome.startswith(("hey_jarvis", "ei_jarvis"))
    assert 0 < a.palavra.limiar < 1
    assert a.orbe.ligado and a.ilha.sumiu is True
    a._mudou_tema("atlas")
    assert a.palavra.nome.startswith("ei_atlas")
    assert not a.orbe.ligado and a.ilha.sumiu is False
    assert a.orbe.estados == ["dormindo"]           # fecha o orbe que estava aberto


def test_orbe_pedido_nas_preferencias_continua_depois_do_jarvis():
    a = _atlas()
    a.orbe_nas_prefs = True
    a._mudou_tema("jarvis")
    a._mudou_tema("atlas")
    assert a.orbe.ligado


def _plugin():
    caminho = RAIZ / "plugins" / "exemplos" / "jarvis" / "principal.py"
    spec = importlib.util.spec_from_file_location("jarvis_teste", caminho)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_teste"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_plugin_liga_e_desliga_o_tema_e_a_voz(monkeypatch):
    j = _plugin()
    temas, vozes = [], []
    monkeypatch.setattr(j, "mudar_tema", temas.append)
    monkeypatch.setattr(j, "por_voz", vozes.append)
    monkeypatch.setattr(j.plugin, "configuracao", lambda chave, padrao=None: padrao)
    j.ligou()
    j.desligou()
    assert temas == ["jarvis", "atlas"]
    assert vozes == ["pt-BR-AntonioNeural", None]


def test_manter_a_voz_nao_mexe_na_voz(monkeypatch):
    j = _plugin()
    vozes = []
    monkeypatch.setattr(j, "mudar_tema", lambda nome: True)
    monkeypatch.setattr(j, "por_voz", vozes.append)
    monkeypatch.setattr(j.plugin, "configuracao",
                        lambda chave, padrao=None: "manter" if chave == "voz" else padrao)
    j.ligou()
    j.desligou()
    assert vozes == []


def test_nome_e_jeito_de_mordomo(monkeypatch):
    j = _plugin()
    monkeypatch.setattr(j.plugin, "configuracao", lambda chave, padrao=None: padrao)
    p = j.no_prompt("Você é o Atlas. O Atlasinho fica.")
    assert p.startswith("Você é o Jarvis. O Atlasinho fica.") and "mordomo" in p
    assert j.nos_textos("Atlas ligado") == "Jarvis ligado"
    monkeypatch.setattr(j.plugin, "configuracao",
                        lambda chave, padrao=None: False if chave == "mordomo" else padrao)
    assert "mordomo" not in j.no_prompt("Atlas")


def test_ilha_some_com_o_tema(monkeypatch):
    from hud.ilha.janela import Ilha
    ilha = Ilha.__new__(Ilha)
    ilha._some_pelo_tema, ilha.config, ilha._estado, ilha._alarme = True, {"aparece": "sempre"}, \
        "dormindo", ("", False)
    assert ilha.escondida_pela_escolha()
    ilha._some_pelo_tema = False
    assert not ilha.escondida_pela_escolha()
