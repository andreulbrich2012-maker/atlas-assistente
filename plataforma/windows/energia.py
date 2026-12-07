"""Windows: LockWorkStation, shutdown.exe, SetSuspendState, SC_MONITORPOWER, GetLastInputInfo."""
import ctypes
import subprocess

import psutil

SEM_JANELA = 0x08000000


def bloquear_tela() -> bool:
    return bool(ctypes.windll.user32.LockWorkStation())


def tela_bloqueada():
    """Com a tela travada quem está na frente é o LogonUI.exe."""
    try:
        return any((p.info.get("name") or "").lower() == "logonui.exe"
                   for p in psutil.process_iter(["name"]))
    except psutil.Error:
        return None


def desligamento(acao: str) -> str:
    try:
        if acao == "suspender":
            # SetSuspendState(hibernar=False, forçar=False, sem_acordar=False)
            ok = ctypes.WinDLL("PowrProf.dll").SetSuspendState(False, False, False)
            return "ok" if ok else "recusou"
        cmd = ["shutdown.exe", "/r" if acao == "reiniciar" else "/s", "/t", "0"]
        r = subprocess.run(cmd, capture_output=True, timeout=10, creationflags=SEM_JANELA)
        return "ok" if r.returncode == 0 else "recusou"
    except OSError:
        return "sem"


def monitores_dormindo(dormir: bool) -> bool:
    # WM_SYSCOMMAND / SC_MONITORPOWER: 2 apaga, -1 acende
    HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER = 0xFFFF, 0x0112, 0xF170
    u = ctypes.windll.user32
    if dormir:
        u.PostMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2)
    else:
        u.PostMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, -1)
        u.mouse_event(0x0001, 0, 1, 0, 0)       # um "mexidinha" de mouse garante que acende
        u.mouse_event(0x0001, 0, -1, 0, 0)
    return True


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def segundos_parado():
    info = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    agora = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((agora - info.dwTime) & 0xFFFFFFFF) / 1000.0
