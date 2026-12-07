"""macOS: não tem a cadeia de filtros do PipeWire nem a extensão do GNOME.

O microfone é conferido só pelo nível (o mesmo de um Linux sem a cadeia). Se o nível vier
zerado, quase sempre é a permissão de Microfone que falta (o macOS manda silêncio em vez de
dar erro): o aviso diz onde liberar."""
from plataforma.diagnostico import Item

AVISO_PERMISSAO = ("Se o microfone continuar mudo, libere o Atlas em Ajustes do Sistema → "
                   "Privacidade e Segurança → Microfone.")


def cadeia_configurada(pasta=None) -> bool:
    return False


def microfone(diag, consertar=True) -> Item:
    item = diag._microfone_simples(consertar)
    if item.ok is False and AVISO_PERMISSAO not in (item.aviso or ""):
        item.aviso = ((item.aviso + " ") if item.aviso else "") + AVISO_PERMISSAO
    return item


def ilha(diag, consertar=True) -> Item:
    return Item("ilha", True, "no Mac a ilha não precisa de extensão", falar=False)
