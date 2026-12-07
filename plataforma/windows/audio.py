"""Windows: volume pelo pycaw (Core Audio) e música pelo controle de mídia do Windows
(o mesmo do painel de volume: Spotify, navegador, VLC...), via WinRT. Sem o WinRT, as
teclas de mídia."""
import asyncio
import ctypes
import sys
from pathlib import Path


# ------------------------------------------------------------------ volume
def _volume():
    import comtypes
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    comtypes.CoInitialize()                 # as ferramentas rodam em threads do executor
    alto_falantes = AudioUtilities.GetSpeakers()
    pronto = getattr(alto_falantes, "EndpointVolume", None)       # pycaw novo
    if pronto is not None:
        return pronto
    interface = alto_falantes.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
    return ctypes.cast(interface, ctypes.POINTER(IAudioEndpointVolume))


def tem_volume() -> bool:
    try:
        _volume()
        return True
    except Exception:
        return False


def ler_volume() -> tuple:
    try:
        v = _volume()
        return round(v.GetMasterVolumeLevelScalar() * 100), bool(v.GetMute())
    except Exception as e:
        raise RuntimeError("não consegui ler o volume") from e


def definir_volume(porcento: int) -> None:
    _volume().SetMasterVolumeLevelScalar(porcento / 100.0, None)


def definir_mudo(ligar: bool) -> None:
    _volume().SetMute(1 if ligar else 0, None)


# ------------------------------------------------------------------ música (WinRT)
def _gerente_classe():
    try:
        from winrt.windows.media.control import \
            GlobalSystemMediaTransportControlsSessionManager as Gerente
        return Gerente
    except ImportError:
        return None


_METODOS = {"play": "try_play_async", "pause": "try_pause_async",
            "play-pause": "try_toggle_play_pause_async", "next": "try_skip_next_async",
            "previous": "try_skip_previous_async"}
_TECLAS = {"play": 0xB3, "pause": 0xB3, "play-pause": 0xB3, "next": 0xB0, "previous": 0xB1}
_STATUS = {4: "Playing", 5: "Paused"}       # GlobalSystemMediaTransportControlsSessionPlaybackStatus


def tem_midia() -> bool:
    return True                              # sem o WinRT ainda tem as teclas de mídia


def _tecla(vk: int):
    u = ctypes.windll.user32
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, 2, 0)              # KEYEVENTF_KEYUP


async def _midia(acao: str, todos: bool) -> bool:
    gerente = await _gerente_classe().request_async()
    sessoes = list(gerente.get_sessions()) if todos else [gerente.get_current_session()]
    feito = False
    for s in sessoes:
        if s is not None:
            feito = bool(await getattr(s, _METODOS[acao])()) or feito
    return feito


def midia(acao: str, todos: bool = False) -> bool:
    if _gerente_classe() is None:
        _tecla(_TECLAS[acao])
        return True
    try:
        return asyncio.run(_midia(acao, todos))
    except Exception:
        return False


async def _tocando():
    gerente = await _gerente_classe().request_async()
    s = gerente.get_current_session()
    if s is None:
        return None
    props = await s.try_get_media_properties_async()
    status = _STATUS.get(int(s.get_playback_info().playback_status), "Stopped")
    return status, props.artist or "", props.title or "", s.source_app_user_model_id or ""


def tocando_completo():
    """(status, artista, título, player) ou None."""
    if _gerente_classe() is None:
        return None
    try:
        return asyncio.run(_tocando())
    except Exception:
        return None


def tocando():
    t = tocando_completo()
    return t[:3] if t else None


def _python_sem_janela() -> str:
    """pythonw.exe ao lado do python.exe (não abre janela preta)."""
    w = Path(sys.executable).with_name("pythonw.exe")
    return str(w) if w.exists() else sys.executable


def comando_seguir_midia(formato: str):
    if _gerente_classe() is None:
        return None
    return [_python_sem_janela(), "-m", "plataforma.windows.midia_seguir", formato]
