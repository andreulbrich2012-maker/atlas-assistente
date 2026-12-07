"""Sons curtos do Atlas, gerados na hora (sem arquivos)."""
import threading

import numpy as np
import sounddevice as sd

TAXA = 24000


def _tom(notas, duracao=0.09, volume=0.18):
    partes = []
    for f in notas:
        t = np.arange(int(TAXA * duracao)) / TAXA
        env = np.minimum(1, t / 0.01) * np.exp(-t * 18)
        partes.append(np.sin(2 * np.pi * f * t) * env * volume)
    return (np.concatenate(partes) * 32767).astype(np.int16)


ACORDEI = _tom([660, 990])
DORMI = _tom([880, 587], volume=0.12)
FEITO = _tom([784, 1175], duracao=0.07, volume=0.10)   # ação feita sem fala (ex.: dar play)


def tocar(som):
    threading.Thread(target=lambda: (sd.play(som, TAXA), sd.wait()), daemon=True).start()
