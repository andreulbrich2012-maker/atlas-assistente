# Liga o Atlas no Windows (o mesmo que o atlas.sh do Linux).
#   .\atlas.ps1             liga o Atlas
#   .\atlas.ps1 acordar     acorda o Atlas (a tecla Home já faz isso sozinha)
#   .\atlas.ps1 privado     liga/desliga o modo privado, microfone mudo
#   .\atlas.ps1 orbe        mostra o orbe passando pelos estados
#   .\atlas.ps1 palmas      teste das palmas (mostra cada palma reconhecida)
#   .\atlas.ps1 chegada     roda só a animação da chegada (--help mostra as opções)
#   .\atlas.ps1 ajustes     janela de ajustes (ligar/desligar/reiniciar, "Ei, Atlas", ilha)
#   .\atlas.ps1 configurar  configurador do primeiro uso
#   .\atlas.ps1 gravar      grava exemplos da sua voz para o "Ei, Atlas"
param([string]$Comando = '', [Parameter(ValueFromRemainingArguments = $true)][string[]]$Resto)
$Pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Pasta
$Py = Join-Path $Pasta '.venv\Scripts\python.exe'
$PyW = Join-Path $Pasta '.venv\Scripts\pythonw.exe'
$env:QTWEBENGINE_CHROMIUM_FLAGS = "--ignore-gpu-blocklist $env:QTWEBENGINE_CHROMIUM_FLAGS"

switch ($Comando) {
  'acordar'    { & $Py -c "from ouvido.atalho import enviar; import sys; sys.exit(0 if enviar('acordar') else 1)"; exit $LASTEXITCODE }
  'privado'    { & $Py -c "from ouvido.atalho import enviar; import sys; sys.exit(0 if enviar('privado') else 1)"; exit $LASTEXITCODE }
  'orbe'       { & $Py -m hud.testar_orbe @Resto }
  'palmas'     { & $Py -m ouvido.testar_palmas }
  'chegada'    { & $Py -m hud.chegada.testar @Resto }
  'ajustes'    { Start-Process -FilePath $PyW -ArgumentList '-m', 'hud.ajustes' -WorkingDirectory $Pasta }
  'configurar' { Start-Process -FilePath $PyW -ArgumentList '-m', 'hud.configurador' -WorkingDirectory $Pasta }
  'gravar'     { & $Py -m ouvido.treino.gravar_minhas }
  'treinar'    { Write-Host 'O treino do "Ei, Atlas" roda só no Linux (no PC de quem desenvolve).'; exit 1 }
  default      { & $PyW -m plataforma.windows.servico ligar }   # liga em segundo plano, sem janela
}
