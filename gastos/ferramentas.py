"""Ferramenta "quanto_gastei" para o Haiku (LIVRE). Só quando o usuário perguntar."""
from executor.contrato import Ferramenta, Nivel, Resultado
from gastos import contador


def quanto_gastei(periodo: str = "hoje") -> Resultado:
    contador.contar_claude_code()          # sessões do Claude Code que terminaram há pouco
    frase, r = contador.frase_periodo(periodo)
    limite = contador.painel().get("limite")
    if limite:
        frase += f" O limite do mês é {contador.dinheiro(limite)}."
    return Resultado(True, frase, dados={
        "usd": round(r["usd"], 4),
        "por_categoria": {k: round(v, 4) for k, v in r["por_categoria"].items()},
        "tokens_entrada": r["haiku"].get("entrada", 0),
        "tokens_saida": r["haiku"].get("saida", 0),
        "minutos_ouvidos": round(r["groq"].get("segundos", 0) / 60, 1),
        "caracteres_falados": r["tts"].get("caracteres", 0)}, verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="quanto_gastei",
        descricao="Só quando o usuário perguntar quanto o Atlas está gastando (Haiku, Groq, Claude "
                  "Code). Responda curto, em dólares. Nunca comente gastos por conta própria.",
        parametros={"type": "object", "properties": {
            "periodo": {"type": "string",
                        "enum": ["hoje", "ontem", "semana", "mes", "mes_passado", "total"],
                        "description": "Período perguntado (padrão: hoje)."}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=quanto_gastei, tempo_maximo=8, tags=["sistema"]),
]
