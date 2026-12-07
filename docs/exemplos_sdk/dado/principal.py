# SPDX-License-Identifier: MIT
"""Plugin de exemplo: rolar dados ("Atlas, rola dois dados de vinte").

Mostra o resultado na ilha e guarda a última jogada na pasta de dados do plugin.
"""
import json
import random

from atlas_sdk import Plugin, Resultado

plugin = Plugin()


@plugin.ferramenta(
    descricao="Rola dados. Use quando pedirem para jogar um dado, tirar a sorte ou rolar d20.",
    parametros={
        "quantidade": {"type": "integer", "minimum": 1, "maximum": 10,
                       "description": "quantos dados (padrão 1)"},
        "lados": {"type": "integer", "minimum": 2, "maximum": 100,
                  "description": "lados de cada dado (padrão 6)"},
    })
def rolar_dado(quantidade: int = 1, lados: int = 6) -> Resultado:
    valores = [random.randint(1, lados) for _ in range(quantidade)]
    total = sum(valores)
    (plugin.pasta / "ultima.json").write_text(
        json.dumps({"lados": lados, "valores": valores}), encoding="utf-8")
    plugin.mostrar("🎲 " + " + ".join(map(str, valores)) + (f" = {total}" if quantidade > 1 else ""))
    if quantidade == 1:
        return Resultado(True, f"Deu {total}.", dados={"valores": valores})
    return Resultado(True, f"Deu {', '.join(map(str, valores))}. Total {total}.",
                     dados={"valores": valores, "total": total})


@plugin.ferramenta(descricao="Diz qual foi a última rolagem de dado.")
def ultima_rolagem() -> Resultado:
    try:
        u = json.loads((plugin.pasta / "ultima.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Resultado(False, "Ainda não rolei nenhum dado.")
    return Resultado(True, f"Foi {', '.join(map(str, u['valores']))} num dado de {u['lados']}.")
