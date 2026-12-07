"""Autodiagnóstico: lê o grafo do PipeWire (pw-dump falso), conserta o que é seguro e avisa
uma vez. Nada aqui mexe no som de verdade: rodar() é trocado por um falso que grava os comandos.

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_diagnostico.py
"""
import json
import subprocess

import pytest

from nucleo import diagnostico as d
from plataforma.linux import diagnostico as dl

PID = 4242


def _grafo(placa=dl.PLACA, filtro=True, origem_limpo=None, padrao="mic_sem_chiado",
           atlas_de="mic_sem_chiado"):
    """Monta um pw-dump falso. origem_limpo: de quem o capture.mic_limpo recebe."""
    objs, ids = [], {}

    def no(nome, classe, portas_in=(), portas_out=(), **extra):
        i = 100 + len(objs)
        ids[nome] = i
        objs.append({"id": i, "type": "PipeWire:Interface:Node",
                     "info": {"props": {"node.name": nome, "media.class": classe, **extra}}})
        for direcao, portas in (("in", portas_in), ("out", portas_out)):
            for p in portas:
                objs.append({"id": 1000 + len(objs), "type": "PipeWire:Interface:Port",
                             "info": {"props": {"node.id": i, "port.name": p, "port.direction": direcao}}})
        return i

    def liga(saida, entrada):
        objs.append({"id": 5000 + len(objs), "type": "PipeWire:Interface:Link",
                     "info": {"output-node-id": ids[saida], "input-node-id": ids[entrada],
                              "output-port-id": 1, "input-port-id": 2}})

    objs.append({"id": 56, "type": "PipeWire:Interface:Device", "info": {
        "props": {"device.name": dl.CARTAO},
        "params": {"EnumProfile": [{"index": 0, "name": "off", "available": "yes"},
                                   {"index": 1, "name": dl.PERFIL_CERTO, "available": "yes"},
                                   {"index": 7, "name": "output:stereo-fallback", "available": "yes"}]}}})
    no(placa, "Audio/Source", portas_out=["capture_FL", "capture_FR"])
    no("alsa_input.usb-webcam.mono-fallback", "Audio/Source", portas_out=["capture_MONO"])
    if filtro:
        no(dl.CAP_LIMPO, "Stream/Input/Audio", portas_in=["input_FL", "input_FR"])
        no(dl.LIMPO, "Audio/Source", portas_out=["capture_MONO"])
    no(dl.CAP_SEM_CHIADO, "Stream/Input/Audio", portas_in=["input_MONO"])
    no(dl.SEM_CHIADO, "Audio/Source", portas_out=["capture_MONO"])
    objs.append({"id": 77, "type": "PipeWire:Interface:Client",
                 "info": {"props": {"application.process.id": PID}}})
    no("alsa_capture.python3.12", "Stream/Input/Audio", portas_in=["input_FL"], **{"client.id": 77})
    if filtro:
        liga(origem_limpo or placa, dl.CAP_LIMPO)
        liga(dl.LIMPO, dl.CAP_SEM_CHIADO)
    if atlas_de:
        liga(atlas_de, "alsa_capture.python3.12")
    objs.append({"id": 3, "type": "PipeWire:Interface:Metadata",
                 "metadata": [{"key": "default.audio.source", "value": {"name": padrao}}]})
    return objs


class Sistema:
    """Responde aos comandos como o PC: pw-dump devolve o grafo atual; o resto só é gravado."""

    def __init__(self, grafos, dbus=True, ext="State: ACTIVE\nEnabled: Yes"):
        self.grafos = list(grafos)
        self.cmds = []
        self.dbus = dbus
        self.ext = ext

    def __call__(self, cmd, tempo=5.0):
        self.cmds.append(cmd)
        saida = ""
        if cmd[0] == "pw-dump":
            g = self.grafos[0] if len(self.grafos) == 1 else self.grafos.pop(0)
            saida = json.dumps(g)
        elif cmd[0] == "gdbus":
            saida = "(true,)" if self.dbus else "(false,)"
        elif cmd[:2] == ["gnome-extensions", "info"]:
            saida = self.ext
        elif cmd[:2] == ["gnome-extensions", "enable"]:
            self.dbus = True
        elif cmd[:3] == ["systemctl", "--user", "is-active"]:
            saida = "inactive"
        return subprocess.CompletedProcess(cmd, 0, saida, "")

    def feitos(self):
        """Comandos que mudam algo (sem as leituras)."""
        return [c for c in self.cmds if c[0] not in ("pw-dump", "gdbus", "notify-send")
                and c[:2] != ["gnome-extensions", "info"]
                and c[:3] != ["systemctl", "--user", "is-active"]]


@pytest.fixture
def diag(monkeypatch):
    monkeypatch.setattr(d, "_roku_responde", lambda e: True)
    monkeypatch.setattr(d, "_celular_responde", lambda: True)

    def criar(*grafos, **kw):
        sis = Sistema(grafos, **kw)
        monkeypatch.setattr(dl, "rodar", sis)
        x = d.Diagnostico(pid=PID, religar_microfone=lambda: sis.cmds.append(["religar-mic"]))
        x.notificar = lambda titulo, texto: sis.cmds.append(["notify-send", titulo, texto])
        x.esperar = lambda s: None
        x.tem_cadeia = lambda: True            # a montagem opcional do PipeWire
        return x, sis
    return criar


def test_tudo_certo_nao_mexe_em_nada(diag):
    x, sis = diag(_grafo())
    it = x.microfone()
    assert it.ok and not it.consertos
    assert sis.feitos() == []


def test_filtro_pegou_a_webcam(diag):
    errado = _grafo(origem_limpo="alsa_input.usb-webcam.mono-fallback")
    x, sis = diag(errado, _grafo())
    it = x.microfone()
    feitos = sis.feitos()
    assert any(c[:2] == ["pw-link", "-d"] for c in feitos)
    assert ["pw-link", f"{dl.PLACA}:capture_FL", f"{dl.CAP_LIMPO}:input_FL"] in feitos
    assert ["pw-link", f"{dl.PLACA}:capture_FR", f"{dl.CAP_LIMPO}:input_FR"] in feitos
    assert it.ok


def test_filter_chain_parado_e_ligado(diag):
    x, sis = diag(_grafo(filtro=False), _grafo())
    it = x.microfone()
    assert ["systemctl", "--user", "start", "filter-chain"] in sis.feitos()
    assert it.ok


def test_placa_em_stereo_fallback_volta_ao_perfil_certo(diag):
    x, sis = diag(_grafo(placa="alsa_input.pci-0000_00_1f.3.stereo-fallback", filtro=False), _grafo())
    it = x.microfone()
    assert ["wpctl", "set-profile", "56", "1"] in sis.feitos()
    assert it.ok


def test_microfone_padrao_errado(diag):
    x, sis = diag(_grafo(padrao="alsa_input.usb-webcam.mono-fallback"), _grafo())
    x.microfone()
    assert any(c[:2] == ["wpctl", "set-default"] for c in sis.feitos())


def test_atlas_lendo_da_webcam_reabre_o_stream(diag):
    x, sis = diag(_grafo(atlas_de="alsa_input.usb-webcam.mono-fallback"), _grafo())
    it = x.microfone()
    assert ["religar-mic"] in sis.cmds
    assert it.ok


def test_mic_mudo_muito_tempo(diag):
    x, sis = diag(_grafo())
    x.segundos_sem_som = lambda: 20 * 60
    x.microfone()
    assert ["religar-mic"] in sis.cmds


def test_avisa_uma_vez_so(diag):
    quebrado = _grafo(filtro=False)
    x, sis = diag(quebrado)                    # continua quebrado mesmo depois de tentar
    falas = []
    x.avisar = falas.append
    x.conferir(avisar=True)
    x.conferir(avisar=True)
    assert len(falas) == 1 and "microfone" in falas[0]
    sis.grafos = [_grafo()]                    # voltou ao normal...
    x.conferir(avisar=True)
    sis.grafos = [quebrado]                    # ...e quebrou de novo: avisa de novo
    x.conferir(avisar=True)
    assert len(falas) == 2


def test_tv_desligada_nao_fala(diag, monkeypatch):
    x, sis = diag(_grafo())
    monkeypatch.setattr(d, "_roku_responde", lambda e: False)
    from tv import roku
    monkeypatch.setattr(roku, "endereco_guardado", lambda: "10.0.0.50")
    monkeypatch.setattr(roku, "descobrir", lambda t=3.0: [])
    falas = []
    x.avisar = falas.append
    itens = x.conferir(avisar=True)
    tv = next(i for i in itens if i.nome == "tv")
    assert tv.ok is False and falas == []


def test_ilha_desligada_e_religada(diag):
    x, sis = diag(_grafo(), dbus=False, ext="State: INACTIVE\nEnabled: No")
    it = x.ilha()
    assert ["gnome-extensions", "enable", dl.EXTENSAO] in sis.feitos()
    assert it.ok


def test_nunca_usa_sudo(diag):
    x, sis = diag(_grafo(placa="x", filtro=False, padrao="y", atlas_de=None), dbus=False,
                  ext="State: INACTIVE")
    x.conferir(avisar=False)
    assert all("sudo" not in c and "pkexec" not in c for c in sis.cmds)


def test_ferramenta_diagnostico(diag, monkeypatch):
    x, sis = diag(_grafo())
    monkeypatch.setattr(d, "atual", x)
    from executor.ferramentas.diagnostico import diagnostico
    res = diagnostico()
    assert res.ok and res.mensagem.startswith("Tudo certo")
