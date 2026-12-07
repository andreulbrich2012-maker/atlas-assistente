"""Camada de plataforma: tudo o que muda entre Linux, Windows (e, depois, Mac) mora aqui.

O resto do Atlas nunca chama um comando do sistema (gsettings, wpctl, systemctl,
notify-send, xdg-open, /proc...) direto: chama a interface desta pasta, que repassa para a
implementação do sistema em que está rodando.

  plataforma/<area>.py           a interface (funções com docstring, iguais nos sistemas)
  plataforma/linux/<area>.py     o código de antes, só mudado de lugar
  plataforma/windows/<area>.py   o mesmo para o Windows

Áreas: sistema (abrir, notificar, pastas, lixeira, processos, CPU/memória, rede), audio
(volume e música tocando), energia (travar, suspender, desligar), atalhos (tecla Home e o
canal local), apps (achar, abrir e fechar programas), servico (ligar com o PC), navegador
(Chrome do Atlas), sensores (vigia do PC), janelas (janelas, print, área de transferência),
tela (ler a tela pela acessibilidade), diagnostico (microfone e ilha), configuracoes (tema,
fundo, acessibilidade no formato do gsettings) e dispositivos (som, Bluetooth, impressora,
scanner).

Plugins usam atlas_sdk.sistema (MIT), que chama esta camada.

Conferência: tests/test_plataforma.py olha se as duas implementações têm todas as funções
da interface (sem importar a do outro sistema).
"""
import importlib
import sys

if sys.platform == "win32":
    SISTEMA = "windows"
elif sys.platform == "darwin":
    SISTEMA = "mac"
else:
    SISTEMA = "linux"

WINDOWS = SISTEMA == "windows"
LINUX = SISTEMA == "linux"

# o Mac usa a do Linux até ganhar a sua (a maior parte só avisa que não tem)
PASTA = "windows" if WINDOWS else "linux"


def implementacao(area: str):
    """O módulo plataforma.<sistema>.<area> deste PC."""
    return importlib.import_module(f"plataforma.{PASTA}.{area}")


if WINDOWS:
    from plataforma.windows import esconder_janelas_de_console
    esconder_janelas_de_console()
