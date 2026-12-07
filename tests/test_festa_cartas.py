"""Testes do modo festa: memória, cartas coloridas, truco, forca, stop, quiz e qual é o filme.

Rodar (leve):  QT_QPA_PLATFORM=offscreen PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_festa_cartas.py
Nada aqui abre janela nem chama o Haiku.
"""
import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from hud.miniapps.festa import icones
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Invalido
from hud.miniapps.festa.jogos.filme import Filme
from hud.miniapps.festa.jogos.forca import Forca
from hud.miniapps.festa.jogos.memoria import Memoria
from hud.miniapps.festa.jogos.quiz import Quiz
from hud.miniapps.festa.jogos.stop import LISTAS, Stop
from hud.miniapps.festa.jogos.truco import Truco
from hud.miniapps.festa.jogos.uno import Uno

NIVEIS = ("facil", "medio", "dificil")
PNG = "/tmp/claude-1000/-home-user-Atlas/2b09daef-8668-486b-8c79-8116b0134d56/scratchpad/festa_memoria.png"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------------ jogadas aleatórias do usuário
def acao_humano(j, rng):
    if isinstance(j, Memoria):
        return rng.choice([i for i in range(20) if j._pode(i)])
    if isinstance(j, Uno):
        if j.escolhendo_cor:
            return ("cor", rng.choice(["vermelho", "amarelo", "verde", "azul"]))
        boas = j.jogaveis(HUMANO)
        if boas and rng.random() < 0.85:
            return ("carta", rng.choice(boas))
        return ("passar",) if j.comprou else ("comprar",)
    if isinstance(j, Truco):
        if j.pendente:
            return rng.choice([("aceito",), ("corro",), ("aceito",)])
        if j._pode_pedir(HUMANO) and rng.random() < 0.15:
            return ("truco",)
        return ("carta", rng.randrange(len(j.maos[HUMANO])))
    if isinstance(j, Forca):
        return ("letra", rng.choice([l for l in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                                     if l not in j.chutes and l not in j.erradas]))
    if isinstance(j, Stop):
        if j.fase == "conferir":
            return ("conferir_local",)
        if rng.random() < 0.1:
            return ("stop",)
        cat = rng.choice(list(LISTAS))
        ops = [w for w in LISTAS[cat] if j._comeca(w)] or ["x"]
        return ("palavras", [(cat, rng.choice(ops))])
    if isinstance(j, Quiz):
        return rng.randrange(4)
    if isinstance(j, Filme):
        if rng.random() < 0.3 and j.vistas < 4:
            return ("dica",)
        return ("opcao", rng.randrange(4))
    raise AssertionError(j)


def lance_legal(j, lance):
    """O lance que o Atlas calculou vale na posição atual?"""
    if isinstance(j, Memoria):
        return j._pode(lance)
    if isinstance(j, Uno):
        return lance == ("comprar",) and not j.jogaveis(ATLAS) or \
            lance[0] == "carta" and j.pode(j.maos[ATLAS][lance[1]])
    if isinstance(j, Truco):
        if j.pendente:
            return lance[0] in ("aceito", "corro", "aumento")
        if lance[0] == "truco":
            return j._pode_pedir(ATLAS)
        return lance[0] == "carta" and 0 <= lance[1] < len(j.maos[ATLAS]) and j.vez_carta == ATLAS
    return True


def partida(j, rng, passos=3000):
    for _ in range(passos):
        if j.terminou:
            return j
        if j.precisa_limpar:
            j.limpar()
            continue
        if j.atlas_age():
            lance = j.copia().lance_atlas()
            assert lance_legal(j, lance), (type(j).__name__, lance)
            j.aplicar_atlas(lance)
            continue
        try:
            j.jogar_humano(acao_humano(j, rng))
        except Invalido:
            if isinstance(j, (Stop, Filme)):
                continue                         # corrida: às vezes a vez é só do Atlas
            raise
    raise AssertionError(f"{type(j).__name__} não terminou")


@pytest.mark.parametrize("classe", [Memoria, Uno, Truco, Forca, Stop, Quiz, Filme])
@pytest.mark.parametrize("nivel", NIVEIS)
def test_partidas_inteiras(classe, nivel):
    for semente in range(4):
        rng = random.Random(semente)
        j = partida(classe(nivel, random.Random(100 + semente), humano_comeca=semente % 2 == 0), rng)
        assert j.vencedor in (HUMANO, ATLAS, EMPATE)
        assert j.resumo()


# ------------------------------------------------------------------ memória
def test_memoria_par_joga_de_novo_e_erro_limpa():
    j = Memoria("medio", random.Random(1))
    a = 0
    b = next(i for i in range(1, 20) if j.cartas[i] == j.cartas[a])
    c = next(i for i in range(1, 20) if j.cartas[i] != j.cartas[a])
    ev = j.jogar_humano(a)
    j.jogar_humano(b)
    assert j.pares[HUMANO] == 1 and j.vez == HUMANO and a in j.achadas
    d = next(i for i in range(20) if i not in j.achadas and i != c and j.cartas[i] != j.cartas[c])
    j.jogar_humano(c)
    j.jogar_humano(d)
    assert j.precisa_limpar and j.vez == ATLAS and not j.atlas_age()
    with pytest.raises(Invalido):
        j.jogar_humano(5)
    j.limpar()
    assert j.abertas == [] and j.atlas_age()
    assert ev.quem == HUMANO


def test_memoria_atlas_nao_espia():
    """Trocar os símbolos das cartas que ninguém viu não muda a escolha do Atlas."""
    for semente in range(20):
        j = Memoria("dificil", random.Random(semente), humano_comeca=False)
        j.aplicar_atlas(j.lance_atlas())
        aberta = j.abertas[0]
        escolhas = set()
        for troca in range(2):
            c = j.copia()
            c.rng = random.Random(7)
            if troca:
                nunca_vistas = [i for i in range(20) if i not in c.vistas]
                simbolos = [c.cartas[i] for i in nunca_vistas]
                random.Random(semente).shuffle(simbolos)
                for i, s in zip(nunca_vistas, simbolos):
                    c.cartas[i] = s
            escolhas.add(c.lance_atlas())
        assert len(escolhas) == 1
        assert aberta not in escolhas


def test_memoria_dificil_lembra_e_acha_par():
    j = Memoria("dificil", random.Random(3))
    a = 0
    b = next(i for i in range(1, 20) if j.cartas[i] == j.cartas[a])
    outra = next(i for i in range(1, 20) if j.cartas[i] != j.cartas[a] and i != b)
    j.jogar_humano(a)
    j.jogar_humano(outra)                      # errou: o Atlas viu as duas
    j.limpar()
    j.abertas = [b]                           # o Atlas virou a parceira da carta a
    assert j.lance_atlas() == a


# ------------------------------------------------------------------ cartas coloridas
def test_uno_jogada_legal_e_compra():
    j = Uno("medio", random.Random(2))
    j.maos[HUMANO] = [("azul", "5"), ("verde", "7")]
    j.descarte = [("vermelho", "5")]
    j.cor_atual = "vermelho"
    with pytest.raises(Invalido):
        j.jogar_humano(("carta", 1))           # verde 7 em vermelho 5 não vale
    with pytest.raises(Invalido):
        j.jogar_humano(("passar",))            # tem carta boa: não pode passar sem comprar
    j.jogar_humano(("carta", 0))               # azul 5 vale pelo número
    assert j.cor_atual == "azul" and j.vez == ATLAS
    j.vez = HUMANO
    j.maos[HUMANO] = [("verde", "7"), ("verde", "8")]
    n = len(j.maos[HUMANO])
    j.jogar_humano(("comprar",))
    assert len(j.maos[HUMANO]) == n + 1
    with pytest.raises(Invalido):
        j.jogar_humano(("comprar",))


def test_uno_mais_quatro_compra_e_perde_a_vez():
    j = Uno("medio", random.Random(4))
    j.maos[HUMANO] = [("preto", "+4"), ("azul", "1")]
    n_atlas = len(j.maos[ATLAS])
    j.jogar_humano(("carta", 0))
    assert j.escolhendo_cor and not j.atlas_age()
    j.jogar_humano(("cor", "verde"))
    assert len(j.maos[ATLAS]) == n_atlas + 4
    assert j.cor_atual == "verde" and j.vez == HUMANO
    assert j.acao_falada("compro") == ("comprar",)


def test_uno_fala_cor():
    j = Uno("medio", random.Random(4))
    j.maos[HUMANO] = [("preto", "curinga"), ("azul", "1")]
    j.jogar_humano(("carta", 0))
    assert j.acao_falada("amarelo") == ("cor", "amarelo")


# ------------------------------------------------------------------ truco
def _truco_pronto(vira=("4", "paus")):
    j = Truco("medio", random.Random(5))
    j.vira = vira
    j.manilha = "5"
    return j


def test_truco_manilha_ganha_do_tres():
    j = _truco_pronto()
    assert j.forca(("5", "ouros")) > j.forca(("3", "paus"))
    assert j.forca(("5", "paus")) > j.forca(("5", "copas"))      # zap
    j.maos = {HUMANO: [("3", "paus"), ("4", "ouros"), ("6", "copas")],
              ATLAS: [("5", "ouros"), ("4", "copas"), ("6", "ouros")]}
    j.vez = j.vez_carta = j.lider = HUMANO
    j.jogar_humano(("carta", 0))
    j.aplicar_atlas(("carta", 0))
    assert j.vazas == [ATLAS]


def test_truco_aceito_vale_tres_e_correr_entrega():
    j = _truco_pronto()
    j.maos = {HUMANO: [("3", "paus"), ("3", "ouros"), ("2", "copas")],
              ATLAS: [("4", "espadas"), ("4", "copas"), ("6", "ouros")]}
    j.vez = j.vez_carta = j.lider = HUMANO
    j.jogar_humano(("truco",))
    assert j.vez == ATLAS and j.pendente["valor"] == 3
    j.aplicar_atlas(("aceito",))
    assert j.valor == 3 and j.vez == HUMANO
    for k in range(2):
        j.jogar_humano(("carta", 0))
        j.aplicar_atlas(("carta", 0))
        if j.precisa_limpar and j._depois == "vaza":
            j.limpar()
    assert j.pontos[HUMANO] == 3
    # agora o Atlas pede e o usuário corre: o Atlas leva o valor de antes (1)
    j.limpar()
    j.vez = j.vez_carta = ATLAS
    j.aplicar_atlas(("truco",))
    j.jogar_humano(("corro",))
    assert j.pontos[ATLAS] == 1


def test_truco_fala():
    j = _truco_pronto()
    assert j.acao_falada("truco!") == ("truco",)
    j.pendente = {"quem": ATLAS, "valor": 3}
    assert j.acao_falada("aceito") == ("aceito",)
    assert j.acao_falada("corro") == ("corro",)
    assert j.acao_falada("seis!") == ("aumento",)


# ------------------------------------------------------------------ forca
def test_forca_acento_vitoria_e_derrota():
    j = Forca("medio", random.Random(1))
    j.palavra, j.base = "jacaré", "JACARE"
    ev = j.jogar_humano(("letra", "e"))
    assert "E" in j.chutes and ev.quem == HUMANO
    j.jogar_humano(("letra", "A"))
    assert "J _ C _ R É".replace("_", "_") and "_" in j.mascara()
    j.jogar_humano(j.acao_falada("é jacare"))
    assert j.vencedor == HUMANO
    k = Forca("medio", random.Random(1))
    k.palavra, k.base = "uva", "UVA"
    for l in "BCDFGH":
        k.jogar_humano(("letra", l))
    assert k.vencedor == ATLAS and k.vidas == 0
    with pytest.raises(Invalido):
        k.jogar_humano(("letra", "U"))


def test_forca_fala_letra():
    j = Forca("facil", random.Random(1))
    assert j.acao_falada("letra a") == ("letra", "A")
    assert j.acao_falada("erre") == ("letra", "R")


# ------------------------------------------------------------------ stop
def test_stop_conferir_pontua():
    j = Stop("medio", random.Random(3))
    j.letra = "B"
    j.jogar_humano(j.acao_falada("animal: baleia, cor branco"))
    j.jogar_humano(j.acao_falada("nome Bruno"))
    with pytest.raises(Invalido):
        j.jogar_humano(j.acao_falada("objeto: caneta"))       # não começa com B
    j.respostas[ATLAS] = {"animal": "baleia", "comida": "banana"}
    j.jogar_humano(j.acao_falada("stop"))
    assert j.fase == "conferir"
    assert j.a_conferir() == {"animal": "baleia", "cor": "branco", "nome": "Bruno"}
    j.conferir({"animal": True, "cor": True, "nome": False})
    assert j.ganho[HUMANO] == 5 + 10          # baleia repetida (5) + branco (10); Bruno inválido
    assert j.ganho[ATLAS] == 5 + 10
    assert j.precisa_limpar
    j.limpar()
    assert j.fase == "jogando" and j.n_rodada == 2


def test_stop_lance_velho_nao_vale():
    j = Stop("dificil", random.Random(3))
    lance = j.copia().lance_atlas()
    j.jogar_humano(("stop",))
    antes = dict(j.respostas[ATLAS])
    j.aplicar_atlas(lance)
    assert j.respostas[ATLAS] == antes


# ------------------------------------------------------------------ quiz
def test_quiz_pontos():
    j = Quiz("dificil", random.Random(2))
    certa, atlas = j.certa, j.escolha_atlas
    j.jogar_humano(certa)
    assert j.pontos[HUMANO] == 1 and j.pontos[ATLAS] == (1 if atlas == certa else 0)
    with pytest.raises(Invalido):
        j.jogar_humano(0)                      # está mostrando a resposta
    j.limpar()
    errada = (j.certa + 1) % 4
    j.jogar_humano(errada)
    assert j.pontos[HUMANO] == 1
    assert j.acao_falada("letra c") == 2


# ------------------------------------------------------------------ filme
def test_filme_rodada_velha_descartada():
    j = Filme("dificil", random.Random(4))
    j.vistas = 3
    lance = j.copia().lance_atlas()           # o Atlas ia responder
    assert lance[0] == "resposta"
    j.jogar_humano(("opcao", j.certa))         # o usuário acertou antes
    assert j.pontos[HUMANO] == 1
    j.limpar()
    j.aplicar_atlas(lance)
    assert j.pontos[ATLAS] == 0


def test_filme_errou_fica_fora():
    j = Filme("medio", random.Random(4))
    j.jogar_humano(("opcao", (j.certa + 1) % 4))
    assert HUMANO in j.fora
    with pytest.raises(Invalido):
        j.jogar_humano(("opcao", j.certa))
    assert j.atlas_age()


# ------------------------------------------------------------------ desenho
@pytest.mark.parametrize("classe", [Memoria, Uno, Truco, Forca, Stop, Quiz, Filme])
def test_desenha(app, classe):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    j = classe("medio", random.Random(1))
    rng = random.Random(1)
    img = QImage(1600, 900, QImage.Format_ARGB32)
    ret = QRectF(40, 110, 1100, 760)
    for passo in range(12):
        img.fill(0)
        p = QPainter(img)
        for anim in (None, 0.3, 0.7):
            j.desenhar(p, ret, anim)
        j.mouse = j.ponto_demo(ret)                    # com hover também
        j.desenhar(p, ret, None)
        j.mouse = None
        assert icones.desenhar(p, classe.id, QRectF(0, 0, 260, 146), 1.0, 0.5)
        p.end()
        if j.terminou:
            break
        if j.precisa_limpar:
            j.limpar()
        elif j.atlas_age():
            j.aplicar_atlas(j.copia().lance_atlas())
        else:
            try:
                acao = acao_humano(j, rng)
                # o clique na área do jogo nunca quebra
                j.clique(600, 500, ret)
                j.jogar_humano(acao)
            except Invalido:
                pass
    assert j.status()


def test_png_memoria(app):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.festa import pintura as pt
    j = Memoria("medio", random.Random(8))
    pares = {}
    for i, s in enumerate(j.cartas):
        pares.setdefault(s, []).append(i)
    a, b = pares[0]
    j.jogar_humano(a)
    j.jogar_humano(b)
    c, d = pares[1]
    j.vez = ATLAS
    j.aplicar_atlas(c)
    j.aplicar_atlas(d)
    j.vez = HUMANO
    j.jogar_humano(pares[2][0])
    j.vez, j.abertas = ATLAS, []
    j.aplicar_atlas(pares[3][0])
    img = QImage(1600, 900, QImage.Format_ARGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    pt.fundo(p, QRectF(0, 0, 1600, 900))
    j.desenhar(p, QRectF(40, 110, 1100, 760), 0.35)
    p.end()
    os.makedirs(os.path.dirname(PNG), exist_ok=True)
    assert img.save(PNG)


# ------------------------------------------------------------------ cartas desenhadas (cartas.py)
def test_cartas_vetoriais_sem_fonte_de_simbolo(app):
    """Naipes e símbolos são caminhos (nada de ♠ ★ ⇄ de fonte) e as faces ficam no cache."""
    import inspect
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QImage, QPainter
    from hud.miniapps.festa import cartas as K
    from hud.miniapps.festa.jogos import truco, uno
    for mod in (K, truco, uno):
        fonte = inspect.getsource(mod)
        assert not any(ch in fonte for ch in "♠♣♥♦★⊘⇄")
    for n in ("copas", "ouros", "espadas", "paus"):
        r = K.naipe_path(n, QPointF(50, 50), 20).boundingRect()
        assert 30 < r.width() < 50 and 30 < r.height() < 50
    K._CACHE.clear()
    img = QImage(400, 300, QImage.Format_ARGB32)
    p = QPainter(img)
    for cor in uno.CORES + ("preto",):
        for v in ("0", "7", "pula", "inverte", "+2", "curinga", "+4"):
            if (cor == "preto") != (v in uno.CURINGAS):
                continue
            K.carta(p, QRectF(10, 10, 112, 162), K.face_cores(cor, v), 4, levanta=0.5)
    for v in truco.ORDEM:
        K.carta(p, QRectF(150, 10, 120, 175), K.face_baralho(v, "paus", v == "3"), -3)
    K.carta(p, QRectF(280, 10, 96, 140), K.VERSO, 90, sx=0.4)
    n = len(K._CACHE)
    K.carta(p, QRectF(10, 10, 112, 162), K.face_cores("azul", "7"))      # já pintada: só copia
    p.end()
    assert len(K._CACHE) == n and n == 4 * 5 + 2 + len(truco.ORDEM) + 1


def test_uno_hover_e_carta_voando(app):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    j = Uno("medio", random.Random(2))
    ret = QRectF(40, 110, 1100, 760)
    j.vez = HUMANO
    j.maos[HUMANO][0] = (j.cor_atual, "5")              # garante uma que serve
    pto = j.ponto_demo(ret)
    assert j.chave_hover(pto.x(), pto.y(), ret) == ("carta", j.jogaveis(HUMANO)[0])
    img = QImage(1600, 900, QImage.Format_ARGB32)
    j.jogar_humano(("carta", 0))
    assert j.ultimo.alvos == ["descarte"]
    j.vez = ATLAS
    ev = j.aplicar_atlas(j.copia().lance_atlas())
    p = QPainter(img)
    for anim in (0.05, 0.25, 0.5, 0.9, None):          # a carta do Atlas vira no meio do voo
        j.desenhar(p, ret, anim)
    p.end()
    assert ev.quem == ATLAS and Uno.sem_gotinha and Truco.sem_gotinha


def test_truco_vencedora_da_vaza_e_botoes(app):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    j = Truco("medio", random.Random(3))
    ret = QRectF(40, 110, 1100, 760)
    j.vez = j.vez_carta = HUMANO
    pto = j.ponto_demo(ret)
    assert j.chave_hover(pto.x(), pto.y(), ret) == ("carta", 0)
    b = j._botoes(ret)[("truco",)][0]
    assert j.clique(b.center().x(), b.center().y(), ret) == ("truco",)
    j.jogar_humano(("carta", 0))
    j.aplicar_atlas(("carta", 0))
    assert j.precisa_limpar and j.mesa[HUMANO] and j.mesa[ATLAS]
    img = QImage(1600, 900, QImage.Format_ARGB32)
    p = QPainter(img)
    for anim in (0.2, 0.6, None):
        j.desenhar(p, ret, anim)
    p.end()
