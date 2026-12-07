"""Windows: não tem a cadeia de filtros do PipeWire nem a extensão do GNOME.

O microfone é conferido só pelo nível (o mesmo de um Linux sem a cadeia) e a ilha não depende
de nada de fora (ela mesma olha as janelas pelo user32)."""
from plataforma.diagnostico import Item


def cadeia_configurada(pasta=None) -> bool:
    return False


def microfone(diag, consertar=True) -> Item:
    return diag._microfone_simples(consertar)


def ilha(diag, consertar=True) -> Item:
    return Item("ilha", True, "no Windows a ilha não precisa de extensão", falar=False)
