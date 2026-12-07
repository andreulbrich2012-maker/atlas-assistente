"""O bonequinho do mapinha: a gotinha de olhos com perninhas, andando sozinha.

Máquina de estados simples, em Python puro (sem Qt), para testar sem tela. Nada aqui chama
o Haiku: o boneco decide sozinho com um sorteio de pesos.

Estados:
  parado      respira (sobe e desce 1 px) por 1–2,5 s
  andando     anda até um ponto da superfície em que está (chão ou plataforma)
  pulando     pulo balístico até outra superfície (o parkour é uma sequência de pulos)
  pulinho     pulinho no lugar (comemorando)
  sentado     senta com as perninhas para frente por 3–6 s
  olhando     olha para um lado, para o outro e para cima
  conversando o Atlas está falando: para (terminando o pulo antes), olha para a frente e a
              boquinha mexe com o volume da voz

Coordenadas do quadro de 320x180: x da esquerda para a direita, y de cima para baixo; o
(x, y) do boneco é o meio dos pés.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Optional

LARGURA, ALTURA = 320, 180
CHAO = 156                      # y do chão (topo da grama)
GRAVIDADE = 420.0               # px/s²
VELOCIDADE = 34.0               # px/s andando
MARGEM = 10                     # o boneco não sai do quadro


@dataclass(frozen=True)
class Superficie:
    x0: float
    x1: float
    y: float

    def contem(self, x: float) -> bool:
        return self.x0 <= x <= self.x1


# índice 0 = chão; o resto são as plataformas do parkour (escada até a mais alta e uma descida)
SUPERFICIES = (
    Superficie(MARGEM, LARGURA - MARGEM, CHAO),
    Superficie(36, 76, 132),
    Superficie(96, 128, 112),
    Superficie(146, 178, 92),
    Superficie(200, 234, 108),
    Superficie(254, 292, 128),
)
BANCO_X = 214                   # um toquinho no chão onde ele gosta de sentar

ESTADOS = ("parado", "andando", "pulando", "pulinho", "sentado", "olhando", "conversando")

PESOS = {
    "conversa": {"andando": 34, "pulando": 26, "pulinho": 6, "sentado": 10, "olhando": 14, "parado": 10},
    # modo estudo (Ultron): sério, sem gracinha; anda pouco e senta mais
    "estudo": {"andando": 26, "pulando": 0, "pulinho": 0, "sentado": 34, "olhando": 22, "parado": 18},
}


def pode_pular(de: Superficie, para: Superficie) -> bool:
    """Dá para pular de uma superfície para a outra? (sobe até 44 px, vão até 96 px)"""
    if de == para or para.y < de.y - 44:
        return False
    if para.y == CHAO:                      # descer para o chão sempre dá
        return True
    vao = max(para.x0 - de.x1, de.x0 - para.x1, 0)
    return vao <= 96


class Boneco:
    def __init__(self, sorteio: Optional[random.Random] = None, modo: str = "conversa",
                 x: float = 60.0):
        self.r = sorteio or random.Random()
        self.modo = modo
        self.x, self.y = float(x), float(CHAO)
        self.vx = self.vy = 0.0
        self.dir = 1                       # 1 olha para a direita, -1 esquerda, 0 de frente
        self.sup = 0                       # índice da superfície onde está (None no ar)
        self.estado = "parado"
        self.tempo = 0.0                   # há quanto tempo está no estado
        self.duracao = 1.0
        self.alvo_x = self.x
        self.alvo_sup: Optional[int] = None
        self.combo = 0                     # pulos que ainda faltam no parkour
        self.amasso = 0.0                  # s de "amassado" depois de cair
        self.olhar = (0, 0)                # para onde os olhos apontam (-1..1 em x, y)
        self.piscar_em = self.r.uniform(2.0, 5.0)
        self.piscando = 0.0
        self.passo_anim = 0.0              # fase da perninha andando
        self.relogio = 0.0
        self.visitados: set = {"parado"}
        self.falando = False

    # ------------------------------------------------------------------ decisões
    def _entrar(self, estado: str, duracao: float = 1.0):
        self.estado = estado
        self.tempo = 0.0
        self.duracao = duracao
        self.visitados.add(estado)

    def _escolher(self):
        """Sorteia a próxima coisa a fazer (pesos do modo)."""
        if self.combo > 0 and self._pular_para_algum_lugar(parkour=True):
            return
        pesos = dict(PESOS.get(self.modo, PESOS["conversa"]))
        if self.sup != 0:
            pesos["sentado"] = pesos["sentado"] // 2      # senta mais no chão (no toquinho)
            pesos["pulando"] = pesos["pulando"] * 2 if pesos["pulando"] else 0
        nomes = [n for n, p in pesos.items() if p > 0]
        escolha = self.r.choices(nomes, [pesos[n] for n in nomes])[0]
        if escolha == "andando":
            s = SUPERFICIES[self.sup]
            alvo = self.r.uniform(s.x0 + 4, s.x1 - 4)
            if self.sup == 0 and self.r.random() < 0.25:
                alvo = BANCO_X                              # vai até o toquinho
            if abs(alvo - self.x) < 6:
                alvo = s.x0 + 4 if self.x - s.x0 > s.x1 - self.x else s.x1 - 4
            self.alvo_x = alvo
            self.dir = 1 if alvo > self.x else -1
            self._entrar("andando", 99.0)
        elif escolha == "pulando":
            if self.sup == 0 and self.r.random() < 0.6:
                self.combo = self.r.randint(1, 4)           # parkour: vários pulos seguidos
            if not self._pular_para_algum_lugar(parkour=self.combo > 0):
                self._entrar("pulinho", 0.0)
                self._pulinho()
        elif escolha == "pulinho":
            self._entrar("pulinho", 0.0)
            self._pulinho()
        elif escolha == "sentado":
            self.dir = 0
            self._entrar("sentado", self.r.uniform(3.0, 6.0))
        elif escolha == "olhando":
            self._entrar("olhando", self.r.uniform(2.0, 3.2))
        else:
            self._entrar("parado", self.r.uniform(1.0, 2.5))

    def _pulinho(self):
        self.vy = -110.0
        self.vx = 0.0
        self.alvo_sup = self.sup
        self.sup = None

    def _pular_para_algum_lugar(self, parkour: bool = False) -> bool:
        de = SUPERFICIES[self.sup]
        opcoes = [i for i, s in enumerate(SUPERFICIES) if i != self.sup and pode_pular(de, s)]
        if parkour:
            # no parkour prefere subir ou ir para a plataforma vizinha, não voltar ao chão
            subir = [i for i in opcoes if i != 0]
            if subir:
                opcoes = subir
        if not opcoes:
            self.combo = 0
            return False
        # as mais perto têm mais chance
        pesos = [1.0 / (1.0 + abs((SUPERFICIES[i].x0 + SUPERFICIES[i].x1) / 2 - self.x) / 40)
                 for i in opcoes]
        i = self.r.choices(opcoes, pesos)[0]
        s = SUPERFICIES[i]
        alvo_x = min(s.x1 - 4, max(s.x0 + 4, self.r.uniform(s.x0 + 6, s.x1 - 6)))
        self.combo = max(0, self.combo - 1)
        self._lancar(alvo_x, s.y, i)
        return True

    def _lancar(self, x1: float, y1: float, sup: int):
        """Pulo balístico que chega em (x1, y1) depois de T segundos."""
        dx, dy = x1 - self.x, y1 - self.y
        t = min(0.95, max(0.45, 0.45 + abs(dx) / 260 + max(0.0, -dy) / 220))
        self.vx = dx / t
        self.vy = (dy - 0.5 * GRAVIDADE * t * t) / t
        self.dir = 1 if dx > 0 else (-1 if dx < 0 else self.dir)
        self.alvo_sup = sup
        self.sup = None
        self._entrar("pulando", 0.0)

    # ------------------------------------------------------------------ passo
    def passo(self, dt: float, falando: bool = False):
        dt = min(dt, 0.1)                       # janela travou: não teleporta
        self.relogio += dt
        self.tempo += dt
        self.falando = falando
        self.amasso = max(0.0, self.amasso - dt)
        self._piscar(dt)

        if self.sup is None:                    # no ar: física até cair numa superfície
            self._voar(dt)
            return
        if falando:
            if self.estado != "conversando":
                self.combo = 0
                self._entrar("conversando", 0.0)
            self.dir = 0
            self.olhar = (0, 0)
            return
        if self.estado == "conversando":        # parou de falar: volta a passear daqui a pouco
            self._entrar("parado", self.r.uniform(0.6, 1.4))

        if self.estado == "andando":
            passo = VELOCIDADE * dt * (1 if self.alvo_x > self.x else -1)
            self.passo_anim += dt * 8
            if abs(self.alvo_x - self.x) <= abs(passo):
                self.x = self.alvo_x
                self._escolher()
            else:
                self.x += passo
        elif self.estado == "olhando":
            fase = self.tempo / max(self.duracao, 0.01)
            self.olhar = (-1, 0) if fase < 0.33 else ((1, 0) if fase < 0.66 else (0, -1))
            self.dir = self.olhar[0]
            if self.tempo >= self.duracao:
                self.olhar = (0, 0)
                self._escolher()
        elif self.tempo >= self.duracao:
            self.olhar = (0, 0)
            self._escolher()

    def _voar(self, dt: float):
        y_antes = self.y
        self.vy += GRAVIDADE * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.x = min(LARGURA - MARGEM, max(MARGEM, self.x))
        if self.vy <= 0:
            return
        # caindo: pousa na primeira superfície que cruzou de cima para baixo
        for i, s in enumerate(SUPERFICIES):
            if y_antes <= s.y + 0.01 and self.y >= s.y and s.contem(self.x):
                self._pousar(i)
                return
        if self.y >= CHAO:                       # segurança: nunca atravessa o chão
            self._pousar(0)

    def _pousar(self, i: int):
        s = SUPERFICIES[i]
        self.y = s.y
        self.x = min(s.x1, max(s.x0, self.x))
        self.vx = self.vy = 0.0
        self.sup = i
        self.alvo_sup = None
        self.amasso = 0.14
        if self.combo > 0 and not self.falando:
            self._entrar("parado", self.r.uniform(0.15, 0.35))   # respira e pula de novo
        else:
            self.combo = 0
            self._entrar("parado", self.r.uniform(0.5, 1.4))

    def _piscar(self, dt: float):
        if self.piscando > 0:
            self.piscando = max(0.0, self.piscando - dt)
            return
        self.piscar_em -= dt
        if self.piscar_em <= 0:
            self.piscando = 0.12
            self.piscar_em = self.r.uniform(2.0, 5.5)

    # ------------------------------------------------------------------ para desenhar
    def pose(self) -> dict:
        """Tudo o que o desenho precisa saber, sem física."""
        no_ar = self.sup is None
        if no_ar:
            pernas = "encolhidas" if self.vy < 40 else "abertas"
        elif self.estado == "andando":
            pernas = f"andar{int(self.passo_anim) % 4}"
        elif self.estado == "sentado":
            pernas = "sentado"
        else:
            pernas = "paradas"
        respira = 0
        if not no_ar and self.estado in ("parado", "conversando", "olhando"):
            respira = 1 if math.sin(self.relogio * 3.2) > 0.6 else 0
        if no_ar:
            esticar = 1 if self.vy < -60 else 0          # subindo: estica 1 px
        else:
            esticar = -1 if self.amasso > 0 else 0       # acabou de cair: amassa 1 px
        return {"x": self.x, "y": self.y, "dir": self.dir, "pernas": pernas,
                "respira": respira, "esticar": esticar, "olhar": self.olhar,
                "piscando": self.piscando > 0, "estado": self.estado,
                "sentado": self.estado == "sentado" and not no_ar}
