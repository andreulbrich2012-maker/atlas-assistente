"""macOS: volume pelo AppleScript e música pelo Spotify e pelo app Música (Apple Music).

O macOS não tem um controle de mídia geral que outro programa possa usar (como o MPRIS do
Linux), então o Atlas fala direto com os players que aceitam AppleScript. Vídeo no
navegador fica de fora (a tecla de play do teclado continua funcionando).
"""
import shutil
import subprocess
import sys
from pathlib import Path

from plataforma.mac import osascript

PLAYERS = ("Spotify", "Music")
_VERBOS = {"play": "play", "pause": "pause", "play-pause": "playpause",
           "next": "next track", "previous": "previous track"}


def tem_volume() -> bool:
    return shutil.which("osascript") is not None


def ler_volume() -> tuple:
    r = osascript("set v to get volume settings",
                  "return (output volume of v as text) & \"|\" & (output muted of v as text)",
                  tempo=4)
    try:
        volume, mudo = r.stdout.strip().split("|")
        return int(volume), mudo == "true"
    except ValueError:
        raise RuntimeError("não consegui ler o volume") from None


def definir_volume(porcento: int) -> None:
    r = osascript("set volume output volume ((item 1 of argv) as integer)", args=(porcento,),
                  tempo=4)
    if r.returncode != 0:
        raise RuntimeError("o macOS não deixou mudar o volume")


def definir_mudo(ligar: bool) -> None:
    r = osascript("set volume output muted ((item 1 of argv) is \"1\")",
                  args=("1" if ligar else "0",), tempo=4)
    if r.returncode != 0:
        raise RuntimeError("o macOS não deixou mudar o mudo")


def tem_midia() -> bool:
    return shutil.which("osascript") is not None


def _abertos() -> list:
    """Os players abertos agora (perguntar "is running" não abre o app)."""
    abertos = []
    for player in PLAYERS:
        try:
            r = osascript(f'return application "{player}" is running', tempo=4)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.stdout.strip() == "true":
            abertos.append(player)
    return abertos


def _estado(player: str) -> str:
    r = osascript(f'tell application "{player}" to return player state as text', tempo=4)
    return r.stdout.strip() if r.returncode == 0 else ""


def _ativo():
    """O player tocando agora; se nenhum toca, o primeiro aberto (pausado)."""
    abertos = _abertos()
    for player in abertos:
        if _estado(player) == "playing":
            return player
    return abertos[0] if abertos else None


def midia(acao: str, todos: bool = False) -> bool:
    alvos = _abertos() if todos else [p for p in [_ativo()] if p]
    feito = False
    for player in alvos:
        try:
            r = osascript(f'tell application "{player}" to {_VERBOS[acao]}', tempo=4)
            feito = feito or r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            continue
    return feito


def tocando_completo():
    """(status, artista, título, player) do player ativo, ou None."""
    player = _ativo()
    if not player:
        return None
    r = osascript(f'tell application "{player}"',
                  "set s to player state as text",
                  "try",
                  "set a to artist of current track",
                  "set t to name of current track",
                  "on error",
                  'set a to ""',
                  'set t to ""',
                  "end try",
                  "end tell",
                  'return s & "\n" & a & "\n" & t', tempo=5)
    if r.returncode != 0:
        return None
    estado, artista, titulo = (r.stdout.rstrip("\n").split("\n") + ["", "", ""])[:3]
    if not titulo:
        return None
    status = {"playing": "Playing", "paused": "Paused"}.get(estado, "Stopped")
    return status, artista, titulo, player


def tocando():
    t = tocando_completo()
    return t[:3] if t else None


def comando_seguir_midia(formato: str):
    if shutil.which("osascript") is None:
        return None
    return [sys.executable, str(Path(__file__).with_name("midia_seguir.py")), formato]
