"""Windows: as chaves do GNOME que os plugins usam, feitas com o registro e o user32.

Os plugins de Tema, Papel de parede, Acessibilidade e Foco falam "gsettings get/set
<esquema> <chave> [valor]". Aqui cada chave conhecida vira a configuração parecida do
Windows, devolvendo o texto no MESMO formato do gsettings ('texto' entre aspas, true/false,
números), então o plugin não muda nada. Chave que o Windows não tem: (False, motivo).

Tudo só no usuário (HKCU), sem administrador.
"""
import ctypes
import ctypes.wintypes as wt
import subprocess
import winreg
from pathlib import Path
from urllib.parse import unquote, urlparse

HKCU = winreg.HKEY_CURRENT_USER
PERSONALIZAR = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
ACESSIBILIDADE = r"Software\Microsoft\Accessibility"
LUPA = r"Software\Microsoft\ScreenMagnifier"
NOTIFICACOES = r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
AREA_DE_TRABALHO = r"Control Panel\Desktop"

SPI_GETHIGHCONTRAST, SPI_SETHIGHCONTRAST = 0x42, 0x43
SPI_GETSTICKYKEYS, SPI_SETSTICKYKEYS = 0x3A, 0x3B
SPI_GETDESKWALLPAPER, SPI_SETDESKWALLPAPER = 0x73, 0x14
SPIF_GRAVAR = 0x1 | 0x2               # SPIF_UPDATEINIFILE | SPIF_SENDCHANGE
HCF_HIGHCONTRASTON, SKF_STICKYKEYSON = 0x1, 0x1
WM_SETTINGCHANGE, HWND_BROADCAST = 0x1A, 0xFFFF


class _HIGHCONTRAST(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwFlags", wt.DWORD), ("lpszDefaultScheme", wt.LPWSTR)]


class _STICKYKEYS(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwFlags", wt.DWORD)]


# ------------------------------------------------------------------ ajudantes
def _ler(caminho: str, nome: str, padrao=None):
    try:
        with winreg.OpenKey(HKCU, caminho) as k:
            return winreg.QueryValueEx(k, nome)[0]
    except OSError:
        return padrao


def _gravar(caminho: str, nome: str, valor, tipo=winreg.REG_DWORD):
    with winreg.CreateKeyEx(HKCU, caminho, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, nome, 0, tipo, valor)


def _avisar_mudanca(area: str):
    """Avisa os programas abertos que a configuração mudou (sem travar se um não responder)."""
    resultado = wt.DWORD()
    ctypes.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, area, 0x2,
                                             2000, ctypes.byref(resultado))


def _bool(texto: str) -> bool:
    return str(texto).strip().strip("'").lower() in ("true", "1", "yes")


def _texto(valor) -> str:
    return "'" + str(valor) + "'"


def _rodando(exe: str) -> bool:
    try:
        import psutil
        return any((p.info.get("name") or "").lower() == exe.lower()
                   for p in psutil.process_iter(["name"]))
    except Exception:          # noqa: BLE001
        return False


def _ligar_programa(exe: str, liga: bool):
    if liga:
        if not _rodando(exe):
            subprocess.Popen([exe], close_fds=True, creationflags=0x00000008)    # DETACHED
        return
    try:
        import psutil
        for p in psutil.process_iter(["name"]):
            if (p.info.get("name") or "").lower() == exe.lower():
                p.terminate()
    except Exception:          # noqa: BLE001
        pass


# ------------------------------------------------------------------ cada chave
def _tema_get():
    claro = _ler(PERSONALIZAR, "AppsUseLightTheme", 1)
    return _texto("default" if claro else "prefer-dark")


def _tema_set(valor):
    claro = 0 if str(valor).strip("'") == "prefer-dark" else 1
    _gravar(PERSONALIZAR, "AppsUseLightTheme", claro)
    _gravar(PERSONALIZAR, "SystemUsesLightTheme", claro)
    _avisar_mudanca("ImmersiveColorSet")


def _gtk_get():
    return _texto("Adwaita" if _ler(PERSONALIZAR, "AppsUseLightTheme", 1) else "Adwaita-dark")


def _letras_get():
    return f"{(_ler(ACESSIBILIDADE, 'TextScaleFactor', 100) or 100) / 100:.2f}"


def _letras_set(valor):
    fator = max(100, min(225, round(float(valor) * 100)))
    _gravar(ACESSIBILIDADE, "TextScaleFactor", fator)
    _avisar_mudanca("WindowMetrics")


def _cursor_get():
    return str(round((_ler(r"Control Panel\Cursors", "CursorBaseSize", 32) or 32) * 24 / 32))


def _cursor_set(valor):
    _gravar(r"Control Panel\Cursors", "CursorBaseSize", max(32, min(256, round(int(valor) * 32 / 24))))
    ctypes.windll.user32.SystemParametersInfoW(0x57, 0, None, SPIF_GRAVAR)     # SPI_SETCURSORS


def _contraste_get():
    hc = _HIGHCONTRAST(ctypes.sizeof(_HIGHCONTRAST), 0, None)
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETHIGHCONTRAST, hc.cbSize, ctypes.byref(hc), 0)
    return "true" if hc.dwFlags & HCF_HIGHCONTRASTON else "false"


def _contraste_set(valor):
    hc = _HIGHCONTRAST(ctypes.sizeof(_HIGHCONTRAST), 0, None)
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETHIGHCONTRAST, hc.cbSize, ctypes.byref(hc), 0)
    hc.dwFlags = (hc.dwFlags | HCF_HIGHCONTRASTON) if _bool(valor) else \
        (hc.dwFlags & ~HCF_HIGHCONTRASTON)
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_SETHIGHCONTRAST, hc.cbSize,
                                                      ctypes.byref(hc), SPIF_GRAVAR):
        raise OSError("o Windows não deixou mudar o alto contraste")


def _aderencia_get():
    sk = _STICKYKEYS(ctypes.sizeof(_STICKYKEYS), 0)
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETSTICKYKEYS, sk.cbSize, ctypes.byref(sk), 0)
    return "true" if sk.dwFlags & SKF_STICKYKEYSON else "false"


def _aderencia_set(valor):
    sk = _STICKYKEYS(ctypes.sizeof(_STICKYKEYS), 0)
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETSTICKYKEYS, sk.cbSize, ctypes.byref(sk), 0)
    sk.dwFlags = (sk.dwFlags | SKF_STICKYKEYSON) if _bool(valor) else (sk.dwFlags & ~SKF_STICKYKEYSON)
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_SETSTICKYKEYS, sk.cbSize,
                                                      ctypes.byref(sk), SPIF_GRAVAR):
        raise OSError("o Windows não deixou mudar as teclas de aderência")


def _zoom_get():
    return f"{(_ler(LUPA, 'Magnification', 200) or 200) / 100:.1f}"


def _zoom_set(valor):
    _gravar(LUPA, "Magnification", max(100, min(1600, round(float(valor) * 100))))


def _fundo_get():
    buf = ctypes.create_unicode_buffer(520)
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETDESKWALLPAPER, 520, buf, 0)
    return _texto(Path(buf.value).as_uri()) if buf.value else _texto("")


def _fundo_set(valor):
    uri = str(valor).strip("'")
    caminho = unquote(urlparse(uri).path).lstrip("/") if uri.startswith("file:") else uri
    if not ctypes.windll.user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, caminho, SPIF_GRAVAR):
        raise OSError("o Windows não aceitou o papel de parede")


def _opcoes_fundo_set(valor):
    estilo = {"zoom": "10", "scaled": "6", "stretched": "2", "centered": "0",
              "wallpaper": "0", "spanned": "22"}.get(str(valor).strip("'"), "10")
    _gravar(AREA_DE_TRABALHO, "WallpaperStyle", estilo, winreg.REG_SZ)
    _gravar(AREA_DE_TRABALHO, "TileWallpaper", "1" if str(valor).strip("'") == "wallpaper" else "0",
            winreg.REG_SZ)


def _banners_get():
    return "false" if _ler(NOTIFICACOES, "NOC_GLOBAL_SETTING_TOASTS_ENABLED", 1) == 0 else "true"


def _banners_set(valor):
    _gravar(NOTIFICACOES, "NOC_GLOBAL_SETTING_TOASTS_ENABLED", 1 if _bool(valor) else 0)


# (esquema, chave) -> (ler, gravar ou None)
CHAVES = {
    ("org.gnome.desktop.interface", "color-scheme"): (_tema_get, _tema_set),
    ("org.gnome.desktop.interface", "gtk-theme"): (_gtk_get, lambda v: None),
    ("org.gnome.desktop.interface", "text-scaling-factor"): (_letras_get, _letras_set),
    ("org.gnome.desktop.interface", "cursor-size"): (_cursor_get, _cursor_set),
    ("org.gnome.desktop.a11y.interface", "high-contrast"): (_contraste_get, _contraste_set),
    ("org.gnome.desktop.a11y.applications", "screen-magnifier-enabled"): (
        lambda: "true" if _rodando("Magnify.exe") else "false",
        lambda v: _ligar_programa("Magnify.exe", _bool(v))),
    ("org.gnome.desktop.a11y.magnifier", "mag-factor"): (_zoom_get, _zoom_set),
    ("org.gnome.desktop.a11y.applications", "screen-reader-enabled"): (
        lambda: "true" if _rodando("Narrator.exe") else "false",
        lambda v: _ligar_programa("Narrator.exe", _bool(v))),
    ("org.gnome.desktop.a11y.keyboard", "stickykeys-enable"): (_aderencia_get, _aderencia_set),
    ("org.gnome.desktop.background", "picture-uri"): (_fundo_get, _fundo_set),
    ("org.gnome.desktop.background", "picture-uri-dark"): (_fundo_get, lambda v: None),
    ("org.gnome.desktop.background", "picture-options"): (lambda: _texto("zoom"), _opcoes_fundo_set),
    ("org.gnome.desktop.notifications", "show-banners"): (_banners_get, _banners_set),
}


def gsettings(*args: str) -> tuple:
    if not args:
        return False, "faltou o comando"
    acao, resto = args[0], list(args[1:])
    if acao == "list-keys" and resto:
        return True, "\n".join(chave for esquema, chave in CHAVES if esquema == resto[0])
    if acao in ("get", "set") and len(resto) >= 2:
        par = CHAVES.get((resto[0], resto[1]))
        if par is None:
            return False, f"No such key \"{resto[1]}\" no Windows"
        try:
            if acao == "get":
                return True, par[0]()
            if par[1] is None or len(resto) < 3:
                return False, "não dá para mudar"
            par[1](resto[2])
            return True, ""
        except Exception as e:      # noqa: BLE001
            return False, str(e)
    if acao == "reset" and len(resto) >= 2:
        return False, "no Windows o plugin grava o valor de antes"
    return False, f"o Windows não tem \"gsettings {acao}\""
