"""Grava uma frase: começa quando você fala e termina no silêncio (Silero VAD).

Usa a versão leve (onnx) do Silero VAD que vem dentro do openWakeWord.
"""
import io
import wave

import numpy as np
from openwakeword.vad import VAD

from config import ajustes


EMENDA = 0.32             # voz em até 0,32 s depois de acordar = falou tudo de uma vez


class GravadorFala:
    def __init__(self, limiar=0.5):
        self.vad = VAD()
        self.limiar = limiar
        self.blocos = []
        self.antes = []           # 0,4 s antes da fala, para não cortar a primeira sílaba
        self.falando = False
        self.silencio = 0.0
        self.tempo = 0.0
        self.pre = []             # o áudio de logo antes de acordar (ver comecar)

    def comecar(self, pre=None):
        """pre: os blocos de logo antes do "Ei, Atlas". Se a voz continua sem pausa
        ("Ei Atlas abre o Chrome"), o começo do pedido já foi dito antes de ele acordar:
        entra na gravação. Se a pessoa esperou, é jogado fora."""
        self.blocos, self.antes = [], []
        self.pre = list(pre or [])
        self.falando, self.silencio, self.tempo = False, 0.0, 0.0
        self.vad.reset_states()

    def processar(self, bloco: np.ndarray):
        """Devolve 'esperando', 'gravando', 'fim' ou 'nada' (não falou)."""
        dur = len(bloco) / ajustes.TAXA
        self.tempo += dur
        voz = self.vad.predict(bloco, frame_size=640) >= self.limiar
        if not self.falando:
            self.antes = (self.antes + [bloco])[-5:]
            if voz:
                self.falando = True
                emendou = self.pre and self.tempo <= EMENDA
                self.blocos = (self.pre if emendou else []) + list(self.antes)
                self.pre = []
            elif self.tempo > ajustes.ESPERA_INICIO:
                return "nada"
            return "esperando"
        self.blocos.append(bloco)
        self.silencio = 0.0 if voz else self.silencio + dur
        if self.silencio >= ajustes.SILENCIO_FIM or self.tempo > ajustes.FALA_MAXIMA:
            return "fim"
        return "gravando"

    def wav(self) -> bytes:
        audio = np.concatenate(self.blocos) if self.blocos else np.zeros(0, np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(ajustes.TAXA)
            w.writeframes(audio.astype(np.int16).tobytes())
        return buf.getvalue()

    def duracao_fala(self) -> float:
        return sum(len(b) for b in self.blocos) / ajustes.TAXA
