"""Ditando para outro programa, o "Ei, Atlas" não vale."""
from ouvido import microfone_ocupado as m


def fluxo(nome, binario="", estado="running", classe="Stream/Input/Audio", pid=1):
    return {"info": {"state": estado, "props": {
        "media.class": classe, "application.name": nome,
        "application.process.binary": binario, "application.process.id": pid}}}


def test_so_conta_outro_programa_gravando():
    assert m.gravando_agora([fluxo("PipeWire ALSA [python3.12]", "python3.12"),
                             fluxo("", "", ), fluxo("Echo-Cancel Capture")]) == []
    assert m.gravando_agora([fluxo("Chromium", "claude", estado="suspended")]) == []
    assert m.gravando_agora([fluxo("Chromium input", "claude", classe="Stream/Output/Audio")]) == []
    assert m.gravando_agora([fluxo("Chromium", "claude")]) == ["Chromium claude"]
