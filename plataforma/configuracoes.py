"""Configurações da área de trabalho no formato do gsettings (tema, fundo, acessibilidade,
não perturbe).

  Linux:   o gsettings de verdade
  Windows: as mesmas chaves do GNOME viram registro/user32 (plataforma/windows/configuracoes.py),
           com a resposta no mesmo formato
"""
from plataforma import implementacao

_m = implementacao("configuracoes")


def gsettings(*args: str) -> tuple:
    """("get"|"set"|"list-keys", esquema, chave[, valor]) -> (ok, saída em texto)."""
    return _m.gsettings(*args)
