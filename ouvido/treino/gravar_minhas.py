"""Grava você falando "Ei, Atlas" para o treino do modelo ficar com a sua voz.

Uso:  ./atlas.sh gravar      (20 gravações, ~2 minutos)
Depois rode o treino de novo:  ./atlas.sh treinar
"""
import time
import wave

import numpy as np
import sounddevice as sd

from config import ajustes
from ouvido.fala import GravadorFala

PASTA = ajustes.DADOS / "treino-palavra" / "minhas"
DICAS = ["normal", "normal", "mais baixo", "mais alto", "rápido", "devagar", "de longe do PC",
         "virado para o lado", "normal", "cansado", "animado", "normal"]


def main(total=20):
    PASTA.mkdir(parents=True, exist_ok=True)
    ja = len(list(PASTA.glob("*.wav")))
    g = GravadorFala()
    print(f"Vamos gravar {total} vezes \"Ei, Atlas\". Fale quando aparecer FALE.\n")
    for i in range(total):
        dica = DICAS[i % len(DICAS)]
        input(f"[{i + 1}/{total}] Aperte Enter e diga \"Ei, Atlas\" ({dica})...")
        print("   FALE", flush=True)
        g.comecar()
        with sd.InputStream(samplerate=ajustes.TAXA, channels=1, dtype="int16",
                            blocksize=ajustes.BLOCO) as mic:
            while True:
                bloco, _ = mic.read(ajustes.BLOCO)
                r = g.processar(bloco[:, 0].copy())
                if r in ("fim", "nada"):
                    break
        if r == "nada" or g.duracao_fala() < 0.4:
            print("   Não ouvi nada, vamos de novo essa.")
            continue
        arq = PASTA / f"ei_atlas_{ja + i:03d}_{int(time.time())}.wav"
        audio = np.concatenate(g.blocos)
        with wave.open(str(arq), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(ajustes.TAXA)
            w.writeframes(audio.tobytes())
        print(f"   ok ({g.duracao_fala():.1f}s)")
    print(f"\nPronto: {len(list(PASTA.glob('*.wav')))} gravações em {PASTA}.")
    print("Agora rode:  ./atlas.sh treinar")


if __name__ == "__main__":
    main()
