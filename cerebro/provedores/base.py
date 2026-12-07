"""O que todo provedor de cérebro faz, e o formato que o Atlas guarda por dentro.

O histórico do Atlas fica sempre no formato da API da Anthropic (é o que já existia):
  {"role": "user", "content": "texto"}
  {"role": "assistant", "content": [{"type": "text", ...}, {"type": "tool_use", "id", "name", "input"}]}
  {"role": "user", "content": [{"type": "tool_result", "tool_use_id", "content", "is_error"}]}

Cada provedor converte isso (e as ferramentas do Registro) para o formato dele na hora de
mandar, e devolve a resposta de novo neste formato. Assim o laço de ferramentas
(cerebro/ferramentas_haiku.py) é um só para todas as IAs.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Passo:
    """O fim de uma ida à IA: os blocos da resposta (formato Anthropic) e por que parou.

    parada: "tool_use" (pediu ferramentas), "refusal" (recusou) ou "fim".
    """
    conteudo: list = field(default_factory=list)
    parada: str = "fim"


class ErroProvedor(RuntimeError):
    """Erro de uma API que não é a da Anthropic (status_code como no SDK dela)."""

    def __init__(self, mensagem: str, status_code: int | None = None, body=None):
        super().__init__(mensagem)
        self.message = mensagem
        self.status_code = status_code
        self.body = body


class Provedor:
    """Um jeito de o Atlas pensar com ferramentas."""

    id = "?"
    modelo = ""

    def passo(self, sistema, mensagens: list, ferramentas: list, max_tokens: int):
        """Gerador: solta os pedaços de texto conforme chegam e, no fim, devolve um Passo
        (pegue com `resultado = yield from provedor.passo(...)`).

        sistema: texto ou blocos [{"type": "text", "text", "cache_control"?}]
        ferramentas: as do Registro.para_api() (formato Anthropic)
        """
        raise NotImplementedError
        yield ""                                   # pragma: no cover (é um gerador)

    def completar(self, sistema: str, texto: str, max_tokens: int = 90,
                  tempo: float = 4.0) -> str:
        """Pedido curto, sem histórico nem ferramentas (comentário de xadrez)."""
        raise NotImplementedError


def texto_do_sistema(sistema) -> str:
    if isinstance(sistema, str):
        return sistema
    return "\n\n".join(b.get("text", "") for b in sistema if b.get("text"))
