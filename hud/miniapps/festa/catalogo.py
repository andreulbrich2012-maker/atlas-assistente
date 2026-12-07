"""Lista dos joguinhos do modo festa: categoria do hub, cor do card e apelidos falados.

Cada entrada aponta para hud/miniapps/festa/jogos/<modulo>.py e a classe dentro dele.
Um módulo que não importar (quebrado ou ainda não feito) some do hub sem derrubar nada.
O xadrez é especial: não tem classe aqui, o controle chama o miniapp hud/miniapps/xadrez.
"""
from __future__ import annotations

import importlib
import logging
import re
from dataclasses import dataclass
from typing import Optional

from hud.miniapps.festa.ia import sem_acento

log = logging.getLogger("atlas.festa")

CATEGORIAS = [("tabuleiro", "Tabuleiro"), ("cartas", "Cartas"), ("palavras", "Palavras"),
              ("rapidinhos", "Rapidinhos")]


@dataclass(frozen=True)
class Entrada:
    id: str
    modulo: str                 # jogos/<modulo>.py ("" = xadrez externo)
    classe: str
    categoria: str
    cor: str                    # nome em pintura.C
    apelidos: tuple             # como ele fala ("vamos de damas", "bora de lig 4")
    titulo: str = ""            # só para o xadrez (os outros vêm da classe)


JOGOS = [
    # tabuleiro
    Entrada("damas", "damas", "Damas", "tabuleiro", "humano", ("damas", "dama")),
    Entrada("velha", "velha", "Velha", "tabuleiro", "atlas", ("velha", "jogo da velha", "tic tac")),
    Entrada("lig4", "lig4", "Lig4", "tabuleiro", "amarelo",
            ("lig 4", "lig4", "liga 4", "ligue 4", "quatro em linha", "connect four", "connect 4")),
    Entrada("reversi", "reversi", "Reversi", "tabuleiro", "lilas", ("reversi", "othello", "otelo")),
    Entrada("naval", "naval", "Naval", "tabuleiro", "ceu", ("batalha naval", "naval", "navio")),
    Entrada("mancala", "mancala", "Mancala", "tabuleiro", "pessego", ("mancala", "kalah", "ouri")),
    Entrada("pontinhos", "pontinhos", "Pontinhos", "tabuleiro", "verde",
            ("pontinhos", "pontinho", "quadradinhos", "dots", "caixinhas")),
    Entrada("ludo", "ludo", "Ludo", "tabuleiro", "vermelho", ("ludo",)),
    Entrada("cobras", "cobras", "Cobras", "tabuleiro", "verde",
            ("cobras e escadas", "escadas", "cobra e escada", "serpentes")),
    Entrada("gamao", "gamao", "Gamao", "tabuleiro", "pessego", ("gamao", "gamão", "backgammon")),
    Entrada("minado", "minado", "Minado", "tabuleiro", "vermelho", ("campo minado", "minado", "minas")),
    Entrada("sudoku", "sudoku", "Sudoku", "tabuleiro", "lilas", ("sudoku",)),
    Entrada("xadrez", "", "", "tabuleiro", "amarelo", ("xadrez",), titulo="Xadrez"),
    # cartas
    Entrada("memoria", "memoria", "Memoria", "cartas", "ceu", ("memoria", "memória", "jogo da memoria")),
    Entrada("domino", "domino", "Domino", "cartas", "branco", ("domino", "dominó")),
    Entrada("uno", "uno", "Uno", "cartas", "vermelho", ("uno", "cartinhas coloridas")),
    Entrada("truco", "truco", "Truco", "cartas", "amarelo", ("truco",)),
    # palavras
    Entrada("forca", "forca", "Forca", "palavras", "humano", ("forca",)),
    Entrada("stop", "stop", "Stop", "palavras", "amarelo", ("stop", "adedonha", "adedanha")),
    Entrada("quiz", "quiz", "Quiz", "palavras", "lilas", ("quiz", "perguntas", "perguntas e respostas")),
    Entrada("filme", "filme", "Filme", "palavras", "pessego",
            ("qual e o filme", "qual é o filme", "adivinha o filme", "qual e a musica", "filme")),
    # rapidinhos
    Entrada("ppt", "ppt", "Ppt", "rapidinhos", "humano",
            ("pedra papel tesoura", "pedra papel e tesoura", "jokenpo", "jo ken po", "joquempo")),
    Entrada("adivinha", "adivinha", "Adivinha", "rapidinhos", "ceu",
            ("adivinhe o numero", "adivinha o numero", "adivinha", "numero secreto")),
    Entrada("tabuada", "tabuada", "Tabuada", "rapidinhos", "verde",
            ("tabuada", "contas", "contas rapidas", "matematica")),
    Entrada("pong", "pong", "Pong", "rapidinhos", "atlas", ("pong", "pingue pongue", "ping pong")),
    Entrada("cobrinha", "cobrinha", "Cobrinha", "rapidinhos", "verde", ("cobrinha", "snake", "minhoca")),
]

POR_ID = {e.id: e for e in JOGOS}
_classes: dict = {}


def classe(id_: str):
    """A classe do jogo (importa na primeira vez); None se não existe ou quebrou."""
    e = POR_ID.get(id_)
    if e is None or not e.modulo:
        return None
    if id_ not in _classes:
        try:
            mod = importlib.import_module(f"hud.miniapps.festa.jogos.{e.modulo}")
            _classes[id_] = getattr(mod, e.classe)
        except Exception:
            log.exception("Jogo %s não carregou", id_)
            _classes[id_] = None
    return _classes[id_]


def disponiveis() -> list:
    """Entradas que funcionam agora (na ordem do hub)."""
    return [e for e in JOGOS if not e.modulo or classe(e.id) is not None]


def titulo(id_: str) -> str:
    e = POR_ID.get(id_)
    if e is None:
        return id_
    if e.titulo:
        return e.titulo
    c = classe(id_)
    return c.titulo if c else id_


def achar(texto: str) -> Optional[str]:
    """'vamos de damas' -> 'damas'. O apelido mais comprido que aparecer ganha."""
    t = " " + re.sub(r"[^a-z0-9 ]", " ", sem_acento(texto or "")) + " "
    t = " ".join(t.split())
    t = f" {t} "
    melhor, tam = None, 0
    for e in JOGOS:
        for a in (e.id,) + e.apelidos:
            a2 = " " + " ".join(re.sub(r"[^a-z0-9 ]", " ", sem_acento(a)).split()) + " "
            if a2 in t and len(a2) > tam:
                melhor, tam = e.id, len(a2)
    return melhor
