#!/usr/bin/env bash
# Instala o Atlas num Mac (macOS 13 Ventura ou mais novo, Apple Silicon ou Intel). Sem sudo.
# Uso (no Terminal, dentro da pasta do Atlas):  ./instalar_mac.sh
# Faz o mesmo que o instalar.sh do Linux: uv, Python 3.12 em .venv, bibliotecas, modelos do
# "Ei, Atlas", voz Piper, Three.js do orbe, Claude Code, .env vazio, o Atlas.app em
# ~/Applications e o agente do launchd (liga sozinho ao entrar no Mac).
set -euo pipefail

PASTA="$(cd "$(dirname "$0")" && pwd -P)"
PYTHON_VERSAO="3.12"      # versões novas demais quebram bibliotecas
THREE_VERSAO="0.170.0"    # Three.js do orbe, versão fixa

cd "$PASTA"
passo() { printf '\n\033[1;33m==> %s\033[0m\n' "$1"; }
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

# 1. Programas do Homebrew (opcional: sem ele, som/Bluetooth/ffmpeg ficam de fora)
if command -v brew >/dev/null; then
  passo "Programas do Homebrew (ffmpeg, portaudio, saídas de som, Bluetooth)"
  brew install ffmpeg portaudio switchaudio-osx blueutil || \
    echo "Algum programa do Homebrew não instalou; o Atlas liga do mesmo jeito."
else
  echo "Sem o Homebrew (https://brew.sh): o Atlas funciona, mas sem trocar a saída de som,"
  echo "sem Bluetooth e sem converter vídeos. Instale o brew e rode este passo de novo."
fi

# 2. uv (gerenciador de Python; ele mesmo baixa o Python 3.12)
if ! command -v uv >/dev/null; then
  passo "Instalando o uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

# 3. Ambiente Python do Atlas em .venv
passo "Ambiente Python $PYTHON_VERSAO em .venv"
uv venv --python "$PYTHON_VERSAO" --allow-existing .venv
uv pip install --python .venv -r requirements.txt -r requirements-mac.txt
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

# 5. Three.js do orbe (fica fora do Git)
passo "Three.js $THREE_VERSAO para o orbe"
mkdir -p hud/web/vendor
curl -fsSL "https://cdn.jsdelivr.net/npm/three@$THREE_VERSAO/build/three.module.min.js" \
  -o hud/web/vendor/three.module.min.js

# 6. Claude Code (Opus) — só se ainda não existir e se tiver o npm
if ! command -v claude >/dev/null; then
  if command -v npm >/dev/null; then
    passo "Claude Code"
    npm install -g @anthropic-ai/claude-code || echo "Não consegui instalar o Claude Code agora."
  else
    echo "Sem o Node.js: o Claude Code fica para depois (brew install node)."
  fi
fi

# 7. Pasta de dados (memória, banco, rotinas) — fica fora do código
mkdir -p "$HOME/.atlas/memoria"

# 8. Chaves
if [ ! -f .env ]; then
  cp .env.exemplo .env && chmod 600 .env
  echo "Criei o .env vazio: o configurador do Atlas pede as chaves no primeiro uso."
fi

# 9. Atlas.app em ~/Applications e o agente do launchd (liga sozinho e religa se cair)
chmod +x atlas_mac.sh
passo "Atlas.app e ligar com o Mac"
PYTHONPATH="$PASTA" .venv/bin/python -m plataforma.mac.instalar_app

passo "Pronto. O Atlas já está ligado e liga sozinho ao entrar no Mac."
cat <<'EOF'
Na primeira vez o macOS vai pedir permissões. Libere o Atlas (ou o "python") em
Ajustes do Sistema → Privacidade e Segurança:
  • Microfone ............... para ouvir o "Ei, Atlas"
  • Acessibilidade .......... para mexer nas janelas e clicar em botões
  • Monitoramento de Entrada  para as teclas do Atlas (Control+Option+A acorda)
  • Gravação de Tela ........ para ler os títulos das janelas e tirar print
O que já funciona e o que falta testar está em docs/mac.md.
EOF
