"""Fases do joguinho de plataforma do "vamos conversar", geradas por código (procedurais).

Python puro (sem Qt), para testar sem tela. A mesma fase sai sempre igual (semente = número
da fase), então ao voltar na próxima conversa ele recomeça a mesma fase em que parou.

O mundo é um tilemap de colunas de 8 px:
  chao[col]      linha do topo do chão naquela coluna (None = buraco)
  tiles[col][l]  0 vazio, 1 sólido (chão e blocos flutuantes), 2 espinho
e mais as coisas que se mexem ou somem: plataformas móveis, inimigos, moedas, checkpoints e a
bandeira no fim. Tudo o que se mexe é função do tempo (vai e volta), para a "IA" prever.

Os limites de buraco/degrau saem da física (jogo.py confere nos testes): pulo cheio sobe ~50 px
e vai ~50 px para a frente; o gerador usa no máximo 4 tiles (32 px) de vão no mesmo nível,
3 tiles subindo 1 e degraus de no máximo 2 tiles (16 px).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import List, Optional

TILE = 8
LINHAS = 23                  # 23 x 8 = 184 px (o quadro tem 180: a última linha some um pouco)
CHAO_PADRAO = 18             # linha do topo do chão no começo (y = 144)
CHAO_MIN, CHAO_MAX = 13, 19  # o chão anda entre essas linhas
VAZIO, SOLIDO, ESPINHO = 0, 1, 2

TEMAS = ("campo", "noite", "caverna", "neve")          # o mundo 1 (Vale) e o tema de antes
BIOMAS = ("deserto", "praia", "cogumelos", "vulcao", "ceu", "pantano", "castelo")
TODOS_TEMAS = TEMAS + BIOMAS

# O mundo é uma sequência de fases por bioma; a última fase de cada mundo tem o mini-chefe
# (arena com portão: só passa depois de vencê-lo). Depois do castelo, recomeça a volta.
MUNDOS = (
    ("VALE", TEMAS, "rei_slime"),
    ("DESERTO", ("deserto",) * 3, "rei_slime"),
    ("PRAIA", ("praia",) * 3, "rei_slime"),
    ("FLORESTA DE COGUMELOS", ("cogumelos",) * 3, "lobo_alfa"),
    ("VULCAO", ("vulcao",) * 3, "lobo_alfa"),
    ("ILHAS NO CEU", ("ceu",) * 3, "rei_slime"),
    ("PANTANO", ("pantano",) * 3, "lobo_alfa"),
    ("CASTELO", ("castelo",) * 3, "lobo_alfa"),
)
# quem aparece em cada bioma (o lobo só nos biomas mais à frente; morcego em caverna/castelo)
BICHOS_DO_BIOMA = {
    "campo": ("slime",), "noite": ("slime",), "caverna": ("slime", "morcego"),
    "neve": ("slime",), "deserto": ("slime", "slime_grande"),
    "praia": ("slime", "slime_grande"), "cogumelos": ("slime", "slime_grande", "lobo"),
    "vulcao": ("slime_grande", "lobo", "slime"), "ceu": ("slime", "slime_grande"),
    "pantano": ("slime", "slime_grande", "lobo"), "castelo": ("lobo", "morcego", "slime_grande"),
}
# líquido no fundo dos buracos (só desenho: cair no buraco é cair do mesmo jeito)
LIQUIDO = {"praia": "agua", "pantano": "lodo", "vulcao": "lava"}


def onde(numero: int) -> tuple:
    """(índice do mundo, fase dentro do mundo (1..), fases no mundo, tema, tem chefe?)."""
    n = max(1, int(numero)) - 1
    total = sum(len(m[1]) for m in MUNDOS)
    n %= total
    for k, (_nome, temas, _chefe) in enumerate(MUNDOS):
        if n < len(temas):
            return k, n + 1, len(temas), temas[n], n == len(temas) - 1
        n -= len(temas)
    return 0, 1, 1, TEMAS[0], False                      # (não chega aqui)


def nome_mundo(numero: int) -> str:
    return MUNDOS[onde(numero)[0]][0]


def rotulo(numero: int) -> str:
    """"2-3" = mundo 2, fase 3 (o placar e a tela de título)."""
    k, i, *_ = onde(numero)
    return f"{k + 1}-{i}"

# limites do gerador (em tiles), conferidos contra a física nos testes
VAO_MAX = 4                  # buraco no mesmo nível ou descendo
VAO_MAX_SUBINDO = 3          # buraco subindo 1 tile
SUBIDA_MAX = 2               # degrau sem buraco


def tri(t: float, vel: float, a: float, b: float, fase0: float = 0.0) -> tuple:
    """Vai e volta entre a e b com velocidade vel (px/s). Devolve (posição, direção)."""
    L = b - a
    if L <= 0:
        return a, 1
    s = (t * vel + fase0) % (2 * L)
    return (a + s, 1) if s < L else (a + 2 * L - s, -1)


@dataclass
class Movel:
    """Plataforma que vai e volta na horizontal; xa/xb são o canto esquerdo. Só o topo é chão."""
    xa: float
    xb: float
    y: float                 # topo
    vel: float
    larg: int = 3 * TILE
    fase0: float = 0.0

    def x(self, t: float) -> float:
        return tri(t, self.vel, self.xa, self.xb, self.fase0)[0]


# (meia largura, altura, vida) de cada bicho, em px do mundo
TAM = {"bicho": (5, 8, 1), "slime": (5, 8, 1), "slime_grande": (8, 13, 4),
       "lobo": (8, 11, 3), "morcego": (5, 7, 1), "rei_slime": (13, 22, 10),
       "lobo_alfa": (13, 18, 12)}
CHEFES = ("rei_slime", "lobo_alfa")
# slimes andam pulando: (período do pulinho s, fração do período no ar, altura do pulinho px)
_PULINHO = {"slime": (1.1, 0.45, 5), "slime_grande": (1.5, 0.4, 6), "rei_slime": (1.3, 0.5, 9)}
# lobos: (andando, agachado = aviso, investida, parado) em s; a investida é 4x mais rápida
_LOBO = {"lobo": (1.4, 0.45, 0.5, 0.35), "lobo_alfa": (1.1, 0.6, 0.5, 0.55)}
_INVESTIDA = 4.0


def _suave(f: float) -> float:
    return f * f * (3 - 2 * f)


@dataclass
class Inimigo:
    """Bicho que patrulha de xa a xb. Pisou em cima: perde 1 de vida (o pequeno morre).

    O movimento é função do tempo (a IA prevê): o "bicho" antigo anda direto, os slimes vão
    em pulinhos, o lobo anda, agacha (aviso) e investe, o morcego voa em onda. A espada mexe
    só em três coisas: vida, `atraso` (tonto: o relógio dele para) e `kb` (empurrão)."""
    xa: float
    xb: float
    y: float                 # pés (o morcego: o meio da onda)
    vel: float
    fase0: float = 0.0
    tipo: str = "bicho"
    hp: int = 0
    atraso: float = field(default=0.0, repr=False)
    kb: float = field(default=0.0, repr=False)
    kb_v: float = field(default=0.0, repr=False)
    tonto: float = field(default=0.0, repr=False)

    def __post_init__(self):
        if self.hp <= 0:
            self.hp = TAM[self.tipo][2]
        self.hp_max = self.hp

    @property
    def MEIA(self) -> int:
        return TAM[self.tipo][0]

    @property
    def ALT(self) -> int:
        return TAM[self.tipo][1]

    @property
    def chefe(self) -> bool:
        return self.tipo in CHEFES

    def _s(self, t: float) -> float:
        """Distância andada no caminho de vai-e-volta até o tempo t."""
        tp = self.tipo
        if tp in _PULINHO:
            P, H, _ = _PULINHO[tp]
            u = t + self.fase0
            n = math.floor(u / P)
            f = min(1.0, (u - n * P) / (H * P))
            return self.vel * P * (n + _suave(f))
        if tp in _LOBO:
            tw, tc, td, tr = _LOBO[tp]
            P = tw + tc + td + tr
            u = t + self.fase0
            n = math.floor(u / P)
            r = u - n * P
            v = self.vel
            s = n * (v * tw + _INVESTIDA * v * td)
            if r < tw:
                return s + v * r
            s += v * tw
            if r < tw + tc:
                return s
            return s + _INVESTIDA * v * min(td, r - tw - tc)
        return t * self.vel + self.fase0

    def _onde(self, t: float) -> tuple:
        L = self.xb - self.xa
        if L <= 0:
            return self.xa, 1
        s = self._s(t - self.atraso) % (2 * L)
        return (self.xa + s, 1) if s < L else (self.xa + 2 * L - s, -1)

    def x(self, t: float) -> float:
        return self._onde(t)[0] + self.kb

    def dir(self, t: float) -> int:
        return self._onde(t)[1]

    def pe(self, t: float) -> float:
        """y dos pés no tempo t (só o morcego sai do chão; o pulinho do slime é desenho)."""
        if self.tipo == "morcego":
            return self.y + 5 * math.sin((t - self.atraso + self.fase0) * 3.9)
        return self.y

    def pulinho(self, t: float) -> float:
        """Altura do pulinho do slime (só desenho, px do mundo)."""
        if self.tipo not in _PULINHO:
            return 0.0
        P, H, alt = _PULINHO[self.tipo]
        u = t - self.atraso + self.fase0
        f = (u % P) / (H * P)
        return alt * math.sin(math.pi * f) if f < 1 else 0.0

    def postura(self, t: float) -> str:
        """Para o desenho: "andar", "pulo", "chao", "agachar", "investir", "parar", "voar"."""
        tp = self.tipo
        if self.tonto > 0:
            return "tonto"
        if tp in _PULINHO:
            return "pulo" if self.pulinho(t) > 0.5 else "chao"
        if tp in _LOBO:
            tw, tc, td, tr = _LOBO[tp]
            r = (t - self.atraso + self.fase0) % (tw + tc + td + tr)
            return "andar" if r < tw else ("agachar" if r < tw + tc else
                                           ("investir" if r < tw + tc + td else "parar"))
        return "voar" if tp == "morcego" else "andar"


@dataclass
class Mola:
    """Mola no chão: pisou, sobe alto (bônus de moedas, nunca obrigatória)."""
    x: float                 # meio
    y: float                 # topo do chão


@dataclass
class Fase:
    numero: int
    tema: str
    chao: List[Optional[int]]
    tiles: List[bytearray]
    moveis: List[Movel] = field(default_factory=list)
    inimigos: List[Inimigo] = field(default_factory=list)
    moedas: List[tuple] = field(default_factory=list)       # (x, y) do centro, ordenadas por x
    checkpoints: List[float] = field(default_factory=list)  # x (o primeiro é o começo)
    bandeira: float = 0.0                                   # x da bandeira
    trechos: List[tuple] = field(default_factory=list)      # (tipo, col0, col1) para os testes
    decoracao: List[tuple] = field(default_factory=list)    # (col, tipo) enfeites do cenário
    molas: List[Mola] = field(default_factory=list)
    chefe: Optional[int] = None                             # índice do mini-chefe em inimigos
    portao: Optional[float] = None                          # x do portão da arena do chefe
    mundo: int = 0                                          # índice em MUNDOS
    rotulo: str = ""                                        # "2-3"

    @property
    def colunas(self) -> int:
        return len(self.tiles)

    @property
    def largura(self) -> int:
        return self.colunas * TILE

    def tile(self, col: int, lin: int) -> int:
        if col < 0 or col >= len(self.tiles):
            return SOLIDO                    # paredes invisíveis nas pontas
        if lin < 0 or lin >= LINHAS:
            return VAZIO
        return self.tiles[col][lin]

    def solido(self, col: int, lin: int) -> bool:
        return self.tile(col, lin) == SOLIDO

    def topo_chao(self, x: float) -> Optional[float]:
        """y do chão (em px) na coluna de x, ou None se for buraco."""
        col = int(x // TILE)
        if 0 <= col < len(self.chao) and self.chao[col] is not None:
            return self.chao[col] * TILE
        return None


def dificuldade(numero: int) -> float:
    """0 na fase 1, sobe até 1 na fase 9."""
    return max(0.0, min(1.0, (numero - 1) / 8))


def _bicho(r: random.Random, tipos: tuple, d: float, mundo: int) -> str:
    """Sorteia o tipo de bicho do bioma (os fortes ficam mais comuns com a dificuldade)."""
    pesos = []
    for tp in tipos:
        if tp == "slime":
            pesos.append(3.0)
        elif tp == "slime_grande":
            pesos.append(0.8 + 1.6 * d)
        elif tp == "lobo":
            pesos.append(1.0 + 1.5 * d + 0.3 * mundo)
        else:
            pesos.append(1.2)
    return r.choices(tipos, pesos)[0]


def _criar(tipo: str, xa: float, xb: float, y: float, r: random.Random, d: float) -> Inimigo:
    if tipo == "slime":
        return Inimigo(xa, xb, y, r.uniform(11, 14 + 8 * d), r.uniform(0, 3), "slime")
    if tipo == "slime_grande":
        return Inimigo(xa, xb, y, r.uniform(8, 11), r.uniform(0, 3), "slime_grande")
    if tipo == "lobo":
        return Inimigo(xa, xb, y, r.uniform(16, 20 + 4 * d), r.uniform(0, 3), "lobo")
    if tipo == "morcego":
        return Inimigo(xa, xb, y - 13, r.uniform(16, 22), r.uniform(0, 3), "morcego")
    return Inimigo(xa, xb, y, r.uniform(12, 16 + 16 * d), r.uniform(0, 100))


def gerar(numero: int, semente: Optional[int] = None, tema: Optional[str] = None,
          n_checkpoints: int = 1) -> Fase:
    """Gera a fase `numero` (1, 2, 3...). A mesma semente dá sempre a mesma fase.
    Sem tema: a aventura (mundos/biomas de MUNDOS, slimes, lobos, morcegos, molas e o
    mini-chefe na última fase de cada mundo). tema força o tema e o jogo clássico (o modo
    estudo usa "ultron"); n_checkpoints espalha mais checkpoints pela fase (o estudo usa 3:
    em cada um aparece uma questão)."""
    r = random.Random(semente if semente is not None else 7919 * numero + 13)
    d = dificuldade(numero)
    aventura = tema is None
    mundo, _i, _n, tema_mundo, tem_chefe = onde(numero)
    if aventura:
        tema = tema_mundo
    else:
        tem_chefe = False
    bichos = BICHOS_DO_BIOMA.get(tema, ("slime",)) if aventura else ("bicho",)
    chao: List[Optional[int]] = []
    plataformas: list = []          # (col0, col1, linha) blocos flutuantes de 1 tile
    espinhos: list = []             # (col, linha)
    moveis: List[Movel] = []
    inimigos: List[Inimigo] = []
    moedas: list = []
    molas: List[Mola] = []
    trechos: list = []
    h = CHAO_PADRAO

    def plano(n: int, linha: int):
        chao.extend([linha] * n)

    def arco_moedas(col0: float, cols: float, linha_base: int, n: int, alto: float = 3.2):
        for i in range(n):
            f = (i + 0.5) / n
            x = (col0 + cols * f) * TILE
            y = (linha_base - 1.6 - alto * 4 * f * (1 - f)) * TILE
            moedas.append((x, y))

    # começo: chão firme para ele respirar
    plano(10, h)
    trechos.append(("inicio", 0, 10))
    n_trechos = min(40, 12 + 3 * numero)
    if tem_chefe:
        n_trechos = max(12, n_trechos - 8)               # a arena ocupa o lugar de uns trechos
    n_cp = max(1, int(n_checkpoints))
    marcos = {n_trechos * (i + 1) // (n_cp + 1) for i in range(n_cp)}   # 1 só: o meio
    checkpoints = [3 * TILE]
    tipos = ["plano", "degrau", "buraco", "espinhos", "ilhas", "movel", "escada"]
    if aventura:
        tipos.append("mola")
    for k in range(n_trechos):
        if k in marcos:                                  # checkpoint (1 = no meio da fase)
            c0 = len(chao)
            plano(5, h)
            checkpoints.append((c0 + 2.5) * TILE)
            trechos.append(("checkpoint", c0, len(chao)))
            continue
        pesos = [3, 2, 3 + 2 * d, 1 + 3 * d, 1 + 2 * d,
                 (0.6 + 2.4 * d) if numero >= 2 else 0, 1.2]
        if aventura:
            pesos[0] += 1                                # mais chão para brigar
            pesos.append(0.9 if numero >= 2 else 0)
        tipo = r.choices(tipos, pesos)[0]
        c0 = len(chao)
        if tipo == "plano":
            n = r.randint(5, 9) if not aventura else r.randint(6, 10)
            plano(n, h)
            if r.random() < 0.45:
                arco_moedas(c0 + 1, n - 2, h, r.randint(3, 4), alto=r.uniform(1.5, 3.0))
            if n >= 7 and r.random() < (0.25 + 0.5 * d if not aventura else 0.45 + 0.4 * d):
                tp = _bicho(r, bichos, d, mundo) if aventura else "bicho"
                inimigos.append(_criar(tp, (c0 + 1) * TILE, (c0 + n - 1) * TILE, h * TILE, r, d))
        elif tipo == "degrau":
            dh = r.choice([-2, -1, 1, 2]) if d > 0.2 else r.choice([-1, 1, 1])
            h = max(CHAO_MIN, min(CHAO_MAX, h - dh))     # dh > 0 sobe (linha menor)
            plano(r.randint(4, 7), h)
            if r.random() < 0.3:
                moedas.append(((c0 + 0.5) * TILE, (h - 3) * TILE))
        elif tipo == "buraco":
            vao = r.randint(2, 2 + round(2 * d))
            dh = r.choice([-1, 0, 0, 1])
            if dh > 0:
                vao = min(vao, VAO_MAX_SUBINDO)
            chao.extend([None] * vao)
            h = max(CHAO_MIN, min(CHAO_MAX, h - dh))
            plano(r.randint(4, 6), h)
            if r.random() < 0.5:
                arco_moedas(c0 - 1, vao + 2, h, 3, alto=3.5)
        elif tipo == "espinhos":
            n = r.randint(1, 1 + round(2 * d))
            antes, depois = r.randint(3, 4), r.randint(3, 4)
            plano(antes + n + depois, h)
            for i in range(n):
                espinhos.append((c0 + antes + i, h - 1))
            if r.random() < 0.6:
                arco_moedas(c0 + antes - 1, n + 2, h - 1, 2, alto=2.5)
        elif tipo == "ilhas":
            a = r.randint(2, 3)
            larg = r.randint(3, 4)
            b = r.randint(2, 3)
            linha = max(CHAO_MIN, h - r.randint(0, 2))
            chao.extend([None] * (a + larg + b))
            plataformas.append((c0 + a, c0 + a + larg, linha))
            for i in range(larg):
                if r.random() < 0.7:
                    moedas.append(((c0 + a + i + 0.5) * TILE, (linha - 1.5) * TILE))
            h = max(CHAO_MIN, min(CHAO_MAX, linha + r.choice([0, 1, 2])))
            plano(r.randint(4, 6), h)
        elif tipo == "movel":
            vao = r.randint(9, 11)
            chao.extend([None] * vao)
            larg = 3 * TILE
            xa = c0 * TILE + 2
            xb = (c0 + vao) * TILE - larg - 2
            moveis.append(Movel(xa, xb, h * TILE, r.uniform(22, 26 + 14 * d), larg,
                                r.uniform(0, 2 * (xb - xa))))
            moedas.append(((c0 + vao / 2) * TILE, (h - 2) * TILE))
            plano(r.randint(4, 6), h)
        elif tipo == "escada":
            # chão contínuo e blocos em escadinha por cima, com moedas (bônus)
            n = r.randint(9, 12)
            plano(n, h)
            for i, sobe in enumerate((4, 6)):     # 4 tiles: ele passa por baixo
                cc = c0 + 1 + i * 4
                if h - sobe >= 6:
                    plataformas.append((cc, cc + 3, h - sobe))
                    moedas.append(((cc + 1.5) * TILE, (h - sobe - 1.5) * TILE))
        elif tipo == "mola":
            # mola no chão e, lá no alto, uma ilhota com moedas (só dá para chegar pela mola)
            plano(15, h)
            molas.append(Mola((c0 + 2.5) * TILE, h * TILE))
            for i in range(3):
                moedas.append(((c0 + 2.5) * TILE + 9 * (i + 1), (h - 5 - 2.2 * i) * TILE))
            if h - 7 >= 6:
                plataformas.append((c0 + 6, c0 + 11, h - 7))
                for i in range(4):
                    moedas.append(((c0 + 6.5 + i * 1.2) * TILE, (h - 8.5) * TILE))
        trechos.append((tipo, c0, len(chao)))

    chefe = portao = None
    if tem_chefe:
        # checkpoint na porta e a arena plana com o mini-chefe; o portão abre quando ele cai
        c0 = len(chao)
        plano(5, h)
        checkpoints.append((c0 + 2.5) * TILE)
        trechos.append(("checkpoint", c0, len(chao)))
        c0 = len(chao)
        plano(40, h)
        tp = MUNDOS[mundo][2]
        vida = TAM[tp][2] + 2 * (numero // len(MUNDOS) // 3)
        chefe_ini = Inimigo((c0 + 14) * TILE, (c0 + 36) * TILE, h * TILE,
                            24 if tp == "lobo_alfa" else 20, r.uniform(0, 1), tp, hp=vida)
        portao = (c0 + 39) * TILE
        trechos.append(("chefe", c0, len(chao)))
        inimigos.append(chefe_ini)

    # fim: chão firme, bandeira e uma parede
    c0 = len(chao)
    plano(14, h)
    bandeira = (c0 + 8) * TILE
    trechos.append(("fim", c0, len(chao)))

    tiles = [bytearray(LINHAS) for _ in chao]
    for col, topo in enumerate(chao):
        if topo is not None:
            for lin in range(topo, LINHAS):
                tiles[col][lin] = SOLIDO
    for c0_, c1_, lin in plataformas:
        for col in range(c0_, c1_):
            tiles[col][lin] = SOLIDO
    for col, lin in espinhos:
        tiles[col][lin] = ESPINHO

    decoracao = []
    for col, topo in enumerate(chao):
        if topo is not None and tiles[col][topo - 1] == VAZIO and r.random() < 0.22:
            decoracao.append((col, r.randint(0, 2)))

    moedas.sort()
    # quem anda no chão primeiro, quem voa por último; o chefe é sempre o último
    inimigos.sort(key=lambda b: (b.chefe, b.tipo == "morcego", b.xa))
    if portao is not None:
        chefe = len(inimigos) - 1
    return Fase(numero, tema, chao, tiles, moveis, inimigos, moedas, checkpoints, bandeira,
                trechos, decoracao, molas, chefe, portao, mundo if aventura else 0,
                rotulo(numero) if aventura else str(numero))


def buracos(f: Fase) -> list:
    """Cada buraco no chão: (col0, col1, linha_antes, linha_depois, coberto_por_movel)."""
    saida = []
    col = 0
    while col < len(f.chao):
        if f.chao[col] is None:
            c0 = col
            while col < len(f.chao) and f.chao[col] is None:
                col += 1
            antes = f.chao[c0 - 1] if c0 > 0 else None
            depois = f.chao[col] if col < len(f.chao) else None
            movel = any(m.xa <= c0 * TILE + 4 and m.xb + m.larg >= col * TILE - 4 for m in f.moveis)
            saida.append((c0, col, antes, depois, movel))
        else:
            col += 1
    return saida
