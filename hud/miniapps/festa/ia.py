"""IA local e barata dos joguinhos (Python puro).

- nivel_valido("Difícil") -> "dificil"
- errar(nivel, rng): o fácil (e um pouco o médio) joga um lance qualquer de propósito
- pausa(nivel, rng): a pausinha antes do lance do Atlas (0,5 a 1,5 s)
- buscar(estado, regras, profundidade, tempo): alfa-beta com aprofundamento e prazo

As regras de cada jogo para a busca são um objeto com:
    lances(s) -> lista          aplicar(s, m) -> novo estado (não mexe no s)
    fim(s) -> bool              avaliar(s) -> número (positivo = bom para o Atlas)
    vez_atlas(s) -> bool        ordenar(s, lances) -> lista (opcional, poda melhor)
Vitória vale +-GANHOU; a busca prefere ganhar mais cedo e perder mais tarde.
"""
from __future__ import annotations

import math
import random
import time
import unicodedata
from typing import Optional

NIVEIS = ("facil", "medio", "dificil")
NOME_NIVEL = {"facil": "Fácil", "medio": "Médio", "dificil": "Difícil"}
GANHOU = 1_000_000

# chance de jogar um lance qualquer (o fácil erra de propósito)
ERRO = {"facil": 0.45, "medio": 0.12, "dificil": 0.0}
PAUSA = {"facil": (0.5, 0.9), "medio": (0.6, 1.2), "dificil": (0.8, 1.5)}


def sem_acento(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").lower()


def nivel_valido(nivel: str) -> str:
    n = sem_acento(nivel or "").strip()
    if n.startswith("fac") or n in ("leve", "facinho"):
        return "facil"
    if n.startswith("dif") or n in ("serio", "hard"):
        return "dificil"
    return "medio"


def errar(nivel: str, rng: random.Random) -> bool:
    return rng.random() < ERRO.get(nivel, 0.0)


def pausa(nivel: str, rng: Optional[random.Random] = None) -> float:
    baixo, alto = PAUSA.get(nivel, PAUSA["medio"])
    return (rng or random).uniform(baixo, alto)


class _Estouro(Exception):
    pass


def buscar(s, regras, profundidade: int, tempo: Optional[float] = None,
           rng: Optional[random.Random] = None):
    """Melhor lance para quem joga em s (o Atlas maximiza, o usuário minimiza).

    Aprofunda de 1 até `profundidade`; se o prazo (s) acabar, fica com a última profundidade
    completa. Lances empatados saem em ordem embaralhada (o Atlas não joga sempre igual).
    """
    rng = rng or random.Random()
    lances = list(regras.lances(s))
    if not lances:
        return None
    if len(lances) == 1:
        return lances[0]
    rng.shuffle(lances)
    if hasattr(regras, "ordenar"):
        lances = list(regras.ordenar(s, lances))
    limite = time.monotonic() + tempo if tempo else None
    melhor = lances[0]
    for prof in range(1, max(1, profundidade) + 1):
        try:
            valor, m = _raiz(s, regras, lances, prof, limite)
        except _Estouro:
            break
        melhor = m
        lances.remove(m)
        lances.insert(0, m)            # o melhor primeiro: a próxima volta poda mais
        if abs(valor) >= GANHOU // 2:
            break                      # já achou vitória (ou só tem derrota)
    return melhor


def _raiz(s, r, lances, prof, limite):
    maxim = r.vez_atlas(s)
    alfa, beta = -math.inf, math.inf
    melhor_v, melhor_m = (-math.inf if maxim else math.inf), lances[0]
    for m in lances:
        v = _ab(r.aplicar(s, m), r, prof - 1, alfa, beta, limite)
        if maxim and v > melhor_v:
            melhor_v, melhor_m = v, m
            alfa = max(alfa, v)
        elif not maxim and v < melhor_v:
            melhor_v, melhor_m = v, m
            beta = min(beta, v)
    return melhor_v, melhor_m


def _ab(s, r, prof, alfa, beta, limite):
    if limite is not None and time.monotonic() > limite:
        raise _Estouro
    if r.fim(s):
        v = r.avaliar(s)
        if v >= GANHOU // 2:
            v += prof                  # ganhar mais cedo vale mais
        elif v <= -GANHOU // 2:
            v -= prof
        return v
    if prof <= 0:
        return r.avaliar(s)
    lances = r.lances(s)
    if hasattr(r, "ordenar"):
        lances = r.ordenar(s, list(lances))
    if r.vez_atlas(s):
        v = -math.inf
        for m in lances:
            v = max(v, _ab(r.aplicar(s, m), r, prof - 1, alfa, beta, limite))
            alfa = max(alfa, v)
            if alfa >= beta:
                break
        return v
    v = math.inf
    for m in lances:
        v = min(v, _ab(r.aplicar(s, m), r, prof - 1, alfa, beta, limite))
        beta = min(beta, v)
        if alfa >= beta:
            break
    return v


def escolher(lances: list, melhor, nivel: str, rng: random.Random):
    """O lance final: no fácil/médio, às vezes um qualquer (sempre legal)."""
    if lances and errar(nivel, rng):
        return rng.choice(lances)
    return melhor if melhor is not None else (rng.choice(lances) if lances else None)
