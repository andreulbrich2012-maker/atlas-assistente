"""Linux: fala com a extensão do GNOME (com.atlas.Ilha) pelo D-Bus da sessão (QtDBus,
chamada bloqueante curta)."""
SERVICO = "com.atlas.Ilha"
OBJETO = "/com/atlas/Ilha"
AVISA_MUDANCAS = True


class ExtensaoAusente(Exception):
    """A extensão do GNOME não está no ar (ou é a versão antiga, sem o método pedido)."""


_ERROS_SEM_EXTENSAO = {
    "org.freedesktop.DBus.Error.ServiceUnknown",
    "org.freedesktop.DBus.Error.NameHasNoOwner",
    "org.freedesktop.DBus.Error.UnknownMethod",
    "org.freedesktop.DBus.Error.UnknownObject",
    "org.freedesktop.DBus.Error.UnknownInterface",
}


def _conexao(endereco):
    from PySide6.QtDBus import QDBusConnection
    if endereco:
        return QDBusConnection.connectToBus(endereco, f"atlas-janelas-{abs(hash(endereco))}")
    return QDBusConnection.sessionBus()


def chamar(metodo: str, *argumentos, endereco=None, espera_ms: int = 3000):
    from PySide6.QtDBus import QDBus, QDBusMessage
    con = _conexao(endereco)
    if not con.isConnected():
        raise ExtensaoAusente("sem barramento")
    msg = QDBusMessage.createMethodCall(SERVICO, OBJETO, SERVICO, metodo)
    msg.setArguments(list(argumentos))
    resp = con.call(msg, QDBus.Block, espera_ms)
    if resp.type() == QDBusMessage.ErrorMessage:
        if resp.errorName() in _ERROS_SEM_EXTENSAO:
            raise ExtensaoAusente(resp.errorName())
        raise RuntimeError(f"{metodo}: {resp.errorName()} {resp.errorMessage()}")
    valores = resp.arguments()
    return valores[0] if valores else None
