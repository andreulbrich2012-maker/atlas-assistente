# Backup do Atlas no Google Drive (pasta "Atlas-backup") no Windows, pelo rclone já configurado
# (remote gdrive:). O mesmo que o config/backup.sh do Linux:
#   codigo/  = a pasta do Atlas      dados/ = ~/.atlas
# Versões antigas ficam em _antigos/<data>. As chaves (.env, ApiKeys.txt) NÃO vão para o Drive.
# Roda sozinho de hora em hora pela tarefa "Atlas backup"; à mão:  .\config\backup.ps1
$ErrorActionPreference = 'Stop'
$Raiz = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Dados = Join-Path $HOME '.atlas'
$Destino = 'gdrive:Atlas-backup'
$Data = Get-Date -Format 'yyyy-MM-dd_HHmm'
$Opcoes = @('--fast-list', '--transfers', '2', '--checkers', '4', '--bwlimit', '2M', '--log-level', 'NOTICE')
[System.Diagnostics.Process]::GetCurrentProcess().PriorityClass = 'Idle'   # leve, como o nice -n 19

rclone sync $Raiz "$Destino/codigo" @Opcoes --backup-dir "$Destino/_antigos/$Data/codigo" `
  --exclude '.venv/**' --exclude '.claude/**' --exclude '__pycache__/**' `
  --exclude 'hud/web/vendor/**' --exclude '.env' --exclude '.env.*' --exclude 'ApiKeys.txt' `
  --exclude 'tests/saida/**'

# cópia segura do banco (o Atlas pode estar escrevendo nele agora)
$Py = Join-Path $Raiz '.venv\Scripts\python.exe'
try {
  & $Py -c "import sqlite3,sys; a=sqlite3.connect(sys.argv[1]); b=sqlite3.connect(sys.argv[2]); a.backup(b); b.close()" `
    (Join-Path $Dados 'atlas.db') (Join-Path $Dados 'atlas-copia.db')
} catch { }

rclone sync $Dados "$Destino/dados" @Opcoes --backup-dir "$Destino/_antigos/$Data/dados" `
  --exclude 'treino-palavra/.venv/**' --exclude 'treino-palavra/dados/**' `
  --exclude 'treino-palavra/cache/**' --exclude 'atlas.porta' --exclude 'logs/**' `
  --exclude 'atlas.db' --exclude 'atlas.db-*' --exclude 'navegador/openclaw/browser/**'

Write-Host "Backup no Drive feito: $Data"
