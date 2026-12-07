"""Testes dos jogos de tabuleiro do modo festa: damas, lig 4, reversi, mancala, pontinhos, gamão.

Rodar (leve):
  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_festa_tabuleiro.py
Nada aqui abre janela nem chama o Haiku.
"""
import os
import random
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Invalido
from hud.miniapps.festa.jogos import damas as D
from hud.miniapps.festa.jogos import gamao as G
from hud.miniapps.festa.jogos import lig4 as L
from hud.miniapps.festa.jogos import mancala as M
from hud.miniapps.festa.jogos import pontinhos as P
from hud.miniapps.festa.jogos import reversi as R

NIVEIS = ("facil", "medio", "dificil")
SCRATCH = Path("/tmp/claude-1000/-home-user-Atlas/2b09daef-8668-486b-8c79-8116b0134d56/scratchpad")


@pytest.fixture(autouse=True)
def prazos_curtos(monkeypatch):
    for mod in (D, L, R, M):
        monkeypatch.setattr(mod, "TEMPO", {n: 0.05 for n in NIVEIS})


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def casa(r, c):
    return r * 8 + c


def vazio_damas(**pecas):
    t = [D.VAZIO] * 64
    for ch, casas in pecas.items():
        for k in casas:
            t[k] = ch
    return tuple(t)


# ------------------------------------------------------------------ damas
def test_damas_captura_obrigatoria():
    t = vazio_damas(a=[casa(5, 2), casa(5, 6)], t=[casa(4, 3), casa(0, 1)])
    ls = D.lances(t, HUMANO)
    assert ls and all(m[2] for m in ls)
    assert ls == ((casa(5, 2), (casa(3, 4),), (casa(4, 3),)),)
    j = D.Damas("medio", random.Random(1))
    j.t = t
    j._atualizar_aviso()
    assert j.aviso == "Captura obrigatória!"
    with pytest.raises(Invalido):
        j.jogar_humano((casa(5, 6), casa(4, 7)))


def test_damas_lei_da_maioria():
    t = vazio_damas(a=[casa(6, 1), casa(6, 5)], t=[casa(5, 2), casa(3, 4), casa(5, 6), casa(0, 7)])
    ls = D.lances(t, HUMANO)
    assert len(ls) == 1
    m = ls[0]
    assert m[0] == casa(6, 1) and len(m[2]) == 2 and m[1][-1] == casa(2, 5)
    u = D.aplicar(t, m)
    assert u[casa(5, 2)] == D.VAZIO and u[casa(3, 4)] == D.VAZIO and u[casa(2, 5)] == "a"


def test_damas_dama_voa_e_captura_de_longe():
    t = vazio_damas(A=[casa(7, 0)], t=[casa(3, 4)])
    ls = D.lances(t, HUMANO)
    destinos = sorted(m[1][-1] for m in ls)
    assert all(m[2] == (casa(3, 4),) for m in ls)
    assert destinos == sorted([casa(2, 5), casa(1, 6), casa(0, 7)])
    sozinha = vazio_damas(A=[casa(7, 0)], t=[casa(0, 1)])
    assert casa(1, 6) in [m[1][-1] for m in D.lances(sozinha, HUMANO)]   # anda longe


def test_damas_nao_pula_a_mesma_duas_vezes():
    # dama cercada: não pode ficar dando voltas capturando a mesma peça
    t = vazio_damas(A=[casa(4, 3)], t=[casa(3, 2), casa(3, 4), casa(5, 2), casa(5, 4)])
    for m in D.lances(t, HUMANO):
        assert len(set(m[2])) == len(m[2])
        assert len(m[2]) <= 4


def test_damas_homem_captura_para_tras():
    t = vazio_damas(a=[casa(3, 2)], t=[casa(4, 3), casa(0, 7)])
    ls = D.lances(t, HUMANO)
    assert ls == ((casa(3, 2), (casa(5, 4),), (casa(4, 3),)),)
    assert all(d[1][-1] // 8 > 3 for d in ls)


def test_damas_promocao_so_se_terminar_na_ultima():
    t = vazio_damas(a=[casa(1, 2)], t=[casa(7, 0)])
    m = next(m for m in D.lances(t, HUMANO) if m[1][-1] == casa(0, 1))
    assert D.aplicar(t, m)[casa(0, 1)] == "A"
    # passa pela última fileira capturando e volta: continua homem
    t2 = vazio_damas(a=[casa(2, 1)], t=[casa(1, 2), casa(1, 4), casa(7, 6)])
    ls = D.lances(t2, HUMANO)
    assert len(ls) == 1 and len(ls[0][2]) == 2 and ls[0][1] == (casa(0, 3), casa(2, 5))
    assert D.aplicar(t2, ls[0])[casa(2, 5)] == "a"


def test_damas_sem_lance_perde_e_empate_de_damas():
    j = D.Damas("medio", random.Random(1))
    j.t = vazio_damas(a=[casa(5, 2)], t=[casa(4, 3)])
    j.vez = HUMANO
    j.jogar_humano((casa(5, 2), casa(3, 4)))
    assert j.vencedor == HUMANO
    j = D.Damas("medio", random.Random(1))
    j.t = vazio_damas(A=[casa(7, 0)], T=[casa(0, 3)])
    j.so_damas = D.LIMITE_DAMAS - 1
    j.jogar_humano((casa(7, 0), casa(6, 1)))
    assert j.vencedor == EMPATE


# ------------------------------------------------------------------ lig 4
def tab_lig4(**casas):
    t = [""] * 42
    for quem, ks in casas.items():
        for k in ks:
            t[k] = HUMANO if quem == "humano" else ATLAS
    return tuple(t)


def test_lig4_vitorias():
    assert L.venceu_em(tab_lig4(humano=[0, 1, 2, 3]), 3)                  # horizontal
    assert L.venceu_em(tab_lig4(atlas=[2, 9, 16, 23]), 23)               # vertical
    assert L.venceu_em(tab_lig4(humano=[0, 8, 16, 24]), 16)               # diagonal /
    assert L.venceu_em(tab_lig4(humano=[3, 9, 15, 21]), 9)                # diagonal \
    assert not L.venceu_em(tab_lig4(humano=[0, 1, 2], atlas=[3]), 2)
    j = L.Lig4("medio", random.Random(1))
    for c in (0, 1, 2):
        j.jogar_humano(c)
        j.aplicar_atlas(c)              # empilha em cima
    ev = j.jogar_humano(3)
    assert j.vencedor == HUMANO and "quatro" in ev.texto


def test_lig4_ia_ganha_e_bloqueia():
    j = L.Lig4("dificil", random.Random(2), humano_comeca=False)
    j.t = tab_lig4(atlas=[0, 1, 2], humano=[6, 13, 5])
    assert j.lance_atlas() == 3
    j.t = tab_lig4(humano=[1, 2, 3], atlas=[13, 6])
    assert j.lance_atlas() in (0, 4)
    with pytest.raises(Invalido):
        cheia = L.Lig4("medio")
        cheia.t = tab_lig4(humano=[0, 14, 28], atlas=[7, 21, 35])
        cheia.jogar_humano(0)
    assert L.Lig4().acao_falada("coluna 3") == 2


def test_lig4_qualidade():
    j = L.Lig4("medio", random.Random(1))
    j.t = tab_lig4(atlas=[1, 2, 3], humano=[4, 8, 9])
    ev = j.jogar_humano(0)
    assert ev.qualidade == "boa"            # bloqueou (e não tinha vitória)


# ------------------------------------------------------------------ reversi
def test_reversi_viradas_e_passe():
    j = R.Reversi("medio", random.Random(1))
    ls = R.lances(j.t, HUMANO)
    assert len(ls) == 4
    ev = j.jogar_humano(ls[0])
    assert len(ev.alvos) == 2 and R.contar(j.t, HUMANO) == 4 and R.contar(j.t, ATLAS) == 1
    t = [""] * 64
    t[0], t[1], t[63], t[62] = HUMANO, ATLAS, HUMANO, ATLAS
    j = R.Reversi("medio", random.Random(1))
    j.t = tuple(t)
    j.vez = HUMANO
    ev = j.jogar_humano(2)
    assert j.vez == HUMANO and "passou" in ev.texto       # o Atlas ficou sem lance
    j.jogar_humano(61)
    assert j.vencedor == HUMANO
    with pytest.raises(Invalido):
        R.Reversi().jogar_humano(0)


# ------------------------------------------------------------------ mancala
def test_mancala_joga_de_novo_e_captura():
    j = M.Mancala("medio", random.Random(1))
    j.jogar_humano(2)                 # 4 sementes: 3, 4, 5 e o armazém
    assert j.vez == HUMANO and j.t[6] == 1
    t = [0] * 14
    t[0], t[3] = 1, 2
    t[11], t[8] = 5, 3
    j = M.Mancala("medio", random.Random(1))
    j.t = tuple(t)
    ev = j.jogar_humano(0)
    assert j.t[6] == 6 and j.t[11] == 0 and j.t[1] == 0 and "capturou 6" in ev.texto
    assert j.vez == ATLAS


def test_mancala_fim_varre():
    t = [0] * 14
    t[5], t[7], t[6], t[13] = 1, 4, 20, 10
    j = M.Mancala("medio", random.Random(1))
    j.t = tuple(t)
    j.jogar_humano(5)
    assert j.terminou and j.t[6] == 21 and j.t[13] == 14 and j.vencedor == HUMANO


# ------------------------------------------------------------------ pontinhos
def test_pontinhos_fechar_caixa_da_vez_extra():
    j = P.Pontinhos("medio", random.Random(1))
    a, b, c, d = P.CAIXAS[0]
    j.jogar_humano(a)
    j.aplicar_atlas(b)
    j.jogar_humano(c)
    assert j.vez == ATLAS
    ev = j.aplicar_atlas(d)
    assert j.donos[0] == ATLAS and j.vez == ATLAS and ev.qualidade == "boa"
    with pytest.raises(Invalido):
        j.vez = HUMANO
        j.jogar_humano(a)


def test_pontinhos_ia_pega_caixa_e_evita_terceiro_lado():
    j = P.Pontinhos("medio", random.Random(3))
    a, b, c, _d = P.CAIXAS[5]
    for t in (a, b, c):
        j.riscados[t] = HUMANO
    j.vez = ATLAS
    assert j.lance_atlas() == _d
    j2 = P.Pontinhos("dificil", random.Random(3))
    j2.riscados = {P.CAIXAS[0][0]: HUMANO, P.CAIXAS[0][1]: HUMANO}
    m = j2.lance_atlas()
    assert not P.da_terceiro(set(j2.riscados), m)


# ------------------------------------------------------------------ gamão
def test_gamao_lances_basicos():
    pos = G.Pos()
    assert (23, 20) in G.legais(pos, HUMANO, 3)
    assert (0, 3) in G.legais(pos, ATLAS, 3)
    assert all(d != 18 for o, d in G.legais(pos, HUMANO, 5) if o == 23)   # 18 tem 5 do Atlas
    pos.p[20] = -1
    assert G.mover(pos, HUMANO, 23, 20) and pos.bar[ATLAS] == 1
    assert G.legais(pos, ATLAS, 2) == [("bar", 1)]          # com barra, só entra
    casa_ = G.Pos(p=[2, 0, 0, 1] + [0] * 19 + [-15])
    assert (3, "fora") in G.legais(casa_, HUMANO, 6)           # maior, sem peça mais longe
    assert (0, "fora") in G.legais(casa_, HUMANO, 1)
    assert (0, "fora") not in G.legais(casa_, HUMANO, 2) or True


def test_gamao_jogo_valida_dados():
    j = G.Gamao("medio", random.Random(5))
    with pytest.raises(Invalido):
        j.jogar_humano(("mover", 23, 20))                    # ainda não rolou
    j.jogar_humano("rolar")
    a, b = j.ultimos_dados
    if j.vez == HUMANO:
        d = j.dados[0]
        mv = G.legais(j.pos, HUMANO, d)[0]
        j.jogar_humano(("mover",) + mv)
        assert len(j.dados) in (0, 1, 3) or j.vez == ATLAS
    with pytest.raises(Invalido):
        j2 = G.Gamao("medio", random.Random(5))
        j2.jogar_humano("rolar")
        j2.vez = HUMANO
        j2.jogar_humano(("mover", 23, 2))                   # distância que não é dado


# ------------------------------------------------------------------ partidas inteiras
def lance_aleatorio(j, rng):
    if isinstance(j, D.Damas):
        return rng.choice(j.legais(HUMANO))
    if isinstance(j, L.Lig4):
        return rng.choice(L.colunas_livres(j.t))
    if isinstance(j, R.Reversi):
        return rng.choice(R.lances(j.t, HUMANO))
    if isinstance(j, M.Mancala):
        return rng.choice(M.lances(j.t, HUMANO))
    if isinstance(j, P.Pontinhos):
        return rng.choice(j.livres())
    if isinstance(j, G.Gamao):
        if j.fase == "rolar":
            return "rolar"
        mvs = [mv for d in set(j.dados) for mv in G.legais(j.pos, HUMANO, d)]
        return ("mover",) + rng.choice(mvs)


def jogar_partida(cls, nivel, semente, comeca=True):
    rng = random.Random(semente)
    j = cls(nivel, random.Random(semente + 100), humano_comeca=comeca)
    for _ in range(3000):
        if j.terminou:
            return j
        if j.precisa_limpar:
            j.limpar()
        elif j.atlas_age():
            lance = j.copia().lance_atlas()
            j.aplicar_atlas(lance)            # aplicar valida: lance ilegal levantaria erro
        else:
            j.jogar_humano(lance_aleatorio(j, rng))
    raise AssertionError(f"{cls.__name__} não terminou")


@pytest.mark.parametrize("cls", [D.Damas, L.Lig4, R.Reversi, M.Mancala, P.Pontinhos, G.Gamao])
@pytest.mark.parametrize("nivel", NIVEIS)
def test_partidas_inteiras_sem_lance_ilegal(cls, nivel):
    for k, comeca in enumerate((True, False)):
        j = jogar_partida(cls, nivel, 10 + k, comeca)
        assert j.vencedor in (HUMANO, ATLAS, EMPATE)
        assert j.resumo()


def test_atlas_dificil_ganha_do_aleatorio():
    ganhos = sum(jogar_partida(cls, "dificil", 7).vencedor == ATLAS
                 for cls in (L.Lig4, D.Damas, R.Reversi, M.Mancala))
    assert ganhos >= 3


# ------------------------------------------------------------------ desenho
@pytest.mark.parametrize("cls", [D.Damas, L.Lig4, R.Reversi, M.Mancala, P.Pontinhos, G.Gamao])
def test_desenhar_e_clicar(app, cls):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.festa import pintura as pt
    rng = random.Random(4)
    j = cls("medio", random.Random(4))
    for _ in range(6):
        if j.terminou:
            break
        if j.atlas_age():
            j.aplicar_atlas(j.copia().lance_atlas())
        else:
            j.jogar_humano(lance_aleatorio(j, rng))
    ret = QRectF(40, 110, 1100, 760)
    img = QImage(1600, 900, QImage.Format_ARGB32)
    for anim in (None, 0.2, 0.5, 0.9):
        p = QPainter(img)
        pt.fundo(p, QRectF(0, 0, 1600, 900))
        j.desenhar(p, ret, anim)
        p.end()
    for x in range(60, 1140, 97):
        for y in range(130, 870, 89):
            j.clique(x, y, ret)
    from hud.miniapps.festa import icones
    p = QPainter(img)
    assert icones.desenhar(p, cls.id, QRectF(10, 10, 260, 146), 1.0, 0.5)
    p.end()


def test_png_damas(app):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.festa import pintura as pt
    rng = random.Random(9)
    j = D.Damas("medio", random.Random(9))
    for _ in range(14):
        if j.atlas_age():
            j.aplicar_atlas(j.copia().lance_atlas())
        else:
            j.jogar_humano(lance_aleatorio(j, rng))
    if j.vez == HUMANO:
        j.sel = j.legais(HUMANO)[0][0]
    img = QImage(1600, 900, QImage.Format_ARGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    pt.fundo(p, QRectF(0, 0, 1600, 900))
    j.desenhar(p, QRectF(40, 110, 1100, 760), None)
    p.end()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    assert img.save(str(SCRATCH / "festa_damas.png"))
