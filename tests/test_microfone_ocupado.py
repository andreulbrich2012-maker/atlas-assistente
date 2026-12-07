"""Ditando para outro programa, o "Ei, Atlas" não vale."""
from ouvido import microfone_ocupado
from plataforma.linux import sistema as linux


def fluxo(nome, binario="", estado="running", classe="Stream/Input/Audio", pid=1):
    return {"info": {"state": estado, "props": {
        "media.class": classe, "application.name": nome,
        "application.process.binary": binario, "application.process.id": pid}}}


def test_so_conta_outro_programa_gravando():
    assert linux.quem_grava([fluxo("PipeWire ALSA [python3.12]", "python3.12"),
                             fluxo("", "", ), fluxo("Echo-Cancel Capture")]) == []
    assert linux.quem_grava([fluxo("Chromium", "claude", estado="suspended")]) == []
    assert linux.quem_grava([fluxo("Chromium input", "claude", classe="Stream/Output/Audio")]) == []
    assert linux.quem_grava([fluxo("Chromium", "claude")]) == ["Chromium claude"]


def test_erro_da_plataforma_nao_derruba(monkeypatch):
    def quebra():
        raise OSError("sem pw-dump")
    monkeypatch.setattr(microfone_ocupado.plat_sistema, "microfone_em_uso", quebra)
    assert microfone_ocupado.outro_programa_ouvindo() is False
