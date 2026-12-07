"""macOS: os apps (.app) de /Applications e das pastas do sistema, abrir com `open -a` e
fechar pedindo para o processo principal do app sair (SIGTERM, como o Linux)."""
import plistlib
from pathlib import Path

from executor.ferramentas._comum import abrir_destacado, normalizar
from plataforma.mac import sistema as _sis

PASTAS = [
    Path.home() / "Applications",
    Path("/Applications"),
    Path("/Applications/Utilities"),
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
    Path("/System/Library/CoreServices/Applications"),
]

# o que o Atlas nunca fecha: sem eles o Mac fica sem tela, Dock ou Finder
NAO_FECHAR = {"finder", "dock", "systemuiserver", "loginwindow", "windowserver",
              "controlcenter", "python", "python3"}


def _plist(caminho: Path) -> dict:
    try:
        with open(caminho, "rb") as f:
            dados = plistlib.load(f)
        return dados if isinstance(dados, dict) else {}
    except (OSError, plistlib.InvalidFileException, ValueError):
        return {}


def _nome_em_portugues(app: Path) -> str:
    for pasta in ("pt-BR.lproj", "pt_BR.lproj", "pt.lproj", "pt-PT.lproj"):
        dados = _plist(app / "Contents" / "Resources" / pasta / "InfoPlist.strings")
        nome = dados.get("CFBundleDisplayName") or dados.get("CFBundleName")
        if nome:
            return str(nome)
    return ""


def _ler_app(app: Path):
    info = _plist(app / "Contents" / "Info.plist")
    executavel = info.get("CFBundleExecutable")
    if not executavel:
        return None
    nome_pt = _nome_em_portugues(app)
    nome = nome_pt or info.get("CFBundleDisplayName") or info.get("CFBundleName") or app.stem
    nomes = {normalizar(n) for n in (app.stem, nome, nome_pt, info.get("CFBundleName"),
                                     info.get("CFBundleDisplayName")) if n}
    ident = str(info.get("CFBundleIdentifier") or app.stem)
    nomes.add(normalizar(ident.split(".")[-1]))              # com.apple.calculator -> calculator
    categoria = str(info.get("LSApplicationCategoryType") or "")
    return {"id": ident, "nome": str(nome), "nomes": {n for n in nomes if n},
            "genericos": set(), "chaves": set(), "exec": str(executavel), "arquivo": str(app),
            "categorias": {categoria.split(".")[-1]} if categoria else set()}


def listar_apps(pastas=None) -> list:
    apps, vistos = [], set()
    for pasta in pastas or PASTAS:
        if not Path(pasta).is_dir():
            continue
        for app in sorted(Path(pasta).glob("*.app")):
            if app.stem in vistos:
                continue        # já veio de uma pasta com prioridade maior
            dados = _ler_app(app)
            if dados:
                vistos.add(app.stem)
                apps.append(dados)
    return apps


# nomes em português -> nomes dos apps do Mac (muitos só têm o nome em inglês no Info.plist)
APELIDOS = {
    "navegador": ["safari", "chrome", "google chrome", "firefox", "brave browser"],
    "internet": ["safari", "chrome", "google chrome", "firefox"],
    "zap": ["whatsapp"],
    "arquivos": ["finder"],
    "gerenciador de arquivos": ["finder"],
    "explorador de arquivos": ["finder"],
    "configuracoes": ["system settings", "system preferences"],
    "configuracao": ["system settings", "system preferences"],
    "ajustes": ["system settings", "system preferences"],
    "ajustes do sistema": ["system settings", "system preferences"],
    "calculadora": ["calculator"],
    "editor de texto": ["textedit"],
    "bloco de notas": ["textedit", "notes"],
    "notas": ["notes"],
    "relogio": ["clock"],
    "despertador": ["clock"],
    "calendario": ["calendar"],
    "agenda": ["calendar"],
    "camera": ["photo booth", "facetime"],
    "fotos": ["photos", "preview"],
    "visualizador de imagens": ["preview"],
    "monitor do sistema": ["activity monitor"],
    "monitor de atividade": ["activity monitor"],
    "gerenciador de tarefas": ["activity monitor"],
    "discos": ["disk utility"],
    "captura de tela": ["screenshot"],
    "mapas": ["maps"],
    "clima": ["weather"],
    "previsao do tempo": ["weather"],
    "contatos": ["contacts"],
    "gravador de som": ["voice memos"],
    "videos": ["quicktime player", "tv", "vlc"],
    "loja": ["app store"],
    "loja de aplicativos": ["app store"],
    "musica": ["spotify", "music"],
    "terminal": ["terminal"],
    "lembretes": ["reminders"],
    "mensagens": ["messages"],
    "email": ["mail"],
}


def apelidos() -> dict:
    return APELIDOS


def abrir_app(app: dict) -> bool:
    abrir_destacado(["open", "-a", app["arquivo"]])
    return True


def fechar_app(app: dict, poupar) -> tuple:
    if app.get("exec", "").lower() in NAO_FECHAR or app.get("id") == "com.apple.finder":
        return "nao_pode", []
    principal = str(Path(app["arquivo"]) / "Contents" / "MacOS") + "/"
    # só o processo principal: os ajudantes (Helpers) ficam em Contents/Frameworks e saem junto
    alvos = [pid for pid, _nome, exe in _sis.processos_do_usuario()
             if exe.startswith(principal) and not poupar(pid)]
    if not alvos:
        return "nao_aberto", []
    for pid in alvos:
        _sis.encerrar(pid)       # pede para fechar (o app pode salvar antes)
    return "fechei", alvos
