#!/usr/bin/env bash
# Liga o Atlas no Mac (o mesmo que o atlas.sh faz no Linux).
#   ./atlas_mac.sh             liga o Atlas
#   ./atlas_mac.sh acordar     acorda o Atlas (é o que a tecla do Atlas faz)
#   ./atlas_mac.sh privado     liga/desliga o modo privado, microfone mudo
#   ./atlas_mac.sh orbe        mostra o orbe passando pelos estados
#   ./atlas_mac.sh palmas      teste das palmas (mostra cada palma reconhecida)
#   ./atlas_mac.sh chegada     roda só a animação da chegada (--help mostra as opções)
#   ./atlas_mac.sh ajustes     janela de ajustes (ligar/desligar/reiniciar, "Ei, Atlas", ilha)
#   ./atlas_mac.sh configurar  configurador do primeiro uso
#   ./atlas_mac.sh gravar      grava a sua voz para treinar o "Ei, Atlas"
PASTA="$(cd "$(dirname "$0")" && pwd -P)"
cd "$PASTA"
PY="$PASTA/.venv/bin/python"
# o launchd não carrega o PATH do Terminal: Homebrew (Apple e Intel) e o uv
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
export PYTHONPATH="$PASTA"

case "${1:-}" in
  acordar) exec "$PY" -c "from ouvido.atalho import enviar; import sys; sys.exit(0 if enviar('acordar') else 1)" ;;
  privado) exec "$PY" -c "from ouvido.atalho import enviar; import sys; sys.exit(0 if enviar('privado') else 1)" ;;
  orbe)    shift; exec "$PY" -m hud.testar_orbe "$@" ;;
  palmas)  exec "$PY" -m ouvido.testar_palmas ;;
  chegada) shift; exec "$PY" -m hud.chegada.testar "$@" ;;
  ajustes) exec "$PY" -m hud.ajustes ;;
  configurar) exec "$PY" -m hud.configurador ;;
  gravar)  exec "$PY" -m ouvido.treino.gravar_minhas ;;
  treinar) echo "Treinar o \"Ei, Atlas\" de novo só funciona no Linux por enquanto." >&2
           exit 1 ;;
  *)       exec "$PY" -m nucleo.atlas "$@" ;;
esac
