"""De onde vem o cérebro do Atlas: o catálogo das IAs e quem paga cada uma.

Com chave (a pessoa paga a empresa da IA direto, pela API):
  anthropic   Claude Haiku (o padrão)                      cache explícito (cache_control)
  openai      GPT                                         cache automático + prompt_cache_key
  gemini      Gemini Flash-Lite (API compatível do Google) cache automático; tem plano grátis
  groq        gpt-oss (ou Llama) no Groq                   cache automático no gpt-oss; tem plano grátis

Com assinatura (não paga nada a mais; conta no limite da assinatura), pelo CLI da empresa,
com as ferramentas do PC por MCP (cerebro/mcp_ponte.py):
  claude      Claude Code no Haiku   (cerebro/claude_code.py)
  chatgpt     Codex CLI              (cerebro/codex.py)

Os modelos (conferidos em 06/12/2026 nas páginas oficiais) ficam em config/ajustes.py
(MODELOS_CEREBRO) para trocar fácil quando as empresas lançarem outros.
"""
from __future__ import annotations

from dataclasses import dataclass

from config import ajustes


@dataclass(frozen=True)
class InfoCerebro:
    id: str
    nome: str                # o que aparece na tela
    empresa: str
    chave: str               # variável do .env
    url_base: str            # "" = SDK próprio (Anthropic)
    link_chave: str
    quem_paga: str           # frase curta para a tela
    dica_chave: str          # placeholder do campo
    a: str = "a"             # artigo: "a OpenAI", "o Google"


CEREBROS = {
    "anthropic": InfoCerebro(
        "anthropic", "Claude (Anthropic)", "Anthropic", "ANTHROPIC_API_KEY", "",
        "https://console.anthropic.com/settings/keys",
        "Você paga o uso da API direto para a Anthropic (uns R$ 0,01 por fala).", "sk-ant-…"),
    "openai": InfoCerebro(
        "openai", "GPT (OpenAI)", "OpenAI", "OPENAI_API_KEY", "https://api.openai.com/v1",
        "https://platform.openai.com/api-keys",
        "Você paga o uso da API direto para a OpenAI, com crédito na sua conta de lá.", "sk-…"),
    "gemini": InfoCerebro(
        "gemini", "Gemini (Google)", "Google", "GEMINI_API_KEY",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "https://aistudio.google.com/apikey",
        "O Google tem plano grátis (ele usa as conversas para melhorar a IA). Passando dele, "
        "você paga o Google direto.", "AIza…", "o"),
    "groq": InfoCerebro(
        "groq", "Groq (gpt-oss)", "Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1",
        "https://console.groq.com/keys",
        "O Groq tem plano grátis com limite por minuto. Passando dele, você paga o Groq direto. "
        "É a mesma chave de ouvir.", "gsk_…", "o"),
}

ASSINATURAS = {
    "claude": ("Claude (Pro ou Max)", "Claude Code no Haiku. Conta no limite da sua assinatura."),
    "chatgpt": ("ChatGPT (Plus ou Pro)", "Codex CLI da OpenAI. Conta no limite da sua assinatura."),
}

PADRAO = "anthropic"


def modelo(id: str) -> str:
    return ajustes.MODELOS_CEREBRO.get(id) or ajustes.MODELOS_CEREBRO[PADRAO]


def criar(id: str, cliente=None, modelo_: str | None = None, transporte=None):
    """O provedor pronto para conversar (cliente/transporte falsos nos testes)."""
    from cerebro.provedores.anthropic_api import ProvedorAnthropic
    from cerebro.provedores.compat_openai import _SCHEMA_GEMINI, ProvedorCompativel
    if id not in CEREBROS:
        id = PADRAO
    m = modelo_ or modelo(id)
    if id == "anthropic":
        return ProvedorAnthropic(cliente, m)
    info = CEREBROS[id]
    extra, campo_max, schema = {}, "max_tokens", None
    if id == "openai":
        # o GPT só usa ferramentas no Chat Completions com o raciocínio desligado;
        # a chave fixa ajuda a OpenAI a mandar o pedido para a máquina que tem o cache
        extra = {"reasoning_effort": "none", "prompt_cache_key": "atlas-conversa"}
        campo_max = "max_completion_tokens"
    elif id == "groq":
        campo_max = "max_completion_tokens"
    elif id == "gemini":
        schema = _SCHEMA_GEMINI
    return ProvedorCompativel(id, info.url_base, info.chave, m, extra=extra,
                              campo_max=campo_max, schema_permitido=schema,
                              transporte=transporte)


def testar_chave(id: str, valor: str, transporte=None) -> tuple[bool, str]:
    """Confere a chave sem gastar nada (lista os modelos). Nunca devolve nem loga a chave."""
    info = CEREBROS[id]
    o, de = info.a, ("da " if info.a == "a" else "do ") + info.empresa
    O = o.upper()
    if id == "anthropic":
        from config import primeiro_uso
        return primeiro_uso.testar_anthropic(valor)
    try:
        status = criar(id, transporte=transporte).testar_chave(valor)
    except Exception as e:                           # noqa: BLE001
        nome = type(e).__name__.lower()
        if "connect" in nome or "timeout" in nome:
            return False, f"Sem internet para falar com {o} {info.empresa}."
        return False, f"Não deu para testar a chave {de} agora ({type(e).__name__})."
    if status == 200:
        return True, f"Chave {de} funcionando."
    if status in (400, 401, 403):
        return False, f"{O} {info.empresa} recusou essa chave. Confira se copiou ela inteira."
    if status == 429:
        return False, f"{O} {info.empresa} disse que a conta passou do limite agora. Tente daqui a pouco."
    return False, f"{O} {info.empresa} respondeu com erro ({status}). Tente de novo daqui a pouco."
