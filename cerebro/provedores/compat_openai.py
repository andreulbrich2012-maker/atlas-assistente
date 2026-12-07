"""IAs com API no formato da OpenAI (Chat Completions): GPT, Gemini e Llama/gpt-oss no Groq.

Fala direto por HTTP (httpx, que já vem com o SDK da Anthropic): nenhum pacote novo.

Conversões (o Atlas guarda tudo no formato da Anthropic, ver base.py):
  ferramenta  {"name", "description", "input_schema"}
           -> {"type": "function", "function": {"name", "description", "parameters"}}
  tool_use    -> mensagem do assistente com "tool_calls"
  tool_result -> mensagens {"role": "tool", "tool_call_id", "content"}

Cache: nenhuma dessas tem cache_control. A OpenAI, o Gemini e o Groq (gpt-oss) guardam
sozinhos o começo repetido do pedido; por isso a ordem é sempre a mesma (ferramentas em ordem
fixa, instruções fixas primeiro, a hora por último), e a OpenAI recebe um prompt_cache_key fixo.
A chave nunca vai para o log: só o nome do provedor e o status do erro.
"""
from __future__ import annotations

import json
import logging
import os

from cerebro.provedores.base import ErroProvedor, Passo, Provedor, texto_do_sistema

log = logging.getLogger("atlas.provedores")

# o Gemini recusa algumas palavras do JSON Schema; estas ele aceita
_SCHEMA_GEMINI = {"type", "description", "properties", "required", "items", "enum", "format",
                  "nullable", "minimum", "maximum", "anyOf", "minItems", "maxItems", "title"}


# ------------------------------------------------------------------ conversões
def _limpar_schema(schema, permitidas):
    if isinstance(schema, dict):
        saida = {}
        for k, v in schema.items():
            if k == "properties" and isinstance(v, dict):
                saida[k] = {nome: _limpar_schema(p, permitidas) for nome, p in v.items()}
            elif k in permitidas:
                saida[k] = _limpar_schema(v, permitidas)
        return saida
    if isinstance(schema, list):
        return [_limpar_schema(x, permitidas) for x in schema]
    return schema


def ferramentas_openai(ferramentas: list, permitidas=None) -> list:
    saida = []
    for f in ferramentas:
        params = f.get("input_schema") or {"type": "object", "properties": {}}
        if permitidas:
            params = _limpar_schema(params, permitidas)
        saida.append({"type": "function", "function": {
            "name": f["name"], "description": f.get("description", ""), "parameters": params}})
    return saida


def _texto_dos_blocos(blocos) -> str:
    partes = []
    for b in blocos:
        if isinstance(b, dict) and b.get("type") == "text":
            partes.append(b.get("text", ""))
        elif isinstance(b, str):
            partes.append(b)
    return "\n".join(p for p in partes if p)


def mensagens_openai(sistema, mensagens: list) -> list:
    """Sistema + histórico (formato Anthropic) -> mensagens do Chat Completions."""
    saida = []
    texto = texto_do_sistema(sistema)
    if texto:
        saida.append({"role": "system", "content": texto})
    for m in mensagens:
        papel, conteudo = m["role"], m["content"]
        if isinstance(conteudo, str):
            saida.append({"role": papel, "content": conteudo})
            continue
        if papel == "assistant":
            chamadas = [{"id": b["id"], "type": "function",
                         "function": {"name": b["name"],
                                      "arguments": json.dumps(b.get("input") or {},
                                                              ensure_ascii=False)}}
                        for b in conteudo if b.get("type") == "tool_use"]
            msg = {"role": "assistant", "content": _texto_dos_blocos(conteudo) or None}
            if chamadas:
                msg["tool_calls"] = chamadas
            saida.append(msg)
            continue
        # usuário: resultados de ferramenta viram mensagens "tool"; texto fica texto
        resultados = [b for b in conteudo if b.get("type") == "tool_result"]
        for b in resultados:
            c = b.get("content")
            saida.append({"role": "tool", "tool_call_id": b["tool_use_id"],
                          "content": c if isinstance(c, str) else _texto_dos_blocos(c or [])})
        texto = _texto_dos_blocos([b for b in conteudo if b.get("type") != "tool_result"])
        if texto:
            saida.append({"role": "user", "content": texto})
    return saida


def ler_sse(linhas):
    """Linhas de Server-Sent Events -> dicionários (para no [DONE])."""
    for linha in linhas:
        if isinstance(linha, bytes):
            linha = linha.decode("utf-8", "replace")
        linha = linha.strip()
        if not linha.startswith("data:"):
            continue
        dado = linha[5:].strip()
        if dado == "[DONE]":
            return
        try:
            d = json.loads(dado)
        except ValueError:
            continue
        if isinstance(d, dict):
            yield d


class Juntador:
    """Junta os pedaços do streaming (texto e tool_calls aos poucos) numa resposta inteira."""

    def __init__(self):
        self.texto = ""
        self.chamadas: dict[int, dict] = {}
        self.fim = None
        self.uso = None

    def colocar(self, evento: dict):
        """Devolve o texto novo deste evento ("" se não tiver)."""
        if evento.get("error"):
            erro = evento["error"]
            raise ErroProvedor(str(erro.get("message") if isinstance(erro, dict) else erro),
                               (erro.get("code") if isinstance(erro, dict)
                                and isinstance(erro.get("code"), int) else None), erro)
        if evento.get("usage"):
            self.uso = evento["usage"]
        novo = ""
        for escolha in evento.get("choices") or []:
            delta = escolha.get("delta") or {}
            if delta.get("content"):
                novo += delta["content"]
            for i, tc in enumerate(delta.get("tool_calls") or []):
                n = tc.get("index", i)
                atual = self.chamadas.setdefault(n, {"id": "", "nome": "", "args": ""})
                if tc.get("id"):
                    atual["id"] = tc["id"]
                f = tc.get("function") or {}
                if f.get("name"):
                    atual["nome"] += f["name"]
                if f.get("arguments"):
                    a = f["arguments"]
                    atual["args"] += a if isinstance(a, str) else json.dumps(a)
            if escolha.get("finish_reason"):
                self.fim = escolha["finish_reason"]
        self.texto += novo
        return novo

    def passo(self) -> Passo:
        conteudo = []
        if self.texto.strip():
            conteudo.append({"type": "text", "text": self.texto})
        for n in sorted(self.chamadas):
            c = self.chamadas[n]
            try:
                entrada = json.loads(c["args"]) if c["args"].strip() else {}
            except ValueError:
                entrada = {}
            if not isinstance(entrada, dict):
                entrada = {}
            conteudo.append({"type": "tool_use", "id": c["id"] or f"call_{n}",
                             "name": c["nome"], "input": entrada})
        if self.chamadas:
            parada = "tool_use"
        elif self.fim == "content_filter":
            parada = "refusal"
        else:
            parada = "fim"
        return Passo(conteudo, parada)


# ------------------------------------------------------------------ o provedor
class ProvedorCompativel(Provedor):
    """Uma IA de API compatível. id, url_base, variável da chave e modelo vêm do catálogo."""

    def __init__(self, id: str, url_base: str, nome_chave: str, modelo: str,
                 extra: dict | None = None, campo_max: str = "max_tokens",
                 schema_permitido=None, transporte=None, tempo: float = 30.0):
        self.id = id
        self.url_base = url_base.rstrip("/")
        self.nome_chave = nome_chave
        self.modelo = modelo
        self.extra = dict(extra or {})
        self.campo_max = campo_max
        self.schema_permitido = schema_permitido
        self.transporte = transporte              # httpx.MockTransport nos testes
        self.tempo = tempo
        self._http = None

    # ---------- HTTP
    def _chave(self) -> str:
        chave = os.environ.get(self.nome_chave, "").strip()
        if not chave:
            raise ErroProvedor(f"falta a chave {self.nome_chave}", 401)
        return chave

    def http(self):
        if self._http is None:
            import httpx
            self._http = httpx.Client(timeout=httpx.Timeout(self.tempo, connect=10.0),
                                      transport=self.transporte)
        return self._http

    def _cabecalhos(self) -> dict:
        return {"Authorization": f"Bearer {self._chave()}", "Content-Type": "application/json"}

    def corpo(self, sistema, mensagens, ferramentas, max_tokens, stream=True) -> dict:
        corpo = {"model": self.modelo, "messages": mensagens_openai(sistema, mensagens),
                 self.campo_max: max_tokens, "stream": stream}
        if ferramentas:
            corpo["tools"] = ferramentas_openai(ferramentas, self.schema_permitido)
        if stream:
            corpo["stream_options"] = {"include_usage": True}
        corpo.update(self.extra)
        return corpo

    @staticmethod
    def _erro(resp) -> ErroProvedor:
        try:
            corpo = resp.json()
        except Exception:
            corpo = None
        msg = ""
        if isinstance(corpo, list) and corpo:          # o Gemini às vezes manda uma lista
            corpo = corpo[0]
        if isinstance(corpo, dict):
            e = corpo.get("error")
            msg = e.get("message", "") if isinstance(e, dict) else str(e or "")
        return ErroProvedor(msg or f"HTTP {resp.status_code}", resp.status_code, corpo)

    # ---------- Provedor
    def passo(self, sistema, mensagens, ferramentas, max_tokens):
        corpo = self.corpo(sistema, mensagens, ferramentas, max_tokens)
        juntador = Juntador()
        with self.http().stream("POST", self.url_base + "/chat/completions",
                                headers=self._cabecalhos(), json=corpo) as resp:
            if resp.status_code >= 400:
                resp.read()
                raise self._erro(resp)
            for evento in ler_sse(resp.iter_lines()):
                novo = juntador.colocar(evento)
                if novo:
                    yield novo
        if juntador.uso:
            log.info("%s: %s tokens de entrada (%s do cache), %s de saída", self.id,
                     juntador.uso.get("prompt_tokens"),
                     (juntador.uso.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                     juntador.uso.get("completion_tokens"))
        return juntador.passo()

    def completar(self, sistema, texto, max_tokens=90, tempo=4.0):
        corpo = self.corpo(sistema, [{"role": "user", "content": texto}], [], max_tokens,
                           stream=False)
        resp = self.http().post(self.url_base + "/chat/completions", headers=self._cabecalhos(),
                                json=corpo, timeout=tempo)
        if resp.status_code >= 400:
            raise self._erro(resp)
        escolhas = resp.json().get("choices") or [{}]
        return (escolhas[0].get("message") or {}).get("content") or ""

    def testar_chave(self, valor: str) -> int:
        """Lista os modelos com a chave dada (não gasta nada). Devolve o status HTTP."""
        resp = self.http().get(self.url_base + "/models", timeout=15,
                               headers={"Authorization": f"Bearer {valor.strip()}"})
        return resp.status_code
