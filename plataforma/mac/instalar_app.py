"""macOS: o Atlas como app do usuário (o que no Linux é plataforma/linux/instalar_app.py).

- ~/Applications/Atlas.app: abre os Ajustes (como o ícone do GNOME), com a gotinha de ícone.
- ~/Library/LaunchAgents/com.atlas.Atlas.plist: liga o Atlas ao entrar no Mac e religa se
  ele cair (o systemd --user do Mac).

Tudo no usuário, sem sudo. Rodado pelo instalar_mac.sh:
    .venv/bin/python -m plataforma.mac.instalar_app [--sem-ligar]
"""
from __future__ import annotations

import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from plataforma.mac.servico import PLIST, UNIDADE

RAIZ = Path(__file__).resolve().parents[2]
DADOS = Path.home() / ".atlas"
APP = Path.home() / "Applications" / "Atlas.app"
LOG = DADOS / "atlas-launchd.log"
PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def info_plist(pasta: Path = RAIZ) -> dict:
    return {
        "CFBundleName": "Atlas", "CFBundleDisplayName": "Atlas",
        "CFBundleIdentifier": "com.atlas.Atlas.ajustes", "CFBundleExecutable": "Atlas",
        "CFBundlePackageType": "APPL", "CFBundleIconFile": "atlas",
        "CFBundleShortVersionString": "0.1", "CFBundleVersion": "1",
        "LSMinimumSystemVersion": "13.0", "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.utilities",
        "NSMicrophoneUsageDescription": "O Atlas ouve o \"Ei, Atlas\" e o que você fala depois.",
        "NSAppleEventsUsageDescription": "O Atlas controla janelas, música e o tema a seu pedido.",
    }


def lancador(pasta: Path = RAIZ) -> str:
    atlas = str(Path(pasta) / "atlas_mac.sh").replace("'", "'\\''")
    return f"#!/bin/bash\nexec '{atlas}' ajustes\n"


def agente(pasta: Path = RAIZ) -> dict:
    return {
        "Label": UNIDADE,
        "ProgramArguments": [str(Path(pasta) / "atlas_mac.sh")],
        "WorkingDirectory": str(pasta),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},       # religa se cair; desligar pelos Ajustes vale
        "ThrottleInterval": 10,
        "ProcessType": "Interactive",
        "EnvironmentVariables": {"PATH": PATH, "PYTHONUNBUFFERED": "1"},
        "StandardOutPath": str(LOG), "StandardErrorPath": str(LOG),
    }


def gerar_icone(destino: Path) -> bool:
    """atlas.icns com a gotinha (Qt pinta o PNG; sips e iconutil do macOS fazem o .icns)."""
    try:
        from PySide6.QtGui import QGuiApplication, QImage, QPainter, Qt
        from hud.ajustes import icone
    except ImportError:
        return False
    global _APP                                    # o app Qt precisa ficar vivo até o fim
    _APP = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "atlas.png"
        img = QImage(1024, 1024, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        icone.pintar(p, 1024)
        p.end()
        img.save(str(png), "PNG")
        conjunto = Path(tmp) / "atlas.iconset"
        conjunto.mkdir()
        for lado in (16, 32, 128, 256, 512):
            for escala in (1, 2):
                px = lado * escala
                nome = f"icon_{lado}x{lado}{'@2x' if escala == 2 else ''}.png"
                subprocess.run(["sips", "-z", str(px), str(px), str(png), "--out",
                                str(conjunto / nome)], capture_output=True, check=False)
        r = subprocess.run(["iconutil", "-c", "icns", str(conjunto), "-o", str(destino)],
                           capture_output=True, check=False)
        return r.returncode == 0


def instalar_app(pasta: Path = RAIZ) -> Path:
    if APP.exists():
        shutil.rmtree(APP)
    macos = APP / "Contents" / "MacOS"
    recursos = APP / "Contents" / "Resources"
    macos.mkdir(parents=True)
    recursos.mkdir(parents=True)
    with open(APP / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump(info_plist(pasta), f)
    exe = macos / "Atlas"
    exe.write_text(lancador(pasta), encoding="utf-8")
    exe.chmod(0o755)
    if not gerar_icone(recursos / "atlas.icns"):
        print("Ícone: não deu para gerar agora (o app funciona com o ícone padrão).")
    return APP


def instalar_agente(pasta: Path = RAIZ) -> Path:
    DADOS.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    with open(PLIST, "wb") as f:
        plistlib.dump(agente(pasta), f)
    return PLIST


def main(argv: list) -> int:
    print("App:", instalar_app())
    print("Ligar com o Mac:", instalar_agente())
    if "--sem-ligar" not in argv:
        from plataforma.mac import servico
        servico.desligar()                 # recarrega o agente com o plist novo
        if servico.ligar() != 0:
            print("Não consegui ligar o Atlas agora; ele liga sozinho na próxima vez que você entrar.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
