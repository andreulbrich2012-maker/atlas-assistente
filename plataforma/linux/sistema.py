"""Linux: xdg-open/gio, notify-send, xdg-user-dir, Lixeira do gio, /proc, ip, pw-dump."""
import fcntl
import json
import os
import shutil
import signal
import subprocess
from pathlib import Path
from urllib.parse import unquote


def _tem(programa: str) -> bool:
    return shutil.which(programa) is not None


def _rodar(cmd: list, tempo: float = 5.0) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


def opcoes_destacado() -> dict:
    return {"start_new_session": True, "close_fds": True}


def prioridade_baixa(cmd: list, nivel: int = 10) -> list:
    return ["nice", "-n", str(nivel), *cmd] if _tem("nice") else cmd


def fila_pesada(cmd: list) -> list:
    fila = prioridade_baixa(cmd, 19)
    if _tem("flock"):
        fila = ["flock", "/tmp/atlas-pesado.lock"] + fila
    return fila


def opcoes_prioridade_baixa() -> dict:
    return {}


# ------------------------------------------------------------------ abrir e avisar
def abrir(alvo: str) -> bool:
    if _tem("xdg-open"):
        cmd = ["xdg-open", str(alvo)]
    elif _tem("gio"):
        cmd = ["gio", "open", str(alvo)]
    else:
        return False
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, env=os.environ.copy(), **opcoes_destacado())
    return True


def tem_notificacao() -> bool:
    return _tem("notify-send")


def notificar(titulo: str, texto: str = "", icone: str = "") -> bool:
    cmd = ["notify-send", "--app-name=Atlas"]
    if icone:
        cmd.append(f"--icon={icone}")
    cmd += ["--", titulo[:120]]
    if texto:
        cmd.append(texto[:500])
    try:
        r = subprocess.run(cmd, check=False, timeout=5, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------------------ pastas
def pasta_usuario(chave: str):
    if not _tem("xdg-user-dir"):
        return None
    try:
        r = _rodar(["xdg-user-dir", chave], 2)
    except (OSError, subprocess.SubprocessError):
        return None
    caminho = r.stdout.strip()
    if r.returncode == 0 and caminho and Path(caminho) != Path.home():
        return Path(caminho)
    return None


def pasta_config(app: str) -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / app


# ------------------------------------------------------------------ lixeira
def lixeira_mover(caminho: Path) -> bool:
    try:
        return _rodar(["gio", "trash", str(caminho)], 15).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def lixeira_restaurar(original: Path) -> str:
    info = Path.home() / ".local/share/Trash/info"
    candidatos = []
    for arq in info.glob("*.trashinfo"):
        try:
            texto = arq.read_text(errors="ignore")
        except OSError:
            continue
        for linha in texto.splitlines():
            if linha.startswith("Path=") and Path(unquote(linha[5:])) == original:
                candidatos.append(arq)
    if not candidatos:
        return "nao_achei"
    ultimo = max(candidatos, key=lambda a: a.stat().st_mtime)
    try:
        r = _rodar(["gio", "trash", "--restore", "trash:///" + ultimo.stem], 10)
    except (OSError, subprocess.SubprocessError):
        return "falhou"
    return "ok" if r.returncode == 0 and original.exists() else "falhou"


def lixeira_esvaziar(tempo: float = 60) -> bool:
    try:
        return _rodar(["gio", "trash", "--empty"], tempo).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------------------ processos
def nomear_processo(nome: str) -> None:
    import ctypes
    try:
        ctypes.CDLL(None).prctl(15, ctypes.c_char_p(nome.encode()[:15]), 0, 0, 0)   # PR_SET_NAME
    except (OSError, AttributeError):
        pass


def pids() -> list:
    return [int(d.name) for d in Path("/proc").iterdir() if d.name.isdigit()]


def processos_do_usuario():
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


def linha_de_comando(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(
            "utf-8", "replace").strip()
    except OSError:
        return ""


def pid_vivo(pid: int) -> bool:
    return Path(f"/proc/{int(pid)}").exists()


def encerrar(pid: int) -> bool:
    try:
        os.kill(int(pid), signal.SIGTERM)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def travar_arquivo(arquivo) -> None:
    fcntl.flock(arquivo, fcntl.LOCK_EX)


def destravar_arquivo(arquivo) -> None:
    fcntl.flock(arquivo, fcntl.LOCK_UN)


# ------------------------------------------------------------------ uso do PC
def cpu_tempos() -> tuple:
    campos = Path("/proc/stat").read_text().splitlines()[0].split()[1:]
    valores = [int(v) for v in campos]
    ocioso = valores[3] + (valores[4] if len(valores) > 4 else 0)
    return sum(valores), ocioso


def memoria_kb() -> tuple:
    info = {}
    for linha in Path("/proc/meminfo").read_text().splitlines():
        chave, valor = linha.split(":", 1)
        info[chave] = int(valor.split()[0])            # kB
    total = info["MemTotal"]
    return total, info.get("MemAvailable", info.get("MemFree", 0))


def ligado_ha() -> float:
    return float(Path("/proc/uptime").read_text().split()[0])


def temperaturas(base: Path = Path("/sys/class/thermal")) -> dict:
    temps = {}
    for zona in sorted(base.glob("thermal_zone*")):
        try:
            tipo = (zona / "type").read_text().strip()
            graus = int((zona / "temp").read_text().strip()) / 1000.0
        except (OSError, ValueError):
            continue
        if -20 < graus < 150:
            temps[tipo] = round(graus, 1)
    return temps


# ------------------------------------------------------------------ rede
def enderecos_ipv4() -> list:
    try:
        saida = subprocess.run(["ip", "-j", "-4", "addr"], capture_output=True, text=True,
                               timeout=3).stdout
        return [a.get("local", "") for interface in json.loads(saida or "[]")
                for a in interface.get("addr_info", []) if a.get("local")]
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


# ------------------------------------------------------------------ microfone (PipeWire)
# fluxos de gravação que não são "outro programa": o próprio Atlas e os filtros do PipeWire
NOSSOS = ("python", "pipewire", "wireplumber", "echo-cancel", "microfone do fone")


def quem_grava(dump) -> list:
    """Saída do pw-dump (já em JSON) -> nomes de quem grava do microfone agora."""
    meu_pid = str(os.getpid())
    nomes = []
    for o in dump or []:
        info = o.get("info") or {}
        p = info.get("props") or {}
        if p.get("media.class") != "Stream/Input/Audio" or info.get("state") != "running":
            continue
        if str(p.get("application.process.id", "")) == meu_pid:
            continue
        nome = " ".join(str(p.get(k) or "") for k in
                        ("application.name", "application.process.binary", "media.name")).strip()
        if not nome or any(n in nome.lower() for n in NOSSOS):
            continue
        nomes.append(nome)
    return nomes


def microfone_em_uso() -> list:
    if not _tem("pw-dump"):
        return []
    try:
        r = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=3)
        return quem_grava(json.loads(r.stdout or "[]"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
