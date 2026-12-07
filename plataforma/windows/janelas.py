"""Windows: as janelas dos outros programas pelo user32 (o que no GNOME é a extensão).

Os métodos e as respostas são os mesmos da extensão (ver plataforma/janelas.py). O id de cada
janela é o HWND em texto. "Tela cheia" não existe igual para todo programa no Windows: nos
navegadores e players vai o F11 (o deles); nos outros a janela perde a borda e cobre o monitor.
"""
import ctypes
import ctypes.wintypes as wt
import json
import logging
import time
from pathlib import Path

log = logging.getLogger("atlas.janelas")
AVISA_MUDANCAS = False          # ninguém avisa: a ilha pergunta o Estado de tempos em tempos


class ExtensaoAusente(Exception):
    """Mantido pelo formato comum; no Windows quase nunca acontece."""


user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
kernel32 = ctypes.WinDLL("kernel32")

HWND = wt.HWND
_ENUM = ctypes.WINFUNCTYPE(wt.BOOL, HWND, wt.LPARAM)
_ENUM_MON = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)


def _tipos():
    u = user32
    u.EnumWindows.argtypes = [_ENUM, wt.LPARAM]
    u.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.c_void_p, _ENUM_MON, wt.LPARAM]
    for nome in ("IsWindowVisible", "IsIconic", "IsZoomed", "SetForegroundWindow",
                 "BringWindowToTop", "IsWindow"):
        getattr(u, nome).argtypes = [HWND]
    u.ShowWindow.argtypes = [HWND, ctypes.c_int]
    u.GetWindow.argtypes = [HWND, wt.UINT]
    u.GetWindow.restype = HWND
    u.GetForegroundWindow.restype = HWND
    u.GetWindowTextLengthW.argtypes = [HWND]
    u.GetWindowTextW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
    u.GetClassNameW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(wt.DWORD)]
    u.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wt.RECT)]
    u.GetWindowLongPtrW.argtypes = [HWND, ctypes.c_int]
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [HWND, ctypes.c_int, ctypes.c_ssize_t]
    u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowPos.argtypes = [HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, wt.UINT]
    u.PostMessageW.argtypes = [HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    u.MonitorFromWindow.argtypes = [HWND, wt.DWORD]
    u.MonitorFromWindow.restype = wt.HMONITOR
    u.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
    u.MonitorFromPoint.restype = wt.HMONITOR
    u.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.c_void_p]
    dwmapi.DwmGetWindowAttribute.argtypes = [HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
    u.OpenClipboard.argtypes = [HWND]
    u.GetClipboardData.restype = wt.HANDLE
    u.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
    u.SetClipboardData.restype = wt.HANDLE
    kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wt.HGLOBAL
    kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]


_tipos()

GW_OWNER = 4
GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CAPTION, WS_THICKFRAME, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x00C00000, 0x00040000, 0x80, 0x40000
SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE, SW_SHOWNOACTIVATE = 3, 6, 9, 4
WM_CLOSE = 0x0010
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
MONITOR_DEFAULTTONEAREST, MONITORINFOF_PRIMARY = 2, 1
SWP_NOZORDER, SWP_FRAMECHANGED, SWP_NOACTIVATE = 0x4, 0x20, 0x10
NAVEGADORES = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "vlc", "mpc-hc64",
               "mpc-be64", "wmplayer", "potplayermini64"}


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD)]


# ------------------------------------------------------------------ monitores
def _monitores() -> list:
    lista = []

    def cada(hmon, _hdc, _rect, _dado):
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        user32.GetMonitorInfoW(hmon, ctypes.byref(info))
        r = info.rcMonitor
        lista.append({"hmon": hmon, "x": r.left, "y": r.top, "largura": r.right - r.left,
                      "altura": r.bottom - r.top, "primario": bool(info.dwFlags & MONITORINFOF_PRIMARY),
                      "trabalho": (info.rcWork.left, info.rcWork.top, info.rcWork.right,
                                   info.rcWork.bottom)})
        return True

    user32.EnumDisplayMonitors(None, None, _ENUM_MON(cada), 0)
    for i, m in enumerate(lista):
        m["indice"] = i
    return lista


def _indice_monitor(hwnd, mons=None) -> int:
    mons = mons if mons is not None else _monitores()
    hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    for m in mons:
        if m["hmon"] == hmon:
            return m["indice"]
    return 0


# ------------------------------------------------------------------ janelas
def _texto(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _classe(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _escondida_pelo_sistema(hwnd) -> bool:
    """Janelas "cloaked" (apps da loja suspensos, outras áreas de trabalho)."""
    valor = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(valor), ctypes.sizeof(valor))
    return valor.value != 0


def _do_usuario(hwnd) -> bool:
    if not user32.IsWindowVisible(hwnd) or _escondida_pelo_sistema(hwnd):
        return False
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    if ex & WS_EX_TOOLWINDOW:
        return False
    if user32.GetWindow(hwnd, GW_OWNER) and not ex & WS_EX_APPWINDOW:
        return False
    titulo = _texto(hwnd)
    return bool(titulo) and not titulo.startswith("Atlas") \
        and _classe(hwnd) not in ("Progman", "WorkerW", "Shell_TrayWnd")


def _janelas() -> list:
    """Da mais de cima (mais recente) para a mais de baixo, como a extensão."""
    lista = []

    def cada(hwnd, _dado):
        if hwnd and _do_usuario(hwnd):
            lista.append(hwnd)
        return True

    user32.EnumWindows(_ENUM(cada), 0)
    return lista


def _processo(hwnd) -> tuple:
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        import psutil
        p = psutil.Process(pid.value)
        return p.name().removesuffix(".exe"), p.exe()
    except Exception:                               # noqa: BLE001
        return "", ""


def _retangulo(hwnd) -> wt.RECT:
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r


def _visivel(hwnd) -> wt.RECT:
    r = wt.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r),
                                    ctypes.sizeof(r)) != 0:
        return _retangulo(hwnd)
    return r


def _cobre_o_monitor(hwnd, mons) -> bool:
    r = _retangulo(hwnd)
    m = mons[_indice_monitor(hwnd, mons)] if mons else None
    return bool(m) and r.left <= m["x"] and r.top <= m["y"] \
        and r.right >= m["x"] + m["largura"] and r.bottom >= m["y"] + m["altura"] \
        and not user32.IsZoomed(hwnd)


def _descrever(hwnd, foco, mons) -> dict:
    app, exe = _processo(hwnd)
    b, v = _retangulo(hwnd), _visivel(hwnd)
    return {
        "id": str(hwnd), "titulo": _texto(hwnd), "app": app, "app_id": exe,
        "classe": _classe(hwnd), "monitor": _indice_monitor(hwnd, mons),
        "minimizada": bool(user32.IsIconic(hwnd)), "tela_cheia": _cobre_o_monitor(hwnd, mons),
        "maximizada": bool(user32.IsZoomed(hwnd)), "em_foco": hwnd == foco,
        "area_de_trabalho": 0, "x": b.left, "y": b.top,
        "visivel": {"x": v.left, "y": v.top, "largura": v.right - v.left, "altura": v.bottom - v.top},
    }


def _achar(id_) -> int | None:
    try:
        hwnd = int(id_)
    except (TypeError, ValueError):
        return None
    return hwnd if hwnd in _janelas() else None


def _focar(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # o Windows só deixa trazer para a frente quem acabou de receber tecla: um Alt solto resolve
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)


# ------------------------------------------------------------------ tela cheia
_antes_da_tela_cheia: dict = {}         # hwnd -> (estilo, (x, y, largura, altura))


def _tela_cheia(hwnd, liga: bool):
    app, _exe = _processo(hwnd)
    if app.lower() in NAVEGADORES:
        if liga == _cobre_o_monitor(hwnd, _monitores()):
            return
        _focar(hwnd)
        time.sleep(0.1)
        user32.keybd_event(0x7A, 0, 0, 0)            # F11
        user32.keybd_event(0x7A, 0, 2, 0)
        return
    if liga:
        if hwnd in _antes_da_tela_cheia:
            return
        estilo = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
        r = _retangulo(hwnd)
        _antes_da_tela_cheia[hwnd] = (estilo, (r.left, r.top, r.right - r.left, r.bottom - r.top))
        m = _monitores()[_indice_monitor(hwnd)]
        _focar(hwnd)
        user32.SetWindowLongPtrW(hwnd, GWL_STYLE, estilo & ~(WS_CAPTION | WS_THICKFRAME))
        user32.SetWindowPos(hwnd, None, m["x"], m["y"], m["largura"], m["altura"],
                            SWP_NOZORDER | SWP_FRAMECHANGED)
    else:
        antes = _antes_da_tela_cheia.pop(hwnd, None)
        if antes:
            user32.SetWindowLongPtrW(hwnd, GWL_STYLE, antes[0])
            user32.SetWindowPos(hwnd, None, *antes[1], SWP_NOZORDER | SWP_FRAMECHANGED)


def _mover_para_monitor(hwnd, destino: int) -> bool:
    mons = _monitores()
    if not 0 <= destino < len(mons):
        return False
    origem = mons[_indice_monitor(hwnd, mons)]
    alvo = mons[destino]
    maximizada = user32.IsZoomed(hwnd)
    if maximizada:
        user32.ShowWindow(hwnd, SW_RESTORE)
    r = _retangulo(hwnd)
    larg, alt = r.right - r.left, r.bottom - r.top
    x = alvo["x"] + min(max(r.left - origem["x"], 0), max(alvo["largura"] - larg, 0))
    y = alvo["y"] + min(max(r.top - origem["y"], 0), max(alvo["altura"] - alt, 0))
    user32.SetWindowPos(hwnd, None, x, y, larg, alt, SWP_NOZORDER | SWP_NOACTIVATE)
    if maximizada:
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
    return True


# ------------------------------------------------------------------ cursor
# No GNOME o "cursor do Atlas" é um desenho da extensão (o mouse da pessoa nunca se mexe).
# Aqui ainda não tem esse desenho: CursorIr devolve 0 e o clique acontece sem a animação.


# ------------------------------------------------------------------ área de transferência
CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x2


def _abrir_area() -> bool:
    for _ in range(10):                               # outro programa pode estar com ela
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.05)
    return False


def _ler_area() -> str:
    if not _abrir_area():
        return ""
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else ""
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def _copiar_area(texto: str) -> bool:
    dados = ctypes.create_unicode_buffer(texto)
    tamanho = ctypes.sizeof(dados)
    if not _abrir_area():
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, tamanho)
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, dados, tamanho)
        kernel32.GlobalUnlock(h)
        return bool(user32.SetClipboardData(CF_UNICODETEXT, h))
    finally:
        user32.CloseClipboard()


# ------------------------------------------------------------------ métodos
def _estado() -> dict:
    mons = _monitores()
    foco = user32.GetForegroundWindow()
    cheio = None
    if foco and _do_usuario(foco) and _cobre_o_monitor(foco, mons):
        cheio = _indice_monitor(foco, mons)
    primario = next((m["indice"] for m in mons if m["primario"]), 0)
    return {"primario": primario,
            "monitores": [{"indice": m["indice"], "x": m["x"], "y": m["y"],
                           "largura": m["largura"], "altura": m["altura"],
                           "tela_cheia": m["indice"] == cheio} for m in mons]}


def _minimizar_tudo() -> list:
    feitas = []
    for hwnd in _janelas():
        if not user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_MINIMIZE)
            feitas.append(str(hwnd))
    return feitas


def _restaurar_tudo(ids) -> int:
    alvos = {str(i) for i in ids or []}
    janelas = [h for h in _janelas() if str(h) in alvos][::-1]
    for hwnd in janelas:
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    if janelas:
        _focar(janelas[-1])
    return len(janelas)


def _com_janela(id_, acao) -> bool:
    hwnd = _achar(id_)
    if hwnd is None:
        return False
    try:
        r = acao(hwnd)
        return True if r is None else bool(r)
    except Exception as e:                            # noqa: BLE001
        log.warning("Ação na janela %s falhou: %s", id_, e)
        return False


def _print(caminho: str) -> bool:
    import mss
    import mss.tools
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    with mss.mss() as tela:
        foto = tela.grab(tela.monitors[0])            # todos os monitores juntos
        mss.tools.to_png(foto.rgb, foto.size, output=str(caminho))
    return True


METODOS = {
    "Estado": lambda: json.dumps(_estado()),
    "ListarJanelas": lambda: json.dumps(
        [_descrever(h, user32.GetForegroundWindow(), _monitores()) for h in _janelas()]),
    "Focar": lambda id_: _com_janela(id_, _focar),
    "Minimizar": lambda id_: _com_janela(id_, lambda h: user32.ShowWindow(h, SW_MINIMIZE) or None),
    "Restaurar": lambda id_: _com_janela(id_, _focar),
    "TelaCheia": lambda id_, liga: _com_janela(id_, lambda h: _tela_cheia(h, bool(liga))),
    "Maximizar": lambda id_, liga: _com_janela(
        id_, lambda h: (_focar(h), user32.ShowWindow(h, SW_MAXIMIZE if liga else SW_RESTORE))[0]),
    "MoverParaMonitor": lambda id_, monitor: _com_janela(
        id_, lambda h: _mover_para_monitor(h, int(monitor))),
    "Fechar": lambda id_: _com_janela(id_, lambda h: user32.PostMessageW(h, WM_CLOSE, 0, 0) or None),
    "MinimizarTudo": lambda: json.dumps(_minimizar_tudo()),
    "RestaurarTudo": _restaurar_tudo,
    "CursorEsconder": lambda: None,
    "Print": _print,
    "LerArea": _ler_area,
    "CopiarArea": lambda texto: _copiar_area(str(texto)),
}


def chamar(metodo: str, *argumentos, endereco=None, espera_ms: int = 3000):
    if metodo == "CursorIr":
        return 0
    funcao = METODOS.get(metodo)
    if funcao is None:
        raise ExtensaoAusente(f"UnknownMethod {metodo}")
    return funcao(*argumentos)
