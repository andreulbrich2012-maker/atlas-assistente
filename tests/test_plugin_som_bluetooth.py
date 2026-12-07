"""Plugin oficial "som_bluetooth": wpctl e bluetoothctl falsos (saídas gravadas de verdade)."""
import subprocess

import pytest

from aparelhos_comum import ambiente, modulo

WPCTL = """PipeWire 'pipewire-0' [1.6.2, user@pc, cookie:1]
 └─ Clients:
        34. pipewire                            [1.6.2, user@pc, pid:2799]

Audio
 ├─ Devices:
 │      54. GA107 High Definition Audio Controller [alsa]
 │      56. Áudio interno                      [alsa]
 │
 ├─ Sinks:
 │  *   67. Áudio interno Estéreo analógico  [vol: 0.59]
 │      70. GA107 HDMI / DisplayPort 1 Output  [vol: 1.00]
 │      81. JBL Flip 5                         [vol: 0.80]
 │
 ├─ Sources:
 │      64. USB Composite Device Mono           [vol: 1.00]
 │
 └─ Streams:
        98. VLC media player (LibVLC 3.0.23)

Video
 ├─ Devices:
 │      60. DV20 USB                            [v4l2]
"""
BT_PAREADOS = "Device 11:22:33:44:55:66 JBL Flip 5\nDevice AA:BB:CC:DD:EE:FF Fone Edifier\n"


class Sistema:
    """Faz papel do PipeWire e do Bluetooth."""

    def __init__(self):
        self.padrao = "67"
        self.conectados = set()
        self.comandos = []

    def run(self, args, **k):
        self.comandos.append(args)
        saida = ""
        if args[:2] == ["wpctl", "status"]:
            saida = WPCTL.replace("*   67", "    67").replace(f"    {self.padrao}.", f"*   {self.padrao}.", 1)
        elif args[:2] == ["wpctl", "set-default"]:
            self.padrao = args[2]
        elif args[0] == "bluetoothctl":
            if "devices" in args:
                saida = BT_PAREADOS
            elif "info" in args:
                saida = f"Device {args[-1]}\n\tConnected: {'yes' if args[-1] in self.conectados else 'no'}\n"
            elif "connect" in args:
                self.conectados.add(args[-1])
            elif "disconnect" in args:
                self.conectados.discard(args[-1])
        return subprocess.CompletedProcess(args, 0, saida, "")


@pytest.fixture
def amb(tmp_path, monkeypatch):
    s = Sistema()
    monkeypatch.setattr(subprocess, "run", s.run)
    a = ambiente("som_bluetooth", tmp_path, monkeypatch)
    monkeypatch.setitem(modulo(a), "time", type("T", (), {"sleep": staticmethod(lambda x: None)}))
    a.sistema = s
    yield a
    a.fechar()


def test_ler_saidas(amb):
    from plataforma.linux.dispositivos import ler_saidas      # o formato do wpctl
    saidas = ler_saidas(WPCTL)
    assert [(s["id"], s["nome"], s["padrao"]) for s in saidas] == [
        ("67", "Áudio interno Estéreo analógico", True),
        ("70", "GA107 HDMI / DisplayPort 1 Output", False),
        ("81", "JBL Flip 5", False)]


def test_saidas_e_trocar(amb):
    r = amb.usar("saidas_de_som")
    assert r.ok and r.mensagem.startswith("O som está saindo em Áudio interno")
    r = amb.usar("trocar_saida_de_som", saida="monitor")
    assert r.ok and amb.sistema.padrao == "70", r.mensagem
    assert amb.usar("trocar_saida_de_som", saida="caixa jbl").ok and amb.sistema.padrao == "81"
    assert not amb.usar("trocar_saida_de_som", saida="xpto qualquer coisa").ok


def test_bluetooth_conectar_manda_o_som(amb):
    lista = amb.usar("aparelhos_bluetooth")
    assert lista.ok and "JBL Flip 5" in lista.mensagem and "conectado" not in lista.mensagem
    r = amb.usar("conectar_bluetooth", nome="a jbl")
    assert r.ok and "som saiu nele" in r.mensagem, r.mensagem
    assert "11:22:33:44:55:66" in amb.sistema.conectados and amb.sistema.padrao == "81"
    assert amb.usar("desconectar_bluetooth", nome="jbl").ok
    assert not amb.sistema.conectados
    assert not any("sudo" in c for c in amb.sistema.comandos)


def test_sem_bluetooth(amb, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda args, **k: subprocess.CompletedProcess(args, 1, "", ""))
    r = amb.usar("conectar_bluetooth", nome="fone")
    assert not r.ok and "pareado" in r.mensagem


def test_bluetooth_conecta_mas_o_som_nao_muda(amb, monkeypatch):
    monkeypatch.setitem(modulo(amb), "_mandar_para", lambda saida: False)
    r = amb.usar("conectar_bluetooth", nome="a jbl")
    assert r.ok and r.mensagem == "Conectei o JBL Flip 5, mas o som não mudou para ele.", r.mensagem
