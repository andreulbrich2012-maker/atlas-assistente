#!/usr/bin/env bash
# Copia a extensão "Atlas — ilha" para a pasta de extensões do usuário (sem sudo).
# Ela NÃO é ligada aqui: no Wayland o GNOME só carrega extensões novas depois de sair e
# entrar de novo na sessão. Depois disso, ligue com:
#     gnome-extensions enable atlas-ilha@atlas
set -euo pipefail
ORIGEM="$(cd "$(dirname "$0")" && pwd)/gnome-extensao/atlas-ilha@atlas"
DESTINO="$HOME/.local/share/gnome-shell/extensions/atlas-ilha@atlas"
mkdir -p "$DESTINO"
cp "$ORIGEM/metadata.json" "$ORIGEM"/*.js "$DESTINO/"
echo "Extensão copiada para $DESTINO"
echo "Agora: saia e entre de novo na sessão e rode: gnome-extensions enable atlas-ilha@atlas"
