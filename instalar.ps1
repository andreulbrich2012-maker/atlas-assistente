# Instala o Atlas num PC com Windows 10 ou 11 (sem administrador).
# Uso (no PowerShell, dentro da pasta do Atlas):
#   powershell -ExecutionPolicy Bypass -File .\instalar.ps1
# Faz o mesmo que o instalar.sh do Linux: uv, Python 3.12 em .venv, bibliotecas, modelos do
# "Ei, Atlas", voz Piper, Three.js do orbe, Claude Code, .env vazio, ícone, notificações,
# atalho no Menu Iniciar e a tarefa "Atlas" no Agendador (liga sozinho ao entrar no Windows).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'          # o Invoke-WebRequest fica muito mais rápido

$Pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonVersao = '3.12'                              # versões novas demais quebram bibliotecas
$ThreeVersao = '0.170.0'                            # Three.js do orbe, versão fixa
$Dados = Join-Path $HOME '.atlas'
Set-Location $Pasta

function Passo($texto) { Write-Host "`n==> $texto" -ForegroundColor Yellow }
function Tem($programa) { [bool](Get-Command $programa -ErrorAction SilentlyContinue) }

# 1. uv (gerenciador de Python; ele mesmo baixa o Python 3.12)
if (-not (Tem 'uv')) {
  Passo 'Instalando o uv'
  powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 | iex'
  $env:Path = (Join-Path $HOME '.local\bin') + ';' + $env:Path
}

# 2. ffmpeg (vídeos, músicas e sons do Atlas) pelo winget, se ainda não tiver
if (-not (Tem 'ffmpeg') -and (Tem 'winget')) {
  Passo 'ffmpeg (winget)'
  winget install --id Gyan.FFmpeg -e --silent --accept-source-agreements --accept-package-agreements
}

# 3. Ambiente Python do Atlas em .venv
Passo "Ambiente Python $PythonVersao em .venv"
uv venv --python $PythonVersao --allow-existing .venv
uv pip install --python .venv -r requirements.txt -r requirements-windows.txt
uv pip install --python .venv --no-deps openwakeword
$Py = Join-Path $Pasta '.venv\Scripts\python.exe'

# 4. Modelos base do openWakeWord (melspectrogram, embedding, VAD)
Passo 'Modelos do openWakeWord'
& $Py -c "import openwakeword.utils as u; u.download_models(model_names=['hey_jarvis'])"

# 4b. Voz Piper no PC: reserva automática quando a voz da internet (Edge) falha (~80 MB)
Passo 'Voz Piper (reserva, sem internet)'
try {
  uv pip install --python .venv piper-tts
  $Voz = 'pt_BR-faber-medium'
  $Url = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium'
  New-Item -ItemType Directory -Force (Join-Path $Dados 'piper') | Out-Null
  foreach ($ext in 'onnx', 'onnx.json') {
    $alvo = Join-Path $Dados "piper\$Voz.$ext"
    if (-not (Test-Path $alvo) -or (Get-Item $alvo).Length -eq 0) {
      Invoke-WebRequest "$Url/$Voz.$ext" -OutFile "$alvo.parte"
      Move-Item -Force "$alvo.parte" $alvo
    }
  }
} catch {
  Write-Host "Não consegui baixar a Piper agora; rode o instalar.ps1 de novo depois."
}

# 5. Three.js do orbe (fica fora do Git)
Passo "Three.js $ThreeVersao para o orbe"
New-Item -ItemType Directory -Force 'hud\web\vendor' | Out-Null
Invoke-WebRequest "https://cdn.jsdelivr.net/npm/three@$ThreeVersao/build/three.module.min.js" `
  -OutFile 'hud\web\vendor\three.module.min.js'

# 6. Claude Code (Opus): só se ainda não existir e se tiver o Node
if (-not (Tem 'claude')) {
  if (Tem 'npm') {
    Passo 'Claude Code'
    npm install -g @anthropic-ai/claude-code
  } else {
    Write-Host 'Claude Code: instale o Node.js (winget install OpenJS.NodeJS.LTS) e rode de novo.'
  }
}

# 7. Pasta de dados (memória, banco, rotinas): fica fora do código
New-Item -ItemType Directory -Force (Join-Path $Dados 'memoria') | Out-Null

# 8. Chaves: o configurador do Atlas pede no primeiro uso
if (-not (Test-Path '.env')) {
  Copy-Item '.env.exemplo' '.env'
  Write-Host 'Criei o .env vazio: o configurador do Atlas pede as chaves no primeiro uso.'
}

# 9. Ícone, notificações, Menu Iniciar, tarefa "Atlas" no Agendador e backup (se tiver rclone)
Passo 'Atlas como app do Windows'
& $Py -m plataforma.windows.instalar_app

Passo 'Pronto. O Atlas já está ligado e liga sozinho ao entrar no Windows.'
Write-Host 'Tecla Home: acorda o Atlas. Win+Shift+M (ou Ctrl+Alt+M): modo privado.'
Write-Host 'Ajustes: "Atlas" no Menu Iniciar.'
