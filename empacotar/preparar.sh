#!/usr/bin/env bash
# Prepara o Atlas na pasta da pessoa, sem sudo (os programas do sistema vêm pelo .deb).
# Uso: preparar.sh <pasta do app>
set -euo pipefail
APP="$1"
cd "$APP"
export PATH="$HOME/.local/bin:$PATH"
passo() { echo "==> $1"; }

passo "Baixando o gerenciador de Python (uv)"
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

passo "Criando o ambiente Python do Atlas"
nice -n 10 uv venv --python 3.12 --allow-existing .venv

passo "Baixando as bibliotecas do Atlas (a parte mais demorada)"
nice -n 10 uv pip install --python .venv -r requirements.txt
nice -n 10 uv pip install --python .venv --no-deps openwakeword

passo "Baixando os modelos de voz"
.venv/bin/python - <<'PY'
import openwakeword.utils as u
u.download_models(model_names=["hey_jarvis"])
PY

passo "Criando a pasta dos seus dados"
mkdir -p "$HOME/.atlas/memoria"
if [ ! -f .env ]; then
  cp .env.exemplo .env
  chmod 600 .env
fi

passo "Colocando o Atlas no menu e para ligar com o PC"
./config/aplicar_app.sh --sem-ligar
./config/instalar_extensao.sh || true
# o ícone sempre passa pelo iniciador do pacote (assim uma versão nova do .deb se atualiza)
D="$HOME/.local/share/applications/com.atlas.Atlas.desktop"
[ -f "$D" ] && sed -i 's#^Exec=.*#Exec=atlas-assistente#' "$D"

passo "Pronto"
