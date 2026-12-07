"""Contrato das ferramentas do Atlas — o formato que TODAS as partes seguem.

Regra de ouro (doc "Atlas — Plano completo"): a IA decide, o executor faz.
O Haiku só escolhe uma ferramenta desta lista; o executor confere o nível de permissão,
executa, verifica se deu certo e grava na auditoria. Nunca há comando livre no terminal.

Cada módulo de ferramentas (executor/ferramentas/*.py, tempo/, memoria/, hud/ ...) expõe
uma lista FERRAMENTAS com objetos Ferramenta. O registro junta todas e as entrega ao Haiku
no formato de "tools" da API da Anthropic.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional


class Nivel(str, Enum):
    LIVRE = "livre"          # executa direto (ver hora, CPU, abrir app, volume, timer)
    AVISA = "avisa"          # executa e fala o que fez; dá para desfazer (mover/renomear arquivo, fechar janela)
    CONFIRMA = "confirma"    # pergunta "posso?" e espera o sim (desligar PC, enviar mensagem, Lixeira)
    PROIBIDO = "proibido"    # nunca executa (apagar de vez, pagar, digitar senha, comando livre)


@dataclass
class Resultado:
    ok: bool                              # a ação deu certo?
    mensagem: str                         # curta, em português, para o Haiku resumir em voz
    dados: Any = None                     # qualquer dado extra (JSON-serializável)
    verificado: bool = False              # o executor conferiu depois que deu certo?
    desfazer: Optional[Callable[[], "Resultado"]] = None   # para o nível AVISA


@dataclass
class Ferramenta:
    nome: str                             # snake_case em português: "mudar_volume"
    descricao: str                        # para o Haiku: quando usar, em uma ou duas frases
    parametros: dict                      # JSON Schema (type: object, properties, required)
    nivel: Nivel
    funcao: Callable[..., Resultado]      # recebe os parâmetros como kwargs
    verificar: Optional[Callable[..., bool]] = None   # recebe os mesmos kwargs + resultado=Resultado
    tempo_maximo: float = 10.0            # segundos
    tags: list = field(default_factory=list)
    # ferramenta de plugin não essencial: a IA não a vê de cara, procura quando precisar
    # (busca de ferramentas da API). Economiza: não vai em toda fala.
    adiada: bool = False
    # opcional: devolve True quando, AGORA, a ação precisa do sim (ex.: uma opção do plugin
    # "perguntar antes de enviar" ligada). Vale como CONFIRMA só nessas horas.
    pedir_sim: Optional[Callable[[], bool]] = None

    def precisa_sim(self) -> bool:
        if self.nivel == Nivel.CONFIRMA:
            return True
        if self.pedir_sim is None:
            return False
        try:
            return bool(self.pedir_sim())
        except Exception:                     # noqa: BLE001 — na dúvida, pergunta
            return True

    def para_api(self) -> dict:
        """Formato de tool da API da Anthropic."""
        api = {"name": self.nome, "description": self.descricao, "input_schema": self.parametros}
        if self.adiada:
            api["defer_loading"] = True
        return api
