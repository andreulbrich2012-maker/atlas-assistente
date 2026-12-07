"""Arte procedural do mapinha: pixel art estilo 16-bit desenhada só por código (numpy).

Nada é baixado: cada coisa sai de ruído com semente, formas simples (círculos, triângulos),
sombreado com a luz vindo de cima-esquerda e dither ordenado (Bayer 4x4) entre os tons de
uma paleta fechada por tema (~40–50 cores). Tudo é PRÉ-RENDERIZADO e guardado em cache:
  céu (opaco)             degradê em faixas com dither, sol/lua com brilho, estrelas
  camadas de parallax     nuvens, montanhas longe, montanhas perto, morros/floresta
  terreno                 grama/neve/musgo em cima, terra em camadas, pedras, quinas
                          redondas, cipós, ilhas flutuantes de pedra (fase inteira de uma vez)
  sprites                 árvores, pinheiros, flores, cogumelos, cristais, tochas, moedas,
                          bichinhos, bandeira, checkpoint, plataforma móvel
Cada quadro só copia pedaços dessas imagens (cena_jogo.py / cena.py).

As imagens são arrays uint32 0xAARRGGBB (0 = transparente; as cores da paleta são opacas),
virando QImage ARGB32_Premultiplied no fim (ou RGB32 quando opacas).

O mundo do jogo continua em coordenadas de 320x180 (física em fase.py/jogo.py); o desenho é
feito com ESC = 2, num quadro de 640x360 que a janela estica para o monitor (3x em 1080p).
"""
from __future__ import annotations

import math
import random
from typing import Dict, Optional, Tuple

import numpy as np
from PySide6.QtGui import QColor, QImage

ESC = 2
W, H = 640, 360


# ------------------------------------------------------------------ cores
def cor(h: str) -> int:
    return 0xFF000000 | int(h[1:7], 16)


def cores(lista) -> np.ndarray:
    return np.array([cor(c) for c in lista], np.uint32)


def qcor(h: str) -> QColor:
    return QColor(h)


_B4 = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]],
                np.float32) + 0.5) / 16


def bayer(h: int, w: int, ox: int = 0, oy: int = 0) -> np.ndarray:
    ox, oy = ox % 4, oy % 4
    return np.tile(_B4, (h // 4 + 2, w // 4 + 2))[oy:oy + h, ox:ox + w]


def rampa(v, paleta: np.ndarray, bay, duro: float = 0.5) -> np.ndarray:
    """v em [0,1] (escuro -> claro) vira cor da rampa; dither só na faixa de transição
    (duro = largura da transição; 1 = dither em tudo, 0.2 = faixas chapadas com borda)."""
    n = len(paleta)
    f = np.clip(v, 0.0, 1.0) * (n - 1)
    i = np.floor(f)
    r = f - i
    r = np.clip((r - 0.5) / max(duro, 1e-3) + 0.5, 0.0, 1.0)
    i = (i + (r > bay)).astype(np.int32)
    return paleta[np.clip(i, 0, n - 1)]


# ------------------------------------------------------------------ ruído (com semente)
def ruido1(n: int, passo: float, semente: int, periodico: bool = True) -> np.ndarray:
    rng = np.random.default_rng(semente)
    if periodico:
        k = max(1, round(n / passo))
        pts = rng.random(k + 1)
        pts[-1] = pts[0]
        sp = n / k
    else:
        k = int(n / passo) + 2
        pts = rng.random(k + 1)
        sp = passo
    x = np.arange(n) / sp
    i = np.floor(x).astype(np.int32)
    t = x - i
    t = t * t * (3 - 2 * t)
    return pts[np.minimum(i, k)] * (1 - t) + pts[np.minimum(i + 1, k)] * t


def fbm1(n, passo, semente, oitavas=3, periodico=True):
    tot, amp, soma = np.zeros(n), 1.0, 0.0
    for o in range(oitavas):
        tot += amp * ruido1(n, max(1.0, passo / 2 ** o), semente + 101 * o, periodico)
        soma += amp
        amp *= 0.5
    return tot / soma


def ruido2(h: int, w: int, passo: float, semente: int, periodico: bool = True) -> np.ndarray:
    rng = np.random.default_rng(semente)
    if periodico:
        kx = max(1, round(w / passo))
        sx = w / kx
    else:
        kx = int(w / passo) + 2
        sx = passo
    ky = int(h / passo) + 2
    g = rng.random((ky + 1, kx + 1)).astype(np.float32)
    if periodico:
        g[:, -1] = g[:, 0]
    xs = np.arange(w) / sx
    ys = np.arange(h) / passo
    ix = np.floor(xs).astype(np.int32)
    iy = np.floor(ys).astype(np.int32)
    tx = xs - ix
    ty = ys - iy
    tx = (tx * tx * (3 - 2 * tx)).astype(np.float32)[None, :]
    ty = (ty * ty * (3 - 2 * ty)).astype(np.float32)[:, None]
    ix1 = np.minimum(ix + 1, kx)
    iy1 = np.minimum(iy + 1, ky)
    a = g[iy][:, ix]
    b = g[iy][:, ix1]
    c = g[iy1][:, ix]
    d = g[iy1][:, ix1]
    return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty


def fbm2(h, w, passo, semente, oitavas=3, periodico=True):
    tot = np.zeros((h, w), np.float32)
    amp, soma = 1.0, 0.0
    for o in range(oitavas):
        tot += amp * ruido2(h, w, max(1.0, passo / 2 ** o), semente + 977 * o, periodico)
        soma += amp
        amp *= 0.5
    return tot / soma


# ------------------------------------------------------------------ utilidades de imagem
def colar(dst: np.ndarray, src: np.ndarray, x: int, y: int):
    """Cola src em dst (alfa binário: 0 é transparente). Recorta nas bordas."""
    h, w = src.shape
    H_, W_ = dst.shape
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W_, x + w), min(H_, y + h)
    if x0 >= x1 or y0 >= y1:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x]
    np.copyto(dst[y0:y1, x0:x1], s, where=s != 0)


def colar_ciclico(dst: np.ndarray, src: np.ndarray, x: int, y: int):
    """Cola repetindo na horizontal (camadas de parallax sem emenda)."""
    Wd = dst.shape[1]
    for dx in (-Wd, 0, Wd):
        colar(dst, src, x + dx, y)


def contornar(img: np.ndarray, c: int, fora: bool = True, cima: bool = True) -> np.ndarray:
    """Contorno de 1 px: fora=True pinta o ar em volta; False pinta a borda de dentro."""
    s = img != 0
    if fora:
        n = np.zeros_like(s)
        n[1:, :] |= s[:-1, :]
        if cima:
            n[:-1, :] |= s[1:, :]
        n[:, 1:] |= s[:, :-1]
        n[:, :-1] |= s[:, 1:]
        out = img.copy()
        out[n & ~s] = c
        return out
    e = np.zeros_like(s)
    e[1:, :] |= ~s[:-1, :]
    e[:-1, :] |= ~s[1:, :]
    e[:, 1:] |= ~s[:, :-1]
    e[:, :-1] |= ~s[:, 1:]
    out = img.copy()
    out[s & e] = c
    return out


def qimg(arr: np.ndarray, opaco: bool = False) -> QImage:
    a = np.ascontiguousarray(arr, dtype=np.uint32)
    h, w = a.shape
    fmt = QImage.Format_RGB32 if opaco else QImage.Format_ARGB32_Premultiplied
    return QImage(a.data, w, h, w * 4, fmt).copy()


def espelhar(arr: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(arr[:, ::-1])


LUZ = np.array([-0.52, -0.68, 0.52])
LUZ = LUZ / np.linalg.norm(LUZ)
_esferas: dict = {}


def esfera(r: float, achatar: float = 1.0):
    """(máscara, luz 0..1) de uma bolinha de raio r iluminada de cima-esquerda."""
    chave = (round(r * 2) / 2, achatar)
    if chave in _esferas:
        return _esferas[chave]
    ri = int(math.ceil(r))
    y, x = np.mgrid[-ri:ri + 1, -ri:ri + 1].astype(np.float32)
    y = y / achatar
    d2 = (x * x + y * y) / (r * r)
    m = d2 <= 1.0
    z = np.sqrt(np.clip(1 - d2, 0, 1))
    lum = (x / r * LUZ[0] + y / r * LUZ[1] + z * LUZ[2])
    lum = np.clip((lum + 0.35) / 1.35, 0, 1)
    _esferas[chave] = (m, lum)
    return m, lum


def _aro(m):
    e = np.zeros_like(m)
    e[:-1, :] |= ~m[1:, :]
    e[-1, :] = True
    e[:, :-1] |= ~m[:, 1:]
    e[:, -1] = True
    e2 = np.zeros_like(m)                 # 2 px embaixo (separa um tufo do outro)
    e2[:-2, :] |= ~m[2:, :]
    return m & (e | e2)


def tufo(dst, cx, cy, r, paleta, extra=0.0, duro=0.45, achatar=1.0, mapa=None, aro=None):
    """Bolinha sombreada (tufo de folha, nuvem, neve...) pintada direto em dst.
    aro: cor da beirada de baixo/direita (separa os tufos, estilo 16-bit)."""
    m, lum = esfera(r, achatar)
    hh, ww = m.shape
    x0, y0 = int(round(cx)) - ww // 2, int(round(cy)) - hh // 2
    H_, W_ = dst.shape
    a0, b0 = max(0, x0), max(0, y0)
    a1, b1 = min(W_, x0 + ww), min(H_, y0 + hh)
    if a0 >= a1 or b0 >= b1:
        return
    mm = m[b0 - y0:b1 - y0, a0 - x0:a1 - x0]
    v = lum[b0 - y0:b1 - y0, a0 - x0:a1 - x0] + (extra if np.isscalar(extra)
                                                  else extra[b0 - y0:b1 - y0, a0 - x0:a1 - x0])
    q = rampa(v, paleta, bayer(b1 - b0, a1 - a0, a0, b0), duro)
    if aro is not None:
        ar = _aro(m)[b0 - y0:b1 - y0, a0 - x0:a1 - x0]
        q = np.where(ar, aro, q)
    np.copyto(dst[b0:b1, a0:a1], q, where=mm)
    if mapa is not None:
        mapa[b0:b1, a0:a1] |= mm


# ------------------------------------------------------------------ paletas por tema
# Cada rampa vai do escuro para o claro. ~40–50 cores por tema, todas daqui.
COMUM = {
    "tinta": "#1a1c2c", "branco": "#f4f4f4", "brilho": "#ffffff",
    "g_luz": "#c8cedb", "g_sombra": "#8a92a8", "g_funda": "#5a6079",
    "moeda": ["#8f4a1e", "#e0892c", "#ffc94a", "#fff3b0"],
    "coracao": ["#7a1f3d", "#d23c5a", "#ff8a9c"],
    "painel": "#1a1c2c", "painel2": "#262b4a", "borda": "#f4f4f4", "borda2": "#8a92a8",
    "texto": "#f4f4f4", "destaque": "#ffc94a",
}

TEMAS: Dict[str, dict] = {
    "campo": dict(
        ceu=["#1c2766", "#24399a", "#2f56c4", "#4378df", "#629ced", "#8cc2f5", "#bfe3f8"],
        horizonte=0.84, estrelas=0.22,
        astro="sol", astro_rampa=["#ffd166", "#ffe7a1", "#fffbe6"], astro_pos=(518, 64, 25),
        nuvem=["#7a74b8", "#a9a2d8", "#d6d3f0", "#f4f4f4"],
        longe=["#5d68b0", "#7684c6", "#93a2da"], longe_neve=["#b9c2ea", "#e6ebfa"],
        meio=["#33407e", "#3e4f96", "#4c62aa"],
        morro=["#163f45", "#1d584e", "#2a7656", "#3e965e", "#5db466"],
        folha=["#174730", "#256b3a", "#3c8f40", "#62b347", "#9ad257", "#d0ef7c"],
        casca=["#2a1716", "#4a2a20", "#6e4130", "#94603f", "#b98458"],
        terra=["#2a1716", "#4a2a20", "#6e4130", "#94603f"],
        pedra=["#2b2e45", "#464c68", "#6b7390", "#97a1b9", "#c6cddd"],
        flores=["#ff6f91", "#ffd84a", "#7fa6ff", "#f4f4f4"],
        cogumelo=["#7d1f33", "#d93a45", "#ff7a6e"], caule="#efe0c4",
        topo="grama", cipo="vinha",
    ),
    "noite": dict(
        ceu=["#070818", "#0d1130", "#151d48", "#1f2b62", "#2c3b7a", "#413f8c", "#5f4f9c"],
        horizonte=0.86, estrelas=1.0,
        astro="lua", astro_rampa=["#a9a488", "#d9d4b8", "#f7f3df"], astro_pos=(500, 70, 27),
        nuvem=["#1b2150", "#2b3368", "#424b86", "#6670a8"],
        longe=["#1e2858", "#28346c", "#364582"], longe_neve=["#56609a", "#7f88bc"],
        meio=["#121838", "#182048", "#1f2a58"],
        morro=["#08161f", "#0d2229", "#143037", "#1d4146", "#2a5654"],
        folha=["#0a2420", "#123630", "#1d4d42", "#2d6a52", "#4a8e62", "#7fbf82"],
        casca=["#120d1c", "#231a32", "#372a48", "#4f3e62", "#6b5880"],
        terra=["#120d1c", "#231a32", "#372a48", "#4f3e62"],
        pedra=["#14162c", "#262b4a", "#3e4670", "#5d6894", "#8a94b8"],
        flores=["#ff8fb0", "#ffe08a", "#8fe8ff", "#e8f0ff"],
        cogumelo=["#4d1a3e", "#a8366a", "#e86a9a"], caule="#c8c0d8",
        topo="grama", cipo="vinha", vagalume=["#c8ff6a", "#f4ffb8"],
    ),
    "caverna": dict(
        ceu=["#07050d", "#0d0918", "#140f24", "#1c1530", "#251c3e"],
        horizonte=1.0, estrelas=0.0, astro=None,
        nuvem=None,
        longe=["#140f24", "#1d1633", "#271e44"], longe_neve=None,
        meio=["#1a1430", "#251c42", "#322756", "#41356b"],
        morro=["#120d22", "#1d1636", "#2a2149", "#3a2f60", "#4d417a"],
        folha=["#0e2a26", "#18443a", "#256250", "#3a8462", "#5aa874", "#8ed08a"],
        casca=["#1f1210", "#3a2218", "#5c3622", "#7e4f30", "#a06c42"],
        terra=["#130f22", "#211a38", "#30284e", "#433a66"],
        pedra=["#16122a", "#2a2446", "#433c66", "#635c8a", "#8e88b2"],
        cristal=["#173a6a", "#2a78b8", "#4fc3ec", "#a8f2ff", "#effdff"],
        cristal2=["#4a1858", "#8a2c9c", "#d05ad8", "#ff9ff0", "#ffe6fb"],
        chama=["#a8282c", "#ef5a2a", "#ffa63a", "#ffe28a", "#fffbe0"],
        luz=["#3a1f2a", "#5c2c2c"],
        flores=["#8ff0d8", "#4fc3ec", "#d05ad8", "#a8f2ff"],
        cogumelo=["#173a6a", "#2a78b8", "#8ff0d8"], caule="#b8c8e0",
        topo="musgo", cipo="raiz",
    ),
    "neve": dict(
        ceu=["#2c4596", "#3a5cb4", "#4d78cc", "#6896de", "#8ab4ea", "#b2d2f4", "#dcecfc"],
        horizonte=0.84, estrelas=0.12,
        astro="sol", astro_rampa=["#ffe9b0", "#fff4d6", "#ffffff"], astro_pos=(262, 104, 22),
        nuvem=["#8690c4", "#b2bae0", "#dde2f6", "#f8faff"],
        longe=["#8a9cd0", "#b0c0e8", "#dfe8fa"], longe_neve=["#c8d6f2", "#f4f8ff"],
        meio=["#6f84bc", "#8fa4d6", "#b8c9ec"],
        morro=["#5f78b0", "#8299cc", "#a9bce4", "#cfdcf4", "#eef4ff"],
        folha=["#0f2a33", "#173f45", "#235650", "#336f5e", "#4c8a70", "#6fa684"],
        casca=["#22161a", "#3e2a28", "#5e4038", "#80584a", "#a07560"],
        terra=["#1c1830", "#2e2848", "#433c62", "#5a537e"],
        pedra=["#1f2a4a", "#34446e", "#4f6596", "#7690c0", "#a8c0e4"],
        neve=["#5e74a8", "#8aa2d0", "#b8cbec", "#e4eeff", "#ffffff"],
        gelo=["#2c5f96", "#4a9ad0", "#8cdaf2", "#d4f6ff"],
        flores=["#d23c5a", "#ff8a3c", "#f4f4f4", "#8cdaf2"],
        cogumelo=["#7a1f3d", "#d23c5a", "#ff8a9c"], caule="#e4eeff",
        topo="neve", cipo="gelo",
    ),
    "ultron": dict(
        ceu=["#040203", "#0b0306", "#14050a", "#22070e", "#350a13", "#4f0e18", "#73141f"],
        horizonte=0.9, estrelas=0.0,
        astro="olho", astro_rampa=["#a3172a", "#e8283c", "#ff6a76"], astro_pos=(506, 78, 30),
        nuvem=["#14050a", "#240810", "#3a0c16", "#561320"],
        longe=["#12060a", "#1c080e", "#2c0c14"], longe_neve=["#5a1320", "#8a1a28"],
        meio=["#0c0507", "#14070b", "#200a10"],
        morro=["#080406", "#0e0609", "#16090d", "#220c12", "#34101a"],
        folha=["#0b0608", "#1a0a0e", "#2c0d14", "#4a1018", "#7a1020", "#c41e2e"],
        casca=["#0b0608", "#1a0a0e", "#2a1218", "#3a1c22", "#4e262e"],
        terra=["#0e090b", "#18101a", "#241820", "#32222a"],
        pedra=["#0b0608", "#1d1418", "#2e2228", "#45343c", "#62505a"],
        neon=["#7a1020", "#c41e2e", "#ff4a5c", "#ffd0d4"],
        flores=["#ff4a5c", "#c41e2e", "#ffd0d4", "#7a1020"],
        cogumelo=["#4a1018", "#7a1020", "#c41e2e"], caule="#45343c",
        topo="metal", cipo="cabo",
        corpo="#e8283c",
    ),
    "deserto": dict(
        ceu=["#2e4c9a", "#3f68b4", "#5a8acb", "#82acd9", "#b4cfe0", "#e6dcc0", "#f6caa0"],
        horizonte=0.92, estrelas=0.0,
        astro="sol", astro_rampa=["#ffcf6a", "#ffe6a6", "#fffbe8"], astro_pos=(470, 58, 30),
        nuvem=["#b48e86", "#d4b4a4", "#eed8c8", "#fff4ea"],
        longe=["#a8665e", "#c08070", "#d8a48c"], longe_neve=None,
        meio=["#b4643c", "#cc8250", "#e2a266"],
        morro=["#7a3a22", "#9c522c", "#c06e38", "#dc8e4a", "#eeb468"],
        folha=["#173a2c", "#245a3a", "#367a44", "#55984c", "#82b85a", "#b8d878"],
        casca=["#2a160e", "#4a2816", "#6e3e22", "#94582e", "#b8783e"],
        terra=["#4a2418", "#6e3a22", "#94542e", "#b8703c"],
        pedra=["#3e2620", "#64402e", "#8c5e40", "#b4825a", "#d8aa7c"],
        areia=["#9c5a2e", "#c47c3c", "#e0a052", "#f2c46e", "#fde49a"],
        flores=["#ff6f91", "#ffd84a", "#f4f4f4", "#ff9a3c"],
        cogumelo=["#7d1f33", "#d93a45", "#ff7a6e"], caule="#efe0c4",
        topo="areia", cipo="nada",
    ),
    "praia": dict(
        ceu=["#1a4e9c", "#2468b8", "#3488d0", "#4ea6e0", "#76c2ea", "#a6dcf2", "#dcf4fa"],
        horizonte=0.78, estrelas=0.0,
        astro="sol", astro_rampa=["#ffe08a", "#fff0c0", "#ffffff"], astro_pos=(120, 66, 24),
        nuvem=["#8a9ad0", "#b8c4e8", "#e2e8f8", "#ffffff"],
        longe=["#2a6a7a", "#3a8a8a", "#58a896"], longe_neve=None,
        meio=["#0e3a7a", "#14579e", "#1e78bc", "#3a9ad4", "#7cc8e8", "#e4f8ff"],
        morro=["#10403a", "#18584a", "#24745a", "#3a9064", "#5cae6e"],
        folha=["#103a2a", "#1a5a36", "#2a7a3e", "#48a046", "#7cc454", "#b8e070"],
        casca=["#3a2214", "#5c3a20", "#82562e", "#a8763e", "#cc9a58"],
        terra=["#5a3a2a", "#7e5638", "#a07448", "#c49a62"],
        pedra=["#2e3a52", "#46586e", "#64808e", "#8ca8b0", "#c0d8d8"],
        areia=["#b08048", "#d0a060", "#e8c47c", "#f6dea0", "#fff4cc"],
        agua=["#0e3a7a", "#165aa0", "#2480c4", "#4aa8dc", "#a8e4f6"],
        flores=["#ff8fb0", "#ffd84a", "#f4f4f4", "#ff9a3c"],
        cogumelo=["#7d1f33", "#d93a45", "#ff7a6e"], caule="#efe0c4",
        topo="areia", cipo="nada",
    ),
    "cogumelos": dict(
        ceu=["#120c2e", "#1e1444", "#2c1c5c", "#3e2672", "#563486", "#764896", "#a064a4"],
        horizonte=0.92, estrelas=0.6,
        astro="lua", astro_rampa=["#c0a8c8", "#e2d0e6", "#fcf2fc"], astro_pos=(140, 64, 22),
        nuvem=["#2a1e4e", "#3e2c66", "#5a4282", "#7c62a0"],
        longe=["#2c2058", "#3a2a6e", "#4c3a86"], longe_neve=None,
        meio=["#1e1a46", "#28245a", "#34306e"],
        morro=["#0e1e2e", "#142c3a", "#1c4046", "#285a52", "#3a7a5e"],
        folha=["#0c2a2a", "#14403a", "#1e5a4a", "#2e7a5a", "#4c9e6a", "#86c882"],
        casca=["#2a2236", "#463a52", "#6a5a72", "#948098", "#c4b0c0"],
        terra=["#1c1230", "#2c1e44", "#3e2c5a", "#523c70"],
        pedra=["#1a1634", "#2c2852", "#463e72", "#665c94", "#9088b8"],
        chapeu=["#4e1030", "#8a1e4a", "#c43a64", "#f06a86", "#ffb0c0"],
        chapeu2=["#10305e", "#1a5a9a", "#2e8ac8", "#5ec0ea", "#b8f0ff"],
        flores=["#f06a86", "#5ec0ea", "#c8ff9a", "#ffd0f0"],
        cogumelo=["#8a1e4a", "#c43a64", "#f06a86"], caule="#d8c8d8",
        topo="grama", cipo="vinha", vagalume=["#8ae0a0", "#c8ff9a"],
    ),
    "vulcao": dict(
        ceu=["#0c0406", "#1c070a", "#300b0c", "#4a1410", "#6e2012", "#9a3416", "#c8541c"],
        horizonte=0.96, estrelas=0.0, astro=None,
        nuvem=["#1a1012", "#2a1a1c", "#3e2a2a", "#584040"],
        longe=["#24100e", "#341814", "#46201a"], longe_neve=None,
        meio=["#180a0a", "#22100e", "#2e1612"],
        morro=["#0c0808", "#181012", "#241a1a", "#342626", "#463434"],
        folha=["#120c0c", "#1e1414", "#2c1e1c", "#3e2c26", "#584032", "#7a5a40"],
        casca=["#100a0a", "#1e1414", "#2e2020", "#402e2a", "#584038"],
        terra=["#120d0e", "#1e1618", "#2a2022", "#3a2c2e"],
        pedra=["#140e10", "#241a1c", "#36282a", "#4c3a3a", "#66504c"],
        lava=["#6a1008", "#b8280e", "#ec5a16", "#ffa030", "#ffe080"],
        luz=["#3a120c", "#5c1c10"],
        flores=["#ffa030", "#ec5a16", "#ffe080", "#66504c"],
        cogumelo=["#3a1010", "#6a1810", "#b8280e"], caule="#4c3a3a",
        topo="rocha", cipo="nada",
    ),
    "ceu": dict(
        ceu=["#2a4cb0", "#3a66cc", "#4e86e0", "#6ea6ee", "#94c4f6", "#bedcfc", "#eaf6ff"],
        horizonte=0.74, estrelas=0.1,
        astro="sol", astro_rampa=["#fff0b0", "#fff8dc", "#ffffff"], astro_pos=(540, 48, 20),
        nuvem=["#8c9ad8", "#b6c2ee", "#dfe6fb", "#ffffff"],
        longe=["#6a84c8", "#86a0da", "#a6bcea"], longe_neve=None,
        meio=["#8c9ad8", "#b6c2ee", "#dfe6fb", "#ffffff"],
        morro=["#a6b4e6", "#c4d0f2", "#e2e8fa", "#f6f9ff", "#ffffff"],
        folha=["#16482e", "#226a3a", "#368e42", "#58b04c", "#8cd060", "#c8ec84"],
        casca=["#2a1a1a", "#4a2e26", "#6e4634", "#946244", "#bc8658"],
        terra=["#2a2438", "#40384e", "#5a5068", "#766c84"],
        pedra=["#262a48", "#3e4468", "#5e6890", "#8c96b8", "#c4cce0"],
        flores=["#ff8fb0", "#ffe08a", "#ffffff", "#8fe8ff"],
        cogumelo=["#7d1f33", "#d93a45", "#ff7a6e"], caule="#efe0c4",
        topo="grama", cipo="vinha",
    ),
    "pantano": dict(
        ceu=["#0a1414", "#101e1e", "#18292a", "#223636", "#2e4442", "#3e5450", "#56685e"],
        horizonte=0.9, estrelas=0.3,
        astro="lua", astro_rampa=["#a8b098", "#c8ceb4", "#e6ead2"], astro_pos=(420, 60, 20),
        nuvem=["#1a2a2a", "#263a38", "#36504a", "#4c665c"],
        longe=["#1a2a2a", "#22363a", "#2c4446"], longe_neve=None,
        meio=["#121e1e", "#182828", "#203232"],
        morro=["#0a1410", "#101e16", "#18281c", "#223822", "#304a2a"],
        folha=["#0e1c12", "#182c18", "#24401e", "#345826", "#4c7230", "#6e9040"],
        casca=["#140e0c", "#241a14", "#36281e", "#4a3828", "#5e4a34"],
        terra=["#100e0a", "#1c1810", "#2a2418", "#3a3222"],
        pedra=["#141a1a", "#222c2a", "#34403c", "#4a5852", "#667468"],
        lodo=["#0e1c14", "#16301e", "#22462a", "#38603a", "#6a8a50"],
        flores=["#c8ff6a", "#e8e0a0", "#8ab0a0", "#f4ffb8"],
        cogumelo=["#3a2a1a", "#6a5030", "#a08048"], caule="#8a8068",
        topo="lodo", cipo="vinha", vagalume=["#c8ff6a", "#f4ffb8"],
    ),
    "castelo": dict(
        ceu=["#08070e", "#0e0c18", "#141222", "#1c1a2e", "#24223a", "#2e2c48", "#3a3858"],
        horizonte=1.0, estrelas=0.0, astro=None,
        nuvem=None,
        longe=["#14121e", "#1c1a2a", "#262436", "#302e44"], longe_neve=None,
        meio=["#1a1826", "#24223a", "#302e4a", "#3e3c5c"],
        morro=["#100e18", "#1a1826", "#262436", "#34324a", "#46445e"],
        folha=["#0c1a14", "#142a1e", "#1e3c28", "#2c5434", "#3e6e40", "#5a8c4c"],
        casca=["#1e120c", "#341e14", "#4e2e1e", "#6a4228", "#8a5a36"],
        terra=["#16141e", "#24222e", "#34323e", "#46444e"],
        pedra=["#14121c", "#26242e", "#3a3844", "#52505c", "#6e6c78"],
        estandarte=["#4a0e1a", "#8a1a2c", "#c42e3e", "#ffc94a"],
        chama=["#a8282c", "#ef5a2a", "#ffa63a", "#ffe28a", "#fffbe0"],
        luz=["#2a1a24", "#3e2228"],
        janela=["#1a2a5a", "#2c4a8a", "#5a7ec0", "#c8d8ff"],
        flores=["#c42e3e", "#ffc94a", "#8a92a8", "#f4f4f4"],
        cogumelo=["#3a2a1a", "#6a5030", "#a08048"], caule="#8a8068",
        topo="tijolo", cipo="vinha",
    ),
}


def paleta(tema: str) -> dict:
    """Cores do tema como QColor (inclui as comuns), para o QPainter."""
    T = TEMAS[tema]
    out = {}
    for k, v in {**COMUM, **T}.items():
        if isinstance(v, str) and v.startswith("#"):
            out[k] = QColor(v)
        elif isinstance(v, list) and v and isinstance(v[0], str):
            for i, c in enumerate(v):
                out[f"{k}{i}"] = QColor(c)
    return out


def _rp(tema: str, nome: str) -> np.ndarray:
    return cores(TEMAS[tema][nome])


_BIOMAS_NOVOS = ("deserto", "praia", "cogumelos", "vulcao", "ceu", "pantano", "castelo")

# ------------------------------------------------------------------ céu
_cache: dict = {}


def _memo(chave, f):
    v = _cache.get(chave)
    if v is None:
        v = f()
        _cache[chave] = v
    return v


def estrelas(tema: str) -> list:
    """Estrelas grandes que cintilam (x, y, fase) — desenhadas por quadro."""
    ceu(tema)
    return _cache.get(("estrelas", tema), [])


def ceu(tema: str) -> QImage:
    return _memo(("ceu", tema), lambda: qimg(_ceu_arr(tema), opaco=True))


def _ceu_arr(tema: str) -> np.ndarray:
    T = TEMAS[tema]
    rng = random.Random(hash(tema) & 0xffff)
    bay = bayer(H, W)
    y = np.arange(H, dtype=np.float32)[:, None] * np.ones((1, W), np.float32)
    x = np.arange(W, dtype=np.float32)[None, :] * np.ones((H, 1), np.float32)
    pal = _rp(tema, "ceu")
    if tema == "caverna":
        tex = fbm2(H, W, 40, 11, 4)
        vin = 1 - np.abs(y / H - 0.55) * 1.4
        v = np.clip(tex * 0.55 + vin * 0.55 - 0.15, 0, 1)
        img = rampa(v, pal, bay, 0.7)
        # veios de rocha (rachaduras escuras) e brilhinhos de cristal ao longe
        veio = (np.abs(fbm2(H, W, 34, 12, 3) - 0.5) < 0.008) & (bay < 0.7)
        img[veio] = pal[1]
        cr = _rp(tema, "cristal")
        for _ in range(26):
            cx, cy = rng.randrange(W), rng.randrange(20, H - 60)
            img[cy, cx] = cr[2]
            if rng.random() < 0.4:
                img[cy, (cx + 1) % W] = cr[1]
        _cache[("estrelas", tema)] = []
        return img
    v = (y / (H * T["horizonte"])) ** 1.15
    lista = []
    ax = T.get("astro")
    if ax:
        sx, sy, r = T["astro_pos"]
        d = np.sqrt((x - sx) ** 2 + ((y - sy) * 1.05) ** 2)
        brilho = np.clip(1 - (d - r) / (3.4 * r), 0, 1) ** 1.4
        vs = float((sy / (H * T["horizonte"])) ** 1.15)
        v = np.maximum(v, vs + brilho * (0.5 if ax != "olho" else 0.55))
    img = rampa(v, pal, bay, 0.32)
    # estrelinhas (no campo de dia só lá no alto, onde o céu é escuro)
    dens = T.get("estrelas", 0)
    if dens > 0:
        brancas = [cor(COMUM["branco"]), cor("#c8d8ff"), cor("#ffe9a0")]
        limite = int(H * (0.62 if dens > 0.5 else 0.30))
        for _ in range(int(360 * dens)):
            ex, ey = rng.randrange(W), rng.randrange(2, limite)
            if v[ey, ex] > 0.55 * (1 if dens > 0.5 else 0.7):
                continue
            img[ey, ex] = brancas[rng.randrange(3)] if rng.random() < 0.5 else pal[min(4, len(pal) - 1)]
        for _ in range(int(26 * dens) + 3):
            ex, ey = rng.randrange(4, W - 4), rng.randrange(4, int(limite * 0.85))
            if v[ey, ex] > 0.5:
                continue
            lista.append((ex, ey, rng.random() * 6.28))
            img[ey, ex] = cor(COMUM["brilho"])
    _cache[("estrelas", tema)] = lista
    if ax:
        _astro(img, tema, bay)
    if tema == "noite":                      # via láctea bem de leve
        faixa = np.abs((y - 40) - (x - 120) * 0.25 - 20 * np.sin(x / 90)) < 26
        tex = fbm2(H, W, 10, 31, 3)
        img[faixa & (tex > 0.62) & (bay > 0.55) & (v < 0.6)] = pal[3]
    return img


def _astro(img: np.ndarray, tema: str, bay):
    T = TEMAS[tema]
    sx, sy, r = T["astro_pos"]
    ram = _rp(tema, "astro_rampa")
    ri = r + 2
    y, x = np.mgrid[-ri:ri + 1, -ri:ri + 1].astype(np.float32)
    d = np.sqrt(x * x + y * y)
    m = d <= r
    z = np.sqrt(np.clip(1 - (d / r) ** 2, 0, 1))
    lum = np.clip(((x / r) * LUZ[0] + (y / r) * LUZ[1] + z * LUZ[2] + 0.55) / 1.4, 0, 1)
    sub = img[sy - ri:sy + ri + 1, sx - ri:sx + ri + 1]
    b = bay[:sub.shape[0], :sub.shape[1]]
    if T["astro"] == "sol":
        q = rampa(0.45 + lum * 0.7, ram, b, 0.5)
        sub[m] = q[m]
        anel = (d > r - 1.5) & m
        sub[anel] = ram[1]
    elif T["astro"] == "lua":
        q = rampa(lum, ram, b, 0.55)
        rng = random.Random(5)
        crat = np.zeros_like(m)
        for _ in range(9):
            a, rr = rng.uniform(0, 6.28), rng.uniform(0, r * 0.75)
            cx, cy, cr = math.cos(a) * rr, math.sin(a) * rr, rng.uniform(2, 5.5)
            dd = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)
            crat |= dd < cr
            borda = (dd >= cr) & (dd < cr + 1) & ((x - cx) + (y - cy) > 0)
            q[borda & m] = ram[2]
        q[crat & m] = ram[0]
        sub[m] = q[m]
    else:                                    # o "olho" do Ultron: anel, íris e fenda
        q = rampa(lum * 0.9 + 0.1, ram, b, 0.5)
        sub[m] = q[m]
        iris = d < r * 0.55
        sub[iris] = ram[0]
        fenda = (np.abs(x) < 2.2) & (np.abs(y) < r * 0.82)
        sub[fenda & m] = cor("#050203")
        sub[(np.abs(x) < 1) & (np.abs(y) < r * 0.5)] = cor("#ff6a76")
        anel = (d > r - 1.2) & m
        sub[anel] = ram[2]


# ------------------------------------------------------------------ nuvens
def nuvens(tema: str) -> Tuple[Optional[QImage], int]:
    """Faixa de nuvens (cíclica em x) e o y onde começa."""
    return _memo(("nuvens", tema), lambda: _nuvens(tema))


def _nuvens(tema: str):
    T = TEMAS[tema]
    if not T.get("nuvem"):
        return None, 0
    y0, hh = 18, 200
    pal = _rp(tema, "nuvem")
    img = np.zeros((hh, W), np.uint32)
    rng = random.Random(77 + len(tema))
    specs = []
    xs = [30, 170, 300, 430, 560]
    for i, bx in enumerate(xs):
        by = rng.choice([44, 70, 96, 120, 150]) - (i % 2) * 14
        tam = rng.uniform(0.7, 1.25)
        specs.append((bx + rng.randrange(-20, 20), by, tam))
    specs += [(rng.randrange(W), rng.randrange(150, 186), 0.45) for _ in range(4)]
    specs.sort(key=lambda s: s[2])
    for bx, by, tam in specs:
        larg = 70 * tam
        puffs = []
        n = 5 + int(4 * tam)
        for k in range(n):
            f = k / (n - 1)
            px = bx - larg / 2 + larg * f
            rr = (9 + 13 * math.sin(math.pi * f) ** 0.8) * tam * rng.uniform(0.8, 1.15)
            puffs.append((px, by - rr * 0.35, rr))
        for k in range(2 + int(2 * tam)):          # cocurutos
            px = bx + rng.uniform(-0.3, 0.25) * larg
            rr = rng.uniform(12, 18) * tam
            puffs.append((px, by - rr * 0.9, rr))
        mapa = np.zeros((hh, W), bool)
        # embaixo um pouco mais lilás (extra negativo perto da base)
        for px, py, rr in sorted(puffs, key=lambda p: -p[1]):
            for dx in (-W, 0, W):
                tufo(img, px + dx, py, rr, pal, extra=0.12, duro=0.5, achatar=0.86, mapa=mapa)
        # base achatada: corta abaixo de by e pinta a barriga lilás
        corte = int(by + 3)
        if 0 <= corte < hh:
            img[corte:, :][mapa[corte:, :]] = 0
            barriga = mapa[corte - 4:corte, :] if corte >= 4 else None
            if barriga is not None:
                b = bayer(4, W, 0, corte - 4)
                faixa = img[corte - 4:corte, :]
                faixa[barriga & (b < 0.6)] = pal[1]
                faixa[barriga & (b < 0.25)] = pal[0]
    return qimg(img), y0


# ------------------------------------------------------------------ montanhas (2 camadas)
def camada(tema: str, qual: str) -> Tuple[QImage, int]:
    """Camada de parallax: 'longe', 'meio' ou 'morro'. Devolve (imagem, y onde começa)."""
    return _memo(("camada", tema, qual), lambda: _camada(tema, qual))


def _picos(rng, n, hmin, hmax, larg):
    return [(rng.uniform(0, W), rng.uniform(hmin, hmax), rng.uniform(0.75, 1.35) * larg,
             rng.uniform(0.7, 1.35)) for _ in range(n)]


def _montanha(tema: str, y0: int, hh: int, picos, pal, neve_pal, semente: int, haze=None,
              linha_arvores=None, aro=None):
    """Montanhas por picos (face esquerda iluminada, direita na sombra), crista serrilhada,
    ravinas, neve no cume e a base sumindo no horizonte (perspectiva atmosférica)."""
    img = np.zeros((hh, W), np.uint32)
    xs = np.arange(W, dtype=np.float32)
    topo = np.full(W, 1e9, np.float32)
    dono = np.zeros(W, np.int32)
    serra = (fbm1(W, 10, semente, 3) - 0.5) * 16 + (fbm1(W, 40, semente + 1, 2) - 0.5) * 18
    for k, (cx, ph, larg, assim) in enumerate(picos):
        dx = (xs - cx + W / 2) % W - W / 2
        incl = np.where(dx < 0, ph / larg * assim, ph / larg / assim)
        t = hh - ph + np.abs(dx) * incl + serra * np.clip(np.abs(dx) / 30, 0.15, 1)
        melhor = t < topo
        topo = np.where(melhor, t, topo)
        dono = np.where(melhor, k, dono)
    topo = np.maximum(topo, 1)
    yy = np.arange(hh, dtype=np.float32)[:, None]
    dentro = yy >= topo[None, :]
    bay = bayer(hh, W, 0, y0)
    cx_d = np.array([p[0] for p in picos], np.float32)[dono]
    dx = (xs - cx_d + W / 2) % W - W / 2
    jit = (fbm2(hh, W, 6, semente + 5, 3) - 0.5) * 22
    desce = yy - topo[None, :]
    # face: <0 iluminada (a divisa entorta com o ruído e abre para baixo)
    face = dx[None, :] + jit - desce * 0.35
    v = np.where(face < 0, 0.95, 0.4)
    # ravinas: sulcos descendo em diagonal, mais escuros do lado da luz
    rav = np.sin((dx[None, :] * 1.1 - desce * 0.6) / 5.0 + jit * 0.25) > 0.72
    v = np.where(rav & (face < 0) & (desce > 6), 0.62, v)
    rav2 = np.sin((dx[None, :] * 1.1 + desce * 0.6) / 6.0 + jit * 0.25) > 0.8
    v = np.where(rav2 & (face >= 0) & (desce > 6), 0.12, v)
    v = v - np.clip(desce / hh, 0, 1) * 0.3
    q = rampa(v, pal, bay, 0.3)
    img[dentro] = q[dentro]
    if neve_pal is not None:
        ph_d = np.array([p[1] for p in picos], np.float32)[dono]
        capa = desce < (ph_d[None, :] * 0.17 + jit * 0.7 - 2)
        capa &= (hh - topo[None, :]) > hh * 0.5
        nv = cores(neve_pal)
        img[dentro & capa & (face < 0)] = nv[1]
        img[dentro & capa & (face >= 0)] = nv[0]
    if aro is not None:                      # luz na crista do lado iluminado
        crista = dentro & (desce < 1.5) & (face < 4)
        img[crista] = aro
    if linha_arvores is not None:            # fileira de pinheirinhos na base
        cor_a, alt = linha_arvores
        base = hh - alt
        rng = random.Random(semente)
        x = 0
        while x < W:
            hp = rng.randrange(6, 15)
            for k in range(hp):
                meia = (k * 3) // 6
                yb = base - hp + k
                for xx in range(x - meia, x + meia + 1):
                    if 0 <= yb < hh:
                        img[yb, xx % W] = cor_a
            x += rng.randrange(3, 7)
        img[base:, :] = cor_a
    if haze is not None:                      # pé da montanha some na névoa
        hz = cores(haze)
        frac = np.clip((yy - hh * 0.72) / (hh * 0.28), 0, 1) * np.ones((1, W))
        img[dentro & (frac > bay * 1.2 + 0.05)] = hz[0]
        img[dentro & (frac > bay * 1.2 + 0.5)] = hz[-1]
    return img


def _camada(tema: str, qual: str):
    T = TEMAS[tema]
    rng = random.Random(f"{tema}-{qual}")
    if tema == "caverna":
        return _camada_caverna(qual, rng)
    if tema in _BIOMAS_NOVOS:
        from hud.miniapps.mapinha import biomas
        return biomas.camada(tema, qual, rng)
    if qual == "longe":
        y0, hh = 140, 170
        picos = _picos(rng, 9, 80, 150, 110)
        aro = cor(T["longe_neve"][1]) if tema in ("campo", "neve") else (
            cor("#7a1020") if tema == "ultron" else cor(T["longe"][2]))
        img = _montanha(tema, y0, hh, picos, _rp(tema, "longe"), T.get("longe_neve") if tema != "ultron" else None, 3,
                        haze=[T["ceu"][-2], T["ceu"][-1]] if tema != "ultron" else [T["ceu"][-3], T["ceu"][-2]],
                        aro=aro)
        return qimg(img), y0
    if qual == "meio":
        y0, hh = 220, 120
        picos = _picos(rng, 11, 34, 82, 80)
        neve = T["longe_neve"] if tema == "neve" else None
        arv = None if tema == "ultron" else (cor(T["morro"][0]) if tema != "neve" else cor(T["folha"][1]), 8)
        img = _montanha(tema, y0, hh, picos, _rp(tema, "meio"), neve, 9, linha_arvores=arv,
                        aro=cor("#4f0e18") if tema == "ultron" else None)
        if tema == "ultron":
            _cidade(img, rng)
        return qimg(img), y0
    return _morros(tema, rng)


def _cidade(img, rng):
    """Torres escuras com janelinhas vermelhas (o Ultron)."""
    hh = img.shape[0]
    neon = _rp("ultron", "neon")
    x = 0
    while x < W:
        lw, ht = rng.randrange(14, 30), rng.randrange(40, 110)
        img[hh - ht:, x:x + lw] = cor("#060304")
        img[hh - ht, x:x + lw] = cor("#2c0c14")
        for wy in range(hh - ht + 6, hh - 6, 7):
            for wx in range(x + 3, x + lw - 3, 5):
                if rng.random() < 0.28:
                    img[wy:wy + 2, wx:wx + 2] = neon[1] if rng.random() < 0.7 else neon[2]
        if rng.random() < 0.4:                       # antena com luz
            ax = x + lw // 2
            img[hh - ht - 10:hh - ht, ax] = cor("#2c0c14")
            img[hh - ht - 11, ax] = neon[2]
        x += lw + rng.randrange(6, 30)


def _morros(tema: str, rng):
    """Morros arredondados com textura de copa (tufos sombreados) e árvores na crista."""
    y0, hh = 226, 134
    img = np.zeros((hh, W), np.uint32)
    xs = np.arange(W, dtype=np.float32)
    topo = np.full(W, 1e9, np.float32)
    for _ in range(7):
        cx, R = rng.uniform(0, W), rng.uniform(90, 170)
        alt = rng.uniform(56, 104)
        dx = (xs - cx + W / 2) % W - W / 2
        t = np.where(np.abs(dx) < R, hh - alt + (R - np.sqrt(np.clip(R * R - dx * dx, 0, None))) * alt / R * 1.4, 1e9)
        topo = np.minimum(topo, t)
    topo = np.minimum(topo, hh - 30)
    yy = np.arange(hh, dtype=np.float32)[:, None]
    dentro = yy >= topo[None, :]
    pal = _rp(tema, "morro")
    bay = bayer(hh, W, 0, y0)
    prof = np.clip((yy - topo[None, :]) / 90, 0, 1)
    base = rampa(0.55 - prof * 0.55, pal, bay, 0.5)
    img[dentro] = base[dentro]
    if tema == "neve":
        # neve lisa com sombra azul e pinheiros nevados espalhados
        lombada = fbm2(hh, W, 22, 5, 2) > 0.62
        img[dentro & lombada & (prof > 0.15) & (bay < 0.5)] = pal[2]
        pin = [pinheiro(rng.randrange(18, 34), "neve", rng.randrange(999), longe=True)
               for _ in range(5)]
        for _ in range(22):
            x = rng.randrange(W)
            yb = int(topo[x]) + rng.randrange(6, 40)
            s = pin[rng.randrange(len(pin))]
            colar_ciclico(img, s, x - s.shape[1] // 2, yb - s.shape[0])
        return qimg(img), y0
    if tema == "ultron":
        # ruínas e espigões, sem verde nenhum
        neon = _rp("ultron", "neon")
        for _ in range(16):
            x = rng.randrange(W)
            hgt = rng.randrange(20, 60)
            yb = int(topo[x]) + 10
            for k in range(hgt):
                meia = max(0, (k * 4) // hgt)
                for xx in range(x - meia, x + meia + 1):
                    if 0 <= yb - hgt + k < hh:
                        img[yb - hgt + k, xx % W] = pal[1] if xx > x else pal[3]
            img[max(0, yb - hgt), x % W] = neon[2]
        borda = dentro & ~np.roll(dentro, 1, axis=0)
        img[borda] = pal[4]
        return qimg(img), y0
    # copa: tufos sombreados em grade com jitter, de trás (alto) para frente (baixo)
    pts = []
    for gy in range(0, hh, 9):
        for gx in range(0, W, 10):
            x = gx + rng.uniform(-4, 4)
            t = topo[int(x) % W]
            y = t + gy * 0.85 + rng.uniform(-3, 3)
            if y < hh + 8:
                pts.append((y, x, rng.uniform(6, 9.5)))
    for x in range(0, W, 7):                      # crista: copas maiores saindo da linha
        pts.append((topo[x] + 4 + rng.uniform(-2, 2), x + rng.uniform(-2, 2), rng.uniform(7, 11)))
    pts.sort()
    for y, x, r in pts:
        extra = -np.clip((y - topo[int(x) % W]) / 120, 0, 1) * 0.55 - 0.05
        for dx in (-W, 0, W):
            tufo(img, x + dx, y, r, pal, extra=extra, duro=0.4)
    # pinheiros escuros espalhados na crista
    for _ in range(10):
        x = rng.randrange(W)
        s = pinheiro(rng.randrange(22, 34), tema, rng.randrange(999), longe=True)
        colar_ciclico(img, s, x - s.shape[1] // 2, int(topo[x]) + 6 - s.shape[0])
    return qimg(img), y0


def _camada_caverna(qual: str, rng):
    if qual == "longe":                        # estalactites e estalagmites ao longe
        y0, hh = 0, H
        img = np.zeros((hh, W), np.uint32)
        pal = _rp("caverna", "longe")
        bay = bayer(hh, W)
        x = 0
        while x < W:
            larg = rng.randrange(10, 26)
            comp = rng.randrange(30, 110)
            _espeto(img, x, 0, larg, comp, pal, bay, para_baixo=True)
            x += larg + rng.randrange(4, 26)
        x = 0
        while x < W:
            larg = rng.randrange(14, 34)
            comp = rng.randrange(40, 140)
            _espeto(img, x, hh, larg, comp, pal, bay, para_baixo=False)
            x += larg + rng.randrange(0, 20)
        return qimg(img), y0
    if qual == "meio":                         # colunas de pedra com cristais que brilham
        y0, hh = 0, H
        img = np.zeros((hh, W), np.uint32)
        pal = _rp("caverna", "meio")
        bay = bayer(hh, W)
        for k in range(6):
            cx = int(k * W / 6 + rng.randrange(-30, 30))
            larg = rng.randrange(16, 30)
            tex = fbm1(hh, 30, rng.randrange(999), 3)
            for yy in range(hh):
                meia = larg / 2 * (0.65 + 0.5 * tex[yy] + 0.6 * (abs(yy - hh / 2) / hh) ** 1.5 * 2)
                xs = np.arange(int(cx - meia), int(cx + meia) + 1)
                u = (xs - (cx - meia)) / max(1, 2 * meia)
                v = 0.85 - u * 0.75
                q = rampa(v, pal, bay[yy, xs % W], 0.4)
                img[yy, xs % W] = q
                img[yy, int(cx - meia) % W] = pal[0]
                img[yy, int(cx + meia) % W] = pal[0]
        y_chao = 250
        for x in range(W):
            hmont = int(30 + 22 * math.sin(x / 41) + 12 * math.sin(x / 13 + 1))
            img[y_chao - hmont + 60:, x] = pal[1]
            img[y_chao - hmont + 60, x] = pal[3]
        for _ in range(10):
            s = cristais(rng.randrange(999), rng.choice(["cristal", "cristal2"]), rng.randrange(14, 26))
            x = rng.randrange(W)
            hmont = int(30 + 22 * math.sin(x / 41) + 12 * math.sin(x / 13 + 1))
            colar_ciclico(img, s, x - s.shape[1] // 2, y_chao - hmont + 62 - s.shape[0])
        return qimg(img), y0
    # morro: pedras grandes com musgo e cristais, perto
    y0, hh = 200, 160
    img = np.zeros((hh, W), np.uint32)
    pal = _rp("caverna", "morro")
    xs = np.arange(W)
    topo = 70 + (fbm1(W, 60, 4, 3) - 0.5) * 90
    topo = topo.astype(np.float32)
    pts = []
    for gy in range(0, hh, 10):
        for gx in range(0, W, 12):
            x = gx + rng.uniform(-5, 5)
            pts.append((topo[int(x) % W] + gy * 0.9, x, rng.uniform(7, 12)))
    pts.sort()
    for y, x, r in pts:
        extra = -np.clip((y - topo[int(x) % W]) / 100, 0, 1) * 0.5
        for dx in (-W, 0, W):
            tufo(img, x + dx, y, r, pal, extra=extra, duro=0.3, achatar=0.8)
    musgo = _rp("caverna", "folha")
    topo_px = (img != 0) & ~np.roll(img != 0, 1, axis=0)
    img[topo_px] = musgo[3]
    for _ in range(12):
        s = cristais(rng.randrange(999), rng.choice(["cristal", "cristal2"]), rng.randrange(10, 18))
        x = rng.randrange(W)
        colar_ciclico(img, s, x, int(topo[x]) + rng.randrange(0, 40))
    return qimg(img), y0


def _espeto(img, x, ybase, larg, comp, pal, bay, para_baixo=True):
    hh = img.shape[0]
    for k in range(comp):
        f = k / comp
        meia = larg / 2 * (1 - f) ** 1.2
        yy = k if para_baixo else ybase - 1 - k
        if not 0 <= yy < hh:
            continue
        x0, x1 = int(x + larg / 2 - meia), int(x + larg / 2 + meia)
        if x1 < x0:
            continue
        xs = np.arange(x0, x1 + 1)
        u = (xs - x0) / max(1, x1 - x0)
        q = rampa(0.9 - u * 0.8, pal, bay[yy, xs % W], 0.4)
        img[yy, xs % W] = q


# ------------------------------------------------------------------ sprites de cenário
def _canvas(h, w):
    return np.zeros((h, w), np.uint32)


def arvore(tema: str, semente: int, tam: float = 1.0) -> np.ndarray:
    """Árvore grande: tronco com casca e raízes, copa de muitos tufos com 4 tons e realce."""
    return _memo(("arvore", tema, semente, tam), lambda: _arvore(tema, semente, tam))


def _arvore(tema, semente, tam):
    rng = random.Random(semente)
    w, h = int(104 * tam), int(140 * tam)
    img = _canvas(h, w)
    casca = _rp(tema, "casca")
    folha = _rp(tema, "folha")
    cx = w // 2
    copa_y = int(h * 0.36)
    base_y = h - 2
    # tronco
    bay = bayer(h, w)
    tex = ruido1(w, 2.2, semente, periodico=False)
    for y in range(copa_y, base_y + 1):
        f = (y - copa_y) / (base_y - copa_y)
        meia = (4.5 + 2.5 * f) * tam + (max(0, f - 0.8) / 0.2) ** 2 * 6 * tam
        curva = math.sin(f * 2.4 + semente) * 2 * tam
        x0, x1 = int(cx + curva - meia), int(cx + curva + meia)
        xs = np.arange(x0, x1 + 1)
        u = (xs - x0) / max(1, x1 - x0)
        v = 0.95 - u * 0.85 + (tex[xs] - 0.5) * 0.35
        if (y * 7 + semente) % 11 == 0:
            v = v - 0.25
        img[y, xs] = rampa(v, casca[1:], bay[y, xs], 0.3)
    # galhos
    for lado in (-1, 1):
        for k in range(int(22 * tam)):
            gx = int(cx + lado * k * 0.9)
            gy = int(copa_y + 14 * tam - k * 0.8)
            img[gy:gy + max(2, int(3 * tam)), gx] = casca[2] if lado > 0 else casca[3]
    # copa: lobos grandes (de cima para baixo, o de baixo cobre o de cima), cada um com a luz
    # do lobo + a luz da copa inteira, textura de folhinhas e tufinhos de realce em cima
    rx, ry = 42 * tam, 36 * tam
    ccy = copa_y - 4 * tam
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    glob_full = -((xx - cx) / rx * 0.45 + (yy - ccy) / ry * 0.7) * 0.5
    folhas = (ruido2(h, w, 3.0, semente + 3, False) - 0.5) * 0.5
    lobos = [(cx, ccy - ry * 0.15, 24 * tam)]
    n = 7
    for k in range(n):
        a = 2 * math.pi * k / n + rng.uniform(-0.25, 0.25) - math.pi / 2
        lobos.append((cx + math.cos(a) * rx * 0.62, ccy + math.sin(a) * ry * 0.58,
                      rng.uniform(15, 19) * tam))
    for k in range(5):                                # lobos de baixo, na frente
        lobos.append((cx + (k - 2) * rx * 0.36 + rng.uniform(-3, 3), ccy + ry * 0.55,
                      rng.uniform(12, 15) * tam))
    lobos.sort(key=lambda t: t[1])
    for x, y, r in lobos:
        m, _ = esfera(r, 0.86)
        hh_, ww_ = m.shape
        x0, y0 = int(round(x)) - ww_ // 2, int(round(y)) - hh_ // 2
        ex = np.zeros(m.shape, np.float32)
        a0, b0 = max(0, x0), max(0, y0)
        a1, b1 = min(w, x0 + ww_), min(h, y0 + hh_)
        ex[b0 - y0:b1 - y0, a0 - x0:a1 - x0] = (glob_full[b0:b1, a0:a1] + folhas[b0:b1, a0:a1])
        tufo(img, x, y, r, folha[1:], extra=ex * 1.0 - 0.12, duro=0.6, achatar=0.86, aro=folha[1])
    # tufinhos de realce na parte de cima-esquerda de cada lobo
    for x, y, r in lobos:
        for _ in range(3):
            a = rng.uniform(math.pi * 1.05, math.pi * 1.6)
            px, py = x + math.cos(a) * r * 0.55, y + math.sin(a) * r * 0.5
            if 0 <= int(py) < h and 0 <= int(px) < w and img[int(py), int(px)] != 0:
                tufo(img, px, py, rng.uniform(3, 4.5) * tam, folha[2:], extra=0.15, duro=0.4)
    img = contornar(img, folha[0])
    return img


def pinheiro(alt: int, tema: str, semente: int, longe: bool = False) -> np.ndarray:
    alt = max(8, int(alt) // 4 * 4)               # menos variantes = mais cache
    semente = semente % 4
    return _memo(("pinheiro", alt, tema, semente, longe), lambda: _pinheiro(alt, tema, semente, longe))


def _pinheiro(alt, tema, semente, longe):
    w = int(alt * 0.62) | 1
    h = alt + 2
    img = _canvas(h, w)
    folha = _rp(tema, "folha")
    if longe:
        folha = folha[:4] if tema != "neve" else folha[1:5]
    cx = w // 2
    tronco = max(1, alt // 14)
    img[h - alt // 6 - 1:h - 1, cx - tronco:cx + tronco + 1] = cor(TEMAS[tema]["casca"][2])
    camadas = max(3, alt // 12)
    neve = tema == "neve"
    nv = _rp("neve", "neve") if neve else None
    topo = 0
    for i in range(camadas):
        y0 = int(topo + i * (alt * 0.78) / camadas)
        y1 = int(y0 + alt * 0.42)
        y1 = min(y1, h - alt // 6 - 1)
        for y in range(y0, y1):
            f = (y - y0) / max(1, y1 - y0)
            meia = (f * (w / 2 - 1) * (0.55 + 0.45 * (i + 1) / camadas))
            dente = 1 if (y + i) % 3 == 0 else 0
            x0, x1 = int(cx - meia - dente), int(cx + meia + dente)
            for x in range(max(0, x0), min(w, x1 + 1)):
                u = (x - x0) / max(1, x1 - x0)
                v = 0.85 - u * 0.75 - f * 0.15
                k = min(len(folha) - 1, max(0, int(v * len(folha))))
                img[y, x] = folha[k]
            if neve:                              # neve em cima de cada andar e nas pontas
                for x in range(max(0, x0), min(w, x1 + 1)):
                    ponta = f > 0.55 and (x - x0) <= 1 + (y % 2)
                    if f < 0.2 or (f < 0.45 and x < cx - meia * 0.45) or ponta:
                        img[y, x] = nv[3] if x < cx + 1 else nv[2]
    if not longe:
        img = contornar(img, folha[0])
    return img


def arbusto(tema: str, semente: int) -> np.ndarray:
    def f():
        rng = random.Random(semente)
        w, h = 30, 20
        img = _canvas(h, w)
        folha = _rp(tema, "folha")
        for k in range(5):
            x = 8 + k * 3.5 + rng.uniform(-1, 1)
            y = 13 - math.sin(k / 4 * math.pi) * 4 + rng.uniform(-1, 1)
            tufo(img, x, y, rng.uniform(5, 7), folha[1:], extra=-0.05, duro=0.35)
        fl = _rp(tema, "flores")
        if tema in ("campo", "noite"):
            for _ in range(3):
                x, y = rng.randrange(6, 24), rng.randrange(6, 14)
                if img[y, x]:
                    img[y, x] = fl[rng.randrange(len(fl))]
        return contornar(img, folha[0])
    return _memo(("arbusto", tema, semente), f)


def flor(tema: str, k: int) -> np.ndarray:
    def f():
        fl = _rp(tema, "flores")
        folha = _rp(tema, "folha")
        img = _canvas(12, 7)
        alt = 5 + k % 4
        img[12 - alt:12, 3] = folha[2]
        img[12 - alt + 2, 2] = folha[3]
        img[12 - alt + 3, 4] = folha[3]
        cy = 12 - alt - 1
        c = fl[k % len(fl)]
        for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)):
            img[cy + dy, 3 + dx] = c
        img[cy, 3] = cor("#ffd84a") if k % len(fl) != 1 else cor(COMUM["brilho"])
        return img
    return _memo(("flor", tema, k), f)


def cogumelo(tema: str, grande: bool) -> np.ndarray:
    def f():
        cg = _rp(tema, "cogumelo")
        w, h = (14, 14) if grande else (10, 10)
        img = _canvas(h, w)
        r = w / 2 - 1
        cx = w / 2 - 0.5
        chapeu_h = int(h * 0.55)
        for y in range(chapeu_h):
            for x in range(w):
                dx, dy = (x - cx) / r, (y - chapeu_h) / chapeu_h
                if dx * dx + dy * dy <= 1.0:
                    v = 0.85 - (x / w) * 0.6 - (y / chapeu_h) * 0.2
                    img[y, x] = cg[int(np.clip(v * 3, 0, 2))]
        pontos = [(int(cx - r * 0.4), 2), (int(cx + r * 0.3), 3), (int(cx), 1)]
        for px, py in pontos:
            if 0 <= px < w and img[py, px]:
                img[py, px] = cor(COMUM["branco"])
        caule = cor(TEMAS[tema]["caule"])
        sx0, sx1 = int(cx - 1.5), int(cx + 1.5)
        img[chapeu_h:h - 1, sx0:sx1 + 1] = caule
        img[chapeu_h:h - 1, sx1] = cor(COMUM["g_luz"])
        return contornar(img, cor(COMUM["tinta"]))
    return _memo(("cogumelo", tema, grande), f)


def pedrinha(tema: str, semente: int, tam: int = 6) -> np.ndarray:
    def f():
        rng = random.Random(semente)
        pd = _rp(tema, "pedra")
        w, h = tam + 2, int(tam * 0.75) + 2
        img = _canvas(h, w)
        for y in range(1, h - 1):
            for x in range(1, w - 1):
                dx, dy = (x - w / 2 + 0.5) / (w / 2 - 1), (y - h / 2 + 0.5) / (h / 2 - 1)
                if dx * dx + dy * dy <= 1.05 + rng.uniform(-0.15, 0.1):
                    v = 0.9 - (dx + 1) * 0.25 - (dy + 1) * 0.3
                    img[y, x] = pd[1 + int(np.clip(v * 3.2, 0, 3))]
        return contornar(img, pd[0], fora=False)
    return _memo(("pedrinha", tema, semente, tam), f)


def cristais(semente: int, qual: str = "cristal", alt: int = 18) -> np.ndarray:
    """Tufo de cristais (prismas com face clara à esquerda e escura à direita)."""
    def f():
        rng = random.Random(semente)
        pal = _rp("caverna", qual) if qual in TEMAS["caverna"] else \
            cores([TEMAS["ultron"]["pedra"][0]] + TEMAS["ultron"]["neon"])    # cristal de energia
        w, h = alt + 6, alt + 2
        img = _canvas(h, w)
        n = rng.randrange(3, 6)
        for i in range(n):
            a = alt * rng.uniform(0.45, 1.0) if i else alt
            larg = rng.uniform(3.5, 5.5)
            inc = rng.uniform(-0.45, 0.45) if i else rng.uniform(-0.15, 0.15)
            bx = w / 2 + rng.uniform(-alt * 0.3, alt * 0.3) if i else w / 2
            for k in range(int(a)):
                yy = h - 1 - k
                f_ = k / a
                meia = larg * (1 if f_ < 0.75 else (1 - f_) / 0.25)
                c = bx + inc * k
                x0, x1 = int(c - meia), int(c + meia)
                for x in range(max(0, x0), min(w, x1 + 1)):
                    if x < c - 0.5:
                        img[yy, x] = pal[3]
                    elif x < c + 0.5:
                        img[yy, x] = pal[2]
                    else:
                        img[yy, x] = pal[1]
                if 0 <= int(c - meia * 0.5) < w and f_ < 0.7:
                    img[yy, int(c - meia * 0.5)] = pal[4]
        return contornar(img, pal[0])
    return _memo(("cristais", semente, qual, alt), f)


def tocha() -> np.ndarray:
    def f():
        casca = _rp("caverna", "casca")
        img = _canvas(30, 9)
        img[10:30, 3:6] = casca[2]
        img[10:30, 3] = casca[3]
        img[10:30, 5] = casca[1]
        img[8:12, 1:8] = cor("#4a4266")
        img[8, 1:8] = cor("#8e88b2")
        return contornar(img, casca[0])
    return _memo(("tocha",), f)


def chama(quadro: int) -> QImage:
    """Fogo da tocha (4 quadros)."""
    def f():
        ch = _rp("caverna", "chama")
        rng = random.Random(quadro * 31 + 7)
        w, h = 13, 18
        img = _canvas(h, w)
        for y in range(h):
            fy = y / (h - 1)
            meia = 5.5 * math.sin(math.pi * min(1.0, fy * 1.15) ** 0.9) * (0.5 + 0.5 * fy)
            meia += rng.uniform(-0.8, 0.8)
            off = math.sin(fy * 5 + quadro * 1.6) * (1 - fy) * 1.6
            for x in range(w):
                d = abs(x - (w / 2 - 0.5 + off))
                if d <= meia:
                    v = (1 - d / max(0.5, meia)) * 0.7 + fy * 0.45
                    img[y, x] = ch[int(np.clip(v * 4.2, 0, 4))]
        return qimg(img)
    return _memo(("chama", quadro), f)


def halo(raio: int, tema: str = "caverna") -> QImage:
    """Brilho da tocha em dither (alfa binário, fica pixel art)."""
    def f():
        luz = _rp(tema, "luz")
        n = raio * 2 + 1
        y, x = np.mgrid[-raio:raio + 1, -raio:raio + 1]
        d = np.sqrt(x * x + y * y) / raio
        b = bayer(n, n)
        img = np.zeros((n, n), np.uint32)
        img[(d < 1) & (b > d * 1.25 + 0.05)] = luz[0]
        img[(d < 0.55) & (b > d * 1.6 + 0.2)] = luz[1]
        return qimg(img)
    return _memo(("halo", raio, tema), f)


def boneco_de_neve() -> np.ndarray:
    def f():
        nv = _rp("neve", "neve")
        img = _canvas(30, 22)
        tufo(img, 11, 21, 8, nv[1:], extra=0.05)
        tufo(img, 11, 10, 6, nv[1:], extra=0.1)
        img[8, 9] = img[8, 13] = cor(COMUM["tinta"])
        img[10, 11:15] = cor("#ff8a3c")
        img[10, 14] = cor("#d0602a")
        img[15:17, 6:17] = cor("#d23c5a")
        img[17:21, 14:16] = cor("#d23c5a")
        img[19, 11] = img[23, 11] = cor(COMUM["tinta"])
        img[3:5, 7:16] = cor(COMUM["tinta"])          # chapéu
        img[0:3, 9:14] = cor(COMUM["tinta"])
        return contornar(img, nv[0])
    return _memo(("boneco_de_neve",), f)


def toco(tema: str) -> np.ndarray:
    """O toquinho onde a gotinha senta (cena.py)."""
    def f():
        casca = _rp(tema, "casca")
        w, h = 26, 12
        img = _canvas(h, w)
        for y in range(2, h):
            for x in range(1, w - 1):
                u = x / w
                img[y, x] = casca[3] if u < 0.3 else (casca[2] if u < 0.75 else casca[1])
        img[0:3, 1:w - 1] = casca[4]
        for x in range(4, w - 4):
            if (x % 5) == 0:
                img[1, x] = casca[2]
        img[1, w // 2 - 3:w // 2 + 3] = casca[3]
        img[h - 2:h, 0] = casca[2]
        img[h - 2:h, w - 1] = casca[1]
        return contornar(img, casca[0], fora=False)
    return _memo(("toco", tema), f)


# ------------------------------------------------------------------ terreno
def _sombras(sol: np.ndarray, n: int = 6):
    """Distância (até n) do ar à esquerda e à direita."""
    hh, ww = sol.shape
    dl = np.full((hh, ww), n + 1, np.int16)
    dr = np.full((hh, ww), n + 1, np.int16)
    ar = ~sol
    for k in range(n, 0, -1):
        sl = np.zeros_like(ar)
        sl[:, k:] = ar[:, :-k]
        sl[:, :k] = False
        dl[sl] = k
        sr = np.zeros_like(ar)
        sr[:, :-k] = ar[:, k:]
        dr[sr] = k
    return dl, dr


def terreno(sol: np.ndarray, flu: np.ndarray, tema: str, semente: int,
            topo_seguro: Optional[np.ndarray] = None) -> np.ndarray:
    """Pinta o terreno (máscara sol, em px de tela). flu marca as ilhas flutuantes (pedra).
    Devolve uint32 com grama/neve/musgo/metal em cima, terra em camadas, pedrinhas,
    sombreado (luz da esquerda), contorno, lâminas de grama e cipós/raízes/gelo pendurados."""
    T = TEMAS[tema]
    hh, ww = sol.shape
    rng = random.Random(semente)
    out = np.zeros((hh, ww), np.uint32)
    bay = bayer(hh, ww)
    # profundidade a partir do topo e do fundo
    prof = np.zeros((hh, ww), np.int16)
    acc = np.zeros(ww, np.int16)
    for y in range(hh):
        acc = (acc + 1) * sol[y]
        prof[y] = acc
    pfb = np.zeros((hh, ww), np.int16)
    acc = np.zeros(ww, np.int16)
    for y in range(hh - 1, -1, -1):
        acc = (acc + 1) * sol[y]
        pfb[y] = acc
    dl, dr = _sombras(sol, 6)
    xs = np.arange(ww)
    tipo = T["topo"]
    esp = {"grama": 6, "musgo": 4, "neve": 8, "metal": 5, "areia": 7, "rocha": 4, "lodo": 5,
           "tijolo": 6}[tipo]
    var = {"grama": 3, "musgo": 4, "neve": 3, "metal": 0, "areia": 2, "rocha": 2, "lodo": 3,
           "tijolo": 0}[tipo]
    gcol = (esp + (ruido1(ww, 9, semente + 1, False) - 0.5) * 2 * var).astype(np.int16)
    pinga = np.where(np.random.default_rng(semente).random(ww) < (0.18 if tipo != "tijolo" else 0),
                     np.random.default_rng(semente + 1).integers(2, 6, ww), 0)
    gcol = gcol + pinga.astype(np.int16)
    if tipo == "musgo":
        gcol = np.where(ruido1(ww, 14, semente + 9, False) < 0.35, 1, gcol)
    topo_m = sol & (prof <= gcol[None, :])
    corpo = sol & ~topo_m
    # ---- corpo: terra em camadas (chão) e pedra em blocos (ilhas)
    tex = fbm2(hh, ww, 7, semente + 3, 3, periodico=False)
    estr = ((prof + (ruido1(ww, 30, semente + 4, False) * 8)[None, :]) // 16) % 2
    v = 0.62 + (tex - 0.5) * 0.7 - estr * 0.16
    v = v - np.clip((prof - 40) / 120, 0, 0.4)
    v = v + (dl <= 3) * 0.22 - (dr <= 4) * 0.28 - (pfb <= 4) * 0.3
    if tipo == "metal":
        terra = _rp(tema, "terra")
        q = rampa(v, terra, bay, 0.3)
        out[corpo] = q[corpo]
        neon = _rp(tema, "neon")
        junta = ((xs[None, :] % 32) == 0) | ((prof % 24) == 0)
        out[corpo & junta] = cor(T["pedra"][0])
        rebite = ((xs[None, :] % 32) == 3) & ((prof % 24) == 4)
        out[corpo & rebite] = cor(T["pedra"][4])
        circ = corpo & (prof > 10) & (((xs[None, :] + (prof // 8) * 5) % 37) == 0) & (prof % 24 > 6)
        out[circ] = neon[0]
        circ2 = corpo & ((prof % 24) == 14) & (((xs[None, :] // 37) % 3) == 1)
        out[circ2] = neon[0]
    elif tipo == "tijolo":
        # blocos de pedra do castelo: fiadas de 8 px desencontradas, cada bloco com seu tom
        terra = _rp(tema, "terra")
        fiada = (prof // 9).astype(np.int64)
        bx = (xs[None, :] + (fiada % 2) * 11) // 22
        hsh = ((bx * 7919 + fiada * 104729 + semente) % 997) / 997.0
        vb = 0.55 + (hsh - 0.5) * 0.5 + (tex - 0.5) * 0.25 - np.clip((prof - 30) / 140, 0, 0.3)
        vb = vb + (dl <= 3) * 0.2 - (dr <= 4) * 0.25 - (pfb <= 4) * 0.3
        q = rampa(vb, terra, bay, 0.3)
        junta = ((prof % 9) == 0) | (((xs[None, :] + (fiada % 2) * 11) % 22) == 0)
        q = np.where(junta, terra[0], q)
        luzb = ((prof % 9) == 1) & ~junta
        q = np.where(luzb & (hsh > 0.3), terra[min(3, len(terra) - 1)], q)
        out[corpo] = q[corpo]
    else:
        terra = _rp(tema, "terra")
        q = rampa(v, terra, bay, 0.45)
        out[corpo] = q[corpo]
        if tipo == "rocha":                                # veios de lava na rocha
            lv = _rp(tema, "lava")
            veio = corpo & (np.abs(fbm2(hh, ww, 26, semente + 31, 2, False) - 0.5) < 0.007) & (prof > 8)
            out[veio] = lv[1]
            out[veio & (bay < 0.45)] = lv[2]
            out[veio & (bay < 0.12)] = lv[3]
        elif tipo == "areia":                              # camadas de arenito
            faixa = corpo & (((prof + (ruido1(ww, 40, semente + 6, False) * 10)[None, :].astype(np.int16)) % 22) == 0)
            out[faixa & (bay < 0.7)] = cor(T["terra"][0])
    # ilhas flutuantes: pedra com rachaduras (células de Voronoi)
    pd = _rp(tema, "pedra")
    fi = np.nonzero(flu & corpo)
    if len(fi[0]):
        py, px = fi
        cel = 11.0
        gy, gx = (py / cel).astype(np.int32), (px / cel).astype(np.int32)
        best = np.full(len(py), 1e9)
        seg = np.full(len(py), 1e9)
        for oy in (-1, 0, 1):
            for ox in (-1, 0, 1):
                cy, cx = gy + oy, gx + ox
                hsh = (cy * 73856093 ^ cx * 19349663 ^ semente) & 0xffff
                jx = (hsh % 97) / 97.0
                jy = ((hsh // 97) % 89) / 89.0
                d = (px - (cx + jx) * cel) ** 2 + ((py - (cy + jy) * cel) * 1.3) ** 2
                seg = np.where(d < best, best, np.minimum(seg, d))
                best = np.minimum(best, d)
        borda = (np.sqrt(seg) - np.sqrt(best)) < 1.3
        vv = 0.75 + (tex[py, px] - 0.5) * 0.5 + (dl[py, px] <= 3) * 0.2 \
            - (dr[py, px] <= 4) * 0.3 - (pfb[py, px] <= 4) * 0.35 - (prof[py, px] > 16) * 0.2
        vv = np.where(borda, 0.05, vv)
        # luz na quina de cima de cada pedra
        q = rampa(vv, pd[1:] if tipo != "metal" else pd, bay[py, px], 0.35)
        q = np.where(borda, pd[0], q)
        out[py, px] = q
    # pedrinhas na terra
    if tipo not in ("metal", "tijolo"):
        for _ in range(int(ww * hh / 1400)):
            x, y = rng.randrange(ww), rng.randrange(hh)
            if sol[y, x] and not flu[y, x] and prof[y, x] > gcol[x] + 5 and dl[y, x] > 4 and dr[y, x] > 4:
                s = pedrinha(tema, rng.randrange(6), rng.choice((4, 5, 6, 8)))
                sh, sw = s.shape
                if y + sh < hh and x + sw < ww and sol[y + sh - 1, x + sw - 1] and pfb[y + sh - 1, x] > 3:
                    colar(out, s, x, y)
        # raízes finas logo abaixo da grama
        casca = _rp(tema, "casca")
        for _ in range(int(ww / 60) if tipo in ("grama", "musgo", "lodo") else 0):
            x = rng.randrange(ww)
            cols = np.nonzero(topo_m[:, x])[0]
            if not len(cols):
                continue
            y = int(cols[-1]) + 1
            for k in range(rng.randrange(5, 14)):
                if 0 <= y < hh and 0 <= x < ww and corpo[y, x] and not flu[y, x]:
                    out[y, x] = casca[1]
                y += 1
                x += rng.choice((-1, 0, 0, 1))
    # ---- topo
    if tipo == "grama":
        gp = _rp(tema, "folha")
        lam = ruido1(ww, 1.6, semente + 7, False)
        vt = 0.82 - (prof / np.maximum(gcol, 1)[None, :]) * 0.55 + (lam[None, :] - 0.5) * 0.35
        vt = vt + (dl <= 2) * 0.12 - (dr <= 3) * 0.25
        q = rampa(vt, gp[1:5], bay, 0.4)
        q = np.where(prof == 1, gp[4], q)
        q = np.where((prof == 1) & (bay < 0.4), gp[5], q)
        fundo = prof >= gcol[None, :]
        q = np.where(fundo, gp[1], q)
        out[topo_m] = q[topo_m]
    elif tipo == "musgo":
        gp = _rp(tema, "folha")
        vt = 0.8 - (prof / np.maximum(gcol, 1)[None, :]) * 0.5 + (bay - 0.5) * 0.2
        q = rampa(vt, gp[1:5], bay, 0.5)
        q = np.where(prof == 1, gp[4], q)
        out[topo_m] = q[topo_m]
        # veios de cristal na rocha
        cr = _rp(tema, "cristal")
        veio = corpo & (np.abs(fbm2(hh, ww, 26, semente + 21, 2, False) - 0.5) < 0.006) & (prof > 12)
        out[veio] = cr[0]
        out[veio & (bay < 0.25)] = cr[2]
    elif tipo == "neve":
        nv = _rp(tema, "neve")
        vt = 0.95 - (prof / np.maximum(gcol, 1)[None, :]) * 0.55 + (dl <= 2) * 0.1 - (dr <= 3) * 0.3
        vt = vt - (np.sin(xs / 7.0)[None, :] > 0.7) * 0.15
        q = rampa(vt, nv[1:], bay, 0.4)
        q = np.where(prof == 1, nv[4], q)
        out[topo_m] = q[topo_m]
    elif tipo == "areia":
        ar_ = _rp(tema, "areia")
        vt = 0.9 - (prof / np.maximum(gcol, 1)[None, :]) * 0.5 + (dl <= 2) * 0.1 - (dr <= 3) * 0.3
        vt = vt - (np.sin(xs[None, :] / 5.0 + prof * 0.9) > 0.85) * 0.25    # marquinhas de vento
        q = rampa(vt, ar_[1:], bay, 0.4)
        q = np.where(prof == 1, ar_[4], q)
        out[topo_m] = q[topo_m]
    elif tipo == "rocha":
        pd_ = _rp(tema, "pedra")
        lv = _rp(tema, "lava")
        vt = 0.75 - (prof / np.maximum(gcol, 1)[None, :]) * 0.4 + (dl <= 2) * 0.15 - (dr <= 3) * 0.3
        q = rampa(vt + (tex - 0.5) * 0.3, pd_[1:], bay, 0.35)
        q = np.where(prof == 1, pd_[4], q)
        brasa = (prof == gcol[None, :]) & (ruido1(ww, 6, semente + 8, False)[None, :] > 0.55)
        q = np.where(brasa, lv[1], q)
        out[topo_m] = q[topo_m]
    elif tipo == "lodo":
        gp = _rp(tema, "folha")
        vt = 0.78 - (prof / np.maximum(gcol, 1)[None, :]) * 0.5 + (bay - 0.5) * 0.15
        vt = vt + (dl <= 2) * 0.1 - (dr <= 3) * 0.25
        q = rampa(vt, gp[1:5], bay, 0.5)
        q = np.where(prof == 1, gp[4], q)
        q = np.where((prof == 1) & (bay < 0.3), gp[5], q)
        out[topo_m] = q[topo_m]
    elif tipo == "tijolo":
        pd_ = _rp(tema, "pedra")
        q = np.where(prof <= 1, pd_[4], np.where(prof <= 3, pd_[3], pd_[2]))
        q = np.where(prof == gcol[None, :], pd_[0], q)
        q = np.where((prof > 1) & (prof < gcol[None, :]) & ((xs[None, :] % 32) == 0), pd_[1], q)
        out[topo_m] = q[topo_m]
    else:                                      # metal: borda com luz vermelha
        neon = _rp(tema, "neon")
        q = np.where(prof <= 1, cor(T["pedra"][4]), cor(T["pedra"][3]))
        q = np.where(prof == 3, neon[2], q)
        q = np.where(prof == 4, neon[0], q)
        q = np.where((prof == 3) & ((xs[None, :] // 4) % 6 == 0), neon[3], q)
        out[topo_m] = q[topo_m]
    # ---- contorno nas laterais e embaixo (em cima fica a luz)
    ar = ~sol
    lado = np.zeros_like(sol)
    lado[:, 1:] |= ar[:, :-1]
    lado[:, :-1] |= ar[:, 1:]
    lado[:-1, :] |= ar[1:, :]
    lado &= sol
    cont = cor(T["terra"][0]) if tipo not in ("metal", "tijolo", "rocha") else cor(T["pedra"][0])
    out[lado & corpo] = cont
    if tipo in ("grama", "musgo", "lodo"):
        out[lado & topo_m] = cor(T["folha"][0])
    elif tipo == "neve":
        out[lado & topo_m] = cor(T["neve"][0])
    elif tipo == "areia":
        out[lado & topo_m] = cor(T["areia"][0])
    elif tipo in ("rocha", "tijolo"):
        out[lado & topo_m] = cor(T["pedra"][0])
    out[lado & flu & corpo] = cor(T["pedra"][0])
    # ---- lábio: grama/neve passando um pouquinho da beirada
    if tipo in ("grama", "neve", "musgo", "areia", "lodo"):
        lab = {"neve": "neve", "areia": "areia"}.get(tipo, "folha")
        cor_l = cor(T[lab][2])
        cor_lc = cor(T[lab][0])
        borda_g = topo_m & (prof <= np.maximum(gcol - 2, 1)[None, :])
        esq = np.zeros_like(sol)
        esq[:, :-1] = borda_g[:, 1:]
        esq &= ar
        dir_ = np.zeros_like(sol)
        dir_[:, 1:] = borda_g[:, :-1]
        dir_ &= ar
        out[esq | dir_] = cor_l
        # contorno do lábio
        lb = esq | dir_
        lb2 = np.zeros_like(sol)
        lb2[1:, :] = lb[:-1, :]
        lb2 &= ar & ~lb
        out[lb2] = cor_lc
    # ---- coisas em cima e embaixo
    topo_px = sol & (prof == 1)
    if topo_seguro is not None:
        topo_px &= topo_seguro
    ys_t, xs_t = np.nonzero(topo_px)
    if tipo == "grama":
        gp = _rp(tema, "folha")
        alt = np.random.default_rng(semente + 11).integers(0, 4, ww)
        alto = np.random.default_rng(semente + 12).random(ww) < 0.12
        alt = np.where(alto, alt + 3, alt)
        for y, x in zip(ys_t, xs_t):
            a = int(alt[x])
            for k in range(1, a + 1):
                if y - k >= 0 and not sol[y - k, x]:
                    out[y - k, x] = gp[3] if k < a else gp[5 if (x % 3) else 4]
    elif tipo == "neve":
        nv = _rp(tema, "neve")
        for y, x in zip(ys_t, xs_t):
            if (x * 7 + semente) % 23 == 0 and y >= 1:
                out[y - 1, x] = nv[4]
    elif tipo == "lodo":                       # tufinhos baixos e gotas de lodo
        gp = _rp(tema, "folha")
        for y, x in zip(ys_t, xs_t):
            if (x * 13 + semente) % 7 == 0 and y >= 2 and not sol[y - 1, x]:
                out[y - 1, x] = gp[3]
                if (x * 5) % 3 == 0:
                    out[y - 2, x] = gp[4]
    # embaixo das ilhas e nas beiradas: cipós (grama), raízes (caverna), pingentes de gelo,
    # cabos (ultron)
    baixo = sol & (pfb == 1)
    by_, bx_ = np.nonzero(baixo)
    cipo = T["cipo"]
    usados = set()
    if cipo == "nada":
        by_, bx_ = by_[:0], bx_[:0]
    for y, x in zip(by_, bx_):
        if x // 5 in usados:
            continue
        chance = (0.07 if cipo == "cabo" else 0.22) if flu[y, x] else 0.0
        if rng.random() >= chance:
            continue
        usados.add(x // 5)
        _pendura(out, sol, y + 1, x, cipo, tema, rng)
    # cipós descendo pelas paredes dos buracos
    if cipo in ("vinha", "raiz"):
        bordas = sol & (prof == 1) & ((dl <= 1) | (dr <= 1)) & ~flu
        ey, ex = np.nonzero(bordas)
        for y, x in zip(ey, ex):
            if rng.random() < 0.35:
                xx = x + (2 if dl[y, x] <= 1 else -2)
                _pendura(out, sol, y + 3, xx, cipo, tema, rng, na_parede=True)
    return out


def _pendura(out, sol, y, x, tipo, tema, rng, na_parede=False):
    hh, ww = out.shape
    if not 0 <= x < ww:
        return
    T = TEMAS[tema]
    if tipo == "vinha":
        gp = _rp(tema, "folha")
        comp = rng.randrange(8, 30 if not na_parede else 22)
        for k in range(comp):
            yy = y + k
            if yy >= hh or (sol[yy, x] and not na_parede):
                break
            out[yy, x] = gp[1]
            if k % 4 == 1:
                lado = 1 if (k // 4) % 2 else -1
                if 0 <= x + lado < ww:
                    out[yy, x + lado] = gp[3]
                    if 0 <= x + 2 * lado < ww and k % 8 == 1:
                        out[yy, x + 2 * lado] = gp[4]
        if y + comp < hh and rng.random() < 0.3:
            out[min(hh - 1, y + comp), x] = cor(T["flores"][0])
    elif tipo == "raiz":
        casca = _rp(tema, "casca")
        comp = rng.randrange(6, 18)
        for k in range(comp):
            yy = y + k
            if yy >= hh or (sol[yy, x] and not na_parede):
                break
            out[yy, x] = casca[2]
            if k == comp - 1:
                out[yy, x] = cor(T["cristal"][3])
            if k % 5 == 3:
                x += rng.choice((-1, 1))
                if not 0 <= x < ww:
                    break
    elif tipo == "gelo":
        gl = _rp(tema, "gelo")
        comp = rng.randrange(4, 12)
        for k in range(comp):
            yy = y + k
            if yy >= hh:
                break
            meia = 1 if k < comp * 0.5 else 0
            for dx in range(-meia, meia + 1):
                if 0 <= x + dx < ww and not sol[yy, x + dx]:
                    out[yy, x + dx] = gl[3] if dx < 0 else (gl[2] if dx == 0 else gl[1])
    elif tipo == "cabo":
        neon = _rp(tema, "neon")
        comp = rng.randrange(6, 16)
        for k in range(comp):
            yy = y + k
            if yy >= hh:
                break
            out[yy, x] = cor(T["pedra"][2])
        if y + comp < hh:
            out[y + comp, x] = neon[2]


def espinho(tema: str) -> np.ndarray:
    """Tile de espinhos (16x16 de tela)."""
    def f():
        img = _canvas(16, 16)
        if tema == "caverna":
            pal = _rp("caverna", "cristal2")
        elif tema == "neve":
            pal = _rp("neve", "gelo")
        elif tema == "ultron":
            pal = _rp("ultron", "neon")
        else:
            pal = cores(["#3a4058", "#6b7390", "#a7b0c6", "#e8ecf4"])
        for k, cx in enumerate((3, 8, 13)):
            alt = 11 if k == 1 else 9
            for j in range(alt):
                yy = 15 - j
                meia = int(round(2.6 * (1 - j / alt)))
                for x in range(cx - meia, cx + meia + 1):
                    if 0 <= x < 16:
                        img[yy, x] = pal[2] if x < cx else (pal[3] if x == cx and j > alt - 4 else pal[1])
        img[15, :] = pal[0]
        return contornar(img, cor(COMUM["tinta"]), cima=True)
    return _memo(("espinho", tema), f)


# ------------------------------------------------------------------ objetos do jogo
def moeda(quadro: int) -> QImage:
    """Moeda girando (6 quadros), 12x14 com borda escura e realce."""
    def f():
        m = cores(COMUM["moeda"])
        larg = (11, 9, 5, 2, 5, 9)[quadro % 6]
        img = _canvas(14, 13)
        cx = 6.0
        for y in range(14):
            dy = (y - 6.5) / 6.5
            meia = larg / 2 * math.sqrt(max(0, 1 - dy * dy))
            for x in range(13):
                d = (x - cx) / max(0.5, larg / 2)
                if abs(x - cx) <= meia + 0.2:
                    v = 0.75 - d * 0.35 - dy * 0.25
                    img[y, x] = m[1 + int(np.clip(v * 3, 0, 2))]
        if larg >= 5:                                # o "furinho"/marca no meio
            img[4:10, 6] = m[1]
            img[4:10, 7 if larg > 5 else 6] = m[2] if larg > 5 else m[1]
            img[3, 4:6] = cor(COMUM["brilho"]) if larg >= 9 else m[3]
        img = contornar(img, m[0], fora=False)
        return qimg(img)
    return _memo(("moeda", quadro % 6), f)


def brilho(tam: int) -> QImage:
    """Estrelinha de brilho (4 pontas)."""
    def f():
        n = tam * 2 + 1
        img = _canvas(n, n)
        b = cor(COMUM["brilho"])
        img[tam, :] = cor("#fff3b0")
        img[:, tam] = cor("#fff3b0")
        img[tam, tam - 1:tam + 2] = b
        img[tam - 1:tam + 2, tam] = b
        return qimg(img)
    return _memo(("brilho", tam), f)


_BICHO_COR = {
    "campo": ["#5a1f33", "#a8304a", "#e0566a", "#ff9a9c"],
    "noite": ["#2c1850", "#5a3290", "#8a5ac8", "#c8a0f0"],
    "caverna": ["#123a2c", "#1f7a4e", "#3ec47a", "#a8f0b8"],
    "neve": ["#1f2f6e", "#3a5cb4", "#6896de", "#c8dcfa"],
    "ultron": ["#1d1418", "#45343c", "#62505a", "#ff4a5c"],      # drone de metal, olho vermelho
}


def bicho(tema: str, quadro: int, dirx: int) -> QImage:
    """Bichinho simpático (gosminha de bochecha), 22x18, 2 quadros de andar."""
    def f():
        pal = cores(_BICHO_COR.get(tema, _BICHO_COR["campo"]))
        tinta = cor(COMUM["tinta"])
        w, h = 24, 19
        img = _canvas(h, w)
        sobe = quadro % 2
        cy = 9 + sobe
        for y in range(2, h - 3):
            for x in range(1, w - 1):
                dx = (x - 11.5) / 10.5
                dy = (y - cy) / (7.5 if y < cy else 6.0)
                if dx * dx + dy * dy <= 1.0:
                    v = 0.85 - (dx + 1) * 0.28 - (dy + 1) * 0.22
                    img[y, x] = pal[1 + int(np.clip(v * 3, 0, 2))]
        # realce
        img[cy - 5, 6:9] = cor(COMUM["brilho"])
        img[cy - 4, 5] = cor(COMUM["brilho"])
        # pezinhos
        p1 = 6 + sobe
        p2 = 15 - sobe
        img[h - 4:h - 1, p1:p1 + 3] = pal[0]
        img[h - 4:h - 1, p2:p2 + 3] = pal[0]
        img = contornar(img, tinta)
        # olhos (olhando para a direita) e bochecha
        for ex in (13, 18):
            img[cy - 2:cy + 2, ex:ex + 2] = tinta
            img[cy - 2, ex] = cor(COMUM["brilho"])
        img[cy + 2, 11] = cor("#ff9a9c") if tema != "caverna" else cor("#a8f0b8")
        img[cy + 2, 19] = cor("#ff9a9c") if tema != "caverna" else cor("#a8f0b8")
        img[cy + 3, 15:17] = tinta                    # sorrisinho
        img[cy + 2, 14] = tinta
        img[cy + 2, 17] = tinta
        if dirx < 0:
            img = espelhar(img)
        return qimg(img)
    return _memo(("bicho", tema, quadro % 2, 1 if dirx >= 0 else -1), f)


def bicho_amassado(tema: str) -> QImage:
    def f():
        pal = cores(_BICHO_COR.get(tema, _BICHO_COR["campo"]))
        img = _canvas(8, 26)
        for y in range(2, 7):
            for x in range(1, 25):
                dx, dy = (x - 12.5) / 12, (y - 5) / 3.2
                if dx * dx + dy * dy <= 1:
                    img[y, x] = pal[2] if y < 4 else pal[1]
        img = contornar(img, cor(COMUM["tinta"]), fora=False)
        img[4, 8:11] = img[4, 15:18] = cor(COMUM["tinta"])
        return qimg(img)
    return _memo(("bicho_amassado", tema), f)


def plataforma_movel(tema: str, larg: int) -> QImage:
    """Plataforma que vai e volta: ilhota de pedra com grama (ou gelo/cristal)."""
    def f():
        hh = 22
        sol = np.zeros((hh + 4, larg), bool)
        flu = np.zeros_like(sol)
        sol[0:12, :] = True
        for x in range(larg):
            fx = x / (larg - 1)
            d = int(6 * math.sin(math.pi * fx) ** 0.8)
            sol[12:12 + d, x] = True
        for y in range(0, 4):                         # quinas redondas
            for x in range(0, 4 - y):
                sol[y, x] = sol[y, larg - 1 - x] = False
        flu[:] = sol
        img = terreno(sol, flu, tema, 99 + larg)
        return qimg(img)
    return _memo(("movel", tema, larg), f)


def bandeira(quadro: int, ganhou: bool) -> QImage:
    """Bandeira do fim: mastro, bolinha dourada e pano ondulando (3 quadros)."""
    def f():
        w, h = 30, 96
        img = _canvas(h, w)
        m = cores(COMUM["moeda"])
        mastro = cores(["#3a4058", "#8a92a8", "#e8ecf4"])
        img[6:h - 6, 2] = mastro[2]
        img[6:h - 6, 3] = mastro[1]
        img[6:h - 6, 4] = mastro[0]
        for y in range(5):
            for x in range(6):
                if (x - 2.5) ** 2 + (y - 2) ** 2 <= 6.5:
                    img[y, x] = m[3] if x + y < 4 else m[2]
        pano = cores(["#7a1f3d", "#d23c5a", "#ff8a9c"]) if not ganhou else m[1:]
        for y in range(18):
            for x in range(5, 29):
                fx = (x - 5) / 23
                onda = math.sin(fx * 5 - quadro * 2.1) * 2.2 * fx
                yy = y + int(round(onda)) + 7
                if y <= 17 - fx * 6 and y >= fx * 2 and 0 <= yy < h:
                    v = 0.7 + math.cos(fx * 5 - quadro * 2.1) * 0.35 - y / 40
                    img[yy, x] = pano[int(np.clip(v * 3, 0, 2))]
        # estrelinha no pano
        img[14, 14:17] = cor(COMUM["brilho"])
        img[13:16, 15] = cor(COMUM["brilho"])
        img[h - 6:h, 0:8] = cores(["#6b7390"])[0]
        img[h - 6, 0:8] = cores(["#c6cddd"])[0]
        img = contornar(img, cor(COMUM["tinta"]), fora=False)
        return qimg(img)
    return _memo(("bandeira", quadro % 3, ganhou), f)


def checkpoint(aceso: bool, quadro: int = 0) -> QImage:
    """Bandeirinha do meio do caminho: cinza murcha ou dourada tremulando."""
    def f():
        w, h = 22, 40
        img = _canvas(h, w)
        mastro = cores(["#3a4058", "#8a92a8", "#e8ecf4"])
        pd = cores(["#454c66", "#6b7390", "#97a1b9", "#c6cddd"])
        img[h - 6:h, 0:10] = pd[1]
        img[h - 6, 0:10] = pd[3]
        img[h - 5:h, 7:10] = pd[0]
        img[4:h - 6, 4] = mastro[2]
        img[4:h - 6, 5] = mastro[0]
        m = cores(COMUM["moeda"])
        bola = m[2] if aceso else mastro[1]
        img[1:4, 3:7] = bola
        img[1, 4] = m[3] if aceso else mastro[2]
        if aceso:
            for x in range(6, 21):
                fx = (x - 6) / 14
                onda = int(round(math.sin(fx * 4 - quadro * 1.6) * 1.5 * fx))
                for y in range(int(fx * 4), int(11 - fx * 4)):
                    v = 0.8 - y / 14 + math.cos(fx * 4 - quadro * 1.6) * 0.2
                    img[5 + y + onda, x] = m[1 + int(np.clip(v * 3, 0, 2))]
        else:
            g = cores(["#454c66", "#6b7390", "#97a1b9"])
            for y in range(0, 14):
                for x in range(6, 6 + max(1, 6 - y // 3)):
                    img[5 + y, x] = g[2] if x == 6 else (g[1] if y < 9 else g[0])
        img = contornar(img, cor(COMUM["tinta"]), fora=False)
        return qimg(img)
    return _memo(("checkpoint", aceso, quadro % 4 if aceso else 0), f)


def estalagmite(semente: int, alt: int) -> np.ndarray:
    """Estalagmite de pedra com um cristalzinho na base (caverna)."""
    def f():
        rng = random.Random(semente)
        pd = _rp("caverna", "pedra")
        larg = int(alt * 0.45) | 1
        img = _canvas(alt + 1, larg + 8)
        bay = bayer(alt + 1, larg + 8)
        _espeto(img, 4, alt, larg, alt, pd[1:], bay, para_baixo=False)
        img = contornar(img, pd[0])
        s = cristais(rng.randrange(99), rng.choice(["cristal", "cristal2"]), max(8, alt // 3))
        colar(img, s, rng.choice((0, larg - s.shape[1] + 8)), alt + 1 - s.shape[0])
        return img
    return _memo(("estalagmite", semente, alt), f)
