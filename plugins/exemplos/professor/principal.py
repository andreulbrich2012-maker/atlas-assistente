# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Professor particular.

- O jeito de explicar (simples, do tamanho do ano escolar, com exemplo do dia a dia) entra no
  prompt do Haiku por um filtro "prompt" curto.
- Contas e equações NUNCA são feitas de cabeça pelo Haiku: resolver_matematica faz a conta
  exata (matematica.py, frações de verdade) e devolve os passos; a ilha mostra os passos.
- exercicio_de_matematica sorteia um exercício com resposta conhecida e conferir_exercicio
  confere o que o estudante falou. Acertos e erros ficam em plugin.config ("placar").
"""
import random

from atlas_sdk import Plugin, Resultado

from . import matematica

plugin = Plugin()
_sorte = random.Random()

ANOS = {"fundamental1": "uma criança do 1º ao 5º ano", "fundamental2": "um aluno do 6º ao 9º ano",
        "medio": "um aluno do ensino médio", "faculdade": "um universitário"}
NOMES_TIPO = {"equacao1": "equação do 1º grau", "equacao2": "equação do 2º grau",
              "fracao": "soma de frações", "porcentagem": "porcentagem", "mmc": "MMC",
              "potencia": "potência"}


def _guiar() -> bool:
    return plugin.configuracao("jeito", "guiar") != "direto"


@plugin.filtro("prompt")
def jeito_de_professor(texto: str) -> str:
    ano = ANOS.get(plugin.configuracao("ano", "fundamental2"), ANOS["fundamental2"])
    guia = ("Antes de dar a resposta de um exercício, dê UMA dica e deixe ele tentar."
            if _guiar() else "Pode dar a resposta com os passos.")
    return texto + (
        "\n\n## Professor particular\nQuando pedirem para explicar matéria de escola: explique "
        f"simples, para {ano}, com um exemplo do dia a dia, em no máximo 3 frases, e pergunte se "
        "quer mais. Conta ou equação: use resolver_matematica (nunca faça conta de cabeça). "
        + guia)


@plugin.ferramenta(
    descricao="Resolve uma conta ou equação com os passos, sem errar: expressões com frações, "
              "potência e raiz, porcentagem ('15% de 80'), MMC/MDC, regra de três e equação do "
              "1º e 2º grau em x ('2x + 3 = 11', 'x² - 5x + 6 = 0'). Use SEMPRE que tiver conta.",
    parametros={"conta": {"type": "string",
                           "description": "A conta como ele falou ou escrita: '3/4 + 1/6', 'x^2 - 4 = 0'."}},
    obrigatorios=["conta"], nome="resolver_matematica")
def resolver_matematica(conta: str) -> Resultado:
    r = matematica.resolver(conta)
    if not r["ok"]:
        return Resultado(False, r["erro"] + " Peça para ele falar a conta de outro jeito.")
    plugin.mostrar("\n".join(r["passos"] + [f"Resposta: {r['resposta']}"]))
    passos = " ".join(r["passos"])
    if _guiar():
        return Resultado(True, f"({r['tipo']}) Passos: {passos} Resposta: {r['resposta']}. "
                               "Explique o primeiro passo e pergunte se ele consegue seguir; "
                               "a resposta está na tela se ele pedir.", dados=r, verificado=True)
    return Resultado(True, f"({r['tipo']}) Passos: {passos} Resposta: {r['resposta']}.",
                     dados=r, verificado=True)


@plugin.ferramenta(
    descricao="Passa um exercício de matemática para treinar (a resposta fica guardada para "
              "conferir depois). Tipos: equacao1, equacao2, fracao, porcentagem, mmc, potencia; "
              "vazio = sorteia.",
    parametros={"tipo": {"type": "string", "enum": list(matematica.TIPOS_EXERCICIO) + [""]}},
    nome="exercicio_de_matematica")
def exercicio_de_matematica(tipo: str = "") -> Resultado:
    e = matematica.exercicio(tipo, _sorte)
    plugin.config.salvar(exercicio=e)
    plugin.mostrar(f"✏️ {e['enunciado']}")
    return Resultado(True, f"Exercício de {NOMES_TIPO[e['tipo']]}: {e['enunciado']}. Leia o "
                           "exercício e espere ele responder (não diga a resposta).",
                     dados={"enunciado": e["enunciado"], "tipo": e["tipo"]}, verificado=True)


@plugin.ferramenta(
    descricao="Confere a resposta que o estudante deu para o último exercício de matemática "
              "que você passou ('deu 4', 'x é 2 e 3'). Passe o que ele disse.",
    parametros={"resposta": {"type": "string"}}, obrigatorios=["resposta"],
    nome="conferir_exercicio")
def conferir_exercicio(resposta: str) -> Resultado:
    e = plugin.config.ler("exercicio")
    if not e:
        return Resultado(False, "Não tem exercício esperando resposta. Quer um? Use exercicio_de_matematica.")
    placar = dict(plugin.config.ler("placar", {}) or {})
    certo = matematica.conferir(resposta, e["respostas"])
    placar["acertos" if certo else "erros"] = placar.get("acertos" if certo else "erros", 0) + 1
    if certo:
        plugin.config.salvar(exercicio=None, placar=placar)
        return Resultado(True, f"Acertou! {e['enunciado']}: {' e '.join(e['respostas'])}. "
                               f"Placar: {placar.get('acertos', 0)} acertos, {placar.get('erros', 0)} erros.",
                         verificado=True)
    plugin.config.salvar(placar=placar)
    r = matematica.resolver(e["enunciado"].replace("MMC de", "mmc").replace(" e ", " "))
    dica = r["passos"][0] if r.get("ok") and r.get("passos") else ""
    if _guiar():
        return Resultado(True, f"Não é isso. Dica: {dica} Deixe ele tentar de novo (a resposta "
                               f"certa é {' e '.join(e['respostas'])}; só diga se ele desistir).",
                         verificado=True)
    return Resultado(True, f"Não é isso. A resposta é {' e '.join(e['respostas'])}. "
                           f"Passos: {' '.join(r.get('passos', []))}", verificado=True)
