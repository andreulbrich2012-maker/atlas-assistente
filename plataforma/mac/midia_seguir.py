"""Faz no macOS o papel do `playerctl --follow metadata --format F`: escreve uma linha no
formato F sempre que a música tocando muda (a ilha lê). Olha a cada 2 s.

    python plataforma/mac/midia_seguir.py "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}"
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))     # roda como script solto

from plataforma.mac.audio import tocando_completo  # noqa: E402


def linha(formato: str, t) -> str:
    status, artista, titulo, player = t if t else ("", "", "", "")
    player = {"Music": "Música"}.get(player, player)
    return (formato.replace("{{status}}", status).replace("{{playerName}}", player)
            .replace("{{artist}}", artista).replace("{{title}}", titulo)
            .replace("\\t", "\t"))


def main():
    formato = sys.argv[1] if len(sys.argv) > 1 else "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}"
    anterior = None
    while True:
        try:
            atual = linha(formato, tocando_completo())
        except Exception:          # noqa: BLE001  (o osascript travou: tenta de novo)
            atual = anterior
        if atual != anterior:
            print(atual, flush=True)
            anterior = atual
        time.sleep(2.0)


if __name__ == "__main__":
    main()
