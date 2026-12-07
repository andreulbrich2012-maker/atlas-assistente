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


def _impressao(coisa) -> str:
    import hashlib
    import json
    return hashlib.sha1(json.dumps(coisa, sort_keys=True, ensure_ascii=False, default=str)
                        .encode()).hexdigest()[:8]


def _log_cache(resposta, sistema, ferramentas, mensagens):
    """Uma linha por chamada: quanto veio do cache e a impressão digital de cada parte do
    começo do pedido (se uma muda entre falas, o cache dali para frente se perde)."""
    u = getattr(resposta, "usage", None)
    if u is None:
        return
    try:
        blocos = sistema if isinstance(sistema, list) else [{"text": sistema}]
        import logging
        logging.getLogger("atlas.cache").info(
            "Haiku: entrada=%s lido=%s gravado=%s | ferramentas=%s(%d) sistema=%s msgs=%d",
            getattr(u, "input_tokens", 0), getattr(u, "cache_read_input_tokens", 0),
            getattr(u, "cache_creation_input_tokens", 0), _impressao(ferramentas),
            len(ferramentas or []), "/".join(_impressao(b.get("text", "")) for b in blocos),
            len(mensagens or []))
    except Exception:
        pass


def contar_gasto(resposta, modelo, onde):
    """Tokens desta chamada para gastos.json (respostas falsas dos testes não têm usage)."""
    if getattr(resposta, "usage", None) is None:
        return
    from gastos import contador
    contador.registrar_anthropic(resposta, modelo, onde)


# busca de ferramentas do servidor da Anthropic (o Haiku 5.5 aceita; sem cabeçalho beta)
BUSCA_FERRAMENTAS = {"type": "tool_search_tool_bm25_20251119", "name": "tool_search_tool_bm25"}


class ProvedorAnthropic(Provedor):
    id = "anthropic"

    def __init__(self, cliente=None, modelo: str = "claude-haiku-5-5"):
        if cliente is None:
            import anthropic
            cliente = anthropic.Anthropic(timeout=30, max_retries=2)
        self.cliente = cliente
        self.modelo = modelo

    def passo(self, sistema, mensagens, ferramentas, max_tokens):
        if any(f.get("defer_loading") for f in ferramentas or []):
            # as ferramentas adiadas (plugins) não vão no começo do pedido: a IA as procura
            ferramentas = list(ferramentas) + [BUSCA_FERRAMENTAS]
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
        _log_cache(final, sistema, ferramentas, mensagens)
        conteudo = [_bloco_para_dict(b) for b in final.content]
        parada = {"tool_use": "tool_use", "refusal": "refusal",
                  "pause_turn": "pause_turn"}.get(final.stop_reason, "fim")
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
