"""Sudoku cooperativo: o usuário e o Atlas preenchem juntos, revezando uma casa cada.

O quebra-cabeça é gerado aqui (grade completa sorteada e casas tiradas enquanto a solução
continuar única). Dicas: fácil 40, médio 34, difícil 28.
O usuário clica na casa e depois no número do tecladinho (ou fala "B5 7"; ou "passa").
Número errado (contra a solução) aparece em vermelho, conta erro e a vez não passa; 3 erros
= "não deu" (EMPATE). Completo = JUNTOS. O Atlas nunca põe número errado: preenche 1 casa
por vez — fácil pega uma casa fácil (só um candidato) e às vezes passa a vez; médio uma casa
fácil; difícil sempre a casa com menos candidatos.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPen

from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, JUNTOS, Evento, Invalido, Jogo
from hud.miniapps.festa.ia import sem_acento

DICAS = {"facil": 40, "medio": 34, "dificil": 28}
PASSA = {"facil": 0.3, "medio": 0.08, "dificil": 0.0}
LETRAS = "ABCDEFGHI"
MAX_ERROS = 3
PARES = [[j for j in range(81) if j != i and (j // 9 == i // 9 or j % 9 == i % 9 or
          (j // 27 == i // 27 and (j % 9) // 3 == (i % 9) // 3))] for i in range(81)]


def candidatos(g, i) -> set:
    return set(range(1, 10)) - {g[j] for j in PARES[i]}


def resolver(g, limite: int = 2, rng=None) -> list:
    """Até `limite` soluções (listas de 81). Backtracking com a casa de menos candidatos."""
    g = list(g)
    sols = []

    def rec():
        if len(sols) >= limite:
            return
        melhor, cand = -1, None
        for i in range(81):
            if g[i] == 0:
                c = candidatos(g, i)
                if not c:
                    return
                if cand is None or len(c) < len(cand):
                    melhor, cand = i, c
                    if len(c) == 1:
                        break
        if melhor < 0:
            sols.append(list(g))
            return
        ordem = list(cand)
        if rng:
            rng.shuffle(ordem)
        for v in ordem:
            g[melhor] = v
            rec()
            g[melhor] = 0

    rec()
    return sols


def gerar(dicas: int, rng) -> tuple[list, list]:
    """(quebra-cabeça com 0 nas vazias, solução)."""
    sol = resolver([0] * 81, 1, rng)[0]
    g = list(sol)
    ordem = list(range(81))
    rng.shuffle(ordem)
    cheias = 81
    for i in ordem:
        if cheias <= dicas:
            break
        v, g[i] = g[i], 0
        if len(resolver(g, 2)) != 1:
            g[i] = v
        else:
            cheias -= 1
    return g, sol


def nome_casa(i) -> str:
    return f"{LETRAS[i % 9]}{i // 9 + 1}"


class Sudoku(Jogo):
    id = "sudoku"
    titulo = "Sudoku em dupla"
    subtitulo = "Cooperativo: a gente resolve junto"
    voz = "casa e número, tipo 'B5 7', ou 'passa a vez'"
    cooperativo = True

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.g, self.sol = gerar(DICAS[self.nivel], self.rng)
        self.dadas = {i for i in range(81) if self.g[i]}
        self.dono = {}                 # casa -> quem preencheu
        self.errados = {}              # casa -> número errado à mostra
        self.erros = 0
        self.sel = None

    def _vazias(self):
        return [i for i in range(81) if self.g[i] == 0]

    def _por(self, quem, i, v) -> Evento:
        self.g[i] = v
        self.dono[i] = quem
        self.errados.pop(i, None)
        if not self._vazias():
            self.vencedor = JUNTOS
        self.vez = ATLAS if quem == HUMANO else HUMANO
        self.sel = None
        dificil = len(candidatos(self.g[:i] + [0] + self.g[i + 1:], i)) > 1
        return self._registrar(Evento(quem, "preencheu uma casa" + (" difícil" if dificil else ""),
                                      "boa" if quem == HUMANO and dificil else "", [i]))

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        if acao == "passar":
            self.vez = ATLAS
            return self._registrar(Evento(HUMANO, "passou a vez", "", []))
        if not (isinstance(acao, tuple) and len(acao) == 2):
            raise Invalido("Escolhe a casa e o número.")
        i, v = acao
        if not (0 <= i < 81 and 1 <= v <= 9):
            raise Invalido("Casa ou número fora do tabuleiro.")
        if self.g[i]:
            raise Invalido("Essa casa já está preenchida.")
        if v != self.sol[i]:
            self.errados[i] = v
            self.erros += 1
            if self.erros >= MAX_ERROS:
                self.vencedor = EMPATE
            return self._registrar(Evento(HUMANO, f"errou um número ({self.erros} de {MAX_ERROS} erros)",
                                          "ruim", [i]))
        return self._por(HUMANO, i, v)

    def lance_atlas(self):
        vazias = self._vazias()
        if not vazias:
            return None
        if self.rng.random() < PASSA[self.nivel]:
            return None
        n = {i: len(candidatos(self.g, i)) for i in vazias}
        menor = min(n.values())
        if self.nivel == "dificil":
            return self.rng.choice([i for i in vazias if n[i] == menor])
        faceis = [i for i in vazias if n[i] == 1]
        return self.rng.choice(faceis or [i for i in vazias if n[i] == menor])

    def aplicar_atlas(self, i) -> Evento:
        if i is None:
            self.vez = HUMANO
            return self._registrar(Evento(ATLAS, "passou a vez pra você", "", []))
        if self.g[i]:
            raise Invalido("Casa já preenchida.")
        return self._por(ATLAS, i, self.sol[i])

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        if "passa" in t:
            return "passar"
        m = re.search(r"\b([a-i])\s*-?\s*([1-9])\D+([1-9])\b", t)
        if not m:
            raise Invalido("Fala a casa e o número, tipo B5 7.")
        return ((int(m.group(2)) - 1) * 9 + LETRAS.index(m.group(1).upper()), int(m.group(3)))

    def placar_jogo(self) -> str:
        return f"erros {self.erros} de {MAX_ERROS}"

    def estado_texto(self) -> str:
        a = sum(1 for q in self.dono.values() if q == HUMANO)
        b = sum(1 for q in self.dono.values() if q == ATLAS)
        return f"faltam {len(self._vazias())} casas; o usuário preencheu {a} e você {b}"

    def status(self) -> str:
        if self.vencedor == EMPATE:
            return "Não deu dessa vez…"
        return super().status()

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        return pt.quadrado_que_cabe(QRectF(ret.left(), ret.top(), ret.width() - 300, ret.height()), 9, 9, 16)

    def _teclas(self, ret):
        x0, y0, lado = ret.right() - 270, ret.center().y() - 170, 80
        out = {v: QRectF(x0 + ((v - 1) % 3) * (lado + 10), y0 + ((v - 1) // 3) * (lado + 10), lado, lado)
               for v in range(1, 10)}
        out["passar"] = QRectF(x0, y0 + 3 * (lado + 10) + 10, 3 * lado + 20, 56)
        return out

    def centro_alvo(self, i, ret):
        g, t = self._grade(ret)
        return QPointF(g.left() + (i % 9 + 0.5) * t, g.top() + (i // 9 + 0.5) * t)

    def desenhar(self, p, ret, anim=None):
        g, t = self._grade(ret)
        pt.caixa(p, g.adjusted(-12, -12, 12, 12), "card", raio=24)
        ultimo = self.ultimo.alvos[0] if self.ultimo and self.ultimo.alvos else None
        for i in range(81):
            c, l = i % 9, i // 9
            x = QRectF(g.left() + c * t + 2, g.top() + l * t + 2, t - 4, t - 4)
            fundo = pt.cor("amarelo", 70) if i == self.sel else \
                pt.cor("card2") if ((c // 3) + (l // 3)) % 2 == 0 else pt.cor("lilas", 30)
            pt.caixa(p, x, fundo, raio=6)
            v = self.g[i]
            esc = pt.pop(anim) if i == ultimo else 1.0
            if v:
                cor = "texto" if i in self.dadas else self.dono.get(i, "texto")
                pt.texto(p, x, str(v), t * 0.55 * max(esc, 0.01), cor, peso=800 if i in self.dadas else 600)
            elif i in self.errados:
                pt.texto(p, x, str(self.errados[i]), t * 0.55, "vermelho", peso=700)
        p.save()
        p.setPen(QPen(pt.cor("texto2", 160), 3))
        for k in (3, 6):
            p.drawLine(QPointF(g.left() + k * t, g.top()), QPointF(g.left() + k * t, g.bottom()))
            p.drawLine(QPointF(g.left(), g.top() + k * t), QPointF(g.right(), g.top() + k * t))
        p.restore()
        pode = self.vez == HUMANO and not self.terminou
        for k, r in self._teclas(ret).items():
            if k == "passar":
                pt.botao(p, r, "Passa a vez", "lilas", pode)
            else:
                pt.caixa(p, r, "card2", raio=18, borda="humano" if pode and self.sel is not None else None)
                pt.texto(p, r, str(k), 34, "texto" if pode else "apagado", peso=700)
        pt.texto(p, QRectF(ret.right() - 280, ret.top() + 20, 280, 60),
                 f"Erros: {self.erros} de {MAX_ERROS}", 22, "vermelho" if self.erros else "texto2")
        if self.ultimo and self.ultimo.quem == ATLAS and ultimo is not None:
            pt.mini_gotinha(p, self.centro_alvo(ultimo, ret), anim, tamanho=t * 0.9)

    def clique(self, x, y, ret):
        for k, r in self._teclas(ret).items():
            if r.contains(QPointF(x, y)):
                if k == "passar":
                    return "passar"
                if self.sel is None:
                    self.aviso = "Escolhe a casa primeiro."
                    return None
                return (self.sel, k)
        g, t = self._grade(ret)
        c = pt.casa_em(g, t, x, y, 9, 9)
        if c is not None:
            i = c[1] * 9 + c[0]
            self.sel = None if self.g[i] else i
        return None
