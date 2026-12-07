"""Os biomas da aventura do mapinha: deserto, praia, floresta de cogumelos gigantes, vulcão,
ilhas no céu, pântano e castelo. Mesmo jeito do arte.py: pixel art 16-bit desenhada por código
(numpy), luz de cima-esquerda, 2–4 tons por material com dither Bayer só na transição, contorno
escuro, paleta fechada por tema (arte.TEMAS) e TUDO pré-renderizado em cache.

  camada(tema, qual, rng)   as 3 camadas de parallax ("longe", "meio", "morro"), cíclicas em x
  fundo(tema, rng)          sprite grande atrás do terreno (cacto, palmeira, cogumelo gigante...)
  frente(tema, rng, q)      enfeite pequeno na frente (concha, junco, pedrinha com lava...)
  liquido(tema, larg, alt)  água/lodo/lava no fundo dos buracos (pintado na faixa da fase)
"""
from __future__ import annotations

import math
import random
from typing import Optional

import numpy as np

from hud.miniapps.mapinha import arte
from hud.miniapps.mapinha.arte import (W, H, _canvas, _memo, _rp, bayer, colar_ciclico,
                                       contornar, cor, cores, fbm1, fbm2, qimg, rampa, tufo)

TEMAS = arte.TEMAS


# ------------------------------------------------------------------ utilidades
def _sombreia(img, m, pal, bay, luz_x: float = 0.0, extra=0.0, duro=0.35):
    """Pinta a máscara m com a rampa pal, mais claro à esquerda (luz_x = coluna da divisa)."""
    hh, ww = m.shape
    xs = np.arange(ww, dtype=np.float32)[None, :]
    v = 0.7 - np.clip((xs - luz_x) / 18.0, -0.3, 0.6) + extra
    q = rampa(v, pal, bay, duro)
    img[m] = q[m]


def _perfil(img, topo, pal, y0, luz=None, faixas=0, haze=None, aro=None):
    """Preenche abaixo de topo[x] com a rampa (luz[x] > 0 = lado iluminado)."""
    hh = img.shape[0]
    yy = np.arange(hh, dtype=np.float32)[:, None]
    dentro = yy >= topo[None, :]
    bay = bayer(hh, W, 0, y0)
    desce = yy - topo[None, :]
    v = np.full((hh, W), 0.55, np.float32)
    if luz is not None:
        v = v + luz[None, :] * 0.35
    if faixas:
        v = v - ((desce // faixas) % 2 == 1) * 0.18
    v = v - np.clip(desce / hh, 0, 1) * 0.25
    q = rampa(v, pal, bay, 0.3)
    img[dentro] = q[dentro]
    if aro is not None:
        crista = dentro & (desce < 1.5)
        if luz is not None:
            crista &= luz[None, :] > 0
        img[crista] = aro
    if haze is not None:
        hz = cores(haze)
        frac = np.clip((yy - hh * 0.7) / (hh * 0.3), 0, 1) * np.ones((1, W))
        img[dentro & (frac > bay * 1.2 + 0.05)] = hz[0]
        img[dentro & (frac > bay * 1.2 + 0.55)] = hz[-1]
    return dentro


def _dunas(hh, n, hmin, hmax, semente):
    """Topo de dunas: subida suave à esquerda, crista e queda forte à direita (vento)."""
    rng = random.Random(semente)
    xs = np.arange(W, dtype=np.float32)
    topo = np.full(W, float(hh), np.float32)
    luz = np.zeros(W, np.float32)
    for _ in range(n):
        cx, alt = rng.uniform(0, W), rng.uniform(hmin, hmax)
        esq, dir_ = rng.uniform(90, 150), rng.uniform(30, 55)
        dx = (xs - cx + W / 2) % W - W / 2
        f = np.where(dx < 0, 1 - np.clip(-dx / esq, 0, 1), 1 - np.clip(dx / dir_, 0, 1))
        t = hh - alt * np.where(dx < 0, f ** 1.6, f ** 0.8)
        melhor = t < topo
        topo = np.where(melhor, t, topo)
        luz = np.where(melhor, np.where(dx < 0, 1.0, -1.0), luz)
    return topo, luz


# ------------------------------------------------------------------ camadas
def camada(tema: str, qual: str, rng: random.Random):
    f = {"deserto": _deserto, "praia": _praia, "cogumelos": _cogumelos, "vulcao": _vulcao,
         "ceu": _ceu, "pantano": _pantano, "castelo": _castelo}[tema]
    img, y0 = f(qual, rng)
    return qimg(img), y0


def _deserto(qual, rng):
    T = TEMAS["deserto"]
    if qual == "longe":                       # mesas de arenito ao longe, lilás de distância
        y0, hh = 150, 170
        img = np.zeros((hh, W), np.uint32)
        xs = np.arange(W, dtype=np.float32)
        topo = hh - 26 - (fbm1(W, 50, 3, 2) - 0.5) * 14
        luz = np.zeros(W, np.float32)
        for _ in range(5):
            cx, hw, ht = rng.uniform(0, W), rng.uniform(26, 70), rng.uniform(60, 110)
            dx = (xs - cx + W / 2) % W - W / 2
            t = hh - ht + np.maximum(0, np.abs(dx) - hw) * 2.6 + (fbm1(W, 6, int(cx), 2) - 0.5) * 3
            melhor = t < topo
            topo = np.where(melhor, t, topo)
            luz = np.where(melhor, np.where(dx < -hw * 0.4, 1.0, np.where(dx > hw * 0.6, -1.0, 0.2)), luz)
        _perfil(img, topo, _rp("deserto", "longe"), y0, luz, faixas=9,
                haze=[T["ceu"][-2], T["ceu"][-1]], aro=cor(T["longe"][2]))
        return img, y0
    if qual == "meio":                        # dunas com crista viva
        y0, hh = 230, 130
        img = np.zeros((hh, W), np.uint32)
        topo, luz = _dunas(hh, 7, 36, 78, 21)
        _perfil(img, topo, _rp("deserto", "meio"), y0, luz)
        return img, y0
    y0, hh = 262, 98                          # dunas de perto, cactos e pedras na crista
    img = np.zeros((hh, W), np.uint32)
    topo, luz = _dunas(hh, 6, 30, 70, 37)
    _perfil(img, topo, _rp("deserto", "morro")[1:], y0, luz)
    for _ in range(9):
        x = rng.randrange(W)
        s = cacto(rng.randrange(999), rng.randrange(18, 30), longe=True)
        colar_ciclico(img, s, x - s.shape[1] // 2, int(topo[x]) + 3 - s.shape[0])
    return img, y0


def _praia(qual, rng):
    mar = _rp("praia", "meio")
    if qual == "longe":                       # o mar até o horizonte e ilhotas com coqueiro
        y0, hh = 196, 164
        img = np.zeros((hh, W), np.uint32)
        hz = 30
        yy = np.arange(hh, dtype=np.float32)[:, None] * np.ones((1, W), np.float32)
        bay = bayer(hh, W, 0, y0)
        v = 0.85 - np.clip((yy - hz) / (hh - hz), 0, 1) * 0.75
        q = rampa(v, mar[:5], bay, 0.35)
        img[hz:] = q[hz:]
        # brilhos do sol no mar (riscos horizontais)
        for _ in range(140):
            y = rng.randrange(hz + 2, hh)
            x = rng.randrange(W)
            n = rng.randrange(2, 6 + (hh - y) // 12)
            img[y, np.arange(x, x + n) % W] = mar[4] if rng.random() < 0.6 else mar[5]
        img[hz, :] = mar[4]
        # ilhotas no horizonte
        xs = np.arange(W, dtype=np.float32)
        ilha = _rp("praia", "longe")
        for _ in range(3):
            cx, larg, alt = rng.uniform(0, W), rng.uniform(30, 70), rng.uniform(8, 18)
            dx = (xs - cx + W / 2) % W - W / 2
            t = hz - alt * np.sqrt(np.clip(1 - (dx / larg) ** 2, 0, 1))
            for x in np.nonzero(t < hz)[0]:
                y_ = int(t[x])
                img[y_:hz, x] = ilha[1] if dx[x] < larg * 0.2 else ilha[0]
                img[y_, x] = ilha[2] if dx[x] < 0 else ilha[1]
            for k in range(rng.randrange(1, 3)):           # coqueirinhos
                px = int(cx + rng.uniform(-larg * 0.4, larg * 0.4)) % W
                topo_i = int(t[px])
                for j in range(9):
                    img[topo_i - j, (px + j // 4) % W] = ilha[0]
                for a in (-3, -2, -1, 1, 2, 3):
                    img[topo_i - 9 + abs(a) // 2, (px + 2 + a) % W] = ilha[0]
        return img, y0
    if qual == "meio":                        # ondinhas mais perto
        y0, hh = 268, 92
        img = np.zeros((hh, W), np.uint32)
        for k in range(16):
            y = 6 + k * 5 + rng.randrange(-1, 2)
            x = rng.randrange(W)
            while x < W * 2:
                n = rng.randrange(8, 22)
                xx = np.arange(x, x + n) % W
                img[y, xx] = mar[5] if k < 6 else mar[4]
                img[min(hh - 1, y + 1), xx[1:-1]] = mar[3]
                x += n + rng.randrange(20, 70)
        return img, y0
    y0, hh = 230, 130                         # coqueiros no banco de areia
    img = np.zeros((hh, W), np.uint32)
    ar_ = _rp("praia", "areia")
    xs = np.arange(W, dtype=np.float32)
    topo = hh - 20 - (fbm1(W, 80, 9, 2) - 0.5) * 18
    for x in range(W):
        t = int(topo[x])
        img[t:, x] = ar_[2]
        img[t, x] = ar_[4]
        img[t + 1:t + 3, x] = ar_[3]
        img[hh - 6:, x] = mar[3]
        img[hh - 7, x] = mar[5] if (x // 3) % 4 else mar[4]
    for _ in range(5):
        x = rng.randrange(W)
        s = palmeira(rng.randrange(999), rng.randrange(60, 90), longe=True)
        colar_ciclico(img, s, x - s.shape[1] // 2, int(topo[x]) + 2 - s.shape[0])
    return img, y0


def _cogumelo_silhueta(img, x, base, alt, raio, cor_caule, cor_chapeu, cor_sombra, ponto=None,
                       rng=None):
    hh = img.shape[0]
    larg = max(3, raio // 5)
    for y in range(max(0, base - alt), min(hh, base)):
        f = (y - (base - alt)) / alt
        curva = int(math.sin(f * 2.2 + x) * 3)
        meia = larg + int(f * f * 4)
        xs = np.arange(x + curva - meia, x + curva + meia + 1) % W
        img[y, xs] = cor_caule
    cy = base - alt
    for dy in range(-int(raio * 0.62), int(raio * 0.18)):
        y = cy + dy
        if not 0 <= y < hh:
            continue
        f = dy / (raio * 0.62)
        meia = raio * math.sqrt(max(0.0, 1 - f * f)) if dy < 0 else raio * (1 - dy / (raio * 0.18) * 0.12)
        xs = np.arange(int(x - meia), int(x + meia) + 1) % W
        img[y, xs] = cor_sombra if dy >= 0 else cor_chapeu
    if ponto is not None and rng is not None:
        for _ in range(int(raio / 4)):
            a = rng.uniform(math.pi * 1.1, math.pi * 1.9)
            r = rng.uniform(0.2, 0.8) * raio
            px, py = int(x + math.cos(a) * r), int(cy + math.sin(a) * r * 0.55)
            if 0 <= py < hh:
                img[py, px % W] = ponto
                if raio > 30 and 0 <= py + 1 < hh:
                    img[py, (px + 1) % W] = ponto


def _cogumelos(qual, rng):
    T = TEMAS["cogumelos"]
    if qual == "longe":
        y0, hh = 110, 250
        img = np.zeros((hh, W), np.uint32)
        lg = _rp("cogumelos", "longe")
        brilho = cor(T["chapeu2"][2])
        for _ in range(7):
            x = rng.randrange(W)
            _cogumelo_silhueta(img, x, hh, rng.randrange(110, 190), rng.randrange(34, 64),
                               lg[0], lg[1], lg[0], brilho, rng)
        base = hh - 30 + (fbm1(W, 40, 5, 2) * 16).astype(int)
        for x in range(W):
            img[base[x]:, x] = lg[2]
        return img, y0
    if qual == "meio":
        y0, hh = 150, 210
        img = np.zeros((hh, W), np.uint32)
        md = _rp("cogumelos", "meio")
        ch = _rp("cogumelos", "chapeu")
        for k in range(5):
            x = int(k * W / 5 + rng.randrange(-30, 30))
            raio = rng.randrange(40, 66)
            alt = rng.randrange(90, 150)
            _cogumelo_silhueta(img, x, hh, alt, raio, md[1], ch[0], md[0], cor(T["chapeu"][2]), rng)
            # luz na beirada de cima do chapéu
            cy = hh - alt
            for dx in range(-raio + 4, int(raio * 0.2)):
                f = dx / raio
                y = int(cy - raio * 0.62 * math.sqrt(max(0, 1 - f * f)))
                if 0 <= y < hh:
                    img[y, (x + dx) % W] = ch[1]
        return img, y0
    y0, hh = 250, 110                          # mato baixo azul-esverdeado e cogumelinhos
    img = np.zeros((hh, W), np.uint32)
    pal = _rp("cogumelos", "morro")
    topo = 40 + (fbm1(W, 50, 13, 3) - 0.5) * 50
    pts = []
    for gy in range(0, hh, 9):
        for gx in range(0, W, 11):
            x = gx + rng.uniform(-4, 4)
            pts.append((topo[int(x) % W] + gy * 0.9, x, rng.uniform(6, 9)))
    pts.sort()
    for y, x, r in pts:
        extra = -np.clip((y - topo[int(x) % W]) / 90, 0, 1) * 0.55
        for dx in (-W, 0, W):
            tufo(img, x + dx, y, r, pal, extra=extra, duro=0.4)
    for _ in range(14):
        x = rng.randrange(W)
        s = cogumelo_gigante(rng.randrange(999), rng.randrange(14, 24), brilha=rng.random() < 0.5)
        colar_ciclico(img, s, x - s.shape[1] // 2, int(topo[x]) + rng.randrange(4, 20) - s.shape[0])
    return img, y0


def _vulcao(qual, rng):
    lava = _rp("vulcao", "lava")
    if qual == "longe":                        # o vulcão grande, rios de lava e a cratera acesa
        y0, hh = 70, 290
        img = np.zeros((hh, W), np.uint32)
        xs = np.arange(W, dtype=np.float32)
        topo = hh - 40 - (fbm1(W, 30, 4, 3) - 0.5) * 40
        luz = np.where(((xs // 80) % 2) == 0, 0.4, -0.4).astype(np.float32)
        cx = 330.0
        dx = (xs - cx + W / 2) % W - W / 2
        cone = hh - 220 + np.maximum(0, np.abs(dx) - 26) * 1.35 + (fbm1(W, 8, 7, 2) - 0.5) * 8
        melhor = cone < topo
        topo = np.where(melhor, cone, topo)
        luz = np.where(melhor, np.where(dx < 0, 1.0, -1.0), luz)
        dentro = _perfil(img, topo, _rp("vulcao", "longe"), y0, luz)
        # cratera acesa e rios de lava descendo
        for x in range(int(cx - 24), int(cx + 25)):
            t = int(topo[x % W])
            img[t, x % W] = lava[3]
            img[t + 1, x % W] = lava[2]
        for k in range(5):
            x = cx + rng.uniform(-18, 18)
            y = float(hh - 218)
            larg = 2
            while y < hh - 2:
                xi = int(x) % W
                if dentro[int(y), xi]:
                    img[int(y), xi] = lava[2] if larg > 1 else lava[1]
                    if larg > 1:
                        img[int(y), (xi + 1) % W] = lava[1]
                    if rng.random() < 0.05:
                        img[int(y), xi] = lava[3]
                y += 1
                x += (1.35 if x > cx else -1.35) * rng.uniform(0.3, 1.1) + rng.uniform(-0.4, 0.4)
                if rng.random() < 0.01:
                    larg = 1
        return img, y0
    if qual == "meio":                         # agulhas de rocha com a borda vermelha
        y0, hh = 200, 160
        img = arte._montanha("vulcao", y0, hh, arte._picos(rng, 12, 40, 110, 46),
                             _rp("vulcao", "meio"), None, 17, aro=lava[0])
        return img, y0
    y0, hh = 236, 124                          # pedras de basalto com rachaduras acesas
    img = np.zeros((hh, W), np.uint32)
    pal = _rp("vulcao", "morro")
    topo = (70 + (fbm1(W, 60, 8, 3) - 0.5) * 80).astype(np.float32)
    pts = []
    for gy in range(0, hh, 10):
        for gx in range(0, W, 13):
            x = gx + rng.uniform(-5, 5)
            pts.append((topo[int(x) % W] + gy * 0.9, x, rng.uniform(7, 12)))
    pts.sort()
    for y, x, r in pts:
        extra = -np.clip((y - topo[int(x) % W]) / 100, 0, 1) * 0.5
        for dx in (-W, 0, W):
            tufo(img, x + dx, y, r, pal, extra=extra, duro=0.3, achatar=0.8, aro=pal[0])
    m = img != 0
    racha = m & (np.abs(fbm2(hh, W, 18, 41, 2) - 0.5) < 0.01)
    img[racha] = lava[1]
    img[racha & (bayer(hh, W) < 0.3)] = lava[2]
    return img, y0


def _ilhota(img, cx, cy, larg, pal, grama, rng):
    """Ilha flutuante ao longe: topo de grama e pedra afinando para baixo, com cascatinha."""
    hh = img.shape[0]
    prof = larg * 0.9
    for dx in range(-larg, larg + 1):
        f = abs(dx) / larg
        y1 = int(cy + prof * (1 - f) ** 1.3)
        for y in range(cy, min(hh, y1)):
            img[y, (cx + dx) % W] = pal[1] if dx < larg * 0.25 else pal[0]
        img[cy, (cx + dx) % W] = grama
        img[cy + 1, (cx + dx) % W] = grama
        if cy - 1 >= 0 and abs(dx) < larg - 2 and rng.random() < 0.4:
            img[cy - 1, (cx + dx) % W] = grama
    if rng.random() < 0.6:                    # cascata
        x = cx + rng.randrange(-larg // 2, larg // 2)
        for y in range(cy, min(hh, cy + int(prof * 2.2))):
            img[y, x % W] = pal[2]


def _ceu(qual, rng):
    if qual == "longe":
        y0, hh = 40, 220
        img = np.zeros((hh, W), np.uint32)
        pal = _rp("ceu", "longe")
        for k in range(6):
            cx = int(k * W / 6 + rng.randrange(-30, 30))
            cy = rng.randrange(30, 170)
            _ilhota(img, cx, cy, rng.randrange(10, 28), pal, cor("#7fa8b8"), rng)
        return img, y0
    if qual == "meio":                         # mar de nuvens
        y0, hh = 220, 140
        img = np.zeros((hh, W), np.uint32)
        pal = _rp("ceu", "meio")
        topo = 50 + (fbm1(W, 70, 3, 3) - 0.5) * 50
        pts = []
        for gy in range(0, hh, 12):
            for gx in range(0, W, 16):
                x = gx + rng.uniform(-6, 6)
                pts.append((topo[int(x) % W] + gy, x, rng.uniform(11, 17)))
        pts.sort()
        for y, x, r in pts:
            extra = 0.15 - np.clip((y - topo[int(x) % W]) / 110, 0, 1) * 0.55
            for dx in (-W, 0, W):
                tufo(img, x + dx, y, r, pal, extra=extra, duro=0.5, achatar=0.8)
        return img, y0
    y0, hh = 290, 70                           # nuvens perto, bem claras
    img = np.zeros((hh, W), np.uint32)
    pal = _rp("ceu", "morro")
    for _ in range(26):
        x, y, r = rng.uniform(0, W), rng.uniform(26, 70), rng.uniform(12, 20)
        for dx in (-W, 0, W):
            tufo(img, x + dx, y, r, pal, extra=0.05, duro=0.5, achatar=0.75, aro=pal[0])
    return img, y0


def _arvore_seca(img, x, base, alt, cor_t, rng, musgo=None, grossura=3.0):
    """Árvore morta (silhueta) de galhos tortos; musgo pendurado opcional."""
    hh, ww = img.shape

    def galho(x0, y0, ang, comp, g):
        if comp < 4 or g < 0.6:
            return
        x1 = x0 + math.cos(ang) * comp
        y1 = y0 - math.sin(ang) * comp
        n = int(comp)
        for k in range(n):
            f = k / max(1, n)
            px = x0 + (x1 - x0) * f + math.sin(f * 4 + x0) * 1.2
            py = y0 + (y1 - y0) * f
            m = max(0, int(g * (1 - f * 0.4)) - 1)
            for dx in range(-m, m + 1):
                if 0 <= int(py) < hh:
                    img[int(py), int(px + dx) % ww] = cor_t
        if musgo is not None and comp < 22 and rng.random() < 0.6:
            for k in range(rng.randrange(4, 12)):
                if 0 <= int(y1) + k < hh:
                    img[int(y1) + k, int(x1) % ww] = musgo
        for _ in range(2 if comp > 10 else 1):
            galho(x1, y1, ang + rng.uniform(-0.8, 0.8), comp * rng.uniform(0.55, 0.75), g * 0.62)

    galho(x, base, math.pi / 2 + rng.uniform(-0.15, 0.15), alt * 0.55, grossura)


def _pantano(qual, rng):
    T = TEMAS["pantano"]
    if qual == "longe":
        y0, hh = 140, 220
        img = np.zeros((hh, W), np.uint32)
        lg = _rp("pantano", "longe")
        for _ in range(9):
            _arvore_seca(img, rng.randrange(W), hh - 30, rng.randrange(90, 170), lg[0], rng,
                         grossura=rng.uniform(2.5, 4))
        bay = bayer(hh, W, 0, y0)
        yy = np.arange(hh)[:, None] * np.ones((1, W))
        img[(yy > hh - 40) & (bay < (yy - (hh - 40)) / 40)] = lg[1]
        img[yy >= hh - 30] = lg[1]
        neb = (yy > hh - 70) & (yy < hh - 30) & (bay < 0.25) & (fbm2(hh, W, 30, 3, 2) > 0.55)
        img[neb] = lg[2]
        return img, y0
    if qual == "meio":
        y0, hh = 170, 190
        img = np.zeros((hh, W), np.uint32)
        md = _rp("pantano", "meio")
        musgo = cor(T["folha"][2])
        for k in range(5):
            _arvore_seca(img, int(k * W / 5 + rng.randrange(-30, 30)), hh - 18,
                         rng.randrange(110, 180), md[1], rng, musgo=musgo, grossura=4.5)
        for x in range(W):
            t = hh - 18 + int(3 * math.sin(x / 23))
            img[t:, x] = md[0]
            img[t, x] = md[2]
        return img, y0
    y0, hh = 280, 80                           # juncos e taboas na lama
    img = np.zeros((hh, W), np.uint32)
    pal = _rp("pantano", "morro")
    for x in range(W):
        t = hh - 14 + int(4 * math.sin(x / 31) + 2 * math.sin(x / 9))
        img[t:, x] = pal[1]
        img[t, x] = pal[3]
    for _ in range(70):
        x = rng.randrange(W)
        alt = rng.randrange(14, 40)
        curva = rng.uniform(-0.15, 0.15)
        for k in range(alt):
            img[hh - 12 - k, int(x + curva * k) % W] = pal[2] if k % 5 else pal[3]
        if rng.random() < 0.45:               # a "salsicha" da taboa
            xt = int(x + curva * alt) % W
            img[hh - 12 - alt - 6:hh - 12 - alt, xt] = cor(T["casca"][3])
            img[hh - 12 - alt - 6:hh - 12 - alt, (xt + 1) % W] = cor(T["casca"][2])
    return img, y0


def _castelo(qual, rng):
    if qual == "longe":                        # paredão de pedra com janelas em arco
        y0, hh = 0, H
        lg = _rp("castelo", "longe")
        bay = bayer(hh, W)
        yy = np.arange(hh)[:, None] * np.ones((1, W), np.int32)
        xs = np.arange(W)[None, :] * np.ones((hh, 1), np.int32)
        fiada = yy // 14
        bx = (xs + (fiada % 2) * 14) // 28
        hsh = ((bx * 7919 + fiada * 104729) % 997) / 997.0
        v = 0.45 + (hsh - 0.5) * 0.45 - (yy / hh) * 0.25
        img = rampa(v, lg, bay, 0.3)
        junta = ((yy % 14) == 0) | (((xs + (fiada % 2) * 14) % 28) == 0)
        img[junta] = lg[0]
        jan = _rp("castelo", "janela")
        for k in range(3):
            cx = int(k * W / 3 + 100)
            topo, base, meia = 60, 180, 18
            for y in range(topo - meia, base):
                if y < topo:
                    m = int(math.sqrt(max(0, meia * meia - (topo - y) ** 2)))
                else:
                    m = meia
                for x in range(cx - m - 3, cx + m + 4):
                    img[y, x % W] = lg[3]                       # moldura
                for x in range(cx - m, cx + m + 1):
                    f = (y - topo + meia) / (base - topo + meia)
                    img[y, x % W] = jan[0] if f < 0.4 else jan[1]
            img[topo - meia:base, cx] = lg[0]                   # caixilho
            img[120, cx - meia:cx + meia + 1] = lg[0]
            img[topo - 6, cx - 10:cx - 7] = jan[3]              # estrelinha
            for y in range(base, base + 6):                     # parapeito
                img[y, cx - meia - 6:cx + meia + 7] = lg[3] if y == base else lg[2]
            for x in range(cx - meia, cx + meia + 1):           # luz da lua no chão
                for y in range(base + 6, min(hh, base + 60)):
                    if bay[y, x % W] < 0.18 * (1 - (y - base) / 60):
                        img[y, x % W] = jan[1]
        return img, y0
    if qual == "meio":                         # colunas e estandartes
        y0, hh = 0, H
        img = np.zeros((hh, W), np.uint32)
        md = _rp("castelo", "meio")
        est = _rp("castelo", "estandarte")
        bay = bayer(hh, W)
        for k in range(3):
            cx = int(k * W / 3 + 210)
            larg = 22
            for x in range(cx - larg // 2, cx + larg // 2 + 1):
                u = (x - cx + larg / 2) / larg
                q = rampa(np.full(hh, 0.9 - u * 0.8, np.float32), md, bay[:, x % W], 0.3)
                img[:, x % W] = q
                if (x - cx) % 5 == 0:
                    img[:, x % W] = md[0]                      # caneluras
            for yy_, h in ((0, 10), (hh - 14, 14)):              # capitel e base
                img[yy_:yy_ + h, (np.arange(cx - larg // 2 - 4, cx + larg // 2 + 5)) % W] = md[2]
                img[yy_ + (h - 1 if yy_ == 0 else 0), (np.arange(cx - larg // 2 - 4, cx + larg // 2 + 5)) % W] = md[3]
            # estandarte pendurado ao lado da coluna
            ex = cx + 52
            for y in range(40, 150):
                f = (y - 40) / 110
                meia = 13 if y < 136 else int(13 * (150 - y) / 14)
                for x in range(ex - meia, ex + meia + 1):
                    u = (x - ex + meia) / max(1, 2 * meia)
                    img[y, x % W] = est[2] if u < 0.25 else (est[1] if u < 0.8 else est[0])
            for y in range(70, 100):                            # emblema dourado
                for x in range(ex - 5, ex + 6):
                    if abs(x - ex) + abs(y - 85) < 9:
                        img[y, x % W] = est[3] if abs(x - ex) + abs(y - 85) > 5 else est[1]
            img[38:41, (np.arange(ex - 16, ex + 17)) % W] = md[3]   # varão
        return contornar(img, cor("#08070e")), y0
    y0, hh = 300, 60                           # balaustrada baixa na frente da parede
    img = np.zeros((hh, W), np.uint32)
    pal = _rp("castelo", "morro")
    img[10:16, :] = pal[3]
    img[10, :] = pal[4]
    img[15, :] = pal[1]
    for x in range(0, W, 14):
        for y in range(16, hh):
            f = (y - 16) / (hh - 16)
            meia = 3 + int(2 * math.sin(f * math.pi))
            img[y, (np.arange(x - meia, x + meia + 1)) % W] = pal[2]
            img[y, (x - meia) % W] = pal[3]
            img[y, (x + meia) % W] = pal[0]
    return img, y0


# ------------------------------------------------------------------ sprites de enfeite
def cacto(semente: int, alt: int, longe: bool = False) -> np.ndarray:
    """Cacto (saguaro): tronco redondo com gomos, 1–2 braços, espinhos."""
    alt = max(14, alt // 4 * 4)
    semente %= 5

    def f():
        rng = random.Random(semente)
        folha = _rp("deserto", "folha")
        if longe:
            folha = cores(TEMAS["deserto"]["morro"][:2] + TEMAS["deserto"]["morro"][:4])
        larg = max(5, alt // 6) | 1
        w, h = larg * 4 + 4, alt + 2
        img = _canvas(h, w)
        cx = w // 2
        bay = bayer(h, w)

        def tronco(x0, y0, y1, meia):
            for y in range(y0, y1):
                for x in range(x0 - meia, x0 + meia + 1):
                    if 0 <= x < w and 0 <= y < h:
                        u = (x - x0 + meia) / (2 * meia + 1)
                        v = 0.95 - u * 0.85
                        if (x - x0) % 2 == 0 and abs(x - x0) < meia:
                            v -= 0.18                               # gomos
                        img[y, x] = rampa(np.array([v]), folha[1:], bay[y:y + 1, x], 0.4)[0]
            for k in range(meia + 1):                                # ponta arredondada
                for x in range(x0 - meia + k, x0 + meia - k + 1):
                    if 0 <= y0 - 1 - k // 2 < h and 0 <= x < w and k > 0:
                        img[y0 - k // 2, x] = img[y0 + 1, x]

        meia = larg // 2
        tronco(cx, 2, h - 1, meia)
        for lado in ([-1, 1] if rng.random() < 0.6 else [rng.choice((-1, 1))]):
            yb = rng.randrange(alt // 3, alt * 2 // 3)
            ax = cx + lado * (meia + max(3, larg // 2 + 1))
            braco = max(2, meia - 1)
            for x in range(min(cx, ax), max(cx, ax) + 1):           # cotovelo
                for y in range(yb, yb + braco + 1):
                    img[y, x] = folha[2]
            tronco(ax, yb - rng.randrange(alt // 5, alt // 3), yb + braco, braco)
        if not longe:
            for _ in range(alt // 3):
                y, x = rng.randrange(3, h - 3), rng.randrange(0, w)
                if img[y, x]:
                    img[y, x] = cor("#f2e6b8")
            if rng.random() < 0.5:                                    # florzinha no topo
                img[1, cx - 1:cx + 2] = cor(TEMAS["deserto"]["flores"][0])
            return contornar(img, folha[0])
        return img
    return _memo(("cacto", semente, alt, longe), f)


def palmeira(semente: int, alt: int, longe: bool = False) -> np.ndarray:
    """Coqueiro: tronco curvo em anéis, folhas compridas caindo, cocos."""
    alt = max(40, alt // 6 * 6)
    semente %= 4

    def f():
        rng = random.Random(semente)
        T = TEMAS["praia"]
        casca = _rp("praia", "casca")
        folha = _rp("praia", "folha")
        if longe:
            casca = cores([T["morro"][0]] * 5)
            folha = cores([T["morro"][0], T["morro"][1], T["morro"][1], T["morro"][2], T["morro"][2], T["morro"][2]])
        w, h = alt + 10, alt + 4
        img = _canvas(h, w)
        lado = rng.choice((-1, 1))
        topo_x, topo_y = w // 2, 12
        base_x = w // 2 - lado * alt // 5
        pts = []
        for k in range(alt - 12):
            f_ = k / (alt - 12)
            x = base_x + (topo_x - base_x) * (f_ ** 1.8)
            y = h - 2 - k
            pts.append((x, y))
            meia = 3 - int(f_ * 1.5)
            for dx in range(-meia, meia + 1):
                u = (dx + meia) / (2 * meia + 1)
                img[int(y), int(x + dx)] = casca[3] if u < 0.35 else (casca[2] if u < 0.75 else casca[1])
            if k % 4 == 0:
                img[int(y), int(x - meia):int(x + meia) + 1] = casca[1]
        # folhas: arcos que saem do topo e caem
        for k in range(7):
            ang = math.pi * (0.08 + 0.84 * k / 6) + rng.uniform(-0.08, 0.08)
            comp = alt * rng.uniform(0.38, 0.5)
            for s in range(int(comp)):
                f_ = s / comp
                x = topo_x + math.cos(ang) * s
                y = topo_y - math.sin(ang) * s * 0.55 + (f_ ** 2) * comp * 0.65
                xi, yi = int(x), int(y)
                if 0 <= yi < h - 1 and 0 <= xi < w:
                    img[yi, xi] = folha[4] if f_ < 0.5 else folha[3]
                    img[yi + 1, xi] = folha[2]
                    if s % 3 == 0 and f_ > 0.15:                      # folíolos
                        for j in range(1, 4):
                            yy = yi + j
                            if yy < h:
                                img[yy, xi] = folha[2] if j < 3 else folha[1]
        if not longe:
            for dx in (-2, 1):
                img[topo_y + 1:topo_y + 4, topo_x + dx:topo_x + dx + 3] = casca[2]
                img[topo_y + 1, topo_x + dx] = casca[4]
            return contornar(img, folha[0])
        return img
    return _memo(("palmeira", semente, alt, longe), f)


def cogumelo_gigante(semente: int, alt: int, brilha: bool = False) -> np.ndarray:
    """Cogumelo grande: caule claro, chapéu redondo sombreado com pintas (ou que brilha)."""
    alt = max(12, alt // 4 * 4)
    semente %= 5

    def f():
        rng = random.Random(semente)
        T = TEMAS["cogumelos"]
        ch = _rp("cogumelos", "chapeu2" if brilha else "chapeu")
        casca = _rp("cogumelos", "casca")
        raio = alt * 0.45
        w, h = int(raio * 2) + 6, alt + 2
        img = _canvas(h, w)
        cx = w / 2 - 0.5
        cy = int(raio * 0.7) + 1
        # caule
        meia = max(2, int(raio * 0.25))
        for y in range(cy, h - 1):
            f_ = (y - cy) / max(1, h - cy)
            m = meia + int(f_ * f_ * 2)
            for x in range(int(cx - m), int(cx + m) + 1):
                u = (x - cx + m) / (2 * m + 1)
                img[y, x] = casca[4] if u < 0.3 else (casca[3] if u < 0.7 else casca[2])
        # chapéu (meia esfera achatada) e lamelas
        m, lum = arte.esfera(raio, 0.62)
        hh_, ww_ = m.shape
        x0, y0 = int(round(cx)) - ww_ // 2, cy - hh_ // 2
        q = rampa(lum, ch[:4], bayer(hh_, ww_), 0.45)
        for yy in range(hh_):
            for xx in range(ww_):
                if m[yy, xx] and yy <= hh_ // 2 + 1:
                    py, px = y0 + yy, x0 + xx
                    if 0 <= py < h and 0 <= px < w:
                        img[py, px] = q[yy, xx]
        for x in range(int(cx - raio) + 2, int(cx + raio) - 1):
            if 0 <= cy + 1 < h:
                img[cy + 1, x] = ch[0]
        for _ in range(int(raio)):
            a = rng.uniform(math.pi * 1.05, math.pi * 1.95)
            r = rng.uniform(0.25, 0.8) * raio
            px, py = int(cx + math.cos(a) * r), int(cy + math.sin(a) * r * 0.62)
            if 0 <= py < h and 0 <= px < w and img[py, px]:
                img[py, px] = ch[4]
                if raio > 8 and px + 1 < w and img[py, px + 1]:
                    img[py, px + 1] = ch[4] if not brilha else ch[3]
        return contornar(img, cor(T["terra"][0]))
    return _memo(("cogumelo_gigante", semente, alt, brilha), f)


def arvore_morta(tema: str, semente: int, alt: int) -> np.ndarray:
    alt = max(30, alt // 8 * 8)
    semente %= 4

    def f():
        rng = random.Random(semente)
        casca = _rp(tema, "casca")
        w, h = alt + 10, alt + 2
        img = _canvas(h, w)
        tmp = _canvas(h, w)
        musgo = cor(TEMAS[tema]["folha"][3]) if tema == "pantano" else None
        _arvore_seca(tmp, w // 2, h - 1, alt * 1.05, casca[2], rng, musgo=musgo, grossura=4.5)
        img[:] = tmp
        # luz do lado esquerdo de cada galho
        esq = (tmp == casca[2]) & (np.roll(tmp, 1, axis=1) == 0)
        img[esq] = casca[3]
        dir_ = (tmp == casca[2]) & (np.roll(tmp, -1, axis=1) == 0)
        img[dir_] = casca[1]
        return contornar(img, casca[0])
    return _memo(("arvore_morta", tema, semente, alt), f)


def junco(semente: int) -> np.ndarray:
    def f():
        rng = random.Random(semente)
        T = TEMAS["pantano"]
        folha = _rp("pantano", "folha")
        img = _canvas(26, 12)
        for k in range(rng.randrange(3, 5)):
            x = rng.randrange(2, 10)
            alt = rng.randrange(10, 24)
            for j in range(alt):
                img[25 - j, x] = folha[3] if j % 4 else folha[4]
            if rng.random() < 0.6:
                img[25 - alt - 4:25 - alt, x] = cor(T["casca"][3])
        return contornar(img, folha[0])
    return _memo(("junco", semente % 4), f)


def concha(semente: int) -> np.ndarray:
    def f():
        img = _canvas(8, 10)
        if semente % 2:                          # estrela-do-mar
            c = cores(["#a8304a", "#e0566a", "#ff9a9c"])
            for dx, dy in ((0, -3), (-3, -1), (3, -1), (-2, 2), (2, 2)):
                for k in range(3):
                    img[4 + dy * k // 3, 5 + dx * k // 3] = c[1]
            img[4, 5] = c[2]
            img[3, 4] = c[2]
        else:                                    # conchinha em leque
            c = cores(["#c48a6a", "#f2c4a4", "#fff0e0"])
            for y in range(2, 7):
                m = (y - 1)
                for x in range(5 - m, 5 + m):
                    img[y, x] = c[1] if (x - 5) % 2 else c[2]
            img[6, 4:7] = c[0]
        return contornar(img, cor("#5a3a2a"))
    return _memo(("concha", semente % 4), f)


def pedra_lava(semente: int) -> np.ndarray:
    def f():
        s = arte.pedrinha("vulcao", semente, 10).copy()
        lv = _rp("vulcao", "lava")
        h, w = s.shape
        rng = random.Random(semente)
        x = rng.randrange(3, w - 3)
        for y in range(2, h - 1):
            if s[y, x]:
                s[y, x] = lv[2] if y % 2 else lv[3]
            x += rng.choice((-1, 0, 1))
            x = max(1, min(w - 2, x))
        return s
    return _memo(("pedra_lava", semente % 6), f)


def obsidiana(semente: int, alt: int) -> np.ndarray:
    """Agulha de obsidiana com uma rachadura de lava acesa na base (vulcão)."""
    alt = max(16, alt // 4 * 4)
    semente %= 4

    def f():
        rng = random.Random(semente)
        pd = _rp("vulcao", "pedra")
        lv = _rp("vulcao", "lava")
        larg = int(alt * 0.42) | 1
        w, h = larg + 10, alt + 1
        img = _canvas(h, w)
        arte._espeto(img, 5, alt, larg, alt, pd[1:], bayer(h, w), para_baixo=False)
        x = 5 + larg // 2 + rng.randrange(-1, 2)
        for y in range(alt - 1, alt - alt // 3, -1):
            if img[y, x]:
                img[y, x] = lv[2] if y % 3 else lv[3]
            x += rng.choice((-1, 0, 1))
        return contornar(img, pd[0])
    return _memo(("obsidiana", semente, alt), f)


def estandarte() -> np.ndarray:
    def f():
        est = _rp("castelo", "estandarte")
        pd = _rp("castelo", "pedra")
        img = _canvas(44, 18)
        img[2:44, 2] = pd[3]
        img[2:44, 3] = pd[1]
        img[1, 1:5] = est[3]
        for y in range(5, 30):
            meia = 6 if y < 25 else 30 - y
            for x in range(9 - meia + 2, 9 + meia + 2):
                u = (x - 5) / 12
                img[y, x] = est[2] if u < 0.3 else est[1]
        img[4, 4:17] = pd[3]
        img[12:18, 10:13] = est[3]
        img[14, 9:14] = est[3]
        return contornar(img, cor("#08070e"))
    return _memo(("estandarte",), f)


def barril() -> np.ndarray:
    def f():
        casca = _rp("castelo", "casca")
        pd = _rp("castelo", "pedra")
        img = _canvas(16, 14)
        for y in range(1, 15):
            bojo = int(1.5 * math.sin(math.pi * y / 15))
            for x in range(2 - bojo, 12 + bojo):
                u = (x + 1) / 14
                img[y, x] = casca[4] if u < 0.3 else (casca[3] if u < 0.7 else casca[2])
            if y in (3, 12):
                img[y, 1 - bojo:13 + bojo] = pd[2]
        img[1, 3:11] = casca[3]
        return contornar(img, casca[0])
    return _memo(("barril",), f)


# ------------------------------------------------------------------ escolha por bioma
def fundo(tema: str, rng: random.Random) -> Optional[np.ndarray]:
    """Sprite grande atrás do terreno (a fase chama de tempos em tempos)."""
    q = rng.random()
    if tema == "deserto":
        return cacto(rng.randrange(99), rng.randrange(34, 60)) if q < 0.75 else \
            arte.pedrinha("deserto", rng.randrange(6), 22)
    if tema == "praia":
        return palmeira(rng.randrange(99), rng.randrange(70, 104))
    if tema == "cogumelos":
        return cogumelo_gigante(rng.randrange(99), rng.randrange(40, 96), brilha=q < 0.35)
    if tema == "vulcao":
        return arvore_morta("vulcao", rng.randrange(99), rng.randrange(40, 70)) if q < 0.5 else \
            obsidiana(rng.randrange(99), rng.randrange(30, 56))
    if tema == "ceu":
        return arte.arvore("campo", rng.randrange(4), 0.8) if q < 0.5 else \
            arte.pinheiro(rng.randrange(44, 70), "campo", rng.randrange(6))
    if tema == "pantano":
        return arvore_morta("pantano", rng.randrange(99), rng.randrange(56, 96))
    if tema == "castelo":
        return estandarte() if q < 0.6 else None
    return None


def frente(tema: str, rng: random.Random, q: float) -> Optional[np.ndarray]:
    """Enfeite pequeno na frente do terreno (None = nada nesta coluna)."""
    if tema == "deserto":
        if q < 0.08:
            return cacto(rng.randrange(99), 16)
        if q < 0.16:
            return arte.pedrinha("deserto", rng.randrange(6), 8)
    elif tema == "praia":
        if q < 0.1:
            return concha(rng.randrange(4))
        if q < 0.16:
            return arte.pedrinha("praia", rng.randrange(6), 8)
    elif tema == "cogumelos":
        if q < 0.14:
            return cogumelo_gigante(rng.randrange(99), rng.randrange(12, 20), brilha=q < 0.06)
        if q < 0.3:
            return arte.flor("cogumelos", rng.randrange(4))
    elif tema == "vulcao":
        if q < 0.12:
            return pedra_lava(rng.randrange(6))
    elif tema == "ceu":
        if q < 0.32:
            return arte.flor("ceu", rng.randrange(4))
        if q < 0.36:
            return arte.arbusto("ceu", rng.randrange(3))
    elif tema == "pantano":
        if q < 0.22:
            return junco(rng.randrange(4))
        if q < 0.28:
            return arte.cogumelo("pantano", rng.random() < 0.4)
    elif tema == "castelo":
        if q < 0.06:
            return barril()
    return None


def liquido(tema: str, larg: int, alt: int) -> Optional[np.ndarray]:
    """O que tem no fundo do buraco (água, lodo, lava), larg x alt px de tela."""
    qual = {"praia": "agua", "pantano": "lodo", "vulcao": "lava"}.get(tema)
    if qual is None:
        return None
    pal = _rp(tema, qual)
    img = np.zeros((alt, larg), np.uint32)
    bay = bayer(alt, larg)
    yy = np.arange(alt, dtype=np.float32)[:, None] * np.ones((1, larg), np.float32)
    v = 0.75 - yy / alt * 0.8 if qual != "lava" else 0.55 + (fbm2(alt, larg, 8, larg, 2, False) - 0.5) * 0.9
    img[:] = rampa(v, pal[:4], bay, 0.5)
    img[0, :] = pal[4]
    img[1, ::3] = pal[3]
    return img
