"""Frases de emergência, já faladas pela Thalita e guardadas no PC (<DADOS>/sons/emergencia).

Geradas UMA vez enquanto há internet (o núcleo chama `preparar` ao ligar, em segundo plano);
depois saem do disco, sem nuvem. Para falar uma delas sem internet, o núcleo põe o áudio na
memória de frases prontas da voz (Thalita._prontas) e chama voz.falar([frase]) como sempre:
a voz acha a frase pronta e nem tenta a nuvem.

Se uma frase ainda não estiver guardada (primeiro uso já sem internet), toca só um bipe.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import numpy as np

from config import ajustes

log = logging.getLogger("atlas.rede")

SEM_INTERNET = "Estou sem internet agora."
SEM_INTERNET_CURTA = "Sem internet."
VOLTOU = "A internet voltou."
FRASES = [SEM_INTERNET, SEM_INTERNET_CURTA, VOLTOU]


def pasta() -> Path:
    return Path(ajustes.DADOS) / "sons" / "emergencia"


def arquivo(frase: str) -> Path:
    nome = re.sub(r"[^a-z0-9]+", "_", frase.lower().encode("ascii", "ignore").decode()).strip("_")
    return pasta() / f"{nome or 'frase'}.npy"


def preparar(sintetizar, frases=FRASES) -> int:
    """Gera o que falta (sintetizar(frase) -> np.ndarray int16). Devolve quantas estão prontas."""
    pasta().mkdir(parents=True, exist_ok=True)
    prontas = 0
    for frase in frases:
        arq = arquivo(frase)
        if arq.exists():
            prontas += 1
            continue
        try:
            audio = np.asarray(sintetizar(frase), dtype=np.int16)
            if len(audio):
                np.save(arq, audio)
                prontas += 1
        except Exception as e:
            log.info("Frase de emergência %r ainda não guardada: %s", frase, e)
    return prontas


def carregar(frase: str):
    """Áudio guardado da frase, ou None."""
    try:
        return np.load(arquivo(frase))
    except (OSError, ValueError):
        return None


def pronta_na_voz(voz, frase: str) -> bool:
    """Põe a frase guardada na memória de frases prontas da voz. False = não há áudio."""
    audio = carregar(frase)
    prontas = getattr(voz, "_prontas", None)
    if audio is None or prontas is None:
        return False
    trava = getattr(voz, "_trava_prontas", None)
    if trava is not None:
        with trava:
            prontas[frase] = audio
    else:
        prontas[frase] = audio
    return True
