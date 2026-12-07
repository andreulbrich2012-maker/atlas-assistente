"""Plugin Vozes (plugins/exemplos/vozes): Thalita e vozes de mentira (sem internet, sem som)."""
import pytest

from _ajuda_plugins_ij import desligar, ligar


class VozFalsa:
    def __init__(self, edge):
        self.voz, self.id_cache, self.aquecida = edge, edge, False

    def aquecer(self):
        self.aquecida = True


class ThalitaFalsa:
    def __init__(self):
        self._nuvem = "voz-antiga"


@pytest.fixture
def amb(tmp_path, monkeypatch):
    a = ligar("vozes", tmp_path, monkeypatch)
    a.thalita = ThalitaFalsa()
    a.prefs = []
    monkeypatch.setattr(a.m, "thalitas", lambda: [a.thalita])
    monkeypatch.setattr(a.m, "criar_voz", VozFalsa)
    monkeypatch.setattr(a.m, "salvar_preferencia", a.prefs.append)
    monkeypatch.setattr(a.m, "_encerrar", lambda velha: None)
    import voz.thalita as mod
    monkeypatch.setattr(mod, "_ID_VOZ", None)
    a.mod = mod
    yield a
    desligar(a)


def test_manifesto(amb):
    assert amb.info.permissoes == ["internet"]
    assert {"trocar_voz", "listar_vozes"} <= set(amb.ferramentas)
    opcoes = {o["valor"] for o in next(c for c in amb.info.configuracoes if c["chave"] == "voz")["opcoes"]}
    assert opcoes == set(amb.m.VOZES)


def test_troca_na_hora_com_sotaque(amb):
    r = amb.rodar("trocar_voz", voz="giuseppe")
    assert r.ok and r.mensagem == "Pronto, agora eu sou a voz Giuseppe, com sotaque italiano."
    assert amb.thalita._nuvem.voz == "it-IT-GiuseppeMultilingualNeural" and amb.thalita._nuvem.aquecida
    assert amb.mod._ID_VOZ == "it-IT-GiuseppeMultilingualNeural"      # cache separado por voz
    assert amb.prefs == ["it-IT-GiuseppeMultilingualNeural"]
    assert "Giuseppe" in amb.rodar("listar_vozes").mensagem


def test_desligar_volta_a_voz_das_preferencias(amb):
    amb.rodar("trocar_voz", voz="william")
    desligar(amb)
    assert amb.thalita._nuvem is None and amb.mod._ID_VOZ is None


def test_voz_do_brasil_fica_ao_desligar(amb):
    amb.rodar("trocar_voz", voz="antonio")
    desligar(amb)
    assert amb.thalita._nuvem.voz == "pt-BR-AntonioNeural"


def test_piper_nao_instalada(amb, monkeypatch):
    def sem_piper(edge):
        raise RuntimeError("piper")
    monkeypatch.setattr(amb.m, "criar_voz", sem_piper)
    r = amb.rodar("trocar_voz", voz="piper")
    assert not r.ok and "instalar.sh" in r.mensagem and amb.thalita._nuvem == "voz-antiga"


def test_falha_nao_troca(amb, monkeypatch):
    def quebrou(edge):
        raise OSError("x")
    monkeypatch.setattr(amb.m, "criar_voz", quebrou)
    assert not amb.rodar("trocar_voz", voz="ava").ok and amb.thalita._nuvem == "voz-antiga"


def test_preferencia_salva_so_vozes_do_atlas(monkeypatch, tmp_path):
    """salvar_preferencia de verdade: Brasil vai para o configurador, sotaque não."""
    from config import ajustes, primeiro_uso
    monkeypatch.setattr(ajustes, "DADOS", tmp_path)
    a = ligar("vozes", tmp_path, monkeypatch)
    try:
        a.m.salvar_preferencia("pt-BR-AntonioNeural")
        assert primeiro_uso.voz_atual() == "pt-BR-AntonioNeural"
        a.m.salvar_preferencia("en-AU-WilliamMultilingualNeural")
        assert primeiro_uso.voz_atual() == "pt-BR-AntonioNeural"
    finally:
        desligar(a)


def test_listar_diz_a_voz_atual_sem_artigo(amb):
    assert amb.rodar("trocar_voz", voz="antonio").ok
    assert amb.rodar("listar_vozes").mensagem.endswith("Agora estou com a voz Antônio.")
