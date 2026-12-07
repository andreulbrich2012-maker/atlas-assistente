"""O líquido das notícias: campo de distância com união suave (metaball) e a linha do tempo.

Como é desenhado
  Cada pedaço do líquido é uma forma simples com distância assinada (SDF): a gotinha do Atlas
  (elipse com as mesmas ondas da ilha), a gota que ele puxa, o fio que escorre (cápsulas que
  afinam) e os cartões (retângulos arredondados). As formas se juntam com o "mínimo suave"
  (smin): onde duas chegam perto, a superfície forma um pescoço curvo, como tensão superficial
  de verdade. Quando o pescoço afina demais, ele arrebenta sozinho.

  O campo é calculado em meia resolução com numpy, e só dentro da caixa de cada forma.
  A borda sai nítida porque o que é ampliado é a DISTÂNCIA (bilinear, pelo Qt), e a borda
  (antisserrilhado de 1 px) é tirada dela já no tamanho final. A cor vem da própria distância:
  branco de leite por dentro, um aro azulado na beirada (igual ao corpo do bonequinho), um
  reflexo de luz na borda de cima/esquerda e a luz que atravessa o líquido na de baixo. Uma
  sombra macia (a distância deslocada para baixo) separa o leite de fundo claro.

Linha do tempo (fase "sair", ~2,4 s)
  puxa      a gotinha estica uma gota para fora de si (ela não encolhe: o leite é infinito)
  escorre   o fio cai acelerando, com uma gota mais gorda na ponta
  espalha   bate na fileira e espalha de lado, como uma poça
  divide    a poça se divide nos cartões (os pescoços entre eles afinam e soltam)
  enche     cada cartão cresce até o tamanho certo, com um pouquinho de sobra que volta
  solta     o fio arrebenta: a parte de cima volta para a gotinha, a de baixo cai no cartão
  revela    a foto e a manchete aparecem de dentro do leite
Fase "voltar" (~1,3 s): o conteúdo vira leite, os cartões viram gotas que correm e se juntam,
e a gota é sugada de volta para dentro do bonequinho.

Tudo aqui é puro (sem janela): a janela (janela.py) só chama formas() e Campo.desenhar().
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter

RES = 2                 # o campo é calculado em 1/RES da resolução
LONGE = 24.0            # px: distância máxima guardada (sombra e cor não precisam de mais)
SOMBRA_DESLOCA = 5.0    # px para baixo
SOMBRA_FORCA = 0.30
LUZ = (-0.45, -0.89)    # a luz vem de cima, um pouco da esquerda (igual ao bonequinho)

DURACAO_SAIR = 2.45
DURACAO_VOLTAR = 1.30

# momentos da fase "sair" (segundos)
PUXA = (0.0, 0.42)
CAI = (0.30, 0.80)
ESPALHA = (0.74, 1.24)
ENCHE0, ENCHE_DUR, ENCHE_ATRASO = 0.86, 0.78, 0.10
AFINA = (1.42, 1.86)        # a régua de leite entre os cartões afina e arrebenta
SOLTA = (1.30, 1.82)
REVELA0, REVELA_DUR, REVELA_ATRASO = 1.74, 0.45, 0.07
IMPULSO_SAIR, IMPULSO_VOLTAR = (0.12, 1.62), (1.02,)

# fase "voltar"
APAGA = (0.0, 0.20)
JUNTA = (0.16, 0.66)
SOBE = (0.62, 1.02)
ENGOLE = (0.96, 1.22)

POCA = 11.0             # px: meia altura da poça
FIO = 2.8               # px: raio do fio no ponto mais fino


# ===================================================================== curvas
def _p(t: float, ab: tuple) -> float:
    a, b = ab
    return 0.0 if t <= a else 1.0 if t >= b else (t - a) / (b - a)


def suave(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def sai_rapido(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def entra_rapido(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return p * p * p


def com_sobra(p: float, c1: float = 0.9) -> float:
    """easeOutBack fraquinho: passa ~4% do alvo e volta."""
    p = max(0.0, min(1.0, p))
    c3 = c1 + 1
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def _lerp(a, b, v):
    return a + (b - a) * v


# ===================================================================== cena
@dataclass
class Corpo:
    """A gotinha do Atlas em coordenadas da janela: centro, raios, giro (graus) e ondas."""
    cx: float
    cy: float
    rx: float
    ry: float
    giro: float = 0.0
    ondas: tuple = ()
    proprio: bool = False        # True: sem ilha; a janela desenha o corpo inteiro


@dataclass
class Cena:
    corpo: Corpo
    cartoes: list                # QRectF finais (sem destaque)
    sentido: int = 1             # +1 cartões abaixo do bonequinho, −1 acima
    raio: float = 18.0           # canto dos cartões
    pouso: int = 0               # índice do cartão onde o fio cai
    ordem: list = field(default_factory=list)   # distância (em cartões) até o pouso

    def __post_init__(self):
        if self.cartoes:
            bx = self.corpo.cx
            self.pouso = min(range(len(self.cartoes)),
                             key=lambda i: abs(self.cartoes[i].center().x() - bx))
            self.ordem = [abs(i - self.pouso) for i in range(len(self.cartoes))]
            r = self.cartoes[self.pouso]
            folga = self.raio + 14
            self.pouso_x = min(max(bx, r.left() + folga), r.right() - folga)

    pouso_x: float = 0.0
    @property
    def borda(self) -> float:
        """y da borda da fileira que olha para o bonequinho."""
        r = self.cartoes[0]
        return r.top() if self.sentido > 0 else r.bottom()

    @property
    def fileira(self) -> QRectF:
        r = QRectF(self.cartoes[0])
        for c in self.cartoes[1:]:
            r = r.united(c)
        return r


def corpo_da_ilha(rect: QRectF, q: dict, origem: QPointF = QPointF(0, 0)) -> Corpo:
    """A gotinha exatamente como a ilha desenha (rosto.desenhar) dentro de rect."""
    from hud.ilha import rosto
    escala = min(rect.width() / rosto.CAIXA.width(), rect.height() / rosto.CAIXA.height())
    sx, sy, dy, ondas = rosto.deformacao(q)
    centro = rect.center() + (QPointF(rosto.CENTRO.x(), rosto.CENTRO.y() + dy)
                              - rosto.CAIXA.center()) * escala - origem
    return Corpo(centro.x(), centro.y(), rosto.RX * q["largura"] * sx * escala,
                 rosto.RY * q["altura"] * sy * escala, q.get("incl", 0.0), tuple(ondas))


# ===================================================================== formas
# Cada forma: ("circulo", cx, cy, r) | ("capsula", ax, ay, r1, bx, by, r2)
#             | ("caixa", cx, cy, hx, hy, r) ; a união usa k (px) com a forma anterior.
@dataclass
class Quadro:
    formas: list                 # [(forma, k)] fora o corpo
    corpo: float = 0.0           # 0 = sem corpo no campo; 1 = corpo inteiro (k do pescoço)
    k_corpo: float = 8.0
    cartoes: list = field(default_factory=list)   # [(QRectF atual, revela 0..1, apagado 0..1)]
    escala_corpo: float = 1.0    # só no corpo próprio (sem ilha): nasce e some
    impulsos: tuple = ()


def _cartao_final(cena: Cena, i: int, destaque) -> tuple:
    """(cx, cy, hx, hy) do cartão i parado, com o destaque (sobe um pouco e cresce)."""
    r = cena.cartoes[i]
    d = destaque[i] if destaque else 0.0
    esc = 1 + 0.03 * d
    return r.center().x(), r.center().y() - 8 * d, r.width() / 2 * esc, r.height() / 2 * esc


def formas(cena: Cena, fase: str, t: float, destaque=None, apagado=None) -> Quadro:
    """O que existe no instante t da fase ("sair", "parado" ou "voltar")."""
    if fase == "parado":
        return _parado(cena, destaque, apagado)
    if fase == "voltar":
        return _voltar(cena, t, destaque, apagado)
    return _sair(cena, t)


def _parado(cena, destaque, apagado) -> Quadro:
    q = Quadro([])
    for i in range(len(cena.cartoes)):
        cx, cy, hx, hy = _cartao_final(cena, i, destaque)
        q.formas.append((("caixa", cx, cy, hx, hy, cena.raio), 0.0))
        q.cartoes.append((QRectF(cx - hx, cy - hy, 2 * hx, 2 * hy), 1.0,
                          apagado[i] if apagado else 0.0))
    return q


def _gota_puxada(cena: Cena, p: float):
    """A gota que estica para fora da gotinha: (centro x, y, raio, ponta y)."""
    c, s = cena.corpo, cena.sentido
    dist = c.ry * (0.30 + 0.78 * p)
    r = c.ry * (0.50 - 0.14 * p)
    return c.cx, c.cy + s * dist, r, c.cy + s * (dist + r * 0.55)


def _sair(cena: Cena, t: float) -> Quadro:
    c, s = cena.corpo, cena.sentido
    n = len(cena.cartoes)
    fil = cena.fileira
    borda = cena.borda
    lx = cena.pouso_x
    ly = borda + s * POCA
    q = Quadro([], corpo=1.0, k_corpo=c.ry * 0.75, impulsos=IMPULSO_SAIR)
    if c.proprio:
        q.escala_corpo = com_sobra(t / 0.32, 1.4)

    # ---- gota puxada e o fio (até soltar)
    p_puxa = suave(_p(t, PUXA))
    p_solta = _p(t, SOLTA)
    volta = suave(_p(t, (SOLTA[0] + 0.12, SOLTA[1] + 0.12)))      # a gota volta para o corpo
    gx, gy, gr, ponta = _gota_puxada(cena, p_puxa * (1 - volta))
    gr *= 1 - 0.55 * volta
    if gr > 0.6 and t < SOLTA[1] + 0.25:
        q.formas.append((("circulo", gx, gy, gr), 0.0))

    p_cai = _p(t, CAI)
    if p_cai > 0:
        queda = p_cai * p_cai                                   # gravidade: acelera
        cabeca_x = _lerp(c.cx, lx, suave(p_cai))
        cabeca_y = _lerp(ponta, ly, queda)
        rcab = 4.5 + 4.0 * min(1.0, p_cai * 1.4)
        if p_cai >= 1:                                          # já pousou: segue o cartão
            final = cena.cartoes[cena.pouso].center().x()
            cabeca_x = lx + _caixa_sair(cena, cena.pouso, t)[0] - final
        rtopo = gr * 0.62
        if p_solta <= 0:
            meio_x = _lerp(c.cx, cabeca_x, 0.55)
            meio_y = _lerp(ponta, cabeca_y, 0.55)
            q.formas.append((("capsula", gx, ponta - s * gr * 0.3, rtopo, meio_x, meio_y, FIO), 4.0))
            q.formas.append((("capsula", meio_x, meio_y, FIO, cabeca_x, cabeca_y, rcab), 4.0))
        else:
            # arrebenta num ponto a 40% do caminho; cada metade corre para o seu lado
            corte_y = _lerp(ponta, ly, 0.40)
            corte_x = _lerp(c.cx, cabeca_x, 0.40)
            sobe = suave(p_solta)
            desce = entra_rapido(min(1.0, p_solta * 1.25))
            fino = FIO * (1 - 0.55 * min(1.0, p_solta * 3))
            # metade de cima: encolhe para dentro da gota puxada
            ux = _lerp(corte_x, gx, sobe)
            uy = _lerp(corte_y, ponta, sobe)
            if sobe < 0.97:
                q.formas.append((("capsula", gx, ponta - s * gr * 0.3, rtopo * (1 - 0.4 * sobe),
                                  ux, uy, fino), 4.0))
                q.formas.append((("circulo", ux, uy, fino * 1.25 + 0.6 * (1 - sobe)), 3.0))
            # metade de baixo: cai no cartão
            lx2 = _lerp(corte_x, cabeca_x, desce)
            ly2 = _lerp(corte_y, ly, desce)
            if desce < 0.98:
                q.formas.append((("capsula", lx2, ly2, fino * 1.3, cabeca_x, ly, rcab * 0.9), 5.0))
        if p_cai < 1 or p_solta < 0.95:
            q.formas.append((("circulo", cabeca_x, cabeca_y, rcab), 6.0))

    # ---- a régua de leite: o fio bate e espalha de lado ao longo da fileira
    pe = sai_rapido(_p(t, ESPALHA))
    pa = suave(_p(t, AFINA))
    if t >= ESPALHA[0] and pa < 1:
        hx = _lerp(8.0, fil.width() / 2 - cena.raio * 0.7, pe)
        hy = _lerp(8.0, POCA, min(1.0, pe * 2)) * (1 - pa)
        if hy > 0.4:
            cx = _lerp(lx, fil.center().x(), pe)
            # afinando, a régua sobe um tiquinho: vira fios entre as quinas que arrebentam
            q.formas.append((("caixa", cx, borda + s * (hy - 5 * pa), hx, hy, hy), 6.0))
    # ---- os cartões escorrem da régua: gota pendurada que alarga e desce até o tamanho certo
    for i in range(n):
        ini, fim = _enche(cena, i)
        if t < ini:
            continue
        cx, cy, hx, hy = _caixa_sair(cena, i, t)
        pe2 = _p(t, (ini, fim))
        raio = _lerp(min(hx, hy) * 0.92, cena.raio, suave(pe2) ** 1.2)    # frente redonda
        q.formas.append((("caixa", cx, cy, hx, hy, raio), 9.0 if pa < 1 else 0.0))
        rev = suave(_p(t, _revela(cena, i)))
        q.cartoes.append((QRectF(cx - hx, cy - hy, 2 * hx, 2 * hy), rev, 0.0))
    # o corpo só fica no campo enquanto há pescoço ligado nele
    if t > SOLTA[1] + 0.35:
        q.corpo = 0.0
    return q


def _enche(cena, i):
    a = ENCHE0 + ENCHE_ATRASO * cena.ordem[i]
    return a, a + ENCHE_DUR


def _revela(cena, i):
    a = REVELA0 + REVELA_ATRASO * cena.ordem[i]
    return a, a + REVELA_DUR


def _caixa_sair(cena: Cena, i: int, t: float) -> tuple:
    """(cx, cy, hx, hy) do cartão i na fase sair: gota pendurada na régua → cartão cheio."""
    final = cena.cartoes[i]
    p = _p(t, _enche(cena, i))
    hx = _lerp(POCA, final.width() / 2, sai_rapido(min(1.0, p * 1.5)))
    hx -= final.width() * 0.025 * math.sin(math.pi * p)          # afina enquanto desce
    hy = _lerp(POCA, final.height() / 2, com_sobra(p))
    return final.center().x(), cena.borda + cena.sentido * hy, hx, hy


def _voltar(cena: Cena, t: float, destaque, apagado) -> Quadro:
    c, s = cena.corpo, cena.sentido
    n = len(cena.cartoes)
    q = Quadro([], corpo=0.0, k_corpo=c.ry * 0.8, impulsos=IMPULSO_VOLTAR)
    gx0, gy0 = cena.pouso_x, cena.borda + s * 16
    pa = suave(_p(t, APAGA))
    k = _lerp(2.0, 22.0, suave(_p(t, (JUNTA[0], JUNTA[0] + 0.3))))
    if c.proprio:
        q.escala_corpo = 1 - suave(_p(t, (ENGOLE[1] - 0.1, DURACAO_VOLTAR)))
    # os cartões viram gotas e correm para o ponto onde o fio caiu
    for i in range(n):
        cx, cy, hx, hy = _cartao_final(cena, i, destaque)
        atraso = 0.05 * cena.ordem[i]
        pi_ = _p(t, (JUNTA[0] + atraso, JUNTA[1] + atraso))
        if pi_ < 1:
            e, r = suave(pi_), suave(min(1.0, pi_ * 1.25)) ** 0.8
            alvo = 13.0
            nx, ny = _lerp(cx, gx0, e), _lerp(cy, gy0, e)
            nhx, nhy = _lerp(hx, alvo, r), _lerp(hy, alvo, r)
            raio = _lerp(cena.raio, min(nhx, nhy), min(1.0, r * 1.3))
            q.formas.append((("caixa", nx, ny, nhx, nhy, raio), k))
            # correndo, a gota estica: um rabinho que afina para trás
            dx, dy = gx0 - cx, gy0 - cy
            dist = math.hypot(dx, dy)
            if dist > 30 and 0.05 < pi_ < 0.97:
                cauda = min(55.0, dist * 0.22) * math.sin(math.pi * pi_) ** 1.5
                rc = min(nhx, nhy) * 0.7
                q.formas.append((("capsula", nx, ny, rc, nx - dx / dist * cauda,
                                  ny - dy / dist * cauda, max(3.5, rc * 0.3)), 10.0))
        q.cartoes.append((QRectF(cx - hx, cy - hy, 2 * hx, 2 * hy), 1 - pa,
                          apagado[i] if apagado else 0.0))
    # juntou: uma gota só, que sobe acelerando até a gotinha
    psobe = _p(t, SOBE)
    nasce = suave(_p(t, (JUNTA[1] - 0.12, JUNTA[1] + 0.05)))      # nasce dentro da gota do pouso
    _, _, _, ponta = _gota_puxada(cena, 0.85)
    sobe = entra_rapido(psobe) * 0.8 + 0.2 * psobe
    gx, gy = _lerp(gx0, c.cx, suave(psobe)), _lerp(gy0, ponta, sobe)
    raio = _lerp((12.0 + 2.5 * n) * nasce, c.ry * 0.42, sobe)
    if raio > 4 and psobe < 1:
        q.formas.append((("circulo", gx, gy, raio), k))
    # a gotinha estica para buscar a gota e engole
    ext = suave(_p(t, (SOBE[0] - 0.10, SOBE[0] + 0.22))) * (1 - suave(_p(t, ENGOLE)))
    if ext > 0.02:
        bx, by, br, ponta_ext = _gota_puxada(cena, 0.85 * ext)
        q.formas.append((("circulo", bx, by, br * (0.6 + 0.4 * ext)), 10.0))
        if psobe < 1:
            q.formas.append((("capsula", bx, ponta_ext - s * br * 0.3, br * 0.5 * ext,
                              gx, gy, FIO * 1.3), 5.0))
    if ext > 0.02 or (c.proprio and q.escala_corpo > 0.02):
        q.corpo = 1.0
    return q


# ===================================================================== campo
def _smin(a, b, k):
    if k <= 0.01:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b + (a - b) * h - k * h * (1.0 - h)


def _caixa_de(forma, folga):
    tipo = forma[0]
    if tipo == "circulo":
        _, cx, cy, r = forma
        return cx - r - folga, cy - r - folga, cx + r + folga, cy + r + folga
    if tipo == "caixa":
        _, cx, cy, hx, hy, _r = forma
        return cx - hx - folga, cy - hy - folga, cx + hx + folga, cy + hy + folga
    _, ax, ay, r1, bx, by, r2 = forma
    r = max(r1, r2)
    return min(ax, bx) - r - folga, min(ay, by) - r - folga, max(ax, bx) + r + folga, max(ay, by) + r + folga


def _sdf(forma, X, Y):
    tipo = forma[0]
    if tipo == "circulo":
        _, cx, cy, r = forma
        return np.hypot(X - cx, Y - cy) - r
    if tipo == "caixa":
        _, cx, cy, hx, hy, r = forma
        r = max(0.0, min(r, hx, hy))
        qx = np.abs(X - cx) - (hx - r)
        qy = np.abs(Y - cy) - (hy - r)
        fora = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
        return fora + np.minimum(np.maximum(qx, qy), 0) - r
    # cápsula com raios diferentes nas pontas (iq: uneven capsule)
    _, ax, ay, r1, bx, by, r2 = forma
    vx, vy = bx - ax, by - ay
    h = math.hypot(vx, vy)
    if h < 1e-3 or abs(r1 - r2) >= h:
        return np.hypot(X - (ax if r1 >= r2 else bx), Y - (ay if r1 >= r2 else by)) - max(r1, r2)
    ux, uy = vx / h, vy / h
    px, py = X - ax, Y - ay
    ly = px * ux + py * uy
    lx = np.abs(px * -uy + py * ux)
    b = (r1 - r2) / h
    a = math.sqrt(1 - b * b)
    k = -b * lx + a * ly
    meio = lx * a + ly * b - r1
    return np.where(k < 0, np.hypot(lx, ly) - r1,
                    np.where(k > a * h, np.hypot(lx, ly - h) - r2, meio))


def _sdf_corpo(c: Corpo, X, Y, encolhe: float = 1.2, escala: float = 1.0):
    """Distância (px, aproximada) até a borda da gotinha com as ondas da ilha."""
    dx, dy = X - c.cx, Y - c.cy
    if c.giro:
        g = math.radians(-c.giro)
        dx, dy = dx * math.cos(g) - dy * math.sin(g), dx * math.sin(g) + dy * math.cos(g)
    rx, ry = max(1e-3, c.rx * escala), max(1e-3, c.ry * escala)
    nx, ny = dx / rx, dy / ry
    rho = np.hypot(nx, ny)
    th = np.arctan2(ny, nx)
    r = np.ones_like(th)
    for k, amp, fase in c.ondas:
        r += amp * np.cos(k * th - fase)
    r = np.clip(r, 0.86, 1.14)
    raio_dir = np.hypot(rx * np.cos(th), ry * np.sin(th))
    return (rho - r) * raio_dir + encolhe


class Campo:
    """O campo de distância de uma janela de w × h px, calculado em 1/RES."""

    def __init__(self, w: int, h: int, res: int = RES):
        self.w, self.h, self.res = int(w), int(h), res
        self.gw, self.gh = -(-self.w // res), -(-self.h // res)
        xs = (np.arange(self.gw, dtype=np.float32) + 0.5) * res - 0.5
        ys = (np.arange(self.gh, dtype=np.float32) + 0.5) * res - 0.5
        self.X, self.Y = np.meshgrid(xs, ys)
        # tabela distância codificada (0..255) -> opacidade, antisserrilhado de ~1 px
        e = np.arange(256, dtype=np.float32)
        d = (128.0 - e) / 16.0
        self._tabela = (np.clip(0.5 - d, 0, 1) * 255 + 0.5).astype(np.uint8)

    def _fatia(self, x0, y0, x1, y1):
        r = self.res
        i0 = max(0, int(x0 / r - 0.5))
        i1 = min(self.gw, int(math.ceil(x1 / r + 0.5)) + 1)
        j0 = max(0, int(y0 / r - 0.5))
        j1 = min(self.gh, int(math.ceil(y1 / r + 0.5)) + 1)
        if i1 <= i0 or j1 <= j0:
            return None
        return slice(j0, j1), slice(i0, i1)

    def calcular(self, cena: Cena, quadro: Quadro):
        """(D, M): distância assinada (px) e máscara 0..1 (por dentro do corpo da ilha, só o
        pedaço do pescoço aparece: o resto do corpo quem desenha é a própria ilha)."""
        D = np.full((self.gh, self.gw), LONGE, dtype=np.float32)
        caixa = None
        for forma, k in quadro.formas:
            folga = LONGE + k + 2
            fat = self._fatia(*_caixa_de(forma, folga))
            if fat is None:
                continue
            d = _sdf(forma, self.X[fat], self.Y[fat])
            D[fat] = _smin(D[fat], d, k)
            caixa = _unir(caixa, fat)
        M = None
        c = cena.corpo
        if quadro.corpo > 0 and (c.proprio or quadro.formas):
            esc = quadro.escala_corpo if c.proprio else 1.0
            if esc > 0.02:
                folga = LONGE + quadro.k_corpo + 2
                r = max(c.rx, c.ry) * 1.2 * max(1.0, esc)
                fat = self._fatia(c.cx - r - folga, c.cy - r - folga, c.cx + r + folga, c.cy + r + folga)
                if fat is not None:
                    X, Y = self.X[fat], self.Y[fat]
                    db = _sdf_corpo(c, X, Y, 0.0 if c.proprio else 1.2, esc)
                    resto = D[fat].copy()
                    D[fat] = _smin(resto, db, quadro.k_corpo)
                    caixa = _unir(caixa, fat)
                    if not c.proprio:
                        # dentro do corpo: só perto do pescoço e perto da beirada, sumindo suave
                        prof = np.clip(-db, 0, None)
                        perto = np.clip(1 - resto / (quadro.k_corpo * 1.1), 0, 1)
                        beira = np.clip((0.55 * c.ry - prof) / (0.35 * c.ry), 0, 1)
                        m = np.where(db > 0, 1.0, perto * perto * beira).astype(np.float32)
                        M = (fat, m)
        np.clip(D, -200, LONGE, out=D)
        return D, M, caixa

    def desenhar(self, painter: QPainter, cena: Cena, quadro: Quadro):
        """Pinta a sombra e o líquido do quadro (coordenadas da janela)."""
        D, M, caixa = self.calcular(cena, quadro)
        if caixa is None:
            return
        sy, sx = caixa
        D = D[sy, sx]
        mascara = None
        if M is not None:
            (fy, fx), m = M
            mascara = np.ones_like(D)
            ay0, ax0 = fy.start - sy.start, fx.start - sx.start
            mascara[ay0:ay0 + m.shape[0], ax0:ax0 + m.shape[1]] = m
        r = self.res
        x0, y0 = sx.start * r, sy.start * r
        gh, gw = D.shape

        # ---- sombra: a própria distância, deslocada para baixo e bem macia (tabela)
        desl = max(1, int(round(SOMBRA_DESLOCA / r)))
        Ds = np.full_like(D, LONGE)
        Ds[desl:, :] = D[:-desl, :]
        Ds[D < 0] = LONGE                           # debaixo do leite não precisa
        a = _SOMBRA[np.clip(Ds * 4 + 64, 0, 255).astype(np.uint8)]
        if mascara is not None:
            a = (a * mascara).astype(np.uint8)
        sombra = np.zeros((gh, gw, 4), dtype=np.uint8)
        sombra[..., 3] = a
        img_sombra = _imagem(sombra, QImage.Format_ARGB32_Premultiplied)

        # ---- cor do leite: a parte que só depende da profundidade sai de uma tabela;
        # reflexo e luz que atravessa (dependem da direção da borda) só na faixa da beirada
        prof_i = np.clip(-D * 4, 0, 255).astype(np.uint8)
        cor = _COR32[prof_i].view(np.uint8).reshape(gh, gw, 4)     # BGRA
        faixa = (D > -9.0) & (D < 1.5)
        if faixa.any():
            gy, gx = np.gradient(D)
            gxf, gyf = gx[faixa], gy[faixa]
            luz = (gxf * LUZ[0] + gyf * LUZ[1]) / (np.hypot(gxf, gyf) + 1e-6)
            pf = np.clip(-D[faixa], 0, None)
            clarear = (np.exp(-((pf - 4.8) / 2.1) ** 2) * np.clip(luz, 0, 1) ** 2 * 0.95
                       + np.exp(-((pf - 2.8) / 1.4) ** 2) * np.clip(-luz, 0, 1) ** 1.5 * 0.7)
            clarear = np.clip(clarear, 0, 1)[:, None]
            base = cor[faixa][:, :3].astype(np.float32)
            cor[faixa, :3] = (base + (255 - base) * clarear).astype(np.uint8)
        if mascara is not None:
            cor = (cor * mascara[..., None]).astype(np.uint8)
        img_cor = _imagem(cor, QImage.Format_ARGB32_Premultiplied)

        # ---- borda nítida: a distância ampliada vira opacidade no tamanho final
        cod = np.clip(128 - D * 16, 0, 255).astype(np.uint8)
        grande = _imagem(cod, QImage.Format_Grayscale8).scaled(
            gw * r, gh * r, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        img_alfa = _imagem(self._tabela[_matriz(grande)], QImage.Format_Alpha8)

        camada = QImage(gw * r, gh * r, QImage.Format_ARGB32_Premultiplied)
        camada.fill(0)
        p = QPainter(camada)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawImage(QRectF(0, 0, gw * r, gh * r), img_cor)
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        p.drawImage(0, 0, img_alfa)
        p.end()

        painter.save()
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawImage(QRectF(x0, y0, gw * r, gh * r), img_sombra)
        painter.drawImage(QPointF(x0, y0), camada)
        painter.restore()


def _tabela_cor() -> np.ndarray:
    """Cor do leite (BGRA) pela profundidade: índice = px × 4 para dentro da borda."""
    prof = np.arange(256, dtype=np.float32) / 4
    aro = np.exp(-prof / 3.4)
    fundo = np.exp(-prof / 16.0)
    t = np.empty((256, 4), dtype=np.uint8)
    t[:, 2] = np.clip(253 - 57 * aro - 12 * fundo, 0, 255)
    t[:, 1] = np.clip(253 - 49 * aro - 9 * fundo, 0, 255)
    t[:, 0] = np.clip(254 - 34 * aro - 4 * fundo, 0, 255)
    t[:, 3] = 255
    return t


def _tabela_sombra() -> np.ndarray:
    """Opacidade da sombra pela distância deslocada: índice = px × 4 + 64."""
    d = (np.arange(256, dtype=np.float32) - 64) / 4
    return (np.clip(1 - (d + 1.5) / 15.0, 0, 1) ** 2 * SOMBRA_FORCA * 255).astype(np.uint8)


_COR = _tabela_cor()
_COR32 = _COR.view(np.uint32).reshape(256)
_SOMBRA = _tabela_sombra()


def area(quadro: Quadro) -> float:
    """Área (px²) da caixa que junta todas as formas: a janela escolhe a resolução do campo."""
    caixas = [_caixa_de(f, LONGE) for f, _ in quadro.formas]
    if not caixas:
        return 0.0
    x0 = min(c[0] for c in caixas)
    y0 = min(c[1] for c in caixas)
    x1 = max(c[2] for c in caixas)
    y1 = max(c[3] for c in caixas)
    return (x1 - x0) * (y1 - y0)


def _unir(a, b):
    if a is None:
        return b
    (ay, ax), (by, bx) = a, b
    return (slice(min(ay.start, by.start), max(ay.stop, by.stop)),
            slice(min(ax.start, bx.start), max(ax.stop, bx.stop)))


def _imagem(arr: np.ndarray, formato) -> QImage:
    arr = np.ascontiguousarray(arr)
    h, w = arr.shape[:2]
    bpl = arr.strides[0]
    img = QImage(arr.data, w, h, bpl, formato)
    return img.copy()             # a QImage passa a ter os próprios bytes


def _matriz(img: QImage) -> np.ndarray:
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * h).reshape(h, bpl)
    return buf[:, :w]
