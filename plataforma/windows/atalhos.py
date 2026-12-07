"""Windows: teclas globais com RegisterHotKey (sem biblioteca a mais) e canal por UDP local.

O Windows não tem soquete AF_UNIX de datagrama no Python, então o canal é UDP preso em
127.0.0.1 (nenhum outro PC alcança). A porta fica anotada no arquivo do canal
(~/.atlas/atlas.porta) e só aceita os comandos curtos do Atlas.
"""
import ctypes
import ctypes.wintypes as wt
import logging
import socket
import threading
import time
from pathlib import Path

log = logging.getLogger("atlas.atalho")

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_APP = 0x0312, 0x8000
IDS = {"acordar": 1, "privado": 2}

TECLAS_PADRAO = {"acordar": "Home", "privado": "<Super><Shift>m"}
# Win+Shift+M já é do Windows ("voltar as janelas minimizadas"): se o padrão não pegar,
# o modo privado fica no Ctrl+Alt+M.
RESERVA = {"privado": "<Control><Alt>m"}

_MODS = {"Super": MOD_WIN, "Shift": MOD_SHIFT, "Control": MOD_CONTROL, "Primary": MOD_CONTROL,
         "Alt": MOD_ALT}
_VK = {"Home": 0x24, "End": 0x23, "Insert": 0x2D, "Delete": 0x2E, "Page_Up": 0x21,
       "Page_Down": 0x22, "Pause": 0x13, "Scroll_Lock": 0x91, "Print": 0x2C, "space": 0x20,
       "Escape": 0x1B, "Tab": 0x09, "Return": 0x0D, "Left": 0x25, "Up": 0x26, "Right": 0x27,
       "Down": 0x28, "Menu": 0x5D}

_estado = {"thread": None, "thread_id": 0, "pedidas": {}, "teclas": {}, "ao_receber": None,
           "pronto": threading.Event()}


def para_windows(acel: str):
    """"<Super><Shift>m" -> (MOD_WIN|MOD_SHIFT, 0x4D); None se não der."""
    mods = 0
    resto = acel or ""
    while resto.startswith("<"):
        fim = resto.find(">")
        if fim < 0 or resto[1:fim] not in _MODS:
            return None
        mods |= _MODS[resto[1:fim]]
        resto = resto[fim + 1:]
    if len(resto) == 1 and resto.isalnum():
        return mods, ord(resto.upper())
    if resto[:1] in ("F", "f") and resto[1:].isdigit() and 1 <= int(resto[1:]) <= 24:
        return mods, 0x70 + int(resto[1:]) - 1
    vk = _VK.get(resto)
    return (mods, vk) if vk else None


def _registrar_todas():
    user32 = ctypes.windll.user32
    for id_ in IDS.values():
        user32.UnregisterHotKey(None, id_)
    _estado["teclas"] = {}
    for comando, acel in _estado["pedidas"].items():
        opcoes = [acel] + ([RESERVA[comando]] if acel == TECLAS_PADRAO.get(comando)
                           and comando in RESERVA else [])
        for opcao in opcoes:
            par = para_windows(opcao)
            if par and user32.RegisterHotKey(None, IDS[comando], par[0] | MOD_NOREPEAT, par[1]):
                _estado["teclas"][IDS[comando]] = (comando, opcao)
                break
        else:
            log.warning("Tecla do Atlas para \"%s\" (%s) ocupada por outro programa.", comando, acel)


def _laco_teclas():
    user32 = ctypes.windll.user32
    _estado["thread_id"] = ctypes.windll.kernel32.GetCurrentThreadId()
    msg = wt.MSG()
    user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)     # cria a fila desta thread
    _registrar_todas()
    _estado["pronto"].set()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == WM_APP:                              # a pessoa trocou as teclas
            _registrar_todas()
            _estado["pronto"].set()
        elif msg.message == WM_HOTKEY and msg.wParam in _estado["teclas"]:
            try:
                _estado["ao_receber"](_estado["teclas"][msg.wParam][0])
            except Exception:
                log.exception("Atalho: erro ao tratar um comando; sigo ouvindo.")


def instalar_atalhos(raiz: Path, ao_receber, teclas: dict | None = None) -> str:
    _estado["pedidas"] = dict(teclas or TECLAS_PADRAO)
    if ao_receber is not None:
        _estado["ao_receber"] = ao_receber
    if _estado["ao_receber"] is None:
        return "sem quem receba"
    pronto = _estado["pronto"] = threading.Event()
    if _estado["thread"] is None:
        t = threading.Thread(target=_laco_teclas, daemon=True, name="teclas")
        _estado["thread"] = t
        t.start()
    else:
        ctypes.windll.user32.PostThreadMessageW(_estado["thread_id"], WM_APP, 0, 0)
    pronto.wait(3)
    nomes = ", ".join(f"{a} {c}" for c, a in _estado["teclas"].values())
    log.info("Teclas do Atlas: %s.", nomes or "nenhuma")
    return "ok" if len(_estado["teclas"]) == len(_estado["pedidas"]) else "falhou"


class ServidorCanal:
    def __init__(self, caminho: Path, ao_receber):
        self.ao_receber = ao_receber
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        _porta_arquivo(caminho).write_text(str(self.sock.getsockname()[1]))
        threading.Thread(target=self._laco, daemon=True, name="atalho").start()

    def _laco(self):
        while True:
            try:
                dados, de = self.sock.recvfrom(256)
                if de[0] != "127.0.0.1":
                    continue
                dados = dados.decode(errors="ignore").strip()
                if dados:
                    self.ao_receber(dados)
            except Exception:
                log.exception("Atalho: erro ao tratar um comando; sigo ouvindo.")
                time.sleep(0.2)


def enviar(caminho: Path, comando: str) -> bool:
    """UDP não diz se alguém ouviu: confere se a porta anotada está mesmo em uso."""
    try:
        porta = int(_porta_arquivo(caminho).read_text().strip())
    except (OSError, ValueError):
        return False
    teste = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        teste.bind(("127.0.0.1", porta))
        return False                     # conseguiu ocupar a porta: o Atlas não está lá
    except OSError:
        pass
    finally:
        teste.close()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.sendto(comando.encode(), ("127.0.0.1", porta))
        return True
    except OSError:
        return False
    finally:
        s.close()
