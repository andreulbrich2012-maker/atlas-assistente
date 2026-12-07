"""Aparelhos: saídas de som, Bluetooth, impressora e scanner.

  Linux:   wpctl (PipeWire), bluetoothctl, CUPS (lp/lpstat) e SANE (scanimage)
  Windows: Core Audio, a API de Bluetooth do Windows, o spooler (PowerShell) e o WIA

Os erros de programa faltando/demorando (OSError, subprocess.TimeoutExpired) passam para
quem chamou, que transforma em frase.
"""
from pathlib import Path

from plataforma import implementacao

_m = implementacao("dispositivos")


# ---------------------------------------------------------------- som
def saidas_de_som() -> list:
    """[{"id", "nome", "padrao"}] das saídas de áudio."""
    return _m.saidas_de_som()


def definir_saida(id_: str) -> None:
    """Manda o som do PC para essa saída."""
    _m.definir_saida(str(id_))


# ---------------------------------------------------------------- Bluetooth
def bluetooth_pareados() -> list:
    """[{"mac", "nome"}] dos aparelhos já pareados."""
    return _m.bluetooth_pareados()


def bluetooth_conectado(mac: str) -> bool:
    return _m.bluetooth_conectado(mac)


def bluetooth_conectar(mac: str, tempo: float = 15) -> None:
    _m.bluetooth_conectar(mac, tempo)


def bluetooth_desconectar(mac: str) -> None:
    _m.bluetooth_desconectar(mac)


# ---------------------------------------------------------------- impressora
def impressoras() -> tuple:
    """([{"nome", "pronta"}], nome da padrão)."""
    return _m.impressoras()


def imprimir(destino: str, arquivo: Path, copias: int = 1) -> tuple:
    """(True, "") ou (False, motivo para o log)."""
    return _m.imprimir(destino, Path(arquivo), int(copias))


def fila_impressao(nome: str) -> list:
    """Trabalhos esperando na fila dessa impressora (um texto por trabalho)."""
    return _m.fila_impressao(nome)


def precisa_pdf(extensao: str) -> bool:
    """Esse tipo de arquivo precisa virar PDF antes de imprimir? (o CUPS não abre Word)"""
    return _m.precisa_pdf(extensao.lower())


# ---------------------------------------------------------------- scanner
def scanners() -> list:
    """Nomes dos scanners ligados (sem as webcams)."""
    return _m.scanners()


def escanear(aparelho: str, formato: str, resolucao: str, destino: Path) -> tuple:
    """Escaneia para `destino` ("pdf", "jpeg" ou "png"). (True, "") ou (False, motivo)."""
    return _m.escanear(aparelho, formato, str(resolucao), Path(destino))
