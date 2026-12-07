"""macOS: open, notificação e Lixeira pelo osascript, processos e uso do PC pelo psutil."""
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import psutil

from plataforma.mac import osascript

# a fila das coisas pesadas: um script pequeno que trava o arquivo e vira o comando (exec)
FILA = Path(__file__).with_name("fila.py")
TRAVA_PESADA = "/tmp/atlas-pesado.lock"


def _tem(programa: str) -> bool:
    return shutil.which(programa) is not None


def opcoes_destacado() -> dict:
    return {"start_new_session": True, "close_fds": True}


def prioridade_baixa(cmd: list, nivel: int = 10) -> list:
    return ["nice", "-n", str(nivel), *cmd] if _tem("nice") else cmd


def fila_pesada(cmd: list) -> list:
    # o macOS não tem o flock de linha de comando: o fila.py faz o mesmo
    return [sys.executable, str(FILA), TRAVA_PESADA, *prioridade_baixa(cmd, 19)]


def opcoes_prioridade_baixa() -> dict:
    return {}


# ------------------------------------------------------------------ abrir e avisar
def abrir(alvo: str) -> bool:
    if not _tem("open"):
        return False
    subprocess.Popen(["open", str(alvo)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, env=os.environ.copy(), **opcoes_destacado())
    return True


def tem_notificacao() -> bool:
    return _tem("osascript")


def notificar(titulo: str, texto: str = "", icone: str = "") -> bool:
    # o ícone é o do app que roda o osascript (o macOS não deixa trocar por aqui)
    try:
        r = osascript("display notification (item 2 of argv) with title (item 1 of argv)",
                      args=(titulo[:120], texto[:500]), tempo=5)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------------------ pastas
PASTAS = {"DOCUMENTS": "Documents", "DOWNLOAD": "Downloads", "PICTURES": "Pictures",
          "MUSIC": "Music", "VIDEOS": "Movies", "DESKTOP": "Desktop", "PUBLICSHARE": "Public"}


def pasta_usuario(chave: str):
    nome = PASTAS.get(chave.upper())
    if not nome:
        return None
    pasta = Path.home() / nome
    return pasta if pasta.is_dir() else None


def pasta_config(app: str) -> Path:
    return Path.home() / "Library" / "Application Support" / app


# ------------------------------------------------------------------ lixeira
# O Finder manda para a Lixeira de verdade (com "Pôr de Volta"). Ele não conta de onde veio
# cada item para outro programa, então o Atlas anota aqui: {original: caminho na Lixeira}.
ANOTACOES = Path.home() / ".atlas" / "lixeira_mac.json"


def _anotacoes() -> dict:
    try:
        return json.loads(ANOTACOES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _anotar(dados: dict):
    try:
        ANOTACOES.parent.mkdir(parents=True, exist_ok=True)
        ANOTACOES.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _mover_na_mao(caminho: Path) -> Path:
    """Sem o Finder (permissão negada): move para ~/.Trash com um nome que não repete."""
    lixeira = Path.home() / ".Trash"
    lixeira.mkdir(exist_ok=True)
    destino = lixeira / caminho.name
    n = 1
    while destino.exists():
        destino = lixeira / f"{caminho.stem} {time.strftime('%H.%M.%S')} {n}{caminho.suffix}"
        n += 1
    shutil.move(str(caminho), str(destino))
    return destino


def lixeira_mover(caminho: Path) -> bool:
    caminho = Path(caminho).absolute()
    if not caminho.exists() and not caminho.is_symlink():
        return False
    destino = ""
    try:
        r = osascript('tell application "Finder" to set t to delete (POSIX file (item 1 of argv))',
                      "return POSIX path of (t as alias)", args=(str(caminho),), tempo=15)
        if r.returncode == 0:
            destino = r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    if not destino:
        try:
            destino = str(_mover_na_mao(caminho))
        except OSError:
            return False
    dados = _anotacoes()
    dados[str(caminho)] = destino.rstrip("/")
    _anotar(dados)
    return True


def lixeira_restaurar(original: Path) -> str:
    original = Path(original).absolute()
    dados = _anotacoes()
    na_lixeira = dados.get(str(original))
    if not na_lixeira or not Path(na_lixeira).exists():
        return "nao_achei"
    if original.exists():
        return "falhou"
    try:
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(na_lixeira, str(original))
    except OSError:
        return "falhou"
    dados.pop(str(original), None)
    _anotar(dados)
    return "ok" if original.exists() else "falhou"


def lixeira_esvaziar(tempo: float = 60) -> bool:
    try:
        ok = osascript('tell application "Finder" to empty trash', tempo=tempo).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    if ok:
        _anotar({})
    return ok


# ------------------------------------------------------------------ processos
def nomear_processo(nome: str) -> None:
    try:
        import setproctitle
        setproctitle.setproctitle(nome)
    except ImportError:
        pass


def pids() -> list:
    return psutil.pids()


def processos_do_usuario():
    eu = os.getpid()
    meu_uid = os.getuid()
    for p in psutil.process_iter(["pid", "name", "exe", "uids"]):
        try:
            if p.info["pid"] == eu or (p.info["uids"] and p.info["uids"].real != meu_uid):
                continue
            yield p.info["pid"], (p.info["name"] or "")[:15], p.info["exe"] or ""
        except psutil.Error:
            continue


def linha_de_comando(pid: int) -> str:
    try:
        return " ".join(psutil.Process(int(pid)).cmdline())
    except (psutil.Error, ValueError):
        return ""


def pid_vivo(pid: int) -> bool:
    return psutil.pid_exists(int(pid))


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
    t = psutil.cpu_times()
    return sum(t), t.idle


def memoria_kb() -> tuple:
    m = psutil.virtual_memory()
    return m.total // 1024, m.available // 1024


def ligado_ha() -> float:
    return time.time() - psutil.boot_time()


def temperaturas() -> dict:
    # o macOS só mostra a temperatura com sudo (powermetrics): o Atlas não pede
    return {}


# ------------------------------------------------------------------ rede e microfone
def enderecos_ipv4() -> list:
    import socket
    return [a.address for lista in psutil.net_if_addrs().values() for a in lista
            if a.family == socket.AF_INET and a.address]


def microfone_em_uso() -> list:
    # o macOS mostra a bolinha laranja, mas não conta para outro programa quem é
    return []
