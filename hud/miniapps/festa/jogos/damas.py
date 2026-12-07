"""Damas, regras brasileiras. O usuário é rosa (embaixo, sobe), o Atlas é menta (em cima, desce).

- 8x8, 12 peças cada, só as casas escuras ((linha + coluna) ímpar).
- Homem anda 1 casa na diagonal para a frente, mas captura para a frente E para trás.
- Captura obrigatória, com a lei da maioria: vale só a sequência que pega MAIS peças.
- Dama voa: anda qualquer distância e captura à distância, pousando em qualquer casa livre
  depois da peça capturada.
- As peças capturadas só saem no fim da sequência e não dá para pular a mesma duas vezes.
- Promoção só se o homem TERMINAR o lance na última fileira.
- Quem não tem lance perde. Empate: 20 lances seguidos só de damas sem captura, ou 200 lances.

Lance = (origem, caminho, capturadas): caminho é a tupla das casas por onde passa (a última é
o destino). Clique: peça -> aparecem os destinos -> clica no destino.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, EMPATE, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import GANHOU

VAZIO = "."
DIRS = ((-1, -1), (-1, 1), (1, -1), (1, 1))
LIMITE_DAMAS = 20          # lances seguidos só de damas, sem captura -> empate
TETO = 200                 # lances no total -> empate
NUMEROS = {1: "uma", 2: "duas", 3: "três", 4: "quatro", 5: "cinco", 6: "seis"}


def dono(ch: str):
    if ch in "aA":
        return HUMANO
    if ch in "tT":
        return ATLAS
    return None


def e_dama(ch: str) -> bool:
    return ch in "AT"


def inicial() -> tuple:
    t = [VAZIO] * 64
    for r in range(8):
        for c in range(8):
            if (r + c) % 2 == 1:
                if r <= 2:
                    t[r * 8 + c] = "t"
                elif r >= 5:
                    t[r * 8 + c] = "a"
    return tuple(t)


def _dentro(r, c):
    return 0 <= r < 8 and 0 <= c < 8


def _capturas_da_peca(t, i, quem):
    """Todas as sequências de captura máximas (não estende mais) começando na casa i."""
    dama = e_dama(t[i])
    saida = []

    def vazio(k):
        return t[k] == VAZIO or k == i          # a casa de saída fica livre durante o lance

    def dfs(pos, capt, caminho):
        r, c = divmod(pos, 8)
        achou = False
        for dr, dc in DIRS:
            if dama:
                rr, cc = r + dr, c + dc
                while _dentro(rr, cc) and vazio(rr * 8 + cc):
                    rr += dr
                    cc += dc
                if not _dentro(rr, cc):
                    continue
                k = rr * 8 + cc
                if dono(t[k]) != outro(quem) or k in capt:
                    continue
                r2, c2 = rr + dr, cc + dc
                while _dentro(r2, c2) and vazio(r2 * 8 + c2):
                    achou = True
                    d = r2 * 8 + c2
                    dfs(d, capt | {k}, caminho + (d,))
                    r2 += dr
                    c2 += dc
            else:
                rr, cc, r2, c2 = r + dr, c + dc, r + 2 * dr, c + 2 * dc
                if not _dentro(r2, c2):
                    continue
                k, d = rr * 8 + cc, r2 * 8 + c2
                if dono(t[k]) == outro(quem) and k not in capt and vazio(d):
                    achou = True
                    dfs(d, capt | {k}, caminho + (d,))
        if not achou and capt:
            saida.append((i, caminho, tuple(sorted(capt))))

    dfs(i, frozenset(), ())
    return saida


@lru_cache(maxsize=40000)
def lances(t: tuple, quem: str) -> tuple:
    """Lances legais (com captura obrigatória e lei da maioria)."""
    capturas = []
    for i in range(64):
        if dono(t[i]) == quem:
            capturas.extend(_capturas_da_peca(t, i, quem))
    if capturas:
        maior = max(len(m[2]) for m in capturas)
        unicos = {}
        for m in capturas:
            if len(m[2]) == maior:
                unicos.setdefault((m[0], m[1][-1], m[2]), m)
        return tuple(unicos.values())
    frente = -1 if quem == HUMANO else 1
    simples = []
    for i in range(64):
        if dono(t[i]) != quem:
            continue
        r, c = divmod(i, 8)
        if e_dama(t[i]):
            for dr, dc in DIRS:
                rr, cc = r + dr, c + dc
                while _dentro(rr, cc) and t[rr * 8 + cc] == VAZIO:
                    simples.append((i, (rr * 8 + cc,), ()))
                    rr += dr
                    cc += dc
        else:
            for dc in (-1, 1):
                rr, cc = r + frente, c + dc
                if _dentro(rr, cc) and t[rr * 8 + cc] == VAZIO:
                    simples.append((i, (rr * 8 + cc,), ()))
    return tuple(simples)


def aplicar(t: tuple, m) -> tuple:
    origem, caminho, capt = m
    u = list(t)
    peca = u[origem]
    u[origem] = VAZIO
    for k in capt:
        u[k] = VAZIO
    d = caminho[-1]
    linha = d // 8
    if peca == "a" and linha == 0:
        peca = "A"
    elif peca == "t" and linha == 7:
        peca = "T"
    u[d] = peca
    return tuple(u)


def contar(t, quem):
    homens = sum(1 for ch in t if dono(ch) == quem and not e_dama(ch))
    damas = sum(1 for ch in t if dono(ch) == quem and e_dama(ch))
    return homens, damas


class Regras:
    """Estado da busca: (tabuleiro, vez, lances seguidos só de dama sem captura)."""

    def lances(self, s):
        if s[2] >= LIMITE_DAMAS:
            return []
        return list(lances(s[0], s[1]))

    def aplicar(self, s, m):
        t, vez, cont = s
        so_dama = e_dama(t[m[0]]) and not m[2]
        return (aplicar(t, m), outro(vez), cont + 1 if so_dama else 0)

    def fim(self, s):
        return s[2] >= LIMITE_DAMAS or not lances(s[0], s[1])

    def avaliar(self, s):
        t, vez, cont = s
        if cont >= LIMITE_DAMAS:
            return 0
        if not lances(t, vez):
            return -GANHOU if vez == ATLAS else GANHOU
        v = 0
        for i, ch in enumerate(t):
            if ch == VAZIO:
                continue
            r, c = divmod(i, 8)
            centro = 3 if 2 <= c <= 5 and 2 <= r <= 5 else 0
            if ch == "t":
                v += 100 + r * 4 + centro
            elif ch == "T":
                v += 320 + centro
            elif ch == "a":
                v -= 100 + (7 - r) * 4 + centro
            elif ch == "A":
                v -= 320 + centro
        return v

    def vez_atlas(self, s):
        return s[1] == ATLAS

    def ordenar(self, s, ls):
        t = s[0]

        def chave(m):
            d = m[1][-1] // 8
            promove = (t[m[0]] == "t" and d == 7) or (t[m[0]] == "a" and d == 0)
            return -(len(m[2]) * 10 + (5 if promove else 0))
        return sorted(ls, key=chave)


PROF = {"facil": 2, "medio": 4, "dificil": 6}
TEMPO = {"facil": 0.4, "medio": 0.9, "dificil": 1.2}


class Damas(Jogo):
    id = "damas"
    titulo = "Damas"
    sem_gotinha = True           # a peça desliza; a gotinha pousando ficaria por cima
    subtitulo = "Regras brasileiras, dama voa"
    voz = "nada: as damas são no mouse (clica na peça e depois no destino)"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.t = inicial()
        self.so_damas = 0
        self.sel = None                 # casa da peça selecionada pelo usuário
        self._atualizar_aviso()

    # ------------------------------------------------------------ regras
    def legais(self, quem=None):
        return list(lances(self.t, quem or self.vez))

    def _atualizar_aviso(self):
        if not self.terminou and self.vez == HUMANO:
            ls = lances(self.t, HUMANO)
            self.aviso = "Captura obrigatória!" if ls and ls[0][2] else ""

    def _jogar(self, quem, m) -> Evento:
        antes = self.t
        peca = antes[m[0]]
        self.t = aplicar(antes, m)
        n = len(m[2])
        promoveu = not e_dama(peca) and e_dama(self.t[m[1][-1]])
        self.so_damas = self.so_damas + 1 if (e_dama(peca) and not n) else 0
        if n:
            texto = f"pegou {NUMEROS.get(n, n)} peça" + ("s" if n > 1 else "")
        else:
            texto = "andou com a dama" if e_dama(peca) else "andou uma peça"
        if promoveu:
            texto += " e virou dama"
        qual = ""
        if quem == HUMANO:
            resposta = lances(self.t, ATLAS)
            if n >= 2 or promoveu:
                qual = "boa"
            if resposta and resposta[0][2] and len(resposta[0][2]) > n:
                qual = "ruim"                          # deixou peça para o Atlas pegar
        else:
            if n >= 2 or promoveu:
                qual = "boa"
        self.vez = outro(quem)
        if not lances(self.t, self.vez):
            self.vencedor = quem
        elif self.so_damas >= LIMITE_DAMAS or self.n_lances + 1 >= TETO:
            self.vencedor = EMPATE
        ev = self._registrar(Evento(quem, texto, qual, [m[1][-1], m]))
        self._atualizar_aviso()
        return ev

    def _achar(self, acao):
        ls = self.legais(HUMANO)
        if isinstance(acao, tuple) and len(acao) == 3:
            if acao in ls:
                return acao
            acao = (acao[0], acao[1][-1])
        if isinstance(acao, tuple) and len(acao) == 2 and all(isinstance(x, int) for x in acao):
            for m in ls:
                if m[0] == acao[0] and m[1][-1] == acao[1]:
                    return m
        if ls and ls[0][2]:
            raise Invalido("Captura obrigatória, e tem que pegar o máximo!")
        raise Invalido("Esse lance não vale.")

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        m = self._achar(acao)
        self.sel = None
        return self._jogar(HUMANO, m)

    def lance_atlas(self):
        s = (self.t, ATLAS, self.so_damas)
        ls = Regras().lances(s)
        if self.nivel == "facil":
            melhor = ia.buscar(s, Regras(), PROF["facil"], TEMPO["facil"], rng=self.rng)
            return ia.escolher(ls, melhor, "facil", self.rng)
        melhor = ia.buscar(s, Regras(), PROF[self.nivel], TEMPO[self.nivel], rng=self.rng)
        return ia.escolher(ls, melhor, self.nivel, self.rng)

    def aplicar_atlas(self, m) -> Evento:
        return self._jogar(ATLAS, m)

    def placar_jogo(self) -> str:
        ha, da = contar(self.t, HUMANO)
        ht, dt = contar(self.t, ATLAS)
        return f"peças: usuário {ha + da} ({da} damas), Atlas {ht + dt} ({dt} damas)"

    def estado_texto(self) -> str:
        return self.aviso if self.aviso else ""

    # ------------------------------------------------------------ tela
    def _grade(self, ret):
        return pt.quadrado_que_cabe(ret, 8, 8, margem=24)

    def centro_alvo(self, i, ret):
        if not isinstance(i, int):
            return None
        g, casa = self._grade(ret)
        r, c = divmod(i, 8)
        return QPointF(g.left() + (c + 0.5) * casa, g.top() + (r + 0.5) * casa)

    def _casa(self, i, ret):
        g, casa = self._grade(ret)
        r, c = divmod(i, 8)
        return QRectF(g.left() + c * casa, g.top() + r * casa, casa, casa)

    def chave_hover(self, x, y, ret):
        g, casa = self._grade(ret)
        c = pt.casa_em(g, casa, x, y, 8, 8)
        return None if c is None else c[1] * 8 + c[0]

    def ponto_demo(self, ret):
        for m in self.legais(HUMANO) if self.vez == HUMANO else ():
            return self.centro_alvo(m[0], ret)
        return None

    def _destinos(self, origem):
        if origem is None or self.vez != HUMANO or self.terminou:
            return []
        return [m[1][-1] for m in self.legais(HUMANO) if m[0] == origem]

    def desenhar(self, p, ret, anim=None):
        g, casa = self._grade(ret)
        pt.tabuleiro(p, g, "#5E3D2A", raio=22, moldura=16)
        p.save()
        p.setPen(Qt.NoPen)
        for r in range(8):
            for c in range(8):
                ret_c = QRectF(g.left() + c * casa, g.top() + r * casa, casa, casa)
                p.setBrush(QColor("#6E4733") if (r + c) % 2 else QColor("#D6BC92"))
                p.drawRect(ret_c)
        p.restore()
        pt.sombra_interna(p, g, 4, 70)
        mov = None if self.ultimo is None else self.ultimo.alvos[1]
        animando = anim is not None and anim < 1 and mov is not None
        # rastro do último lance: origem e destino com brilho na cor de quem jogou
        if mov is not None:
            cor_r = "humano" if self.ultimo.quem == HUMANO else "atlas"
            forca = pt.trecho(anim, 0.55, 1.0)
            for k in (mov[0], mov[1][-1]):
                pt.brilho_casa(p, self._casa(k, ret).adjusted(3, 3, -3, -3), cor_r,
                               0.85 * (forca if k == mov[1][-1] else 0.6), 6)
        # hover / seleção: destinos possíveis
        hov = self.chave_hover(self.mouse.x(), self.mouse.y(), ret) if self.mouse is not None else None
        sel = self.sel if self.sel is not None else (
            hov if hov is not None and dono(self.t[hov]) == HUMANO and self._destinos(hov) else None)
        destinos = self._destinos(sel)
        if sel is not None and self.vez == HUMANO and not self.terminou:
            forte = self.sel is not None
            pt.brilho_casa(p, self._casa(sel, ret).adjusted(3, 3, -3, -3), "amarelo",
                           (0.9 if forte else 0.45) * self.brilho_hover, 6)
        obrig = set()
        if self.aviso and self.vez == HUMANO:
            obrig = {m[0] for m in self.legais(HUMANO)}
        destino_anim = mov[1][-1] if animando else None
        for i, ch in enumerate(self.t):
            if ch == VAZIO or i == destino_anim:
                continue
            ctr = self.centro_alvo(i, ret)
            if i in obrig and i != self.sel:
                p.save()
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(pt.cor("amarelo", 200), 3, Qt.DashLine))
                p.drawEllipse(ctr, casa * 0.45, casa * 0.45)
                p.restore()
            self._peca(p, ctr, casa, ch, levantada=0.35 if i == self.sel else 0.2 * self.brilho_hover if i == sel else 0.0)
        # capturadas somem quando a peça passa por cima
        if animando and mov[2]:
            corp = "atlas" if self.ultimo.quem == HUMANO else "humano"
            n = len(mov[1])
            for k in mov[2]:
                # em que trecho do caminho a peça passa por k?
                passo = 0
                for s_, d in enumerate(mov[1]):
                    a_ = mov[0] if s_ == 0 else mov[1][s_ - 1]
                    if min(a_, d) < k < max(a_, d):
                        passo = s_
                        break
                quando = 0.1 + 0.7 * (passo + 0.5) / n
                some = pt.trecho(anim, quando, quando + 0.18)
                if some < 1:
                    p.save()
                    p.setOpacity(1 - some)
                    self._peca(p, self.centro_alvo(k, ret), casa * (1 - 0.3 * some),
                               "t" if corp == "atlas" else "a")
                    p.restore()
        # a peça do último lance deslizando pelo caminho
        if animando:
            pontos = [self.centro_alvo(mov[0], ret)] + [self.centro_alvo(k, ret) for k in mov[1]]
            u = pt.trecho(anim, 0.1, 0.8)
            n = len(pontos) - 1
            seg = min(n - 1, int(u * n))
            v = pt.suave(u * n - seg) if u < 1 else 1.0
            pos = pontos[seg] + (pontos[seg + 1] - pontos[seg]) * v
            alt = math.sin(math.pi * v) * (0.9 if mov[2] else 0.45) if u < 1 else 0.0
            ch = self.t[mov[1][-1]]
            self._peca(p, pos, casa, ch, levantada=alt)
        # destinos possíveis (bolinha) e o destino sob o mouse (peça fantasma)
        for d in destinos:
            c_d = self.centro_alvo(d, ret)
            if d == hov and self.sel is not None:
                p.save()
                p.setOpacity(0.45 * self.brilho_hover)
                self._peca(p, c_d, casa, self.t[sel])
                p.restore()
            else:
                pt.realce_casa(p, c_d, casa * 0.14, QColor(255, 246, 220),
                               self.brilho_hover if self.sel is None else 1.0, anel=False)

    def _peca(self, p, ctr, casa, ch, levantada: float = 0.0):
        corp = "humano" if dono(ch) == HUMANO else "atlas"
        r = casa * 0.38
        pt.disco(p, ctr, r, corp, altura=levantada)
        topo = ctr + QPointF(0, -r * 0.3 * levantada - r * 0.04)
        p.save()
        p.setBrush(Qt.NoBrush)
        base = pt.cor(corp)
        p.setPen(QPen(base.darker(128), max(1.2, r * 0.07)))
        p.drawEllipse(topo, r * 0.62, r * 0.62)
        p.setPen(QPen(QColor(255, 255, 255, 70), max(1.0, r * 0.04)))
        p.drawEllipse(topo + QPointF(0, r * 0.04), r * 0.62, r * 0.62)
        p.restore()
        if e_dama(ch):
            from hud.miniapps.festa.icones import _coroa
            _coroa(p, topo + QPointF(0, r * 0.05), r * 0.42, pt.cor("amarelo"))

    def clique(self, x, y, ret):
        g, casa = self._grade(ret)
        c = pt.casa_em(g, casa, x, y, 8, 8)
        if c is None or self.terminou or self.vez != HUMANO:
            self.sel = None
            return None
        i = c[1] * 8 + c[0]
        if self.sel is not None:
            for m in self.legais(HUMANO):
                if m[0] == self.sel and m[1][-1] == i:
                    return m
        if dono(self.t[i]) == HUMANO and any(m[0] == i for m in self.legais(HUMANO)):
            self.sel = i
        else:
            self.sel = None
        return None
