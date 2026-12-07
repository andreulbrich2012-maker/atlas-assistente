"""Testes dos joguinhos de sorte/tabuleiro do modo festa: naval, minado, ludo, cobras, sudoku, dominó.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_festa_sorte.py
"""
import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, JUNTOS, Invalido
from hud.miniapps.festa.jogos import cobras, domino, ludo, minado, naval, sudoku

PNG = "/tmp/claude-1000/-home-user-Atlas/2b09daef-8668-486b-8c79-8116b0134d56/scratchpad/festa_naval.png"
NIVEIS = ("facil", "medio", "dificil")


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def desenhar(j, app, arquivo=None):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.festa import pintura as pt
    img = QImage(1600, 900, QImage.Format_ARGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    pt.fundo(p, QRectF(0, 0, 1600, 900))
    ret = QRectF(40, 110, 1100, 760)
    from hud.miniapps.festa import icones
    for anim in (0.1, 0.3, 0.5, 0.8):
        j.desenhar(p, ret, anim)
    j.mouse = j.ponto_demo(ret)                       # com o hover do mouse
    j.desenhar(p, ret, None)
    j.mouse = None
    j.desenhar(p, ret, None)
    assert icones.desenhar(p, j.id, QRectF(1200, 200, 260, 146))
    p.end()
    if arquivo:
        os.makedirs(os.path.dirname(arquivo), exist_ok=True)
        assert img.save(arquivo)
    return img


# ------------------------------------------------------------------ jogadas aleatórias do usuário
def pronta(j):
    """Batalha naval já montada (frota do usuário sorteada) e valendo."""
    j.jogar_humano("sortear")
    j.jogar_humano("pronto")
    return j


def acao_naval(j, r):
    if j.montando:
        return "sortear" if j.peca_atual() is not None else "pronto"
    return r.choice([(a, b) for a in range(8) for b in range(8) if (a, b) not in j.tiros[HUMANO]])


def acao_minado(j, r):
    return r.choice(j._fechadas())


def acao_ludo(j, r):
    if j.dado is None:
        return "dado"
    return ("peao", r.choice(j.lances(HUMANO, j.dado)))


def acao_cobras(j, r):
    return "dado"


def acao_sudoku(j, r):
    vazias = j._vazias()
    i = r.choice(vazias)
    if r.random() < 0.1:
        return "passar"
    return (i, j.sol[i] if r.random() < 0.95 else (j.sol[i] % 9) + 1)


def acao_domino(j, r):
    js = j.jogaveis(HUMANO)
    if js:
        i, lado = r.choice(js)
        return ("jogar", i, lado)
    return "comprar" if j.monte else "passar"


CASOS = [(naval.Naval, acao_naval), (minado.Minado, acao_minado), (ludo.Ludo, acao_ludo),
         (cobras.Cobras, acao_cobras), (sudoku.Sudoku, acao_sudoku), (domino.Domino, acao_domino)]


def partida(cls, acao, nivel, semente, limite=3000):
    r = random.Random(semente)
    j = cls(nivel, random.Random(semente), humano_comeca=semente % 2 == 0)
    for _ in range(limite):
        if j.terminou:
            return j
        if j.precisa_limpar:
            j.limpar()
        elif j.atlas_age():
            lance = j.copia().lance_atlas()   # a IA pensa numa cópia, como no controle
            j.aplicar_atlas(lance)            # Invalido aqui = lance ilegal = teste falha
        else:
            j.jogar_humano(acao(j, r))
    raise AssertionError(f"{cls.__name__} não terminou")


@pytest.mark.parametrize("cls,acao", CASOS, ids=[c.__name__ for c, _ in CASOS])
@pytest.mark.parametrize("nivel", NIVEIS)
def test_partidas_inteiras_sem_lance_ilegal(cls, acao, nivel):
    for semente in range(3 if cls is sudoku.Sudoku else 6):
        j = partida(cls, acao, nivel, semente)
        assert j.vencedor in (HUMANO, ATLAS, EMPATE, JUNTOS)
        assert j.resumo()
        if cls is domino.Domino:                       # a corrente da mesa sempre emenda
            assert all(a[1] == b[0] for a, b in zip(j.mesa, j.mesa[1:]))


@pytest.mark.parametrize("cls,acao", CASOS, ids=[c.__name__ for c, _ in CASOS])
def test_desenha_sem_erro(cls, acao, app):
    j = cls("medio", random.Random(3))
    r = random.Random(1)
    for _ in range(4):
        if j.terminou:
            break
        if j.atlas_age():
            j.aplicar_atlas(j.copia().lance_atlas())
        else:
            j.jogar_humano(acao(j, r))
    desenhar(j, app)
    assert j.status()


# ------------------------------------------------------------------ batalha naval
def test_naval_frota_valida():
    for s in range(30):
        navios = naval.posicionar(random.Random(s))
        assert sorted(len(n) for n in navios) == sorted(naval.FROTA)
        casas = [c for n in navios for c in n]
        assert len(casas) == len(set(casas))
        for i, n in enumerate(navios):
            for rr, cc in n:
                assert 0 <= rr < 8 and 0 <= cc < 8
                for v in naval.vizinhos8(rr, cc):          # sem encostar em outro navio
                    assert not any(v in m for k, m in enumerate(navios) if k != i)
            rs, cs = {a for a, _ in n}, {b for _, b in n}
            assert len(rs) == 1 or len(cs) == 1


def test_naval_tiro_repetido_afundar_e_vitoria():
    j = pronta(naval.Naval("medio", random.Random(5)))
    alvo = j.navios[ATLAS]
    menor = min(alvo, key=len)
    ev = j.jogar_humano(menor[0])
    assert ev.qualidade == "boa" and "acertou" in ev.texto
    j.aplicar_atlas(j.lance_atlas())
    with pytest.raises(Invalido):
        j.jogar_humano(menor[0])
    ev = j.jogar_humano(menor[1])
    assert "afundou" in ev.texto
    for navio in alvo:
        for c in navio:
            if c in j.tiros[HUMANO]:
                continue
            j.aplicar_atlas(j.lance_atlas()) if j.vez == ATLAS else None
            if j.terminou:
                break
            j.jogar_humano(c)
    assert j.vencedor == HUMANO
    assert j.acao_falada("atira no B5") == (4, 1)


def test_naval_ia_nao_repete_tiro():
    for nivel in NIVEIS:
        j = pronta(naval.Naval(nivel, random.Random(2), humano_comeca=False))
        vistos = set()
        while not j.terminou and len(vistos) < 64:
            c = j.lance_atlas()
            assert c not in vistos
            vistos.add(c)
            j.aplicar_atlas(c)
            j.vez = ATLAS


# ------------------------------------------------------------------ campo minado
def test_minado_primeiro_clique_seguro_e_cascata():
    for s in range(20):
        j = minado.Minado("medio", random.Random(s))
        ev = j.jogar_humano((0, 0))
        assert not j.terminou or j.vencedor != ATLAS
        assert (0, 0) not in j.minas and len(j.minas) == minado.MINAS
        assert j.numero((0, 0)) == 0                  # vizinhos livres: abre em cascata
        assert j.pontos[HUMANO] == len(j.abertas) > 1
        assert "abriu" in ev.texto


def test_minado_mina_perde():
    j = minado.Minado("medio", random.Random(4))
    j.jogar_humano((5, 5))
    j.vez = HUMANO
    mina = next(iter(j.minas))
    j.jogar_humano(mina)
    assert j.vencedor == ATLAS
    with pytest.raises(Invalido):
        j.jogar_humano((5, 5))


def test_minado_dificil_so_abre_seguras_quando_sabe():
    j = minado.Minado("dificil", random.Random(8))
    j.jogar_humano((6, 5))
    seguras, minas = j._deduzir(True)
    assert not (seguras & j.minas)
    assert minas <= j.minas


# ------------------------------------------------------------------ ludo
def test_ludo_sai_so_com_6_e_captura():
    j = ludo.Ludo("medio", random.Random(1))
    assert j.lances(HUMANO, 5) == []
    assert j.lances(HUMANO, 6) == [0, 1, 2, 3]
    ev = j._mover(HUMANO, 6, 0)
    assert j.peoes[HUMANO][0] == 0 and j.vez == HUMANO and "base" in ev.texto   # 6 joga de novo
    # peão do Atlas numa casa comum logo à frente do usuário
    j.peoes[HUMANO][0] = 3
    j.peoes[ATLAS][0] = (3 + 4 - ludo.INICIO[ATLAS]) % 52     # absoluta 7 (não é segura)
    assert ludo.absoluta(ATLAS, j.peoes[ATLAS][0]) == 7
    ev = j._mover(HUMANO, 4, 0)
    assert j.peoes[ATLAS][0] == ludo.BASE and ev.qualidade == "boa"
    # casa segura não come
    j.peoes[HUMANO][1] = 4
    j.peoes[ATLAS][1] = (8 - ludo.INICIO[ATLAS]) % 52          # absoluta 8 = estrela
    j._mover(HUMANO, 4, 1)
    assert j.peoes[ATLAS][1] != ludo.BASE


def test_ludo_chegada_exata():
    j = ludo.Ludo("medio", random.Random(1))
    j.peoes[HUMANO] = [54, ludo.CHEGOU, ludo.CHEGOU, ludo.CHEGOU]
    assert j.lances(HUMANO, 3) == []
    j._mover(HUMANO, 2, 0)
    assert j.vencedor == HUMANO


# ------------------------------------------------------------------ cobras e escadas
def test_cobras_escada_cobra_e_volta():
    assert cobras.andar(1, 3) == (14, "escada")
    assert cobras.andar(13, 4) == (7, "cobra")
    assert cobras.andar(98, 5) == (97, "")           # passou do 100: volta
    assert cobras.andar(96, 4) == (100, "")
    assert cobras.coluna_linha(1) == (0, 9) and cobras.coluna_linha(11) == (9, 8)


# ------------------------------------------------------------------ sudoku
def test_sudoku_solucao_unica_e_consistente():
    for nivel in NIVEIS:
        j = sudoku.Sudoku(nivel, random.Random(3))
        assert sum(1 for v in j.g if v) == sudoku.DICAS[nivel]
        assert sudoku.resolver(j.g, 2) == [j.sol]
        for i in range(81):
            assert j.sol[i] not in {j.sol[k] for k in sudoku.PARES[i]}


def test_sudoku_atlas_nunca_erra_e_erros_do_humano():
    j = sudoku.Sudoku("facil", random.Random(1), humano_comeca=False)
    while not j.terminou:
        if j.vez == ATLAS:
            i = j.lance_atlas()
            j.aplicar_atlas(i)
            if i is not None:
                assert j.g[i] == j.sol[i]
        else:
            j.jogar_humano("passar")
    assert j.vencedor == JUNTOS and j.g == j.sol
    j = sudoku.Sudoku("medio", random.Random(2))
    i = j._vazias()[0]
    errado = j.sol[i] % 9 + 1
    for _ in range(3):
        ev = j.jogar_humano((i, errado))
        assert ev.qualidade == "ruim" and j.vez == HUMANO
    assert j.vencedor == EMPATE
    assert sudoku.Sudoku.acao_falada(j, "B5 7") == (37, 7)


# ------------------------------------------------------------------ dominó
def test_domino_encaixe():
    assert domino.encaixes((3, 5), None) == ["dir"]
    assert domino.encaixes((3, 5), (3, 6)) == ["esq"]
    assert domino.encaixes((3, 5), (5, 3)) == ["esq", "dir"]
    assert domino.encaixes((1, 2), (3, 4)) == []
    j = domino.Domino("medio", random.Random(1))
    j.mesa = [(2, 4)]
    j.maos[HUMANO] = [(4, 6), (0, 1)]
    j.vez = HUMANO
    j.jogar_humano(("jogar", 0, "dir"))
    assert j.mesa == [(2, 4), (4, 6)] and j.pontas == (2, 6)
    j.maos[ATLAS] = [(1, 2), (5, 5)]
    j.aplicar_atlas(("jogar", 0, "esq"))
    assert j.mesa[0] == (1, 2) and j.pontas == (1, 6)
    with pytest.raises(Invalido):
        j.jogar_humano(("jogar", 0, "dir"))            # (0, 1) não encaixa no 6


def test_domino_trancado_conta_pontos():
    j = domino.Domino("medio", random.Random(1))
    j.mesa = [(6, 6)]
    j.monte = []
    j.maos[HUMANO] = [(0, 1)]
    j.maos[ATLAS] = [(2, 3), (4, 5)]
    j.vez = HUMANO
    with pytest.raises(Invalido):
        j.jogar_humano("comprar")
    j.jogar_humano("passar")
    lance = j.lance_atlas()
    assert lance == ("passar",)
    j.aplicar_atlas(lance)
    assert j.vencedor == HUMANO                        # 1 ponto contra 14
    assert {6} <= j.falta_humano


def test_ludo_guarda_o_movimento_para_a_animacao(app):
    j = ludo.Ludo("medio", random.Random(1))
    j.peoes[HUMANO][0] = 30
    j.peoes[ATLAS][0] = 1                              # absoluta 27; +3 cai na 30 (comum)
    j.vez = ATLAS
    j.aplicar_atlas((3, 0))
    assert j.mov == {"quem": ATLAS, "i": 0, "de": 1, "para": 4, "rolou": True,
                     "comidos": [(0, 30)]}
    assert j.peoes[HUMANO][0] == ludo.BASE and j.quem_dado == ATLAS
    desenhar(j, app)                                   # pulando casa a casa e o comido voltando
    # o usuário rola, escolhe o peão: o movimento não repete o giro do dado
    j = ludo.Ludo("medio", random.Random(1))
    j.peoes[HUMANO] = [3, 10, ludo.BASE, ludo.BASE]
    j.rng = random.Random(0)
    while True:
        j.dado, j.vez = None, HUMANO
        ev = j.jogar_humano("dado")
        if j.dado:
            break
    assert j.quem_dado == HUMANO and j.mov is None and not ev.alvos
    j.jogar_humano(("peao", j.lances(HUMANO, j.dado)[0]))
    assert j.mov["rolou"] is False
    from PySide6.QtCore import QRectF
    ret = QRectF(40, 110, 1100, 760)
    assert j.clique(*_xy(j._dado_ret(ret).center()), ret) == "dado"


def _xy(pt_):
    return pt_.x(), pt_.y()


def test_minado_lembra_as_casas_da_cascata_para_animar(app):
    j = minado.Minado("medio", random.Random(3))
    j.jogar_humano((0, 0))
    assert set(j.recem) == set(j.abertas) and j.recem[(0, 0)] == 0
    assert all(0 <= v <= 0.5 for v in j.recem.values())
    from PySide6.QtCore import QRectF
    ret = QRectF(40, 110, 1100, 760)
    fechada = next(c for c in j._fechadas())
    pto = j.centro_alvo(fechada, ret)
    j.vez = HUMANO
    assert j.chave_hover(pto.x(), pto.y(), ret) == fechada
    aberta = (0, 0)
    pto = j.centro_alvo(aberta, ret)
    assert j.chave_hover(pto.x(), pto.y(), ret) is None   # aberta não acende
    j.vencedor = ATLAS
    j.explodiu = next(iter(j.minas))
    desenhar(j, app)                                   # fim: minas aparecendo em onda


def test_naval_mira_so_no_mar_do_atlas(app):
    from PySide6.QtCore import QRectF
    j = pronta(naval.Naval("medio", random.Random(5)))
    ret = QRectF(40, 110, 1100, 760)
    pto = j.ponto_demo(ret)
    rc = j.chave_hover(pto.x(), pto.y(), ret)
    assert rc is not None and j.clique(pto.x(), pto.y(), ret) == rc
    j.jogar_humano(rc)
    assert j.chave_hover(pto.x(), pto.y(), ret) is None   # vez do Atlas: sem mira
    g, casa = j._grades(ret)[HUMANO]
    assert j.clique(g.center().x(), g.center().y(), ret) is None   # a própria frota não é alvo


def test_png_da_batalha_naval(app):
    j = pronta(naval.Naval("medio", random.Random(11)))
    r = random.Random(2)
    for _ in range(14):
        if j.vez == ATLAS:
            j.aplicar_atlas(j.lance_atlas())
        else:
            j.jogar_humano(acao_naval(j, r))
    j.vencedor = HUMANO                                 # fim: a frota do Atlas aparece inteira
    desenhar(j, app, PNG)
    assert os.path.exists(PNG)


# ------------------------------------------------------------------ naval: montagem da frota
def _encosta(navios):
    for i, n in enumerate(navios):
        for casa in n:
            for v in [casa, *naval.vizinhos8(*casa)]:
                if any(v in m for k, m in enumerate(navios) if k != i):
                    return True
    return False


def test_naval_comeca_montando_e_atlas_espera():
    j = naval.Naval("medio", random.Random(1), humano_comeca=False)
    assert j.montando and j.navios[HUMANO] == [] and len(j.navios[ATLAS]) == len(naval.FROTA)
    assert not j.atlas_age()                           # o Atlas não atira na montagem
    with pytest.raises(Invalido):
        j.aplicar_atlas((0, 0))
    assert j.status() == "Monte sua frota!" and "posicionando" in j.resumo()
    assert "sorteia" in j.voz


def test_naval_colocar_girar_e_recusar_encostado():
    j = naval.Naval("medio", random.Random(1))
    ev = j.jogar_humano(("por", 0, 0))                  # encouraçado deitado em A1..D1
    assert j.montagem[0] == [(0, 0), (0, 1), (0, 2), (0, 3)] and "encouraçado" in ev.texto
    assert j.ultimo is None and j.n_lances == 0        # montagem não é lance
    with pytest.raises(Invalido):                      # encosta embaixo
        j.jogar_humano(("por", 1, 2))
    with pytest.raises(Invalido):                      # encosta na diagonal (E2 toca D1)
        j.jogar_humano(("por", 1, 4))
    with pytest.raises(Invalido):                      # sai do mar (F1 + 3 = I1)
        j.jogar_humano(("por", 0, 6))
    assert j.montagem[1] is None
    j.jogar_humano("girar")
    assert j.horizontal is False
    j.jogar_humano(("por", 2, 7))                       # cruzador em pé em H3..H5
    assert j.montagem[1] == [(2, 7), (3, 7), (4, 7)]
    assert j.cabe(6, 0, 3, True) and not j.cabe(5, 7, 2, False)
    j.jogar_humano(("por", 6, 0, True))                 # a fala pode mandar a orientação junto
    assert j.montagem[2] == [(6, 0), (6, 1), (6, 2)] and j.horizontal
    # clicar num navio posto tira ele de volta e ele vira o próximo a pôr
    j.jogar_humano(("tirar", 1))
    assert j.montagem[1] is None and j.peca_atual() == 1
    with pytest.raises(Invalido):
        j.jogar_humano("pronto")                        # falta navio
    assert j.montando


def test_naval_sortear_pronto_e_partida():
    for s in range(20):
        j = naval.Naval("dificil", random.Random(s), humano_comeca=s % 2 == 0)
        j.jogar_humano(("por", 3, 3))
        j.jogar_humano("sortear")                       # sortear refaz a frota inteira
        assert all(n is not None for n in j.montagem) and not _encosta(j.montagem)
        assert sorted(len(n) for n in j.montagem) == sorted(naval.FROTA)
        assert [len(n) for n in j.montagem] == list(naval.FROTA)   # índices batem com FROTA
        with pytest.raises(Invalido):
            j.jogar_humano(("por", 0, 0))               # frota completa
        ev = j.jogar_humano("pronto")
        assert not j.montando and "começou" in ev.texto
        assert j.navios[HUMANO] == j.montagem
        assert j.atlas_age() == (s % 2 == 1)           # agora sim o Atlas joga (se começa)
        assert "sorteia" not in j.voz and j.status() in ("Sua vez!", "Minha vez…")


def test_naval_montar_na_mao_e_jogar_ate_o_fim():
    j = naval.Naval("medio", random.Random(7))
    for r, c, hor in ((0, 0, True), (2, 0, True), (2, 5, False), (7, 0, True), (6, 7, False)):
        j.jogar_humano(("por", r, c, hor))
    assert not _encosta(j.montagem)
    j.jogar_humano("pronto")
    r = random.Random(3)
    while not j.terminou:
        if j.atlas_age():
            j.aplicar_atlas(j.copia().lance_atlas())
        else:
            j.jogar_humano(acao_naval(j, r))
    assert j.vencedor in (HUMANO, ATLAS)


def test_naval_limpar_e_fala_da_montagem():
    j = naval.Naval("medio", random.Random(2))
    assert j.acao_falada("sorteia pra mim") == "sortear"
    assert j.acao_falada("coloca pra mim") == "sortear"
    assert j.acao_falada("gira o navio") == "girar"
    assert j.acao_falada("põe no B5") == ("por", 4, 1, None)
    assert j.acao_falada("B5 vertical") == ("por", 4, 1, False)
    assert j.acao_falada("deixa em pé") == ("orientar", False)
    assert j.acao_falada("pronto, pode começar") == "pronto"
    assert j.acao_falada("limpa tudo") == "limpar"
    with pytest.raises(Invalido):
        j.acao_falada("hmm sei lá")
    with pytest.raises(Invalido):
        j.jogar_humano("limpar")                        # mar vazio
    j.jogar_humano("sortear")
    j.jogar_humano("limpar")
    assert all(n is None for n in j.montagem)
    with pytest.raises(Invalido):
        j.jogar_humano((3, 3))                          # tiro antes do Pronto não vale
    j.jogar_humano("sortear")
    j.jogar_humano("pronto")
    assert j.acao_falada("B5") == (4, 1)               # na partida, B5 é tiro


def test_naval_montagem_clique_hover_tecla_e_botao_direito(app):
    from PySide6.QtCore import QRectF
    ret = QRectF(40, 110, 1100, 760)
    j = naval.Naval("medio", random.Random(4))
    g, casa = j._grades(ret)[HUMANO]

    def centro(r, c):
        return g.left() + (c + 0.5) * casa, g.top() + (r + 0.5) * casa

    assert j.chave_hover(*centro(1, 1), ret) == ("casa", (1, 1), True)
    assert j.clique(*centro(1, 1), ret) == ("por", 1, 1)
    j.jogar_humano(j.clique(*centro(1, 1), ret))
    assert j.chave_hover(*centro(1, 3), ret) == ("tirar", 0)      # sobre o navio: tira
    assert j.clique(*centro(1, 3), ret) == ("tirar", 0)
    assert j.acao_tecla("R") == "girar" and j.acao_tecla("T") is None
    assert j.clique_direito(*centro(5, 5), ret) == "girar"
    bt = j._botoes(ret)
    for nome in ("girar", "sortear", "pronto"):
        pto = bt[nome].center()
        assert j.chave_hover(pto.x(), pto.y(), ret) == ("botao", nome)
        assert j.clique(pto.x(), pto.y(), ret) == nome
    # o mar do Atlas não existe na montagem (no lugar dele fica o estaleiro)
    ga, ca = j._grades(ret)[ATLAS]
    pto = ga.topLeft()
    assert j.clique(pto.x() + 2, pto.y() + 2, ret) is None
    j.jogar_humano("sortear")
    j.jogar_humano("pronto")
    assert j.acao_tecla("R") is None and j.clique_direito(*centro(5, 5), ret) is None


def test_png_da_montagem_naval(app, tmp_path):
    from PySide6.QtCore import QPointF, QRectF
    j = naval.Naval("medio", random.Random(4))
    ret = QRectF(40, 110, 1100, 760)
    g, casa = j._grades(ret)[HUMANO]
    j.jogar_humano(("por", 0, 1))
    j.jogar_humano(("por", 2, 6, False))
    for mouse in (QPointF(g.left() + 3.5 * casa, g.top() + 4.5 * casa),   # verde: cabe
                  QPointF(g.left() + 2.5 * casa, g.top() + 1.5 * casa),   # vermelho: encosta
                  QPointF(g.left() + 7.5 * casa, g.top() + 0.5 * casa)):  # vermelho: sai do mar
        j.mouse = mouse
        k = j.chave_hover(mouse.x(), mouse.y(), ret)
        assert k is not None and k[0] == "casa"
    j.jogar_humano("sortear")                           # navios caindo na água (animação)
    desenhar(j, app, str(tmp_path / "naval_montagem.png"))
    assert (tmp_path / "naval_montagem.png").exists()
