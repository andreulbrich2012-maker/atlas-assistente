"""Testes dos rapidinhos do modo festa: ppt, adivinhe, contas rápidas, pong e cobrinha.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_festa_rapidinhos.py
"""
import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Invalido
from hud.miniapps.festa.ia import NIVEIS
from hud.miniapps.festa.jogos import cobrinha, pong, ppt, tabuada
from hud.miniapps.festa.jogos.adivinha import Adivinha, numero_falado
from hud.miniapps.festa.jogos.cobrinha import Cobrinha
from hud.miniapps.festa.jogos.pong import Pong
from hud.miniapps.festa.jogos.ppt import Ppt, vencedor_rodada
from hud.miniapps.festa.jogos.tabuada import Tabuada

PASTA_PNG = "/tmp/claude-1000/-home-user-Atlas/2b09daef-8668-486b-8c79-8116b0134d56/scratchpad"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _render(jogo, anim=None, arquivo=None):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.festa import pintura as pt
    img = QImage(1600, 900, QImage.Format_ARGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    pt.fundo(p, QRectF(0, 0, 1600, 900))
    jogo.desenhar(p, QRectF(40, 110, 1100, 760), anim)
    p.end()
    if arquivo:
        os.makedirs(os.path.dirname(arquivo), exist_ok=True)
        assert img.save(arquivo)
    return img


# ------------------------------------------------------------------ ppt
def test_ppt_regras():
    assert vencedor_rodada("pedra", "tesoura") == HUMANO
    assert vencedor_rodada("pedra", "papel") == ATLAS
    assert vencedor_rodada("papel", "papel") == EMPATE


def test_ppt_pre_escolha_nao_depende_da_jogada_atual():
    for nivel in NIVEIS:
        for semente in range(20):
            escolhas = set()
            for jogada in ppt.OPCOES:
                j = Ppt(nivel, random.Random(semente))
                for h in ("pedra", "pedra", "papel"):          # mesmo histórico
                    if not j.terminou:
                        j.jogar_humano(h)
                pre = j.escolha_atlas
                if j.terminou:
                    continue
                j.jogar_humano(jogada)
                assert j.revelado[1] == pre                    # revelou o que já tinha escolhido
                escolhas.add(pre)
            assert len(escolhas) <= 1


def test_ppt_melhor_de_5():
    for nivel in NIVEIS:
        j = Ppt(nivel, random.Random(3))
        n = 0
        while not j.terminou:
            j.jogar_humano(random.Random(n).choice(ppt.OPCOES))
            n += 1
            assert n < 200
        assert max(j.pontos.values()) == 3 and min(j.pontos.values()) < 3
        assert j.vencedor == max(j.pontos, key=j.pontos.get)
        with pytest.raises(Invalido):
            j.jogar_humano("pedra")
    assert Ppt().acao_falada("vou de Tesoura!") == "tesoura"
    with pytest.raises(Invalido):
        Ppt().jogar_humano("lagarto")


def test_ppt_dificil_pega_padrao():
    j = Ppt("dificil", random.Random(1))
    ganhos = 0
    for _ in range(3):
        j = Ppt("dificil", random.Random(_))
        j.pontos = {HUMANO: -100, ATLAS: -100}             # não termina
        for k in range(40):
            j.jogar_humano(("pedra", "papel")[k % 2])
        ganhos += sum(1 for h in j.historico[10:] if h[2] == ATLAS)
    assert ganhos > 60                                    # ciclo previsível: o Atlas lê


# ------------------------------------------------------------------ adivinha
def test_numero_falado():
    assert numero_falado("quarenta e dois") == 42
    assert numero_falado("chuto 7") == 7
    assert numero_falado("cem") == 100
    assert numero_falado("sei la") is None


def test_adivinha_intervalo_e_repeticao():
    j = Adivinha("medio", random.Random(5))
    j.secreto = 60
    j.jogar_humano(30)
    assert (j.lo, j.hi) == (31, 100) and j.vez == ATLAS
    j.aplicar_atlas(80)
    assert (j.lo, j.hi) == (31, 79)
    with pytest.raises(Invalido):
        j.jogar_humano(30)                                 # repetido
    with pytest.raises(Invalido):
        j.jogar_humano(101)
    ev = j.jogar_humano(10)                                # já sabia que não era
    assert ev.qualidade == "ruim"


def test_adivinha_binaria_acha_rapido():
    for secreto in range(1, 101):
        j = Adivinha("dificil", random.Random(secreto), humano_comeca=False)
        j.secreto = secreto
        n = 0
        while not j.terminou:
            j.aplicar_atlas(j.lance_atlas())
            j.vez = ATLAS                                 # só o Atlas chutando
            n += 1
        assert n <= 7 and j.vencedor == ATLAS


def test_adivinha_simulacao_sem_lance_ilegal():
    for nivel in NIVEIS:
        for s in range(15):
            r = random.Random(s)
            j = Adivinha(nivel, random.Random(s), humano_comeca=s % 2 == 0)
            while not j.terminou:
                if j.vez == ATLAS:
                    n = j.lance_atlas()
                    assert 1 <= n <= 100 and n not in j.chutes
                    j.aplicar_atlas(n)
                else:
                    j.jogar_humano(r.choice([n for n in range(1, 101) if n not in j.chutes]))
            assert len(j.chutes) <= 100


# ------------------------------------------------------------------ tabuada
def test_tabuada_corrida_e_rodada_velha():
    j = Tabuada("medio", random.Random(2))
    assert j.atlas_age()
    lance = j.lance_atlas()
    j.jogar_humano(j.resposta)                             # o usuário foi mais rápido
    assert j.pontos[HUMANO] == 1 and j.precisa_limpar
    with pytest.raises(Invalido):
        j.aplicar_atlas(lance)                            # resposta velha: descartada
    assert not j.atlas_age()
    conta = j.conta
    j.limpar()
    assert j.indice == 1 and (j.conta != conta or True) and j.atlas_age()
    errada = next(o for o in j.opcoes if o != j.resposta)
    j.jogar_humano(errada)
    assert HUMANO in j.fora
    with pytest.raises(Invalido):
        j.jogar_humano(j.resposta)                         # errou, saiu da rodada
    j.aplicar_atlas((j.rodada, j.resposta))
    assert j.pontos[ATLAS] == 1


def test_tabuada_dez_contas_e_opcoes():
    for nivel in NIVEIS:
        j = Tabuada(nivel, random.Random(7))
        r = random.Random(1)
        while not j.terminou:
            assert j.resposta in j.opcoes and len(set(j.opcoes)) == 4
            if r.random() < 0.5:
                j.jogar_humano(r.choice(j.opcoes))
            if not j.precisa_limpar and not j.terminou and j.atlas_age():
                j.aplicar_atlas(j.lance_atlas())
            if j.precisa_limpar:
                j.limpar()
        assert j.indice == 9
        assert sum(j.pontos.values()) <= 10
        lo, hi = tabuada.REACAO[nivel]
        assert lo <= j.atraso_atlas() <= hi
    assert Tabuada().acao_falada("é vinte e um") == 21


# ------------------------------------------------------------------ pong
def test_pong_parado_ate_sacar_e_ponto():
    j = Pong("medio", random.Random(1))
    assert not j.correndo and j.tique(0.03) is False
    assert j.clique(0, 0, None) == "sacar"
    j.jogar_humano("sacar")
    assert j.correndo
    # Atlas longe da bola: o usuário faz ponto
    j.bx, j.by, j.vx, j.vy = pong.W - 10, 5.0, 150.0, 0.0
    j.y_atlas = pong.H - pong.RAQ_ALT / 2
    for _ in range(30):
        j.tique(0.05)
        if not j.correndo:
            break
    assert j.pontos[HUMANO] == 1 and not j.correndo


def test_pong_ia_mexe_e_rebate():
    for nivel in NIVEIS:
        j = Pong(nivel, random.Random(4))
        j.jogar_humano("sacar")
        y0 = j.y_atlas
        j.by = 10.0
        j.vx, j.vy = 80.0, 0.0
        for _ in range(10):
            j.tique(0.05)
        assert j.y_atlas < y0                             # foi atrás da bola


def test_pong_partida_inteira_termina():
    j = Pong("dificil", random.Random(9))
    t = 0
    while not j.terminou and t < 200000:
        if not j.correndo:
            j.jogar_humano("sacar")
        j.y_humano = 12.0                                  # o usuário parado lá em cima
        j.tique(0.05)
        t += 1
    assert j.terminou and max(j.pontos.values()) == 7 and j.vencedor == ATLAS
    with pytest.raises(Invalido):
        j.jogar_humano("sacar")


# ------------------------------------------------------------------ cobrinha
def test_cobrinha_comer_cresce_e_bater_perde():
    j = Cobrinha("medio", random.Random(1))
    a = j.cobras[HUMANO]
    hx, hy = a.corpo[0]
    a.maca = (hx + 1, hy)
    j.cobras[ATLAS].maca = (j.cobras[ATLAS].corpo[0][0] + 5, hy)
    tam = len(a.corpo)
    j.passo()
    j.passo()
    assert len(a.corpo) == tam + 2
    # vira para a parede de cima e bate
    j.tecla("Up")
    for _ in range(cobrinha.N + 2):
        if j.terminou:
            break
        j.passo()
    assert j.terminou and j.vencedor == ATLAS and a.morreu


def test_cobrinha_nao_volta_de_re():
    c = cobrinha.Cobra()
    assert not c.virar("esq") and c.prox == "dir"
    assert c.virar("cima")


def test_cobrinha_parada_ate_tecla_e_tempo():
    j = Cobrinha("facil", random.Random(1))
    assert j.tique(0.05) is False and not j.correndo
    j.tecla("Right")
    assert j.correndo


def test_cobrinha_bfs_nao_se_mata_cedo():
    for s in range(6):
        j = Cobrinha("dificil", random.Random(s))
        j.correndo = True
        b = j.cobras[ATLAS]
        for _ in range(400):
            d = j.decidir_atlas()
            assert d != cobrinha.OPOSTO[b.dir]            # nunca dá ré (ilegal)
            b.virar(d)
            j._andar(b)
            if b.morreu:
                break
        assert not b.morreu and len(b.corpo) > 12


def test_cobrinha_niveis_sem_lance_ilegal():
    for nivel in NIVEIS:
        j = Cobrinha(nivel, random.Random(3))
        j.jogar_humano("comecar")
        r = random.Random(0)
        while not j.terminou:
            if r.random() < 0.2:
                j.tecla(r.choice(list(cobrinha.TECLAS)))
            d = j.decidir_atlas()
            assert d != cobrinha.OPOSTO[j.cobras[ATLAS].dir]
            j.tique(0.05)
        assert j.vencedor in (HUMANO, ATLAS, EMPATE)


# ------------------------------------------------------------------ desenho
@pytest.mark.parametrize("cls", [Ppt, Adivinha, Tabuada, Pong, Cobrinha])
def test_desenha_sem_erro(app, cls):
    j = cls("medio", random.Random(1))
    _render(j)
    from PySide6.QtCore import QRectF
    ret = QRectF(40, 110, 1100, 760)
    # um lance e o quadro da animação
    if cls is Ppt:
        j.jogar_humano(j.clique(*_centro(j._botoes(ret)["papel"]), ret))
    elif cls is Adivinha:
        acao = j.clique(_centro_ponto(j.centro_alvo(37, ret))[0], _centro_ponto(j.centro_alvo(37, ret))[1], ret)
        assert acao == 37
        j.jogar_humano(acao)
        j.aplicar_atlas(j.lance_atlas())
    elif cls is Tabuada:
        o, b = j._botoes(ret)[0]
        assert j.clique(b.center().x(), b.center().y(), ret) == o
        j.jogar_humano(o)
    else:
        j.jogar_humano(j.clique(0, 0, ret))
        for _ in range(5):
            j.tique(0.05)
    for anim in (0.2, 0.5, 0.9, None):
        _render(j, anim)
    j.vencedor = HUMANO
    _render(j)


def _centro(r):
    return r.center().x(), r.center().y()


def _centro_ponto(p):
    return p.x(), p.y()


def test_icones(app):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.festa import icones
    img = QImage(300, 200, QImage.Format_ARGB32)
    for cls in (Ppt, Adivinha, Tabuada, Pong, Cobrinha):
        assert not hasattr(cls, "icone")                # o card do hub vem de icones.py
        p = QPainter(img)
        assert icones.desenhar(p, cls.id, QRectF(20, 20, 260, 146), 1.0, 0.3)
        p.end()


def test_pong_brilho_da_raquetada_e_rastro(app):
    j = Pong("medio", random.Random(2))
    j.jogar_humano("sacar")
    j.bx, j.by, j.vx, j.vy = pong.X_ATLAS - 8, j.y_atlas, 150.0, 0.0
    for _ in range(10):
        j.tique(0.02)
        if j.batida:
            break
    assert j.batida == -1 and j.desde_batida < 0.1       # o Atlas rebateu: a raquete acende
    _render(j)
    for _ in range(10):
        j.tique(0.05)                                    # dt é limitado a 50 ms
    assert j.desde_batida > 0.35 or j.batida == 1
    _render(j)


def test_cobrinha_desenha_correndo_e_batida(app):
    j = Cobrinha("medio", random.Random(3))
    _render(j)                                           # convite com as setas
    j.tecla("Up")
    for _ in range(30):
        j.tique(1 / 60)
    _render(j)                                           # corpo deslizando entre passos
    j.cobras[HUMANO].morreu = True
    j._fim(ATLAS, "bateu")
    _render(j)


def test_png(app):
    j = Ppt("medio", random.Random(4))
    j.jogar_humano("pedra")
    j.jogar_humano("papel")
    _render(j, arquivo=os.path.join(PASTA_PNG, "festa_ppt.png"))
    k = Pong("medio", random.Random(4))
    k.jogar_humano("sacar")
    for _ in range(12):
        k.tique(0.05)
    _render(k, arquivo=os.path.join(PASTA_PNG, "festa_pong.png"))
