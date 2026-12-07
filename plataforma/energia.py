"""Interface: travar a tela, suspender, reiniciar, desligar e apagar os monitores."""
from plataforma import implementacao

_m = implementacao("energia")


def bloquear_tela() -> bool:
    """Trava a tela (precisa da senha para voltar). True se travou."""
    return _m.bloquear_tela()


def tela_bloqueada():
    """True/False, ou None se não dá para saber."""
    return _m.tela_bloqueada()


def desligamento(acao: str) -> str:
    """acao: "suspender", "reiniciar" ou "desligar".
    Devolve "ok", "sem" (o PC não tem como) ou "recusou" (o sistema não deixou)."""
    if acao not in ("suspender", "reiniciar", "desligar"):
        raise ValueError(acao)
    return _m.desligamento(acao)


def monitores_dormindo(dormir: bool) -> bool:
    """Apaga a luz dos monitores (mexer no mouse/teclado acende) ou acende de novo."""
    return _m.monitores_dormindo(bool(dormir))


def segundos_parado():
    """Há quantos segundos ninguém mexe no mouse/teclado, ou None se não dá para saber."""
    return _m.segundos_parado()
