"""Linux: serviço do systemd do usuário."""
import subprocess

UNIDADE = "app-com.atlas.Atlas.service"
UNIDADE_ANTIGA = "atlas.service"
PROPRIEDADES = ("LoadState", "ActiveState", "SubState", "UnitFileState", "MainPID",
                "MemoryCurrent", "CPUUsageNSec", "ActiveEnterTimestamp")


def _systemctl(*args, tempo: float = 5.0) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True,
                          timeout=tempo, stdin=subprocess.DEVNULL)


def interpretar_show(texto: str) -> dict:
    """Saída de `systemctl show -p A -p B` (linhas A=valor) em dict."""
    props = {}
    for linha in texto.splitlines():
        if "=" in linha:
            k, v = linha.split("=", 1)
            props[k.strip()] = v.strip()
    return props


def ler_props(unidade: str) -> dict:
    try:
        r = _systemctl("show", unidade, *[f"-p{p}" for p in PROPRIEDADES])
    except (OSError, subprocess.SubprocessError):
        return {}
    return interpretar_show(r.stdout)


def comando(acao: str, unidade: str) -> list:
    acoes = {"ligar": ["start"], "desligar": ["stop"], "reiniciar": ["restart"],
             "com_o_pc": ["enable"], "sem_o_pc": ["disable"]}
    if acao not in acoes:
        raise ValueError(acao)
    return ["systemctl", "--user", *acoes[acao], unidade]


def reiniciar_atlas() -> None:
    subprocess.Popen(["systemctl", "--user", "restart", UNIDADE],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
