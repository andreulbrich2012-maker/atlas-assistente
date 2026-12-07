"""Gamão simplificado. O usuário (rosa) anda do ponto 23 para o 0 e tira as peças pela direita;
o Atlas (menta) anda do 0 para o 23.

Regras: 2 dados (dupla = 4 movimentos), 15 peças cada na posição clássica. Pode parar em
ponto vazio, seu ou com UMA peça do outro (bate: ela vai para a barra). Com peça na barra,
tem que entrar primeiro (o usuário entra no ponto 24 - dado). Com as 15 em casa (usuário 0..5,
Atlas 18..23) pode tirar: dado exato, ou maior se não tiver peça mais longe. Tirou as 15,
ganhou. Simplificações: sem cubo de dobra e sem a regra de usar o maior número de dados
(cada dado sem lance possível é perdido).

Pontos: lista de 24 inteiros, >0 peças do usuário, <0 do Atlas. Lance do usuário:
"rolar" e depois ("mover", origem, destino) com origem 0..23 ou "bar" e destino 0..23 ou "fora".
O lance do Atlas é a sequência inteira [(origem, destino), ...] para os dados dele.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath

from hud.miniapps.festa import ia
from hud.miniapps.festa import pintura as pt
from hud.miniapps.festa.base import HUMANO, ATLAS, Evento, Invalido, Jogo, outro
from hud.miniapps.festa.ia import sem_acento

TOTAL = 15


def inicial() -> tuple:
    p = [0] * 24
    p[23], p[12], p[7], p[5] = 2, 5, 3, 5
    p[0], p[11], p[16], p[18] = -2, -5, -3, -5
    return tuple(p)


class Pos:
    """Posição: pontos + barra e peças tiradas de cada um."""

    __slots__ = ("p", "bar", "fora")

    def __init__(self, p=None, bar=None, fora=None):
        self.p = list(p or inicial())
        self.bar = dict(bar or {HUMANO: 0, ATLAS: 0})
        self.fora = dict(fora or {HUMANO: 0, ATLAS: 0})

    def copia(self):
        return Pos(self.p, self.bar, self.fora)

    def chave(self):
        return (tuple(self.p), self.bar[HUMANO], self.bar[ATLAS], self.fora[HUMANO], self.fora[ATLAS])


# ---------------------------------------------------------------- vista de quem joga
def _vista(pos: Pos, quem):
    """Pontos vistos como se `quem` fosse o usuário (anda para baixo, peças positivas)."""
    if quem == HUMANO:
        return pos.p
    return [-pos.p[23 - i] for i in range(24)]


def _real(i, quem):
    return i if quem == HUMANO else 23 - i


def legais(pos: Pos, quem, d: int) -> list:
    """Movimentos (origem, destino) em coordenadas reais com o dado d."""
    v = _vista(pos, quem)
    out = []
    if pos.bar[quem]:
        dest = 24 - d
        if v[dest] >= -1:
            out.append(("bar", _real(dest, quem)))
        return out
    em_casa = all(v[i] <= 0 for i in range(6, 24))
    mais_longe = max((i for i in range(24) if v[i] > 0), default=-1)
    for i in range(24):
        if v[i] <= 0:
            continue
        dest = i - d
        if dest >= 0:
            if v[dest] >= -1:
                out.append((_real(i, quem), _real(dest, quem)))
        elif em_casa and (dest == -1 or i == mais_longe):
            out.append((_real(i, quem), "fora"))
    return out


def mover(pos: Pos, quem, orig, dest) -> bool:
    """Aplica (já sabido legal). Devolve True se bateu peça."""
    sinal = 1 if quem == HUMANO else -1
    if orig == "bar":
        pos.bar[quem] -= 1
    else:
        pos.p[orig] -= sinal
    if dest == "fora":
        pos.fora[quem] += 1
        return False
    bateu = pos.p[dest] == -sinal
    if bateu:
        pos.p[dest] = 0
        pos.bar[outro(quem)] += 1
    pos.p[dest] += sinal
    return bateu


def distancia(quem, orig, dest) -> int:
    """Quanto o movimento anda (para achar o dado)."""
    o = (24 if quem == HUMANO else -1) if orig == "bar" else orig
    if dest == "fora":
        return o + 1 if quem == HUMANO else 24 - o
    return o - dest if quem == HUMANO else dest - o


def dado_para(pos: Pos, quem, dados, orig, dest):
    """Qual dado faz esse movimento (o menor que serve), ou None."""
    for d in sorted(set(dados)):
        if (orig, dest) in legais(pos, quem, d):
            if dest != "fora" and distancia(quem, orig, dest) != d:
                continue
            return d
    return None


def sequencias(pos: Pos, quem, dados) -> list:
    """Todas as sequências (lista de movimentos, posição final) que usam o máximo de dados."""
    vistos = {}

    def dfs(p: Pos, resto, seq):
        algum = False
        for d in sorted(set(resto)):
            for mv in legais(p, quem, d):
                algum = True
                q = p.copia()
                mover(q, quem, *mv)
                r = list(resto)
                r.remove(d)
                chave = (q.chave(), tuple(sorted(r)))
                if chave in vistos:
                    continue
                vistos[chave] = True
                dfs(q, r, seq + [mv])
        if not algum:
            saida.append((seq, p))

    saida = []
    dfs(pos, list(dados), [])
    maior = max(len(s) for s, _ in saida)
    return [(s, p) for s, p in saida if len(s) == maior]


def avaliar(pos: Pos, nivel: str) -> float:
    """Bom para o Atlas = positivo."""
    p = pos.p
    pip_humano = sum(n * (i + 1) for i, n in enumerate(p) if n > 0) + 25 * pos.bar[HUMANO]
    pip_atlas = sum(-n * (24 - i) for i, n in enumerate(p) if n < 0) + 25 * pos.bar[ATLAS]
    v = (pip_humano - pip_atlas) + 12 * (pos.fora[ATLAS] - pos.fora[HUMANO])
    if nivel == "facil":
        return v
    v += 10 * pos.bar[HUMANO]
    blot_peso = 4 if nivel == "medio" else 9
    for i, n in enumerate(p):
        if n == -1:                                   # peça solta do Atlas
            perigo = pos.bar[HUMANO] > 0 and i <= 11 or any(
                p[j] > 0 for j in range(i + 1, min(24, i + 13)))
            if perigo:
                v -= blot_peso * (1 + (i / 24))
        if n <= -2 and (nivel == "dificil"):
            v += 5 if i >= 18 else 2
    return v


ROTULO_PONTO = "ponto"


class Gamao(Jogo):
    id = "gamao"
    titulo = "Gamão"
    subtitulo = "Dados, corrida e bate-bate"
    voz = "'rolar' (ou 'joga os dados'); mover as peças é no mouse"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.pos = Pos()
        self.dados: list = []
        self.ultimos_dados = (0, 0)
        self.sel = None
        if self.vez == HUMANO:
            self.fase = "rolar"
        else:
            self.fase = "mover"
            self._rolar()

    # ------------------------------------------------------------ regras
    def _rolar(self):
        a, b = self.rng.randint(1, 6), self.rng.randint(1, 6)
        self.ultimos_dados = (a, b)
        self.dados = [a] * 4 if a == b else [a, b]

    def tem_lance(self, quem) -> bool:
        return any(legais(self.pos, quem, d) for d in set(self.dados))

    def _passar(self, quem):
        """Acabou a vez de `quem`: o outro rola (o Atlas rola na hora)."""
        self.sel = None
        self.vez = outro(quem)
        self.dados = []
        if self.vez == ATLAS:
            self.fase = "mover"
            self._rolar()
        else:
            self.fase = "rolar"

    def jogar_humano(self, acao) -> Evento:
        self._vez_de_humano()
        if acao == "rolar":
            if self.fase != "rolar":
                raise Invalido("Já rolou: agora move as peças.")
            self._rolar()
            self.fase = "mover"
            a, b = self.ultimos_dados
            texto = f"rolou {a} e {b}"
            if not self.tem_lance(HUMANO):
                texto += ", mas não tinha lance e passou"
                self._passar(HUMANO)
                ev = self._registrar(Evento(HUMANO, texto, "", []))
                self.aviso = "Sem lance com esses dados…"
                return ev
            return self._registrar(Evento(HUMANO, texto, "", []))
        if not (isinstance(acao, tuple) and len(acao) == 3 and acao[0] == "mover"):
            raise Invalido("Primeiro rola os dados.")
        if self.fase != "mover":
            raise Invalido("Primeiro rola os dados.")
        _, orig, dest = acao
        d = dado_para(self.pos, HUMANO, self.dados, orig, dest)
        if d is None:
            raise Invalido("Esse movimento não bate com os dados.")
        bateu = mover(self.pos, HUMANO, orig, dest)
        self.dados.remove(d)
        self.sel = None
        texto = "tirou uma peça" if dest == "fora" else ("bateu uma peça do Atlas" if bateu else "moveu uma peça")
        qual = "boa" if bateu else ""
        if self.pos.fora[HUMANO] >= TOTAL:
            self.vencedor = HUMANO
        elif not self.dados or not self.tem_lance(HUMANO):
            self._passar(HUMANO)
        return self._registrar(Evento(HUMANO, texto, qual, [dest]))

    def lance_atlas(self):
        if not self.tem_lance(ATLAS):
            return []
        opcoes = sequencias(self.pos, ATLAS, self.dados)
        if self.nivel == "facil" and self.rng.random() < 0.5:
            return self.rng.choice(opcoes)[0]
        if ia.errar(self.nivel, self.rng):
            return self.rng.choice(opcoes)[0]
        return max(opcoes, key=lambda sp: avaliar(sp[1], self.nivel) + self.rng.random() * 0.01)[0]

    def aplicar_atlas(self, seq) -> Evento:
        a, b = self.ultimos_dados
        bateu = 0
        alvos = []
        for orig, dest in seq or []:
            d = dado_para(self.pos, ATLAS, self.dados, orig, dest)
            if d is None:
                raise Invalido("lance ilegal do Atlas")
            bateu += mover(self.pos, ATLAS, orig, dest)
            self.dados.remove(d)
            alvos.append(dest)
        if not seq:
            texto = f"tirou {a} e {b} e não conseguiu mover"
        else:
            texto = f"tirou {a} e {b}" + (" e bateu peça sua" if bateu else "")
        if self.pos.fora[ATLAS] >= TOTAL:
            self.vencedor = ATLAS
        else:
            self._passar(ATLAS)
        return self._registrar(Evento(ATLAS, texto, "boa" if bateu else "", alvos))

    def acao_falada(self, texto: str):
        t = sem_acento(texto)
        if any(w in t for w in ("rola", "dado", "joga")):
            return "rolar"
        raise Invalido("Mover é no mouse; pra rolar, fala 'rolar'.")

    def placar_jogo(self) -> str:
        return f"peças tiradas: usuário {self.pos.fora[HUMANO]}, Atlas {self.pos.fora[ATLAS]}"

    def estado_texto(self) -> str:
        partes = []
        if self.pos.bar[HUMANO]:
            partes.append(f"o usuário tem {self.pos.bar[HUMANO]} na barra")
        if self.pos.bar[ATLAS]:
            partes.append(f"você tem {self.pos.bar[ATLAS]} na barra")
        if self.vez == HUMANO and self.fase == "mover" and self.dados:
            partes.append("dados que faltam: " + " e ".join(str(d) for d in self.dados))
        return ", ".join(partes)

    def status(self) -> str:
        if not self.terminou and self.vez == HUMANO and not self.aviso:
            return "Rola os dados!" if self.fase == "rolar" else "Move as peças"
        return super().status()

    # ------------------------------------------------------------ tela
    def _geo(self, ret):
        u = min(ret.width() / 15.2, ret.height() / 11.2)
        b = QRectF(0, 0, 13 * u, 11 * u)
        b.moveCenter(QPointF(ret.center().x() - 1.0 * u, ret.center().y()))
        bandeja = QRectF(b.right() + 0.4 * u, b.top(), 1.6 * u, b.height())
        return b, bandeja, u

    def _coluna(self, i):
        return i - 12 if i >= 12 else 11 - i

    def _x(self, col, b, u):
        return b.left() + (col + 0.5 + (1 if col >= 6 else 0)) * u

    def _pilha(self, i, s, ret):
        b, _bj, u = self._geo(ret)
        x = self._x(self._coluna(i), b, u)
        if i >= 12:
            return QPointF(x, b.top() + (0.5 + s) * u)
        return QPointF(x, b.bottom() - (0.5 + s) * u)

    def _botao_rolar(self, ret):
        _b, bj, u = self._geo(ret)
        r = QRectF(0, 0, bj.width() + 0.6 * u, 0.9 * u)
        r.moveCenter(bj.center())
        return r

    def centro_alvo(self, alvo, ret):
        if isinstance(alvo, int):
            n = abs(self.pos.p[alvo])
            return self._pilha(alvo, max(0, min(n, 5) - 1), ret)
        if alvo == "fora":
            _b, bj, _u = self._geo(ret)
            return bj.center()
        return None

    def desenhar(self, p, ret, anim=None):
        b, bj, u = self._geo(ret)
        pt.caixa(p, b.adjusted(-10, -10, 10, 10), QColor("#3B2E26"), raio=22)
        pt.caixa(p, bj, QColor("#2E241C"), raio=16)
        barra = QRectF(b.left() + 6 * u, b.top(), u, b.height())
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2E241C"))
        p.drawRect(barra)
        destinos = set()
        if self.sel is not None and self.vez == HUMANO and self.fase == "mover":
            for d in set(self.dados):
                for o, de in legais(self.pos, HUMANO, d):
                    if o == self.sel:
                        destinos.add(de)
        for i in range(24):
            col = self._coluna(i)
            x = self._x(col, b, u)
            path = QPainterPath()
            if i >= 12:
                path.moveTo(x - 0.48 * u, b.top())
                path.lineTo(x + 0.48 * u, b.top())
                path.lineTo(x, b.top() + 4.6 * u)
            else:
                path.moveTo(x - 0.48 * u, b.bottom())
                path.lineTo(x + 0.48 * u, b.bottom())
                path.lineTo(x, b.bottom() - 4.6 * u)
            path.closeSubpath()
            cor = QColor("#C98B6B") if i % 2 else QColor("#8D6B9E")
            if i in destinos:
                cor = pt.cor("amarelo", 220)
            p.setBrush(cor)
            p.drawPath(path)
        alvos = set(a for a in (self.ultimo.alvos if self.ultimo else []) if isinstance(a, int))
        for i, n in enumerate(self.pos.p):
            if not n:
                continue
            cor = "humano" if n > 0 else "atlas"
            k = abs(n)
            for s in range(min(k, 5)):
                ctr = self._pilha(i, s, ret)
                esc = pt.pop(anim) if (i in alvos and s == min(k, 5) - 1) else 1.0
                pt.disco(p, ctr, 0.44 * u, cor, max(esc, 0.01), contorno=pt.cor("fundo", 140))
                if self.sel == i and s == min(k, 5) - 1:
                    p.setBrush(pt.cor("amarelo", 90))
                    p.drawEllipse(ctr, 0.5 * u, 0.5 * u)
            if k > 5:
                ctr = self._pilha(i, 4, ret)
                pt.texto(p, QRectF(ctr.x() - u, ctr.y() - u / 2, 2 * u, u), str(k), 0.4 * u, "fundo", peso=800)
        for quem, cy, cor in ((HUMANO, b.center().y() + 1.2 * u, "humano"), (ATLAS, b.center().y() - 1.2 * u, "atlas")):
            n = self.pos.bar[quem]
            if n:
                ctr = QPointF(barra.center().x(), cy)
                pt.disco(p, ctr, 0.44 * u, cor, contorno=pt.cor("amarelo") if (quem == HUMANO and self.sel == "bar") else None)
                if n > 1:
                    pt.texto(p, QRectF(ctr.x() - u, ctr.y() - u / 2, 2 * u, u), str(n), 0.4 * u, "fundo", peso=800)
        # tirados
        pt.texto(p, QRectF(bj.left(), bj.top() + 0.2 * u, bj.width(), u), f"{self.pos.fora[ATLAS]}", 0.5 * u, "atlas", peso=800)
        pt.texto(p, QRectF(bj.left(), bj.bottom() - 1.2 * u, bj.width(), u), f"{self.pos.fora[HUMANO]}", 0.5 * u,
                 "amarelo" if "fora" in destinos else "humano", peso=800)
        # dados
        a, d2 = self.ultimos_dados
        if a:
            for k, val in enumerate((a, d2)):
                q = QRectF(0, 0, 0.9 * u, 0.9 * u)
                q.moveCenter(QPointF(b.left() + (9.5 + k * 1.2) * u, b.center().y()))
                usado = self.vez == HUMANO and self.fase == "mover" and val not in self.dados
                pt.caixa(p, q, pt.cor("branco", 120 if usado else 240), raio=0.18 * u)
                pt.texto(p, q, str(val), 0.55 * u, "fundo", peso=800)
        p.restore()
        if self.vez == HUMANO and self.fase == "rolar" and not self.terminou:
            pt.botao(p, self._botao_rolar(ret), "Rolar", "amarelo", px=0.38 * u)
        if self.ultimo and self.ultimo.quem == ATLAS and self.ultimo.alvos:
            c = self.centro_alvo(self.ultimo.alvos[-1], ret)
            if c is not None:
                pt.mini_gotinha(p, c, anim, 0.6 * u)
        if self.terminou and (anim is None or anim >= 1):
            pt.faixa_fim(p, ret, self.vencedor)

    def _ponto_em(self, x, y, ret):
        b, _bj, u = self._geo(ret)
        if not b.contains(QPointF(x, y)):
            return None
        col = (x - b.left()) / u
        if 6 <= col < 7:
            return "bar"
        c = int(col) - (1 if col >= 7 else 0)
        if not 0 <= c < 12:
            return None
        return 12 + c if y < b.center().y() else 11 - c

    def clique(self, x, y, ret):
        if self.terminou or self.vez != HUMANO:
            return None
        if self.fase == "rolar":
            return "rolar" if self._botao_rolar(ret).contains(QPointF(x, y)) else None
        _b, bj, _u = self._geo(ret)
        alvo = "fora" if bj.contains(QPointF(x, y)) else self._ponto_em(x, y, ret)
        if alvo is None:
            self.sel = None
            return None
        if self.sel is not None and alvo != self.sel:
            if dado_para(self.pos, HUMANO, self.dados, self.sel, alvo) is not None:
                return ("mover", self.sel, alvo)
        origens = {o for d in set(self.dados) for o, _ in legais(self.pos, HUMANO, d)}
        self.sel = alvo if alvo in origens else None
        return None
