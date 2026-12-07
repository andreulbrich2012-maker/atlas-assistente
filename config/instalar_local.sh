#!/usr/bin/env bash
# Partes do Atlas que rodam no próprio PC (sem internet depois de instaladas).
#
#   ./config/instalar_local.sh piper    voz Piper (reserva da voz): pacote piper-tts (~15 MB com
#                                       as dependências que faltarem) + a voz pt_BR-faber-medium
#                                       (~63 MB) em ~/.atlas/piper
#   ./config/instalar_local.sh ouvido   ouvido local: pacote faster-whisper (~60 MB com o
#                                       CTranslate2 e o PyAV) + o modelo "base" (~145 MB) em
#                                       ~/.atlas/whisper
#
# Roda com nice (PC fraco pode travar ou reiniciar sob carga) e uma coisa de cada vez.
set -euo pipefail
PASTA="$(cd "$(dirname "$0")/.." && pwd)"
DADOS="$HOME/.atlas"
VOZ="pt_BR-faber-medium"
URL="https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium"
cd "$PASTA"

case "${1:-}" in
  piper)
    nice -n 19 uv pip install --python .venv piper-tts
    mkdir -p "$DADOS/piper"
    for ext in onnx onnx.json; do
      if [ ! -s "$DADOS/piper/$VOZ.$ext" ]; then
        curl -fL --retry 3 -o "$DADOS/piper/$VOZ.$ext.parte" "$URL/$VOZ.$ext"
        mv "$DADOS/piper/$VOZ.$ext.parte" "$DADOS/piper/$VOZ.$ext"
      fi
    done
    echo "Piper pronta: o Atlas fala por ela se a voz da internet falhar."
    ;;
  ouvido)
    nice -n 19 uv pip install --python .venv faster-whisper
    mkdir -p "$DADOS/whisper"
    nice -n 19 .venv/bin/python -c "
from faster_whisper.utils import download_model
download_model('base', cache_dir='$DADOS/whisper')"
    echo "Ouvido local pronto: escolha \"No seu PC\" nos Ajustes do Atlas."
    ;;
  *)
    echo "Uso: $0 piper | ouvido" >&2
    exit 2
    ;;
esac
