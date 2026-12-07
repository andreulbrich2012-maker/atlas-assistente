"""Teste das palmas: mostra o volume e cada palma reconhecida.

Uso:  ./atlas.sh palmas     (Ctrl+C para sair)
Bata 3 palmas num ritmo regular, em até 2 segundos.
Ao sair, os últimos 20 s ficam gravados em ~/.atlas/logs/palmas.wav para ajustar o detector.
"""
import queue
import wave
from collections import deque

import numpy as np
import sounddevice as sd

from config import ajustes
from ouvido.palmas import DetectorPalmas


def main():
    q = queue.Queue()
    det = DetectorPalmas(ajustes.TAXA)
    det.diagnostico = lambda m: print("\n   ", m, flush=True)
    gravacao = deque(maxlen=int(20 * ajustes.TAXA / ajustes.BLOCO))
    print("Ouvindo... bata 3 palmas. Ctrl+C para sair.")
    with sd.InputStream(samplerate=ajustes.TAXA, channels=1, dtype="int16",
                        blocksize=ajustes.BLOCO, callback=lambda d, *_: q.put(d[:, 0].copy())):
        try:
            while True:
                b = q.get()
                gravacao.append(b)
                pico = np.abs(b).max() / 32768
                print(f"\rpico {pico:4.2f} {'#' * int(pico * 40):40s} fundo {det.fundo:.4f}",
                      end="", flush=True)
                if det.processar(b):
                    print("\n>>> 3 PALMAS! O Atlas acordaria agora.\n", flush=True)
        except KeyboardInterrupt:
            print()
    destino = ajustes.DADOS / "logs" / "palmas.wav"
    destino.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(ajustes.TAXA)
        w.writeframes(np.concatenate(gravacao).tobytes())
    print(f"Gravação salva em {destino}")


if __name__ == "__main__":
    main()
