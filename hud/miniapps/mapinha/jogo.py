"""O joguinho de plataforma que o Atlas joga sozinho no "vamos conversar".

Python puro (sem Qt): física, "IA" e o andamento das fases, testável sem tela. Nada de Haiku.

Física (passo fixo DT, igual no jogo e na previsão da IA, então o que ela prevê acontece):
  gravidade, pulo com altura variável (segurar o botão = gravidade menor por até 0,3 s),
  colisão por eixo com varredura vertical (nunca atravessa o chão, mesmo com dt grande),
  plataformas móveis só pelo topo (carregam quem está em cima), espinhos, inimigos (pisar em
  cima mata o bicho e dá um quique; encostar de lado mata a gotinha), moedas e queda no buraco.

IA (Piloto), barata: só pensa quando está no chão, a cada ~0,1 s.
  1. Simula "continuar correndo" por 0,5 s. Se não morre nem cai, corre (e, se tiver moeda
     logo à frente, testa uns pulos para pegá-la).
  2. Se correr dá ruim (buraco, espinho, parede, bicho), testa 8 pulos (4 tempos de segurar x
     2 velocidades) simulando até pousar, e fica com o que pousa seguro mais longe.
  3. Se nenhum pulo serve: chega mais perto da beirada ou espera (plataforma móvel chegar,
     bicho virar). Às vezes hesita um pouquinho antes de um pulo grande e, de vez em quando,
     erra de propósito (pulo curto demais) para parecer gente jogando.

Pulo: agacha 2 passos (squash), decola esticado (stretch), poses de subida/topo/queda, poeira
ao sair e ao pousar; no "eu jogo" tem coyote time (COYOTE passos) e jump buffer (BUFFER).
Espadinha (madeira -> ferro -> ouro, sobe ao vencer o chefe do mundo; salva no progresso): golpe
de GOLPE passos com rastro, hit-stop, empurrão, faíscas. Slime grande se divide em dois; o chefe
fecha o portão da arena até cair. A IA golpeia quem está no alcance e espera/avança para lutar.

Progresso (fase atual, moedas totais, mortes, espada, acessórios já vistos) em <DADOS do Atlas>/mapinha.json.
Os acessórios (acessorios.py) vêm da amizade: a janela chama atualizar_amizade a cada 30 s.

Modo estudo (Jogo(estudo=True, quiz=...)): tema Ultron, 3 checkpoints por fase, progresso em
mapinha-estudo.json. Nos checkpoints (e em alguns trechos planos no meio) o jogo PAUSA e pede
uma questão ao quiz (quiz.py): estado "questao" (tudo congelado) -> "acertou" (pulinhos e o
checkpoint acende) ou "errou" (mostra a certa, a gotinha morre e volta ao último checkpoint;
o ponto rearma e pede outra questão). Sem baralho/cards, os pontos passam direto.
Quem joga: a IA (padrão, "Atlas joga") ou o usuário pelo teclado (humano=True, apertar()).
"""
from __future__ import annotations

import json
import math
import os
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from hud.miniapps.mapinha import fase as fase_mod
from hud.miniapps.mapinha.acessorios import GuardaRoupa
from hud.miniapps.mapinha.fase import ESPINHO, LINHAS, TILE, Fase

# ------------------------------------------------------------------ física
DT = 1 / 30                 # passo fixo (s)
G = 1000.0                  # gravidade (px/s²)
G_SEGURANDO = 480.0         # subindo com o botão segurado
SEGURA_MAX = 0.30           # s que dá para segurar
PULO_V = 235.0              # velocidade inicial do pulo
QUIQUE_V = 210.0            # quique ao pisar num bicho
VEL = 72.0                  # correndo (px/s)
QUEDA_MAX = 420.0
MEIA = 5                    # meia largura da caixa de colisão da gotinha
ALT = 18                    # altura da caixa
LIMITE_Y = LINHAS * TILE + 24   # passou daqui: caiu no buraco
FALANDO = 0.6               # o Atlas falando: o jogo anda a 60%

VIDAS = 3
MOLA_V = 380.0              # a mola joga ~72 px para cima

# o pulo bem animado: a IA agacha 2 quadros antes de sair do chão (a simulação dela também);
# o usuário (modo "eu jogo") sai na hora e ganha coyote time e jump buffer
AGACHA = 2                  # passos agachado antes do pulo (IA)
COYOTE = 4                  # passos depois de sair da beirada em que ainda dá para pular
BUFFER = 5                  # passos em que o pulo apertado no ar fica guardado
ESTICA = 3                  # passos esticado ao decolar
AMASSO = 4                  # passos amassado ao pousar

# a espadinha: (nome, dano, alcance em px na frente do corpo)
ESPADAS = (("madeira", 1, 12), ("ferro", 2, 14), ("ouro", 3, 17))
NOME_ESPADA = {"madeira": "ESPADA DE MADEIRA", "ferro": "ESPADA DE FERRO", "ouro": "ESPADA DE OURO"}
GOLPE = 8                   # passos do golpe: 0-1 ergue, 2-4 arco (acerta), 5-7 volta
GOLPE_ATIVO = (2, 4)
RECARGA = 9                 # passos entre um golpe e outro
HITSTOP = 3                 # passos congelados quando acerta (o "peso" do golpe)


@dataclass
class Corpo:
    x: float
    y: float                 # pés
    vx: float = 0.0
    vy: float = 0.0
    chao: bool = True
    plat: Optional[int] = None   # índice da plataforma móvel em que está
    segura: float = 0.0          # quanto ainda dá para segurar o pulo

    def copia(self) -> "Corpo":
        return Corpo(self.x, self.y, self.vx, self.vy, self.chao, self.plat, self.segura)


def pular(c: Corpo, v: float = PULO_V):
    c.vy = -v
    c.chao = False
    c.plat = None
    c.segura = SEGURA_MAX


def _linhas_do_corpo(y: float) -> range:
    return range(int(math.floor((y - ALT) / TILE)), int(math.floor((y - 0.001) / TILE)) + 1)


def _mover_x(c: Corpo, f: Fase, dx: float):
    if dx == 0:
        return
    nx = c.x + dx
    if dx > 0:
        col = int(math.floor((nx + MEIA - 0.001) / TILE))
        if any(f.solido(col, lin) for lin in _linhas_do_corpo(c.y)):
            nx = col * TILE - MEIA
    else:
        col = int(math.floor((nx - MEIA) / TILE))
        if any(f.solido(col, lin) for lin in _linhas_do_corpo(c.y)):
            nx = (col + 1) * TILE + MEIA
    c.x = nx


def _colunas(x: float) -> range:
    return range(int(math.floor((x - MEIA) / TILE)), int(math.floor((x + MEIA - 0.001) / TILE)) + 1)


def _apoio(c: Corpo, f: Fase, t: float) -> tuple:
    """(tem chão embaixo dos pés?, índice da plataforma móvel ou None) no tempo t."""
    if abs(c.y / TILE - round(c.y / TILE)) < 1e-6:
        lin = int(round(c.y / TILE))
        if any(f.solido(col, lin) for col in _colunas(c.x)):
            return True, None
    for i, m in enumerate(f.moveis):
        if abs(c.y - m.y) < 1e-6:
            mx = m.x(t)
            if c.x + MEIA > mx and c.x - MEIA < mx + m.larg:
                return True, i
    return False, None


def passo_fisico(c: Corpo, f: Fase, t: float, vx: float, segurando: bool,
                 vivos: set, moedas_pegas: Optional[set] = None) -> list:
    """Avança o corpo um passo DT a partir do tempo t. Devolve os eventos:
    ("moeda", i), ("pisou", i), ("morreu", "buraco"|"espinho"|"bicho"), ("pousou", None)."""
    ev = []
    t1 = t + DT
    # a plataforma móvel carrega quem está em cima
    if c.chao and c.plat is not None:
        m = f.moveis[c.plat]
        _mover_x(c, f, m.x(t1) - m.x(t))
    c.vx = vx
    _mover_x(c, f, vx * DT)
    if f.portao is not None and f.chefe in vivos and c.x > f.portao - MEIA:
        c.x = f.portao - MEIA                              # portão da arena fechado
    if c.chao:
        ok, plat = _apoio(c, f, t1)
        if ok:
            c.plat = plat
            c.vy = 0.0
        else:
            c.chao, c.plat, c.vy, c.segura = False, None, 0.0, 0.0
    if not c.chao:
        g = G_SEGURANDO if (segurando and c.vy < 0 and c.segura > 0) else G
        c.segura = max(0.0, c.segura - DT)
        c.vy = min(QUEDA_MAX, c.vy + g * DT)
        y0, y1 = c.y, c.y + c.vy * DT
        if c.vy > 0:                                       # caindo: varre as linhas cruzadas
            pouso, plat = None, None
            l0 = int(math.ceil((y0 - 0.01) / TILE))
            l1 = int(math.floor(y1 / TILE))
            cols = _colunas(c.x)
            for lin in range(l0, l1 + 1):
                if any(f.solido(col, lin) for col in cols):
                    pouso = lin * TILE
                    break
            for i, m in enumerate(f.moveis):
                if y0 - 0.01 <= m.y <= y1 and (pouso is None or m.y < pouso):
                    mx = m.x(t1)
                    if c.x + MEIA > mx and c.x - MEIA < mx + m.larg:
                        pouso, plat = m.y, i
            if pouso is not None:
                c.y, c.vy, c.chao, c.plat, c.segura = pouso, 0.0, True, plat, 0.0
                ev.append(("pousou", None))
            else:
                c.y = y1
        else:                                              # subindo: bate a cabeça
            topo0, topo1 = y0 - ALT, y1 - ALT
            bateu = None
            cols = _colunas(c.x)
            for lin in range(int(math.floor((topo0 - 0.001) / TILE)), int(math.floor(topo1 / TILE)) - 1, -1):
                if (lin + 1) * TILE > topo0 + 0.001:
                    continue                               # linha onde o corpo já está
                if any(f.solido(col, lin) for col in cols):
                    bateu = (lin + 1) * TILE
                    break
            if bateu is not None:
                c.y, c.vy, c.segura = bateu + ALT, 0.0, 0.0
            else:
                c.y = y1
    if c.chao and vx and f.molas:                          # mola (andando por cima): lá vai ele
        for i, m in enumerate(f.molas):
            if abs(m.x - c.x) < MEIA + 2 and abs(c.y - m.y) < 1e-6:
                pular(c, MOLA_V)
                c.segura = 0.0
                ev.append(("mola", i))
                break
    # perigos
    if c.y > LIMITE_Y:
        ev.append(("morreu", "buraco"))
        return ev
    for col in _colunas(c.x):
        for lin in _linhas_do_corpo(c.y):
            if f.tile(col, lin) == ESPINHO:
                ex0, ey0 = col * TILE + 1, lin * TILE + 3
                if c.x + MEIA > ex0 and c.x - MEIA < ex0 + 6 and c.y > ey0 and c.y - ALT < ey0 + 5:
                    ev.append(("morreu", "espinho"))
                    return ev
    for i in vivos:
        b = f.inimigos[i]
        bx = b.x(t1)
        by = b.pe(t1)
        if abs(bx - c.x) < MEIA + b.MEIA - 1 and c.y > by - b.ALT and c.y - ALT < by:
            if c.vy > 0 and c.y - c.vy * DT <= by - b.ALT + 4:
                ev.append(("pisou", i))
                pular(c, QUIQUE_V)
                c.segura = 0.12
            elif c.vy < 0 and c.y <= by - b.ALT + 8:
                continue                                   # subindo do quique, por cima
            else:
                ev.append(("morreu", "bicho"))
                return ev
    if moedas_pegas is not None and f.moedas:
        for i in _moedas_perto(f, c.x):
            if i in moedas_pegas:
                continue
            mx, my = f.moedas[i]
            if abs(mx - c.x) < MEIA + 3 and c.y - ALT - 3 < my < c.y + 3:
                ev.append(("moeda", i))
    return ev


def _moedas_perto(f: Fase, x: float) -> range:
    import bisect
    xs = getattr(f, "_xs_moedas", None)
    if xs is None:
        xs = [m[0] for m in f.moedas]
        f._xs_moedas = xs
    return range(bisect.bisect_left(xs, x - 12), bisect.bisect_right(xs, x + 12))


def alcance(subida: float, vel: float = VEL, segurar: float = SEGURA_MAX) -> float:
    """Quanto um pulo anda para a frente até os pés voltarem à altura `subida` (px acima do
    ponto de partida; negativo = mais baixo) na descida. Campo vazio, física de verdade."""
    y, vy, s, x, tt = 0.0, -PULO_V, SEGURA_MAX, 0.0, 0.0
    while tt < 3:
        g = G_SEGURANDO if (tt < segurar and vy < 0 and s > 0) else G
        s = max(0.0, s - DT)
        vy = min(QUEDA_MAX, vy + g * DT)
        y += vy * DT
        x += vel * DT
        tt += DT
        if vy > 0 and -y <= subida:
            return x
    return x


def altura_max(segurar: float = SEGURA_MAX) -> float:
    y, vy, s, tt, menor = 0.0, -PULO_V, SEGURA_MAX, 0.0, 0.0
    while vy < 0:
        g = G_SEGURANDO if (tt < segurar and s > 0) else G
        s = max(0.0, s - DT)
        vy += g * DT
        y += vy * DT
        tt += DT
        menor = min(menor, y)
    return -menor


# ------------------------------------------------------------------ a "IA"
SEGURAR = (0, 3, 6, 9)          # passos segurando o pulo
VELS = (1.0, 0.6)
PENSAR = 0.1                    # s entre decisões (no chão)


@dataclass
class Plano:
    tipo: str = "correr"        # correr | parar | pulo
    vx: float = VEL
    segurar: int = 0            # passos de botão segurado
    passos: int = 0             # passos desde o pulo (negativo: agachado antes de pular)
    olhar: int = 0              # parado: para que lado olha (briga)


def _perto(f: Fase, vivos: set, x: float, folga: float = 110) -> set:
    """Só os bichos que podem chegar perto (a simulação fica barata)."""
    ini = f.inimigos
    return {i for i in vivos if ini[i].xa - folga < x < ini[i].xb + folga}


def _mais_perto(f: Fase, vivos: set, x: float, t: float) -> Optional[int]:
    melhor, dist = None, 1e9
    for i in vivos:
        d = abs(f.inimigos[i].x(t) - x)
        if d < dist:
            melhor, dist = i, d
    return melhor


def caixa_espada(c: Corpo, d: int, alcance: float) -> tuple:
    """(x0, x1, y0, y1) do arco da espada para o lado d."""
    if d > 0:
        x0, x1 = c.x + MEIA - 3, c.x + MEIA + alcance
    else:
        x0, x1 = c.x - MEIA - alcance, c.x - MEIA + 3
    return x0, x1, c.y - ALT - 7, c.y + 6


def acerta(caixa: tuple, b, t: float) -> bool:
    x0, x1, y0, y1 = caixa
    bx, by = b.x(t), b.pe(t)
    return bx + b.MEIA > x0 and bx - b.MEIA < x1 and by > y0 and by - b.ALT < y1


class Piloto:
    def __init__(self, rng: random.Random, erro: float = 0.07, hesita: float = 0.12):
        self.r = rng
        self.erro = erro
        self.hesita = hesita
        self.plano = Plano()
        self.proxima = 0.0
        self.esperando = 0.0         # há quanto tempo está parado esperando
        self.sem_erro_ate = 8.0      # não erra nos primeiros segundos
        self.hesitou_em = -99.0
        self.errou = 0
        self.simulacoes = 0          # para medir o custo
        self.alvo: Optional[int] = None      # o bicho com quem está brigando
        self.luta_desde = 0.0
        self.ignorar: dict = {}              # bicho -> até quando desiste de brigar com ele

    def simular(self, c0: Corpo, f: Fase, t: float, vivos: set, pegas: set, tipo: str,
                vx: float, segurar: int = 0, duracao: float = 1.6, ate_pousar: bool = True) -> dict:
        self.simulacoes += 1
        c = c0.copia()
        vivos = _perto(f, vivos, c.x)
        moedas = 0
        k0 = 0

        def morreu(i):
            quem = _mais_perto(f, vivos, c.x, t + k0 * DT) if i == "bicho" else None
            return {"ok": False, "motivo": i, "x": c.x, "moedas": moedas, "quem": quem}

        if tipo == "pulo":                                # agacha (igual ao jogo) e pula
            for k in range(AGACHA):
                for nome, i in passo_fisico(c, f, t + k * DT, 0.0, False, vivos, pegas):
                    if nome == "morreu":
                        return morreu(i)
                    if nome == "moeda":
                        moedas += 1
            k0 = AGACHA
            if c.chao:
                pular(c)
        pousou_x = None
        depois = 0
        n = int(duracao / DT)
        voou = False                                      # a mola jogou para cima (correr)
        k = 0
        while k < n:
            entrada = vx if pousou_x is None else 0.0
            ev = passo_fisico(c, f, t + (k0 + k) * DT, entrada, k < segurar, vivos, pegas)
            for nome, i in ev:
                if nome == "morreu":
                    return morreu(i)
                if nome == "pisou" and f.inimigos[i].hp <= 1:
                    vivos.discard(i)
                if nome == "moeda":
                    moedas += 1
                if nome == "mola" and tipo != "pulo" and not voou:
                    voou = True
                    n = max(n, k + 60)
            if tipo == "pulo" and ate_pousar:
                if pousou_x is None and c.chao and k > 0:
                    pousou_x = c.x
                elif pousou_x is not None:
                    depois += 1
                    if depois >= 6:                       # ficou 0,2 s parado em pé: seguro
                        return {"ok": True, "x": pousou_x, "moedas": moedas}
            elif voou and c.chao and k > 2 and k >= int(duracao / DT) - 1:
                break
            k += 1
        if tipo == "pulo":
            return {"ok": False, "motivo": "ar", "x": c.x, "moedas": moedas}
        return {"ok": c.chao, "motivo": "" if c.chao else "cai", "x": c.x, "moedas": moedas}

    def decidir(self, c: Corpo, f: Fase, t: float, vivos: set, pegas: set):
        """Escolhe o próximo plano (só no chão)."""
        self.plano = Plano("correr", VEL)
        correr = self.simular(c, f, t, vivos, pegas, "correr", VEL, duracao=0.5)
        andou = correr["x"] - c.x
        if correr["ok"] and andou > VEL * 0.5 * 0.4:
            self.esperando = 0.0
            self.alvo = None
            self.proxima = t + PENSAR
            if self._moeda_a_frente(c, f, pegas):
                melhor = self._melhor_pulo(c, f, t, vivos, pegas, so_com_moeda=True)
                if melhor is not None:
                    self._pular(melhor)
            return
        # correr dá ruim: se é um bicho no caminho (ou o chefe), briga com a espada
        if c.x >= f.bandeira - 4:
            self.plano = Plano("parar", 0.0)
            return
        quem = correr.get("quem")
        if quem is None and f.chefe is not None and f.chefe in vivos and \
                abs(f.inimigos[f.chefe].x(t) - c.x) < 200:
            quem = f.chefe
        if quem is not None and self._lutar(c, f, t, vivos, pegas, quem):
            return
        melhor = self._melhor_pulo(c, f, t, vivos, pegas)
        if melhor is not None:
            if self.r.random() < self.hesita and t - self.hesitou_em > 6:
                self.hesitou_em = t                       # mede o pulo antes ("hmm...")
                self.plano = Plano("parar", 0.0)
                self.proxima = t + self.r.uniform(0.3, 0.7)
                return
            if t >= self.sem_erro_ate and self.r.random() < self.erro:
                ruim = self._pulo_errado(c, f, t, vivos, pegas)
                if ruim is not None:
                    self.errou += 1
                    self.sem_erro_ate = t + 20
                    self._pular(ruim)
                    return
            self._pular(melhor)
            return
        # nenhum pulo serve agora: chega mais perto ou espera
        perto = self.simular(c, f, t, vivos, pegas, "correr", VEL, duracao=0.15)
        if perto["ok"] and perto["x"] - c.x > 2:
            self.plano = Plano("correr", VEL)
            self.proxima = t + 2 * DT
        else:
            self.plano = Plano("parar", 0.0)
            self.esperando += 2 * DT
            self.proxima = t + 2 * DT
            if self.esperando > 8:                        # empacou: dá uns passos para trás
                self.plano = Plano("correr", -VEL * 0.6)
                self.proxima = t + 0.5
                self.esperando = 0.0

    def _lutar(self, c: Corpo, f: Fase, t: float, vivos: set, pegas: set, quem: int) -> bool:
        """Briga com o bicho `quem`: espera ele vir (a espada sai sozinha quando ele entra no
        alcance, ver Jogo._jogar) ou chega mais perto. False = desistiu (tenta pular)."""
        b = f.inimigos[quem]
        if t < self.ignorar.get(quem, -1.0) and not b.chefe:
            return False
        if self.alvo != quem:
            self.alvo, self.luta_desde = quem, t
        elif t - self.luta_desde > 5 and not b.chefe:
            self.ignorar[quem] = t + 4                    # não dá para alcançar: pula
            self.alvo = None
            return False
        bx = b.x(t)
        dx = bx - c.x
        d = 1 if dx > 0 else -1
        if abs(dx) > 160:
            return False
        vindo = abs(b.x(t + 0.3) - c.x) < abs(dx) - 1
        self.esperando = 0.0
        self.proxima = t + 2 * DT
        if vindo and abs(dx) < 90:
            self.plano = Plano("parar", 0.0, olhar=d)
            return True
        ok = self.simular(c, f, t, vivos, pegas, "correr", d * VEL, duracao=0.2)
        if ok["ok"]:
            self.plano = Plano("correr", d * VEL)
        else:
            self.plano = Plano("parar", 0.0, olhar=d)
        return True

    def _candidatos(self):
        for s in SEGURAR:
            for v in VELS:
                yield s, v * VEL

    def _melhor_pulo(self, c, f, t, vivos, pegas, so_com_moeda=False):
        melhor, nota = None, -1e9
        for s, v in self._candidatos():
            r = self.simular(c, f, t, vivos, pegas, "pulo", v, s)
            if not r["ok"] or r["x"] < c.x + 4:
                continue
            if so_com_moeda and r["moedas"] == 0:
                continue
            n = r["x"] + 25 * r["moedas"] - 2 * s
            if n > nota:
                melhor, nota = (s, v), n
        return melhor

    def _pulo_errado(self, c, f, t, vivos, pegas):
        """Um pulo que cai no buraco ou no espinho (o erro "humano")."""
        for s, v in sorted(self._candidatos()):
            r = self.simular(c, f, t, vivos, pegas, "pulo", v, s)
            if not r["ok"] and r["motivo"] in ("buraco", "espinho") and r["x"] > c.x + 6:
                return s, v
        return None

    def _moeda_a_frente(self, c: Corpo, f: Fase, pegas: set) -> bool:
        import bisect
        _moedas_perto(f, c.x)
        xs = f._xs_moedas
        for i in range(bisect.bisect_left(xs, c.x + 6), bisect.bisect_right(xs, c.x + 44)):
            if i not in pegas and f.moedas[i][1] < c.y - 6:
                return True
        return False

    def _pular(self, escolha):
        s, v = escolha
        self.plano = Plano("pulo", v, s, -AGACHA)
        self.esperando = 0.0


# ------------------------------------------------------------------ progresso
PASTA_DADOS: Optional[Path] = None      # os testes trocam; None = a mesma pasta do estudo.py


def arquivo_progresso(nome: str = "mapinha.json") -> Path:
    base = PASTA_DADOS
    if base is None:
        from hud.miniapps.mapinha import estudo
        base = estudo.PASTA_DADOS
    if base is None:
        from config.ajustes import DADOS
        base = DADOS
    Path(base).mkdir(parents=True, exist_ok=True)
    return Path(base) / nome


def carregar_progresso(nome: str = "mapinha.json") -> dict:
    try:
        d = json.loads(arquivo_progresso(nome).read_text(encoding="utf-8"))
        return {"fase": max(1, int(d.get("fase", 1))), "moedas": max(0, int(d.get("moedas", 0))),
                "mortes": max(0, int(d.get("mortes", 0))),
                "acessorios": [str(a) for a in d.get("acessorios", [])][:20],
                "espada": max(0, min(len(ESPADAS) - 1, int(d.get("espada", 0))))}
    except Exception:
        return {"fase": 1, "moedas": 0, "mortes": 0, "espada": 0}


def salvar_progresso(d: dict, nome: str = "mapinha.json"):
    caminho = arquivo_progresso(nome)
    tmp = caminho.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, caminho)


# ------------------------------------------------------------------ o jogo
# estados: transicao (tela "FASE N") -> jogando -> morrendo -> renascendo -> jogando ...
#          -> vitoria (pegou a bandeira) -> transicao (próxima fase)
T_TRANSICAO = 1.8
T_VITORIA = 1.6
T_MORRENDO = 1.4
T_RENASCER = 1.0
T_ACERTOU = 1.5             # comemorando a questão certa
T_ERROU = 2.6               # mostrando a certa antes de morrer
CHECKPOINTS_ESTUDO = 3
ARQUIVO_ESTUDO = "mapinha-estudo.json"


class Jogo:
    def __init__(self, rng: Optional[random.Random] = None, progresso: Optional[dict] = None,
                 salvar: bool = True, erro: float = 0.07, estudo: bool = False, quiz=None):
        self.r = rng or random.Random()
        self.salvar_no_disco = salvar
        self.estudo = estudo
        self.quiz = quiz                 # quiz.Quiz (só no estudo)
        self.arquivo = ARQUIVO_ESTUDO if estudo else "mapinha.json"
        if estudo:
            erro = 0.0                   # estudando, a IA não erra de propósito
        self.humano = False              # True: o usuário joga pelo teclado
        self.teclas = {"esq": False, "dir": False, "pulo": False, "ataque": False}
        self._pulo_pedido = False
        self._ataque_pedido = False
        self._resposta_direta: Optional[dict] = None
        self.vx_atual = 0.0
        self.questao = None              # estudo.Questao na tela
        self.resposta: Optional[dict] = None    # o resultado mostrado (acertou/errou)
        self.ponto_atual: Optional[int] = None
        p = progresso if progresso is not None else (carregar_progresso(self.arquivo) if salvar else
                                                     {"fase": 1, "moedas": 0, "mortes": 0})
        self.numero = p["fase"]
        self.moedas_total = p["moedas"]
        self.mortes = p.get("mortes", 0)
        self.espada = max(0, min(len(ESPADAS) - 1, int(p.get("espada", 0) or 0)))
        self.roupa = GuardaRoupa(p.get("acessorios", []))
        self.erro = erro
        self.fases_completas = 0
        self.chefes_vencidos = 0
        self.abatidos = 0            # bichos derrotados (espada ou pisão)
        self.espadadas = 0           # golpes que acertaram
        self.passos = 0
        self.relogio = 0.0           # tempo de jogo (para animações)
        self.aviso, self.aviso_ate = "", 0.0
        self._acumulado = 0.0
        self.particulas: list = []   # [x, y, vx, vy, nasceu (relógio), vida, tipo, cor]
        self.hitstop = 0
        self._carregar(self.numero)

    # ---------------------------------------------------------------- fase
    def _carregar(self, numero: int):
        self.numero = numero
        self.fase = self._gerar(numero)
        self.t = 0.0                 # tempo da fase (move plataformas e bichos)
        self.vivos = set(range(len(self.fase.inimigos)))
        self.mortos_em: dict = {}    # bicho -> (relógio, x) em que morreu (animação)
        self.feridos: dict = {}      # bicho -> relógio da última espadada (pisca branco)
        self.molas_em: dict = {}     # mola -> relógio em que foi usada (encolhe)
        self.pegas: set = set()
        self.pegas_em: list = []     # (x, y, relógio) brilhinho da moeda
        self.moedas_fase = 0
        self.vidas = VIDAS
        self.checkpoint = 0
        self.piloto = Piloto(self.r, erro=self.erro)
        self.pontos_q = self._pontos_de_questao() if self.estudo else []
        self.feitos: set = set()     # pontos de questão já vencidos nesta fase
        self.questao, self.resposta, self.ponto_atual = None, None, None
        self.particulas = []
        self.chefe_caiu_em: Optional[float] = None
        self._nascer()
        self.estado = "transicao"
        self.tempo_estado = 0.0

    def _gerar(self, numero: int) -> Fase:
        if self.estudo:
            return fase_mod.gerar(numero, tema="ultron", n_checkpoints=CHECKPOINTS_ESTUDO)
        return fase_mod.gerar(numero)

    def _pontos_de_questao(self) -> list:
        """x de onde a gotinha para e aparece questão: todo checkpoint e, entre eles, às
        vezes um trecho plano (sem bicho) perto do meio. Sempre os mesmos para a fase."""
        f = self.fase
        rng = random.Random(f.numero * 31 + 7)
        pontos = [float(x) for x in f.checkpoints[1:]]
        limites = [f.checkpoints[0]] + list(f.checkpoints[1:]) + [f.bandeira - 6 * TILE]
        for a, b in zip(limites, limites[1:]):
            if b - a < 30 * TILE or rng.random() < 0.35:
                continue
            meio, melhor = (a + b) / 2, None
            for tipo, c0, c1 in f.trechos:
                if tipo != "plano" or c1 - c0 < 5:
                    continue
                x = (c0 + 2.5) * TILE
                if not (a + 0.25 * (b - a) <= x <= b - 0.25 * (b - a)):
                    continue
                if any(ini.xa - 2 * TILE <= x <= ini.xb + 2 * TILE for ini in f.inimigos):
                    continue
                if melhor is None or abs(x - meio) < abs(melhor - meio):
                    melhor = x
            if melhor is not None:
                pontos.append(melhor)
        return sorted(pontos)

    def responder(self, certo: bool):
        """Atalho (testes): resposta sem passar pelo quiz."""
        self._resposta_direta = {"ok": True, "certo": bool(certo)}

    def _nascer(self):
        x = self.fase.checkpoints[self.checkpoint]
        y = self.fase.topo_chao(x) or fase_mod.CHAO_PADRAO * TILE
        self.corpo = Corpo(x, y)
        self.cai_de = y              # animação de renascer (cai do alto)
        self.dir = 1
        self.amasso = 0              # passos amassado (pousou)
        self.estica = 0              # passos esticado (decolou)
        self.passo_anim = 0.0
        self.coyote = 0
        self.buffer = 0
        self.golpe = -1              # passo do golpe de espada (-1 = guardada)
        self.golpe_dir = 1
        self.recarga = 0
        self.acertados: set = set()
        self.piloto.plano = Plano("correr", VEL)
        self.piloto.proxima = self.t + 0.3

    def salvar(self):
        if self.salvar_no_disco:
            try:
                salvar_progresso({"fase": self.numero, "moedas": self.moedas_total,
                                  "mortes": self.mortes, "acessorios": self.roupa.vistos,
                                  "espada": self.espada},
                                 self.arquivo)
            except OSError:
                pass

    def atualizar_amizade(self, info: Optional[dict]) -> list:
        """Relê a amizade ({pontos, conquistas...}); acessório novo ganha aviso e é usado."""
        novos = self.roupa.atualizar(info)
        if novos:
            self.aviso, self.aviso_ate = self.roupa.aviso(novos), self.relogio + 4.0
            self.salvar()
        return novos

    @property
    def nome_espada(self) -> str:
        return ESPADAS[self.espada][0]

    # ---------------------------------------------------------------- tempo
    def passo(self, dt: float, falando: bool = False):
        """Avança o jogo dt segundos de relógio (mais devagar com o Atlas falando)."""
        dt = min(dt, 0.25) * (FALANDO if falando else 1.0)
        self._acumulado += dt
        n = 0
        while self._acumulado >= DT and n < 8:
            self._acumulado -= DT
            self._passo_fixo()
            n += 1

    def _entrar(self, estado: str):
        self.estado = estado
        self.tempo_estado = 0.0

    def _passo_fixo(self):
        self.passos += 1
        if self.hitstop > 0 and self.estado == "jogando":
            self.hitstop -= 1                            # congelado: o peso do golpe
            return
        self.relogio += DT
        self.tempo_estado += DT
        self.amasso = max(0, self.amasso - 1)
        self.estica = max(0, self.estica - 1)
        self._particulas()
        e = self.estado
        if e == "transicao":
            if self.tempo_estado >= T_TRANSICAO:
                self._entrar("jogando")
            return
        if e == "vitoria":
            c = self.corpo
            if c.chao and self.tempo_estado < T_VITORIA - 0.4:
                pular(c, 150)                            # pulinhos de comemoração
                self.estica = ESTICA
            passo_fisico(c, self.fase, self.t, 0.0, False, set())
            self.t += DT
            if self.tempo_estado >= T_VITORIA:
                self.fases_completas += 1
                self._carregar(self.numero + 1)
                self.salvar()
            return
        if e == "questao":                               # tudo congelado esperando a resposta
            r = self._ler_resposta()
            if r is not None:
                self.resposta = r
                if r.get("cancelada"):
                    self.questao, self.resposta, self.ponto_atual = None, None, None
                    self._entrar("jogando")
                else:
                    self._entrar("acertou" if r.get("certo") else "errou")
            return
        if e == "acertou":
            c = self.corpo
            if c.chao and self.tempo_estado < T_ACERTOU - 0.5:
                pular(c, 140)                            # pulinhos de comemoração
                self.estica = ESTICA
            passo_fisico(c, self.fase, self.t, 0.0, False, set())
            if self.tempo_estado >= T_ACERTOU and c.chao:
                if self.ponto_atual is not None:
                    self.feitos.add(self.ponto_atual)
                self.questao, self.resposta, self.ponto_atual = None, None, None
                self.piloto.proxima = self.t
                self._entrar("jogando")
            return
        if e == "errou":
            if self.tempo_estado >= T_ERROU:
                self.questao, self.resposta, self.ponto_atual = None, None, None
                self._morrer("questao")
            return
        if e == "morrendo":
            c = self.corpo                               # sobe e cai, atravessando tudo
            c.vy = min(QUEDA_MAX, c.vy + G * 0.8 * DT)
            c.y += c.vy * DT
            if self.tempo_estado >= T_MORRENDO:
                self._renascer()
            return
        if e == "renascendo":
            self.t += DT
            self._bichos()
            p = min(1.0, self.tempo_estado / 0.45)       # cai do alto até o chão
            self.corpo.y = self.cai_de - 120 * (1 - p) ** 2
            if p >= 1.0 and self.amasso == 0 and self.tempo_estado < 0.5:
                self.amasso = AMASSO
                self._poeira(self.corpo.x, self.corpo.y, 5, 1.0)
            if self.tempo_estado >= T_RENASCER:
                self._entrar("jogando")
            return
        self._bichos()
        self._jogar()

    def _ler_resposta(self) -> Optional[dict]:
        r = self._resposta_direta
        if r is not None:
            self._resposta_direta = None
            return r
        return self.quiz.resultado() if self.quiz is not None else None

    def _perguntar_aqui(self) -> bool:
        """Chegou num ponto de questão (no chão)? Pede a questão e pausa. True = pausou."""
        c = self.corpo
        if not self.pontos_q or not c.chao or c.plat is not None:
            return False
        for i, x in enumerate(self.pontos_q):
            if i in self.feitos or c.x < x:
                continue
            q = self.quiz.pedir() if self.quiz is not None else None
            if q is None:                                 # sem cards: passa direto
                self.feitos.add(i)
                continue
            self.questao, self.resposta, self.ponto_atual = q, None, i
            self._pulo_pedido = False
            self._entrar("questao")
            return True
        return False

    def _liberado(self, x: float) -> bool:
        """O checkpoint em x só acende depois de vencer as questões até ele."""
        return all(i in self.feitos for i, px in enumerate(self.pontos_q) if px <= x + 0.5)

    def apertar(self, tecla: str, sim: bool = True):
        """A janela repassa as teclas do usuário: esq, dir, pulo, ataque."""
        if tecla in self.teclas:
            if tecla == "pulo" and sim and not self.teclas["pulo"]:
                self._pulo_pedido = True
            if tecla == "ataque" and sim and not self.teclas["ataque"]:
                self._ataque_pedido = True
            self.teclas[tecla] = sim

    def _comando_humano(self):
        """(vx, segurando) a partir das teclas do usuário, com coyote time (pular logo depois
        de sair da beirada) e jump buffer (o pulo apertado pouco antes de pousar vale)."""
        c = self.corpo
        k = self.teclas
        vx = VEL * ((1 if k["dir"] else 0) - (1 if k["esq"] else 0))
        if c.chao:
            self.coyote = COYOTE
        elif self.coyote > 0:
            self.coyote -= 1
        if self._pulo_pedido:
            self.buffer = BUFFER
            self._pulo_pedido = False
        if self.buffer > 0:
            if c.chao or (self.coyote > 0 and c.vy >= 0):
                pular(c)
                self._decolou()
                self.buffer = self.coyote = 0
            else:
                self.buffer -= 1
        if self._ataque_pedido:
            self._ataque_pedido = False
            if self.golpe < 0 and self.recarga == 0:
                self._golpear(self.dir or 1)
        return vx, bool(k["pulo"]) and c.vy < 0

    def _jogar(self):
        c, f, pil = self.corpo, self.fase, self.piloto
        self.recarga = max(0, self.recarga - 1)
        if self.humano:
            vx, segurando = self._comando_humano()
            self._passo_golpe()
            self._mover(c, f, vx, segurando)
            return
        # a espada sai sozinha quando um bicho vai entrar no alcance
        if self.golpe < 0 and self.recarga == 0 and c.chao:
            d = self._alvo_no_alcance()
            if d:
                self._golpear(d)
                pil.plano = Plano("parar", 0.0, olhar=d)
        if self.golpe >= 0 and c.chao:                    # golpeando: parado no lugar
            self._passo_golpe()
            self._mover(c, f, 0.0, False)
            pil.proxima = self.t
            return
        if c.chao:
            if pil.plano.tipo == "pulo":
                if pil.plano.passos > 0:                  # acabou de pousar: pensa de novo
                    pil.decidir(c, f, self.t, self.vivos, self.pegas)
            elif self.t >= pil.proxima - 1e-9:
                pil.decidir(c, f, self.t, self.vivos, self.pegas)
        pl = pil.plano
        if pl.tipo == "pulo" and pl.passos < 0:           # agachado, pegando impulso
            pl.passos += 1
            self._mover(c, f, 0.0, False)
            return
        if pl.tipo == "pulo" and pl.passos == 0 and c.chao:
            pular(c)
            self._decolou()
        segurando = pl.tipo == "pulo" and pl.passos < pl.segurar
        if pl.tipo == "pulo":
            pl.passos += 1
        vx = pl.vx if pl.tipo != "parar" else 0.0
        if pl.tipo == "parar" and pl.olhar:
            self.dir = pl.olhar
        self._passo_golpe()
        self._mover(c, f, vx, segurando)

    def _mover(self, c: Corpo, f: Fase, vx: float, segurando: bool):
        self.vx_atual = vx
        no_ar_antes = not c.chao
        vy_antes = c.vy
        ev = passo_fisico(c, f, self.t, vx, segurando, self.vivos, self.pegas)
        self.t += DT
        if vx and self.golpe < 0:
            self.dir = 1 if vx > 0 else -1
        if vx and c.chao:
            self.passo_anim += DT * 9
        for nome, i in ev:
            if nome == "moeda":
                self.pegas.add(i)
                self.moedas_fase += 1
                self.moedas_total += 1
                self.pegas_em.append((f.moedas[i][0], f.moedas[i][1], self.relogio))
            elif nome == "pisou":
                self._pisou(i)
            elif nome == "pousou" and no_ar_antes:
                self.amasso = AMASSO if vy_antes > 200 else AMASSO - 1
                if vy_antes > 120:
                    self._poeira(c.x, c.y, 4 + int(vy_antes > 260) * 2, min(1.5, vy_antes / 260))
            elif nome == "mola":
                self.molas_em[i] = self.relogio
                self.estica = ESTICA
                self._poeira(c.x, c.y, 4, 0.8)
            elif nome == "morreu":
                self._morrer(i)
                return
        if len(self.pegas_em) > 8:
            self.pegas_em = self.pegas_em[-8:]
        # questão (estudo), checkpoint e bandeira
        if self.estudo and self._perguntar_aqui():
            return
        for k in range(self.checkpoint + 1, len(f.checkpoints)):
            if c.x >= f.checkpoints[k] and self._liberado(f.checkpoints[k]):
                self.checkpoint = k
        if c.x >= f.bandeira - 2 and c.chao:
            self._entrar("vitoria")
            self.dir = 0
            self.golpe = -1
            self.salvar()

    # ---------------------------------------------------------------- pulo (animação)
    def _decolou(self):
        self.estica = ESTICA
        self._poeira(self.corpo.x, self.corpo.y, 3, 0.7)

    def _poeira(self, x: float, y: float, n: int, forca: float = 1.0):
        """Nuvenzinhas de poeira nos pés (pular e pousar)."""
        for k in range(n):
            lado = -1 if k % 2 == 0 else 1
            v = (18 + 14 * (k // 2)) * forca
            self.particulas.append([x + lado * (3 + k), y - 1, lado * v, -6 - 4 * (k % 3),
                                    self.relogio, 0.28 + 0.04 * (k % 3), "poeira", 0])
        del self.particulas[:-90]

    def _particulas(self):
        if not self.particulas:
            return
        vivas = []
        for p in self.particulas:
            if self.relogio - p[4] > p[5]:
                continue
            p[0] += p[2] * DT
            p[1] += p[3] * DT
            if p[6] == "poeira":
                p[2] *= 0.82
                p[3] *= 0.85
            elif p[6] in ("gosma", "moeda"):
                p[3] += 600 * DT
            else:
                p[2] *= 0.9
                p[3] *= 0.9
            vivas.append(p)
        self.particulas = vivas

    # ---------------------------------------------------------------- espada e bichos
    def _golpear(self, d: int):
        self.golpe, self.golpe_dir = 0, (1 if d >= 0 else -1)
        self.dir = self.golpe_dir
        self.recarga = RECARGA
        self.acertados = set()

    def _alcance(self) -> float:
        return ESPADAS[self.espada][2]

    def _alvo_no_alcance(self) -> int:
        """Lado (1/-1) em que um bicho vai estar no arco da espada quando ela descer; 0 = nenhum."""
        c, f = self.corpo, self.fase
        lados = (self.dir or 1, -(self.dir or 1))
        for i in _perto(f, self.vivos, c.x, 40):
            b = f.inimigos[i]
            for k in (GOLPE_ATIVO[0], GOLPE_ATIVO[0] + 1):
                tk = self.t + k * DT
                for d in lados:
                    if acerta(caixa_espada(c, d, self._alcance()), b, tk):
                        return d
        return 0

    def _passo_golpe(self):
        if self.golpe < 0:
            return
        if GOLPE_ATIVO[0] <= self.golpe <= GOLPE_ATIVO[1]:
            cx = caixa_espada(self.corpo, self.golpe_dir, self._alcance())
            f = self.fase
            for i in list(self.vivos):
                if i not in self.acertados and acerta(cx, f.inimigos[i], self.t):
                    self.acertados.add(i)
                    self.espadadas += 1
                    self._ferir(i, ESPADAS[self.espada][1], self.golpe_dir)
        self.golpe += 1
        if self.golpe >= GOLPE:
            self.golpe = -1

    def _ferir(self, i: int, dano: int, d: int, pisado: bool = False):
        f = self.fase
        b = f.inimigos[i]
        b.hp -= dano
        self.feridos[i] = self.relogio
        bx, by = b.x(self.t), b.pe(self.t) - b.ALT / 2
        self.hitstop = 4 if b.chefe else HITSTOP
        if not pisado:
            for k in range(5):                             # faíscas do golpe
                a = -0.9 + k * 0.45
                self.particulas.append([bx - d * b.MEIA * 0.5, by, d * 70 * math.cos(a),
                                        90 * math.sin(a), self.relogio, 0.18, "faisca", 0])
        for k in range(3 if b.hp > 0 else 7):              # gotinhas de gosma/pelo
            self.particulas.append([bx, by, d * (30 + 25 * k % 70) * (1 if k % 2 else 0.6),
                                    -90 - 30 * (k % 3), self.relogio, 0.5, "gosma", i])
        if b.hp <= 0:
            self._matar(i, d, pisado)
            return
        b.kb_v = d * (60 if b.chefe else 130)
        b.tonto = 0.35 if b.chefe else 0.5

    def _pisou(self, i: int):
        b = self.fase.inimigos[i]
        if b.hp <= 1:
            self._ferir(i, b.hp, self.dir or 1, pisado=True)
        else:
            self._ferir(i, 1, 1 if b.x(self.t) >= self.corpo.x else -1, pisado=True)

    def _matar(self, i: int, d: int, pisado: bool = False):
        f = self.fase
        b = f.inimigos[i]
        self.vivos.discard(i)
        self.abatidos += 1
        x = b.x(self.t)
        self.mortos_em[i] = (self.relogio, x)
        self.feridos.pop(i, None)
        for k in range(8):                                 # nuvenzinha de "puf"
            a = k * math.pi / 4
            self.particulas.append([x + 4 * math.cos(a), b.pe(self.t) - b.ALT / 2 + 3 * math.sin(a),
                                    40 * math.cos(a), 30 * math.sin(a) - 10, self.relogio, 0.35,
                                    "puf", 0])
        if b.tipo == "slime_grande":                       # divide em 2 pequenos
            for lado in (-1, 1):
                xa = max(b.xa, x - 28)
                xb = min(b.xb, x + 28)
                n = fase_mod.Inimigo(xa, max(xa + 1, xb), b.y, 12.0, 0.5 + 0.4 * lado, "slime")
                n.kb = x + lado * 6 - n.x(self.t)
                n.kb_v = lado * 90 + d * 30
                n.tonto = 0.6
                f.inimigos.append(n)
                self.vivos.add(len(f.inimigos) - 1)
        if b.chefe:
            self._chefe_caiu(x, b.pe(self.t) - b.ALT)

    def _chefe_caiu(self, x: float, y: float):
        self.chefe_caiu_em = self.relogio
        self.chefes_vencidos += 1
        self.moedas_total += 10
        self.moedas_fase += 10
        for k in range(10):                                # chuva de moedas
            self.particulas.append([x, y, -60 + 13 * k, -170 - 25 * (k % 3), self.relogio, 0.9,
                                    "moeda", k])
        msg = "CHEFE VENCIDO! +10"
        novo = min(len(ESPADAS) - 1, self.fase.mundo + 1)
        if novo > self.espada:
            self.espada = novo
            msg = f"{NOME_ESPADA[ESPADAS[novo][0]]}!"
        self.aviso, self.aviso_ate = msg, self.relogio + 3.0
        self.salvar()

    def _bichos(self):
        """Bicho tonto (o relógio dele para) e empurrão que volta devagar."""
        for b in self.fase.inimigos:
            if b.tonto > 0:
                b.tonto = max(0.0, b.tonto - DT)
                b.atraso += DT
            if b.kb_v or b.kb:
                b.kb += b.kb_v * DT
                b.kb_v *= 0.72
                if abs(b.kb_v) < 4:
                    b.kb_v = 0.0
                    b.kb *= 0.9
                    if abs(b.kb) < 0.3:
                        b.kb = 0.0

    def _morrer(self, motivo: str):
        self.mortes += 1
        self.motivo = motivo
        self._entrar("morrendo")
        self.corpo.vy = -230.0
        self.corpo.chao = False
        self.dir = 0
        self.golpe = -1

    def _renascer(self):
        self.vidas -= 1
        if self.vidas <= 0:
            self.vidas = VIDAS
            self.aviso, self.aviso_ate = "+3 VIDAS", self.relogio + 1.8
        self._nascer()
        self._entrar("renascendo")

    # ---------------------------------------------------------------- para desenhar
    def camera(self) -> int:
        alvo = self.corpo.x - 120
        return int(max(0, min(self.fase.largura - 320, alvo)))

    def pose(self) -> dict:
        """A pose da gotinha (mesmo formato do Boneco.pose, em coordenadas do mundo).

        O pulo: agacha (esticar -2) -> decola esticada (2) -> sobe (1) -> topo encolhida
        (0) -> cai de perninhas abertas olhando para baixo -> pousa amassada (-2, -1)."""
        c, e = self.corpo, self.estado
        no_ar = not c.chao
        olhos = None
        dirx = self.dir
        olhar = (0, 0)
        esticar = 0
        pl = self.piloto.plano
        agachado = (e == "jogando" and not self.humano and pl.tipo == "pulo" and pl.passos <= 0
                    and c.chao)
        if e == "morrendo":
            pernas, olhos, no_ar = "abertas", "x", True
        elif e == "renascendo":
            pernas = "abertas" if self.tempo_estado < 0.45 else "paradas"
            no_ar = self.tempo_estado < 0.45
        elif e == "vitoria":
            pernas, olhos, dirx = ("abertas" if no_ar else "paradas"), "feliz", 0
        elif no_ar:
            if self.estica > 0 or c.vy < -60:
                pernas = "paradas"                          # subindo: perninhas juntas
            elif c.vy < 70:
                pernas = "encolhidas"                       # no topo: encolhe
            else:
                pernas, olhar = "abertas", (0, 1)           # caindo: abre e olha o chão
        elif agachado:
            pernas = "encolhidas"
        elif e == "acertou":
            pernas, olhos, dirx = ("abertas" if no_ar else "paradas"), "feliz", 0
        elif e in ("questao", "errou"):
            pernas, dirx, olhar = "paradas", 0, (0, -1)
        elif self.golpe >= 0:
            pernas = "abertas" if 2 <= self.golpe <= 5 else "paradas"
        elif (self.humano and not self.vx_atual) or \
                (not self.humano and pl.tipo == "parar") or e == "transicao":
            pernas = "paradas"
            olhar = (1, 1) if e == "jogando" and not pl.olhar else (0, 0)   # medindo o pulo
        else:
            pernas = f"andar{int(self.passo_anim) % 4}"
        if no_ar:
            if self.estica > 0:
                esticar = 2
            elif c.vy < -60 or c.vy > 330:
                esticar = 1
        elif agachado:
            esticar = -2
        elif self.amasso > 0:
            esticar = -2 if self.amasso > 2 else -1
        respira = 0
        if not no_ar and pernas == "paradas" and esticar == 0:
            respira = 1 if math.sin(self.relogio * 3.2) > 0.6 else 0
        piscando = (self.relogio % 3.7) < 0.12
        sumido = e == "renascendo" and self.tempo_estado > 0.45 and int(self.relogio * 12) % 2 == 0
        chao = None
        if e not in ("morrendo",):
            for lin in range(int(c.y // TILE), LINHAS):
                if any(self.fase.solido(col, lin) for col in _colunas(c.x)):
                    chao = lin * TILE
                    break
        espada = None
        if e in ("jogando", "transicao", "renascendo", "vitoria", "acertou", "questao", "errou") \
                and not sumido:
            espada = {"material": self.nome_espada, "golpe": self.golpe,
                      "dir": self.golpe_dir if self.golpe >= 0 else (dirx or 1)}
        return {"x": c.x, "y": c.y, "dir": dirx, "pernas": pernas, "respira": respira,
                "esticar": esticar, "olhar": olhar, "piscando": piscando and olhos is None,
                "estado": e, "sentado": False, "olhos": olhos, "chao": chao, "sumido": sumido,
                "acessorio": self.roupa.usando(self.numero), "espada": espada}
