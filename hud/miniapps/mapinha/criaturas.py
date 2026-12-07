"""Os bichos da aventura em pixel art 16-bit, desenhados por código e guardados em cache.

  slime(tema, tipo, postura, dirx, flash)   gelatina com brilho especular, luz de dentro
                                             (borda de baixo-direita), olhos e boquinha;
                                             "slime", "slime_grande" (bolhas) e "rei_slime"
                                             (coroa e sobrancelha brava)
  lobo(tipo, postura, quadro, dirx, flash)   de lado: anda (4 quadros), agacha (aviso), investe
                                             esticado; "lobo_alfa" maior, escuro e com cicatriz
  morcego(tema, quadro, dirx, flash)         2 quadros de asa
  poca(tema, tipo)                           o slime derretido quando morre
Todos com contorno escuro (#1a1c2c), luz de cima-esquerda e 3–4 tons. flash=True devolve a
silhueta branca (o "piscou" do golpe).
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtGui import QImage

from hud.miniapps.mapinha import arte
from hud.miniapps.mapinha.arte import _canvas, _memo, bayer, contornar, cor, cores, espelhar, qimg

TINTA = cor(arte.COMUM["tinta"])
BRANCO = cor(arte.COMUM["branco"])
BRILHO = cor(arte.COMUM["brilho"])

# gelatina por bioma (escuro -> claro); os temas antigos usam as cores do bichinho de antes
SLIME_COR = {
    "campo": ["#5a1f33", "#a8304a", "#e0566a", "#ff9a9c"],
    "noite": ["#2c1850", "#5a3290", "#8a5ac8", "#c8a0f0"],
    "caverna": ["#123a2c", "#1f7a4e", "#3ec47a", "#a8f0b8"],
    "neve": ["#1f2f6e", "#3a5cb4", "#6896de", "#c8dcfa"],
    "deserto": ["#123a4a", "#1e6a7a", "#3aa0a8", "#9ae0d8"],
    "praia": ["#5a1f33", "#a8304a", "#e0566a", "#ff9a9c"],
    "cogumelos": ["#1a4a1a", "#3a8a2a", "#7ac84a", "#d0f88a"],
    "vulcao": ["#4a0e0a", "#9a2a10", "#e0602a", "#ffc070"],
    "ceu": ["#1f2f6e", "#3a5cb4", "#6896de", "#c8dcfa"],
    "pantano": ["#2c1850", "#5a3290", "#8a5ac8", "#c8a0f0"],
    "castelo": ["#123a2c", "#1f7a4e", "#3ec47a", "#a8f0b8"],
    "ultron": ["#1d1418", "#45343c", "#62505a", "#ff4a5c"],
}
_ESCALA = {"slime": 1.0, "slime_grande": 1.6, "rei_slime": 2.6}
LOBO_COR = {"lobo": ["#22243a", "#43486a", "#6e7598", "#a4accb", "#d8dcea"],
            "lobo_alfa": ["#140f1c", "#2e2638", "#4e4458", "#786e82", "#b4aab8"]}
OLHO_LOBO = {"lobo": "#ffd84a", "lobo_alfa": "#ff4a5c"}
MORCEGO_COR = ["#1e1430", "#3a2658", "#5e4288", "#8a6ab8"]


def _flash(img: np.ndarray) -> np.ndarray:
    out = img.copy()
    out[(img != 0) & (img != TINTA)] = BRANCO
    return out


def _fim(img: np.ndarray, dirx: int, flash: bool) -> QImage:
    if flash:
        img = _flash(img)
    if dirx < 0:
        img = espelhar(img)
    return qimg(img)


# ------------------------------------------------------------------ slimes
def slime(tema: str, tipo: str, postura: str, dirx: int, flash: bool = False) -> QImage:
    """postura: "chao" (amassado, preparando), "pulo" (esticado), "tonto"; o resto = normal."""
    pos = postura if postura in ("chao", "pulo", "tonto") else "normal"
    chave = ("slime", tema, tipo, pos, 1 if dirx >= 0 else -1, flash)
    return _memo(chave, lambda: _fim(_slime(tema, tipo, pos), dirx, flash))


def _slime(tema: str, tipo: str, pos: str) -> np.ndarray:
    pal = cores(SLIME_COR.get(tema, SLIME_COR["campo"]))
    k = _ESCALA.get(tipo, 1.0)
    rx, alt = 10.5 * k, 16 * k
    sx, sy = {"chao": (1.15, 0.84), "pulo": (0.86, 1.16)}.get(pos, (1.0, 1.0))
    rx, alt = rx * sx, alt * sy
    coroa = int(9 * k / 2.6) + 3 if tipo == "rei_slime" else 0
    w, h = int(rx * 2) + 6, int(alt) + 4 + coroa
    img = _canvas(h, w)
    cx = w / 2 - 0.5
    base = h - 2                                  # última linha do corpo
    ry = alt * 0.6
    cy = base - alt * 0.45
    bay = bayer(h, w)
    for y in range(h):
        for x in range(w):
            nx = (x - cx) / rx
            if y <= cy:
                ny = (y - cy) / (alt * 0.55)
            else:
                ny = (y - cy) / (base + 0.5 - cy)
                ny = ny ** 3                      # fundo achatado (gelatina assentada)
            d = nx * nx + ny * ny
            if d > 1.0 or y > base:
                continue
            nz = math.sqrt(max(0.0, 1 - min(1.0, (x - cx) ** 2 / rx ** 2 + ((y - cy) / ry) ** 2)))
            lum = -0.55 * nx - 0.62 * ((y - cy) / ry) + 0.58 * nz
            b = bay[y, x] * 0.14
            if lum > 0.48 - b:
                c = pal[3]
            elif lum > 0.12 - b:
                c = pal[2]
            else:
                c = pal[1]
            # luz de dentro: a borda de baixo-direita acende (gelatina)
            if nx > 0.35 and (y - cy) > 0 and d > 0.55 and d < 0.86:
                c = pal[2]
            img[y, x] = c
    # sombra no pé
    for x in range(w):
        if img[base, x] and abs(x - cx) < rx * 0.8:
            img[base, x] = pal[0] if (x - cx) > -rx * 0.4 else pal[1]
    # bolhas (o grande e o rei)
    if tipo != "slime":
        for bx_, by_, r in ((0.35, 0.15, 2.2), (-0.15, 0.4, 1.6), (0.5, -0.25, 1.2)):
            px, py = cx + bx_ * rx, cy + by_ * ry
            for y in range(int(py - r - 1), int(py + r + 2)):
                for x in range(int(px - r - 1), int(px + r + 2)):
                    if 0 <= y < h and 0 <= x < w and img[y, x] and (x - px) ** 2 + (y - py) ** 2 <= r * r:
                        img[y, x] = pal[3]
            if 0 <= int(py - r) < h and 0 <= int(px - r * 0.3) < w:
                img[int(py - r * 0.4), int(px - r * 0.4)] = BRILHO
    # brilho especular (cima-esquerda)
    hx, hy = int(cx - rx * 0.5), int(cy - ry * 0.42)
    tam = max(1, int(k * 1.4))
    for dy in range(tam + 1):
        for dx in range(tam * 2 - dy):
            if 0 <= hy + dy < h and 0 <= hx + dx < w and img[hy + dy, hx + dx]:
                img[hy + dy, hx + dx] = BRILHO
    if 0 <= hy + tam + 2 < h and img[hy + tam + 2, hx]:
        img[hy + tam + 2, hx] = BRILHO
    img = contornar(img, TINTA)
    # rosto (olhando para a direita)
    olho_h = max(3, int(4 * k * 0.8))
    oy = int(cy - ry * 0.08)
    for ox in (int(cx + rx * 0.12), int(cx + rx * 0.55)):
        if pos == "tonto":
            for j in range(-1, 2):
                img[oy + j, ox + j] = TINTA
                img[oy + j, ox - j] = TINTA
            continue
        larg = 2 if k < 2 else 3
        img[oy - olho_h // 2:oy + olho_h - olho_h // 2, ox:ox + larg] = TINTA
        img[oy - olho_h // 2, ox] = BRILHO
    if tipo == "rei_slime":                       # sobrancelhas bravas
        for i, ox in enumerate((int(cx + rx * 0.12), int(cx + rx * 0.55))):
            for j in range(4):
                yy = oy - olho_h // 2 - 3 + (j // 2 if i == 0 else (3 - j) // 2)
                img[yy, ox - 1 + j] = TINTA
    by = oy + olho_h - olho_h // 2 + max(1, int(k))
    bx = int(cx + rx * 0.33)
    if pos == "tonto":
        img[by:by + 2, bx:bx + 3] = TINTA
    else:
        img[by, bx - 1] = TINTA
        img[by + 1, bx:bx + 3] = TINTA
        img[by, bx + 3] = TINTA
    if coroa:                                     # coroinha dourada
        m = cores(arte.COMUM["moeda"])
        topo = int(base - alt) + 1
        larg = int(rx * 0.7)
        x0 = int(cx - larg / 2)
        for y in range(topo - coroa + 1, topo + 1):
            for x in range(x0, x0 + larg):
                f = (x - x0) / larg
                pico = abs(((f * 3) % 1) - 0.5) * 2         # 3 pontas
                if y >= topo - 2 or (topo - y) < coroa * (1 - pico):
                    img[y, x] = m[3] if f < 0.25 else (m[2] if f < 0.7 else m[1])
        img[topo - 1:topo + 1, x0:x0 + larg] = m[1]
        img[topo - 1, x0 + larg // 2] = cor("#d23c5a")
        sub = img[topo - coroa - 1:topo + 2, x0 - 1:x0 + larg + 1]
        sub[:] = contornar(sub, TINTA)
    return img


def poca(tema: str, tipo: str) -> QImage:
    """Slime derretido (some em meio segundo)."""
    def f():
        pal = cores(SLIME_COR.get(tema, SLIME_COR["campo"]))
        k = _ESCALA.get(tipo, 1.0)
        w, h = int(24 * k) + 4, 7
        img = _canvas(h, w)
        for y in range(2, 6):
            for x in range(1, w - 1):
                dx, dy = (x - w / 2) / (w / 2 - 1), (y - 4.5) / 2.6
                if dx * dx + dy * dy <= 1:
                    img[y, x] = pal[2] if y < 4 else pal[1]
        img[3, int(w * 0.3):int(w * 0.3) + 2] = BRILHO
        return qimg(contornar(img, TINTA))
    return _memo(("poca", tema, tipo), f)


# ------------------------------------------------------------------ lobo
def lobo(tipo: str, postura: str, quadro: int, dirx: int, flash: bool = False) -> QImage:
    q = quadro % 4 if postura == "andar" else (quadro % 2 if postura == "investir" else 0)
    chave = ("lobo", tipo, postura, q, 1 if dirx >= 0 else -1, flash)
    return _memo(chave, lambda: _fim(_lobo(tipo, postura, q), dirx, flash))


def _elipse(m, cx, cy, rx, ry):
    h, w = m.shape
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    m |= ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0


def _traco(m, x0, y0, x1, y1, g):
    n = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 1
    h, w = m.shape
    for k in range(n + 1):
        f = k / n
        x, y = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
        for dy in range(-int(g // 2), int(g - g // 2)):
            for dx in range(-int(g // 2), int(g - g // 2)):
                yy, xx = int(round(y + dy)), int(round(x + dx))
                if 0 <= yy < h and 0 <= xx < w:
                    m[yy, xx] = True


def _lobo(tipo: str, postura: str, q: int) -> np.ndarray:
    k = 1.6 if tipo == "lobo_alfa" else 1.0
    pal = cores(LOBO_COR[tipo])
    w, h = int(44 * k), int(30 * k)
    S = lambda v: v * k                                      # noqa: E731
    img = _canvas(h, w)
    corpo = np.zeros((h, w), bool)
    pernas = np.zeros((h, w), bool)
    baixo = 0.0
    estica = 0.0
    if postura == "agachar":
        baixo = 2.5
    elif postura == "investir":
        estica, baixo = 4.0, -0.5
    pe_y = S(28)
    by = S(15) + S(baixo)
    # corpo, peito, cabeça, focinho, orelha, rabo
    _elipse(corpo, S(19), by, S(11) + S(estica) * 0.6, S(6))
    _elipse(corpo, S(28) + S(estica), by - S(2) + S(baixo) * 0.3, S(6.5), S(6.5))
    hx, hy = S(33) + S(estica) * 1.3, by - S(7) + S(baixo) * 0.9
    _elipse(corpo, hx, hy, S(5.5), S(4.6))
    _elipse(corpo, hx + S(5), hy + S(1.8), S(4), S(2.4))
    orelha_t = 0 if postura != "investir" else S(2.5)
    ax, ay = hx - S(1.5) - orelha_t, hy - S(9.5) + (S(2) if postura == "investir" else 0)
    for j in range(int(hy - S(3) - ay) + 1):                 # orelha em triângulo
        f = j / max(1.0, hy - S(3) - ay)
        y = int(ay + j)
        a, b = int(ax - f * S(2.2)), int(ax + f * S(2.6))
        if 0 <= y < h:
            corpo[y, max(0, a):max(0, b) + 1] = True
    rabo_y = by - S(3)
    ponta = (S(2), rabo_y - S(5) - S(baixo)) if postura != "investir" else (S(1), rabo_y - S(1))
    _traco(corpo, S(9), rabo_y, ponta[0] + S(2), ponta[1] + S(2), S(4))
    _traco(corpo, ponta[0] + S(2), ponta[1] + S(2), ponta[0], ponta[1], S(3))
    # pernas: (x do quadril, fase); andar alterna, investir estica para frente e para trás
    quadris = ((S(11), 0), (S(15), 2), (S(25) + S(estica), 1), (S(29) + S(estica), 3))
    for xq, fase in quadris:
        topo = by + S(3)
        if postura == "andar":
            desl = (-S(2.5), 0, S(2.5), 0)[(q + fase) % 4]
            ergue = S(2) if (q + fase) % 4 == 1 else 0
        elif postura == "investir":
            desl = (S(4) if xq > S(20) else -S(4)) * (1 if q == 0 else 0.6)
            ergue = S(1.5)
        elif postura == "agachar":
            desl, ergue = (S(1.5) if xq > S(20) else -S(1)), 0
        else:
            desl, ergue = 0, 0
        _traco(pernas, xq, topo, xq + desl, pe_y - ergue, S(2.6))
        _traco(pernas, xq + desl, pe_y - ergue, xq + desl + S(1.6), pe_y - ergue, S(2))
    m = corpo | pernas
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    bay = bayer(h, w)
    v = 0.78 - (yy - (by - S(8))) / S(16) * 0.55 - (xx / w) * 0.18
    v = np.where(pernas & ~corpo, v - 0.22, v)
    q_ = arte.rampa(v, pal[1:4], bay, 0.4)
    img[m] = q_[m]
    # barriga e peito claros, costas escuras com tufos (pelo)
    barriga = corpo & (yy > by + S(2)) & (xx > S(12)) & (xx < S(30) + S(estica))
    img[barriga] = pal[3]
    peito = corpo & (((xx - (S(29) + S(estica))) / S(4)) ** 2 + ((yy - by - S(1)) / S(4)) ** 2 < 1)
    img[peito] = pal[4]
    costas = corpo & (yy < by - S(3.5)) & (xx > S(9)) & (xx < S(25)) & (bay < 0.55)
    img[costas & (yy > by - S(5.5))] = pal[1]
    if postura == "agachar":                                 # pelo eriçado nas costas
        for x in range(int(S(12)), int(S(26)), max(2, int(S(3)))):
            col = np.nonzero(corpo[:, x])[0]
            if len(col):
                y = col[0] - 1
                if 0 <= y < h:
                    img[y, x] = pal[2]
                    img[y - 1, x] = pal[1] if y - 1 >= 0 else 0
    img[int(by + S(5.5)):, :][pernas[int(by + S(5.5)):, :] & ~corpo[int(by + S(5.5)):, :]] = pal[1]
    img = contornar(img, TINTA)
    # olho, nariz, boca
    ex, ey = int(hx + S(1.5)), int(hy - S(1.2))
    olho = cor(OLHO_LOBO[tipo])
    img[ey:ey + max(1, int(S(1.6))), ex:ex + max(2, int(S(2)))] = olho
    img[ey, ex] = BRILHO if tipo == "lobo" else olho
    img[ey - 1, ex - 1:ex + int(S(2.5))] = TINTA                # sobrancelha
    nx_, ny_ = int(hx + S(8.6)), int(hy + S(0.6))
    if 0 <= nx_ < w:
        img[ny_:ny_ + max(1, int(S(1.5))), nx_ - 1:nx_ + 1] = TINTA
    if postura in ("investir", "agachar"):                    # dentinhos à mostra
        my = int(hy + S(3.5))
        img[my, int(hx + S(3)):int(hx + S(8))] = TINTA
        img[my - 1, int(hx + S(4)):int(hx + S(7)):2] = BRANCO
    if tipo == "lobo_alfa":                                    # cicatriz no olho
        for j in range(5):
            img[ey - 3 + j, ex + 3 - j // 2] = cor("#b4aab8")
    return img


# ------------------------------------------------------------------ morcego
def morcego(tema: str, quadro: int, dirx: int, flash: bool = False) -> QImage:
    chave = ("morcego", quadro % 2, 1 if dirx >= 0 else -1, flash)
    return _memo(chave, lambda: _fim(_morcego(quadro % 2), dirx, flash))


def _morcego(q: int) -> np.ndarray:
    pal = cores(MORCEGO_COR)
    w, h = 28, 18
    img = _canvas(h, w)
    m = np.zeros((h, w), bool)
    _elipse(m, 14, 10, 4, 4.5)
    asa = np.zeros((h, w), bool)
    for lado in (-1, 1):
        for j in range(10):
            x = 14 + lado * (4 + j)
            if q == 0:                                      # asas para cima
                y0, y1 = 9 - j * 0.7, 10 - j * 0.2 + (2 if j % 3 == 2 else 0)
            else:                                           # asas para baixo
                y0, y1 = 9 + j * 0.2, 11 + j * 0.6 - (2 if j % 3 == 2 else 0)
            for y in range(int(y0), int(y1) + 1):
                if 0 <= y < h and 0 <= x < w:
                    asa[y, x] = True
    for x in (11, 16):                                      # orelhas
        m[4:7, x:x + 2] = True
    img[asa] = pal[1]
    img[asa & (np.roll(asa, 1, 0) == 0)] = pal[2]
    yy, xx = np.mgrid[0:h, 0:w]
    corpo_v = np.where(xx < 14, pal[3], pal[2])
    img[m] = corpo_v[m]
    img = contornar(img, TINTA)
    img[9, 15:17] = cor("#ffd84a")
    img[9, 12:14] = cor("#ffd84a")
    img[12, 13:16] = TINTA
    img[13, 14] = BRANCO
    return img
