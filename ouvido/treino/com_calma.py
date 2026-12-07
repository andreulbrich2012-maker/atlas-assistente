"""Roda um comando pesado com calma: pausa quando o processador esquenta.

Uso: python com_calma.py <comando...>
A cada 3 s lê a temperatura do processador (x86_pkg_temp). Acima de QUENTE °C o comando
é congelado (SIGSTOP); quando esfria abaixo de FRIO °C, continua (SIGCONT).
Se o sensor sumir, por segurança, também congela.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

QUENTE = float(os.environ.get("ATLAS_QUENTE", 80))
FRIO = float(os.environ.get("ATLAS_FRIO", 68))


def sensor():
    for z in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
        if (z / "type").read_text().strip() == "x86_pkg_temp":
            return z / "temp"
    return None


def temperatura(arq):
    try:
        return int(arq.read_text()) / 1000
    except Exception:
        return 999.0


def main():
    arq = sensor()
    proc = subprocess.Popen(sys.argv[1:], start_new_session=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # encerrar o vigia encerra o treino
    pausado, pausas, ultimo_aviso = False, 0, 0.0
    try:
        while proc.poll() is None:
            t = temperatura(arq) if arq else 999.0
            if not pausado and t >= QUENTE:
                os.killpg(proc.pid, signal.SIGSTOP)
                pausado, pausas = True, pausas + 1
                print(f"[calma] {t:.0f} °C: treino pausado para esfriar", flush=True)
            elif pausado and t <= FRIO:
                os.killpg(proc.pid, signal.SIGCONT)
                pausado = False
                print(f"[calma] {t:.0f} °C: treino continua", flush=True)
            if time.time() - ultimo_aviso > 300:
                print(f"[calma] temperatura {t:.0f} °C, pausas até agora: {pausas}", flush=True)
                ultimo_aviso = time.time()
            time.sleep(3)
    except KeyboardInterrupt:
        pass
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGCONT)
            os.killpg(proc.pid, signal.SIGTERM)
    sys.exit(proc.returncode or 0)


if __name__ == "__main__":
    main()
