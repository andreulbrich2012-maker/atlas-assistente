# SPDX-License-Identifier: GPL-3.0-or-later
"""Área de transferência (o "copiar e colar").

No Wayland do GNOME um programa sem foco não lê nem escreve a área de transferência; quem pode
é o GNOME Shell. Por isso o caminho principal é a extensão do Atlas (métodos LerArea e
CopiarArea em com.atlas.Ilha). Sem a extensão nova (precisa sair e entrar de novo na sessão
depois de instalar), cai no X11 do XWayland: um Python com Qt em modo xcb, que enxerga o que
foi copiado em apps X11 e o que o Mutter repassa. NÃO VERIFICADO: o repasse do Mutter entre
Wayland e X11 não foi testado com um app Wayland em foco.

No Windows LerArea e CopiarArea são do plataforma.janelas (user32) e sempre respondem.
"""
import os
import subprocess
import sys

from atlas_sdk import sistema
from executor.ferramentas import janelas

LIMITE = 2000                 # letras devolvidas ao Haiku
SEGURA_POR = 600              # s que o ajudante X11 segura o texto copiado (ou até outra cópia)

_LER = ("import sys\nfrom PySide6.QtGui import QGuiApplication\n"
        "a = QGuiApplication(sys.argv)\nsys.stdout.write(a.clipboard().text())\n")
_COPIAR = ("import sys\nfrom PySide6.QtCore import QTimer\nfrom PySide6.QtGui import QGuiApplication\n"
           "a = QGuiApplication(sys.argv)\nc = a.clipboard()\nc.setText(sys.stdin.read())\n"
           "c.dataChanged.connect(a.quit)\nQTimer.singleShot(int(sys.argv[1]) * 1000, a.quit)\n"
           "print('ok', flush=True)\na.exec()\n")


def _ambiente():
    amb = dict(os.environ, QT_QPA_PLATFORM="xcb")
    amb.setdefault("DISPLAY", ":0")
    return amb


def ler() -> str:
    """O texto copiado agora ('' se não for texto). Levanta erro se nenhum caminho funcionou."""
    try:
        return janelas.chamar("LerArea") or ""
    except janelas.ExtensaoAusente:
        pass
    r = subprocess.run([sys.executable, "-c", _LER], capture_output=True, text=True, timeout=8,
                       env=_ambiente(), stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise RuntimeError("sem área de transferência")
    return r.stdout


def copiar(texto: str) -> bool:
    try:
        return bool(janelas.chamar("CopiarArea", texto))
    except janelas.ExtensaoAusente:
        pass
    # o dono do texto no X11 precisa continuar vivo: um processo à parte segura a cópia
    p = subprocess.Popen([sys.executable, "-c", _COPIAR, str(SEGURA_POR)], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                         env=_ambiente(), **sistema.destacado())
    p.stdin.write(texto)
    p.stdin.close()
    linha = p.stdout.readline()
    p.stdout.close()
    return linha.strip() == "ok"
