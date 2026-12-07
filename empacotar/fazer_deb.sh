#!/usr/bin/env bash
# Gera o instalador dist/atlas-assistente_<versão>_all.deb a partir desta pasta.
# Uso: ./empacotar/fazer_deb.sh [versão]      (sem sudo)
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
VERSAO="${1:-$(cat "$RAIZ/VERSAO" 2>/dev/null || echo 0.1.0)}"
THREE="0.170.0"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PKG="$TMP/pacote"
COD="$TMP/codigo"

# 1. o código (sem testes, sem o próprio empacotador, sem lixo)
mkdir -p "$COD"
tar -C "$RAIZ" --exclude=.git --exclude=.venv --exclude=__pycache__ --exclude='*.pyc' \
    --exclude=./tests --exclude=./empacotar --exclude=./dist --exclude=.env -cf - . | tar -C "$COD" -xf -
echo "$VERSAO" > "$COD/VERSAO"
mkdir -p "$COD/hud/web/vendor"
curl -fsSL "https://cdn.jsdelivr.net/npm/three@$THREE/build/three.module.min.js" \
     -o "$COD/hud/web/vendor/three.module.min.js"

# 2. a estrutura do pacote
mkdir -p "$PKG/DEBIAN" "$PKG/usr/share/atlas-assistente" "$PKG/usr/bin" \
         "$PKG/usr/share/applications" "$PKG/usr/share/icons/hicolor/scalable/apps"
tar -C "$COD" -czf "$PKG/usr/share/atlas-assistente/atlas.tar.gz" .
echo "$VERSAO" > "$PKG/usr/share/atlas-assistente/VERSAO"
install -m 755 "$RAIZ/empacotar/preparar.sh" "$PKG/usr/share/atlas-assistente/preparar.sh"
install -m 755 "$RAIZ/empacotar/iniciar.sh" "$PKG/usr/bin/atlas-assistente"
install -m 644 "$RAIZ/empacotar/icone.svg" "$PKG/usr/share/icons/hicolor/scalable/apps/com.atlas.Atlas.svg"
cat > "$PKG/usr/share/applications/com.atlas.Atlas.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Atlas
Comment=Assistente de voz para o seu PC
Exec=atlas-assistente
Icon=com.atlas.Atlas
Terminal=false
Categories=Utility;Accessibility;
Keywords=assistente;voz;atlas;
StartupWMClass=com.atlas.Atlas
DESK

TAMANHO=$(du -sk "$PKG/usr" | cut -f1)
cat > "$PKG/DEBIAN/control" <<CTRL
Package: atlas-assistente
Version: $VERSAO
Section: utils
Priority: optional
Architecture: all
Installed-Size: $TAMANHO
Depends: bash, curl, zenity, ffmpeg, libportaudio2, libnotify-bin, mpv, playerctl, wmctrl, xdotool, python3-pyatspi
Recommends: brightnessctl, gnome-shell
Maintainer: Os autores do Atlas <atlas@localhost>
Homepage: https://github.com/andreulbrich2012-maker/atlas-assistente
Description: Atlas, assistente de voz para o PC
 Diga "Ei, Atlas" e converse: ele abre programas, lê mensagens, toca música,
 lembra das coisas e tem mais de 100 plugins. Na primeira vez que abrir, ele
 prepara tudo na sua pasta e começa pelo configurador.
CTRL

mkdir -p "$RAIZ/dist"
dpkg-deb --root-owner-group --build "$PKG" "$RAIZ/dist/atlas-assistente_${VERSAO}_all.deb"
ls -la "$RAIZ/dist/"
