"""Interface: o Atlas como serviço (ligar, desligar, reiniciar, ligar junto com o PC).

  Linux:   serviço do systemd do usuário (app-com.atlas.Atlas.service ou atlas.service).
  Windows: tarefa "Atlas" no Agendador de Tarefas (ao entrar no Windows); ligar/desligar
           pelo plataforma.windows.servico, que acha o processo do Atlas.

ler_props devolve sempre as propriedades com os nomes do systemd (LoadState, ActiveState,
UnitFileState, MainPID, MemoryCurrent, CPUUsageNSec), para a janela de Ajustes não precisar
saber em que sistema está.
"""
from plataforma import implementacao

_m = implementacao("servico")

ID_APP = "com.atlas.Atlas"
UNIDADE = _m.UNIDADE
UNIDADE_ANTIGA = _m.UNIDADE_ANTIGA


def ler_props(unidade: str) -> dict:
    return _m.ler_props(unidade)


def unidade_atual() -> str:
    """O serviço novo se já foi instalado; senão o antigo."""
    if ler_props(UNIDADE).get("LoadState") == "loaded":
        return UNIDADE
    return UNIDADE_ANTIGA


def comando(acao: str, unidade: str | None = None) -> list:
    """Linha de comando para "ligar", "desligar", "reiniciar", "com_o_pc" ou "sem_o_pc"."""
    return _m.comando(acao, unidade or unidade_atual())


def reiniciar_atlas() -> None:
    """Liga (ou reinicia, para valer o que mudou) o Atlas, sem esperar."""
    _m.reiniciar_atlas()
