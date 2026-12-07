"""Desenho do joguinho de plataforma em pixel art 16-bit (quadro de 640x360, mundo de 320x180).

Leve de propósito (tudo que é caro sai do arte.py, pré-renderizado e em cache):
  - céu (opaco) e 4 camadas de parallax por tema: nuvens, montanhas longe, montanhas perto,
    morros/floresta (cada uma é uma faixa de 640 px que se repete);
  - a fase inteira é pintada UMA vez numa faixa (QImage) quando ela começa: terreno com grama,
    terra em camadas, quinas redondas, ilhas de pedra com cipós, espinhos, árvores, flores,
    cogumelos, cristais, tochas... A cada quadro só se copia o pedaço que está na câmera;
  - moedas, bichos, plataformas móveis, bandeira, checkpoint, chamas: sprites em cache, só
    desenhados se estão na tela; a gotinha vem do cena.py (corpo em cache + rosto).
O Tamagotchi continua no canto de cima (cena._painel) e o placar do jogo fica no meio, em cima.

A aventura (fase.MUNDOS): biomas novos (biomas.py) com parallax, terreno e enfeites próprios,
água/lodo/lava no fundo dos buracos, molas, slimes/lobos/morcegos (criaturas.py), o mini-chefe
com barra de vida e o portão da arena, a espadinha com o rastro do golpe e as partículas
(poeira do pulo, faíscas, gosma) do itens.py. Tudo em cache; por quadro só cópias.

No modo estudo (jogo.estudo) o tema é "ultron" (preto e vermelho, gotinha vermelha e séria,
brasas subindo) e o placar mostra o estudo: acertos, erros e sequência, e quem está jogando.
A questão de múltipla escolha é desenhada por cima, em alta resolução (cena_questao.py).
"""
from __future__ import annotations

import bisect
import math
import random
from typing import Optional

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter

from hud.miniapps.mapinha import arte, biomas, cena, criaturas, itens
from hud.miniapps.mapinha import fase as fase_mod
from hud.miniapps.mapinha.fase import BIOMAS, ESPINHO, LINHAS, SOLIDO, TILE, Fase

E = arte.ESC
LARGURA, ALTURA = 320, 180          # mundo (a física)
TELA_W, TELA_H = arte.W, arte.H     # quadro (640x360)
ALTURA_MUNDO = LINHAS * TILE
T = TILE * E                        # tile na tela (16 px)

_EXTRA = {"corpo": "#f4f4f4", "contorno": "#1a1c2c", "tinta": "#1a1c2c", "painel": "#1a1c2c",
          "painel2": "#262b4a", "borda": "#f4f4f4", "borda2": "#8a92a8", "texto": "#f4f4f4",
          "destaque": "#ffc94a"}
PALETAS = {nome: {**arte.paleta(nome), **{k: QColor(v) for k, v in _EXTRA.items()}}
           for nome in fase_mod.TODOS_TEMAS}
PALETAS["ultron"] = dict(cena.PALETAS["ultron"])           # gotinha vermelha, HUD vermelho
NOME_TEMA = {"campo": "CAMPO", "noite": "NOITE", "caverna": "CAVERNA", "neve": "NEVE",
             "ultron": "MODO ULTRON", "deserto": "DESERTO", "praia": "PRAIA",
             "cogumelos": "FLORESTA DE COGUMELOS", "vulcao": "VULCAO", "ceu": "ILHAS NO CEU",
             "pantano": "PANTANO", "castelo": "CASTELO"}
NOME_CHEFE = {"rei_slime": "REI SLIME", "lobo_alfa": "LOBO ALFA"}
_SLIMES = ("slime", "slime_grande", "rei_slime")
_LOBOS = ("lobo", "lobo_alfa")
VERDE = QColor("#62d36a")
_CORES: dict = {}


def _QC(h: str) -> QColor:
    q = _CORES.get(h)
    if q is None:
        q = _CORES[h] = QColor(h)
    return q

# (fator de parallax) das camadas, de trás para frente
_PARALLAX = (("longe", 0.12), ("meio", 0.25), ("morro", 0.45))


# ------------------------------------------------------------------ a faixa da fase
def _mascaras(f: Fase):
    """Máscaras (em px de tela) do que é sólido e do que é ilha flutuante, com quinas
    redondas e a barriguinha de pedra embaixo das ilhas."""
    til = np.array([list(t) for t in f.tiles], np.uint8).T          # (LINHAS, colunas)
    sol_t = til == SOLIDO
    chao = np.array([c if c is not None else LINHAS for c in f.chao])
    flu_t = sol_t & (np.arange(LINHAS)[:, None] < chao[None, :])
    sol = np.repeat(np.repeat(sol_t, T, 0), T, 1)
    flu = np.repeat(np.repeat(flu_t, T, 0), T, 1)
    n_l, n_c = sol_t.shape

    def ar(l, c):
        if c < 0 or c >= n_c:
            return False                         # paredes invisíveis nas pontas
        if l < 0:
            return True
        if l >= n_l:
            return False
        return not sol_t[l, c]

    R = 5
    yy, xx = np.mgrid[0:R, 0:R]
    canto = (R - xx - 0.5) ** 2 + (R - yy - 0.5) ** 2 > R * R    # canto de cima-esquerda
    ls, cs = np.nonzero(sol_t)
    for l, c in zip(ls, cs):
        y0, x0 = l * T, c * T
        cima, baixo = ar(l - 1, c), ar(l + 1, c)
        esq, dir_ = ar(l, c - 1), ar(l, c + 1)
        if cima and esq:
            sol[y0:y0 + R, x0:x0 + R] &= ~canto
        if cima and dir_:
            sol[y0:y0 + R, x0 + T - R:x0 + T] &= ~canto[:, ::-1]
        if baixo and esq and flu_t[l, c]:
            sol[y0 + T - R:y0 + T, x0:x0 + R] &= ~canto[::-1, :]
        if baixo and dir_ and flu_t[l, c]:
            sol[y0 + T - R:y0 + T, x0 + T - R:x0 + T] &= ~canto[::-1, ::-1]
    # barriguinha embaixo de cada trecho de ilha (só enfeite: a colisão é o tile)
    rng = random.Random(f.numero * 7 + 1)
    for l in range(n_l):
        c = 0
        while c < n_c:
            if flu_t[l, c] and (l + 1 >= n_l or not sol_t[l + 1, c]):
                c0 = c
                while c < n_c and flu_t[l, c] and (l + 1 >= n_l or not sol_t[l + 1, c]):
                    c += 1
                x0, x1 = c0 * T + 2, c * T - 2
                yb = (l + 1) * T
                prof = rng.randint(5, 8)
                for x in range(x0, x1):
                    fx = (x - x0) / max(1, x1 - x0 - 1)
                    d = int(prof * math.sin(math.pi * fx) ** 0.7 + rng.uniform(-0.6, 0.6))
                    if d > 0 and yb + d <= sol.shape[0]:
                        sol[yb:yb + d, x] = True
                        flu[yb:yb + d, x] = True
            else:
                c += 1
    return sol, flu, sol_t


def _faixa(f: Fase):
    """Pinta a fase inteira uma vez. Devolve (QImage ARGB, tochas [(x, y) de tela])."""
    tema = f.tema
    rng = random.Random(f.numero * 131 + 5)
    sol, flu, sol_t = _mascaras(f)
    hh, ww = sol.shape
    # não põe lâmina de grama embaixo de espinho
    esp_t = np.array([list(t) for t in f.tiles], np.uint8).T == ESPINHO
    abaixo_esp = np.zeros_like(esp_t)
    abaixo_esp[1:, :] = esp_t[:-1, :]
    seguro = ~np.repeat(np.repeat(abaixo_esp, T, 0), T, 1)
    fundo = np.zeros((hh, ww), np.uint32)
    chao = f.chao
    tochas = []
    # ---- atrás do terreno: árvores, pinheiros, cristais grandes
    ultimo = -99
    col = 2
    while col < len(chao) - 3:
        h = chao[col]
        if h is not None and all(chao[k] == h for k in range(col - 2, min(len(chao), col + 3))) \
                and col - ultimo > rng.randint(9, 16):
            topo = h * T
            x = col * T + T // 2
            q = rng.random()
            if tema in ("campo", "noite"):
                s = arte.arvore(tema, rng.randrange(4)) if q < 0.55 else \
                    arte.pinheiro(rng.randrange(52, 78), tema, rng.randrange(6))
            elif tema == "neve":
                s = arte.pinheiro(rng.randrange(50, 84), "neve", rng.randrange(6)) if q < 0.8 \
                    else arte.boneco_de_neve()
            elif tema == "ultron":
                s = arte.cristais(rng.randrange(6), "neon", rng.randrange(22, 40))
            elif tema in BIOMAS:
                s = biomas.fundo(tema, rng)
                if s is None:                                    # castelo: tocha na parede
                    s = arte.tocha()
                    arte.colar(fundo, s, x - 4, topo - s.shape[0] - 18)
                    tochas.append((x, topo - s.shape[0] - 9))
                    ultimo = col
                    col += 3
                    continue
            else:
                s = arte.cristais(rng.randrange(6), rng.choice(["cristal", "cristal2"]),
                                  rng.randrange(24, 40)) if q < 0.5 else \
                    arte.estalagmite(rng.randrange(6), rng.randrange(36, 64))
            arte.colar(fundo, s, x - s.shape[1] // 2, topo - s.shape[0] + 4)
            ultimo = col
            col += 3
        col += 1
    # ---- o terreno
    terr = arte.terreno(sol, flu, tema, f.numero * 17 + 3, topo_seguro=seguro)
    np.copyto(fundo, terr, where=terr != 0)
    # ---- espinhos
    ls, cs = np.nonzero(esp_t)
    esp = arte.espinho(tema)
    for l, c in zip(ls, cs):
        arte.colar(fundo, esp, c * T, l * T)
    # ---- enfeites na frente (flores, cogumelos, pedras, cristais, tochas, bonecos de neve)
    ocupado = set(cs.tolist())
    perto_bandeira = int(f.bandeira // TILE)
    for c, topo_l in enumerate(chao):
        if topo_l is None or c in ocupado or abs(c - perto_bandeira) < 2:
            continue
        if topo_l > 0 and f.tiles[c][topo_l - 1] != 0:
            continue
        y = topo_l * T
        x = c * T + rng.randrange(0, 8)
        q = rng.random()
        if tema in ("campo", "noite"):
            if q < 0.38:
                for k in range(rng.randrange(1, 3)):
                    s = arte.flor(tema, rng.randrange(4))
                    arte.colar(fundo, s, x + k * 5, y - s.shape[0] + 1)
            elif q < 0.45:
                s = arte.cogumelo(tema, rng.random() < 0.4)
                arte.colar(fundo, s, x, y - s.shape[0] + 1)
            elif q < 0.5:
                s = arte.arbusto(tema, rng.randrange(3))
                arte.colar(fundo, s, x - 6, y - s.shape[0] + 3)
            elif q < 0.54:
                s = arte.pedrinha(tema, rng.randrange(6), 9)
                arte.colar(fundo, s, x, y - s.shape[0] + 2)
        elif tema == "caverna":
            if q < 0.16:
                s = arte.cristais(rng.randrange(8), rng.choice(["cristal", "cristal2"]),
                                  rng.randrange(10, 16))
                arte.colar(fundo, s, x - 4, y - s.shape[0] + 2)
            elif q < 0.24:
                s = arte.cogumelo(tema, rng.random() < 0.5)
                arte.colar(fundo, s, x, y - s.shape[0] + 1)
            elif q < 0.29 and (not tochas or c * T - tochas[-1][0] > 120):
                s = arte.tocha()
                arte.colar(fundo, s, x, y - s.shape[0])
                tochas.append((x + 4, y - s.shape[0] + 9))
            elif q < 0.33:
                s = arte.pedrinha(tema, rng.randrange(6), 9)
                arte.colar(fundo, s, x, y - s.shape[0] + 2)
        elif tema == "ultron":
            if q < 0.12:
                s = arte.cristais(rng.randrange(8), "neon", rng.randrange(8, 14))
                arte.colar(fundo, s, x - 4, y - s.shape[0] + 2)
            elif q < 0.2:
                s = arte.pedrinha("ultron", rng.randrange(6), 9)
                arte.colar(fundo, s, x, y - s.shape[0] + 2)
        elif tema in BIOMAS:
            s = biomas.frente(tema, rng, q)
            if s is not None:
                arte.colar(fundo, s, x - s.shape[1] // 3, y - s.shape[0] + 2)
        elif tema == "neve":
            if q < 0.12:
                s = arte.pinheiro(rng.randrange(16, 24), "neve", rng.randrange(6))
                arte.colar(fundo, s, x - 4, y - s.shape[0] + 2)
            elif q < 0.2:
                s = arte.pedrinha("neve", rng.randrange(6), 9)
                arte.colar(fundo, s, x, y - s.shape[0] + 2)
                fundo[y - s.shape[0] + 2, x + 2:x + 7] = arte.cor("#ffffff")
            elif q < 0.27:
                s = arte.cristais(rng.randrange(8), "cristal", rng.randrange(8, 12))
                arte.colar(fundo, s, x, y - s.shape[0] + 2)
    # ---- água, lodo ou lava no fundo dos buracos (com o brilho da lava subindo)
    liquidos = []
    if tema in fase_mod.LIQUIDO:
        y_liq = (LINHAS - 3) * T + 6
        c = 0
        while c < len(chao):
            if chao[c] is None:
                c0 = c
                while c < len(chao) and chao[c] is None:
                    c += 1
                x0, x1 = c0 * T, c * T
                liq = biomas.liquido(tema, x1 - x0, hh - y_liq)
                livre = ~sol[y_liq:, x0:x1]
                np.copyto(fundo[y_liq:, x0:x1], liq, where=livre & (liq != 0))
                if tema == "vulcao":
                    lv = arte.cores(arte.TEMAS["vulcao"]["lava"])
                    bay = arte.bayer(24, x1 - x0, x0, y_liq - 24)
                    gl = (np.arange(24)[:, None] / 24.0) > bay * 1.6 + 0.2
                    zona = fundo[y_liq - 24:y_liq, x0:x1]
                    zona[gl & (zona == 0)] = lv[0]
                liquidos.append((x0, x1, y_liq))
            else:
                c += 1
    return arte.qimg(fundo), tochas, liquidos


# ------------------------------------------------------------------ texto grande
def texto_grande(p: QPainter, x: int, y: int, texto: str, cor: QColor, tam: int = 3):
    cena.texto_pixel(p, x, y, texto, cor, tam)


def largura_grande(texto: str, tam: int = 3) -> int:
    return cena.largura_texto(texto, tam)


def _contornado(p: QPainter, x: int, y: int, texto: str, cor: QColor, tinta: QColor, tam: int):
    """Texto com contorno de 1 ponto e sombra (títulos)."""
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1), (2, 2)):
        cena.texto_pixel(p, x + dx * max(1, tam // 3), y + dy * max(1, tam // 3), texto, tinta, tam)
    cena.texto_pixel(p, x, y, texto, cor, tam)


def _coracao(p: QPainter, x: int, y: int):
    c = [QColor(h) for h in arte.COMUM["coracao"]]
    tinta = QColor(arte.COMUM["tinta"])
    forma = ("0110110", "1111111", "1111111", "0111110", "0011100", "0001000")
    for k, linha in enumerate(forma):
        for j, b in enumerate(linha):
            if b == "1":
                p.fillRect(x + j * 2 - 1, y + k * 2 - 1, 4, 4, tinta)
    for k, linha in enumerate(forma):
        for j, b in enumerate(linha):
            if b == "1":
                cor = c[2] if (k == 1 and j in (1, 2)) else (c[0] if k >= 4 or j >= 5 else c[1])
                p.fillRect(x + j * 2, y + k * 2, 2, 2, cor)


# ------------------------------------------------------------------ o pintor
class Pintor:
    """Guarda a faixa da fase atual e desenha os quadros."""

    def __init__(self):
        self._fase_id = None
        self._faixa: Optional[QImage] = None
        self._tochas: list = []
        self._liquidos: list = []
        self._placar_cache: dict = {}

    def _faixa_de(self, f: Fase) -> QImage:
        if self._fase_id != id(f):
            self._faixa, self._tochas, self._liquidos = _faixa(f)
            self._fase_id = id(f)
        return self._faixa

    def _fundo(self, p: QPainter, tema: str, camE: int, t: float):
        p.drawImage(0, 0, arte.ceu(tema))
        cena.estrelinhas(p, tema, t)
        nv, y = arte.nuvens(tema)
        if nv is not None:
            o = int(camE * 0.05 + t * 4) % TELA_W
            p.drawImage(-o, y, nv)
            p.drawImage(TELA_W - o, y, nv)
        for qual, fator in _PARALLAX:
            img, y = arte.camada(tema, qual)
            o = int(camE * fator) % TELA_W
            p.drawImage(-o, y, img)
            if o:
                p.drawImage(TELA_W - o, y, img)

    def desenhar(self, img: QImage, jogo, boca: float = 0.0, info: Optional[dict] = None,
                 estado: str = "", placar: Optional[dict] = None):
        """placar: o do estudo ({acertos, erros, sequencia, quem}), só no modo estudo."""
        f = jogo.fase
        tema = f.tema
        c = PALETAS[tema]
        cam = jogo.camera()
        camE = cam * E
        t = jogo.relogio
        p = QPainter(img)
        estudo = getattr(jogo, "estudo", False)
        painel = ("ultron", info, "estudo", estado) if estudo else ("conversa", info, "conversa", estado)
        if jogo.estado == "transicao":
            self._faixa_de(f)                         # pinta a fase durante a tela de título
            self._transicao(p, jogo, c)
            p.drawImage(0, 0, cena._painel(*painel))
            p.end()
            return
        self._fundo(p, tema, camE, t)
        p.drawImage(0, 0, self._faixa_de(f), camE, 0, TELA_W, TELA_H)
        x0, x1 = cam - 16, cam + LARGURA + 16
        # tochas: brilho em dither + fogo
        for tx, ty in self._tochas:
            sx = tx - camE
            if -40 < sx < TELA_W + 40:
                r = 30 + int(2 * math.sin(t * 9 + tx))
                hal = arte.halo(r, "castelo" if tema == "castelo" else "caverna")
                p.drawImage(sx - r, ty - r + 4, hal)
                ch = arte.chama(int(t * 10 + tx) % 4)
                p.drawImage(sx - 6, ty - 15, ch)
        # brilho mexendo na superfície do líquido
        if self._liquidos:
            self._liquido(p, tema, camE, t)
        # molas
        for i, m in enumerate(f.molas):
            if x0 <= m.x <= x1:
                enc = t - jogo.molas_em.get(i, -9.0) < 0.15
                im = itens.mola(tema, enc)
                p.drawImage(int(m.x * E) - camE - 8, int(m.y * E) - im.height() + 1, im)
        # plataformas móveis
        for m in f.moveis:
            mx = int(m.x(jogo.t))
            if mx + m.larg < x0 or mx > x1:
                continue
            p.drawImage((mx - cam) * E, int(m.y * E), arte.plataforma_movel(tema, m.larg * E))
        # checkpoints e bandeira
        for k, cx in enumerate(f.checkpoints[1:], start=1):
            if x0 <= cx <= x1:
                topo = f.topo_chao(cx)
                if topo is not None:
                    alto = jogo.checkpoint >= k
                    p.drawImage(int((cx - cam) * E) - 5, int(topo * E) - 40,
                                arte.checkpoint(alto, int(t * 6)))
                    if alto and int(t * 3) % 2 == 0:
                        p.drawImage(int((cx - cam) * E) + 12, int(topo * E) - 42, arte.brilho(2))
        bx = int(f.bandeira)
        if x0 <= bx <= x1 + 16:
            topo = int(f.topo_chao(bx) or 144)
            ganhou = jogo.estado == "vitoria"
            p.drawImage((bx - cam) * E - 3, topo * E - 96 + 2, arte.bandeira(int(t * 6), ganhou))
            if ganhou:
                for k in range(4):
                    a = t * 3 + k * 1.57
                    p.drawImage((bx - cam) * E + int(14 * math.cos(a)), topo * E - 90 + int(10 * math.sin(a)),
                                arte.brilho(2))
        # moedas (girando, sobe-e-desce, brilhinho de vez em quando)
        quadro_moeda = int(t * 10)
        from hud.miniapps.mapinha.jogo import _moedas_perto
        _moedas_perto(f, 0)
        xs = f._xs_moedas
        for i in range(bisect.bisect_left(xs, x0), bisect.bisect_right(xs, x1)):
            if i not in jogo.pegas:
                mx, my = f.moedas[i]
                bob = 1 if (quadro_moeda // 5 + i) % 2 else 0
                sx, sy = int(mx * E) - camE, int(my * E) + bob
                p.drawImage(sx - 6, sy - 7, arte.moeda((quadro_moeda + i) // 2))
                if (quadro_moeda + i * 7) % 40 < 4:
                    p.drawImage(sx - 7, sy - 9, arte.brilho(2))
        for mx, my, quando in jogo.pegas_em:                      # brilhinho de moeda pega
            dt = t - quando
            if 0 <= dt < 0.4:
                sx, sy = int(mx * E) - camE, int((my - dt * 40) * E)
                tam = 3 if dt < 0.2 else 2
                p.drawImage(sx - tam, sy - tam, arte.brilho(tam))
                p.drawImage(sx - 9, sy + 4, arte.brilho(1))
                p.drawImage(sx + 7, sy + 2, arte.brilho(1))
        # portão da arena do chefe
        if f.portao is not None and x0 - 16 <= f.portao <= x1 + 16:
            self._portao(p, jogo, f, cam)
        # bichos
        self._bichos(p, jogo, f, tema, cam, camE, t, x0, x1)
        # a gotinha (com a espada: nas costas ou golpeando)
        pose = jogo.pose()
        esp = pose.get("espada")
        if not pose["sumido"]:
            tela = dict(pose, x=pose["x"] - cam)
            if esp is not None and esp["golpe"] < 2:
                self._espada(p, tela, esp)
            cena.desenhar_boneco(p, tela, c, boca=boca, serio=estudo and jogo.estado != "acertou")
            if esp is not None and esp["golpe"] >= 2:
                self._espada(p, tela, esp)
        self._particulas(p, jogo, tema, camE, t)
        # clima
        self._clima(p, tema, t, camE)
        # placar, barra do chefe e Tamagotchi
        p.drawImage(0, 0, self._placar_estudo(jogo, c, placar) if estudo else self._placar(jogo, c))
        if f.chefe is not None and f.chefe in jogo.vivos:
            b = f.inimigos[f.chefe]
            if abs(b.x(jogo.t) - (cam + LARGURA / 2)) < 260:
                self._barra_chefe(p, b, c)
        p.drawImage(0, 0, cena._painel(*painel))
        if jogo.estado == "vitoria":
            msg = "UHUL!"
            _contornado(p, (TELA_W - largura_grande(msg, 7)) // 2, 108, msg, c["moeda2"], c["tinta"], 7)
        if jogo.aviso and t < jogo.aviso_ate:
            w = cena.largura_texto(jogo.aviso, 2)
            x = (TELA_W - w) // 2
            cena.caixa(p, x - 12, 112, w + 24, 30, c)
            cena.texto_pixel(p, x, 122, jogo.aviso, c["destaque"], 2, c["tinta"])
        p.end()

    def _clima(self, p: QPainter, tema: str, t: float, camE: int):
        if tema in BIOMAS:
            self._clima_bioma(p, tema, t, camE)
            return
        if tema == "ultron":
            cena._brasas(p, t)
        elif tema == "neve":
            branco, azul = QColor("#ffffff"), QColor("#dce8ff")
            for k in range(48):
                perto = k % 3 == 0
                vel = (26 if perto else 14) + k % 5
                fx = (k * 61 + int(14 * math.sin(t * 0.9 + k)) - int(camE * (0.9 if perto else 0.5))) % TELA_W
                fy = (k * 29 + int(t * vel)) % TELA_H
                if perto:
                    p.fillRect(fx, fy, 2, 2, branco)
                else:
                    p.fillRect(fx, fy, 1, 1, azul)
        elif tema == "noite":                                   # vagalumes
            luz, halo = QColor("#f4ffb8"), QColor("#c8ff6a")
            for k in range(10):
                s = math.sin(t * 2 + k * 1.7)
                if s > 0.0:
                    fx = (k * 97 + int(18 * math.sin(t * 0.6 + k * 2)) - int(camE * 0.8)) % TELA_W
                    fy = 200 + int(30 * math.sin(t * 0.8 + k)) + (k * 13) % 40
                    p.fillRect(fx, fy, 2, 2, luz)
                    if s > 0.5:
                        p.fillRect(fx - 1, fy, 1, 2, halo)
                        p.fillRect(fx + 2, fy, 1, 2, halo)
                        p.fillRect(fx, fy - 1, 2, 1, halo)
                        p.fillRect(fx, fy + 2, 2, 1, halo)
        elif tema == "caverna":                                 # poeirinha brilhante
            c1, c2 = QColor("#a8f2ff"), QColor("#4fc3ec")
            for k in range(16):
                fx = (k * 83 + int(10 * math.sin(t * 0.5 + k)) - int(camE * 0.6)) % TELA_W
                fy = (k * 47 - int(t * (4 + k % 3))) % TELA_H
                if math.sin(t * 1.5 + k) > -0.2:
                    p.fillRect(fx, fy, 1, 1, c1 if k % 2 else c2)
        else:                                                   # campo: pétalas/folhinhas
            c1, c2 = QColor("#ff6f91"), QColor("#9ad257")
            for k in range(6):
                fx = (k * 131 + int(t * 22) - int(camE * 0.9)) % TELA_W
                fy = 120 + (k * 37 + int(t * 9 + 12 * math.sin(t * 1.3 + k))) % 200
                p.fillRect(fx, fy, 2, 1, c1 if k % 2 else c2)
                if int(t * 4 + k) % 2:
                    p.fillRect(fx + 1, fy + 1, 1, 1, c1 if k % 2 else c2)

    # ---------------------------------------------------------------- aventura
    def _liquido(self, p: QPainter, tema: str, camE: int, t: float):
        claro = _QC(arte.TEMAS[tema][{"praia": "agua", "pantano": "lodo", "vulcao": "lava"}[tema]][4])
        for x0, x1, y in self._liquidos:
            if x1 - camE < 0 or x0 - camE > TELA_W:
                continue
            w = x1 - x0
            for k in range(max(1, w // 18)):
                fx = (k * 29 + int(t * (14 if tema != "lava" else 6)) + x0) % max(1, w - 4)
                sx = x0 + fx - camE
                p.fillRect(sx, y + 3 + (k % 3) * 4, 3 + k % 2, 1, claro)
            if tema == "vulcao" and int(t * 3 + x0) % 4 == 0:            # bolha de lava
                bx = x0 + (int(t * 7) * 13 + x0) % max(1, w - 6) - camE
                p.fillRect(bx, y - 2, 3, 2, claro)

    def _portao(self, p: QPainter, jogo, f: Fase, cam: int):
        topo = f.topo_chao(f.portao - 4)
        if topo is None:
            return
        alt = int(topo * E)
        img = itens.portao(alt)
        sobe = 0
        if f.chefe not in jogo.vivos and jogo.chefe_caiu_em is not None:
            sobe = min(alt, int((jogo.relogio - jogo.chefe_caiu_em) * 160))
        elif f.chefe not in jogo.vivos:
            sobe = alt
        if sobe < alt:
            p.drawImage(int((f.portao - cam) * E) - 6, -sobe, img)

    def _bichos(self, p: QPainter, jogo, f: Fase, tema: str, cam: int, camE: int, t: float,
                x0: float, x1: float):
        for i, b in enumerate(f.inimigos):
            tp = b.tipo
            if i in jogo.vivos:
                bxw = b.x(jogo.t)
                if bxw < x0 - b.MEIA or bxw > x1 + b.MEIA:
                    continue
                sx = int(bxw * E) - camE
                pe = int(b.pe(jogo.t) * E)
                flash = t - jogo.feridos.get(i, -9.0) < 0.1
                d = b.dir(jogo.t)
                if tp == "bicho":
                    s = arte.bicho(tema, int(t * 8), d)
                    p.drawImage(sx - 12, pe - 18, s)
                    continue
                postura = b.postura(jogo.t)
                if tp in _SLIMES:
                    pulo = int(b.pulinho(jogo.t) * E)
                    if pulo > 2:                                        # sombrinha no chão
                        p.fillRect(sx - b.MEIA, pe - 1, b.MEIA * 2, 1, _QC("#1a1c2c"))
                    s = criaturas.slime(tema, tp, postura, d, flash)
                    p.drawImage(sx - s.width() // 2, pe - s.height() + 2 - pulo, s)
                elif tp in _LOBOS:
                    k = 1.6 if tp == "lobo_alfa" else 1.0
                    s = criaturas.lobo(tp, "parar" if postura == "tonto" else postura,
                                       int(t * 10), d, flash)
                    p.drawImage(sx - s.width() // 2 + (2 if d > 0 else -2), pe - int(29 * k), s)
                else:
                    s = criaturas.morcego(tema, int(t * 9), d, flash)
                    p.drawImage(sx - s.width() // 2, pe - s.height() + 2, s)
                if b.tonto > 0:                                         # estrelinhas de tonto
                    topo = pe - b.ALT * E - 6
                    for k in range(2):
                        a = t * 9 + k * math.pi
                        p.drawImage(sx + int(b.MEIA * 1.2 * math.cos(a)) - 2,
                                    topo + int(3 * math.sin(a)), arte.brilho(2))
            elif i in jogo.mortos_em:
                quando, mx = jogo.mortos_em[i]
                if t - quando < 0.5 and x0 <= mx <= x1:
                    if tp == "bicho":
                        p.drawImage(int(mx * E) - camE - 13, int(b.y * E) - 7, arte.bicho_amassado(tema))
                    elif tp in _SLIMES:
                        s = criaturas.poca(tema, tp)
                        p.drawImage(int(mx * E) - camE - s.width() // 2, int(b.y * E) - 6, s)
                    if t - quando < 0.25:
                        p.drawImage(int(mx * E) - camE - 3, int((b.pe(jogo.t) - b.ALT) * E), arte.brilho(3))

    def _espada(self, p: QPainter, tela: dict, esp: dict):
        x = int(round(tela["x"] * E))
        pe = int(round(tela["y"] * E))
        d = esp["dir"] or 1
        mat = esp["material"]
        g = esp["golpe"]
        if g < 0:                                                       # nas costas
            pulo = -2 if tela.get("esticar", 0) > 0 else (3 if tela.get("esticar", 0) < 0 else 0)
            img, ox, oy = itens.espada(mat, itens.ANGULO_COSTAS, d)
            p.drawImage(x - d * 7 - ox, pe - 20 + pulo + tela.get("respira", 0) * 2 - oy, img)
            return
        px, py = x + d * 11, pe - 16
        sm = itens.SMEAR_GOLPE[g]
        if sm is not None:
            img, ox, oy = itens.smear(mat, sm[0], sm[1], d)
            p.drawImage(px - ox, py - oy, img)
        img, ox, oy = itens.espada(mat, itens.ANGULOS_GOLPE[g], d)
        p.drawImage(px - ox, py - oy, img)

    def _particulas(self, p: QPainter, jogo, tema: str, camE: int, t: float):
        for x, y, _vx, _vy, nasceu, vida, tipo, extra in jogo.particulas:
            a = (t - nasceu) / max(1e-3, vida)
            sx, sy = int(x * E) - camE, int(y * E)
            if tipo == "poeira":
                tam = 3 if a < 0.3 else (2 if a < 0.65 else 1)
                im = itens.poeira(tema, tam)
                p.drawImage(sx - im.width() // 2, sy - im.height() // 2, im)
            elif tipo == "puf":
                im = itens.poeira("neve", 3 if a < 0.4 else (2 if a < 0.7 else 1))
                p.drawImage(sx - im.width() // 2, sy - im.height() // 2, im)
            elif tipo == "faisca":
                if a < 0.7:
                    p.drawImage(sx - 2, sy - 2, itens.faisca())
            elif tipo == "gosma":
                f = jogo.fase
                b = f.inimigos[extra] if extra < len(f.inimigos) else None
                if b is not None and b.tipo in _LOBOS:
                    cl, es = criaturas.LOBO_COR[b.tipo][3], criaturas.LOBO_COR[b.tipo][1]
                else:
                    pal = criaturas.SLIME_COR.get(tema, criaturas.SLIME_COR["campo"])
                    cl, es = pal[3], pal[1]
                p.drawImage(sx - 1, sy - 1, itens.gota(cl, es))
            elif tipo == "moeda":
                p.drawImage(sx - 6, sy - 7, arte.moeda(int(t * 12) + extra))

    def _barra_chefe(self, p: QPainter, b, c: dict):
        nome = NOME_CHEFE.get(b.tipo, "CHEFE")
        w = 200
        x0 = (TELA_W - w) // 2
        y0 = 316
        cena.caixa(p, x0 - 8, y0 - 6, w + 16, 34, c)
        cena.texto_pixel(p, x0, y0, nome, c["destaque"], 2, c["tinta"])
        y1 = y0 + 14
        p.fillRect(x0, y1, w, 8, c["tinta"])
        frac = max(0.0, b.hp / max(1, b.hp_max))
        cheio = int((w - 4) * frac)
        cor_ = arte.COMUM["coracao"]
        p.fillRect(x0 + 2, y1 + 2, cheio, 4, _QC(cor_[1]))
        p.fillRect(x0 + 2, y1 + 2, cheio, 1, _QC(cor_[2]))

    def _clima_bioma(self, p: QPainter, tema: str, t: float, camE: int):
        if tema == "deserto":                                   # vento levando areia
            c1, c2 = _QC("#fde49a"), _QC("#e0a052")
            for k in range(14):
                fx = (k * 113 + int(t * (160 + 20 * (k % 3))) - int(camE * 0.9)) % (TELA_W + 40) - 20
                fy = 150 + (k * 53) % 190
                p.fillRect(fx, fy, 6 + k % 4, 1, c1 if k % 2 else c2)
        elif tema == "praia":                                   # brilhos no mar e gaivotas
            br = _QC("#ffffff")
            for k in range(10):
                if math.sin(t * 3 + k * 2.1) > 0.4:
                    fx = (k * 71 - int(camE * 0.12)) % TELA_W
                    p.fillRect(fx, 236 + (k * 13) % 50, 2, 1, br)
            tinta = _QC("#2e3a52")
            for k in range(2):
                gx = int((t * 18 + k * 300) % (TELA_W + 60)) - 30
                gy = 70 + k * 40 + int(6 * math.sin(t * 2 + k))
                asa = 1 if int(t * 5 + k) % 2 else 0
                p.fillRect(gx - 4, gy - asa, 3, 1, tinta)
                p.fillRect(gx - 1, gy + 1 - asa, 1, 1, tinta)
                p.fillRect(gx, gy + 1, 1, 1, tinta)
                p.fillRect(gx + 1, gy + 1 - asa, 1, 1, tinta)
                p.fillRect(gx + 2, gy - asa, 3, 1, tinta)
        elif tema == "cogumelos":                               # esporos que brilham subindo
            c1, c2 = _QC("#c8ff9a"), _QC("#5ec0ea")
            for k in range(18):
                fx = (k * 89 + int(12 * math.sin(t * 0.7 + k)) - int(camE * 0.7)) % TELA_W
                fy = (k * 61 - int(t * (8 + k % 4))) % TELA_H
                if math.sin(t * 2 + k * 1.3) > -0.3:
                    p.fillRect(fx, fy, 2 if k % 3 == 0 else 1, 2 if k % 3 == 0 else 1, c1 if k % 2 else c2)
        elif tema == "vulcao":                                  # brasas subindo, cinza caindo
            b1, b2, cz = _QC("#ffa030"), _QC("#ec5a16"), _QC("#66504c")
            for k in range(22):
                fx = (k * 67 + int(10 * math.sin(t * 1.4 + k)) - int(camE * 0.8)) % TELA_W
                fy = TELA_H - (k * 43 + int(t * (30 + k % 5 * 6))) % TELA_H
                p.fillRect(fx, fy, 2, 2 if k % 3 else 1, b1 if k % 2 else b2)
            for k in range(14):
                fx = (k * 97 + int(t * 6) - int(camE * 0.6)) % TELA_W
                fy = (k * 31 + int(t * 12)) % TELA_H
                p.fillRect(fx, fy, 1, 1, cz)
        elif tema == "ceu":                                     # nuvens passando na frente
            img, y = arte.camada("ceu", "morro")
            o = int(camE * 1.25 + t * 6) % TELA_W
            p.drawImage(-o, y + 26, img)
            p.drawImage(TELA_W - o, y + 26, img)
        elif tema == "pantano":                                 # vagalumes e névoa baixa
            luz, halo = _QC("#f4ffb8"), _QC("#c8ff6a")
            for k in range(12):
                s_ = math.sin(t * 2 + k * 1.7)
                if s_ > 0.0:
                    fx = (k * 97 + int(18 * math.sin(t * 0.6 + k * 2)) - int(camE * 0.8)) % TELA_W
                    fy = 180 + int(30 * math.sin(t * 0.8 + k)) + (k * 13) % 60
                    p.fillRect(fx, fy, 2, 2, luz)
                    if s_ > 0.5:
                        p.fillRect(fx - 1, fy, 1, 2, halo)
                        p.fillRect(fx + 2, fy, 1, 2, halo)
            nevoa = _QC("#56685e")
            for k in range(10):
                fx = (k * 79 + int(t * 9) - int(camE * 0.95)) % (TELA_W + 60) - 30
                fy = 300 + (k * 17) % 50
                for j in range(0, 30, 2):
                    p.fillRect(fx + j, fy + (j // 6) % 2, 1, 1, nevoa)
        elif tema == "castelo":                                 # poeirinha na luz da janela
            c1 = _QC("#5a7ec0")
            for k in range(12):
                fx = (k * 53 + int(6 * math.sin(t * 0.4 + k)) - int(camE * 0.12)) % TELA_W
                fy = 180 + (k * 37 + int(t * 4)) % 60
                if math.sin(t * 1.3 + k) > 0:
                    p.fillRect(fx, fy, 1, 1, c1)


    def _placar(self, jogo, c: dict) -> QImage:
        chave = (jogo.numero, jogo.moedas_total, jogo.vidas, jogo.espada)
        img = self._placar_cache.get(chave)
        if img is not None:
            return img
        if len(self._placar_cache) > 8:
            self._placar_cache.clear()
        img = QImage(TELA_W, 40, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        fase_txt = f"FASE {jogo.fase.rotulo or jogo.numero}"
        moedas = str(jogo.moedas_total)
        vidas = str(jogo.vidas)
        w = cena.largura_texto(fase_txt, 2) + 14 + 14 + cena.largura_texto(moedas, 2) + 14 + 16 + \
            cena.largura_texto(vidas, 2) + 24
        x = (TELA_W - w) // 2
        cena.caixa(p, x - 12, 6, w + 24, 30, c)
        tinta = c["tinta"]
        esp, ox, oy = itens.espada(jogo.nome_espada, 45, 1)
        p.drawImage(x + 6 - ox, 22 - oy, esp)
        x += 24
        cena.texto_pixel(p, x, 16, fase_txt, c["texto"], 2, tinta)
        x += cena.largura_texto(fase_txt, 2) + 14
        p.drawImage(x, 14, arte.moeda(0))
        x += 16
        cena.texto_pixel(p, x, 16, moedas, c["destaque"], 2, tinta)
        x += cena.largura_texto(moedas, 2) + 14
        _coracao(p, x, 15)
        x += 18
        cena.texto_pixel(p, x, 16, vidas, c["texto"], 2, tinta)
        p.end()
        self._placar_cache[chave] = img
        return img

    def _placar_estudo(self, jogo, c: dict, placar: Optional[dict]) -> QImage:
        """FASE n | ACERTOS a | ERROS e | SEQ s, e embaixo quem joga (e as teclas)."""
        pl = placar or {}
        quem = pl.get("quem", "atlas")
        chave = ("estudo", jogo.numero, pl.get("acertos", 0), pl.get("erros", 0),
                 pl.get("sequencia", 0), quem, pl.get("assunto", ""))
        img = self._placar_cache.get(chave)
        if img is not None:
            return img
        if len(self._placar_cache) > 8:
            self._placar_cache.clear()
        img = QImage(TELA_W, 64, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        tinta = c["tinta"]
        partes = [(f"FASE {jogo.numero}", c["texto"]),
                  (f"ACERTOS {pl.get('acertos', 0)}", VERDE),
                  (f"ERROS {pl.get('erros', 0)}", c["destaque"]),
                  (f"SEQ {pl.get('sequencia', 0)}", c["branco"])]
        sep = 16
        w = sum(cena.largura_texto(t, 2) for t, _ in partes) + sep * (len(partes) - 1)
        x = (TELA_W - w) // 2
        cena.caixa(p, x - 12, 6, w + 24, 30, c)
        for i, (t, cor) in enumerate(partes):
            cena.texto_pixel(p, x, 16, t, cor, 2, tinta)
            x += cena.largura_texto(t, 2) + sep
            if i < len(partes) - 1:
                p.fillRect(x - sep // 2 - 1, 14, 2, 14, c["borda2"])
        sub = "ATLAS JOGA  -  TAB: VOCE JOGA" if quem != "eu" else \
            "VOCE JOGA: SETAS  ESPACO PULA  X ESPADA  -  TAB: ATLAS JOGA"
        cena.texto_pixel(p, (TELA_W - cena.largura_texto(sub, 1)) // 2, 42, sub, c["texto"], 1, tinta)
        p.end()
        self._placar_cache[chave] = img
        return img

    def _transicao(self, p: QPainter, jogo, c: dict):
        tema = jogo.fase.tema
        self._fundo(p, tema, int(jogo.relogio * 30), jogo.relogio)
        w, h = 300, 150
        x0, y0 = (TELA_W - w) // 2, 96
        cena.caixa(p, x0, y0, w, h, c)
        estudo = getattr(jogo, "estudo", False)
        msg = f"FASE {jogo.numero}" if estudo else f"FASE {jogo.fase.rotulo}"
        _contornado(p, (TELA_W - largura_grande(msg, 6)) // 2, y0 + 18, msg, c["branco"], c["tinta"], 6)
        sub = NOME_TEMA.get(tema, "")
        if not estudo:
            sub = fase_mod.nome_mundo(jogo.numero)
            if jogo.fase.chefe is not None:
                sub += " - CHEFE!"
        cena.texto_pixel(p, (TELA_W - cena.largura_texto(sub, 2)) // 2, y0 + 58, sub, c["destaque"], 2,
                         c["tinta"])
        info = f"MOEDAS {jogo.moedas_total}" if not getattr(jogo, "estudo", False) else "RESPONDA PARA PASSAR"
        x = (TELA_W - cena.largura_texto(info, 2) - 18) // 2
        p.drawImage(x, y0 + 76, arte.moeda(int(jogo.relogio * 10) // 2))
        cena.texto_pixel(p, x + 18, y0 + 78, info, c["texto"], 2, c["tinta"])
        # a gotinha andando no lugar em cima de uma ilhota
        pose = {"x": LARGURA / 2, "y": (y0 + h - 30) / E, "dir": 1,
                "pernas": f"andar{int(jogo.relogio * 9) % 4}", "respira": 0, "esticar": 0,
                "olhar": (0, 0), "piscando": False, "estado": "transicao", "sentado": False,
                "acessorio": jogo.pose().get("acessorio")}
        pose["chao"] = pose["y"]
        cena.desenhar_boneco(p, pose, c, serio=getattr(jogo, "estudo", False))
        pm = arte.plataforma_movel(tema, 48)
        p.drawImage(TELA_W // 2 - 24, int(pose["y"] * E), pm)
