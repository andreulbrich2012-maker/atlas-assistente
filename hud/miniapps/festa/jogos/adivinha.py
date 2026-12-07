"""Adivinhe o número: um número secreto de 1 a 100; o usuário e o Atlas revezam chutes.

"Maior/menor" vale para os dois (o intervalo encolhe na tela). Quem acertar ganha.
Atlas: difícil = busca binária; médio = aleatório no miolo do intervalo; fácil às vezes
ignora a dica. Sempre entre 1 e 100 e nunca repete chute. Fala: o número.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRectF

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

MIN, MAX = 1, 100

_UNIDADES = {"zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4,
             "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11,
             "doze": 12, "treze": 13, "catorze": 14, "quatorze": 14, "quinze": 15,
             "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19}
_DEZENAS = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60,
            "setenta": 70, "oitenta": 80, "noventa": 90, "cem": 100}


def numero_falado(texto: str):
    """'quarenta e dois' / '42' -> 42 (None se não achou)."""
    t = sem_acento(texto)
    m = re.search(r"-?\d+", t)
    if m:
        return int(m.group())
    total, achou = 0, False
    for w in re.findall(r"[a-z]+", t):
        if w in _DEZENAS:
            total += _DEZENAS[w]
            achou = True
        elif w in _UNIDADES:
            total += _UNIDADES[w]
            achou = True
    return total if achou else None


class Adivinha(Jogo):
    id = "adivinha"
    titulo = "Adivinhe o número"
    subtitulo = "De 1 a 100, quem acerta?"
    voz = "o número (de 1 a 100)"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.secreto = self.rng.randint(MIN, MAX)
        self.lo, self.hi = MIN, MAX
        self.chutes: dict = {}          # número -> quem chutou

    def _chutar(self, quem: str, n: int) -> Evento:
        fora = not (self.lo <= n <= self.hi)
        self.chutes[n] = quem
        if n == self.secreto:
            self.vencedor = quem
            dica = "acertou o número"
        elif n < self.secreto:
            self.lo = max(self.lo, n + 1)
            dica = "é maior"
        else:
            self.hi = min(self.hi, n - 1)
            dica = "é menor"
        self.vez = outro(quem)
        qual = ""
        if quem == HUMANO:
            if fora:
                qual = "ruim"                        # já sabia que não era
            elif n == self.secreto or abs(n - self.secreto) <= 3:
                qual = "boa"
        texto = f"chutou {n}: {dica}"
        return self._registrar(Evento(quem, texto, qual, [n]))

    def jogar_humano(self, n) -> Evento:
        self._vez_de_humano()
        if not isinstance(n, int) or not MIN <= n <= MAX:
            raise Invalido("É de 1 a 100.")
        if n in self.chutes:
            raise Invalido("Esse já foi chutado.")
        return self._chutar(HUMANO, n)

    def lance_atlas(self):
        livres_int = [n for n in range(self.lo, self.hi + 1) if n not in self.chutes]
        livres = [n for n in range(MIN, MAX + 1) if n not in self.chutes]
        if not livres_int:
            return self.rng.choice(livres)
        r = self.rng
        if self.nivel == "dificil":
            alvo = (self.lo + self.hi) // 2
            return min(livres_int, key=lambda n: (abs(n - alvo), n))
        if self.nivel == "medio":
            tam = self.hi - self.lo
            a, b = self.lo + tam // 4, self.hi - tam // 4
            miolo = [n for n in livres_int if a <= n <= b] or livres_int
            return r.choice(miolo)
        if r.random() < 0.35:
            return r.choice(livres)                  # fácil: ignora a dica às vezes
        return r.choice(livres_int)

    def aplicar_atlas(self, n) -> Evento:
        if n in self.chutes or not MIN <= n <= MAX:
            raise Invalido("chute inválido do Atlas")
        return self._chutar(ATLAS, n)

    def acao_falada(self, texto: str):
        n = numero_falado(texto)
        if n is None:
            raise Invalido("Fala um número de 1 a 100.")
        return n

    def estado_texto(self) -> str:
        if self.terminou:
            return f"o número era {self.secreto}"
        return f"o número está entre {self.lo} e {self.hi}; {len(self.chutes)} chutes"

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        area = QRectF(ret.left(), ret.top() + 70, ret.width(), ret.height() - 70)
        return pt.quadrado_que_cabe(area, 10, 10, margem=10)

    def centro_alvo(self, n, ret):
        g, casa = self._grade(ret)
        i = n - 1
        return QPointF(g.left() + (i % 10 + 0.5) * casa, g.top() + (i // 10 + 0.5) * casa)

    def desenhar(self, p, ret, anim=None):
        topo = QRectF(ret.left(), ret.top(), ret.width(), 60)
        if self.terminou:
            msg = f"Era o {self.secreto}!"
        else:
            msg = f"Está entre {self.lo} e {self.hi}"
        pt.texto(p, topo, msg, 34, "amarelo", peso=800)
        g, casa = self._grade(ret)
        ultimo = self.ultimo.alvos[0] if self.ultimo else None
        for n in range(MIN, MAX + 1):
            c = self.centro_alvo(n, ret)
            r = QRectF(0, 0, casa * 0.86, casa * 0.86)
            r.moveCenter(c)
            dono = self.chutes.get(n)
            dentro = self.lo <= n <= self.hi
            if self.terminou and n == self.secreto:
                fundo, txt = pt.cor("amarelo", 220), "fundo"
            elif dono:
                cor = "humano" if dono == HUMANO else "atlas"
                fundo, txt = pt.cor(cor, 200), "fundo"
            elif dentro:
                fundo, txt = pt.cor("card2"), "texto"
            else:
                fundo, txt = pt.cor("card", 120), "apagado"
            if n == ultimo and anim is not None and anim < 1:
                esc = 0.6 + 0.4 * pt.pop(anim)
                r = QRectF(0, 0, r.width() * esc, r.height() * esc)
                r.moveCenter(c)
            pt.caixa(p, r, fundo, raio=casa * 0.22)
            pt.texto(p, r, str(n), casa * 0.36, txt, peso=700)
        if self.ultimo and self.ultimo.quem == ATLAS:
            pt.mini_gotinha(p, self.centro_alvo(ultimo, ret), anim, tamanho=casa * 0.8)
        if self.terminou:
            pt.faixa_fim(p, ret, self.vencedor)

    def clique(self, x, y, ret):
        g, casa = self._grade(ret)
        c = pt.casa_em(g, casa, x, y, 10, 10)
        return None if c is None else c[1] * 10 + c[0] + 1
