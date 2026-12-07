"""Percebe quando o usuário começa a falar por cima do Atlas, para cortar a voz dele.

Precisa de voz de verdade (Silero VAD) e de um volume mínimo, por alguns blocos seguidos:
um barulho curto ou a respiração não cortam. A voz do próprio Atlas quase não volta pelo
microfone (fone + cancelamento de eco do PipeWire), mas por garantia o limiar sobe junto com
o volume do que ele está tocando (caixa de som).
"""
from collections import deque

import numpy as np
from openwakeword.vad import VAD

VOLUME_MINIMO = 0.012       # RMS do microfone (o ruído parado fica perto de 0,0005)
PROB_VOZ = 0.6              # Silero: quanto tem que ter cara de voz
BLOCOS_SEGUIDOS = 3         # 3 x 80 ms = 0,24 s de fala para cortar
ECO_MAXIMO = 0.5            # se for caixa de som: o microfone tem que passar metade da saída
FUNDO_VEZES = 3.0           # com TV ou música ligada: a voz tem que passar 3x o barulho de fundo...
FUNDO_MIN_VEZES = 2.0       # ...mas nunca menos que 2x (o som da TV sozinho não corta)
FUNDO_ALTO = 0.004          # acima disso o fundo é barulhento (TV): pede mais tempo de fala
BLOCOS_COM_FUNDO = 6        # 6 x 80 ms = 0,5 s de fala...
JANELA_COM_FUNDO = 8        # ...dentro dos últimos 8 blocos (0,64 s): uma sílaba fraca não zera
# Com a TV ligada, 3x o fundo passava da voz do usuário no microfone (o alto da fala dele fica
# em 0,02-0,05) e ninguém conseguia cortar o Atlas, ainda mais no modo Ultron, que lê questões
# de 30 s. Por isso o limiar do fundo não passa de uma fração da voz que o usuário tem de verdade.
VOZ_INICIAL = 0.035         # o "alto" (percentil 90) típico da voz dele no log
FRACAO_VOZ = 0.5            # o limiar do fundo fica, no máximo, na metade da voz dele


class DetectorCorte:
    def __init__(self):
        self.vad = VAD()
        self.fundo = 0.0005          # barulho da sala, medido em silêncio (dormindo ou ouvindo)
        self.voz = VOZ_INICIAL       # o alto da voz do usuário, aprendido com as falas dele
        self.comecar()

    def medir_fundo(self, bloco: np.ndarray):
        """Chamado com o microfone enquanto ninguém fala (dormindo, ou ouvindo sem fala: o
        modo conversa/Ultron passa muito tempo acordado e o fundo não pode ficar congelado).
        Média lenta (~8 s): a TV ligada sobe o fundo; a sala quieta, abaixa."""
        rms = float(np.sqrt(np.mean((bloco / 32768.0) ** 2)))
        self.fundo += (min(rms, 0.05) - self.fundo) * 0.01

    def medir_voz(self, alto: float):
        """O alto (percentil 90) do volume de uma fala do usuário que acabou de terminar."""
        if alto > VOLUME_MINIMO:                 # fala baixinha/barulho não ensinam nada
            self.voz += (min(alto, 0.2) - self.voz) * 0.2

    def limiar_fundo(self) -> float:
        """Quanto a voz tem que passar por causa do barulho de fundo (TV, música)."""
        teto = max(self.fundo * FUNDO_MIN_VEZES, self.voz * FRACAO_VOZ)
        return min(self.fundo * FUNDO_VEZES, teto)

    def comecar(self):
        self.vad.reset_states()
        self.seguidos = 0
        self.janela = deque(maxlen=JANELA_COM_FUNDO)   # fala ou não, bloco a bloco
        self.saida = 0.0
        self.recentes = deque(maxlen=6)      # ~0,5 s, para não perder o começo da fala

    def processar(self, bloco: np.ndarray, nivel_saida: float = 0.0) -> bool:
        """True quando o usuário está falando por cima (é hora de cortar)."""
        self.recentes.append(bloco)
        self.saida = max(nivel_saida, self.saida * 0.7)   # o som sai com um pouco de atraso
        rms = float(np.sqrt(np.mean((bloco / 32768.0) ** 2)))
        prob = self.vad.predict(bloco, frame_size=640)
        limiar = max(VOLUME_MINIMO, self.saida * ECO_MAXIMO, self.limiar_fundo())
        fala = prob >= PROB_VOZ and rms > limiar
        self.seguidos = self.seguidos + 1 if fala else 0
        self.janela.append(fala)
        if self.fundo > FUNDO_ALTO:      # TV ligada: mais tempo de fala, sem exigir que seja sem pausa
            return fala and sum(self.janela) >= BLOCOS_COM_FUNDO
        return self.seguidos >= BLOCOS_SEGUIDOS
