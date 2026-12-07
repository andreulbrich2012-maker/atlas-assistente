"""macOS: Chrome em /Applications, gateway com nice e vigia em shell (com o stat do BSD)."""
import os
import signal
import subprocess
from pathlib import Path

# igual ao do Linux, só que `stat -f %m` (BSD) no lugar de `stat -c %Y` (GNU)
_VIGIA = r'''
G="$1"; D="$2"; F="$3"; L="$4"; M="$5"; P="$6"
while kill -0 "$G" 2>/dev/null; do
  sleep 20
  agora=$(date +%s); uso=$(stat -f %m "$F" 2>/dev/null || echo 0)
  A=$(cat "$D" 2>/dev/null || echo 0)
  if ! kill -0 "$A" 2>/dev/null || [ $((agora - uso)) -gt "$L" ]; then
    kill -TERM -"$G" 2>/dev/null
    sleep 15; kill -KILL -"$G" 2>/dev/null
    break
  fi
done
if [ "$(cat "$M" 2>/dev/null)" != "visivel" ] && [ -n "$P" ]; then
  pkill -TERM -f -- "--user-data-dir=$P --no-first-run" 2>/dev/null
fi
'''


def caminho_chrome() -> str:
    for app in (Path("/Applications"), Path.home() / "Applications"):
        exe = app / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome"
        if exe.exists():
            return str(exe)
    return "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def sistema_no_agente() -> str:
    return "Macintosh; Intel Mac OS X 10_15_7"     # o Chrome escreve sempre isso, até no M1


def caminhos_openclaw() -> list:
    from glob import glob
    candidatos = sorted(glob(str(Path.home() / ".nvm/versions/node/*/bin/openclaw")))
    return candidatos + ["/opt/homebrew/bin/openclaw", "/usr/local/bin/openclaw",
                         str(Path.home() / ".local/bin/openclaw")]


def subir_gateway(cmd: list, env: dict, cwd: Path, saida):
    return subprocess.Popen(
        ["nice", "-n", "10", *cmd], stdin=subprocess.DEVNULL,
        stdout=saida, stderr=subprocess.STDOUT, start_new_session=True,
        close_fds=True, env=env, cwd=str(cwd))


def subir_vigia_gateway(pid, dono, ultimo_uso, limite_s, modo, perfil) -> None:
    subprocess.Popen(
        ["sh", "-c", _VIGIA, "vigia", str(pid), str(dono),
         str(ultimo_uso), str(int(limite_s)), str(modo), str(perfil)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True, close_fds=True)


def descer_gateway(pid: int) -> None:
    try:
        os.killpg(int(pid), signal.SIGTERM)   # o vigia sai sozinho depois
    except (OSError, ValueError):
        pass
