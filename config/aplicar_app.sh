#!/usr/bin/env bash
# Transforma o Atlas num "app" do GNOME:
#   - ícone (a gotinha) e com.atlas.Atlas.desktop: pesquisar "Atlas" abre a janela de ajustes
#   - serviço app-com.atlas.Atlas.service (apelido atlas.service) no lugar do atlas.service
#     antigo: o "Recursos" passa a mostrar o Atlas como um app só, somando tudo o que ele gasta
# Continua ligando junto com o PC e religando se cair.
#
# Uso:  ./config/aplicar_app.sh             instala e reinicia o Atlas (uns segundos fora do ar)
#       ./config/aplicar_app.sh --sem-ligar instala e deixa para ligar depois (o instalar.sh usa)
set -euo pipefail

PASTA="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
UNI="$HOME/.config/systemd/user"
NOVO="app-com.atlas.Atlas.service"
LIGAR=1
[ "${1:-}" = "--sem-ligar" ] && LIGAR=0
cd "$PASTA"

# 1. ícone e .desktop
PYTHONPATH="$PASTA" nice -n 19 "$PASTA/.venv/bin/python" -m plataforma.linux.instalar_app

# 2. tira o atlas.service antigo (arquivo de verdade; o apelido novo é só um link)
mkdir -p "$UNI"
if [ -f "$UNI/atlas.service" ] && [ ! -L "$UNI/atlas.service" ]; then
  echo "Parando e tirando o atlas.service antigo"
  systemctl --user stop atlas.service || true
  systemctl --user disable atlas.service || true
  rm -f "$UNI/atlas.service"
fi

# 3. serviço novo, com o caminho desta pasta
sed "s#%h/Atlas#$PASTA#" "config/systemd/$NOVO" > "$UNI/$NOVO"
systemctl --user daemon-reload
systemctl --user enable "$NOVO"          # liga com o PC + cria o apelido atlas.service
if [ "$LIGAR" = 1 ]; then
  systemctl --user restart "$NOVO"
  echo "Pronto: o Atlas agora é o app com.atlas.Atlas (no Recursos e na pesquisa do GNOME)."
fi
