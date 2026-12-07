"""Windows: o Atlas como "app" do usuário (o que no Linux é plataforma/linux/instalar_app.py).

- Ícone: a gotinha (hud/ajustes/icone.py) em ~/.atlas/app/atlas.ico e atlas.png.
- Notificação com nome e ícone: AppUserModelId com.atlas.Atlas no registro (HKCU).
- Menu Iniciar: atalho "Atlas" que abre os Ajustes (como o ícone do GNOME).
- Ligar com o PC: tarefa "Atlas" no Agendador, ao entrar no Windows, religando se cair.
- Backup no Drive (se o rclone tiver o remote "gdrive:"): tarefa "Atlas backup" de hora em hora.

Tudo no usuário, sem administrador. Rodado pelo instalar.ps1:
    .venv\\Scripts\\python.exe -m plataforma.windows.instalar_app [--sem-ligar]
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from plataforma.windows.servico import MARCA, UNIDADE
from plataforma.windows.sistema import AUMID_ATLAS, powershell

RAIZ = Path(__file__).resolve().parents[2]
DADOS = Path.home() / ".atlas"
PASTA_APP = DADOS / "app"
TAREFA_BACKUP = "Atlas backup"


def _pythonw() -> Path:
    return RAIZ / ".venv" / "Scripts" / "pythonw.exe"


def gerar_icone() -> Path:
    """atlas.png (256) e atlas.ico com a gotinha; devolve o .ico."""
    from PySide6.QtGui import QGuiApplication, QImage, QPainter, Qt
    from hud.ajustes import icone
    global _APP                                  # o app Qt precisa ficar vivo até o fim
    _APP = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    PASTA_APP.mkdir(parents=True, exist_ok=True)
    img = QImage(256, 256, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    icone.pintar(p, 256)
    p.end()
    png, ico = PASTA_APP / "atlas.png", PASTA_APP / "atlas.ico"
    img.save(str(png), "PNG")
    if not img.save(str(ico), "ICO"):          # sem o plugin de ICO do Qt: usa o PNG
        shutil.copyfile(png, ico)
    return ico


def registrar_aumid(icone_png: Path):
    """Nome e ícone das notificações do Atlas (plataforma/windows/sistema.py usa este id)."""
    import winreg
    chave = rf"Software\Classes\AppUserModelId\{AUMID_ATLAS}"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, chave, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Atlas")
        winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, str(icone_png))


_ATALHO = r"""
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:ATLAS_LNK)
$s.TargetPath = $env:ATLAS_ALVO
$s.Arguments = '-m hud.ajustes'
$s.WorkingDirectory = $env:ATLAS_RAIZ
$s.IconLocation = $env:ATLAS_ICONE
$s.Description = 'Atlas: ajustes, ligar e desligar'
$s.Save()
"""


def criar_atalho(ico: Path) -> Path:
    menu = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs"
    menu.mkdir(parents=True, exist_ok=True)
    lnk = menu / "Atlas.lnk"
    powershell(_ATALHO, 20, {"ATLAS_LNK": str(lnk), "ATLAS_ALVO": str(_pythonw()),
                             "ATLAS_RAIZ": str(RAIZ), "ATLAS_ICONE": str(ico)})
    return lnk


_TAREFA = r"""
$ErrorActionPreference = 'Stop'
$acao = New-ScheduledTaskAction -Execute $env:ATLAS_ALVO -Argument $env:ATLAS_ARGS -WorkingDirectory $env:ATLAS_RAIZ
$gatilho = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$ajustes = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) `
  -MultipleInstances IgnoreNew
$quem = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $env:ATLAS_TAREFA -Action $acao -Trigger $gatilho -Settings $ajustes `
  -Principal $quem -Description 'Liga o Atlas ao entrar no Windows' -Force | Out-Null
"""

_TAREFA_BACKUP = r"""
$ErrorActionPreference = 'Stop'
$acao = New-ScheduledTaskAction -Execute 'powershell.exe' `
  -Argument ('-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $env:ATLAS_SCRIPT + '"') `
  -WorkingDirectory $env:ATLAS_RAIZ
$gatilho = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) `
  -RepetitionInterval (New-TimeSpan -Hours 1)
$ajustes = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
$quem = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $env:ATLAS_TAREFA -Action $acao -Trigger $gatilho -Settings $ajustes `
  -Principal $quem -Description 'Backup do Atlas no Google Drive' -Force | Out-Null
"""


def registrar_tarefa() -> bool:
    r = powershell(_TAREFA, 30, {"ATLAS_ALVO": str(_pythonw()), "ATLAS_ARGS": f"-m {MARCA}",
                                 "ATLAS_RAIZ": str(RAIZ), "ATLAS_TAREFA": UNIDADE})
    if r.returncode != 0:
        print("Não consegui criar a tarefa do Agendador:", (r.stderr or "").strip()[-400:])
    return r.returncode == 0


def tem_drive() -> bool:
    if not shutil.which("rclone"):
        return False
    try:
        r = subprocess.run(["rclone", "listremotes"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return "gdrive:" in r.stdout.split()


def registrar_backup() -> bool:
    r = powershell(_TAREFA_BACKUP, 30, {"ATLAS_SCRIPT": str(RAIZ / "config" / "backup.ps1"),
                                        "ATLAS_RAIZ": str(RAIZ), "ATLAS_TAREFA": TAREFA_BACKUP})
    return r.returncode == 0


def main(argv: list) -> int:
    ico = gerar_icone()
    registrar_aumid(PASTA_APP / "atlas.png")
    print("Atalho no Menu Iniciar:", criar_atalho(ico))
    if registrar_tarefa():
        print('Tarefa "Atlas" no Agendador: liga sozinho ao entrar no Windows.')
    if tem_drive():
        if registrar_backup():
            print('Backup no Drive: tarefa "Atlas backup" de hora em hora.')
    else:
        print("Backup no Drive: instale o rclone, rode 'rclone config' (remote gdrive) e rode "
              "este passo de novo.")
    if "--sem-ligar" not in argv:
        powershell("Start-ScheduledTask -TaskName $env:ATLAS_TAREFA", 15, {"ATLAS_TAREFA": UNIDADE})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
