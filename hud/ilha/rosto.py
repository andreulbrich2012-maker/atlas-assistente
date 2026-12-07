"""O bonequinho do Atlas: uma bolha de líquido branquinha (tipo gota de leite) sobre preto,
com olhos grandes, sobrancelhas e boca pequena.

Tudo é desenhado com QPainter (vetor puro: nada de imagem, nada de WebEngine). Cada expressão é
só um dicionário de números (abertura dos olhos, curva da boca, altura das sobrancelhas...).

O corpo não é uma elipse fixa: a borda é uma curva fechada de 30 pontos ligados por splines,
e o raio de cada ponto recebe ONDAS (várias harmônicas cujas fases andam e cuja força morre),
como água balançando. Cada troca de expressão dá um "impulso": a bolha amassa e estica e as
ondas nascem, viajam pela borda e se acalmam em ~850 ms. Os traços do rosto mudam com uma mola
e chegam um tiquinho atrasados (olhos, depois boca, depois sobrancelhas), boiando no líquido.
Falando, uma marolinha leve acompanha o volume. Nunca há corte seco.

CPU: não existe timer contínuo. O QTimer de quadros (30 fps) só roda durante uma transição,
uma piscada ou a fala; depois para sozinho. A piscada é um QTimer de disparo único com
intervalo aleatório de 3–7 s (dormindo, nem pisca). Parado = nenhum trabalho.
Dormindo é a exceção: respira devagar e solta zZz, num timer leve de 20 fps (SONO_MS).

Peças:
  ModeloRosto  QObject com o estado e a animação; avisa `mudou` quando precisa redesenhar.
  desenhar()   função pura que pinta um quadro num QPainter (a ilha usa direto).
  Rosto        QWidget simples para mostrar o bonequinho sozinho (testes, central).
"""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QPainter, QPainterPath, QPen,
                           QRadialGradient, QTransform)
from PySide6.QtWidgets import QWidget

# ---------------------------------------------------------------- expressões
# Valores do rosto "neutro". As outras expressões só dizem o que muda.
#   oe/od        abertura do olho esquerdo/direito (0 fechado, 1 normal, >1 arregalado)
#   ae/ad        arco do olho quando fecha: + vira "^" (feliz), − vira "‿" (sono)
#   topo         pálpebra de cima (1 redonda, <1 achatada: bravo, triste, cansado)
#   olho_larg    largura dos olhos
#   olhar_x/y    para onde olha (−1..1)
#   se/sd        altura da sobrancelha esquerda/direita (+ sobe)
#   s_incl       inclinação: + ponta de dentro desce (bravo), − sobe (triste)
#   s_curva      arqueada (+) ou reta
#   b_curva      boca: + sorriso, − tristeza
#   b_ab         abertura da boca
#   b_larg       largura da boca
#   b_torta      boca puxada para um lado
#   b_onda       boca ondulada (vergonha, confusão)
#   bochecha     rubor das bochechas; rubor = risquinhos de vergonha
#   incl         inclinação do corpo em graus (cabeça de lado)
#   largura/altura  forma da gotinha
#   z, pontos, interrogacao, exclamacao, suor  enfeites (0..1)
NEUTRO = {
    "oe": 1.0, "od": 1.0, "ae": 0.0, "ad": 0.0, "topo": 1.0, "olho_larg": 1.0,
    "olhar_x": 0.0, "olhar_y": 0.0,
    "se": 0.0, "sd": 0.0, "s_incl": 0.0, "s_curva": 0.3,
    "b_curva": 0.35, "b_ab": 0.0, "b_larg": 0.85, "b_torta": 0.0, "b_onda": 0.0,
    "bochecha": 0.35, "rubor": 0.0, "incl": 0.0, "largura": 1.0, "altura": 1.0,
    "z": 0.0, "pontos": 0.0, "interrogacao": 0.0, "exclamacao": 0.0, "suor": 0.0,
}

EXPRESSOES = {
    "neutro": {},
    "feliz": {"oe": 0.9, "od": 0.9, "ae": 0.3, "ad": 0.3, "se": 0.25, "sd": 0.25,
              "b_curva": 0.9, "b_ab": 0.12, "b_larg": 1.0, "bochecha": 0.7},
    "muito_feliz": {"oe": 0.0, "od": 0.0, "ae": 1.0, "ad": 1.0, "se": 0.45, "sd": 0.45,
                    "s_curva": 0.6, "b_curva": 0.85, "b_ab": 0.75, "b_larg": 1.15,
                    "bochecha": 1.0, "altura": 1.04, "largura": 1.02},
    "triste": {"oe": 0.85, "od": 0.85, "topo": 0.75, "olhar_y": 0.45, "se": 0.15, "sd": 0.15,
               "s_incl": -1.0, "s_curva": 0.0, "b_curva": -0.75, "b_larg": 0.7,
               "bochecha": 0.15, "altura": 0.94, "largura": 1.04},
    "bravo": {"oe": 0.8, "od": 0.8, "topo": 0.55, "se": -0.35, "sd": -0.35, "s_incl": 1.0,
              "s_curva": -0.1, "b_curva": -0.45, "b_ab": 0.08, "b_larg": 0.75,
              "bochecha": 0.0, "altura": 0.96, "largura": 1.05},
    "surpreso": {"oe": 1.3, "od": 1.3, "olho_larg": 1.05, "se": 0.8, "sd": 0.8, "s_curva": 0.7,
                 "b_curva": 0.0, "b_ab": 0.85, "b_larg": 0.42, "bochecha": 0.2,
                 "altura": 1.07, "largura": 0.96, "exclamacao": 1.0},
    "pensando": {"oe": 0.9, "od": 0.9, "olhar_x": 0.75, "olhar_y": -0.7, "se": 0.1, "sd": 0.5,
                 "s_incl": 0.15, "b_curva": 0.05, "b_larg": 0.5, "b_torta": 0.7,
                 "incl": -6.0, "pontos": 1.0, "bochecha": 0.2},
    "ouvindo": {"oe": 1.12, "od": 1.12, "se": 0.4, "sd": 0.4, "s_curva": 0.5, "b_curva": 0.4,
                "b_ab": 0.1, "b_larg": 0.6, "incl": 5.0, "altura": 1.03, "largura": 0.98},
    "falando": {"oe": 1.0, "od": 1.0, "se": 0.15, "sd": 0.15, "b_curva": 0.45, "b_ab": 0.12,
                "b_larg": 0.8, "bochecha": 0.45},
    "dormindo": {"oe": 0.0, "od": 0.0, "ae": -0.8, "ad": -0.8, "se": 0.0, "sd": 0.0,
                 "s_curva": 0.3, "b_curva": 0.1, "b_ab": 0.18, "b_larg": 0.32,
                 "bochecha": 0.45, "z": 1.0, "altura": 0.93, "largura": 1.06, "incl": 4.0},
    "confuso": {"oe": 1.08, "od": 0.75, "se": 0.55, "sd": -0.2, "s_incl": 0.0, "s_curva": 0.2,
                "b_curva": -0.1, "b_larg": 0.65, "b_torta": 0.5, "b_onda": 0.9,
                "incl": 8.0, "interrogacao": 1.0, "bochecha": 0.15},
    # modo estudo (Ultron): olhar sério e focado, sem sorriso
    "serio": {"oe": 0.85, "od": 0.85, "topo": 0.62, "olho_larg": 0.95, "se": -0.2, "sd": -0.2,
              "s_incl": 0.6, "s_curva": -0.05, "b_curva": 0.0, "b_ab": 0.0, "b_larg": 0.55,
              "bochecha": 0.0},
    "piscadinha": {"oe": 1.0, "od": 0.0, "ad": 1.0, "se": 0.3, "sd": -0.1, "b_curva": 0.95,
                   "b_ab": 0.15, "b_torta": 0.35, "b_larg": 0.95, "bochecha": 0.7, "incl": -4.0},
    "envergonhado": {"oe": 0.75, "od": 0.75, "ae": 0.35, "ad": 0.35, "olhar_x": -0.5,
                     "olhar_y": 0.5, "se": 0.1, "sd": 0.1, "s_incl": -0.45, "b_curva": 0.4,
                     "b_larg": 0.5, "b_onda": 0.8, "bochecha": 1.0, "rubor": 1.0,
                     "altura": 0.95, "largura": 1.03, "incl": -5.0},
    "cansado": {"oe": 0.45, "od": 0.45, "topo": 0.45, "ae": -0.2, "ad": -0.2, "olhar_y": 0.3,
                "se": -0.1, "sd": -0.1, "s_incl": -0.55, "s_curva": 0.0, "b_curva": -0.15,
                "b_ab": 0.4, "b_larg": 0.65, "bochecha": 0.6, "suor": 1.0,
                "altura": 0.9, "largura": 1.08},
}
NOMES = list(EXPRESSOES)
# apelidos que o Haiku ou o núcleo podem mandar
APELIDOS = {"calor": "cansado", "quente": "cansado", "alegre": "feliz", "contente": "feliz",
            "raiva": "bravo", "irritado": "bravo", "espantado": "surpreso", "sono": "dormindo",
            "duvida": "confuso", "timido": "envergonhado", "piscando": "piscadinha"}

# valores que não podem passar do limite mesmo com o exagero da animação
_MINIMOS = {"oe": 0.0, "od": 0.0, "b_ab": 0.0, "bochecha": 0.0, "rubor": 0.0, "z": 0.0,
            "pontos": 0.0, "interrogacao": 0.0, "exclamacao": 0.0, "suor": 0.0,
            "b_larg": 0.2, "olho_larg": 0.5, "topo": 0.2}
_ENFEITES = ("z", "pontos", "interrogacao", "exclamacao", "suor", "rubor", "bochecha")

# ---------------------------------------------------------------- tempos
DURACAO = 0.85          # segundos de uma transição: as ondas do corpo nascem, viajam e se acalmam
DURACAO_TRACO = 0.5     # cada traço do rosto leva isto para chegar na expressão nova
QUADRO_MS = 33          # 30 fps, só enquanto anima
PISCADA = 0.2           # segundos de uma piscada
FALA_MS = 50            # no máximo 20 redesenhos por segundo falando
SONO_MS = 50            # dormindo: 20 fps, liso o bastante para respirar e soltar os zZz
RESPIRA = 3.0           # segundos de uma respiração dormindo
CICLO_Z = 2.7           # cada z leva isto para subir e sumir; são 3, um atrás do outro

# Movimento secundário: o corpo muda primeiro e os traços "boiam" atrás dele, um tiquinho
# atrasados (s). Enfeites aparecem e somem com suavidade.
_GRUPOS = {
    0.0: ("largura", "altura", "incl"),
    0.05: ("oe", "od", "ae", "ad", "topo", "olho_larg", "olhar_x", "olhar_y"),
    0.08: ("b_curva", "b_ab", "b_larg", "b_torta", "b_onda"),
    0.11: ("se", "sd", "s_incl", "s_curva"),
    0.03: _ENFEITES,
}
ATRASO = {k: atraso for atraso, chaves in _GRUPOS.items() for k in chaves}
# o rosto inteiro também é empurrado pelas ondas do corpo, com atraso
ATRASO_OLHOS, ATRASO_BOCA, ATRASO_SOBRANCELHAS = 0.05, 0.08, 0.11


def normalizar_nome(nome: str) -> str:
    nome = (nome or "neutro").strip().lower().replace(" ", "_").replace("-", "_")
    nome = APELIDOS.get(nome, nome)
    return nome if nome in EXPRESSOES else "neutro"


def parametros(nome: str) -> dict:
    p = dict(NEUTRO)
    p.update(EXPRESSOES[normalizar_nome(nome)])
    return p


# ---------------------------------------------------------------- curvas
def suave_com_exagero(p: float) -> float:
    """easeOutBack: chega um pouco além do alvo (~8%) e volta."""
    p = max(0.0, min(1.0, p))
    c1 = 1.45
    c3 = c1 + 1
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def suave(p: float) -> float:
    """easeInOutCubic, para enfeites que não podem passar do ponto."""
    p = max(0.0, min(1.0, p))
    return 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2


def mola(p: float) -> float:
    """Mola amortecida: sai devagar, passa ~12% do alvo, volta e assenta exatamente em 1.

    1 − e^(−6p)·(1+6p)·cos(1,5πp): começa com velocidade zero (sem tranco) e o cosseno zera
    em p = 1, então termina cravado no alvo, como algo boiando que se acomoda.
    """
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    return 1 - math.exp(-6 * p) * (1 + 6 * p) * math.cos(1.5 * math.pi * p)


def balanco(p: float, forca: float = 1.0) -> float:
    """Amassa-estica do corpo (p = progresso 0..1 da transição): forte no começo, morre no fim."""
    if p <= 0 or p >= 1:
        return 0.0
    t = p * DURACAO
    return forca * math.sin(2 * math.pi * 2.1 * t) * math.exp(-t / 0.36) * (1 - p) ** 1.5


def misturar(de: dict, para: dict, p: float) -> dict:
    """Mistura duas expressões no progresso p (0..1) com exagero suave no fim."""
    e = suave_com_exagero(p)
    s = suave(p)
    out = {}
    for k, a in de.items():
        b = para.get(k, a)
        t = s if k in _ENFEITES else e
        v = a + (b - a) * t
        if k in _MINIMOS:
            v = max(_MINIMOS[k], v)
        out[k] = v
    return out


def misturar_boiando(de: dict, para: dict, t: float) -> dict:
    """Mistura no tempo t (s) da transição: cada traço com seu atraso e uma mola que assenta."""
    out = {}
    for k, a in de.items():
        b = para.get(k, a)
        p = (t - ATRASO.get(k, 0.0)) / DURACAO_TRACO
        f = suave(p) if k in _ENFEITES else mola(p)
        v = a + (b - a) * f
        if k in _MINIMOS:
            v = max(_MINIMOS[k], v)
        out[k] = v
    return out


FIM_TRACOS = DURACAO_TRACO + max(ATRASO.values())


def _semente(de_nome: str, para_nome: str) -> int:
    return sum((i + 1) * ord(c) for i, c in enumerate(de_nome + ">" + para_nome)) % 100003


def quadro_transicao(de_nome: str, para_nome: str, p: float) -> dict:
    """Um quadro qualquer de uma transição (p = 0..1 de DURACAO); o teste monta tiras com isto."""
    t = max(0.0, min(1.0, p)) * DURACAO
    q = misturar_boiando(parametros(de_nome), parametros(para_nome), t)
    q["impulsos"] = ((t, _semente(de_nome, para_nome), 1.0),)
    q["esticar"] = balanco(p)
    return q


# ---------------------------------------------------------------- líquido
# Harmônicas das ondas da superfície: (k = quantas cristas na volta, amplitude relativa).
# A frequência cresce com k^1,5, como ondas de tensão superficial numa gota de verdade.
_HARMONICAS = ((2, 0.042), (3, 0.048), (4, 0.030), (5, 0.016), (6, 0.008))


def respiracao(f: float) -> float:
    """-1..1: puxa o ar mais rápido do que solta, como quem dorme."""
    p = (f / RESPIRA) % 1.0
    return math.sin(math.pi * p / 0.42 - math.pi / 2) if p < 0.42 else \
        math.cos(math.pi * (p - 0.42) / 0.58)


def deformacao(q: dict, atraso: float = 0.0):
    """Estado do líquido no quadro q visto com `atraso` segundos (os traços usam atraso > 0).

    Devolve (sx, sy, dy, ondas): amassa/estica, afundada e a lista de (k, amplitude, fase)
    das ondas que andam pela borda. Cada impulso (uma troca de expressão) soma as suas ondas,
    então trocar de novo no meio de uma transição não dá corte: as ondas velhas continuam
    morrendo enquanto as novas nascem.
    """
    sx = sy = 1.0
    dy = 0.0
    ondas = []
    for idade, semente, forca in q.get("impulsos", ()):
        t = idade - atraso
        if t <= 0 or t >= DURACAO:
            continue
        p = t / DURACAO
        fim = (1 - p) ** 2                       # chega a zero sem tranco
        s = balanco(p, forca)
        sx += 0.10 * s
        sy -= 0.10 * s
        dy += 3.0 * s                            # amassa afundando, estica subindo
        nasce = 1 - math.exp(-t / 0.07)          # a onda nasce rápido, mas não do nada
        rnd = random.Random(semente)
        for k, amp in _HARMONICAS:
            fase0 = rnd.uniform(0, 2 * math.pi)
            sentido = rnd.choice((-1, 1))
            w = 2 * math.pi * 1.5 * (k / 2) ** 1.5
            a = forca * amp * nasce * math.exp(-t / 0.45) * fim
            ondas.append((k, a, fase0 + sentido * w * t))
    agito = q.get("agito", 0.0)
    if agito > 0.001:                            # ouvindo/falando: o líquido não para quieto
        f = q.get("fase", 0.0) - atraso
        ondas.append((2, 0.020 * agito, f * 2.1))
        ondas.append((3, 0.016 * agito, -f * 3.3 + 1.7))
        ondas.append((4, 0.010 * agito, f * 4.6 + 0.6))
        respira = math.sin(f * 2.6)
        sy += 0.018 * agito * respira
        sx -= 0.012 * agito * respira
    escuta = q.get("escuta", 0.0)
    if escuta > 0.002:                           # o usuário falando: o líquido sacode forte
        f = q.get("fase", 0.0) - atraso
        ondas.append((2, 0.045 * escuta, f * 3.4))
        ondas.append((3, 0.040 * escuta, -f * 5.0 + 0.9))
        ondas.append((5, 0.022 * escuta, f * 8.1 + 2.3))
        sy += 0.05 * escuta
        sx -= 0.03 * escuta
        dy -= 2.0 * escuta
    fala = q.get("fala", 0.0)
    if fala > 0.001:                             # falando: ondas mais fortes ligadas ao volume
        f = q.get("fase", 0.0) - atraso
        ondas.append((3, 0.030 * fala, f * 5.2))
        ondas.append((5, 0.016 * fala, -f * 7.8))
        ondas.append((2, 0.018 * fala, -f * 3.0 + 2.2))
        sy += 0.035 * fala
        sx -= 0.018 * fala
        dy -= 1.2 * fala
    sono = q.get("sono", 0.0)
    if sono > 0.001:                             # dormindo: enche e esvazia devagar
        f = q.get("fase", 0.0) - atraso
        r = respiracao(f)
        sy += 0.030 * sono * r
        sx -= 0.018 * sono * r
        dy -= 1.2 * sono * r
        ondas.append((2, 0.006 * sono, f * 0.9))
    pisc = q.get("piscar", 0.0)
    if pisc:
        sy -= 0.012 * pisc
        sx += 0.008 * pisc
    return sx, sy, dy, ondas


def _raio(theta: float, ondas) -> float:
    r = 1.0
    for k, a, fase in ondas:
        r += a * math.cos(k * theta - fase)
    return max(0.86, min(1.14, r))


def _curva_fechada(pts) -> QPainterPath:
    """Liga os pontos com splines (Catmull-Rom → Bézier): borda lisa, sem quinas."""
    n = len(pts)
    path = QPainterPath(pts[0])
    for i in range(n):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        path.cubicTo(p1 + (p2 - p0) / 6.0, p2 - (p3 - p1) / 6.0, p2)
    path.closeSubpath()
    return path


# ---------------------------------------------------------------- desenho
BRANCO = QColor(250, 250, 252)
SOMBRA = QColor(196, 204, 220)
TINTA = QColor(16, 16, 20)
LINGUA = QColor(236, 120, 140)
BOCHECHA = QColor(255, 160, 180)
GOTA_SUOR = QColor(170, 214, 255)

# caixa de visão em "unidades do rosto": o corpo tem ~90 de largura; sobra espaço à direita
# e em cima para os enfeites (z, pontinhos, ?).
CAIXA = QRectF(-60, -72, 138, 124)
CENTRO = QPointF(0, -8)     # centro da bolha
RX, RY = 45.0, 43.5         # quase um círculo, só um tiquinho mais largo
PONTOS = 30                 # pontos da borda


def _bolha(q: dict, sx: float, sy: float, dy: float, ondas) -> QPainterPath:
    rx = RX * q["largura"] * sx
    ry = RY * q["altura"] * sy
    cx, cy = CENTRO.x(), CENTRO.y() + dy
    pts = []
    for i in range(PONTOS):
        th = 2 * math.pi * i / PONTOS
        r = _raio(th, ondas)
        pts.append(QPointF(cx + rx * r * math.cos(th), cy + ry * r * math.sin(th)))
    return _curva_fechada(pts)


def _ponto_borda(q, sx, sy, dy, ondas, graus: float, fator: float) -> QPointF:
    th = math.radians(graus)
    r = _raio(th, ondas) * fator
    return QPointF(CENTRO.x() + RX * q["largura"] * sx * r * math.cos(th),
                   CENTRO.y() + dy + RY * q["altura"] * sy * r * math.sin(th))


def _arco(q, sx, sy, dy, ondas, de: float, ate: float, fator: float, passos: int = 6):
    pts = [_ponto_borda(q, sx, sy, dy, ondas, de + (ate - de) * i / passos, fator)
           for i in range(passos + 1)]
    path = QPainterPath(pts[0])
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]
        path.quadTo(a, (a + b) / 2) if i < len(pts) - 1 else path.quadTo(a, b)
    return path


def _olho(cx, cy, ab, arco, topo, larg) -> QPainterPath:
    ew = 7.0 * larg
    eh = 9.2 * ab
    dy = -arco * 6.5
    cima = cy - (eh * topo) / 0.75 + dy
    baixo = cy + eh / 0.75 + dy
    p = QPainterPath(QPointF(cx - ew, cy))
    p.cubicTo(cx - ew, cima, cx + ew, cima, cx + ew, cy)
    p.cubicTo(cx + ew, baixo, cx - ew, baixo, cx - ew, cy)
    p.closeSubpath()
    return p


def _z(painter: QPainter, x, y, tam):
    p = QPainterPath(QPointF(x, y))
    p.lineTo(x + tam, y)
    p.lineTo(x, y + tam)
    p.lineTo(x + tam, y + tam)
    painter.drawPath(p)


def _boiar(q: dict, atraso: float, ganho: float = 1.15) -> QTransform:
    """Transformação de um traço do rosto: segue o líquido com atraso, como se boiasse."""
    sx, sy, dy, ondas = deformacao(q, atraso)
    # a onda que passa empurra o traço um pouquinho para o lado/para cima
    ox = oy = 0.0
    for k, a, fase in ondas:
        if k <= 3:
            ox += a * 40 * math.cos(fase) * 0.5
            oy += a * 40 * math.sin(fase) * 0.5
    t = QTransform()
    t.translate(CENTRO.x() + ox * ganho, CENTRO.y() + (dy + oy) * ganho)
    t.scale(1 + (sx - 1) * ganho, 1 + (sy - 1) * ganho)
    t.translate(-CENTRO.x(), -CENTRO.y())
    return t


def desenhar(painter: QPainter, rect: QRectF, q: dict, opacidade: float = 1.0,
             fundo: bool = False, tinta: QColor | None = None, corpo: bool = True):
    """Pinta um quadro do bonequinho dentro de rect. q = parâmetros (ver NEUTRO).
    tinta: cor que tinge o líquido (o modo Ultron passa vermelho); None = branquinho.
    corpo=False: só o rosto (as notícias desenham o corpo como parte do líquido delas)."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    if fundo:
        painter.fillRect(rect, QColor(0, 0, 0))
    painter.setOpacity(opacidade)
    escala = min(rect.width() / CAIXA.width(), rect.height() / CAIXA.height())
    painter.translate(rect.center())
    painter.scale(escala, escala)
    painter.translate(-CAIXA.center())
    base = painter.transform()

    # inclinação da cabeça: gira em volta do centro da bolha
    giro = QTransform()
    giro.translate(CENTRO.x(), CENTRO.y())
    giro.rotate(q["incl"])
    giro.translate(-CENTRO.x(), -CENTRO.y())
    painter.setTransform(giro * base)

    # ---- corpo: bolha de líquido com ondas andando pela borda
    sx, sy, dy, ondas = deformacao(q)
    com_corpo, corpo = corpo, _bolha(q, sx, sy, dy, ondas)
    raio = max(RX * q["largura"], RY * q["altura"])
    c = QPointF(CENTRO.x(), CENTRO.y() + dy)
    grad = QRadialGradient(c + QPointF(-0.04 * raio, -0.10 * raio), raio * 1.10,
                           c + QPointF(-0.14 * raio, -0.26 * raio))
    grad.setColorAt(0.0, QColor(255, 255, 255))
    grad.setColorAt(0.55, BRANCO)
    grad.setColorAt(0.80, QColor(238, 241, 247))
    grad.setColorAt(0.93, QColor(220, 226, 238))
    grad.setColorAt(1.0, SOMBRA)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(grad))
    if com_corpo:
        painter.drawPath(corpo)

    painter.save()
    if not com_corpo:
        painter.setClipRect(QRectF())        # sem corpo: nada de sombra, reflexo nem brilho
    painter.setClipPath(corpo, Qt.IntersectClip)
    painter.setBrush(Qt.NoBrush)
    # sombra interna sutil que acompanha a borda ondulada
    painter.setPen(QPen(QColor(160, 172, 196, 34), 5))
    painter.drawPath(corpo)
    # luz que atravessa o líquido e acende a borda de baixo (refração)
    painter.setPen(QPen(QColor(255, 255, 255, 190), 2.6, Qt.SolidLine, Qt.RoundCap))
    painter.drawPath(_arco(q, sx, sy, dy, ondas, 42, 104, 0.87))
    if tinta is not None:                 # tinge o líquido mantendo as sombras (multiplicar)
        painter.setCompositionMode(QPainter.CompositionMode_Multiply)
        painter.fillRect(corpo.boundingRect().adjusted(-2, -2, 2, 2), tinta)
    painter.restore()

    # brilho: um reflexo curvo no alto à esquerda e uma bolinha de luz
    if com_corpo:
        painter.setPen(QPen(QColor(255, 255, 255), 5.0, Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(_arco(q, sx, sy, dy, ondas, 194, 232, 0.79))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawEllipse(_ponto_borda(q, sx, sy, dy, ondas, 248, 0.80), 2.6, 2.6)

    # ---- bochechas (boiam junto com os olhos)
    painter.setTransform(_boiar(q, ATRASO_OLHOS) * giro * base)
    if q["bochecha"] > 0.01:
        cor = QColor(BOCHECHA)
        cor.setAlphaF(min(1.0, 0.55 * q["bochecha"]))
        painter.setPen(Qt.NoPen)
        painter.setBrush(cor)
        for lado in (-1, 1):
            painter.drawEllipse(QPointF(lado * 29, 5), 7.0, 4.2)
    if q["rubor"] > 0.01:
        cor = QColor(220, 90, 120)
        cor.setAlphaF(min(1.0, q["rubor"]) * 0.8)
        painter.setPen(QPen(cor, 1.6, Qt.SolidLine, Qt.RoundCap))
        for lado in (-1, 1):
            for i in range(3):
                x = lado * 29 + (i - 1) * 4
                painter.drawLine(QPointF(x - 1.3, 7.5), QPointF(x + 1.3, 2.5))

    # ---- olhos (pretos, com brilho), seguem o olhar
    ox = q["olhar_x"] * 4.5
    oy = q["olhar_y"] * 3.5
    piscar = q.get("piscar", 0.0)
    for lado, ab, arco in ((-1, q["oe"], q["ae"]), (1, q["od"], q["ad"])):
        ab = ab * (1 - piscar)
        cx, cy = lado * 17 + ox, -10 + oy
        caminho = _olho(cx, cy, ab, arco, q["topo"], q["olho_larg"])
        painter.setPen(QPen(TINTA, 3.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(TINTA)
        painter.drawPath(caminho)
        if ab > 0.45:
            a = min(1.0, (ab - 0.45) / 0.3)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, int(255 * a)))
            r = 2.6 * min(1.3, ab)
            painter.drawEllipse(QPointF(cx + 2.6 * q["olho_larg"],
                                        cy - 4.6 * min(ab, 1.2) * q["topo"]), r, r)
            painter.drawEllipse(QPointF(cx - 2.4, cy + 3.4 * min(ab, 1.2)), r * 0.45, r * 0.45)

    # ---- sobrancelhas: tracinhos redondos (as que boiam mais atrasadas)
    painter.setTransform(_boiar(q, ATRASO_SOBRANCELHAS, 1.3) * giro * base)
    painter.setPen(QPen(TINTA, 3.6, Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    for lado, h in ((-1, q["se"]), (1, q["sd"])):
        cx = lado * 17 + ox * 0.5
        cy = -29 - h * 7.5 + oy * 0.3
        meio = 6.0
        fora = QPointF(cx + lado * meio, cy - q["s_incl"] * 1.2)     # ponta de fora
        dentro = QPointF(cx - lado * meio, cy + q["s_incl"] * 3.2)   # ponta perto do nariz
        ctrl = QPointF(cx, cy - q["s_curva"] * 4.5 + q["s_incl"] * 0.8)
        p = QPainterPath(fora)
        p.quadTo(ctrl, dentro)
        painter.drawPath(p)

    # ---- boca (pequena e expressiva)
    painter.setTransform(_boiar(q, ATRASO_BOCA) * giro * base)
    mx = q["b_torta"] * 3.0 + ox * 0.4
    my = 9 + oy * 0.4
    mw = 8.5 * q["b_larg"]
    ab = q["b_ab"] + 0.75 * q.get("fala", 0.0)
    if q.get("sono", 0.0) > 0.001:               # a boquinha abre um tico soltando o ar
        ab += 0.10 * q["sono"] * max(0.0, -respiracao(q.get("fase", 0.0)))
    curva = q["b_curva"]
    onda = q["b_onda"]
    esq = QPointF(mx - mw, my - q["b_torta"] * 2.5 - curva * 1.5)
    dir_ = QPointF(mx + mw, my + q["b_torta"] * 2.5 - curva * 1.5)
    cu = my + curva * 7.5 - ab * 4
    cl = my + curva * 7.5 + ab * 16
    boca = QPainterPath(esq)
    boca.cubicTo(mx - mw * 0.5, cu - onda * 5, mx + mw * 0.5, cu + onda * 5, dir_.x(), dir_.y())
    painter.setPen(QPen(TINTA, 3.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if ab > 0.06:
        boca.cubicTo(mx + mw * 0.6, cl + onda * 4, mx - mw * 0.6, cl - onda * 4, esq.x(), esq.y())
        boca.closeSubpath()
        painter.setBrush(TINTA)
        painter.drawPath(boca)
        if ab > 0.3:            # linguinha
            painter.save()
            painter.setClipPath(boca)
            painter.setPen(Qt.NoPen)
            painter.setBrush(LINGUA)
            fundo_boca = my + curva * 7.5 + ab * 12
            painter.drawEllipse(QPointF(mx, fundo_boca), mw * 0.55, 3 + ab * 3.5)
            painter.restore()
    else:
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(boca)

    # ---- suor (dentro do corpo, perto da testa)
    painter.setTransform(giro * base)
    if q["suor"] > 0.01:
        painter.save()
        painter.setOpacity(opacidade * min(1.0, q["suor"]))
        gota = QPainterPath(QPointF(33, -36))
        gota.cubicTo(35, -31, 39, -27, 39, -23)
        gota.cubicTo(39, -19, 27, -19, 27, -23)
        gota.cubicTo(27, -27, 31, -31, 33, -36)
        painter.setPen(QPen(QColor(90, 140, 190), 1.4))
        painter.setBrush(GOTA_SUOR)
        painter.drawPath(gota)
        painter.restore()

    # ---- enfeites fora do corpo (sem a inclinação do corpo)
    painter.setTransform(base)
    if q["z"] > 0.01:
        painter.save()
        painter.setOpacity(opacidade * min(1.0, q["z"]))
        painter.setPen(QPen(QColor(255, 255, 255), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        sono = q.get("sono", 0.0)
        if sono > 0.01:
            # três zZz saem um atrás do outro: sobem em zigue-zague, crescem e somem
            base_op = painter.opacity()
            for k in range(3):
                u = ((q.get("fase", 0.0) + k * CICLO_Z / 3) / CICLO_Z) % 1.0
                op = min(1.0, u / 0.15) * (1.0 if u < 0.6 else max(0.0, 1 - (u - 0.6) / 0.4))
                painter.setOpacity(base_op * op * sono)
                tam = 4.5 + 6 * u
                x = 44 + 20 * u + 3.5 * math.sin(u * 2 * math.pi * 1.3)
                y = -38 - 28 * u
                pena = QPen(painter.pen())
                pena.setWidthF(1.6 + 1.4 * u)
                painter.setPen(pena)
                _z(painter, x, y - tam, tam)
        else:
            _z(painter, 46, -50, 8)
            _z(painter, 60, -66, 11)
        painter.restore()
    if q["pontos"] > 0.01:
        painter.save()
        painter.setOpacity(opacidade * min(1.0, q["pontos"]))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        for x, y, r in ((47, -46, 2.6), (57, -54, 3.3), (68, -63, 4.2)):
            painter.drawEllipse(QPointF(x, y), r, r)
        painter.restore()
    for chave, letra in (("interrogacao", "?"), ("exclamacao", "!")):
        if q[chave] > 0.01:
            painter.save()
            painter.setOpacity(opacidade * min(1.0, q[chave]))
            fonte = QFont()
            fonte.setPixelSize(26)
            fonte.setBold(True)
            painter.setFont(fonte)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(QRectF(46, -74, 26, 32), Qt.AlignCenter, letra)
            painter.restore()
    painter.restore()


# ---------------------------------------------------------------- modelo animado
class ModeloRosto(QObject):
    """Estado + animação do bonequinho. Só usa a thread da tela."""
    mudou = Signal()

    def __init__(self, parent=None, piscar: bool = True):
        super().__init__(parent)
        self.nome = "neutro"
        self.atual = parametros("neutro")
        self._de = dict(self.atual)
        self._para = dict(self.atual)
        self._t0 = 0.0                  # início da mudança dos traços (0 = parado)
        self._impulsos = []             # [início, semente, força] de cada onda viva no corpo
        self._piscada_t0 = 0.0
        self._fala = 0.0                # volume mostrado (0..1)
        self._fala_alvo = 0.0           # volume que chegou da voz; a boca vai até ele com suavidade
        self._agito = 0.0               # 0..1: quanto o líquido ondula sozinho (ouvindo/falando)
        self._escuta = 0.0              # voz do usuário chegando (ouvindo): sacode o líquido
        self._escuta_alvo = 0.0
        self._agito_alvo = 0.0
        self._falando = False
        self._sono = 0.0                # 0..1: entra devagar quando dorme, sai rápido ao acordar
        self._ultimo_fala = 0.0
        self._fala_pendente = False
        self.pausado = False
        self.quadros = 0                # quantos quadros a animação pediu (o teste de CPU usa)

        self._quadro = QTimer(self)
        self._quadro.setInterval(QUADRO_MS)
        self._quadro.timeout.connect(self._tique)
        self._piscador = QTimer(self)
        self._piscador.setSingleShot(True)
        self._piscador.timeout.connect(self.piscar)
        self._fala_timer = QTimer(self)
        self._fala_timer.setSingleShot(True)
        self._fala_timer.timeout.connect(self._soltar_fala)
        self._quer_piscar = piscar
        self._agendar_piscada()

    # ---------- comandos
    def definir(self, nome: str, imediato: bool = False):
        nome = normalizar_nome(nome)
        if nome == self.nome and not imediato:
            return
        self.nome = nome
        alvo = parametros(nome)
        if imediato:
            self.atual = dict(alvo)
            self._de = dict(alvo)
            self._para = alvo
            self._t0 = 0.0
            self._impulsos = []
            self.mudou.emit()
            if nome == "dormindo" and not self.pausado and not self._quadro.isActive():
                self._quadro.start()
        else:
            agora = time.monotonic()
            self._de = dict(self.atual)
            self._para = alvo
            self._t0 = agora
            # ondas que ainda estão vivas continuam; a nova soma por cima (no máximo 3)
            forca = 1.0 if not self._impulsos else 0.7
            self._impulsos = [i for i in self._impulsos if agora - i[0] < DURACAO][-2:]
            self._impulsos.append([agora, random.randrange(100003), forca])
            self._ligar_quadros()
        self._agendar_piscada()

    def impulso(self, forca: float = 0.8):
        """Só as ondas, sem trocar de cara: o líquido saiu ou voltou para o corpo (notícias)."""
        if self.pausado:
            return
        agora = time.monotonic()
        self._impulsos = [i for i in self._impulsos if agora - i[0] < DURACAO][-2:]
        self._impulsos.append([agora, random.randrange(100003), max(0.0, min(1.5, forca))])
        self._ligar_quadros()

    def falando(self, sim: bool):
        self._falando = bool(sim)
        if not sim:
            self._fala_alvo = 0.0         # a boca fecha suavemente no próximo quadro
            if self._fala and not self._quadro.isActive() and not self.pausado:
                self._quadro.start()

    def volume(self, v: float):
        """Volume (0..1). Falando: é a voz do Atlas e mexe a boca. Ouvindo: é a voz do usuário
        e sacode o líquido. O quadro de 30 fps chega lá suavemente."""
        v = max(0.0, min(1.0, float(v)))
        if not self._falando:
            if not self._agito_alvo:          # dormindo: o microfone não mexe nada
                return
            self._escuta_alvo = v
        else:
            self._fala_alvo = v
        if not self._quadro.isActive() and not self.pausado:
            self._quadro.start()

    def agitar(self, nivel: float):
        """Ouvindo/falando: o líquido fica ondulando o tempo todo (0 = quieto, 1 = bem agitado).
        Só gasta CPU enquanto nivel > 0; voltando a 0, acalma suave e para."""
        self._agito_alvo = max(0.0, min(1.0, float(nivel)))
        if (self._agito_alvo or self._agito) and not self._quadro.isActive() and not self.pausado:
            self._quadro.start()

    def pausar(self, sim: bool):
        """Escondido: não pisca nem anima."""
        self.pausado = bool(sim)
        if sim:
            self._piscador.stop()
            self._quadro.stop()
            if self._t0:
                self.atual = dict(self._para)
                self._t0 = 0.0
            self._impulsos = []
            self._piscada_t0 = 0.0
        else:
            self._agendar_piscada()
            if self.nome == "dormindo":
                self._quadro.start()

    def piscar(self):
        if self.pausado or self.nome == "dormindo":
            return
        self._piscada_t0 = time.monotonic()
        self._ligar_quadros()
        self._agendar_piscada()

    def quadro(self) -> dict:
        """Parâmetros do quadro atual, com ondas do corpo, piscada e fala."""
        q = dict(self.atual)
        agora = time.monotonic()
        if self._impulsos:
            q["impulsos"] = tuple((agora - t0, s, f) for t0, s, f in self._impulsos)
            q["esticar"] = balanco((agora - self._impulsos[-1][0]) / DURACAO)
        if self._piscada_t0:
            p = (agora - self._piscada_t0) / PISCADA
            # fecha rápido e macio, abre um pouco mais devagar
            q["piscar"] = suave(p / 0.4) if p < 0.4 else 1 - suave((p - 0.4) / 0.6)
        q["fala"] = self._fala
        q["agito"] = self._agito
        q["escuta"] = self._escuta
        q["sono"] = self._sono
        q["fase"] = agora % 1000.0
        return q

    # ---------- interno
    def _agendar_piscada(self):
        self._piscador.stop()
        if self._quer_piscar and not self.pausado and self.nome != "dormindo":
            self._piscador.start(random.randint(3000, 7000))

    def _ligar_quadros(self):
        if not self.pausado and not self._quadro.isActive():
            self._quadro.start()
        self.mudou.emit()

    def _tique(self):
        self.quadros += 1
        agora = time.monotonic()
        ativo = False
        if self._t0:
            t = agora - self._t0
            if t >= FIM_TRACOS:
                self.atual = dict(self._para)
                self._t0 = 0.0
            else:
                self.atual = misturar_boiando(self._de, self._para, t)
                ativo = True
        if self._impulsos:
            self._impulsos = [i for i in self._impulsos if agora - i[0] < DURACAO]
            ativo = ativo or bool(self._impulsos)
        if self._piscada_t0:
            if agora - self._piscada_t0 >= PISCADA:
                self._piscada_t0 = 0.0
            else:
                ativo = True
        # boca: abre rápido e fecha mais devagar, como uma boca de verdade
        if self._falando or self._fala > 0.005:
            k = 0.55 if self._fala_alvo > self._fala else 0.28
            self._fala += (self._fala_alvo - self._fala) * k
            if not self._falando and self._fala < 0.005:
                self._fala = 0.0
            ativo = True
        if self._escuta_alvo or self._escuta > 0.003:
            k = 0.5 if self._escuta_alvo > self._escuta else 0.12   # sobe na hora, desce devagar
            self._escuta += (self._escuta_alvo - self._escuta) * k
            if not self._agito_alvo:
                self._escuta_alvo = 0.0
            if self._escuta < 0.003 and not self._escuta_alvo:
                self._escuta = 0.0
            ativo = True
        if self._agito_alvo or self._agito > 0.002:
            self._agito += (self._agito_alvo - self._agito) * 0.08   # entra e sai devagar
            if not self._agito_alvo and self._agito <= 0.002:
                self._agito = 0.0
            ativo = True
        dormindo = self.nome == "dormindo"
        if dormindo or self._sono > 0.002:
            self._sono += ((1.0 if dormindo else 0.0) - self._sono) * (0.06 if dormindo else 0.3)
            if not dormindo and self._sono <= 0.002:
                self._sono = 0.0
            # só a respiração: 20 fps; qualquer outra coisa animando volta aos 30 fps
            self._quadro.setInterval(SONO_MS if dormindo and not ativo else QUADRO_MS)
            ativo = True
        elif self._quadro.interval() != QUADRO_MS:
            self._quadro.setInterval(QUADRO_MS)
        if not ativo:
            self._quadro.stop()          # acabou: CPU volta a zero
        self._ultimo_fala = agora
        self.mudou.emit()

    def _soltar_fala(self):
        self._ultimo_fala = time.monotonic()
        self.mudou.emit()

    @property
    def animando(self) -> bool:
        return self._quadro.isActive()


class Rosto(QWidget):
    """O bonequinho sozinho num widget. fundo=True: quadrado preto atrás (a ilha);
    fundo=False: transparente, para ficar em cima de um cartão (Ajustes, configurador)."""

    def __init__(self, parent=None, modelo: ModeloRosto | None = None, fundo: bool = True):
        super().__init__(parent)
        self.modelo = modelo or ModeloRosto(self)
        self.modelo.mudou.connect(self.update)
        self.fundo = fundo
        self.setAttribute(Qt.WA_OpaquePaintEvent, fundo)

    def definir(self, nome: str, imediato: bool = False):
        self.modelo.definir(nome, imediato)

    def paintEvent(self, _ev):
        p = QPainter(self)
        desenhar(p, QRectF(self.rect()), self.modelo.quadro(), fundo=self.fundo)
        p.end()
