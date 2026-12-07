"""Abrir e fechar programas pelo nome falado ("abre a calculadora", "fecha o Discord").

Procura os atalhos .desktop do sistema, do usuário, do Flatpak e do Snap e escolhe o que
mais parece com o nome dito (sem acento, aceitando nome em português e palavras-chave).
"""
import difflib
import os
import shlex
import signal
import time
from pathlib import Path

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import abrir_destacado, normalizar, rodar, tem

# as do usuário vêm primeiro: se o mesmo atalho existir duas vezes, vale o dele
PASTAS = [
    Path.home() / ".local/share/applications",
    Path.home() / ".local/share/flatpak/exports/share/applications",
    Path("/usr/local/share/applications"),
    Path("/usr/share/applications"),
    Path("/var/lib/flatpak/exports/share/applications"),
    Path("/var/lib/snapd/desktop/applications"),
]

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

# Apps favoritos do usuário (plugin "controle_pc" → configurações): falado (normalizado) ->
# nomes/IDs procurados. Vêm antes dos APELIDOS.
FAVORITOS: dict = {}

# programas que nunca devem ser fechados pelo Atlas
NAO_FECHAR = {"gnome-shell", "gnome-session", "gnome-session-binary", "xwayland", "systemd",
              "python", "python3", "bash", "sh", "pipewire", "wireplumber", "gdm", "dbus-daemon"}

# Lançadores que são só um script: o processo que fica aberto tem outro nome
PROCESSO_REAL = {"google-chrome-stable": "chrome", "google-chrome": "chrome",
                 "google-chrome-beta": "chrome", "chromium-browser": "chromium",
                 "microsoft-edge-stable": "msedge", "brave-browser": "brave"}

# O Chrome do Atlas (perfil próprio) não é o Chrome do usuário: fechar_app nunca mexe nele
PERFIL_ATLAS = str(Path.home() / ".atlas" / "navegador")

MINIMO = 0.6        # nota mínima para aceitar um app

_cache = {"quando": 0.0, "apps": []}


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
    """Lista de apps: {id, nome, nomes (normalizados), exec, arquivo}. Guardada 60 s."""
    if pastas is None and time.time() - _cache["quando"] < 60:
        return _cache["apps"]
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
                         "genericos": {g for g in genericos if g}, "chaves": chaves, "exec": c["Exec"], "arquivo": str(arq)})
    if pastas is None:
        _cache.update(quando=time.time(), apps=apps)
    return apps


def _parecido(pedido: str, nomes) -> float:
    melhor = 0.0
    for n in nomes:
        if pedido == n:
            return 1.0
        if n.startswith(pedido) or pedido.startswith(n):
            melhor = max(melhor, 0.9)
        elif f" {pedido} " in f" {n} ":
            melhor = max(melhor, 0.85)
        melhor = max(melhor, difflib.SequenceMatcher(None, pedido, n).ratio())
    return melhor


def _nota(pedido: str, app: dict) -> float:
    # o nome do app vale mais que o nome genérico ("Text Editor" do VS Code)
    melhor = max(_parecido(pedido, app["nomes"]),
                 0.9 * _parecido(pedido, app.get("genericos", ())))
    if pedido in app["chaves"]:
        melhor = max(melhor, 0.75)
    return melhor


def achar_app(nome: str, apps=None):
    """Devolve (app, nota) do app que mais parece com o nome falado, ou (None, 0)."""
    apps = listar_apps() if apps is None else apps
    pedido = normalizar(nome)
    for artigo in ("o ", "a ", "os ", "as ", "app ", "aplicativo ", "programa "):
        if pedido.startswith(artigo):
            pedido = pedido[len(artigo):]
    if not pedido:
        return None, 0.0
    # quando é um apelido conhecido, ele vem antes do nome cru (que daria falsos parecidos)
    candidatos = FAVORITOS.get(pedido, []) + APELIDOS.get(pedido, []) + [pedido]
    melhor, nota_melhor = None, 0.0
    for i, cand in enumerate(candidatos):
        for app in apps:
            nota = _nota(cand, app) - 0.03 * i      # o primeiro da lista vale um pouco mais
            if nota > nota_melhor:
                melhor, nota_melhor = app, nota
    if nota_melhor < MINIMO:
        return None, nota_melhor
    return melhor, nota_melhor


def abrir_app(nome: str) -> Resultado:
    app, _nota_ = achar_app(nome)
    if app is None:
        return Resultado(False, f"Não achei nenhum programa chamado {nome}.")
    if tem("gtk-launch"):
        abrir_destacado(["gtk-launch", app["id"]])
    elif tem("gio"):
        abrir_destacado(["gio", "launch", app["arquivo"]])
    else:
        return Resultado(False, "Não tenho como abrir programas neste PC.")
    return Resultado(True, f"Abrindo {app['nome']}.", dados={"id": app["id"], "nome": app["nome"]})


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


def _processos_do_usuario():
    """[(pid, nome curto, caminho do executável)] dos processos deste usuário."""
    meu_uid = os.getuid()
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == os.getpid():
            continue
        try:
            if p.stat().st_uid != meu_uid:
                continue
            comm = (p / "comm").read_text().strip()
            try:
                exe = os.readlink(p / "exe")
            except OSError:
                exe = ""
            yield int(p.name), comm, exe
        except OSError:
            continue


def _do_atlas(pid: int) -> bool:
    try:
        return PERFIL_ATLAS.encode() in Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False


def _fala_do_atlas(nome: str) -> bool:
    return bool({"atlas", "teu", "tua"} & set(normalizar(nome).split()))


def fechar_app(nome: str) -> Resultado:
    if _fala_do_atlas(nome):          # "fecha o teu Chrome" / "navegador do Atlas"
        from executor.ferramentas import navegador
        return navegador.fechar_navegador()
    app, _nota_ = achar_app(nome)
    if app is None:
        return Resultado(False, f"Não achei nenhum programa chamado {nome}.")
    # Flatpak: o jeito certo é "flatpak kill"
    if "flatpak" in app["exec"] and tem("flatpak"):
        r = rodar(["flatpak", "kill", app["id"]], 5)
        if r.returncode != 0:
            return Resultado(False, f"O {app['nome']} não estava aberto.")
        return Resultado(True, f"Fechei o {app['nome']}.", dados={"id": app["id"]},
                         desfazer=lambda: abrir_app(app["nome"]))
    binario = _binario(app)
    if not binario or binario.lower() in NAO_FECHAR:
        return Resultado(False, f"Não posso fechar o {app['nome']} por aqui.")
    nomes = {binario, PROCESSO_REAL.get(binario, binario)}
    alvos = [pid for pid, comm, exe in _processos_do_usuario()
             if (comm in {b[:15] for b in nomes} or Path(exe).name in nomes)
             and not _do_atlas(pid)]
    if not alvos:
        return Resultado(False, f"O {app['nome']} não estava aberto.")
    for pid in alvos:
        try:
            os.kill(pid, signal.SIGTERM)       # pede para fechar (o app pode salvar antes)
        except ProcessLookupError:
            pass
    return Resultado(True, f"Fechei o {app['nome']}.", dados={"id": app["id"], "pids": alvos},
                     desfazer=lambda: abrir_app(app["nome"]))


def _verificar_fechado(resultado: Resultado, **_) -> bool:
    pids = (resultado.dados or {}).get("pids")
    if not pids:
        return True
    for _ in range(10):
        if not any(Path(f"/proc/{pid}").exists() for pid in pids):
            return True
        time.sleep(0.2)
    return False


PARAM_NOME = {
    "type": "object",
    "properties": {"nome": {"type": "string", "description": "nome do programa como foi falado"}},
    "required": ["nome"],
}

FERRAMENTAS = [
    Ferramenta(
        nome="abrir_app",
        descricao="Abre um programa do PC pelo nome (ex.: calculadora, Discord, Steam). "
                  "\"Abre o Chrome\" / \"abre o navegador\" é AQUI (o Chrome do usuário, com "
                  "janela), nunca abrir_navegador.",
        parametros=PARAM_NOME, nivel=Nivel.LIVRE, funcao=abrir_app,
        tempo_maximo=8, tags=["apps"]),
    Ferramenta(
        nome="fechar_app",
        descricao="Fecha um programa aberto pelo nome. Pode perder o que não foi salvo nele. "
                  "\"Chrome\" é o Chrome do usuário; para o do Atlas use fechar_navegador.",
        parametros=PARAM_NOME, nivel=Nivel.AVISA, funcao=fechar_app,
        verificar=_verificar_fechado, tempo_maximo=8, tags=["apps"]),
]
