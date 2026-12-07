"""macOS: saídas de som (SwitchAudioSource), Bluetooth (blueutil), impressora (CUPS, que o
Mac também usa) e scanner (SANE, se instalado). Nada pede sudo.

O SwitchAudioSource e o blueutil vêm do Homebrew (o instalar_mac.sh instala quando tem brew).
Sem eles, as funções levantam OSError e o plugin responde com uma frase.
A impressora e o scanner são os mesmos comandos do Linux (lp, lpstat, scanimage), então o
código e os leitores de saída vêm de plataforma/linux/dispositivos.py.
"""
import json
import logging
import shutil
import subprocess
import time

from plataforma.linux import dispositivos as _cups

# impressora (CUPS) e scanner (SANE): os mesmos comandos do Linux
impressoras = _cups.impressoras
imprimir = _cups.imprimir
fila_impressao = _cups.fila_impressao
precisa_pdf = _cups.precisa_pdf
scanners = _cups.scanners
escanear = _cups.escanear

log = logging.getLogger("atlas.dispositivos")


def _rodar(args: list, tempo: float = 15) -> subprocess.CompletedProcess:
    if shutil.which(args[0]) is None:
        raise FileNotFoundError(f"{args[0]} não instalado (brew install "
                                f"{'switchaudio-osx' if args[0] == 'SwitchAudioSource' else args[0]})")
    return subprocess.run(args, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


# ---------------------------------------------------------------- som
def ler_saidas(texto: str, atual: str) -> list:
    """Saída do `SwitchAudioSource -a -t output -f json` (um JSON por linha)."""
    saidas = []
    for linha in texto.splitlines():
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        nome = str(d.get("name") or "")
        if nome:
            saidas.append({"id": str(d.get("id") or nome), "nome": nome, "padrao": nome == atual})
    return saidas


def saidas_de_som() -> list:
    atual = _rodar(["SwitchAudioSource", "-c", "-t", "output"], 5).stdout.strip()
    return ler_saidas(_rodar(["SwitchAudioSource", "-a", "-t", "output", "-f", "json"], 5).stdout,
                      atual)


def definir_saida(id_: str) -> None:
    alvo = next((s for s in saidas_de_som() if s["id"] == id_ or s["nome"] == id_), None)
    if alvo is None:
        raise OSError("essa saída de som não existe mais")
    _rodar(["SwitchAudioSource", "-t", "output", "-s", alvo["nome"]], 5).check_returncode()


# ---------------------------------------------------------------- Bluetooth
def _mac(endereco: str) -> str:
    return endereco.replace("-", ":").upper()


def ler_aparelhos(texto: str) -> list:
    """Saída do `blueutil --paired --format json`."""
    try:
        dados = json.loads(texto or "[]")
    except ValueError:
        return []
    return [{"mac": _mac(str(d.get("address") or "")), "nome": str(d.get("name") or "")}
            for d in dados if d.get("address")]


def bluetooth_pareados() -> list:
    return ler_aparelhos(_rodar(["blueutil", "--paired", "--format", "json"], 10).stdout)


def bluetooth_conectado(mac: str) -> bool:
    return _rodar(["blueutil", "--is-connected", mac], 5).stdout.strip() == "1"


def bluetooth_conectar(mac: str, tempo: float = 15) -> None:
    _rodar(["blueutil", "--connect", mac], max(tempo, 5))
    fim = time.monotonic() + tempo
    while time.monotonic() < fim and not bluetooth_conectado(mac):
        time.sleep(1.0)


def bluetooth_desconectar(mac: str) -> None:
    _rodar(["blueutil", "--disconnect", mac], 10)
