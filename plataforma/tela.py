"""Ler a tela e clicar em botões pela acessibilidade do sistema (sem print, sem mexer no mouse).

Quem conversa com a acessibilidade é um ajudante rodado à parte (JSON na entrada, JSON na
saída; protocolo em executor/ferramentas/_atspi_ajudante.py):

  Linux:   AT-SPI, com o python3 do sistema (o .venv não tem gi)
  Windows: UI Automation (plataforma/windows/uia_ajudante.py), com o python do Atlas
"""
from plataforma import implementacao

_m = implementacao("tela")


def comando_ajudante() -> tuple:
    """(argv, pasta onde rodar ou None) do ajudante deste sistema."""
    return _m.comando_ajudante()
