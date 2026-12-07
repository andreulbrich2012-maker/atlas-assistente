"""Espadinha, mola, portão da arena e partículas do mapinha (pixel art por código, em cache).

  espada(material, angulo)          a espada inteira girada (lâmina 3 px com fio claro, guarda,
                                    cabo e pomo, contorno escuro); ângulos de 15 em 15 graus
  smear(material, a0, a1)           o arco do golpe (o "rastro" de 2–3 quadros): fio branco por
                                    fora, a cor do material no meio e dither sumindo para dentro
  ANGULOS_GOLPE / SMEAR_GOLPE       a coreografia dos 8 passos do golpe (jogo.GOLPE)
  mola(tema, encolhida) / portao(alt)
  poeira(tema, tam) / faisca() / gota(tema, tipo)
Materiais: "madeira" -> "ferro" -> "ouro" (a progressão da espada, jogo.ESPADAS).
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtGui import QImage

from hud.miniapps.mapinha import arte
from hud.miniapps.mapinha.arte import _canvas, _memo, bayer, contornar, cor, cores, qimg

TINTA = cor(arte.COMUM["tinta"])
# lâmina (escuro -> claro), guarda, cabo
MATERIAL = {
    "madeira": (["#4a2a20", "#94603f", "#b98458", "#e0b07a"], "#94603f", "#4a2a20"),
    "ferro": (["#3a4058", "#8a92a8", "#c8cedb", "#f4f4f4"], "#5a6079", "#4a2a20"),
    "ouro": (["#8f4a1e", "#e0892c", "#ffc94a", "#fff3b0"], "#d23c5a", "#4a2a20"),
}
COMPRIMENTO = {"madeira": 15, "ferro": 17, "ouro": 20}      # lâmina em px de tela

# (ângulo da espada, (início, fim) do rastro ou None) para cada passo do golpe, olhando para a
# direita; 0 grau = para a frente, 90 = para cima. Ergue atrás da cabeça, desce num arco.
ANGULOS_GOLPE = (135, 150, 30, -30, -55, -60, -50, -20)
SMEAR_GOLPE = (None, None, (150, 30), (110, -30), (20, -55), None, None, None)
ANGULO_COSTAS = 115                                          # guardada nas costas


def _ang(a: float, d: int) -> int:
    """Espelha o ângulo para quem olha para a esquerda e arredonda de 15 em 15."""
    if d < 0:
        a = 180 - a
    return int(round(a / 15.0)) * 15 % 360


def espada(material: str, angulo: float, d: int = 1) -> tuple:
    """(QImage, ox, oy): a imagem e onde fica o punho (pivô) dentro dela."""
    a = _ang(angulo, d)
    return _memo(("espada", material, a), lambda: _espada(material, a))


def _espada(material: str, a: int) -> tuple:
    lam, guarda, cabo = MATERIAL[material]
    lam = cores(lam)
    L = COMPRIMENTO[material]
    R = L + 6
    n = 2 * R + 1
    img = _canvas(n, n)
    ca, sa = math.cos(math.radians(a)), -math.sin(math.radians(a))
    px, py = -sa, ca                       # perpendicular (lado "de cima" da lâmina)
    luz = 1 if (px * -0.6 + py * -0.8) > 0 else -1

    def ponto(t, s):
        return int(round(R + ca * t + px * s)), int(round(R + sa * t + py * s))

    t = 1.0
    while t <= L:
        larg = 1 if t < L - 2.5 else 0
        for s in range(-larg, larg + 1):
            x, y = ponto(t, s)
            if s == 0:
                c = lam[2]
            elif s == luz:
                c = lam[3]
            else:
                c = lam[1]
            img[y, x] = c
        t += 0.5
    x, y = ponto(L + 0.6, 0)
    img[y, x] = lam[2]
    for s in np.arange(-3.5, 4.0, 0.5):                       # guarda
        for t in (0.0, 0.6):
            x, y = ponto(t, s)
            img[y, x] = cor(guarda)
    t = -0.5
    while t >= -4.5:                                          # cabo
        x, y = ponto(t, 0)
        img[y, x] = cor(cabo)
        t -= 0.5
    for s in (-0.6, 0.6):                                     # pomo
        x, y = ponto(-5.2, s)
        img[y, x] = cor(guarda)
    if material != "madeira":                                 # brilhinho na lâmina
        x, y = ponto(L * 0.55, luz)
        img[y, x] = cor(arte.COMUM["brilho"])
    img = contornar(img, TINTA)
    return qimg(img), R, R


def smear(material: str, a0: float, a1: float, d: int = 1) -> tuple:
    """(QImage, ox, oy) do rastro do golpe de a0 até a1 (graus, olhando para a direita)."""
    b0, b1 = _ang(a0, d), _ang(a1, d)
    return _memo(("smear", material, b0, b1, d), lambda: _smear(material, a0, a1, d))


def _smear(material: str, a0: float, a1: float, d: int) -> tuple:
    lam = cores(MATERIAL[material][0])
    L = COMPRIMENTO[material]
    R = L + 6
    n = 2 * R + 1
    img = _canvas(n, n)
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    dx, dy = x - R, -(y - R)
    if d < 0:
        dx = -dx
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.degrees(np.arctan2(dy, dx))
    lo, hi = min(a0, a1), max(a0, a1)
    dentro = (ang >= lo) & (ang <= hi) & (r >= 5) & (r <= L + 2)
    # f = 0 na ponta da frente do golpe (a1), 1 lá atrás (a0): o rastro some para trás
    f = np.abs(ang - a1) / max(1e-3, abs(a0 - a1))
    bay = bayer(n, n)
    some = f * 0.9 + (1 - (r - 5) / (L - 3)) * 0.55
    dentro &= some < 0.95 + bay * 0.05
    dentro &= ~((some > 0.55) & (bay < (some - 0.55) * 2.2))
    img[dentro] = lam[2]
    img[dentro & (r > L - 2.5)] = cor(arte.COMUM["brilho"])
    img[dentro & (r > L - 5) & (r <= L - 2.5)] = lam[3]
    img[dentro & (r < 8)] = lam[1]
    return qimg(img), R, R


# ------------------------------------------------------------------ mola e portão
def mola(tema: str, encolhida: bool) -> QImage:
    """Mola de chão (16 px de largura): base, espiral de metal e almofada vermelha."""
    def f():
        h = 9 if encolhida else 15
        img = _canvas(h, 16)
        metal = cores(["#3a4058", "#6b7390", "#a7b0c6", "#e8ecf4"])
        cora = cores(arte.COMUM["coracao"])
        img[h - 2:h, 1:15] = metal[1]
        img[h - 2, 1:15] = metal[2]
        voltas = 3
        topo_mola, base_mola = 4, h - 2
        for k in range(base_mola - topo_mola):
            yy = base_mola - 1 - k
            f_ = (k / max(1, base_mola - topo_mola)) * voltas
            x = 8 + int(round(4 * math.sin(f_ * 2 * math.pi)))
            img[yy, x - 1:x + 1] = metal[3] if math.cos(f_ * 2 * math.pi) > 0 else metal[1]
        img[1:4, 2:14] = cora[1]
        img[1, 3:13] = cora[2]
        img[3, 2:14] = cora[0]
        return qimg(contornar(img, TINTA))
    return _memo(("mola", encolhida), f)


def portao(alt: int) -> QImage:
    """Grade de ferro da arena do chefe (14 px de largura, alt px de altura)."""
    def f():
        img = _canvas(alt, 16)
        ferro = cores(["#2b2e45", "#464c68", "#6b7390", "#97a1b9"])
        for x in (2, 7, 12):
            img[:, x] = ferro[3]
            img[:, x + 1] = ferro[2]
            img[:, x + 2] = ferro[1]
            img[alt - 4:alt, x + 1] = ferro[3]               # pontas
            img[alt - 2:alt, x] = 0
            img[alt - 2:alt, x + 2] = 0
        for y in range(6, alt - 8, 18):
            img[y:y + 3, 1:15] = ferro[2]
            img[y, 1:15] = ferro[3]
            img[y + 2, 1:15] = ferro[1]
        return qimg(contornar(img, TINTA))
    return _memo(("portao", alt), f)


# ------------------------------------------------------------------ partículas
POEIRA = {
    "campo": ("#c8cedb", "#8a92a8"), "noite": ("#5d6894", "#3e4670"),
    "caverna": ("#635c8a", "#433c66"), "neve": ("#ffffff", "#b8cbec"),
    "deserto": ("#f2c46e", "#c47c3c"), "praia": ("#f6dea0", "#d0a060"),
    "cogumelos": ("#9088b8", "#665c94"), "vulcao": ("#66504c", "#36282a"),
    "ceu": ("#ffffff", "#c4cce0"), "pantano": ("#667468", "#4a5852"),
    "castelo": ("#6e6c78", "#52505c"), "ultron": ("#62505a", "#45343c"),
}


def poeira(tema: str, tam: int) -> QImage:
    """Nuvenzinha de poeira (tam 1..3), clara em cima e escura embaixo."""
    def f():
        claro, escuro = POEIRA.get(tema, POEIRA["campo"])
        r = tam + 1
        n = 2 * r + 1
        img = _canvas(n, n)
        for y in range(n):
            for x in range(n):
                if (x - r) ** 2 + (y - r) ** 2 <= r * r + 0.5:
                    img[y, x] = cor(claro) if y <= r else cor(escuro)
        return qimg(img)
    return _memo(("poeira", tema, tam), f)


def faisca() -> QImage:
    def f():
        img = _canvas(5, 5)
        img[2, :] = cor("#fff3b0")
        img[:, 2] = cor("#fff3b0")
        img[2, 2] = cor(arte.COMUM["brilho"])
        return qimg(img)
    return _memo(("faisca",), f)


def gota(cor_clara: str, cor_escura: str) -> QImage:
    def f():
        img = _canvas(3, 3)
        img[0:2, 0:2] = cor(cor_clara)
        img[2, 1:3] = cor(cor_escura)
        img[1:3, 2] = cor(cor_escura)
        return qimg(img)
    return _memo(("gota", cor_clara, cor_escura), f)
