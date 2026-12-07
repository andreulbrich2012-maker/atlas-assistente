"""Windows: o Atlas como "serviço" do usuário.

Ligar com o PC = tarefa "Atlas" no Agendador de Tarefas (gatilho: ao entrar no Windows),
criada pelo instalar.ps1. Ligar/desligar/reiniciar = este módulo, que acha o processo do
Atlas (python ... -m nucleo.atlas) pelo psutil:

    pythonw -m plataforma.windows.servico ligar|desligar|reiniciar
"""
import subprocess
import sys
import time
from pathlib import Path

import psutil

from plataforma.windows.sistema import DESTACADO, SEM_JANELA, powershell

UNIDADE = "Atlas"                 # nome da tarefa no Agendador
UNIDADE_ANTIGA = "Atlas"
MARCA = "nucleo.atlas"            # o que identifica o processo do Atlas na linha de comando


def _raiz() -> Path:
    return Path(__file__).resolve().parents[2]


def _python_sem_janela() -> str:
    raiz = _raiz()
    for candidato in (raiz / ".venv" / "Scripts" / "pythonw.exe",
                      Path(sys.executable).with_name("pythonw.exe")):
        if candidato.exists():
            return str(candidato)
    return sys.executable


def processos_atlas() -> list:
    achados = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmd = p.info.get("cmdline") or []
            if MARCA in cmd and p.pid != psutil.Process().pid:
                achados.append(p)
        except psutil.Error:
            continue
    return achados


def _estado_tarefa(unidade: str) -> str:
    """"Ready", "Running", "Disabled"... ou "" se a tarefa não existe."""
    try:
        r = powershell("(Get-ScheduledTask -TaskName $env:ATLAS_TAREFA -ErrorAction Stop).State",
                       8, {"ATLAS_TAREFA": unidade})
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def ler_props(unidade: str) -> dict:
    tarefa = _estado_tarefa(unidade)
    procs = processos_atlas()
    props = {"LoadState": "loaded" if tarefa else "not-found",
             "ActiveState": "active" if procs else "inactive",
             "UnitFileState": "disabled" if tarefa in ("", "Disabled") else "enabled"}
    if procs:
        mem = cpu = 0
        for p in procs:
            try:
                familia = [p] + p.children(recursive=True)
            except psutil.Error:
                familia = [p]
            for q in familia:
                try:
                    mem += q.memory_info().rss
                    t = q.cpu_times()
                    cpu += t.user + t.system
                except psutil.Error:
                    continue
        props.update(MainPID=str(procs[0].pid), MemoryCurrent=str(mem),
                     CPUUsageNSec=str(int(cpu * 1e9)))
    return props


def comando(acao: str, unidade: str) -> list:
    if acao in ("com_o_pc", "sem_o_pc"):
        return ["schtasks.exe", "/Change", "/TN", unidade,
                "/ENABLE" if acao == "com_o_pc" else "/DISABLE"]
    if acao not in ("ligar", "desligar", "reiniciar"):
        raise ValueError(acao)
    return [_python_sem_janela(), "-m", "plataforma.windows.servico", acao]


# ------------------------------------------------------------------ as ações
def ligar():
    if processos_atlas():
        return
    subprocess.Popen([_python_sem_janela(), "-m", MARCA], cwd=str(_raiz()),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=DESTACADO | SEM_JANELA,
                     close_fds=True)


def desligar(esperar: float = 8.0):
    procs = processos_atlas()
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _vivos, restantes = psutil.wait_procs(procs, timeout=esperar)
    for p in restantes:
        try:
            p.kill()
        except psutil.Error:
            pass


def reiniciar_atlas() -> None:
    subprocess.Popen(comando("reiniciar", UNIDADE), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=DESTACADO | SEM_JANELA, close_fds=True, cwd=str(_raiz()))


def main(argv: list) -> int:
    acao = argv[0] if argv else ""
    if acao == "ligar":
        ligar()
    elif acao == "desligar":
        desligar()
    elif acao == "reiniciar":
        desligar()
        time.sleep(0.5)
        ligar()
    else:
        print("uso: python -m plataforma.windows.servico ligar|desligar|reiniciar")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
