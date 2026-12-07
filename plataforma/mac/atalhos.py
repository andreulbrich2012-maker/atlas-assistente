"""macOS: teclas globais pelo pynput (precisa da permissão "Monitoramento de Entrada" em
Ajustes do Sistema → Privacidade e Segurança) e o canal pelo mesmo soquete AF_UNIX do Linux.

Teclado de Mac quase nunca tem a tecla Home, então o padrão aqui é Control+Option+A para
acordar e Control+Option+M para o modo privado. A pessoa troca nos Ajustes como no Linux.
"""
import logging
import os
import socket
import threading
import time
from pathlib import Path

log = logging.getLogger("atlas.atalho")

TECLAS_PADRAO = {"acordar": "<Control><Alt>a", "privado": "<Control><Alt>m"}

# nomes do GTK -> nomes do pynput
_MODS = {"Super": "<cmd>", "Shift": "<shift>", "Control": "<ctrl>", "Primary": "<cmd>",
         "Alt": "<alt>"}
_TECLAS = {"Home": "<home>", "End": "<end>", "Page_Up": "<page_up>", "Page_Down": "<page_down>",
           "space": "<space>", "Escape": "<esc>", "Tab": "<tab>", "Return": "<enter>",
           "Left": "<left>", "Up": "<up>", "Right": "<right>", "Down": "<down>",
           "Delete": "<delete>", "Insert": "<insert>", "Pause": "<pause>", "Print": "<print_screen>"}

_estado = {"ouvinte": None, "ao_receber": None, "teclas": {}}


def para_pynput(acel: str):
    """"<Control><Alt>a" -> "<ctrl>+<alt>+a"; None se não der."""
    partes, resto = [], acel or ""
    while resto.startswith("<"):
        fim = resto.find(">")
        if fim < 0 or resto[1:fim] not in _MODS:
            return None
        partes.append(_MODS[resto[1:fim]])
        resto = resto[fim + 1:]
    if len(resto) == 1 and resto.isascii() and resto.isalnum():
        partes.append(resto.lower())
    elif resto[:1] in ("F", "f") and resto[1:].isdigit() and 1 <= int(resto[1:]) <= 20:
        partes.append(f"<f{int(resto[1:])}>")
    elif resto in _TECLAS:
        partes.append(_TECLAS[resto])
    else:
        return None
    return "+".join(partes)


def _chamar(comando: str):
    try:
        _estado["ao_receber"](comando)
    except Exception:
        log.exception("Atalho: erro ao tratar um comando; sigo ouvindo.")


def instalar_atalhos(raiz: Path, ao_receber, teclas: dict | None = None) -> str:
    if ao_receber is not None:
        _estado["ao_receber"] = ao_receber
    if _estado["ao_receber"] is None:
        return "sem quem receba"
    try:
        from pynput import keyboard
    except ImportError:
        log.warning("pynput não instalado: sem teclas do Atlas (use `atlas_mac.sh acordar`).")
        return "sem pynput"
    pedidas = dict(teclas or TECLAS_PADRAO)
    mapa = {}
    for comando, acel in pedidas.items():
        combinacao = para_pynput(acel)
        if combinacao:
            mapa[combinacao] = (lambda c=comando: _chamar(c))
        else:
            log.warning("Tecla \"%s\" não serve no Mac; ficou sem atalho para %s.", acel, comando)
    if _estado["ouvinte"] is not None:
        try:
            _estado["ouvinte"].stop()
        except Exception:          # noqa: BLE001
            pass
    try:
        ouvinte = keyboard.GlobalHotKeys(mapa)
        ouvinte.daemon = True
        ouvinte.start()
    except Exception as e:         # noqa: BLE001
        log.warning("Teclas do Atlas não ligaram (%s). Libere o Atlas em Ajustes do Sistema → "
                    "Privacidade e Segurança → Monitoramento de Entrada.", e)
        return "falhou"
    _estado["ouvinte"], _estado["teclas"] = ouvinte, pedidas
    log.info("Teclas do Atlas: %s.", ", ".join(f"{a} {c}" for c, a in pedidas.items()))
    return "ok" if len(mapa) == len(pedidas) else "falhou"


# ------------------------------------------------------------------ canal (igual ao Linux)
class ServidorCanal:
    def __init__(self, caminho: Path, ao_receber):
        self.ao_receber = ao_receber
        if caminho.exists():
            caminho.unlink()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(str(caminho))
        os.chmod(caminho, 0o600)
        threading.Thread(target=self._laco, daemon=True, name="atalho").start()

    def _laco(self):
        while True:
            try:
                dados = self.sock.recv(256).decode(errors="ignore").strip()
                if dados:
                    self.ao_receber(dados)
            except Exception:
                log.exception("Atalho: erro ao tratar um comando; sigo ouvindo.")
                time.sleep(0.2)


def enviar(caminho: Path, comando: str) -> bool:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.sendto(comando.encode(), str(caminho))
        return True
    except OSError:
        return False
    finally:
        s.close()
