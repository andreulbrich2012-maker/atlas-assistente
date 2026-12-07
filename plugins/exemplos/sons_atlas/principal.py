# SPDX-License-Identifier: MIT
"""Plugin Sons do Atlas: troca os sons curtos do núcleo (voz/sons.py: ACORDEI, DORMI, FEITO)
por outro pacote, gerado aqui mesmo (numpy, sem arquivos e sem internet), ou por um áudio da
pessoa para o "acordei". O núcleo lê voz.sons.ACORDEI na hora de tocar, então a troca vale na
mesma hora; ao desligar o plugin, os sons de fábrica voltam.

Som próprio: convertido uma vez pelo ffmpeg (pela fila de pesados) e guardado em .npy na pasta
do plugin. O alarme tem o próprio som no plugin Lembretes.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

TAXA = 24000
QUAIS = ("acordar", "dormir", "feito")
NOMES = {"padrao": "padrão", "bolhas": "bolhas", "sino": "sino", "robo": "robô",
         "8bits": "8 bits", "suave": "suave", "silencioso": "silencioso"}
MAX_PROPRIO_S = 3.0


def _env(n: int, queda: float, ataque: float = 0.008) -> np.ndarray:
    t = np.arange(n) / TAXA
    return np.minimum(1, t / ataque) * np.exp(-t * queda)


def _int16(x: np.ndarray) -> np.ndarray:
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


def _seno(notas, dur=0.09, vol=0.18, queda=18):
    return np.concatenate([np.sin(2 * np.pi * f * np.arange(int(TAXA * dur)) / TAXA)
                           * _env(int(TAXA * dur), queda) * vol for f in notas])


def _quadrada(notas, dur=0.07, vol=0.08, queda=10):
    return np.concatenate([np.sign(np.sin(2 * np.pi * f * np.arange(int(TAXA * dur)) / TAXA))
                           * _env(int(TAXA * dur), queda, 0.002) * vol for f in notas])


def _bolha(f0, f1, dur=0.11, vol=0.2):
    n = int(TAXA * dur)
    t = np.arange(n) / TAXA
    freq = f0 * (f1 / f0) ** (t / dur)
    return np.sin(2 * np.pi * np.cumsum(freq) / TAXA) * _env(n, 22) * vol


def _sino(f, dur=0.5, vol=0.14):
    n = int(TAXA * dur)
    t = np.arange(n) / TAXA
    som = np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 2.76 * t) * np.exp(-t * 8) \
        + 0.25 * np.sin(2 * np.pi * f * 5.4 * t) * np.exp(-t * 14)
    return som * _env(n, 6, 0.003) * vol / 1.75


def pacote(nome: str) -> dict:
    """{"acordar", "dormir", "feito"} -> int16 a 24 kHz."""
    if nome == "bolhas":
        sons = {"acordar": np.concatenate([_bolha(400, 900), _bolha(600, 1300)]),
                "dormir": np.concatenate([_bolha(900, 500), _bolha(600, 300)]) * 0.7,
                "feito": _bolha(700, 1400, 0.08, 0.12)}
    elif nome == "sino":
        sons = {"acordar": np.concatenate([_sino(880, 0.18), _sino(1320, 0.45)]),
                "dormir": _sino(660, 0.5, 0.10), "feito": _sino(1568, 0.3, 0.08)}
    elif nome == "robo":
        sons = {"acordar": _quadrada([440, 660, 880]), "dormir": _quadrada([660, 330], 0.09, 0.06),
                "feito": _quadrada([990], 0.05, 0.05)}
    elif nome == "8bits":
        sons = {"acordar": _quadrada([523, 659, 784, 1047], 0.05, 0.07, 4),
                "dormir": _quadrada([784, 659, 523], 0.06, 0.05, 6),
                "feito": _quadrada([1047, 1568], 0.04, 0.05, 6)}
    elif nome == "suave":
        sons = {"acordar": _seno([392, 523], 0.16, 0.12, 8), "dormir": _seno([523, 392], 0.16, 0.08, 8),
                "feito": _seno([659], 0.12, 0.06, 10)}
    elif nome == "silencioso":
        sons = {q: np.zeros(24) for q in QUAIS}
    else:
        return dict(_fabrica())
    return {q: _int16(s) for q, s in sons.items()}


# ------------------------------------------------------------------ núcleo (os testes trocam)

def modulo_sons():
    from voz import sons
    return sons


_FABRICA: dict = {}


def _fabrica() -> dict:
    if not _FABRICA:
        m = modulo_sons()
        _FABRICA.update(acordar=m.ACORDEI, dormir=m.DORMI, feito=m.FEITO)
    return _FABRICA


def _por(sons: dict):
    m = modulo_sons()
    _fabrica()
    m.ACORDEI, m.DORMI, m.FEITO = sons["acordar"], sons["dormir"], sons["feito"]


def converter(origem: Path) -> np.ndarray | None:
    """Áudio qualquer -> int16 mono 24 kHz pelo ffmpeg (fila de pesados)."""
    if not shutil.which("ffmpeg"):
        return None
    cmd = ["nice", "-n", "19", "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(origem),
           "-t", str(MAX_PROPRIO_S), "-ac", "1", "-ar", str(TAXA), "-f", "s16le", "-"]
    if shutil.which("flock"):
        cmd = ["flock", "/tmp/atlas-pesado.lock"] + cmd
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):          # tempo esgotado ou ffmpeg sumiu
        return None
    if r.returncode != 0 or not r.stdout:
        return None
    return np.frombuffer(r.stdout, dtype=np.int16).copy()


def som_proprio() -> np.ndarray | None:
    caminho = (plugin.configuracao("arquivo_acordar", "") or "").strip()
    if not caminho:
        return None
    origem = Path(caminho).expanduser()
    if not origem.is_file():
        return None
    guardado = plugin.pasta / "acordar_proprio.npy"
    marca = f"{origem}|{origem.stat().st_mtime_ns}"
    if guardado.exists() and plugin.config.ler("proprio_de") == marca:
        return np.load(guardado)
    som = converter(origem)
    if som is None:
        return None
    fade = min(len(som), int(0.05 * TAXA))
    if fade:
        som[-fade:] = (som[-fade:] * np.linspace(1, 0, fade)).astype(np.int16)
    np.save(guardado, som)
    plugin.config.salvar(proprio_de=marca)
    return som


def aplicar(nome: str):
    sons = pacote(nome)
    proprio = som_proprio()
    if proprio is not None:
        sons["acordar"] = proprio
    _por(sons)


@plugin.ao_ligar
def _ligar():
    aplicar(plugin.config.ler("pacote") or plugin.configuracao("pacote", "padrao"))


@plugin.ao_mudar_configuracoes
def _mudou(novas: dict):
    if novas.get("pacote") in NOMES:
        plugin.config.salvar(pacote=novas["pacote"])
    aplicar(plugin.config.ler("pacote") or "padrao")


@plugin.ao_desligar
def _desligar():
    if _FABRICA:
        _por(dict(_FABRICA))


# ------------------------------------------------------------------ ferramentas

@plugin.ferramenta(
    descricao=("Troca o pacote de sonzinhos do Atlas (acordar, dormir, ação feita): padrao, bolhas, "
               "sino, robo, 8bits, suave ou silencioso. Toca uma amostra. O som do alarme não é "
               "aqui (é no plugin Lembretes)."),
    parametros={"pacote": {"type": "string", "enum": list(NOMES)}},
    obrigatorios=["pacote"], nivel="avisa")
def mudar_sons(pacote: str) -> Resultado:
    if pacote not in NOMES:
        return Resultado(False, "Esse pacote de sons eu não tenho.")
    plugin.config.salvar(pacote=pacote)
    aplicar(pacote)
    m = modulo_sons()
    if pacote != "silencioso":
        m.tocar(m.ACORDEI)
    return Resultado(True, f"Pronto, agora uso os sons {NOMES[pacote]}." if pacote != "silencioso"
                     else "Pronto, fico em silêncio quando acordar e dormir.", verificado=True)


@plugin.ferramenta(
    descricao="Toca um dos sons do Atlas para a pessoa ouvir: acordar, dormir ou feito.",
    parametros={"qual": {"type": "string", "enum": list(QUAIS)}},
    obrigatorios=["qual"], nivel="livre")
def tocar_som_atlas(qual: str) -> Resultado:
    m = modulo_sons()
    som = {"acordar": m.ACORDEI, "dormir": m.DORMI, "feito": m.FEITO}.get(qual)
    if som is None:
        return Resultado(False, "Esse som eu não tenho.")
    m.tocar(som)
    return Resultado(True, "Esse é o som de " + {"acordar": "quando eu acordo",
                                                   "dormir": "quando eu durmo",
                                                   "feito": "ação feita"}[qual] + ".")
