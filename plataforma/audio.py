"""Interface: volume da saída de som e a música/vídeo tocando (qualquer player)."""
from plataforma import implementacao

_m = implementacao("audio")

# ações de mídia (iguais às do playerctl, que é o padrão no Linux)
ACOES_MIDIA = ("play", "pause", "play-pause", "next", "previous")


def tem_volume() -> bool:
    """Este PC tem como ler e mudar o volume?"""
    return _m.tem_volume()


def ler_volume() -> tuple:
    """(volume em %, está no mudo?). Levanta RuntimeError se não deu para ler."""
    return _m.ler_volume()


def definir_volume(porcento: int) -> None:
    """Volume da saída padrão, 0 a 100. Levanta erro se o sistema recusar."""
    _m.definir_volume(max(0, min(100, int(porcento))))


def definir_mudo(ligar: bool) -> None:
    _m.definir_mudo(bool(ligar))


def tem_midia() -> bool:
    """Este PC tem como controlar a música/vídeo tocando?"""
    return _m.tem_midia()


def midia(acao: str, todos: bool = False) -> bool:
    """play, pause, play-pause, next ou previous no player ativo (todos=True: em todos).
    False se não tinha nada tocando."""
    if acao not in ACOES_MIDIA:
        raise ValueError(acao)
    return _m.midia(acao, todos)


def tocando():
    """(status "Playing"/"Paused", artista, título) do player ativo, ou None."""
    return _m.tocando()


def comando_seguir_midia(formato: str):
    """Linha de comando de um programa que escreve uma linha
    "status<TAB>player<TAB>artista<TAB>título" sempre que a música muda (a ilha lê),
    no formato do `playerctl --follow metadata --format`. None se não tem."""
    return _m.comando_seguir_midia(formato)
