#!/usr/bin/env bash
# Liga o Atlas.
#   ./atlas.sh           liga o Atlas
#   ./atlas.sh acordar   acorda o Atlas (é o que a tecla Home chama)
#   ./atlas.sh privado   liga/desliga o modo privado, microfone mudo (é o Super+Shift+M)
#   ./atlas.sh orbe      mostra o orbe passando pelos estados
#   ./atlas.sh palmas    teste das palmas (mostra cada palma reconhecida)
#   ./atlas.sh chegada   roda só a animação da chegada (--help mostra as opções)
#   ./atlas.sh ajustes   janela de ajustes (ligar/desligar/reiniciar, "Ei, Atlas", ilha)
PASTA="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
cd "$PASTA"
PY="$PASTA/.venv/bin/python"

# No Wayland, a janela do orbe usa o XWayland para poder ficar no canto e por cima.
export QT_QPA_PLATFORM=xcb
export QTWEBENGINE_CHROMIUM_FLAGS="--ignore-gpu-blocklist ${QTWEBENGINE_CHROMIUM_FLAGS:-}"

case "${1:-}" in
  acordar) exec "$PY" -c "from ouvido.atalho import enviar; import sys; sys.exit(0 if enviar('acordar') else 1)" ;;
  privado) exec "$PY" -c "from ouvido.atalho import enviar; import sys; sys.exit(0 if enviar('privado') else 1)" ;;
  orbe)    shift; exec "$PY" -m hud.testar_orbe "$@" ;;
  palmas)  exec "$PY" -m ouvido.testar_palmas ;;
  chegada) shift; exec "$PY" -m hud.chegada.testar "$@" ;;
  ajustes) # janela de ajustes (o ícone do Atlas no GNOME): Wayland de verdade, XWayland se não der
           export QT_QPA_PLATFORM="wayland;xcb"
           exec "$PY" -m hud.ajustes ;;
  configurar) # configurador do primeiro uso (nome, como pensar, chaves, voz)
           export QT_QPA_PLATFORM="wayland;xcb"
           exec "$PY" -m hud.configurador ;;
  gravar)  exec "$PY" -m ouvido.treino.gravar_minhas ;;
  treinar) # com calma: 2 núcleos, 5 GB, prioridade mínima, e pausa se passar de 80 °C
           TP="$HOME/.atlas/treino-palavra/.venv/bin/python"
           exec systemd-run --user --scope -q -p MemoryMax=5G -p CPUQuota=200% \
             nice -n 19 env OMP_NUM_THREADS=2 ATLAS_NUCLEOS=2 \
             "$TP" -u ouvido/treino/com_calma.py "$TP" -u ouvido/treino/treinar_ei_atlas.py ;;
  *)       exec "$PY" -m nucleo.atlas "$@" ;;     # nucleo.atlas: o processo se chama "atlas"
esac
