"""Implementação do Windows 10/11 (ctypes, psutil, pycaw, WinRT e o Agendador de Tarefas)."""
import subprocess

SEM_JANELA = 0x08000000          # CREATE_NO_WINDOW


def esconder_janelas_de_console():
    """O Atlas roda no pythonw (sem console): sem isto, todo programa de linha de comando que
    ele chama (ffmpeg, git, schtasks...) piscaria uma janela preta na tela."""
    original = subprocess.Popen.__init__
    if getattr(original, "_atlas", False):
        return

    def __init__(self, *args, **kwargs):
        if not kwargs.get("creationflags"):
            kwargs["creationflags"] = SEM_JANELA
        original(self, *args, **kwargs)

    __init__._atlas = True
    subprocess.Popen.__init__ = __init__
