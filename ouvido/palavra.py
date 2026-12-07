"""Palavra de ativação "Ei, Atlas" com o modelo próprio treinado no openWakeWord.

O modelo fica em modelos/ei_atlas.onnx. Enquanto ele não existir, o Atlas acorda
só pela tecla Home e pelas 3 palmas.
"""
import logging

import numpy as np

from config import ajustes

log = logging.getLogger("atlas.palavra")


class DetectorPalavra:
    def __init__(self, caminho=ajustes.MODELO_PALAVRA, limiar=ajustes.LIMIAR_PALAVRA, ler_json=True):
        self.modelo = None
        self.limiar = limiar
        if not caminho.exists():
            log.warning("Sem modelo %s: \"Ei, Atlas\" desligado até treinar o modelo.", caminho.name)
            return
        info = caminho.with_suffix(".json")
        if ler_json and info.exists():                       # o treino grava o limiar escolhido
            import json
            try:                                # o treino regrava: pode estar pela metade
                self.limiar = float(json.loads(info.read_text()).get("limiar", limiar))
            except (OSError, ValueError, TypeError, AttributeError):
                log.warning("%s ilegível: usando o limiar padrão %.2f.", info.name, limiar)
        from openwakeword.model import Model
        self.modelo = Model(wakeword_models=[str(caminho)], inference_framework="onnx")
        self.nome = next(iter(self.modelo.models))
        log.info("Palavra de ativação carregada: %s", caminho.name)

    @property
    def ativo(self):
        return self.modelo is not None

    def processar(self, bloco_int16: np.ndarray) -> bool:
        if not self.modelo:
            return False
        nota = self.modelo.predict(bloco_int16)[self.nome]
        if nota >= self.limiar:
            self.modelo.reset()
            return True
        return False

    def limpar(self):
        if self.modelo:
            self.modelo.reset()
