"""Instala o "app" Atlas no GNOME: o .desktop (pesquisar "Atlas" abre os ajustes) e o ícone.

  ~/.local/share/applications/com.atlas.Atlas.desktop
  ~/.local/share/icons/hicolor/scalable/apps/atlas.svg

Sem Qt e sem tocar no serviço (isso é com o config/aplicar_app.sh). Chamado pelo instalar.sh:
  .venv/bin/python -m hud.ajustes.instalar [--casa PASTA]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

from hud.ajustes.servico import ID_APP

RAIZ = Path(__file__).resolve().parent.parent.parent
ICONE = RAIZ / "config" / "app" / "atlas.svg"


def _aspas(caminho: str) -> str:
    """Argumento do Exec= segundo a especificação de .desktop (aspas se precisar)."""
    if not any(c in caminho for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return caminho
    escapado = caminho.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`") \
        .replace("$", "\\$")
    return f'"{escapado}"'


def desktop(pasta: Path | str = RAIZ) -> str:
    atlas = _aspas(str(Path(pasta) / "atlas.sh"))
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.5",
        "Name=Atlas",
        "GenericName=Assistente de voz",
        "Comment=Ver se o Atlas está ligado, ligar, desligar, reiniciar e ajustar",
        "Keywords=atlas;assistente;voz;ei atlas;ajustes;jarvis;",
        f"Exec={atlas} ajustes",
        "Icon=atlas",
        "Terminal=false",
        "Categories=Utility;Settings;",
        "StartupNotify=true",
        f"StartupWMClass={ID_APP}",
        "SingleMainWindow=true",
        "",
    ])


def instalar(casa: Path | str | None = None, pasta: Path | str = RAIZ) -> list[Path]:
    casa = Path(casa) if casa else Path.home()
    apps = casa / ".local" / "share" / "applications"
    icones = casa / ".local" / "share" / "icons" / "hicolor"
    apps.mkdir(parents=True, exist_ok=True)
    (icones / "scalable" / "apps").mkdir(parents=True, exist_ok=True)
    arq_desktop = apps / f"{ID_APP}.desktop"
    arq_desktop.write_text(desktop(pasta), encoding="utf-8")
    arq_icone = icones / "scalable" / "apps" / "atlas.svg"
    shutil.copyfile(ICONE, arq_icone)
    # avisa o GNOME (se as ferramentas existirem; sem elas ele acha sozinho em instantes)
    for cmd in (["update-desktop-database", "-q", str(apps)],
                ["gtk-update-icon-cache", "-q", "-t", "-f", str(icones)]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, check=False, capture_output=True)
    return [arq_desktop, arq_icone]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--casa", help="pasta home de destino (padrão: a sua)")
    args = ap.parse_args()
    for arq in instalar(args.casa):
        print(arq)


if __name__ == "__main__":
    main()
