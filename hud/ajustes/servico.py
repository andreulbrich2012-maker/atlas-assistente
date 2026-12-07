"""O serviço do Atlas visto de fora, sem Qt: estado, ligar/desligar/reiniciar, ligar com o PC.

O serviço se chama app-com.atlas.Atlas.service (com o apelido atlas.service). O nome segue a
regra do systemd/XDG para apps (app-<id do .desktop>.service): é assim que o monitor
"Recursos" junta o python, a ilha, o Chrome do Atlas e o resto num app só, com o ícone.
Enquanto a troca não for aplicada (config/aplicar_app.sh), o antigo atlas.service continua
valendo e é ele que esta janela controla.

O estado de dentro (dormindo, ouvindo, pensando, falando) vem da última linha
"estado: X → Y" do ~/.atlas/logs/atlas.log. Nada aqui lê o .env.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ID_APP = "com.atlas.Atlas"
UNIDADE = f"app-{ID_APP}.service"
UNIDADE_ANTIGA = "atlas.service"
PROPRIEDADES = ("LoadState", "ActiveState", "SubState", "UnitFileState", "MainPID",
                "MemoryCurrent", "CPUUsageNSec", "ActiveEnterTimestamp")
_RE_ESTADO = re.compile(r"estado: \S+ → (\S+)")

TEXTO_ATIVO = {"active": "Ligado", "activating": "Ligando…", "deactivating": "Desligando…",
               "reloading": "Reiniciando…", "inactive": "Desligado", "failed": "Caiu"}
TEXTO_DENTRO = {"dormindo": "dormindo", "ouvindo": "ouvindo", "pensando": "pensando",
                "falando": "falando"}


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


def unidade_atual() -> str:
    """O serviço novo se já foi instalado; senão o antigo atlas.service."""
    if ler_props(UNIDADE).get("LoadState") == "loaded":
        return UNIDADE
    return UNIDADE_ANTIGA


def estado_dentro(log: Path | None = None, ler_bytes: int = 64_000) -> str | None:
    """Último estado do núcleo no log (dormindo, ouvindo...), ou None se não achar."""
    if log is None:
        from config import ajustes
        log = Path(ajustes.DADOS) / "logs" / "atlas.log"
    try:
        with open(log, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - ler_bytes))
            fim = f.read().decode("utf-8", errors="ignore")
    except OSError:
        return None
    achados = _RE_ESTADO.findall(fim)
    return achados[-1] if achados else None


def _numero(v: str | None) -> int | None:
    try:
        n = int(v or "")
    except ValueError:
        return None
    return None if n < 0 or n >= 2 ** 63 else n      # "[not set]" / UINT64_MAX = sem dado


def resumo(props: dict, dentro: str | None) -> dict:
    """Junta tudo em textos prontos para a janela."""
    ativo = props.get("ActiveState", "")
    ligado = ativo == "active"
    texto = TEXTO_ATIVO.get(ativo, "Não instalado" if props.get("LoadState") == "not-found"
                            else "Sem resposta")
    if ligado and dentro in TEXTO_DENTRO:
        texto += f" · {TEXTO_DENTRO[dentro]}"
    mem = _numero(props.get("MemoryCurrent"))
    cpu = _numero(props.get("CPUUsageNSec"))
    return {
        "ligado": ligado,
        "ativo": ativo,
        "texto": texto,
        "dentro": dentro if ligado else None,
        "com_o_pc": props.get("UnitFileState") in ("enabled", "enabled-runtime", "alias"),
        "memoria": f"{mem / 2 ** 20:.0f} MB" if ligado and mem is not None else "—",
        "cpu": f"{cpu / 1e9:.0f} s" if ligado and cpu is not None else "—",
    }


def ler_estado() -> dict:
    unidade = unidade_atual()
    r = resumo(ler_props(unidade), estado_dentro())
    r["unidade"] = unidade
    return r


def comando(acao: str, unidade: str | None = None) -> list[str]:
    """Linha de comando para ligar/desligar/reiniciar ou ligar com o PC (sim/não)."""
    unidade = unidade or unidade_atual()
    acoes = {"ligar": ["start"], "desligar": ["stop"], "reiniciar": ["restart"],
             "com_o_pc": ["enable"], "sem_o_pc": ["disable"]}
    if acao not in acoes:
        raise ValueError(acao)
    return ["systemctl", "--user", *acoes[acao], unidade]
