# Atlas no Windows

O que muda entre os sistemas fica em `plataforma/` (ver `plataforma/__init__.py`):

- `plataforma/<area>.py`: a interface (igual em todo sistema);
- `plataforma/linux/<area>.py`: o código de antes, só mudado de lugar;
- `plataforma/windows/<area>.py`: o mesmo para o Windows 10/11.

O `tests/test_plataforma.py` confere que as duas implementações têm tudo o que a interface
usa, e que fora de `plataforma/` nenhum arquivo chama comando do Linux (a lista
`PENDENTES` diz o que ainda falta passar pela camada).

Bibliotecas só do Windows: `requirements-windows.txt`.

## Fase 1: núcleo (feita)

| O quê | Linux | Windows | Testado no Windows? |
|---|---|---|---|
| Tecla Home e modo privado | atalho do GNOME (gsettings) + `atlas.sh` | RegisterHotKey: Home; Win+Shift+M ou, se o Windows não deixar, Ctrl+Alt+M | falta |
| `atlas acordar` / "já está ligado" | soquete AF_UNIX `~/.atlas/atlas.sock` | UDP em 127.0.0.1, porta em `~/.atlas/atlas.porta` | falta |
| Notificação | notify-send | notificação do Windows (toast pelo PowerShell) | falta |
| Abrir site, arquivo, pasta, `claude://` | xdg-open / gio open | `os.startfile` | falta |
| Pastas (Documentos, Imagens...) | xdg-user-dir | pastas conhecidas do Windows | falta |
| Lixeira (mandar e tirar) | gio trash | send2trash / Shell.Application (undelete) | falta |
| Volume e mudo | wpctl | pycaw | falta |
| Música tocando, pausar, próxima | playerctl | controle de mídia do Windows (WinRT); sem ele, teclas de mídia | falta |
| Música na ilha | `playerctl --follow` | `plataforma.windows.midia_seguir` (olha a cada 1,5 s) | falta |
| Travar a tela | loginctl / GNOME ScreenSaver | LockWorkStation | falta |
| Suspender, reiniciar, desligar | systemctl | SetSuspendState / shutdown.exe | falta |
| Apagar os monitores (tela da noite) | Mutter (gdbus) | SC_MONITORPOWER | falta |
| CPU, memória, ligado há | /proc | psutil | falta |
| Temperatura | /sys/class/thermal e hwmon | WMI (muitos PCs só para administrador: aí "não consegui ler") | falta |
| Vigia do PC (quem está pesando) | /proc | psutil | falta |
| Abrir e fechar programas | .desktop + gtk-launch, SIGTERM | Menu Iniciar (Get-StartApps) + shell:AppsFolder, WM_CLOSE | falta |
| Ligar/desligar/reiniciar o Atlas, ligar com o PC | systemd do usuário | tarefa "Atlas" no Agendador + `plataforma.windows.servico` | falta |
| Microfone ocupado por outro programa | pw-dump | registro de privacidade do microfone | falta |
| IPs para o celular | `ip -j addr` | psutil | falta |
| Chrome do Atlas e gateway do OpenClaw | /usr/bin/google-chrome, nice, vigia em sh | Chrome em Arquivos de Programas, prioridade baixa, vigia em Python | falta |
| Trava do contador de gastos | fcntl | msvcrt | falta |
| Tarefas do Claude (CLI) | `~/.local/bin/claude`, nice | `~/.local/bin/claude.exe` | falta |
| Janelas pretas de console | — | o Atlas roda no pythonw e esconde o console de todo programa que chama | falta |

## Fase 2: o que era da extensão do GNOME (feita)

| O quê | Linux | Windows | Testado no Windows? |
|---|---|---|---|
| Ver, focar, minimizar, maximizar, mover de monitor e fechar janelas | extensão do GNOME (D-Bus `com.atlas.Ilha`) | user32 (`plataforma/windows/janelas.py`), mesmos métodos e respostas | falta |
| Minimizar tudo ("vou sair") e trazer de volta | extensão | user32 | falta |
| Pôr janela em tela cheia | extensão | F11 nos navegadores e players; nos outros, a janela perde a borda e cobre o monitor | falta |
| A ilha foge da tela cheia | sinal `Mudou` da extensão | a ilha olha a cada 1,5 s se a janela da frente cobre o monitor | falta |
| Print da tela | extensão (Shell.Screenshot) | `mss` | falta |
| Ler e copiar a área de transferência | extensão | user32 (CF_UNICODETEXT) | falta |
| Ler a tela, clicar em botões, digitar em campos | AT-SPI (`_atspi_ajudante.py`) | UI Automation (`plataforma/windows/uia_ajudante.py`, pacote `uiautomation`), mesmo protocolo | falta |
| Cursor do Atlas voando até o botão | desenho da extensão | ainda sem o desenho: o clique acontece igual, sem a animação | falta |
| Autodiagnóstico | cadeia do PipeWire + extensão | só o nível do microfone; a ilha não precisa de extensão | falta |

## Fase 3: plugins (feita)

Plugins usam `atlas_sdk.sistema` (MIT): `abrir`, `pasta`, `lixeira`, `fila_pesada`,
`prioridade_baixa`, `destacado`, `gsettings`, `travar_tela`, `tela_travada`, `segundos_parado`.
O que só existe num sistema fica em `plugins/exemplos/<plugin>/linux.py` e `windows.py` (o
teste confere que os dois têm as mesmas funções). Aparelhos (som, Bluetooth, impressora,
scanner) estão em `plataforma/dispositivos.py`.

| Plugin | Linux | Windows | Testado no Windows? |
|---|---|---|---|
| Tema do PC | gsettings | modo claro/escuro no registro (sem cor de destaque) | falta |
| Papel de parede vivo | gsettings | SystemParametersInfo (PNG, "preencher") | falta |
| Acessibilidade | gsettings | tamanho do texto, cursor, alto contraste, Lupa, Narrador, teclas de aderência | falta |
| Foco (não perturbe) | gsettings | notificações do Windows desligadas no registro | falta |
| Controle dos pais | gdbus/loginctl | LockWorkStation e GetLastInputInfo | falta |
| Som e Bluetooth | wpctl, bluetoothctl | Core Audio (IPolicyConfig) e a API de Bluetooth (liga/desliga o serviço de áudio) | falta |
| Impressora e scanner | CUPS, SANE | spooler pelo PowerShell ("Imprimir em") e WIA | falta |
| Manutenção do PC | gio, apt/flatpak/snap, du, rsync | lixeira do Windows, winget, robocopy | falta |
| Mensagens | Flatpak, wl-copy | Menu Iniciar e a área de transferência do user32 | falta |
| Imagens, vídeos, músicas, sites, apresentações, fotos, mapas, compras, filmes | xdg-open, xdg-user-dir, gio, nice | os.startfile, pastas conhecidas, send2trash | falta |

Ainda só no Linux: `ouvido/treino/com_calma.py` (o treino do "Ei, Atlas", só no PC de quem
desenvolve).

## Fase 4: instalador (feita)

| O quê | Arquivo | Testado no Windows? |
|---|---|---|
| Instalar (uv, Python 3.12, bibliotecas, modelos do "Ei, Atlas", Piper, Three.js, Claude Code, .env) | `instalar.ps1` | falta |
| Ícone, nome nas notificações (AppUserModelId `com.atlas.Atlas`), atalho "Atlas" no Menu Iniciar | `plataforma/windows/instalar_app.py` | falta |
| Ligar ao entrar no Windows e religar se cair | tarefa "Atlas" no Agendador (pythonw -m nucleo.atlas) | falta |
| Comandos (acordar, privado, orbe, palmas, chegada, ajustes, configurar, gravar) | `atlas.ps1` | falta |
| Backup de hora em hora no Drive (rclone) | `config/backup.ps1` + tarefa "Atlas backup" | falta |
| Pergunta "Funciona no Windows ou no Mac?" e janela de baixar | `site/index.html` | — |

Como instalar no Windows: baixar o código, abrir a pasta no PowerShell e rodar
`powershell -ExecutionPolicy Bypass -File .\instalar.ps1`. Não pede administrador.

## O que já funciona e o que falta testar

**Funciona e foi testado (no Linux):** tudo continua igual. Os testes ligados a cada parte
passaram, e `tests/test_plataforma.py` confere três coisas: as duas implementações têm todas
as funções, o Windows faz todos os métodos da extensão do GNOME e nenhum arquivo fora da
camada (nem plugin, fora o `linux.py` dele) chama comando do Linux.

**Feito para o Windows, falta testar num PC com Windows de verdade:** todas as linhas
marcadas "falta" nas tabelas acima. O código do Windows compila e é conferido pelos testes,
mas não roda no Linux. O primeiro teste deve seguir esta ordem: `instalar.ps1` → o Atlas liga
sozinho → tecla Home → "Ei, Atlas" → volume e música → notificação → ilha e tela cheia →
abrir e fechar programas → ler a tela → os plugins.

**Diferenças que ficaram:**
- O cursor do Atlas voando até o botão é um desenho da extensão do GNOME. No Windows o clique
  acontece igual, sem a animação.
- Tema do PC: no Windows só muda claro/escuro (a cor de destaque não muda).
- Bluetooth no Windows: "conectar" religa o serviço de áudio do aparelho pareado, porque o
  Windows não tem um "conectar" para fone.
- O autodiagnóstico do Windows só confere o nível do microfone (a cadeia de filtros é do
  PipeWire opcional).
- O treino do "Ei, Atlas" (`ouvido/treino/com_calma.py`) é só do Linux, no PC de quem
  desenvolve.
