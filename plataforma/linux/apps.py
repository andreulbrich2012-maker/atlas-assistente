"""Linux: atalhos .desktop, gtk-launch/gio launch, flatpak kill e SIGTERM pelo /proc."""
import shlex
import shutil
import subprocess
from pathlib import Path

from executor.ferramentas._comum import abrir_destacado, normalizar, rodar
from plataforma.linux import sistema as _sis

# as do usuário vêm primeiro: se o mesmo atalho existir duas vezes, vale o dele
PASTAS = [
    Path.home() / ".local/share/applications",
    Path.home() / ".local/share/flatpak/exports/share/applications",
    Path("/usr/local/share/applications"),
    Path("/usr/share/applications"),
    Path("/var/lib/flatpak/exports/share/applications"),
    Path("/var/lib/snapd/desktop/applications"),
]

# programas que nunca devem ser fechados pelo Atlas
NAO_FECHAR = {"gnome-shell", "gnome-session", "gnome-session-binary", "xwayland", "systemd",
              "python", "python3", "bash", "sh", "pipewire", "wireplumber", "gdm", "dbus-daemon"}

# Lançadores que são só um script: o processo que fica aberto tem outro nome
PROCESSO_REAL = {"google-chrome-stable": "chrome", "google-chrome": "chrome",
                 "google-chrome-beta": "chrome", "chromium-browser": "chromium",
                 "microsoft-edge-stable": "msedge", "brave-browser": "brave"}


def _tem(p: str) -> bool:
    return shutil.which(p) is not None


def _ler_desktop(caminho: Path) -> dict:
    campos, dentro = {}, False
    try:
        texto = caminho.read_text(errors="ignore")
    except OSError:
        return {}
    for linha in texto.splitlines():
        linha = linha.strip()
        if linha.startswith("["):
            dentro = linha == "[Desktop Entry]"
            continue
        if dentro and "=" in linha:
            chave, valor = linha.split("=", 1)
            campos.setdefault(chave.strip(), valor.strip())
    return campos


def listar_apps(pastas=None) -> list:
    apps, vistos = [], set()
    for pasta in pastas or PASTAS:
        if not pasta.is_dir():
            continue
        for arq in sorted(pasta.glob("*.desktop")):
            if arq.stem in vistos:
                continue        # já veio de uma pasta com prioridade maior
            c = _ler_desktop(arq)
            if c.get("Type") != "Application" or c.get("NoDisplay") == "true" \
                    or c.get("Hidden") == "true" or not c.get("Exec"):
                continue
            vistos.add(arq.stem)
            nome = c.get("Name[pt_BR]") or c.get("Name[pt]") or c.get("Name", arq.stem)
            nomes = {normalizar(v) for k, v in c.items() if k in ("Name", "Name[pt_BR]", "Name[pt]")}
            genericos = {normalizar(v) for k, v in c.items()
                         if k in ("GenericName[pt_BR]", "GenericName[pt]", "GenericName")}
            nomes.add(normalizar(arq.stem.split(".")[-1]))      # org.gnome.Calculator -> calculator
            nomes.add(normalizar(arq.stem))
            chaves = set()
            for k in ("Keywords[pt_BR]", "Keywords[pt]", "Keywords"):
                chaves |= {normalizar(p) for p in c.get(k, "").split(";") if p.strip()}
            apps.append({"id": arq.stem, "nome": nome, "nomes": {n for n in nomes if n},
                         "genericos": {g for g in genericos if g}, "chaves": chaves, "exec": c["Exec"], "arquivo": str(arq),
                         "categorias": {k for k in c.get("Categories", "").split(";") if k}})
    return apps


# Os apps do GNOME guardam o nome traduzido fora do .desktop (só "Files", "Settings"...),
# então os nomes em português ficam aqui: falado (sem acento) -> nomes/IDs procurados.
APELIDOS = {
    "navegador": ["firefox", "zen", "chrome", "chromium", "brave"],
    "internet": ["firefox", "zen", "chrome", "chromium", "brave"],
    "zap": ["whatsapp"],
    "arquivos": ["files", "nautilus"],
    "gerenciador de arquivos": ["files", "nautilus"],
    "explorador de arquivos": ["files", "nautilus"],
    "configuracoes": ["settings"],
    "configuracao": ["settings"],
    "ajustes": ["settings"],
    "calculadora": ["calculator"],
    "editor de texto": ["text editor", "gedit"],
    "bloco de notas": ["text editor", "gedit"],
    "relogio": ["clocks"],
    "despertador": ["clocks"],
    "calendario": ["calendar"],
    "agenda": ["calendar"],
    "camera": ["camera", "snapshot", "cheese"],
    "fotos": ["image viewer", "loupe", "photos", "shotwell"],
    "visualizador de imagens": ["image viewer", "loupe"],
    "monitor do sistema": ["system monitor", "resources"],
    "gerenciador de tarefas": ["system monitor", "resources"],
    "discos": ["disks"],
    "captura de tela": ["screenshot"],
    "mapas": ["maps"],
    "clima": ["weather"],
    "previsao do tempo": ["weather"],
    "contatos": ["contacts"],
    "gravador de som": ["sound recorder"],
    "videos": ["videos", "totem", "vlc"],
    "loja": ["app center", "snap store", "software"],
    "loja de aplicativos": ["app center", "snap store", "software"],
    "musica": ["spotify", "rhythmbox"],
}


def apelidos() -> dict:
    return APELIDOS


def abrir_app(app: dict) -> bool:
    if _tem("gtk-launch"):
        abrir_destacado(["gtk-launch", app["id"]])
    elif _tem("gio"):
        abrir_destacado(["gio", "launch", app["arquivo"]])
    else:
        return False
    return True


def _binario(app: dict):
    """Nome do executável de um app (para achar o processo)."""
    try:
        partes = [p for p in shlex.split(app["exec"]) if not p.startswith("%")]
    except ValueError:
        partes = app["exec"].split()
    if not partes:
        return None
    if Path(partes[0]).name == "env":
        partes = [p for p in partes[1:] if "=" not in p] or partes
    return Path(partes[0]).name


def fechar_app(app: dict, poupar) -> tuple:
    # Flatpak: o jeito certo é "flatpak kill"
    if "flatpak" in app["exec"] and _tem("flatpak"):
        try:
            r = rodar(["flatpak", "kill", app["id"]], 5)
        except (OSError, subprocess.SubprocessError):
            return "nao_aberto", []
        return ("fechei", []) if r.returncode == 0 else ("nao_aberto", [])
    binario = _binario(app)
    if not binario or binario.lower() in NAO_FECHAR:
        return "nao_pode", []
    nomes = {binario, PROCESSO_REAL.get(binario, binario)}
    alvos = [pid for pid, comm, exe in _sis.processos_do_usuario()
             if (comm in {b[:15] for b in nomes} or Path(exe).name in nomes)
             and not poupar(pid)]
    if not alvos:
        return "nao_aberto", []
    for pid in alvos:
        _sis.encerrar(pid)       # pede para fechar (o app pode salvar antes)
    return "fechei", alvos
