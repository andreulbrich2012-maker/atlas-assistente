"""Windows: os.startfile, notificação do Windows (toast pelo PowerShell), pastas conhecidas,
Lixeira (send2trash e Shell.Application), psutil no lugar do /proc, microfone pelo registro."""
import ctypes
import os
import subprocess
import time
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

import psutil

SEM_JANELA = 0x08000000                 # CREATE_NO_WINDOW
DESTACADO = 0x00000008 | 0x00000200     # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def opcoes_destacado() -> dict:
    return {"creationflags": DESTACADO | SEM_JANELA, "close_fds": True}


def prioridade_baixa(cmd: list, nivel: int = 10) -> list:
    return cmd


def fila_pesada(cmd: list) -> list:
    """Sem flock no Windows: a fila fica por conta de quem chama (um pesado por vez)."""
    return cmd


def opcoes_prioridade_baixa() -> dict:
    return {"creationflags": 0x00004000 | SEM_JANELA}      # BELOW_NORMAL_PRIORITY_CLASS


def powershell(script: str, tempo: float = 10.0, env: dict | None = None) -> subprocess.CompletedProcess:
    """Roda um trecho de PowerShell sem abrir janela. Valores vêm por variável de ambiente
    (nunca colados no texto do script)."""
    amb = os.environ.copy()
    amb.update(env or {})
    return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                           "-ExecutionPolicy", "Bypass", "-Command", script],
                          capture_output=True, text=True, timeout=tempo, env=amb,
                          stdin=subprocess.DEVNULL, creationflags=SEM_JANELA,
                          encoding="utf-8", errors="replace")


# ------------------------------------------------------------------ abrir e avisar
def abrir(alvo: str) -> bool:
    try:
        os.startfile(str(alvo))                    # noqa: S606 (é o "abrir com" do Windows)
        return True
    except OSError:
        return False


def tem_notificacao() -> bool:
    return True


# O AUMID do PowerShell já vem registrado em todo Windows 10/11: a notificação aparece
# como "Windows PowerShell" até o instalador registrar o atalho do Atlas no Menu Iniciar.
AUMID_ATLAS = "com.atlas.Atlas"
AUMID_RESERVA = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
_TOAST = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml($env:ATLAS_TOAST)
$t = [Windows.UI.Notifications.ToastNotification]::new($x)
$id = $env:ATLAS_AUMID
if (-not (Test-Path "HKCU:\Software\Classes\AppUserModelId\$id")) { $id = $env:ATLAS_AUMID_RESERVA }
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show($t)
"""


def notificar(titulo: str, texto: str = "", icone: str = "") -> bool:
    linhas = f"<text>{escape(titulo[:120])}</text>" + (f"<text>{escape(texto[:500])}</text>" if texto else "")
    xml = f'<toast><visual><binding template="ToastGeneric">{linhas}</binding></visual></toast>'
    try:
        r = powershell(_TOAST, 5, {"ATLAS_TOAST": xml, "ATLAS_AUMID": AUMID_ATLAS,
                                   "ATLAS_AUMID_RESERVA": AUMID_RESERVA})
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------------------ pastas
_PASTAS = {   # KNOWNFOLDERID
    "DOCUMENTS": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "DOWNLOAD": "374DE290-123F-4565-9164-39C4925E467B",
    "PICTURES": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "MUSIC": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "VIDEOS": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
    "DESKTOP": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
}


def pasta_usuario(chave: str):
    guid = _PASTAS.get(chave)
    if not guid:
        return None
    caminho = ctypes.c_wchar_p()
    bruto = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(bruto), 0, None,
                                                      ctypes.byref(caminho)) != 0:
            return None
        return Path(caminho.value) if caminho.value else None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(caminho)


def pasta_config(app: str) -> Path:
    return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / app


# ------------------------------------------------------------------ lixeira
def lixeira_mover(caminho: Path) -> bool:
    from send2trash import send2trash
    try:
        send2trash(str(caminho))
        return not Path(caminho).exists()
    except OSError:
        return False


_RESTAURAR = r"""
$rb = (New-Object -ComObject Shell.Application).Namespace(10)
$pai = Split-Path -Parent $env:ATLAS_ALVO
$nome = Split-Path -Leaf $env:ATLAS_ALVO
$base = [IO.Path]::GetFileNameWithoutExtension($nome)
$item = $rb.Items() | Where-Object {
    $_.ExtendedProperty('System.Recycle.DeletedFrom') -eq $pai -and ($_.Name -eq $nome -or $_.Name -eq $base)
} | Sort-Object { $_.ExtendedProperty('System.Recycle.DateDeleted') } | Select-Object -Last 1
if (-not $item) { exit 3 }
$item.InvokeVerb('undelete')
"""


def lixeira_restaurar(original: Path) -> str:
    try:
        r = powershell(_RESTAURAR, 20, {"ATLAS_ALVO": str(original)})
    except (OSError, subprocess.SubprocessError):
        return "falhou"
    if r.returncode == 3:
        return "nao_achei"
    for _ in range(10):                     # o "undelete" volta o arquivo sem esperar
        if original.exists():
            return "ok"
        time.sleep(0.2)
    return "falhou"


def lixeira_esvaziar(tempo: float = 60) -> bool:
    # SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND; lixeira já vazia também é sucesso
    r = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7)
    return r in (0, -2147418113)            # S_OK ou E_UNEXPECTED (estava vazia)


# ------------------------------------------------------------------ processos
def nomear_processo(nome: str) -> None:
    """No Windows o nome vem do executável (pythonw.exe): só o título do console, se houver."""
    try:
        ctypes.windll.kernel32.SetConsoleTitleW(nome)
    except OSError:
        pass


def pids() -> list:
    return psutil.pids()


def _meu_usuario() -> str:
    try:
        return psutil.Process().username()
    except psutil.Error:
        return ""


def processos_do_usuario():
    eu, meu_pid = _meu_usuario(), os.getpid()
    for p in psutil.process_iter(["pid", "name", "exe", "username"]):
        info = p.info
        if info["pid"] == meu_pid or (eu and info.get("username") != eu):
            continue
        yield info["pid"], info.get("name") or "", info.get("exe") or ""


def linha_de_comando(pid: int) -> str:
    try:
        return " ".join(psutil.Process(int(pid)).cmdline())
    except (psutil.Error, ValueError):
        return ""


def pid_vivo(pid: int) -> bool:
    return psutil.pid_exists(int(pid))


def _janelas_do_pid(pid: int) -> list:
    user32 = ctypes.windll.user32
    achadas = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cada(hwnd, _):
        dono = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(dono))
        if dono.value == pid and user32.IsWindowVisible(hwnd):
            achadas.append(hwnd)
        return True

    user32.EnumWindows(cada, None)
    return achadas


def encerrar(pid: int) -> bool:
    """Como o SIGTERM: primeiro pede às janelas para fechar (o app pode perguntar se salva);
    sem janela, termina o processo."""
    pid = int(pid)
    if not psutil.pid_exists(pid):
        return False
    janelas = _janelas_do_pid(pid)
    if janelas:
        for hwnd in janelas:
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)       # WM_CLOSE
        return True
    try:
        psutil.Process(pid).terminate()
        return True
    except psutil.Error:
        return False


def travar_arquivo(arquivo) -> None:
    import msvcrt
    arquivo.seek(0)
    while True:
        try:
            msvcrt.locking(arquivo.fileno(), msvcrt.LK_LOCK, 1)
            return
        except OSError:                     # LK_LOCK desiste depois de ~10 s: tenta de novo
            continue


def destravar_arquivo(arquivo) -> None:
    import msvcrt
    arquivo.seek(0)
    try:
        msvcrt.locking(arquivo.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


# ------------------------------------------------------------------ uso do PC
def cpu_tempos() -> tuple:
    t = psutil.cpu_times()
    return sum(t), t.idle


def memoria_kb() -> tuple:
    m = psutil.virtual_memory()
    return m.total // 1024, m.available // 1024


def ligado_ha() -> float:
    return max(0.0, time.time() - psutil.boot_time())


_sem_temperatura = {"desde": 0.0}


def temperaturas() -> dict:
    """O Windows só dá a temperatura pela WMI (e muitos PCs só para administrador)."""
    if time.time() - _sem_temperatura["desde"] < 600:
        return {}
    try:
        r = powershell("(Get-CimInstance -Namespace root/wmi -ClassName "
                       "MSAcpi_ThermalZoneTemperature -ErrorAction Stop).CurrentTemperature", 6)
        graus = [int(v) / 10.0 - 273.15 for v in r.stdout.split() if v.strip().isdigit()]
    except (OSError, subprocess.SubprocessError, ValueError):
        graus = []
    graus = [g for g in graus if -20 < g < 150]
    if not graus:
        _sem_temperatura["desde"] = time.time()
        return {}
    return {"x86_pkg_temp": round(max(graus), 1)}


# ------------------------------------------------------------------ rede
def enderecos_ipv4() -> list:
    import socket
    return [a.address for lista in psutil.net_if_addrs().values() for a in lista
            if a.family == socket.AF_INET]


# ------------------------------------------------------------------ microfone
# O Windows anota em quem usa o microfone (a bolinha de privacidade da barra de tarefas):
# LastUsedTimeStop = 0 quer dizer "está usando agora".
_CONSENTIMENTO = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
NOSSOS = ("python", "pythonw")


def _usando(chave) -> bool:
    import winreg
    try:
        inicio = winreg.QueryValueEx(chave, "LastUsedTimeStart")[0]
        fim = winreg.QueryValueEx(chave, "LastUsedTimeStop")[0]
    except OSError:
        return False
    return bool(inicio) and not fim


def microfone_em_uso() -> list:
    import winreg
    nomes = []

    def varrer(caminho: str, sem_pacote: bool):
        try:
            raiz = winreg.OpenKey(winreg.HKEY_CURRENT_USER, caminho)
        except OSError:
            return
        with raiz:
            i = 0
            while True:
                try:
                    nome = winreg.EnumKey(raiz, i)
                except OSError:
                    break
                i += 1
                if nome == "NonPackaged":
                    continue
                with winreg.OpenKey(raiz, nome) as chave:
                    if not _usando(chave):
                        continue
                amigavel = nome.replace("#", "\\").rsplit("\\", 1)[-1] if sem_pacote else nome.split("_")[0]
                if any(n in amigavel.lower() for n in NOSSOS):
                    continue
                nomes.append(amigavel)

    try:
        varrer(_CONSENTIMENTO, False)
        varrer(_CONSENTIMENTO + r"\NonPackaged", True)
    except OSError:
        return []
    return nomes
