"""Faz no Windows o papel do `playerctl --follow metadata --format F`: escreve uma linha no
formato F sempre que a música tocando muda (a ilha lê). Olha a cada 1,5 s.

    pythonw -m plataforma.windows.midia_seguir "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}"
"""
import sys
import time

from plataforma.windows.audio import tocando_completo


def linha(formato: str, t) -> str:
    status, artista, titulo, player = t if t else ("", "", "", "")
    player = player.split("!")[0].split("\\")[-1].removesuffix(".exe")     # Spotify.exe -> Spotify
    return (formato.replace("{{status}}", status).replace("{{playerName}}", player)
            .replace("{{artist}}", artista).replace("{{title}}", titulo)
            .replace("\\t", "\t"))


def main():
    formato = sys.argv[1] if len(sys.argv) > 1 else "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}"
    anterior = None
    while True:
        atual = linha(formato, tocando_completo())
        if atual != anterior:
            print(atual, flush=True)
            anterior = atual
        time.sleep(1.5)


if __name__ == "__main__":
    main()
