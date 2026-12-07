"""Desenho do mapinha: um QImage de 640x360 em pixel art (o mundo continua em 320x180).

Tudo é desenhado por código. A arte pesada (céu, montanhas, morros, terreno, árvores) sai do
arte.py, pré-renderizada e guardada em cache; a cada quadro aqui só entram as nuvens, a
gotinha (corpo sombreado em cache + rosto), e o painel (também em cache até os dados mudarem).

A gotinha: branca com sombreado em tons de cinza (luz de cima-esquerda), contorno escuro e
brilhinho; olhos que piscam, ^^ feliz, X caída, boca que fala com o volume da voz.

Temas:
  conversa  o campo de dia (mesma arte do joguinho); o Atlas é branco e preto
  ultron    o modo estudo: preto e vermelho, olho vermelho no céu; o Atlas vermelho e sério
"""
from __future__ import annotations

import math
import unicodedata
from typing import Optional

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen

from hud.miniapps.mapinha import arte
from hud.miniapps.mapinha.boneco import (BANCO_X, CHAO, SUPERFICIES)

E = arte.ESC                       # pixels de tela por pixel do mundo
TELA_W, TELA_H = arte.W, arte.H    # 640x360

# ------------------------------------------------------------------ paletas
_GOTA_BRANCA = {"brilho": "#ffffff", "corpo": "#f4f4f4", "luz": "#c8cedb",
                "sombra": "#8a92a8", "funda": "#5a6079", "contorno": "#1a1c2c"}
_GOTA_VERMELHA = {"brilho": "#ff9aa4", "corpo": "#e8283c", "luz": "#b81d30",
                  "sombra": "#7e1422", "funda": "#4e0c16", "contorno": "#0b0608"}


def _pal(tema_arte: str, extra: dict) -> dict:
    c = arte.paleta(tema_arte)
    c.update({k: QColor(v) for k, v in extra.items()})
    return c


PALETAS = {
    "conversa": _pal("campo", {"corpo": "#f4f4f4", "contorno": "#1a1c2c", "tinta": "#1a1c2c",
                               "painel": "#1a1c2c", "painel2": "#262b4a", "borda": "#f4f4f4",
                               "borda2": "#8a92a8", "texto": "#f4f4f4", "destaque": "#ffc94a",
                               "ceu3": "#629ced"}),
    "ultron": _pal("ultron", {"corpo": "#e8283c", "contorno": "#0b0608", "tinta": "#0b0608",
                              "painel": "#0b0608", "painel2": "#22070e", "borda": "#e8283c",
                              "borda2": "#7a1020", "texto": "#f2d0d4", "destaque": "#ff4a5c",
                              "ceu3": "#2c0d14"}),
}

# ------------------------------------------------------------------ fonte 3x5
_FONTE = {
    "A": ("010", "101", "111", "101", "101"), "B": ("110", "101", "110", "101", "110"),
    "C": ("011", "100", "100", "100", "011"), "D": ("110", "101", "101", "101", "110"),
    "E": ("111", "100", "110", "100", "111"), "F": ("111", "100", "110", "100", "100"),
    "G": ("011", "100", "101", "101", "011"), "H": ("101", "101", "111", "101", "101"),
    "I": ("111", "010", "010", "010", "111"), "J": ("001", "001", "001", "101", "010"),
    "K": ("101", "101", "110", "101", "101"), "L": ("100", "100", "100", "100", "111"),
    "M": ("101", "111", "111", "101", "101"), "N": ("110", "101", "101", "101", "101"),
    "O": ("010", "101", "101", "101", "010"), "P": ("110", "101", "110", "100", "100"),
    "Q": ("010", "101", "101", "110", "011"), "R": ("110", "101", "110", "101", "101"),
    "S": ("011", "100", "010", "001", "110"), "T": ("111", "010", "010", "010", "010"),
    "U": ("101", "101", "101", "101", "111"), "V": ("101", "101", "101", "101", "010"),
    "W": ("101", "101", "111", "111", "101"), "X": ("101", "101", "010", "101", "101"),
    "Y": ("101", "101", "010", "010", "010"), "Z": ("111", "001", "010", "100", "111"),
    "0": ("111", "101", "101", "101", "111"), "1": ("010", "110", "010", "010", "111"),
    "2": ("110", "001", "010", "100", "111"), "3": ("110", "001", "010", "001", "110"),
    "4": ("101", "101", "111", "001", "001"), "5": ("111", "100", "110", "001", "110"),
    "6": ("011", "100", "111", "101", "111"), "7": ("111", "001", "010", "010", "010"),
    "8": ("111", "101", "111", "101", "111"), "9": ("111", "101", "111", "001", "110"),
    " ": ("000", "000", "000", "000", "000"), ".": ("000", "000", "000", "000", "010"),
    ":": ("000", "010", "000", "010", "000"), "-": ("000", "000", "111", "000", "000"),
    "/": ("001", "001", "010", "100", "100"), "!": ("010", "010", "010", "000", "010"),
    "?": ("110", "001", "010", "000", "010"), "+": ("000", "010", "111", "010", "000"),
    "%": ("101", "001", "010", "100", "101"), "<": ("001", "010", "100", "010", "001"),
    ">": ("100", "010", "001", "010", "100"), "*": ("000", "101", "010", "101", "000"),
}


def _maiusculo(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in texto if not unicodedata.combining(c)).upper()


def largura_texto(texto: str, tam: int = 1) -> int:
    return max(0, len(texto) * 4 - 1) * tam


def texto_pixel(p: QPainter, x: int, y: int, texto: str, cor: QColor, tam: int = 1,
                sombra: Optional[QColor] = None):
    """Escreve em fonte 3x5 (sem acento, maiúsculas), tam px por ponto, com sombra opcional."""
    if sombra is not None:
        texto_pixel(p, x + max(1, tam // 2), y + max(1, tam // 2), texto, sombra, tam)
    for i, c in enumerate(_maiusculo(texto)):
        g = _FONTE.get(c, _FONTE["?"])
        for linha, bits in enumerate(g):
            for coluna, b in enumerate(bits):
                if b == "1":
                    p.fillRect(x + (i * 4 + coluna) * tam, y + linha * tam, tam, tam, cor)


# ------------------------------------------------------------------ cenário fixo (cena.py)
_fundos: dict = {}


def _tema_arte(tema: str) -> str:
    return "ultron" if tema == "ultron" else "campo"


def _resto(tema: str) -> QImage:
    """Montanhas, morros, terreno (chão + plataformas do parkour) e enfeites, num ARGB só."""
    img = _fundos.get(tema)
    if img is not None:
        return img
    ta = _tema_arte(tema)
    from PySide6.QtGui import QPainter as _P
    out = QImage(TELA_W, TELA_H, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = _P(out)
    for qual in ("longe", "meio", "morro"):
        c, y = arte.camada(ta, qual)
        p.drawImage(0, y, c)
    # terreno a partir das superfícies do boneco.py
    sol = np.zeros((TELA_H, TELA_W), bool)
    flu = np.zeros_like(sol)
    sol[CHAO * E:, :] = True
    for s in SUPERFICIES[1:]:
        x0, x1, y = int(s.x0 * E), int(s.x1 * E), int(s.y * E)
        sol[y:y + 14, x0:x1] = True
        flu[y:y + 14, x0:x1] = True
        for x in range(x0, x1):                      # barriguinha de pedra embaixo
            fx = (x - x0) / max(1, x1 - x0 - 1)
            d = int(7 * math.sin(math.pi * fx) ** 0.8)
            sol[y + 14:y + 14 + d, x] = True
            flu[y + 14:y + 14 + d, x] = True
        for k in range(4):                            # quinas redondas
            for j in range(4 - k):
                for xx in (x0 + j, x1 - 1 - j):
                    sol[y + k, xx] = flu[y + k, xx] = False
    fundo = np.zeros((TELA_H, TELA_W), np.uint32)
    if ta == "campo":                                 # árvore grande à esquerda
        a = arte.arvore("campo", 5)
        arte.colar(fundo, a, 0, CHAO * E - a.shape[0] + 3)
        pn = arte.pinheiro(64, "campo", 4)
        arte.colar(fundo, pn, 560, CHAO * E - pn.shape[0] + 3)
    terr = arte.terreno(sol, flu, ta, 7)
    np.copyto(fundo, terr, where=terr != 0)
    # enfeites na frente
    import random as _r
    rng = _r.Random(3)
    topo = CHAO * E
    if ta == "campo":
        for x in range(120, 620, 9):
            if abs(x - BANCO_X * E) < 30:
                continue
            q = rng.random()
            if q < 0.35:
                s = arte.flor("campo", rng.randrange(4))
                arte.colar(fundo, s, x, topo - s.shape[0] + 1)
            elif q < 0.42:
                s = arte.cogumelo("campo", rng.random() < 0.5)
                arte.colar(fundo, s, x, topo - s.shape[0] + 1)
            elif q < 0.47:
                s = arte.arbusto("campo", rng.randrange(3))
                arte.colar(fundo, s, x, topo - s.shape[0] + 3)
    else:
        neon = arte.cores(arte.TEMAS["ultron"]["neon"])
        for x in (60, 300, 580):                      # postes com luz vermelha
            fundo[topo - 26:topo, x:x + 2] = arte.cor("#2e2228")
            fundo[topo - 28:topo - 26, x - 1:x + 3] = neon[2]
    toco = arte.toco(ta)
    arte.colar(fundo, toco, BANCO_X * E - toco.shape[1] // 2, topo - 10)
    p.drawImage(0, 0, arte.qimg(fundo))
    p.end()
    _fundos[tema] = out
    return out


def _nuvens(p: QPainter, tema: str, t: float):
    img, y = arte.nuvens(_tema_arte(tema))
    if img is None:
        return
    o = int(t * 3) % TELA_W
    p.drawImage(-o, y, img)
    p.drawImage(TELA_W - o, y, img)


def estrelinhas(p: QPainter, tema_arte: str, t: float, desloc: int = 0):
    """As estrelas grandes cintilam (cruzinha que acende e apaga)."""
    br = QColor("#ffffff")
    meio = QColor("#c8d8ff")
    for x, y, f in arte.estrelas(tema_arte):
        s = math.sin(t * 2.3 + f * 3)
        if s > 0.55:
            p.fillRect(x - 1, y, 3, 1, meio)
            p.fillRect(x, y - 1, 1, 3, meio)
            p.fillRect(x, y, 1, 1, br)
            if s > 0.9:
                p.fillRect(x - 2, y, 1, 1, meio)
                p.fillRect(x + 2, y, 1, 1, meio)
                p.fillRect(x, y - 2, 1, 1, meio)
                p.fillRect(x, y + 2, 1, 1, meio)


# ------------------------------------------------------------------ a gotinha
# meia-largura de cada linha da gotinha (em px de tela), da ponta até a base
_PERFIL = (0, 0, 1, 1, 2, 2, 3, 3, 4, 5, 5, 6, 7, 8, 8, 9, 10, 10, 11, 11, 11, 12, 12, 12, 12,
           12, 12, 11, 11, 10, 9, 7)
PERNA = 3                       # (mundo) as perninhas; na tela 6 px


def _linhas_corpo(esticar: int) -> list:
    linhas = list(_PERFIL)
    if esticar >= 2:                                    # decolando: bem esticada e fina
        linhas = [max(0, m - 1) for m in linhas]
        linhas[16:16] = [9, 9, 9, 10]
        linhas[6:7] = [2, 2]
    elif esticar > 0:
        linhas[16:16] = [10, 10]                        # subindo: fica mais alta
        linhas[6:7] = [3, 3]
    elif esticar <= -2:                                 # agachada / pouso forte: bem amassada
        del linhas[3:9]
        linhas[-12:] = [m + 2 for m in linhas[-12:]]
    elif esticar < 0:
        del linhas[4:7]                                 # caiu: amassa
        linhas[-9:] = [m + 1 for m in linhas[-9:]]
    return linhas


def _tons(c: dict) -> dict:
    vermelho = c["corpo"].name().lower() == "#e8283c"
    return _GOTA_VERMELHA if vermelho else _GOTA_BRANCA


_corpos: dict = {}


def _corpo(esticar: int, tons: dict) -> tuple:
    """(QImage, meia largura, altura) do corpo sombreado, com contorno (em cache)."""
    chave = (esticar, tons["corpo"])
    v = _corpos.get(chave)
    if v is not None:
        return v
    linhas = _linhas_corpo(esticar)
    n = len(linhas)
    mw = max(linhas) + 2
    w, h = 2 * mw + 1, n + 2
    img = np.zeros((h, w), np.uint32)
    cores_ = {k: arte.cor(x) for k, x in tons.items()}
    bay = arte.bayer(h, w)
    cy = n * 0.66
    R = max(linhas) + 1.0
    for i, m in enumerate(linhas):
        for dx in range(-m, m + 1):
            nx = dx / (m + 0.8)
            ny = (i - cy) / (R * 1.45)
            nz = math.sqrt(max(0.0, 1 - nx * nx - ny * ny))
            lum = -0.58 * nx - 0.5 * ny + 0.64 * nz
            # o fundo pega um pouquinho de luz refletida do chão
            if i >= n - 3 and dx > -m + 2:
                lum = max(lum, -0.05)
            d = bay[i + 1, dx + mw] * 0.12
            if lum > 0.34 - d:
                k = "corpo"
            elif lum > 0.08 - d:
                k = "luz"
            else:
                k = "sombra"
            img[i + 1, dx + mw] = cores_[k]
    # sombra funda na beirada de baixo-direita (1 px dentro do contorno)
    for i, m in enumerate(linhas):
        if i > n * 0.55:
            img[i + 1, m + mw] = cores_["funda"]
    for k in range(-m + 3, m - 1):
        if img[n, k + mw] == cores_["sombra"]:
            img[n, k + mw] = cores_["funda"]
    # brilhinho (cima-esquerda)
    bi = int(n * 0.42)
    if bi < n:
        bx = mw - linhas[bi] + 3
        for yy, xx, ww in ((bi, bx, 2), (bi + 1, bx - 1, 3), (bi + 2, bx - 1, 2), (bi + 4, bx - 1, 1)):
            if 0 <= yy < h:
                for k in range(ww):
                    if img[yy, xx + k]:
                        img[yy, xx + k] = cores_["brilho"]
    img = arte.contornar(img, cores_["contorno"])
    q = arte.qimg(img)
    v = (q, mw, n)
    _corpos[chave] = v
    return v


def superficie_abaixo(x: float, y: float) -> float:
    candidatas = [s.y for s in SUPERFICIES if s.contem(x) and s.y >= y - 0.5]
    return min(candidatas) if candidatas else CHAO


def desenhar_boneco(p: QPainter, pose: dict, c: dict, boca: float = 0.0, serio: bool = False):
    """A gotinha na pose dada (coordenadas do mundo, 320x180), pintada no quadro de tela."""
    tons = _tons(c)
    T = {k: QColor(v) for k, v in tons.items()}
    contorno = T["contorno"]
    x = int(round(pose["x"] * E))
    pe = int(round(pose["y"] * E))
    dirx = pose["dir"]
    pernas = pose["pernas"]

    # sombrinha no chão quando está no ar (em dither)
    chao = pose["chao"] if "chao" in pose else superficie_abaixo(pose["x"], pose["y"])
    if chao is None:
        chao = pose["y"]
    cy = int(chao * E)
    if cy - pe > 4:
        tinta = c.get("tinta", contorno)
        for k in range(-7, 8):
            if k % 2 == 0 or abs(k) < 4:
                p.fillRect(x + k, cy - 1, 1, 1, tinta)

    perna = PERNA * E
    if pose["sentado"]:
        perna = 0
        if abs(pose["x"] - BANCO_X) < 7 and abs(pose["y"] - CHAO) < 1:
            pe -= 10                                   # sentado no toquinho
    elif pernas == "encolhidas":
        perna = 2
    corpo_img, mw, n = _corpo(pose["esticar"], tons)
    base = pe - perna - 2 - pose["respira"] * E       # última linha do recheio
    topo = base - n + 1

    # ---- perninhas (2 px, da cor do contorno) e pezinhos
    if pose["sentado"]:
        for lado in (-1, 1):
            x0 = x + 8 if lado > 0 else x - 14
            p.fillRect(x0, pe - 3, 7, 2, contorno)
            p.fillRect(x + 13 if lado > 0 else x - 15, pe - 5, 3, 4, contorno)
            p.fillRect(x + 13 if lado > 0 else x - 14, pe - 4, 1, 1, T["sombra"])
    else:
        if pernas.startswith("andar"):
            f = int(pernas[-1])
            desvios = [(-4, 4), (0, 0), (4, -4), (0, 0)][f]
            erguida = [None, 0, None, 1][f]
        elif pernas == "abertas":
            desvios, erguida = (-4, 4), None
        else:
            desvios, erguida = (0, 0), None
        for i, lado in enumerate((-5, 4)):
            d = desvios[i] * (dirx or 1)
            comp = perna - (3 if erguida == i else 0)
            if comp > 0:
                for k in range(comp):
                    dx = lado + round(d * (k + 1) / comp)
                    p.fillRect(x + dx, base + 2 + k, 2, 1, contorno)
            # pezinho: aponta para onde ele anda (de frente, cada pé para o seu lado)
            frente = dirx if dirx else (-1 if lado < 0 else 1)
            pex = x + lado + d + (0 if frente > 0 else -2)
            py = base + 1 + max(comp, 1)
            p.fillRect(pex, py - 1, 4, 2, contorno)
            p.fillRect(pex + (2 if frente > 0 else 0), py - 1, 1, 1, T["funda"])

    acessorio = pose.get("acessorio")
    if acessorio == "capinha":                         # a capa fica atrás do corpo
        desenhar_acessorio(p, acessorio, x, topo, base, x, base - 15, dirx, _linhas_corpo(pose["esticar"]), c, pose)

    # ---- corpo (sprite sombreado em cache)
    p.drawImage(x - mw, topo - 1, corpo_img)

    # ---- olhos
    olhar_x, olhar_y = pose["olhar"]
    ox = x + (dirx or 0) * 2 + olhar_x * 2
    oy = base - 15 + olhar_y * 2
    olhos = pose.get("olhos")
    branco = T["brilho"]
    for lado in (-7, 4):
        ex = ox + lado
        if olhos == "x":                               # caiu: olhinhos de X
            for k in range(5):
                p.fillRect(ex - 1 + k, oy + k, 1, 1, contorno)
                p.fillRect(ex + 3 - k, oy + k, 1, 1, contorno)
        elif olhos == "feliz":                         # ^ ^
            p.fillRect(ex, oy + 1, 3, 1, contorno)
            p.fillRect(ex - 1, oy + 2, 2, 1, contorno)
            p.fillRect(ex + 2, oy + 2, 2, 1, contorno)
            p.fillRect(ex - 2, oy + 3, 1, 1, contorno)
            p.fillRect(ex + 4, oy + 3, 1, 1, contorno)
        elif pose["piscando"]:
            p.fillRect(ex - 1, oy + 3, 5, 1, contorno)
            p.fillRect(ex, oy + 4, 3, 1, contorno)
        elif serio:
            p.fillRect(ex, oy + 2, 3, 4, contorno)       # olho meio fechado
            p.fillRect(ex, oy + 2, 1, 1, branco)
        else:
            p.fillRect(ex, oy, 3, 6, contorno)
            p.fillRect(ex - 1, oy + 1, 1, 4, contorno)
            p.fillRect(ex + 3, oy + 1, 1, 4, contorno)
            p.fillRect(ex, oy + 1, 1, 2, branco)         # brilhinho do olho
            p.fillRect(ex + 2, oy + 4, 1, 1, T["sombra"])
    if serio:                                           # sobrancelhas de bravo
        for lado, s in ((-7, 1), (4, -1)):
            ex = ox + lado
            for k in range(4):
                yy = oy - 1 + (k if s > 0 else 3 - k) // 2
                p.fillRect(ex - 1 + k, yy, 1, 1, contorno)

    # ---- boquinha: falando abre com o volume
    if olhos == "x":
        boca = max(boca, 0.5)                          # "ó!"
    bx = ox - 1
    by = base - 6
    if boca > 0.05:
        lingua = T["funda"]
        if boca < 0.35:
            p.fillRect(bx - 1, by, 4, 2, contorno)
        elif boca < 0.7:
            p.fillRect(bx - 2, by - 1, 6, 3, contorno)
            p.fillRect(bx - 1, by - 2, 4, 1, contorno)
            p.fillRect(bx, by + 1, 2, 1, lingua)
        else:
            p.fillRect(bx - 2, by - 3, 6, 6, contorno)
            p.fillRect(bx - 3, by - 2, 8, 4, contorno)
            p.fillRect(bx - 1, by + 1, 4, 1, lingua)
            p.fillRect(bx, by, 2, 1, lingua)
    elif serio:
        p.fillRect(bx - 1, by, 4, 1, contorno)         # boca reta, séria
    else:
        p.fillRect(bx - 3, by - 1, 1, 1, contorno)     # sorrisinho
        p.fillRect(bx - 2, by, 1, 1, contorno)
        p.fillRect(bx - 1, by + 1, 4, 1, contorno)
        p.fillRect(bx + 3, by, 1, 1, contorno)
        p.fillRect(bx + 4, by - 1, 1, 1, contorno)

    if acessorio and acessorio != "capinha":
        desenhar_acessorio(p, acessorio, x, topo, base, ox, oy, dirx,
                           _linhas_corpo(pose["esticar"]), c, pose)


def desenhar_acessorio(p: QPainter, nome: str, x: int, topo: int, base: int, ox: int, oy: int,
                       dirx: int, linhas: list, c: dict, pose: dict):
    """Acessórios da gotinha (acessorios.py): preto, branco e no máximo 1 cor de destaque
    (com um tom mais escuro dela para o sombreado)."""
    from hud.miniapps.mapinha.acessorios import COR
    tons = _tons(c)
    preto, branco = QColor(tons["contorno"]), QColor(tons["corpo"])
    cor = QColor(COR.get(nome) or "#1a1c2c")
    escura = cor.darker(155)
    lado = -dirx if dirx else 1                                # lado de trás
    if nome == "lacinho":
        cx, cy = x + 9 * lado, topo + 9
        p.fillRect(cx - 6, cy - 4, 13, 9, preto)
        p.fillRect(cx - 5, cy - 3, 4, 7, cor)
        p.fillRect(cx + 2, cy - 3, 4, 7, cor)
        p.fillRect(cx - 5, cy + 2, 4, 2, escura)
        p.fillRect(cx + 2, cy + 2, 4, 2, escura)
        p.fillRect(cx - 1, cy - 1, 3, 3, cor)
        p.fillRect(cx - 4, cy - 2, 1, 1, branco)
    elif nome == "bone":
        for i in range(0, 13):
            m = linhas[min(i, len(linhas) - 1)] + 2
            p.fillRect(x - m, topo + i - 2, 2 * m + 1, 1, preto)
        for i in range(1, 11):
            m = linhas[min(i, len(linhas) - 1)] + 1
            p.fillRect(x - m, topo + i - 2, 2 * m + 1, 1, cor if i < 7 else escura)
        p.fillRect(x - 2, topo - 1, 2, 2, branco)
        if dirx:
            p.fillRect(x if dirx > 0 else x - 16, topo + 9, 17, 4, preto)   # aba para a frente
            p.fillRect(x + 1 if dirx > 0 else x - 15, topo + 10, 15, 2, escura)
        else:
            p.fillRect(x - 10, topo + 9, 21, 4, preto)
            p.fillRect(x - 9, topo + 10, 19, 2, escura)
    elif nome == "cachecol":
        y = base - 4
        m = linhas[-5] + 2
        p.fillRect(x - m, y - 2, 2 * m + 1, 7, preto)
        p.fillRect(x - m + 1, y - 1, 2 * m - 1, 5, cor)
        p.fillRect(x - m + 1, y + 2, 2 * m - 1, 2, escura)
        for k in range(x - m + 3, x + m - 1, 4):
            p.fillRect(k, y - 1, 1, 5, escura)
        rx = x + lado * (m - 3)                                 # a pontinha pendurada
        p.fillRect(rx - 2, y, 7, 12, preto)
        p.fillRect(rx - 1, y + 1, 5, 10, cor)
        p.fillRect(rx + 2, y + 1, 2, 10, escura)
    elif nome == "oculos":
        if pose.get("olhos") == "x":
            return                                             # caiu: o óculos voa
        for l in (-7, 4):
            p.fillRect(ox + l - 2, oy - 1, 8, 7, preto)
            p.fillRect(ox + l - 1, oy, 2, 1, branco)             # brilhinho
            p.fillRect(ox + l - 1, oy + 1, 1, 1, branco)
        p.fillRect(ox - 3, oy, 6, 2, preto)
    elif nome == "cartola":
        p.fillRect(x - 10, topo + 3, 21, 4, preto)             # aba
        p.fillRect(x - 6, topo - 13, 13, 18, preto)
        p.fillRect(x - 5, topo - 12, 3, 14, QColor(tons["funda"]))
        p.fillRect(x - 5, topo - 1, 11, 3, cor)                # fita
        p.fillRect(x - 5, topo + 1, 11, 1, escura)
    elif nome == "coroinha":
        p.fillRect(x - 9, topo + 1, 19, 8, preto)
        for px, h in ((x - 9, 6), (x - 3, 8), (x + 3, 6)):
            p.fillRect(px, topo + 3 - h, 7, h, preto)
        p.fillRect(x - 8, topo + 2, 17, 5, cor)
        p.fillRect(x - 8, topo + 5, 17, 2, escura)
        for px, h in ((x - 7, 4), (x - 1, 6), (x + 5, 4)):
            p.fillRect(px, topo + 3 - h, 3, h, cor)
        p.fillRect(x - 1, topo - 2, 1, 2, branco)
        p.fillRect(x - 6, topo + 3, 2, 2, branco)
    elif nome == "capinha":
        if not dirx:
            return                                             # de frente a capa some atrás
        ultimo = len(linhas) - 1
        for i in range(12, ultimo + 6):
            m = linhas[min(i, ultimo)]
            w = 2 + (i - 12) // 2
            x0 = x + lado * (m + 1)
            x1 = x0 + lado * (w + 1)
            a, b = min(x0, x1), max(x0, x1)
            p.fillRect(a, topo + i, b - a + 1, 1, preto)
            if w > 0:
                p.fillRect(min(x0, x0 + lado * w), topo + i, w, 1, cor if i % 6 < 4 else escura)
        p.fillRect(min(x + lado * (linhas[ultimo] + 1), x + lado * (linhas[ultimo] + 12)),
                   topo + ultimo + 6, 12, 1, preto)


# ------------------------------------------------------------------ painel do Tamagotchi
_CARINHA = {
    "muito_feliz": ("01010", "00000", "10001", "01110"),
    "feliz": ("01010", "00000", "10001", "01110"),
    "neutro": ("01010", "00000", "00000", "01110"),
    "saudade": ("01010", "00000", "01110", "10001"),
    "chateado": ("10001", "01010", "01110", "10001"),
}
NOME_HUMOR = {"muito_feliz": "muito feliz", "feliz": "feliz", "neutro": "tranquilo",
              "saudade": "saudade", "chateado": "chateado"}

_cache_painel: dict = {}


def caixa(p: QPainter, x: int, y: int, w: int, h: int, c: dict):
    """Caixa de HUD com moldura: contorno escuro, borda chanfrada clara/escura, fundo."""
    tinta = c["tinta"]
    p.fillRect(x + 2, y, w - 4, h, tinta)
    p.fillRect(x, y + 2, w, h - 4, tinta)
    p.fillRect(x + 1, y + 1, w - 2, h - 2, tinta)
    p.fillRect(x + 2, y + 1, w - 4, h - 2, c["borda2"])
    p.fillRect(x + 1, y + 2, w - 2, h - 4, c["borda2"])
    p.fillRect(x + 2, y + 1, w - 4, 1, c["borda"])            # luz em cima-esquerda
    p.fillRect(x + 1, y + 2, 1, h - 4, c["borda"])
    p.fillRect(x + 3, y + 3, w - 6, h - 6, tinta)
    p.fillRect(x + 4, y + 4, w - 8, h - 8, c["painel2"])
    p.fillRect(x + 4, y + 4 + (h - 8) // 2, w - 8, (h - 8) - (h - 8) // 2, c["painel"])
    for k in range(x + 4, x + w - 4, 2):                       # dither entre os 2 tons
        p.fillRect(k + ((y + (h - 8) // 2) % 2), y + 4 + (h - 8) // 2, 1, 1, c["painel2"])
    p.fillRect(x + 4, y + 4, w - 8, 1, c["borda2"])


def _carinha(p: QPainter, x: int, y: int, humor: str, c: dict):
    """Rostinho da gotinha (20x20) com a cara do humor."""
    tons = _tons(c)
    T = {k: QColor(v) for k, v in tons.items()}
    for yy in range(20):
        dy = (yy - 11) / 9.5
        meia = int(9.5 * math.sqrt(max(0, 1 - dy * dy))) if yy > 4 else max(0, yy - 1)
        if meia <= 0 and yy > 4:
            continue
        p.fillRect(x + 10 - meia - 1, y + yy, 2 * meia + 3, 1, T["contorno"])
        p.fillRect(x + 10 - meia, y + yy, 2 * meia + 1, 1, T["corpo"])
        if meia > 2:
            p.fillRect(x + 10 + meia - 2, y + yy, 2, 1, T["luz"])
    p.fillRect(x + 4, y + 9, 2, 2, T["brilho"])
    cara = _CARINHA.get(humor, _CARINHA["neutro"])
    for yy, bits in enumerate(cara):
        for xx, b in enumerate(bits):
            if b == "1":
                p.fillRect(x + 5 + xx * 2, y + 8 + yy * 2, 2, 2, T["contorno"])


def _painel(tema: str, info: Optional[dict], modo: str, estado: str) -> QImage:
    chave = (tema, tuple(sorted((info or {}).items())), modo, estado)
    img = _cache_painel.get(chave)
    if img is not None:
        return img
    if len(_cache_painel) > 16:
        _cache_painel.clear()
    c = PALETAS[tema]
    img = QImage(TELA_W, 76, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    tinta = c["tinta"]
    if info:
        w, h = 176, 58
        caixa(p, 6, 6, w, h, c)
        humor = info.get("humor", "neutro")
        _carinha(p, 13, 13, humor, c)
        texto_pixel(p, 39, 13, str(info.get("nivel", "")), c["texto"], 2, tinta)
        pts = int(info.get("pontos", 0))
        # barra de pontos com moldura e segmentos
        bx, by, bw, bh = 39, 28, 102, 10
        p.fillRect(bx, by, bw, bh, tinta)
        p.fillRect(bx + 1, by + 1, bw - 2, bh - 2, c["painel2"])
        cheio = max(0, min(bw - 4, round((bw - 4) * pts / 100)))
        m = [QColor(h_) for h_ in arte.COMUM["moeda"]] if tema != "ultron" else \
            [QColor("#4a1018"), QColor("#c41e2e"), QColor("#ff4a5c"), QColor("#ffd0d4")]
        if cheio:
            p.fillRect(bx + 2, by + 2, cheio, bh - 4, m[2])
            p.fillRect(bx + 2, by + 2, cheio, 1, m[3])
            p.fillRect(bx + 2, by + bh - 3, cheio, 1, m[1])
        for k in range(bx + 2 + 10, bx + bw - 2, 10):
            p.fillRect(k, by + 2, 1, bh - 4, tinta)
        texto_pixel(p, bx + bw + 5, by, f"{pts}", c["destaque"], 2, tinta)
        texto_pixel(p, 13, 44, NOME_HUMOR.get(humor, humor), c["texto"], 2, tinta)
    rotulo = "MODO ULTRON" if modo == "estudo" else "VAMOS CONVERSAR"
    x = TELA_W - largura_texto(rotulo, 2) - 10
    texto_pixel(p, x, 10, rotulo, c["destaque"], 2, tinta)
    marca = {"ouvindo": "OUVINDO", "pensando": "PENSANDO...", "falando": "FALANDO"}.get(estado, "")
    if marca:
        x = TELA_W - largura_texto(marca, 2) - 10
        texto_pixel(p, x, 26, marca, c["texto"], 2, tinta)
        p.fillRect(x - 9, 28, 5, 5, tinta)
        p.fillRect(x - 8, 29, 3, 3, c["destaque"] if estado != "ouvindo" else QColor("#62d36a"))
    p.end()
    _cache_painel[chave] = img
    return img


# ------------------------------------------------------------------ quadro inteiro
def _brasas(p: QPainter, t: float):
    """Faíscas vermelhas subindo devagar (Ultron)."""
    c1, c2 = QColor("#ff4a5c"), QColor("#7a1020")
    for k in range(18):
        x = (k * 97 + int(10 * math.sin(t * 0.7 + k))) % TELA_W
        y = TELA_H - int((t * (9 + k % 5) + k * 41) % (TELA_H - 60)) - 20
        p.fillRect(x, y, 1, 1, c1 if k % 3 else c2)
        if k % 4 == 0:
            p.fillRect(x, y + 1, 1, 1, c2)


def desenhar_quadro(img: QImage, pose: dict, modo: str = "conversa", t: float = 0.0,
                    boca: float = 0.0, info: Optional[dict] = None, estado: str = ""):
    """Pinta um quadro do mapinha em img (640x360)."""
    tema = "ultron" if modo == "estudo" else "conversa"
    ta = _tema_arte(tema)
    c = PALETAS[tema]
    p = QPainter(img)
    p.drawImage(0, 0, arte.ceu(ta))
    estrelinhas(p, ta, t)
    _nuvens(p, tema, t)
    p.drawImage(0, 0, _resto(tema))
    if tema == "ultron":
        _brasas(p, t)
    desenhar_boneco(p, pose, c, boca=boca, serio=tema == "ultron")
    p.drawImage(0, 0, _painel(tema, info, modo, estado))
    p.end()


def novo_quadro() -> QImage:
    return QImage(TELA_W, TELA_H, QImage.Format_RGB32)


# ------------------------------------------------------------------ flashcard (alta resolução)
def desenhar_card(p: QPainter, ret: QRectF, card: Optional[dict], escala: int = 3):
    """O card do modo estudo, em cima do mapinha já escalado. card = {frente, verso, virado,
    placar: {card, total, acertos, erros, assunto}} ou None (sem baralho ainda)."""
    c = PALETAS["ultron"]
    e = escala
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    p.fillRect(ret.adjusted(e, 0, -e, 0), c["painel"])        # cantos "mordidos" de pixel art
    p.fillRect(ret.adjusted(0, e, 0, -e), c["painel"])
    borda = QRectF(ret).adjusted(e, e, -e, -e)
    p.setPen(QPen(c["borda"], e))
    p.setBrush(Qt.NoBrush)
    p.drawRect(borda)
    p.setPen(QPen(c["borda2"], max(1, e / 2)))
    p.drawRect(QRectF(borda).adjusted(2 * e, 2 * e, -2 * e, -2 * e))
    p.setRenderHint(QPainter.TextAntialiasing, True)
    interno = QRectF(ret).adjusted(8 * e, 6 * e, -8 * e, -6 * e)

    fonte = QFont("DejaVu Sans Mono")
    fonte.setBold(True)
    fonte.setPixelSize(int(4.2 * e))
    p.setFont(fonte)
    if card is None:
        p.setPen(c["texto"])
        p.drawText(interno, Qt.AlignCenter | Qt.TextWordWrap,
                   "Diga o assunto e eu monto os flashcards.")
        p.restore()
        return
    placar = card.get("placar") or {}
    topo = (f"{_maiusculo(placar.get('assunto', ''))[:28]}   "
            f"{placar.get('card', 0)}/{placar.get('total', 0)}   "
            f"+{placar.get('acertos', 0)}  -{placar.get('erros', 0)}")
    pequena = QFont(fonte)
    pequena.setPixelSize(int(4.4 * e))
    p.setFont(pequena)
    p.setPen(c["destaque"])
    altura_topo = QFontMetrics(pequena).height() + e
    p.drawText(QRectF(interno.left(), interno.top(), interno.width(), altura_topo),
               Qt.AlignLeft | Qt.AlignVCenter, topo)
    if placar.get("terminou"):
        texto, cor, rotulo = "Acabaram os cards de hoje!", c["texto"], ""
    elif card.get("virado"):
        texto, cor, rotulo = card.get("verso", ""), c["destaque"], "RESPOSTA"
    else:
        texto, cor, rotulo = card.get("frente", ""), c["texto"], "PERGUNTA"
    corpo = QRectF(interno.left(), interno.top() + altura_topo + 2 * e, interno.width(),
                   interno.height() - altura_topo - 2 * e)
    if rotulo:
        p.setPen(c["borda"])
        p.drawText(QRectF(corpo.left(), corpo.top(), corpo.width(), altura_topo),
                   Qt.AlignLeft | Qt.AlignVCenter, rotulo)
        corpo.adjust(0, altura_topo + e, 0, 0)
    # o texto encolhe até caber
    tamanho = int(7.5 * e)
    while tamanho > 3 * e:
        fonte.setPixelSize(tamanho)
        caixa_ = QFontMetrics(fonte).boundingRect(corpo.toRect(), Qt.AlignCenter | Qt.TextWordWrap, texto)
        if caixa_.height() <= corpo.height() and caixa_.width() <= corpo.width():
            break
        tamanho -= max(1, e // 2)
    p.setFont(fonte)
    p.setPen(cor)
    p.drawText(corpo, Qt.AlignCenter | Qt.TextWordWrap, texto)
    p.restore()
