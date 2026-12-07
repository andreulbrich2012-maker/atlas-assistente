"""Interface: o que muda entre os sistemas no Chrome do Atlas e no gateway do OpenClaw
(executor/ferramentas/navegador.py)."""
from pathlib import Path

from plataforma import implementacao

_m = implementacao("navegador")


def caminho_chrome() -> str:
    """Onde está o Google Chrome (pode não existir: quem chama confere)."""
    return _m.caminho_chrome()


def sistema_no_agente() -> str:
    """O pedaço do User-Agent que diz o sistema ("X11; Linux x86_64")."""
    return _m.sistema_no_agente()


def caminhos_openclaw() -> list:
    """Lugares onde o openclaw costuma ficar quando não está no PATH."""
    return _m.caminhos_openclaw()


def subir_gateway(cmd: list, env: dict, cwd: Path, saida):
    """Sobe o gateway com prioridade baixa, destacado do Atlas, num grupo de processos
    próprio (para descer tudo junto). Devolve o Popen."""
    return _m.subir_gateway(cmd, env, cwd, saida)


def subir_vigia_gateway(pid: int, dono: Path, ultimo_uso: Path, limite_s: int, modo: Path,
                        perfil: Path) -> None:
    """Processo à parte que desce o gateway quando ele fica parado por mais de limite_s, ou
    quando o Atlas dono (pid em `dono`) some; e aí fecha o Chrome escondido (modo != visivel)."""
    _m.subir_vigia_gateway(pid, dono, ultimo_uso, limite_s, modo, perfil)


def descer_gateway(pid: int) -> None:
    """Desce o gateway e os filhos dele."""
    _m.descer_gateway(pid)
