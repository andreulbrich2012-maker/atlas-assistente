#!/usr/bin/env bash
# Instala o Atlas num PC novo (Ubuntu).
# Uso:  git clone https://github.com/andreulbrich2012-maker/atlas-assistente ~/Atlas && cd ~/Atlas && ./instalar.sh
# Depois: no primeiro uso o configurador ("Vamos começar") pede nome, idade, cidade, chaves e plugins.
set -euo pipefail


PASTA="$(cd "$(dirname "$0")" && pwd)"
PYTHON_VERSAO="3.12"      # o Python do sistema é novo demais para várias bibliotecas
THREE_VERSAO="0.170.0"    # Three.js do orbe, versão fixa

cd "$PASTA"
passo() { printf '\n\033[1;33m==> %s\033[0m\n' "$1"; }

# 1. Programas do sistema (precisa de sudo)
passo "Programas do sistema (apt) — vai pedir a sua senha do sudo"
sudo apt-get update
sudo apt-get install -y \
  python3-pyatspi xdotool wmctrl brightnessctl playerctl mpv \
  libnotify-bin portaudio19-dev libportaudio2 ffmpeg git curl
# python3-pyatspi, xdotool, wmctrl, brightnessctl e playerctl só são usados da fase 2 em diante

# 2. uv (gerenciador de Python, sem sudo)
if ! command -v uv >/dev/null; then
  passo "Instalando o uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

# 3. Ambiente Python do Atlas em .venv
passo "Ambiente Python $PYTHON_VERSAO em .venv"
uv venv --python "$PYTHON_VERSAO" --allow-existing .venv
uv pip install --python .venv -r requirements.txt
uv pip install --python .venv --no-deps openwakeword

# 4. Modelos base do openWakeWord (melspectrogram, embedding, VAD)
passo "Modelos do openWakeWord"
.venv/bin/python - <<'EOF'
import openwakeword.utils as u
u.download_models(model_names=["hey_jarvis"])   # baixa os modelos base + um exemplo para testes
EOF

# 4b. Voz Piper no PC: reserva automática quando a voz da internet (Edge) falha (~80 MB)
passo "Voz Piper (reserva, sem internet)"
./config/instalar_local.sh piper || echo "Não consegui baixar a Piper agora; rode depois: ./config/instalar_local.sh piper"
# O ouvido local (faster-whisper, ~200 MB) é opcional: ./config/instalar_local.sh ouvido

# 5. Three.js do orbe (fica fora do Git)
passo "Three.js $THREE_VERSAO para o orbe"
mkdir -p hud/web/vendor
curl -fsSL "https://cdn.jsdelivr.net/npm/three@$THREE_VERSAO/build/three.module.min.js" \
  -o hud/web/vendor/three.module.min.js

# 6. Claude Code (Opus) — só se ainda não existir
if ! command -v claude >/dev/null; then
  passo "Claude Code"
  npm install -g @anthropic-ai/claude-code
fi

# 7. Pasta de dados (memória, banco, rotinas) — fica fora do código
mkdir -p "$HOME/.atlas/memoria"

# 8. Chaves
if [ ! -f .env ]; then
  cp .env.exemplo .env && chmod 600 .env
  echo "Criei o .env vazio: o configurador do Atlas pede as chaves no primeiro uso."
fi

# 9. Ligar o Atlas sozinho ao entrar no Ubuntu (e religar se ele cair), como o app
#    com.atlas.Atlas: ícone, "Atlas" na pesquisa do GNOME (abre os ajustes) e um app só no
#    Recursos. O serviço é app-com.atlas.Atlas.service, com o apelido atlas.service.
mkdir -p "$HOME/.config/systemd/user"
./config/aplicar_app.sh --sem-ligar

# 10. (opcional) ambiente de treino do "Ei, Atlas" — só para treinar de novo o modelo
if [ "${TREINO:-0}" = "1" ]; then
  passo "Ambiente de treino do Ei, Atlas (PyTorch para CPU)"
  T="$HOME/.atlas/treino-palavra"
  mkdir -p "$T/dados"
  uv venv --python "$PYTHON_VERSAO" --allow-existing "$T/.venv"
  uv pip install --python "$T/.venv" torch --index-url https://download.pytorch.org/whl/cpu
  uv pip install --python "$T/.venv" onnxruntime numpy scipy edge-tts tqdm requests onnx scikit-learn
  uv pip install --python "$T/.venv" --no-deps openwakeword
  cp .venv/lib/python3.12/site-packages/openwakeword/resources/models/*.onnx \
     "$T/.venv/lib/python3.12/site-packages/openwakeword/resources/models/"
  U=https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main
  curl -L -o "$T/dados/validacao.npy" "$U/validation_set_features.npy"
  curl -L -r 0-3999999999 -o "$T/dados/acav_parcial.npy" "$U/openwakeword_features_ACAV100M_2000_hrs_16bit.npy"
fi

systemctl --user restart app-com.atlas.Atlas.service
passo "Pronto. O Atlas já está ligado e liga sozinho ao entrar no Ubuntu."
