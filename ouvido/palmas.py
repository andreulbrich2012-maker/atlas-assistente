"""Detector de 3 palmas, sem IA.

Procura picos curtos e fortes de som: uma palma sobe de repente (em uns 10-20 ms) e
some em menos de uns 100 ms. 3 palmas em até 2 segundos, com intervalos parecidos,
acordam o Atlas. Porta batendo (som longo), risada ou fala (sobem devagar, não somem
rápido) e batidas fora de ritmo não disparam.

A força mínima se ajusta sozinha ao ruído de fundo da sala e ao ganho do microfone.
"""
from collections import deque

import numpy as np

SUB = 160                  # janelas de 10 ms a 16 kHz
ATRASO = 12                # analisa cada janela 120 ms depois, para ver o "depois" do pico


class DetectorPalmas:
    def __init__(self, taxa=16000, forca_minima=0.025, acima_do_fundo=10.0,
                 janela=2.0, folga_ritmo=0.5):
        self.taxa = taxa
        self.forca_minima = forca_minima      # pico mínimo (0 a 1 da escala cheia)
        self.acima_do_fundo = acima_do_fundo  # energia do pico × ruído de fundo
        self.janela = janela                  # as 3 palmas cabem em 2 s
        self.folga_ritmo = folga_ritmo        # diferença aceita entre os 2 intervalos
        self.fundo = 0.003
        self.energias = deque(maxlen=40)      # últimas 400 ms (energia, pico)
        self.n = 0                            # janelas processadas
        self.palmas = deque(maxlen=3)
        self.forcas = deque(maxlen=3)          # força (pico) de cada palma contada
        self._pico = 0.0
        self.ultima = -1.0
        self.ultimas_forcas = []               # forças das 3 palmas que dispararam
        self.diagnostico = None               # função opcional (teste e log)

    def processar(self, bloco_int16: np.ndarray) -> bool:
        """Recebe um bloco de áudio. Devolve True quando reconhece 3 palmas."""
        x = bloco_int16.astype(np.float32) / 32768.0
        disparou = False
        for i in range(0, len(x) - SUB + 1, SUB):
            sub = x[i:i + SUB]
            e = float(np.sqrt(np.mean(sub * sub)))
            self.energias.append((e, float(np.max(np.abs(sub)))))
            self.n += 1
            if e < self.fundo * 2.5:          # ruído de fundo: média lenta só com som baixo
                self.fundo = 0.99 * self.fundo + 0.01 * max(e, 2e-4)
            if len(self.energias) > ATRASO + 6 and self._e_palma():
                disparou |= self._registrar((self.n - ATRASO) * SUB / self.taxa)
        return disparou

    def _e_palma(self):
        h = list(self.energias)
        k = len(h) - 1 - ATRASO                # a janela analisada
        e, pico = h[k]
        if pico < self.forca_minima or e < self.fundo * self.acima_do_fundo:
            return False
        if e < max(x[0] for x in h[k - 3:k + 4]):          # tem que ser o ponto mais alto ali
            return False
        antes = max(x[0] for x in h[k - 6:k - 2])          # 30-60 ms antes: quase silêncio
        depois = np.mean([x[0] for x in h[k + 8:k + 12]])  # 80-120 ms depois: já sumiu
        # palma forte passa pelo filtro de ruído (mic_limpo) e chega com a subida um pouco
        # "borrada": nela aceito mais som antes do pico (no log: "subida lenta" com força 0.4)
        if antes > e * (0.8 if pico >= 0.2 else 0.3):
            self._diag(f"subida lenta (não é palma), força {pico:.2f}")
            return False
        if depois > e * 0.3:
            self._diag(f"som longo (não é palma), força {pico:.2f}")
            return False
        self._pico = pico
        return True

    def _registrar(self, t):
        if t - self.ultima < 0.12:             # eco da mesma palma
            return False
        self.ultima = t
        self.palmas.append(t)
        self.forcas.append(self._pico)
        self._diag(f"palma em {t:.2f}s, força {self._pico:.2f}")
        if len(self.palmas) < 3:
            return False
        a, b, c = self.palmas
        if c - a > self.janela:
            return False
        i1, i2 = b - a, c - b
        if abs(i1 - i2) > self.folga_ritmo * max(i1, i2):
            self._diag("ritmo irregular, ignorado")
            return False
        self.ultimas_forcas = list(self.forcas)
        self.palmas.clear()
        return True

    def _diag(self, msg):
        if self.diagnostico:
            self.diagnostico(msg)
