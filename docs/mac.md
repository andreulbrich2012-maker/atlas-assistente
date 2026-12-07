# Atlas no Mac (beta testing)

O que muda entre os sistemas fica em `plataforma/` (ver `plataforma/__init__.py`). O Mac tem
a sua pasta, `plataforma/mac/`, com as mesmas 15 áreas do Linux e do Windows. O
`tests/test_plataforma.py` confere que as três implementações têm tudo o que a interface usa.

Bibliotecas só do Mac: `requirements-mac.txt` (PyObjC, pynput, setproctitle).
Programas do Homebrew (opcionais): `ffmpeg`, `portaudio`, `switchaudio-osx`, `blueutil`.

## Instalar

No Terminal, dentro da pasta do Atlas:

```bash
./instalar_mac.sh
```

Não pede senha. Cria o `.venv`, baixa os modelos e a voz, põe o **Atlas.app** em
`~/Applications` (abre os Ajustes) e o agente do launchd `com.atlas.Atlas` (liga sozinho ao
entrar no Mac e religa se cair). Os comandos do `atlas.sh` ficam no `./atlas_mac.sh`.

### Permissões (Ajustes do Sistema → Privacidade e Segurança)

O macOS pergunta na primeira vez. Sem elas o Atlas liga, mas a parte correspondente fica muda:

| Permissão | Para quê |
|---|---|
| Microfone | ouvir o "Ei, Atlas" (sem ela o macOS manda silêncio e o autodiagnóstico avisa) |
| Acessibilidade | mexer nas janelas, ler a tela, clicar em botões, travar a tela |
| Monitoramento de Entrada | as teclas do Atlas |
| Gravação de Tela | ler o título das janelas e tirar print |
| Automação (Finder, System Events, Spotify, Música) | Lixeira, tema, papel de parede, música |

## O que cada parte usa no Mac

| O quê | Linux | Mac |
|---|---|---|
| Tecla para acordar e modo privado | atalho do GNOME | pynput: **Control+Option+A** acorda, **Control+Option+M** modo privado (troca nos Ajustes) |
| `atlas acordar` / "já está ligado" | soquete AF_UNIX | o mesmo soquete AF_UNIX |
| Notificação | notify-send | `display notification` (AppleScript) |
| Abrir site, arquivo, pasta | xdg-open | `open` |
| Pastas (Documentos, Imagens...) | xdg-user-dir | `~/Documents`, `~/Pictures`, `~/Movies`... |
| Lixeira (mandar e tirar) | gio trash | Finder (com "Pôr de Volta"); o Atlas anota de onde veio para desfazer |
| Volume e mudo | wpctl | `set volume` (AppleScript) |
| Música tocando, pausar, próxima | playerctl (qualquer player) | Spotify e o app Música (AppleScript); vídeo no navegador fica de fora |
| Travar a tela | loginctl | Control+Command+Q pelo System Events |
| Suspender, reiniciar, desligar | systemctl | System Events (`sleep`, `restart`, `shut down`) |
| Apagar os monitores | Mutter | `pmset displaysleepnow` |
| Tempo sem mexer no mouse | Mutter | `ioreg` (HIDIdleTime) |
| CPU, memória, processos | /proc | psutil |
| Temperatura | /sys | não tem (o macOS só mostra com sudo) |
| Abrir e fechar programas | .desktop, SIGTERM | os `.app` de /Applications, `open -a`, SIGTERM |
| Ligar com o PC | systemd do usuário | launchd (`~/Library/LaunchAgents/com.atlas.Atlas.plist`) |
| Fila das coisas pesadas | flock + nice | `plataforma/mac/fila.py` + nice |
| Janelas (ver, focar, minimizar, tela cheia, mover, fechar) | extensão do GNOME | Quartz para ver, System Events para mexer |
| A ilha foge da tela cheia | sinal da extensão | a ilha olha a cada 1,5 s |
| Print | extensão | `screencapture` |
| Área de transferência | extensão | `pbpaste` / `pbcopy` |
| Ler a tela e clicar | AT-SPI | AXUIElement (`plataforma/mac/ax_ajudante.py`), mesmo protocolo |
| Tema claro/escuro | gsettings | modo escuro do macOS |
| Papel de parede | gsettings | System Events (todas as telas) |
| Leitor de tela | Orca | VoiceOver |
| Contraste, cursor, lupa, tamanho do texto | gsettings | só nos Ajustes do Sistema: o Atlas avisa |
| Saída de som | wpctl | `SwitchAudioSource` (Homebrew) |
| Bluetooth | bluetoothctl | `blueutil` (Homebrew) |
| Impressora | CUPS | CUPS (o Mac também usa): os mesmos `lp` e `lpstat` |
| Scanner | SANE | SANE se instalado (`brew install sane-backends`); senão o app Captura de Imagem |
| Manutenção do PC | apt, flatpak, snap, rsync | softwareupdate, brew, rsync |

## Ainda diferente do Linux

- Sem o cursor do Atlas voando até o botão (o clique acontece igual).
- Treinar o "Ei, Atlas" de novo (`treinar`) só no Linux.
- A ilha não sabe quem está usando o microfone (o macOS não conta para outro programa).
- Atualização automática: só no Linux (.deb). No Mac, baixe o zip novo do site.

## Testado num Mac de verdade?

Ainda não. O CI (`.github/workflows/mac.yml`, runner macOS do GitHub) roda o
`test_plataforma.py` e importa todas as partes do `plataforma/mac` num Mac, mas não tem tela,
microfone nem as permissões. Ordem para o primeiro teste num Mac:

1. `./instalar_mac.sh` termina sem erro e o Atlas.app aparece em `~/Applications`.
2. O Atlas liga sozinho (`launchctl print gui/$(id -u)/com.atlas.Atlas` mostra `state = running`).
3. "Ei, Atlas" responde (permissão de Microfone).
4. Control+Option+A acorda (Monitoramento de Entrada).
5. "Abre a calculadora", "fecha a calculadora", "aumenta o volume", "pausa a música".
6. "Minimiza tudo", "põe o Safari em tela cheia" (Acessibilidade).
7. "O que está escrito na tela?" e "clica em OK" (Acessibilidade).
8. Ajustes → desligar e ligar o Atlas; reiniciar o Mac e ver se ele volta sozinho.
