"""Partes do autodiagnóstico que dependem do sistema: o microfone e a ilha.

  Linux:   a cadeia do PipeWire (pw-dump, wpctl, pw-link, filter-chain) e a extensão do GNOME
  Windows: só o nível do microfone (o Windows não tem a cadeia); a ilha não tem extensão

O laço, os avisos, a TV e o celular são iguais em todo sistema (nucleo/diagnostico.py).
"""
from dataclasses import dataclass, field


@dataclass
class Item:
    nome: str                 # "microfone", "ilha", "tv", "celular"
    ok: bool | None           # None = não se aplica (ex.: nenhuma TV guardada)
    detalhe: str              # curto, em português
    consertos: list = field(default_factory=list)   # o que foi feito para consertar
    aviso: str = ""           # frase curta para falar se continuar quebrado
    falar: bool = True        # False: só no relatório (ex.: TV desligada)


from plataforma import implementacao  # noqa: E402 — depois do Item: a implementação o importa

_m = implementacao("diagnostico")


def microfone(diag, consertar: bool = True) -> Item:
    """Confere (e conserta o que é seguro) o caminho do microfone até o Atlas."""
    return _m.microfone(diag, consertar)


def ilha(diag, consertar: bool = True) -> Item:
    """A ilha do topo tem quem a alimente (no GNOME, a extensão)?"""
    return _m.ilha(diag, consertar)


def cadeia_configurada(pasta=None) -> bool:
    """Este PC tem a montagem de filtros do microfone (montagem opcional, só no Linux)?"""
    return _m.cadeia_configurada(pasta)
