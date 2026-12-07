"""Testes do mini-app de xadrez (Python puro, Qt offscreen, sem Stockfish).

Rodar (leve):  PYTHONPATH=. nice -n 19 .venv/bin/python -m pytest -q tests/test_xadrez.py
O print do tabuleiro vai para a pasta temporária (caminho aparece com -s).
"""
import os
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import chess
import pytest

from hud.miniapps.xadrez import motor
from hud.miniapps.xadrez.motor import (AdversarioSimples, LanceInvalido, Partida,
                                       interpretar_lance)


@pytest.fixture(autouse=True)
def pasta_temporaria(tmp_path):
    antes = motor.PASTA_DADOS
    motor.PASTA_DADOS = tmp_path
    yield tmp_path
    motor.PASTA_DADOS = antes


def _lance(board, texto):
    return board.san(interpretar_lance(board, texto))


def test_lances_em_portugues():
    b = chess.Board()
    assert _lance(b, "peão e4") == "e4"
    assert _lance(b, "e quatro") == "e4"
    assert _lance(b, "cavalo f3") == "Nf3"
    assert _lance(b, "Nf3") == "Nf3"
    assert _lance(b, "g1f3") == "Nf3"
    assert _lance(b, "cavalo de g1 para f3") == "Nf3"
    b.push_san("e4"); b.push_san("d5")
    assert _lance(b, "peão come d5") == "exd5"
    assert _lance(b, "Peão come D5!") == "exd5"
    # roque pequeno
    b = chess.Board("r3k2r/pppqbppp/2np1n2/4p3/2B1P1b1/2NP1N2/PPPBQPPP/R3K2R w KQkq - 0 1")
    assert _lance(b, "roque pequeno") == "O-O"
    assert _lance(b, "roque grande") == "O-O-O"
    # dama
    b = chess.Board("4k3/8/8/8/8/8/8/3QK3 w - - 0 1")
    assert _lance(b, "dama d8") == "Qd8+"
    assert _lance(b, "rainha d8") == "Qd8+"
    # promoção falada vira dama por padrão; "vira cavalo" escolhe
    b = chess.Board("8/4P3/8/8/8/8/k7/4K3 w - - 0 1")
    assert _lance(b, "peão e8") == "e8=Q"
    assert _lance(b, "e8 vira cavalo") == "e8=N"
    # ambíguo e impossível dão mensagem em português
    b = chess.Board("4k3/8/8/8/8/8/8/1N2KN2 w - - 0 1")
    with pytest.raises(LanceInvalido, match="Qual"):
        interpretar_lance(b, "cavalo d2")
    assert _lance(b, "cavalo de b1 d2") == "Nbd2"
    with pytest.raises(LanceInvalido):
        interpretar_lance(chess.Board(), "torre a5")


def test_mate_do_pastor():
    p = Partida("brancas", "medio", usar_stockfish=False)
    for humano, atlas in [("peão e4", "e5"), ("bispo c4", "Nc6"), ("dama h5", "Nf6")]:
        j = p.jogar_humano(humano)
        assert j.ok, j.mensagem
        p.board.push_san(atlas)          # força as respostas do Atlas
    j = p.jogar_humano("dama come f7")
    assert j.ok and j.san == "Qxf7#"
    e = p.estado()
    assert e["mate"] and e["fim"] and e["vencedor"] == "humano"
    assert "Xeque-mate" in j.comentario
    assert "ganhou" in p.frase_estado()
    assert not p.jogar_humano("e4").ok      # depois do fim não joga mais


def test_desfazer_e_resposta_do_atlas():
    p = Partida("brancas", "facil", usar_stockfish=False, semente=3)
    assert p.jogar_humano("e4").ok
    r = p.jogar_atlas()
    assert r.ok and r.mensagem.startswith("Eu jogo")
    assert len(p.board.move_stack) == 2
    d = p.desfazer()
    assert d.ok and len(p.board.move_stack) == 0 and p.vez_do_humano


def test_adversario_simples_lance_legal_e_comentarios():
    for nivel in ("facil", "medio", "dificil"):
        b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 2 3")
        mv = AdversarioSimples(nivel, semente=1).escolher(b)
        assert mv in b.legal_moves
    # difícil defende o mate em f7
    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR b KQkq - 3 3")
    mv = AdversarioSimples("dificil", semente=1).escolher(b)
    b.push(mv)
    assert not _mate_em_um(b)
    # deixar a dama de graça é capivarada (a análise fica em comentario.py)
    p = Partida("brancas", "medio", usar_stockfish=False)
    p.board = chess.Board("4k3/8/8/4p3/8/8/8/3QK3 w - - 0 1")
    j = p.jogar_humano("dama d4")
    assert j.ok and j.antes is not None
    a = p.analisar(j.antes, chess.Move.from_uci(j.uci))
    assert a.classe == "capivarada" and a.deixou == chess.QUEEN
    # comer peça de graça: o comentário rápido (sem motor) só conta o fato
    p.board = chess.Board("4k3/8/8/3n4/8/8/8/3QK3 w - - 0 1")
    j = p.jogar_humano("dama come d5")
    assert "comeu meu cavalo" in j.comentario


def _mate_em_um(b):
    for m in list(b.legal_moves):
        b.push(m)
        mate = b.is_checkmate()
        b.pop()
        if mate:
            return True
    return False


def test_salva_e_continua(pasta_temporaria):
    p = Partida("pretas", "dificil", usar_stockfish=False)
    p.board.push_san("e4")
    assert p.jogar_humano("peão c5").ok
    caminho = p.salvar()
    assert caminho == pasta_temporaria / "xadrez" / "ultima.pgn"
    q = Partida.carregar(usar_stockfish=False)
    assert q.cor_humano == chess.BLACK and q.nivel == "dificil"
    assert [m.uci() for m in q.board.move_stack] == ["e2e4", "c7c5"]


def test_print_do_tabuleiro_e_ferramentas(pasta_temporaria):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from hud.miniapps.xadrez.ferramentas import ControleXadrez, FERRAMENTAS
    from hud.miniapps.xadrez.janela import JanelaXadrez

    nomes = {f.nome for f in FERRAMENTAS}
    assert nomes == {"abrir_xadrez", "jogar_lance", "desfazer_lance", "dica",
                     "abandonar_partida", "fechar_xadrez", "mudar_nivel_xadrez"}
    assert all(f.para_api()["input_schema"]["type"] == "object" for f in FERRAMENTAS)

    # ferramentas pela thread principal (offscreen)
    c = ControleXadrez(usar_stockfish=False)
    pausas = []
    c.dormir = pausas.append                 # não espera a pausa de verdade
    falas = []
    c.fala.connect(falas.append)
    funcs = {f.nome: f.funcao for f in FERRAMENTAS}
    r = funcs["abrir_xadrez"](cor="brancas", nivel="facil")
    app.processEvents()
    assert r.ok and c.janela is not None
    relogio = [0.0]
    c.janela.relogio = lambda: relogio[0]
    r = funcs["jogar_lance"](lance="peão e4")
    assert r.ok and "respondeu" in r.mensagem and "Comente" in r.mensagem, r.mensagem
    assert len(c.partida.board.move_stack) == 2
    # lance falado: o Haiku já demora, então sem pausa de pensar; o lance virou animação
    assert pausas == []
    app.processEvents()                      # o Atlas jogou numa thread: a animação vem por sinal
    assert c.janela.animando and len(c.janela.board.move_stack) == 1
    relogio[0] = 10.0
    c.janela.avancar_animacao()
    assert not c.janela.animando and c.janela.board.fen() == c.partida.board.fen()
    assert funcs["dica"]().ok
    assert funcs["desfazer_lance"]().ok and not c.partida.board.move_stack
    r = funcs["jogar_lance"](lance="cavalo f6")
    assert not r.ok and "não" in r.mensagem.lower()
    funcs["jogar_lance"](lance="e4")
    r = funcs["fechar_xadrez"]()
    app.processEvents()
    assert r.ok and (pasta_temporaria / "xadrez" / "ultima.pgn").exists()
    r = funcs["abrir_xadrez"](continuar=True)
    assert r.ok and len(c.partida.board.move_stack) == 2
    funcs["fechar_xadrez"]()
    app.processEvents()

    # print: posição com último lance, peça selecionada e casas possíveis
    p = Partida("brancas", "medio", usar_stockfish=False)
    for san in ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "Ng5", "d5", "exd5"]:
        p.board.push_san(san)
    j = JanelaXadrez(p)
    j.mostrar_mensagem("Você comeu meu peão. Boa jogada!")
    app.processEvents()
    j.clicar_casa(chess.F6)          # vez das pretas: o usuário (brancas) não seleciona nada
    assert j.selecionada is None
    p.board.push_san("Na5")
    j.atualizar()
    app.processEvents()
    j.clicar_casa(chess.C4)          # bispo branco: mostra as casas possíveis
    assert j.selecionada == chess.C4 and chess.B5 in j.destinos
    pasta = Path(os.environ.get("ATLAS_PRINT_XADREZ", tempfile.gettempdir()))
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "xadrez_tabuleiro.png"
    assert j.grab().save(str(arquivo))
    print("print do tabuleiro:", arquivo)
    # clique na casa de destino manda o lance UCI
    enviados = []
    j.lance_mouse.connect(enviados.append)
    j.clicar_casa(chess.B5)
    assert enviados == ["c4b5"]
    j.virar()
    assert j.de_baixo == chess.BLACK
    j.close()


# ---------------------------------------------------------------- animação do lance do Atlas

def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _roteiro(fen, uci, de_baixo=chess.WHITE):
    from hud.miniapps.xadrez.janela import RoteiroLance
    b = chess.Board(fen)
    return b, RoteiroLance(b, chess.Move.from_uci(uci), de_baixo)


def _trecho(roteiro, tipo, carrego=0):
    return next(t for t in roteiro.trechos if t.tipo == tipo and t.carrego in (carrego, -1))


def test_roteiro_lance_simples():
    _app()
    b, r = _roteiro(chess.STARTING_FEN, "e2e4")
    assert [t.tipo for t in r.trechos] == ["entrar", "ir", "pegar", "levar", "soltar", "sair"]
    assert 2.0 <= r.duracao <= 3.2
    q0 = r.quadro(0.0)
    assert q0["boneco"]["opac"] == 0.0 and not q0["pecas"] and not q0["ocultas"]
    # o Atlas (brancas) com as brancas embaixo: entra por baixo do tabuleiro
    assert q0["boneco"]["y"] < 0.5
    levar = _trecho(r, "levar")
    meio = r.quadro(levar.inicio + levar.dur / 2)
    assert meio["trecho"] == "levar" and chess.E2 in meio["ocultas"]
    (pc,) = meio["pecas"]
    assert pc["tipo"] == chess.PAWN and pc["alto"] == 1.0 and 1.5 < pc["y"] < 3.5
    assert meio["boneco"]["olhar"][1] > 0          # olha para onde vai (e4)
    fim = r.quadro(r.duracao)
    assert fim["terminou"] and fim["boneco"]["opac"] == 0.0
    (pc,) = fim["pecas"]
    assert (pc["x"], pc["y"], pc["alto"]) == (4.5, 3.5, 0.0)
    # pretas jogando com as brancas embaixo: o bonequinho vem de cima
    _, r = _roteiro("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1", "g8f6")
    assert r.quadro(0.0)["boneco"]["y"] > 8


def test_roteiro_roque_captura_en_passant_e_promocao():
    _app()
    # roque pequeno das pretas: leva o rei e depois a torre
    _, r = _roteiro("r3k2r/pppqbppp/2np1n2/4p3/2B1P1b1/2NP1N2/PPPBQPPP/R3K2R b KQkq - 0 1",
                    "e8g8")
    assert [(c["de"], c["para"], c["tipo"]) for c in r.carregos] == [
        (chess.E8, chess.G8, chess.KING), (chess.H8, chess.F8, chess.ROOK)]
    assert _trecho(r, "pegar", 1).inicio >= _trecho(r, "soltar", 0).fim
    fim = r.quadro(r.duracao)
    assert {(pc["tipo"], pc["x"], pc["y"]) for pc in fim["pecas"]} == {
        (chess.KING, 6.5, 7.5), (chess.ROOK, 5.5, 7.5)}
    assert fim["ocultas"] == {chess.E8, chess.H8}
    # meio do roque: o rei já está em g8 e a torre ainda em h8 (desenhada pelo tabuleiro)
    segundo_ir = [t for t in r.trechos if t.tipo == "ir"][1]
    q = r.quadro(segundo_ir.inicio + 0.05)
    assert chess.H8 not in q["ocultas"] and [pc["tipo"] for pc in q["pecas"]] == [chess.KING]

    # captura: a peça comida pula fora e some antes de a outra chegar
    _, r = _roteiro("rnbqkb1r/pppp1ppp/5n2/4p3/3PP3/8/PPP2PPP/RNBQKBNR b KQkq - 0 3", "f6e4")
    assert r.captura["casa"] == chess.E4 and r.captura["tipo"] == chess.PAWN
    soltar = _trecho(r, "soltar")
    assert r.captura["inicio"] + r.captura["dur"] <= soltar.inicio
    q = r.quadro(r.captura["inicio"] + 0.2)
    comida = [pc for pc in q["pecas"] if pc["comida"]]
    assert comida and comida[0]["opac"] < 1 and chess.E4 in q["ocultas"]
    fim = r.quadro(r.duracao)
    assert [(pc["tipo"], pc["comida"]) for pc in fim["pecas"]] == [(chess.KNIGHT, False)]

    # en passant: o peão comido está do lado, não na casa de chegada
    _, r = _roteiro("rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3", "e5f6")
    assert r.captura["casa"] == chess.F5

    # promoção: chega peão, vira dama quando toca a casa
    _, r = _roteiro("8/8/8/8/8/8/k5p1/4K3 b - - 0 1", "g2g1q")
    assert r.quadro(_trecho(r, "levar").inicio + 0.1)["pecas"][0]["tipo"] == chess.PAWN
    assert r.quadro(r.duracao)["pecas"][0]["tipo"] == chess.QUEEN


def test_janela_anima_lance_do_atlas(pasta_temporaria):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from hud.miniapps.xadrez.janela import JanelaXadrez, retrato_da_partida
    app = _app()

    p = Partida("brancas", "medio", usar_stockfish=False)
    for san in ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "Ng5", "d5", "exd5"]:
        p.board.push_san(san)
    j = JanelaXadrez(p)
    relogio = [100.0]
    j.relogio = lambda: relogio[0]
    terminou = []
    j.animacao_terminou.connect(lambda: terminou.append(True))
    enviados = []
    j.lance_mouse.connect(enviados.append)

    # o Atlas come o peão de d5 com o cavalo (a partida já fica com o lance feito)
    antes = retrato_da_partida(p)["board"]
    p.board.push_san("Nxd5")
    j.animar_lance(antes, "f6d5", retrato_da_partida(p))
    j.atualizar()                       # um redesenho atrasado não pode pular a animação
    app.processEvents()
    assert j.animando and j._timer.isActive()
    assert j.board.fen() == antes.fen()

    # clicar durante a animação não faz nada (nem com a vez "liberada" à força)
    centro_c4 = j._ret_casa(chess.C4).center().toPoint()
    QTest.mouseClick(j, Qt.LeftButton, Qt.NoModifier, centro_c4)
    j.board.turn = chess.WHITE
    j.clicar_casa(chess.C4)
    assert j.selecionada is None and not enviados
    j.board.turn = chess.BLACK

    # print no meio do lance: o bonequinho levando o cavalo, o peão comido pulando fora
    r = j._anim
    levar = next(t for t in r.trechos if t.tipo == "levar")
    relogio[0] = 100.0 + levar.inicio + 0.12
    j.avancar_animacao()
    q = r.quadro(j.tempo_animacao())
    assert q["trecho"] == "levar" and any(pc["comida"] for pc in q["pecas"])
    pasta = Path(os.environ.get("ATLAS_PRINT_XADREZ", tempfile.gettempdir()))
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "xadrez_animacao.png"
    assert j.grab().save(str(arquivo))
    print("print da animação:", arquivo)

    # acaba: mostra a posição nova, para o timer e o mouse volta a funcionar
    relogio[0] = 100.0 + r.duracao + 0.01
    j.avancar_animacao()
    assert not j.animando and not j._timer.isActive() and terminou == [True]
    assert j.board.fen() == p.board.fen() and j.board.peek().uci() == "f6d5"
    QTest.mouseClick(j, Qt.LeftButton, Qt.NoModifier, centro_c4)
    assert j.selecionada == chess.C4

    # roque do Atlas na janela: no fim rei em g8 e torre em f8
    p.board = chess.Board("r3k2r/pppqbppp/2np1n2/4p3/2B1P1b1/2NP1N2/PPPBQPPP/R3K2R b KQkq - 0 1")
    j.atualizar()
    antes = retrato_da_partida(p)["board"]
    p.board.push_san("O-O")
    j.animar_lance(antes, "e8g8", retrato_da_partida(p))
    app.processEvents()
    assert j.animando and j.board.piece_at(chess.E8).piece_type == chess.KING
    relogio[0] += 1.6
    j.avancar_animacao()
    j.grab()                             # desenha um quadro no meio do roque sem erro
    relogio[0] += 10
    j.avancar_animacao()
    assert not j.animando
    assert j.board.piece_at(chess.G8).piece_type == chess.KING
    assert j.board.piece_at(chess.F8).piece_type == chess.ROOK
    j.close()


def test_pausa_de_pensar_por_nivel():
    import random
    from hud.miniapps.xadrez.ferramentas import pausa_pensar
    s = random.Random(1)
    facil = [pausa_pensar("facil", s) for _ in range(50)]
    dificil = [pausa_pensar("dificil", s) for _ in range(50)]
    # só um respiro (antes era 1–2 s): o lance do Atlas sai em ~1 s depois do clique
    assert all(0.4 <= x <= 1.2 for x in facil + dificil)
    assert sum(dificil) / 50 > sum(facil) / 50 + 0.15


# ---------------------------------------------------------------- análise e comentário de verdade

from hud.miniapps.xadrez.comentario import (Analisador, classificar, frase_local,  # noqa: E402
                                            intencao_atlas, montar_analise, pedido_haiku,
                                            tem_notacao)


def _analisar(fen, san):
    b = chess.Board(fen)
    return Analisador().analisar(b, b.parse_san(san))


def test_classificacao_de_posicoes_conhecidas():
    # dama pendurada: capivarada, e o porquê é a dama
    a = _analisar("4k3/8/8/4p3/8/8/8/3QK3 w - - 0 1", "Qd4")
    assert a.classe == "capivarada" and a.deixou == chess.QUEEN and not a.sacrificio
    # cavalo no g5 sem defesa (a dama preta come): erro feio
    a = _analisar("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3", "Ng5")
    assert a.classe in ("erro", "capivarada") and a.deixou == chess.KNIGHT
    # abertura normal: ótimo/bom, nada a explicar
    a = _analisar(chess.STARTING_FEN, "e4")
    assert a.classe in ("otimo", "bom") and a.deixou is None and not a.interessante
    # comer cavalo de graça
    a = _analisar("4k3/8/8/3n4/8/8/8/3QK3 w - - 0 1", "Qxd5")
    assert a.classe == "otimo" and a.captura == chess.KNIGHT and a.interessante
    # mate do pastor
    pastor = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4"
    a = _analisar(pastor, "Qxf7#")
    assert a.mate and a.classe == "otimo"
    # tinha mate e não deu
    a = _analisar(pastor, "Qh4")
    assert a.tinha_mate and a.classe in ("erro", "capivarada")
    # garfo de cavalo no rei e na torre
    a = _analisar("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "Nc7+")
    assert chess.ROOK in a.garfo and chess.KING in a.garfo and a.xeque
    # sacrifício que o motor aprova: brilhante (números do motor dados na mão)
    b = chess.Board("4k3/8/8/3p4/8/8/1N6/4K3 w - - 0 1")
    a = montar_analise(b, b.parse_san("Nc4"), 50, 50)
    assert a.sacrificio and a.classe == "brilhante" and a.deixou is None
    # a mesma peça pendurada com perda grande é capivarada, não sacrifício
    a = montar_analise(b, b.parse_san("Nc4"), 50, -300)
    assert not a.sacrificio and a.classe == "capivarada" and a.deixou == chess.KNIGHT


def test_limites_da_classificacao():
    assert classificar(0.0) == "otimo"
    assert classificar(0.04) == "bom"
    assert classificar(0.08) == "impreciso"
    assert classificar(0.15) == "erro"
    assert classificar(0.4) == "capivarada"
    assert classificar(0.01, sacrificio=True) == "brilhante"
    assert classificar(0.01, sacrificio=True, aval_depois=-400) == "otimo"


def _partida_aleatoria(semente=7, lances=20):
    import random
    rng = random.Random(semente)
    b = chess.Board()
    analisador = Analisador()
    saida = []
    for _ in range(lances):
        if b.is_game_over():
            break
        mv = rng.choice(list(b.legal_moves))
        saida.append((b.copy(), mv, analisador.analisar(b, mv)))
        b.push(mv)
    return saida


def test_comentario_nao_dita_notacao():
    import random
    assert tem_notacao("e4 e5") and tem_notacao("Boa, Nf3!") and tem_notacao("Fez O-O")
    assert not tem_notacao("Boa, pegou meu cavalo.")
    assert not tem_notacao("deixou o cavalo do f3 sem defesa", casas_toleradas=1)
    rng = random.Random(3)
    falas = []
    for antes, mv, a in _partida_aleatoria():
        for _ in range(3):
            falas.append(frase_local(a, rng))
            falas.append(intencao_atlas(antes, mv, rng))
    ditas = [f for f in falas if f]
    assert len(ditas) > 20
    assert not [f for f in ditas if tem_notacao(f)], [f for f in ditas if tem_notacao(f)][:3]
    # o pedido ao Haiku não leva número de avaliação
    for _, _, a in _partida_aleatoria(semente=2, lances=12):
        texto = pedido_haiku(a)
        assert "centi" not in texto and str(a.aval_depois) not in texto.split()


def test_comentario_varia_explica_e_as_vezes_fica_quieto():
    import random
    banal = _analisar(chess.STARTING_FEN, "e4")
    frases = [frase_local(banal, random.Random(i)) for i in range(40)]
    assert "" in frases                              # lance banal: muitas vezes fica quieto
    assert len({f for f in frases if f}) >= 3        # e quando fala, varia
    erro = _analisar("4k3/8/8/4p3/8/8/8/3QK3 w - - 0 1", "Qd4")
    textos = {frase_local(erro, random.Random(i)) for i in range(20)}
    assert all(t and "dama" in t for t in textos)    # erro: diz o porquê (a dama)
    assert len(textos) >= 3
    # não repete a fala recente se tiver outra
    recente = frase_local(erro, random.Random(1))
    assert all(frase_local(erro, random.Random(i), [recente]) != recente for i in range(10))
    # elogio no lance bom
    boa = _analisar("4k3/8/8/3n4/8/8/8/3QK3 w - - 0 1", "Qxd5")
    assert "cavalo" in frase_local(boa, random.Random(1))


def test_intencao_do_atlas():
    import random
    rng = random.Random(1)
    # comeu a dama que o usuário deixou de graça
    b = chess.Board("4k3/8/8/4p3/3Q4/8/8/4K3 b - - 0 1")
    assert "dama" in intencao_atlas(b, b.parse_san("exd4"), rng, presente=True).lower()
    # cavalo ataca a dama (e a torre): diz o que está tramando
    b = chess.Board("4k3/8/8/8/4n3/8/8/R2QK3 b - - 0 1")
    t = intencao_atlas(b, b.parse_san("Nc3"), rng).lower()
    assert "dama" in t or "garfo" in t, t
    # xeque
    b = chess.Board("4k3/8/8/8/8/8/3q4/7K b - - 0 1")
    assert "xeque" in intencao_atlas(b, b.parse_san("Qd1+"), rng).lower()


# ---------------------------------------------------------------- tempos (motor falso)

class _StockfishFalso:
    """Analisa com o motor simples, mas demora como o Stockfish com limite curto."""

    def __init__(self, demora=0.12):
        self.demora = demora

    def analisar(self, board, tempo):
        import time
        time.sleep(self.demora)
        notas = AdversarioSimples("dificil").pontuar(board, 1)
        return notas[0][0], notas[0][1]


class _MotorFalso:
    def __init__(self, demora=0.3):
        self.demora = demora

    def escolher(self, board):
        import time
        time.sleep(self.demora)
        return next(iter(board.legal_moves))


def _controle_com_motor_falso(fen, comentarista=None, tempo_haiku=1.8):
    _app()
    from hud.miniapps.xadrez.ferramentas import ControleXadrez
    c = ControleXadrez(usar_stockfish=False)
    c.comentarista = comentarista
    c.tempo_haiku = tempo_haiku
    c.abrir("brancas", "medio")
    _app().processEvents()
    p = c.partida
    p.board = chess.Board(fen)
    p._motor = _MotorFalso()
    p._analisador = Analisador(_StockfishFalso())
    emitidas = []
    c._emitir_fala = emitidas.append         # sem laço do Qt aqui: recebe direto
    return c, emitidas


def _lance_mouse_medido(c, emitidas, uci):
    """Roda o lance do mouse como a voz consome: quando a fala abriu, quando chegou a 1ª
    frase, quando o Atlas jogou."""
    import threading
    import time
    t0 = time.monotonic()
    fio = threading.Thread(target=c._lance_mouse, args=(uci,))
    fio.start()
    while not emitidas and fio.is_alive():
        time.sleep(0.005)
    abriu = time.monotonic() - t0 if emitidas else None
    primeira = None
    frases = []
    if emitidas:
        for frase in emitidas[0]:
            if primeira is None:
                primeira = time.monotonic() - t0
            frases.append(frase)
    fio.join(10)
    return {"abriu": abriu, "primeira": primeira, "frases": frases,
            "atlas": c.tempos.get("atlas"), "total": time.monotonic() - t0}


def test_tempos_lance_banal_com_motor_falso():
    import time
    c, emitidas = _controle_com_motor_falso(chess.STARTING_FEN,
                                            comentarista=lambda pedido: time.sleep(5) or "x")
    c.rng.seed(0)
    m = _lance_mouse_medido(c, emitidas, "e2e4")
    # o lance do Atlas sai em ~1 s (pausa curta, motor e análise em paralelo), nunca 2+ s
    assert m["atlas"] is not None and 0.5 <= m["atlas"] <= 1.5, m
    assert len(c.partida.board.move_stack) == 2
    # banal: o Haiku nem é chamado (ele demoraria 5 s); se falar algo, é na hora
    assert c.tempos["fonte"] in ("local", "quieto")
    if c.tempos["fonte"] == "local":
        assert m["primeira"] is not None and m["primeira"] < 0.6, m
    assert m["total"] < 2.0, m
    assert all(not tem_notacao(f) for f in m["frases"])
    c.fechar()


def test_tempos_lance_interessante_haiku_e_atraso():
    import time
    fen = "4k3/8/8/3n4/8/8/8/3QK3 w - - 0 1"       # a dama come o cavalo de graça
    c, emitidas = _controle_com_motor_falso(
        fen, comentarista=lambda pedido: (time.sleep(0.4), "Boa, essa foi ótima!")[1])
    m = _lance_mouse_medido(c, emitidas, "d1d5")
    assert emitidas and emitidas[0].enchimento     # abriu logo: a voz pode dizer um "hmm"
    assert m["abriu"] < 0.5, m
    assert m["frases"][0] == "Boa, essa foi ótima!" and c.tempos["fonte"] == "haiku"
    assert m["primeira"] < 2.0, m                  # o comentário começa em menos de 2 s
    assert m["atlas"] <= 1.6, m
    c.fechar()

    # Haiku lento: depois de tempo_haiku vale a frase pronta, sem travar o lance
    c, emitidas = _controle_com_motor_falso(
        fen, comentarista=lambda pedido: time.sleep(3) or "tarde", tempo_haiku=0.5)
    m = _lance_mouse_medido(c, emitidas, "d1d5")
    assert c.tempos["fonte"] == "local" and "cavalo" in m["frases"][0], m
    assert m["primeira"] < 1.0 and m["total"] < 2.0, m
    c.fechar()

    # Haiku que dita notação: descartado
    c, emitidas = _controle_com_motor_falso(
        fen, comentarista=lambda pedido: "Dama d1 para d5, e4 e5!")
    m = _lance_mouse_medido(c, emitidas, "d1d5")
    assert c.tempos["fonte"] == "local" and not tem_notacao(m["frases"][0])
    c.fechar()


def test_haiku_comentar_xadrez_tira_emocao():
    from types import SimpleNamespace
    from cerebro.ferramentas_haiku import HaikuComFerramentas

    class Cliente:
        def __init__(self):
            self.messages = self
            self.pedidos = []

        def create(self, **kw):
            self.pedidos.append(kw)
            return SimpleNamespace(content=[SimpleNamespace(
                type="text", text="[piscadinha] Deixou o cavalo sem defesa, obrigado!")])

    cliente = Cliente()
    h = HaikuComFerramentas(registro=SimpleNamespace(), cliente=cliente, personalidade="Atlas")
    frase = h.comentar_xadrez("Lance do usuário: cavalo g5. Classe: erro.")
    assert frase == "Deixou o cavalo sem defesa, obrigado!"
    assert h.humor_da_frase[frase] == "piscadinha"
    assert cliente.pedidos[0]["max_tokens"] <= 100 and "tools" not in cliente.pedidos[0]
