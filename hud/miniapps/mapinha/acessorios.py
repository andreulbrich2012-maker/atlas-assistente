"""Acessórios da gotinha, desbloqueados pela amizade (o Tamagotchi).

Python puro. Cada acessório sai de um nível da amizade (pontos) ou de uma conquista
(amizade.CONQUISTAS). Quem guarda o que já foi visto é o mapinha.json (jogo.py), para o aviso
"DESBLOQUEOU X!" aparecer uma vez só.

Qual ela usa: o que o usuário escolheu na central da ilha (preferencias.json, chave "acessorio"),
se já estiver desbloqueado; com "auto" (ou sem escolha), o recém-desbloqueado durante a conversa
em que ganhou e, depois, ela alterna entre os que tem, um por fase. O desenho (cena.py) usa só preto, branco e no máximo 1 cor de destaque.
"""
from __future__ import annotations

from typing import Iterable, Optional

# (chave, nome no aviso, regra) — regra: ("pontos", mínimo) ou ("conquista", chave)
ACESSORIOS = (
    ("lacinho", "LACINHO", ("conquista", "primeira_conversa")),
    ("bone", "BONE", ("pontos", 15)),                    # Colega
    ("cachecol", "CACHECOL", ("conquista", "tres_dias")),
    ("oculos", "OCULOS ESCUROS", ("pontos", 35)),        # Amigo
    ("cartola", "CARTOLA", ("conquista", "primeira_vitoria")),
    ("capinha", "CAPINHA", ("pontos", 60)),              # Parceiro
    ("coroinha", "COROINHA", ("pontos", 85)),            # Melhor amigo
)
NOMES = {k: n for k, n, _ in ACESSORIOS}
COR = {"lacinho": "#b13e53", "bone": "#b13e53", "cachecol": "#b13e53", "oculos": None,
       "cartola": "#b13e53", "capinha": "#b13e53", "coroinha": "#ffcd75"}


def preferencia() -> Optional[str]:
    """O acessório escolhido na central ("acessorio" em preferencias.json), ou None se "auto",
    ausente, inválido ou ilegível."""
    try:
        from config import preferencias
        v = preferencias.extra("acessorio")
    except Exception:
        return None
    return v if isinstance(v, str) and v in NOMES else None


def desbloqueados(info: Optional[dict]) -> list:
    """Os acessórios liberados pela amizade, na ordem do ACESSORIOS."""
    if not info:
        return []
    pontos = int(info.get("pontos", 0))
    conquistas = set(info.get("conquistas") or ())
    saida = []
    for chave, _nome, (tipo, valor) in ACESSORIOS:
        if (tipo == "pontos" and pontos >= valor) or (tipo == "conquista" and valor in conquistas):
            saida.append(chave)
    return saida


class GuardaRoupa:
    def __init__(self, vistos: Iterable[str] = ()):
        self.vistos = [v for v in vistos if v in NOMES]
        self.liberados: list = []
        self.novo: Optional[str] = None          # desbloqueado nesta conversa
        self.escolhido: Optional[str] = None     # escolha da central (None = automático)

    def atualizar(self, info: Optional[dict]) -> list:
        """Relê a amizade. Devolve os acessórios novos (nunca vistos antes)."""
        if info is None:                         # amizade desligada: mantém o que já tinha
            self.liberados = list(self.vistos)
            return []
        self.liberados = desbloqueados(info)
        for v in self.vistos:                    # nunca perde um acessório já ganho
            if v not in self.liberados:
                self.liberados.append(v)
        self.liberados.sort(key=lambda k: [a[0] for a in ACESSORIOS].index(k))
        novos = [k for k in self.liberados if k not in self.vistos]
        if novos:
            self.vistos.extend(novos)
            self.novo = novos[-1]
        return novos

    def usando(self, fase: int) -> Optional[str]:
        if self.escolhido and (self.escolhido in self.liberados or self.escolhido in self.vistos):
            return self.escolhido
        if self.novo:
            return self.novo
        if not self.liberados:
            return None
        return self.liberados[(fase - 1) % len(self.liberados)]

    def aviso(self, novos: list) -> str:
        if not novos:
            return ""
        return f"DESBLOQUEOU {NOMES[novos[-1]]}!"
