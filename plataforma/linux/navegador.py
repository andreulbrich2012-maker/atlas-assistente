"""Linux: Chrome em /usr/bin, gateway com nice e vigia em shell (sh)."""
import os
import signal
import subprocess
from pathlib import Path

_VIGIA = r'''
G="$1"; D="$2"; F="$3"; L="$4"; M="$5"; P="$6"
while kill -0 "$G" 2>/dev/null; do
  sleep 20
  agora=$(date +%s); uso=$(stat -c %Y "$F" 2>/dev/null || echo 0)
  A=$(cat "$D" 2>/dev/null || echo 0)
  if ! kill -0 "$A" 2>/dev/null || [ $((agora - uso)) -gt "$L" ]; then
    kill -TERM -"$G" 2>/dev/null
    sleep 15; kill -KILL -"$G" 2>/dev/null
    break
  fi
done
# o gateway desceu (parado, o Atlas fechou ou ele caiu): o Chrome escondido fecha junto
# (ninguém vê, só gasta memória); o com janela fica
if [ "$(cat "$M" 2>/dev/null)" != "visivel" ] && [ -n "$P" ]; then
  pkill -TERM -f -- "--user-data-dir=$P --no-first-run" 2>/dev/null
fi
'''


def caminho_chrome() -> str:
    return "/usr/bin/google-chrome"


def sistema_no_agente() -> str:
    return "X11; Linux x86_64"


def caminhos_openclaw() -> list:
    # o atlas.service pode não ter o nvm no PATH
    from glob import glob
    candidatos = sorted(glob(str(Path.home() / ".nvm/versions/node/*/bin/openclaw")))
    return candidatos + [str(Path.home() / ".local/bin/openclaw")]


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
