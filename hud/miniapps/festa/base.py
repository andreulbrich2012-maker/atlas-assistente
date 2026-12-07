"""O que todo joguinho tem: vez, vencedor, último lance, nível, desenho e clique.

Regras puras (sem threads). Quem cuida das threads, da pausa e da animação é o ControleFesta:

    ev = jogo.jogar_humano(acao)               # clique, tecla ou fala; Invalido se não vale
    laço do controle (thread própria, um de cada vez):
        jogo.precisa_limpar  -> espera jogo.atraso_limpar s e chama jogo.limpar()
        jogo.atlas_age()     -> copia = jogo.copia(); lance = copia.lance_atlas()  (fora da trava)
                                espera jogo.atraso_atlas() (contando o tempo da busca)
                                se jogo.rodada não mudou: ev = jogo.aplicar_atlas(lance)

Tipos de jogo:
  - por vez (damas, velha...): atlas_age() = vez == ATLAS
  - corrida (tabuada, qual é o filme): o usuário e o Atlas correm na mesma rodada; corrida=True,
    atlas_age() fica True com a rodada aberta e atraso_atlas() é o "tempo de reação" do Atlas.
    Se o usuário responde antes, jogo.rodada muda e o lance velho do Atlas é jogado fora.
  - tempo real (pong, cobrinha): tempo_real=True; a janela liga um QTimer só enquanto a
    partida corre e chama tique(dt); teclado em tecla(nome, apertou); mouse em mover(x, y, ret).

Desenho (thread da tela, com a trava do controle): desenhar(p, ret, anim) pinta dentro de ret
(QRectF, coordenadas da tela virtual 1600x900) e clique(x, y, ret) devolve a ação do usuário
(ou None; pode só mudar uma seleção interna e devolver None). anim (0..1 ou None) é o
progresso da animação do último lance; Evento.alvos diz o que "pula" e centro_alvo() onde a
gotinha pousa.
"""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from typing import Optional

from hud.miniapps.festa.ia import NOME_NIVEL, nivel_valido, pausa

HUMANO, ATLAS, EMPATE, JUNTOS = "humano", "atlas", "empate", "juntos"   # JUNTOS = cooperativo


class Invalido(Exception):
    """Lance que não vale. A mensagem é curta e dá para falar/mostrar."""


@dataclass
class Evento:
    quem: str                    # HUMANO ou ATLAS
    texto: str                   # para o Haiku ("você pegou duas peças"); sem coordenadas
    qualidade: str = ""          # "boa", "ruim" ou "" (heurística local)
    alvos: list = field(default_factory=list)   # o que pula na animação (coordenadas do jogo)


def outro(quem: str) -> str:
    return ATLAS if quem == HUMANO else HUMANO


class Jogo:
    id = ""
    titulo = ""
    subtitulo = ""                # uma linha no card do hub
    voz = ""                      # o que dá para FALAR neste jogo (vai para o Haiku)
    corrida = False
    tempo_real = False
    cooperativo = False
    atraso_limpar = 1.1           # s que as cartas ficam à mostra antes de desvirar
    mouse = None                  # (a instância também põe; aqui para quem não chama super)
    brilho_hover = 1.0

    def __init__(self, nivel: str = "medio", rng: Optional[random.Random] = None,
                 humano_comeca: bool = True):
        self.nivel = nivel_valido(nivel)
        self.rng = rng or random.Random()
        self.vez = HUMANO if humano_comeca else ATLAS
        self.vencedor: Optional[str] = None
        self.ultimo: Optional[Evento] = None
        self.n_lances = 0
        self.rodada = 0               # muda quando a rodada (de corrida) fecha
        self.precisa_limpar = False
        self.aviso = ""               # texto curto na tela ("Captura obrigatória!")
        self.mouse = None             # QPointF virtual do mouse sobre a tela (a janela põe)
        self.brilho_hover = 1.0       # 0..1: o destaque do hover acabando de aparecer

    # ------------------------------------------------------------ estado
    @property
    def terminou(self) -> bool:
        return self.vencedor is not None

    def copia(self):
        """Cópia funda para a IA pensar fora da trava (o rng da cópia é outro)."""
        rng, self.rng = self.rng, None
        mouse, self.mouse = self.mouse, None          # QPointF não vai para a cópia
        try:
            c = copy.deepcopy(self)
        finally:
            self.rng = rng
            self.mouse = mouse
        c.rng = random.Random(rng.random())
        return c

    def _registrar(self, ev: Evento) -> Evento:
        self.ultimo = ev
        self.n_lances += 1
        self.aviso = ""
        return ev

    def _vez_de_humano(self):
        """Confere se o usuário pode jogar agora (Invalido com o motivo, se não)."""
        if self.terminou:
            raise Invalido("Esse jogo já acabou. Bora revanche?")
        if self.precisa_limpar:
            raise Invalido("Calma, espera um tiquinho.")
        if self.vez != HUMANO and not self.corrida:
            raise Invalido("Agora é a minha vez.")

    def atlas_age(self) -> bool:
        """O controle deve pedir um lance do Atlas agora?"""
        if self.terminou or self.precisa_limpar or self.tempo_real:
            return False
        return self.vez == ATLAS

    def atraso_atlas(self) -> float:
        return pausa(self.nivel, self.rng)

    # ------------------------------------------------------------ lances
    def jogar_humano(self, acao) -> Evento:
        raise NotImplementedError

    def lance_atlas(self):
        """Roda numa CÓPIA do jogo, fora da trava: só calcula, não mexe."""
        return None

    def aplicar_atlas(self, lance) -> Evento:
        raise NotImplementedError

    def limpar(self):
        self.precisa_limpar = False

    def acao_falada(self, texto: str):
        """Texto falado (já como o Haiku passou) -> ação para jogar_humano."""
        raise Invalido("Esse aí é no mouse: clica na tela.")

    # tempo real
    def tique(self, dt: float) -> bool:
        """Avança dt s; True se precisa redesenhar."""
        return False

    def tecla(self, nome: str, apertou: bool = True):
        """Teclado (nome do Qt sem 'Key_': 'Up', 'W', 'Space'...)."""

    def mover(self, x: float, y: float, ret):
        """Mouse andando sobre a área do jogo (pong)."""

    # jogo por vez
    def acao_tecla(self, nome: str):
        """Tecla que vira ação num jogo por vez (ex.: R gira o navio na naval); None = nada."""
        return None

    def clique_direito(self, x: float, y: float, ret):
        """Ação do botão direito (ex.: girar o navio na naval); None = nada."""
        return None

    # ------------------------------------------------------------ textos
    def placar_jogo(self) -> str:
        """Placar dentro da partida (pares, peças, rodadas); vazio se não tem."""
        return ""

    def estado_texto(self) -> str:
        """Estado curto para o Haiku, sem coordenadas."""
        return ""

    def status(self) -> str:
        if self.vencedor == HUMANO:
            return "Você ganhou!"
        if self.vencedor == ATLAS:
            return "Ganhei!"
        if self.vencedor == EMPATE:
            return "Empatou!"
        if self.vencedor == JUNTOS:
            return "Conseguimos!"
        if self.aviso:
            return self.aviso
        if self.precisa_limpar:
            return "Olha bem…"
        if self.corrida or self.tempo_real:
            return "Vai!"
        return "Sua vez!" if self.vez == HUMANO else "Minha vez…"

    def resumo(self) -> str:
        """Linha curta para o Haiku: jogo, nível, vez, placar, estado e o último lance."""
        partes = [f"{self.titulo} (nível {NOME_NIVEL[self.nivel].lower()})"]
        if self.terminou:
            partes.append("acabou: " + {HUMANO: "o usuário ganhou", ATLAS: "você ganhou",
                                        EMPATE: "empate", JUNTOS: "vocês dois conseguiram"
                                        }[self.vencedor])
        elif not (self.corrida or self.tempo_real):
            partes.append("vez do usuário" if self.vez == HUMANO else "sua vez (a IA local joga)")
        pl = self.placar_jogo()
        if pl:
            partes.append(pl)
        e = self.estado_texto()
        if e:
            partes.append(e)
        if self.ultimo is not None:
            quem = "usuário" if self.ultimo.quem == HUMANO else "você"
            q = {"boa": " (lance bom)", "ruim": " (lance fraco)"}.get(self.ultimo.qualidade, "")
            partes.append(f"último lance ({quem}): {self.ultimo.texto}{q}")
        return ". ".join(p.rstrip(".") for p in partes) + "."

    # ------------------------------------------------------------ tela
    def desenhar(self, p, ret, anim: Optional[float] = None):
        pass

    def clique(self, x: float, y: float, ret):
        return None

    def chave_hover(self, x: float, y: float, ret):
        """O que está sob o mouse (casa, coluna...) se o jogo destaca algo no hover; a janela
        só redesenha quando a chave muda. None = nada a destacar."""
        return None

    def ponto_demo(self, ret):
        """Um ponto bom para simular o mouse nos prints (None = sem hover)."""
        return None

    def centro_alvo(self, alvo, ret):
        """QPointF onde a gotinha pousa para este alvo da animação; None = sem gotinha."""
        return None
