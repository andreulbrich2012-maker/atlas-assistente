"""Linux: volume pelo PipeWire (wpctl) e música pelo MPRIS (playerctl)."""
import re
import shutil
import subprocess

SAIDA = "@DEFAULT_AUDIO_SINK@"


def _rodar(cmd: list, tempo: float = 5.0) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


def tem_volume() -> bool:
    return shutil.which("wpctl") is not None


def ler_volume() -> tuple:
    r = _rodar(["wpctl", "get-volume", SAIDA], 3)
    m = re.search(r"Volume:\s*([\d.]+)", r.stdout)
    if r.returncode != 0 or not m:
        raise RuntimeError("não consegui ler o volume")
    return round(float(m.group(1)) * 100), "MUTED" in r.stdout


def definir_volume(porcento: int) -> None:
    _rodar(["wpctl", "set-volume", SAIDA, f"{porcento / 100:.2f}"], 3).check_returncode()


def definir_mudo(ligar: bool) -> None:
    _rodar(["wpctl", "set-mute", SAIDA, "1" if ligar else "0"], 3).check_returncode()


def tem_midia() -> bool:
    return shutil.which("playerctl") is not None


def midia(acao: str, todos: bool = False) -> bool:
    try:
        return _rodar(["playerctl", *(["-a"] if todos else []), acao], 4).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def tocando():
    r = _rodar(["playerctl", "metadata", "--format", "{{status}}|{{artist}}|{{title}}"], 4)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    status, artista, titulo = (r.stdout.strip().split("|") + ["", "", ""])[:3]
    return status, artista, titulo


def comando_seguir_midia(formato: str):
    if shutil.which("playerctl") is None:
        return None
    return ["playerctl", "--follow", "metadata", "--format", formato]
