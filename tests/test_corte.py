"""Corte por voz: o usuário falando por cima do Atlas.

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_corte.py
Usa uma fala guardada da Thalita (~/.atlas/sons/enchimentos) como se fosse a voz do usuário.
"""
from pathlib import Path

import numpy as np
import pytest

from ouvido.corte import DetectorCorte
from voz.thalita import TAXA_SAIDA

FALA = Path.home() / ".atlas/sons/enchimentos/hmm_deixa_eu_pensar.npy"


def _fala_16k(ganho=1.0):
    if not FALA.exists():
        pytest.skip("sem a fala guardada")
    a = np.load(FALA).astype(np.float32)
    x = np.linspace(0, len(a) - 1, int(len(a) * 16000 / TAXA_SAIDA))
    a = np.interp(x, np.arange(len(a)), a) * ganho
    return np.clip(a, -32768, 32767).astype(np.int16)


def _blocos(audio):
    return [audio[i:i + 1280] for i in range(0, len(audio) - 1279, 1280)]


def _corta(audio, nivel=0.0):
    d = DetectorCorte()
    return any(d.processar(b, nivel) for b in _blocos(audio))


def test_silencio_e_chiado_nao_cortam():
    assert not _corta(np.zeros(16000 * 2, np.int16))
    rng = np.random.default_rng(1)
    assert not _corta((rng.normal(0, 15, 16000 * 2)).astype(np.int16))


def test_fala_normal_corta():
    assert _corta(_fala_16k())


def test_fala_bem_baixinha_nao_corta():
    assert not _corta(_fala_16k(0.02))


def test_eco_da_caixa_de_som_nao_corta():
    # a mesma fala, num volume que seria o eco de uma caixa de som tocando alto
    assert not _corta(_fala_16k(0.3), nivel=0.2)


def test_guarda_o_comeco_da_fala():
    d = DetectorCorte()
    for b in _blocos(_fala_16k()):
        if d.processar(b):
            break
    assert 3 <= len(d.recentes) <= 6


def test_tv_ligada_sobe_o_limiar():
    import numpy as np
    from ouvido.corte import DetectorCorte
    d = DetectorCorte()
    tv = (np.random.default_rng(1).standard_normal(1280) * 0.01 * 32768).astype(np.int16)
    for _ in range(1500):
        d.medir_fundo(tv)
    assert d.fundo > 0.008


def test_repeticao_do_whisper_e_ignorada():
    from ouvido.transcricao import repetida
    assert repetida("A bateria, a bateria, a bateria, a bateria, a bateria.")
    assert not repetida("Despausa o vídeo da Netflix, da TV.")
    assert not repetida("Não, não, espera.")
    # o usuário repetindo para cortar o Atlas, com um pedido junto (07/12/2026)
    assert not repetida("Não, não, não. É pra tu colocar Naruto Shippuden na TV.")
    assert not repetida("Oi, oi, oi. Oi. Coloca Naruto Shippuden, que não colocou.")


def test_despedida():
    from nucleo.principal import despedida
    assert despedida("Valeu, valeu. Tchau.")
    assert despedida("boa noite, Atlas")
    assert not despedida("o que ele falou?")
    assert not despedida("abre a Netflix e coloca Naruto Shippuden na TV pra mim agora por favor tchau")


# ---------- modo Ultron com a TV ligada (o usuário não conseguia cortar) ----------
# A fala guardada é bem mais alta que a voz do usuário no microfone: com ganho 0,3 o "alto"
# (percentil 90) fica perto de 0,037, igual ao que o log mostra para ele.
VOZ_USUARIO = 0.3


def _tv(ganho):
    """Som de TV com diálogo: a mesma fala repetida, mais baixa (é voz de verdade para o VAD)."""
    return np.tile(_fala_16k(ganho), 6)


def _detector_com_tv(ganho):
    d = DetectorCorte()
    for b in _blocos(_tv(ganho)):
        d.medir_fundo(b)
    d.comecar()
    return d


def _misturar(a, b):
    return np.clip(a.astype(np.int32) + b[:len(a)], -32768, 32767).astype(np.int16)


@pytest.mark.parametrize("ganho_tv", [0.1, 0.15, 0.25, 0.4])
def test_andre_corta_por_cima_com_a_tv_ligada(ganho_tv):
    d = _detector_com_tv(ganho_tv)
    voz = _fala_16k(VOZ_USUARIO)
    assert any(d.processar(b) for b in _blocos(_misturar(voz, _tv(ganho_tv))))


@pytest.mark.parametrize("ganho_tv", [0.1, 0.15, 0.25, 0.4])
def test_tv_sozinha_nao_corta(ganho_tv):
    d = _detector_com_tv(ganho_tv)
    assert not any(d.processar(b) for b in _blocos(_tv(ganho_tv)[:16000 * 4]))


def test_limiar_do_fundo_nao_passa_da_voz_do_usuario():
    d = DetectorCorte()
    d.fundo = 0.012                       # TV bem alta: 3x daria 0,036, a voz inteira dele
    assert d.limiar_fundo() < d.voz * 0.75
    assert d.limiar_fundo() >= d.fundo * 2   # mas a TV sozinha ainda fica abaixo


def test_voz_do_usuario_e_aprendida_sem_barulho():
    d = DetectorCorte()
    antes = d.voz
    d.medir_voz(0.005)                    # fala baixinha/barulho: não ensina
    assert d.voz == antes
    for _ in range(20):
        d.medir_voz(0.06)
    assert d.voz == pytest.approx(0.06, abs=0.002)


class _Falso:
    def __getattr__(self, nome):
        return lambda *a, **k: None


def _atlas_falso(estado):
    """O núcleo só com o que o _processar usa (sem microfone, voz nem janelas)."""
    import threading
    from nucleo.principal import Atlas
    from ouvido.fala import GravadorFala
    a = Atlas.__new__(Atlas)
    a.privado = type("P", (), {"ligado": False})()
    a.chegada = type("C", (), {"fora_de_casa": False})()
    a.alarme_tocando = None
    a.pedido_acordar = threading.Event()
    a.estado = estado
    a.ignorar_ate = 0.0
    a.orbe, a.ilha = _Falso(), None
    a.gravador = GravadorFala()
    a.espera_extra = None
    a.corte = DetectorCorte()
    a.nivel_saida = 0.0
    a.cortes = 0
    a._cortado = lambda: setattr(a, "cortes", a.cortes + 1)
    return a


def test_ultron_acordado_atualiza_o_fundo():
    """O modo Ultron fica acordado: o fundo tem que acompanhar a sala (antes ficava congelado
    no barulho da TV de quando ele dormiu)."""
    a = _atlas_falso("ouvindo")
    a.corte.fundo = 0.012                 # a TV estava alta quando ele acordou
    silencio = np.zeros(1280, np.int16)
    for _ in range(400):                  # 32 s de sala quieta, sem ninguém falar
        a.gravador.comecar()              # (o modo conversa recomeça a escuta sozinho)
        a._processar(silencio)
    assert a.corte.fundo < 0.001


def test_ultron_falando_com_tv_o_usuario_corta():
    """Atlas lendo a questão do Ultron, TV ligada: o usuário fala por cima e o núcleo corta."""
    a = _atlas_falso("falando")
    tv = _tv(0.15)
    for b in _blocos(tv):
        a.corte.medir_fundo(b)
    a.corte.comecar()
    for b in _blocos(_misturar(_fala_16k(VOZ_USUARIO), tv)):
        a._processar(b)
        if a.cortes:
            break
    assert a.cortes == 1


def test_ultron_falando_so_com_a_tv_nao_corta():
    a = _atlas_falso("falando")
    tv = _tv(0.15)
    for b in _blocos(tv):
        a.corte.medir_fundo(b)
    a.corte.comecar()
    for b in _blocos(tv[:16000 * 4]):
        a._processar(b)
    assert a.cortes == 0
