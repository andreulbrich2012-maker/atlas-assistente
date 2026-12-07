"""Testes da chegada que não abrem janela: refrão, batidas, chegada.json e a ferramenta.

Roda com python puro:  PYTHONPATH=. python tests/test_chegada.py
Usa só áudio sintético (numpy) numa pasta temporária: nenhuma música é baixada e os
dados reais em ~/.atlas não são tocados.
"""
import json
import shutil
import sys
import tempfile
import traceback
import wave
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from hud.chegada import som    # noqa: E402

TAXA = 22050
BPM = 94.0
REFRAO = 42.0


def musica_sintetica(pasta: Path) -> Path:
    """60 s: 0-42 s calmo (bumbo fraco), 42-58 s refrão forte (bumbo + ruído alto), fim calmo."""
    d = 60.0
    rng = np.random.default_rng(3)
    x = rng.standard_normal(int(TAXA * d)) * 0.01
    batida = 60.0 / BPM
    t = 0.25
    while t < d - 0.5:
        forte = REFRAO <= t < 58.0
        i = int(t * TAXA)
        n = 2400
        x[i:i + n] += np.exp(-np.arange(n) / 350) * rng.standard_normal(n) * (0.9 if forte else 0.25)
        t += batida
    a, b = int(REFRAO * TAXA), int(58.0 * TAXA)
    x[a:b] += rng.standard_normal(b - a) * 0.12                 # guitarra/banda entrando
    arq = pasta / "chegada.wav"
    with wave.open(str(arq), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return arq


def test_refrao_e_json():
    pasta = Path(tempfile.mkdtemp(prefix="atlas_som_"))
    try:
        arq = musica_sintetica(pasta)
        palpite = som.achar_refrao(arq, 12)
        assert abs(palpite - REFRAO) <= 1.0, palpite

        cfg = som.configuracao_musica(arq, 0.0, 20.0)          # sem json: detecta e guarda
        assert abs(cfg["inicio"] - REFRAO) <= 1.0, cfg
        guardado = json.loads((pasta / "chegada.json").read_text())
        assert guardado["detectado"] is True and "tamanho" in guardado

        (pasta / "chegada.json").write_text('{"inicio": 30.5, "duracao": 22}')   # o usuário manda
        cfg = som.configuracao_musica(arq, 0.0, 20.0)
        assert cfg == {"inicio": 30.5, "duracao": 22.0, "fade": None}, cfg

        (pasta / "chegada.json").write_text("{quebrado")              # json errado: detecta de novo
        assert abs(som.configuracao_musica(arq, 0.0, 20.0)["inicio"] - REFRAO) <= 1.0
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def test_batidas_a_partir_do_refrao():
    pasta = Path(tempfile.mkdtemp(prefix="atlas_som_"))
    try:
        arq = musica_sintetica(pasta)
        batidas = som.analisar_batidas(arq, 12, REFRAO)
        passos = np.diff([b[0] for b in batidas])
        bpm = 60.0 / np.median(passos)
        assert abs(bpm - BPM) < 2.5, bpm
        # a primeira batida do trecho: a próxima batida depois do segundo 42 da música
        k = int(np.ceil((REFRAO - 0.25) / (60.0 / BPM)))
        esperado = 0.25 + k * 60.0 / BPM - REFRAO
        assert abs(batidas[0][0] - esperado) < 0.1 or abs(batidas[0][0] - esperado - 60 / BPM) < 0.1, \
            (batidas[0], esperado)
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def test_batidas_fixas_e_whoosh():
    b = som.batidas_fixas(20)
    assert b[0] == [0.6, 1.0] and abs(b[1][0] - 0.6 - 60 / 94) < 0.01
    w = som.whoosh()
    assert w.dtype == np.float32 and 0.2 < np.abs(w).max() <= 0.36


def test_ferramenta_vou_sair_sem_controle():
    from executor.registro import Registro
    pasta = Path(tempfile.mkdtemp(prefix="atlas_reg_"))
    try:
        r = Registro(pasta_dados=pasta, modulos=["hud.chegada.ferramentas"])
        assert "vou_sair" in r.ferramentas
        res = r.executar("vou_sair")
        assert res.ok is False                 # sem o núcleo ligado, só avisa
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


if __name__ == "__main__":
    falhas = 0
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", nome)
            except Exception:
                falhas += 1
                print("FALHOU", nome)
                traceback.print_exc()
    sys.exit(1 if falhas else 0)
