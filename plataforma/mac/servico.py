"""macOS: o Atlas como agente do launchd do usuário (o systemd --user do Mac).

O instalar_mac.sh grava ~/Library/LaunchAgents/com.atlas.Atlas.plist (liga ao entrar e
religa se cair). Ligar/desligar/reiniciar passam por este arquivo, que também roda solto:

    python plataforma/mac/servico.py ligar|desligar|reiniciar

(sem importar nada do Atlas, para funcionar de qualquer pasta)
"""
import os
import subprocess
import sys
from pathlib import Path

UNIDADE = "com.atlas.Atlas"          # Label do launchd
UNIDADE_ANTIGA = "com.atlas.Atlas"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{UNIDADE}.plist"


def _dominio() -> str:
    return f"gui/{os.getuid()}"


def _launchctl(*args, tempo: float = 8.0) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, timeout=tempo,
                          stdin=subprocess.DEVNULL)


def interpretar_print(texto: str) -> dict:
    """Saída de `launchctl print gui/<uid>/<label>` -> {"state": "running", "pid": "123"}."""
    achados = {}
    for linha in texto.splitlines():
        linha = linha.strip()
        for chave in ("state", "pid"):
            if linha.startswith(f"{chave} = ") and chave not in achados:
                achados[chave] = linha.split("=", 1)[1].strip()
    return achados


def _desativado(unidade: str) -> bool:
    try:
        r = _launchctl("print-disabled", _dominio())
    except (OSError, subprocess.SubprocessError):
        return False
    return f'"{unidade}" => disabled' in r.stdout or f'"{unidade}" => true' in r.stdout


def ler_props(unidade: str) -> dict:
    try:
        r = _launchctl("print", f"{_dominio()}/{unidade}")
    except (OSError, subprocess.SubprocessError):
        return {}
    carregado = r.returncode == 0
    info = interpretar_print(r.stdout) if carregado else {}
    ativo = info.get("state") == "running" and info.get("pid", "").isdigit()
    props = {"LoadState": "loaded" if carregado or PLIST.exists() else "not-found",
             "ActiveState": "active" if ativo else "inactive",
             "UnitFileState": "enabled" if PLIST.exists() and not _desativado(unidade)
             else "disabled"}
    if ativo:
        props["MainPID"] = info["pid"]
        try:
            import psutil
            p = psutil.Process(int(info["pid"]))
            mem = cpu = 0
            for q in [p] + p.children(recursive=True):
                try:
                    mem += q.memory_info().rss
                    t = q.cpu_times()
                    cpu += t.user + t.system
                except psutil.Error:
                    continue
            props.update(MemoryCurrent=str(mem), CPUUsageNSec=str(int(cpu * 1e9)))
        except Exception:          # noqa: BLE001
            pass
    return props


def comando(acao: str, unidade: str) -> list:
    if acao == "com_o_pc":
        return ["launchctl", "enable", f"{_dominio()}/{unidade}"]
    if acao == "sem_o_pc":
        return ["launchctl", "disable", f"{_dominio()}/{unidade}"]
    if acao not in ("ligar", "desligar", "reiniciar"):
        raise ValueError(acao)
    return [sys.executable, str(Path(__file__).resolve()), acao]


# ------------------------------------------------------------------ as ações
def _carregado() -> bool:
    return _launchctl("print", f"{_dominio()}/{UNIDADE}").returncode == 0


def ligar() -> int:
    if _carregado():
        return _launchctl("kickstart", f"{_dominio()}/{UNIDADE}").returncode
    if not PLIST.exists():
        print("Falta o", PLIST, "(rode o instalar_mac.sh)")
        return 1
    return _launchctl("bootstrap", _dominio(), str(PLIST)).returncode


def desligar() -> int:
    if not _carregado():
        return 0
    # bootout tira do launchd: sem isso o KeepAlive religaria na hora
    return _launchctl("bootout", f"{_dominio()}/{UNIDADE}", tempo=20).returncode


def reiniciar() -> int:
    if _carregado():
        return _launchctl("kickstart", "-k", f"{_dominio()}/{UNIDADE}", tempo=20).returncode
    return ligar()


def reiniciar_atlas() -> None:
    subprocess.Popen(comando("reiniciar", UNIDADE), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def main(argv: list) -> int:
    acoes = {"ligar": ligar, "desligar": desligar, "reiniciar": reiniciar}
    if not argv or argv[0] not in acoes:
        print("uso: python servico.py ligar|desligar|reiniciar")
        return 2
    return acoes[argv[0]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
