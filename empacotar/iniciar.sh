#!/usr/bin/env bash
# Atlas: o que o ícone do menu chama (/usr/bin/atlas-assistente).
# Na primeira vez (ou depois de atualizar o pacote) prepara o Atlas na pasta da pessoa
# (~/.local/share/atlas-assistente), sem senha, com uma barrinha de progresso. Depois abre os
# Ajustes; no primeiro uso eles começam pelo configurador ("Vamos começar").
# Com --atualizar (chamado pelo próprio Atlas depois de instalar a versão nova): prepara a
# versão nova e reinicia o serviço, sem abrir os Ajustes.
set -uo pipefail
MODO="${1:-}"
ORIGEM=/usr/share/atlas-assistente
APP="$HOME/.local/share/atlas-assistente"
LOG="$HOME/.local/share/atlas-assistente-instalacao.log"

precisa_preparar() {
  [ ! -x "$APP/.venv/bin/python" ] || [ ! -f "$APP/VERSAO" ] || ! cmp -s "$APP/VERSAO" "$ORIGEM/VERSAO"
}

if precisa_preparar; then
  mkdir -p "$APP"
  : > "$LOG"
  (
    echo "5"; echo "# Copiando o Atlas..."
    tar -xzf "$ORIGEM/atlas.tar.gz" -C "$APP" >>"$LOG" 2>&1 || exit 1
    bash "$ORIGEM/preparar.sh" "$APP" >>"$LOG" 2>&1 &
    pid=$!
    p=10
    while kill -0 "$pid" 2>/dev/null; do
      etapa=$(grep -o '^==> .*' "$LOG" | tail -1 | cut -c5-)
      echo "$p"; echo "# ${etapa:-Preparando...}  (só na primeira vez, alguns minutos)"
      [ "$p" -lt 95 ] && p=$((p + 1))
      sleep 4
    done
    wait "$pid" || exit 1
    cp "$ORIGEM/VERSAO" "$APP/VERSAO"
    echo "100"
  ) | zenity --progress --title="Atlas" --text="Preparando o Atlas..." --percentage=0 \
        --auto-close --no-cancel --width=460 2>/dev/null
  if precisa_preparar; then
    zenity --error --title="Atlas" --width=420 \
      --text="Não deu para preparar o Atlas. Confira a internet e abra de novo.\n\nDetalhes em:\n$LOG" 2>/dev/null
    exit 1
  fi
fi

if [ "$MODO" = "--atualizar" ]; then
  systemctl --user restart app-com.atlas.Atlas.service 2>/dev/null \
    || systemctl --user restart atlas.service 2>/dev/null || true
  notify-send -i com.atlas.Atlas "Atlas" "Atualizado para a versão $(cat "$APP/VERSAO")." 2>/dev/null || true
  exit 0
fi

exec "$APP/atlas.sh" ajustes
