"""Windows: os apps do Menu Iniciar (Get-StartApps, com os nomes no idioma do Windows) e,
sem ele, os atalhos .lnk das pastas do Menu Iniciar. Abre pelo shell:AppsFolder (serve para
os apps comuns e os da Microsoft Store) e fecha pedindo às janelas (WM_CLOSE)."""
import json
import os
import subprocess
from pathlib import Path

from executor.ferramentas._comum import abrir_destacado, normalizar
from plataforma.windows import sistema as _sis

# programas que nunca devem ser fechados pelo Atlas (explorer é a barra de tarefas também)
NAO_FECHAR = {"explorer", "python", "pythonw", "py", "svchost", "csrss", "winlogon", "dwm",
              "lsass", "services", "smss", "wininit", "conhost", "powershell", "cmd",
              "searchhost", "startmenuexperiencehost", "shellexperiencehost", "sihost",
              "taskmgr", "runtimebroker", "systemsettings"}

# Apps da Microsoft Store: o processo tem outro nome (id do pacote -> executável)
PROCESSO_REAL = {
    "microsoft.windowscalculator": "calculatorapp",
    "microsoft.windowsnotepad": "notepad",
    "microsoft.windows.photos": "photos",
    "microsoft.windowsalarms": "time",
    "microsoft.windowscamera": "windowscamera",
    "microsoft.zunemusic": "microsoft.media.player",
    "microsoft.paint": "mspaint",
    "microsoft.windowsterminal": "windowsterminal",
    "spotifyab.spotifymusic": "spotify",
    "5319275a.whatsappdesktop": "whatsapp",
}

APELIDOS = {
    "navegador": ["chrome", "google chrome", "firefox", "edge", "microsoft edge", "brave"],
    "internet": ["chrome", "google chrome", "firefox", "edge", "microsoft edge", "brave"],
    "zap": ["whatsapp"],
    "arquivos": ["explorador de arquivos", "file explorer"],
    "gerenciador de arquivos": ["explorador de arquivos", "file explorer"],
    "explorador de arquivos": ["explorador de arquivos", "file explorer"],
    "configuracoes": ["configuracoes", "settings"],
    "configuracao": ["configuracoes", "settings"],
    "ajustes": ["configuracoes", "settings"],
    "calculadora": ["calculadora", "calculator"],
    "editor de texto": ["bloco de notas", "notepad"],
    "bloco de notas": ["bloco de notas", "notepad"],
    "relogio": ["relogio", "clock", "alarmes e relogio"],
    "despertador": ["relogio", "clock", "alarmes e relogio"],
    "calendario": ["calendario", "outlook"],
    "agenda": ["calendario", "outlook"],
    "camera": ["camera"],
    "fotos": ["fotos", "photos"],
    "visualizador de imagens": ["fotos", "photos"],
    "monitor do sistema": ["gerenciador de tarefas", "task manager"],
    "gerenciador de tarefas": ["gerenciador de tarefas", "task manager"],
    "captura de tela": ["ferramenta de captura", "snipping tool"],
    "mapas": ["mapas", "maps"],
    "clima": ["clima", "weather"],
    "previsao do tempo": ["clima", "weather"],
    "gravador de som": ["gravador de som", "sound recorder"],
    "videos": ["media player", "filmes e tv", "vlc"],
    "loja": ["microsoft store"],
    "loja de aplicativos": ["microsoft store"],
    "musica": ["spotify", "media player"],
    "terminal": ["terminal", "windows terminal"],
}

_LISTAR = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
           "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")


def _pastas_menu() -> list:
    return [Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs"]


def _app(nome: str, app_id: str, arquivo: str) -> dict:
    nomes = {normalizar(nome)}
    base = app_id.split("!")[0].split("\\")[-1]
    if base.lower().endswith(".exe"):
        nomes.add(normalizar(base[:-4]))                  # ...\Discord.exe -> discord
    elif "!" not in app_id and "." not in app_id:
        nomes.add(normalizar(app_id))                     # "Chrome"
    return {"id": app_id, "nome": nome, "nomes": {n for n in nomes if n}, "genericos": set(),
            "chaves": set(), "exec": app_id, "arquivo": arquivo, "categorias": set()}


def _pelos_atalhos() -> list:
    apps, vistos = [], set()
    for pasta in _pastas_menu():
        for lnk in sorted(pasta.rglob("*.lnk")) if pasta.is_dir() else []:
            if lnk.stem.lower() in vistos or "uninstall" in lnk.stem.lower() or "desinstalar" in lnk.stem.lower():
                continue
            vistos.add(lnk.stem.lower())
            apps.append(_app(lnk.stem, lnk.stem, str(lnk)))
    return apps


def listar_apps(pastas=None) -> list:
    try:
        r = _sis.powershell(_LISTAR, 20)
        dados = json.loads(r.stdout or "[]") if r.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, ValueError):
        dados = []
    if isinstance(dados, dict):
        dados = [dados]
    apps = [_app(d.get("Name") or "", d.get("AppID") or "", "") for d in dados
            if d.get("Name") and d.get("AppID")]
    return apps or _pelos_atalhos()


def apelidos() -> dict:
    return APELIDOS


def abrir_app(app: dict) -> bool:
    if app.get("arquivo"):                           # atalho .lnk (sem o Get-StartApps)
        return _sis.abrir(app["arquivo"])
    abrir_destacado(["explorer.exe", "shell:AppsFolder\\" + app["id"]])
    return True


def _nomes_processo(app: dict) -> set:
    """Nomes possíveis do processo (sem .exe, minúsculas)."""
    app_id = app["id"]
    base = app_id.split("!")[0].split("\\")[-1].lower()
    nomes = set()
    if base.endswith(".exe"):
        nomes.add(base[:-4])
    pacote = base.split("_")[0]
    if pacote in PROCESSO_REAL:
        nomes.add(PROCESSO_REAL[pacote])
    if "!" not in app_id and "\\" not in app_id and "." not in app_id:
        nomes.add(base)                              # AUMID simples: "Chrome"
    palavras = normalizar(app["nome"]).split()
    if palavras:
        nomes.add("".join(palavras))                 # "Visual Studio Code" -> visualstudiocode
        nomes.add(palavras[-1])                      # "Google Chrome" -> chrome
    return {n for n in nomes if n}


def fechar_app(app: dict, poupar) -> tuple:
    nomes = _nomes_processo(app)
    if not nomes or nomes & NAO_FECHAR:
        return "nao_pode", []
    alvos = [pid for pid, nome, exe in _sis.processos_do_usuario()
             if Path(nome).stem.lower() in nomes and not poupar(pid)]
    if not alvos:
        return "nao_aberto", []
    for pid in alvos:
        _sis.encerrar(pid)
    return "fechei", alvos
