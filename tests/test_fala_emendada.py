"""Quem fala "Ei Atlas abre o Chrome" de uma vez, sem esperar ele mostrar que está ouvindo.

O começo do pedido já foi dito antes de ele acordar: tem que entrar na gravação. Quem diz
"Ei, Atlas", espera e depois fala não pode ganhar o "Atlas" de volta na gravação.
"""
import numpy as np

from ouvido import fala
from ouvido.fala import GravadorFala


class _VadFalso:
    """Voz = bloco com algum som (sem rodar o Silero)."""
    def predict(self, bloco, frame_size=640):
        return 1.0 if np.abs(bloco).max() > 100 else 0.0

    def reset_states(self):
        pass


def _gravador():
    g = GravadorFala.__new__(GravadorFala)
    g.vad, g.limiar = _VadFalso(), 0.5
    g.blocos, g.antes, g.pre = [], [], []
    g.falando, g.silencio, g.tempo = False, 0.0, 0.0
    return g


def _bloco(valor):
    return np.full(1280, valor, np.int16)


def test_falou_tudo_de_uma_vez_guarda_o_comeco_do_pedido():
    g = _gravador()
    antes = [_bloco(1000 + i) for i in range(10)]     # "...Atlas abre o" antes de acordar
    g.comecar(pre=antes)
    g.processar(_bloco(5000))                            # continua falando sem pausa
    assert g.falando
    assert g.blocos[:10] == antes
    assert len(g.blocos) == 11


def test_esperou_para_falar_nao_volta_o_atlas():
    g = _gravador()
    g.comecar(pre=[_bloco(1000) for _ in range(10)])
    for _ in range(8):                                   # 0,64 s de silêncio: esperou
        assert g.processar(_bloco(0)) == "esperando"
    g.processar(_bloco(5000))
    assert all(b.max() in (0, 5000) for b in g.blocos)   # nada do "Atlas" de antes
    assert g.pre == []


def test_sem_pre_continua_como_antes():
    g = _gravador()
    g.comecar()
    g.processar(_bloco(0))
    g.processar(_bloco(5000))
    assert g.falando and len(g.blocos) == 2


def test_limite_da_emenda_e_curto():
    assert 0.2 <= fala.EMENDA <= 0.5
