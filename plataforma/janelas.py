"""Janelas dos outros programas, cursor, print e área de transferência.

Tudo passa por chamar(metodo, *args), com os mesmos métodos que a extensão do GNOME publica
(config/gnome-extensao/atlas-ilha@atlas): Estado, ListarJanelas, Focar, Minimizar, Restaurar,
TelaCheia, Maximizar, MoverParaMonitor, Fechar, MinimizarTudo, RestaurarTudo, CursorIr,
CursorEsconder, Print, LerArea e CopiarArea. As respostas têm o mesmo formato (JSON em texto,
bool ou número), então quem usa não muda nada entre os sistemas.

  Linux:   a extensão do GNOME pelo D-Bus da sessão
  Windows: user32 (EnumWindows, ShowWindow, SetForegroundWindow, SetCursorPos...)
"""
from plataforma import implementacao

_m = implementacao("janelas")

ExtensaoAusente = _m.ExtensaoAusente
ESPERA_MS = 3000


def chamar(metodo: str, *argumentos, endereco: str | None = None, espera_ms: int = ESPERA_MS):
    """Chama um método e devolve o primeiro valor da resposta (None se não tiver).
    Levanta ExtensaoAusente se o sistema não tem quem faça (extensão desligada no GNOME)."""
    return _m.chamar(metodo, *argumentos, endereco=endereco, espera_ms=espera_ms)


def avisa_mudancas() -> bool:
    """True se o sistema avisa sozinho quando a tela cheia muda (sinal Mudou do GNOME);
    False se quem quer saber precisa perguntar de tempos em tempos (Windows)."""
    return _m.AVISA_MUDANCAS
