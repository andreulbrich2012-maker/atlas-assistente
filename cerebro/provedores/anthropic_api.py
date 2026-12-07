"""Claude pela API da Anthropic (o padrão: Haiku), com o cache explícito dela.

O cache: ferramentas e instruções fixas vêm marcadas com cache_control (1 h) pelo
sistema_em_partes(); o fim da conversa também, para as voltas de ferramenta da mesma fala
relerem do cache (a 10% do preço).
"""
from __future__ import annotations

from cerebro.provedores.base import Passo, Provedor


def _bloco_para_dict(bloco) -> dict:
    """Bloco da resposta (objeto do SDK) -> dict para mandar de volta no histórico."""
    tipo = getattr(bloco, "type", None)
    if tipo == "text":
        return {"type": "text", "text": bloco.text}
    if tipo == "tool_use":
        return {"type": "tool_use", "id": bloco.id, "name": bloco.name, "input": bloco.input}
    if hasattr(bloco, "model_dump"):
        return bloco.model_dump(exclude_none=True)
    return dict(bloco)


def contar_gasto(resposta, modelo, onde):
    """Tokens desta chamada para gastos.json (respostas falsas dos testes não têm usage)."""
    if getattr(resposta, "usage", None) is None:
        return
    from gastos import contador
    contador.registrar_anthropic(resposta, modelo, onde)


class ProvedorAnthropic(Provedor):
    id = "anthropic"

    def __init__(self, cliente=None, modelo: str = "claude-haiku-5-5"):
        if cliente is None:
            import anthropic
            cliente = anthropic.Anthropic(timeout=30, max_retries=2)
        self.cliente = cliente
        self.modelo = modelo

    def passo(self, sistema, mensagens, ferramentas, max_tokens):
        with self.cliente.messages.stream(
            model=self.modelo,
            max_tokens=max_tokens,
            # conversa de voz: sem raciocínio longo, a primeira frase sai mais rápido
            thinking={"type": "disabled"},
            system=sistema,
            messages=mensagens,
            tools=ferramentas,
            # e o fim da conversa também: as voltas de ferramenta desta fala releem do cache
            cache_control={"type": "ephemeral"},
        ) as fluxo:
            for pedaco in fluxo.text_stream:
                yield pedaco
            final = fluxo.get_final_message()
        contar_gasto(final, self.modelo, "conversa")
        conteudo = [_bloco_para_dict(b) for b in final.content]
        parada = {"tool_use": "tool_use", "refusal": "refusal"}.get(final.stop_reason, "fim")
        return Passo(conteudo, parada)

    def completar(self, sistema, texto, max_tokens=90, tempo=4.0):
        cliente = self.cliente
        if hasattr(cliente, "with_options"):
            cliente = cliente.with_options(timeout=tempo, max_retries=0)
        resposta = cliente.messages.create(
            model=self.modelo, max_tokens=max_tokens, thinking={"type": "disabled"},
            system=sistema, messages=[{"role": "user", "content": texto}])
        contar_gasto(resposta, self.modelo, "xadrez")
        return " ".join(getattr(b, "text", "") for b in resposta.content
                        if getattr(b, "type", "") == "text")
