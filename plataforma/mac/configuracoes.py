"""macOS: as chaves do GNOME que os plugins usam, feitas com o que o macOS deixa mexer.

Os plugins de Tema, Papel de parede, Acessibilidade e Foco falam "gsettings get/set
<esquema> <chave> [valor]". Aqui cada chave que o Mac tem vira o ajuste parecido, devolvendo
o texto no MESMO formato do gsettings ('texto' entre aspas, true/false), então o plugin não
muda nada. O que o macOS só deixa mudar pelos Ajustes do Sistema (contraste, cursor, lupa,
tamanho do texto, Foco) responde (False, motivo) e o plugin diz isso para a pessoa.

Modo escuro e papel de parede passam pelo System Events: na primeira vez o macOS pergunta
se o Atlas pode controlar o "System Events" (Automação).
"""
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

from plataforma.mac import osascript

SO_NOS_AJUSTES = "o macOS só deixa mudar isso em Ajustes do Sistema → Acessibilidade"


def _texto(valor) -> str:
    return "'" + str(valor) + "'"


def _bool(texto: str) -> bool:
    return str(texto).strip().strip("'").lower() in ("true", "1", "yes")


def _rodar(cmd: list, tempo: float = 5) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


def _ok(r: subprocess.CompletedProcess, motivo: str):
    if r.returncode != 0:
        raise OSError(f"{motivo}: {(r.stderr or '').strip()[-200:]}")


# ------------------------------------------------------------------ cada chave
def _escuro() -> bool:
    r = _rodar(["defaults", "read", "-g", "AppleInterfaceStyle"])
    return r.returncode == 0 and r.stdout.strip() == "Dark"


def _tema_get():
    return _texto("prefer-dark" if _escuro() else "default")


def _tema_set(valor):
    escuro = str(valor).strip("'") == "prefer-dark"
    _ok(osascript('tell application "System Events" to tell appearance preferences to '
                  'set dark mode to ((item 1 of argv) is "1")', args=("1" if escuro else "0",)),
        "o macOS não deixou trocar o tema")


def _gtk_get():
    return _texto("Adwaita-dark" if _escuro() else "Adwaita")


def _leitor_get():
    try:
        import psutil
        return "true" if any((p.info.get("name") or "") == "VoiceOver"
                             for p in psutil.process_iter(["name"])) else "false"
    except Exception:          # noqa: BLE001
        return "false"


def _leitor_set(valor):
    if _bool(valor):
        _ok(_rodar(["open", "-a", "VoiceOver"]), "não consegui ligar o VoiceOver")
    else:
        osascript('tell application "VoiceOver" to quit')


def _fundo_get():
    r = osascript('tell application "System Events" to return POSIX path of '
                  "(picture of desktop 1 as text)")
    caminho = r.stdout.strip() if r.returncode == 0 else ""
    return _texto(Path(caminho).as_uri()) if caminho.startswith("/") else _texto("")


def _fundo_set(valor):
    uri = str(valor).strip("'")
    caminho = unquote(urlparse(uri).path) if uri.startswith("file:") else uri
    if not Path(caminho).is_file():
        raise OSError("a imagem não existe")
    _ok(osascript('tell application "System Events" to tell every desktop to set picture to '
                  "(item 1 of argv)", args=(caminho,)), "o macOS não aceitou o papel de parede")


def _nao_da(_valor=None):
    raise OSError(SO_NOS_AJUSTES)


# (esquema, chave) -> (ler, gravar)
CHAVES = {
    ("org.gnome.desktop.interface", "color-scheme"): (_tema_get, _tema_set),
    ("org.gnome.desktop.interface", "gtk-theme"): (_gtk_get, lambda v: None),
    ("org.gnome.desktop.a11y.applications", "screen-reader-enabled"): (_leitor_get, _leitor_set),
    ("org.gnome.desktop.background", "picture-uri"): (_fundo_get, _fundo_set),
    ("org.gnome.desktop.background", "picture-uri-dark"): (_fundo_get, lambda v: None),
    ("org.gnome.desktop.background", "picture-options"): (lambda: _texto("zoom"), lambda v: None),
}
# chaves que existem no Mac, mas o sistema só deixa mexer pelos Ajustes
SO_LEITURA = {
    ("org.gnome.desktop.interface", "text-scaling-factor"): "1.00",
    ("org.gnome.desktop.interface", "cursor-size"): "24",
    ("org.gnome.desktop.a11y.interface", "high-contrast"): "false",
    ("org.gnome.desktop.a11y.applications", "screen-magnifier-enabled"): "false",
    ("org.gnome.desktop.a11y.magnifier", "mag-factor"): "2.0",
    ("org.gnome.desktop.a11y.keyboard", "stickykeys-enable"): "false",
    ("org.gnome.desktop.notifications", "show-banners"): "true",
}


def gsettings(*args: str) -> tuple:
    if not args:
        return False, "faltou o comando"
    acao, resto = args[0], list(args[1:])
    if acao == "list-keys" and resto:
        return True, "\n".join(chave for esquema, chave in list(CHAVES) + list(SO_LEITURA)
                               if esquema == resto[0])
    if acao in ("get", "set") and len(resto) >= 2:
        par = (resto[0], resto[1])
        if par in SO_LEITURA:
            return (True, SO_LEITURA[par]) if acao == "get" else (False, SO_NOS_AJUSTES)
        if par not in CHAVES:
            return False, f"No such key \"{resto[1]}\" no Mac"
        try:
            if acao == "get":
                return True, CHAVES[par][0]()
            if len(resto) < 3:
                return False, "faltou o valor"
            CHAVES[par][1](resto[2])
            return True, ""
        except Exception as e:      # noqa: BLE001
            return False, str(e)
    if acao == "reset" and len(resto) >= 2:
        return False, "no Mac o plugin grava o valor de antes"
    return False, f"o Mac não tem \"gsettings {acao}\""
