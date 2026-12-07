"""Linux: PipeWire (wpctl), bluetoothctl, CUPS (lp, lpstat) e SANE (scanimage). Sem sudo."""
import logging
import re
import subprocess

log = logging.getLogger("atlas.dispositivos")

ESCRITORIO = {".odt", ".docx", ".doc", ".odp", ".ods", ".xlsx", ".pptx"}


def _texto(args: list, tempo: float = 5) -> str:
    """Saída do comando; programa faltando ou demorando vira ''."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=tempo,
                           stdin=subprocess.DEVNULL)
        return r.stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("%s: %s", args[0], e)
        return ""


def _rodar(args: list, tempo: float = 15) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


# ---------------------------------------------------------------- som (PipeWire)
_LINHA = re.compile(r"^[\s│├└─]*(\*)?\s*(\d+)\.\s+(.+?)\s*(?:\[vol:.*)?$")


def ler_saidas(status: str) -> list:
    """Texto do `wpctl status` -> [{"id", "nome", "padrao"}] das saídas de áudio (Sinks)."""
    saidas, dentro, audio = [], False, False
    for linha in status.splitlines():
        limpa = linha.strip(" │├└─")
        if linha.startswith("Audio"):
            audio = True
            continue
        if linha.startswith(("Video", "Settings")):
            audio = False
        if not audio:
            continue
        if limpa.endswith(":"):
            dentro = limpa.startswith("Sinks")
            continue
        if dentro:
            m = _LINHA.match(linha)
            if m:
                saidas.append({"id": m.group(2), "nome": m.group(3).strip(), "padrao": bool(m.group(1))})
    return saidas


def saidas_de_som() -> list:
    return ler_saidas(_texto(["wpctl", "status"]))


def definir_saida(id_: str) -> None:
    _texto(["wpctl", "set-default", id_])


# ---------------------------------------------------------------- Bluetooth
_DEVICE = re.compile(r"^Device\s+([0-9A-F:]{17})\s+(.+)$", re.I)


def ler_aparelhos(texto: str) -> list:
    """Saída do `bluetoothctl devices` -> [{"mac", "nome"}]."""
    saida = []
    for linha in texto.splitlines():
        m = _DEVICE.match(linha.strip())
        if m:
            saida.append({"mac": m.group(1).upper(), "nome": m.group(2).strip()})
    return saida


def bluetooth_pareados() -> list:
    return ler_aparelhos(_texto(["bluetoothctl", "--timeout", "3", "devices", "Paired"], 6))


def bluetooth_conectado(mac: str) -> bool:
    return "Connected: yes" in _texto(["bluetoothctl", "--timeout", "3", "info", mac], 6)


def bluetooth_conectar(mac: str, tempo: float = 15) -> None:
    _texto(["bluetoothctl", "power", "on"], 5)
    _texto(["bluetoothctl", "--timeout", str(int(tempo)), "connect", mac], tempo + 3)


def bluetooth_desconectar(mac: str) -> None:
    _texto(["bluetoothctl", "--timeout", "5", "disconnect", mac], 8)


# ---------------------------------------------------------------- impressora (CUPS)
def ler_impressoras(texto: str) -> tuple:
    """Saída do `lpstat -p -d` (em qualquer língua) -> ([{"nome", "pronta"}], padrão)."""
    lista, padrao = [], ""
    for linha in texto.splitlines():
        m = re.match(r"^(?:printer|impressora)\s+(\S+)\s+(.*)$", linha.strip(), re.I)
        if m:
            resto = m.group(2).lower()
            pronta = not any(p in resto for p in ("desabilitad", "disabled", "parad", "stopped"))
            lista.append({"nome": m.group(1), "pronta": pronta})
        m = re.search(r"(?:system default destination|destino padrão de sistema):\s*(\S+)",
                      linha, re.I)
        if m:
            padrao = m.group(1)
    return lista, padrao


def impressoras() -> tuple:
    try:
        return ler_impressoras(_rodar(["lpstat", "-p", "-d"], 8).stdout)
    except (OSError, subprocess.TimeoutExpired):
        return [], ""


def imprimir(destino: str, arquivo, copias: int = 1) -> tuple:
    r = _rodar(["lp", "-d", destino, "-n", str(copias), "--", str(arquivo)], 30)
    return (r.returncode == 0, r.stderr.strip())


def fila_impressao(nome: str) -> list:
    try:
        return [l for l in _rodar(["lpstat", "-o", nome], 8).stdout.splitlines() if l.strip()]
    except (OSError, subprocess.TimeoutExpired):
        return []


def precisa_pdf(extensao: str) -> bool:
    return extensao in ESCRITORIO


# ---------------------------------------------------------------- scanner (SANE)
def ler_scanners(texto: str) -> list:
    """`scanimage -L` -> nomes dos aparelhos, sem as webcams (v4l)."""
    return [m.group(1) for m in re.finditer(r"device `([^']+)'", texto)
            if not m.group(1).startswith("v4l")]


def scanners() -> list:
    return ler_scanners(_rodar(["scanimage", "-L"], 30).stdout)


def escanear(aparelho: str, formato: str, resolucao: str, destino) -> tuple:
    r = _rodar(["scanimage", "-d", aparelho, f"--format={formato}",
                f"--resolution={resolucao}", "-o", str(destino)], 110)
    return (r.returncode == 0, r.stderr.strip()[-300:])
