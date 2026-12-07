# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Contas e números: calculadora, porcentagem, unidades, moedas e dividir a conta.

As contas são feitas AQUI (nada de o modelo "chutar" o resultado): a calculadora lê a expressão
com o ast do Python e só aceita números, + - * / // % ** e algumas funções (raiz, seno...).
Moedas: AwesomeAPI (economia.awesomeapi.com.br, grátis, sem chave); a última cotação fica
guardada e serve quando estiver sem internet (dizendo de quando é).
"""
from __future__ import annotations

import ast
import json
import math
import operator
import re
import time
import urllib.error
import urllib.request

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

URL_MOEDAS = "https://economia.awesomeapi.com.br/json/last/"
CACHE_S = 600


class SemInternet(Exception):
    pass


def pedir(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Atlas/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def agora() -> float:
    return time.time()


def fmt(n: float, casas: int = 2, fixo: bool = False) -> str:
    """1234.5 -> '1.234,5' (fixo=True -> '1.234,50'). Inteiros sem vírgula."""
    if isinstance(n, float) and (math.isinf(n) or math.isnan(n)):
        return "infinito" if math.isinf(n) else "indefinido"
    n = round(float(n), casas)
    if not fixo and n == int(n) and abs(n) < 1e15:
        texto = f"{int(n):,}"
        return texto.replace(",", ".")
    texto = f"{n:,.{casas}f}"
    if not fixo:
        texto = texto.rstrip("0").rstrip(".")
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def reais(n: float) -> str:
    return f"R$ {fmt(n, 2, fixo=True)}"


# ------------------------------------------------------------------ calculadora
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
        ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCOES = {"raiz": math.sqrt, "sqrt": math.sqrt, "abs": abs, "round": round,
            "sen": lambda g: math.sin(math.radians(g)), "sin": lambda g: math.sin(math.radians(g)),
            "cos": lambda g: math.cos(math.radians(g)), "tan": lambda g: math.tan(math.radians(g)),
            "log": math.log10, "ln": math.log, "fatorial": math.factorial}
_CONST = {"pi": math.pi, "e": math.e}


class ContaInvalida(Exception):
    pass


def _avaliar(no):
    if isinstance(no, ast.Expression):
        return _avaliar(no.body)
    if isinstance(no, ast.Constant) and isinstance(no.value, (int, float)) and \
            not isinstance(no.value, bool):
        return no.value
    if isinstance(no, ast.BinOp) and type(no.op) in _OPS:
        a, b = _avaliar(no.left), _avaliar(no.right)
        if isinstance(no.op, ast.Pow) and (abs(b) > 1000 or abs(a) > 1e6 and b > 10):
            raise ContaInvalida("potência grande demais")
        return _OPS[type(no.op)](a, b)
    if isinstance(no, ast.UnaryOp) and type(no.op) in _OPS:
        return _OPS[type(no.op)](_avaliar(no.operand))
    if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and \
            no.func.id in _FUNCOES and len(no.args) == 1 and not no.keywords:
        arg = _avaliar(no.args[0])
        if no.func.id == "fatorial" and (arg < 0 or arg > 170 or arg != int(arg)):
            raise ContaInvalida("fatorial só de 0 a 170")
        return _FUNCOES[no.func.id](int(arg) if no.func.id == "fatorial" else arg)
    if isinstance(no, ast.Name) and no.id in _CONST:
        return _CONST[no.id]
    raise ContaInvalida("só números e contas")


def calcular_texto(expressao: str) -> float:
    e = (expressao or "").strip().replace("×", "*").replace("÷", "/").replace("^", "**")
    e = e.replace("x", "*") if any(c.isdigit() for c in e) and "x" in e and "exp" not in e else e
    # vírgula decimal brasileira: "2,5" -> "2.5" (ponto é decimal, como no Python)
    e = re.sub(r"(?<=\d),(?=\d)", ".", e)
    if len(e) > 200:
        raise ContaInvalida("conta grande demais")
    try:
        arvore = ast.parse(e, mode="eval")
    except SyntaxError as erro:
        raise ContaInvalida("não entendi a conta") from erro
    return _avaliar(arvore)


@plugin.ferramenta(
    descricao="Faz uma conta de matemática com precisão ('quanto é 347 vezes 28?', 'raiz de "
              "144', '2 elevado a 10'). Escreva a expressão em Python: + - * / ** ( ) e "
              "raiz(), sen()/cos()/tan() em graus, log() (base 10), ln(), fatorial(), pi. "
              "Sempre use esta ferramenta em vez de fazer a conta de cabeça.",
    parametros={"expressao": {"type": "string", "description": "Ex.: (12.5 + 3) * 4"}},
    obrigatorios=["expressao"], tempo_maximo=3)
def calcular(expressao: str) -> Resultado:
    try:
        n = calcular_texto(expressao)
        texto = fmt(n, 6)               # inteiro gigante (9**999 * 9**999) estoura aqui
    except ZeroDivisionError:
        return Resultado(False, "Não dá para dividir por zero.")
    except OverflowError:
        return Resultado(False, "Não consegui fazer essa conta (o número fica grande demais).")
    except (ContaInvalida, ValueError) as e:
        return Resultado(False, f"Não consegui fazer essa conta ({e}).")
    return Resultado(True, f"Dá {texto}.", dados={"resultado": n}, verificado=True)


# ------------------------------------------------------------------ porcentagem
@plugin.ferramenta(
    descricao="Porcentagem. tipo: 'de' (15% de 200), 'desconto' (200 com 15% de desconto), "
              "'aumento' (200 com 15% de aumento), 'quanto_e' (30 é quantos % de 200: valor=30, "
              "valor2=200), 'variacao' (de 200 para 230 subiu quantos %: valor=200, valor2=230).",
    parametros={"tipo": {"type": "string", "enum": ["de", "desconto", "aumento", "quanto_e",
                                                    "variacao"]},
                "valor": {"type": "number"},
                "porcento": {"type": "number", "description": "A porcentagem (15 = 15%)."},
                "valor2": {"type": "number"},
                "dinheiro": {"type": "boolean", "description": "É em reais."}},
    obrigatorios=["tipo", "valor"], tempo_maximo=3)
def porcentagem(tipo: str, valor: float, porcento: float = 0, valor2: float | None = None,
                dinheiro: bool = False) -> Resultado:
    f = reais if dinheiro else (lambda n: fmt(n, 2))
    p, v = float(porcento or 0), float(valor)
    if tipo in ("de", "desconto", "aumento") and not porcento:
        return Resultado(False, "Faltou a porcentagem.")
    if tipo == "de":
        msg = f"{fmt(p)}% de {f(v)} é {f(v * p / 100)}."
    elif tipo == "desconto":
        msg = f"Com {fmt(p)}% de desconto fica {f(v * (1 - p / 100))} (desconto de " \
              f"{f(v * p / 100)})."
    elif tipo == "aumento":
        msg = f"Com {fmt(p)}% de aumento fica {f(v * (1 + p / 100))} (mais {f(v * p / 100)})."
    elif tipo == "quanto_e":
        if not valor2:
            return Resultado(False, "Faltou o total.")
        msg = f"{f(v)} é {fmt(v / valor2 * 100, 1)}% de {f(valor2)}."
    else:
        if valor2 is None:
            return Resultado(False, "Faltou o valor final.")
        if not v:
            return Resultado(False, "Não dá para calcular variação a partir de zero.")
        var = (float(valor2) - v) / v * 100
        msg = (f"Subiu {fmt(var, 1)}%." if var > 0 else
               f"Caiu {fmt(-var, 1)}%." if var < 0 else "Ficou igual.")
    return Resultado(True, msg, verificado=True)


# ------------------------------------------------------------------ unidades
# grandeza -> unidade -> fator para a base (metro, quilo, litro, m², m/s, segundo, byte)
UNIDADES = {
    "comprimento": {"mm": 0.001, "cm": 0.01, "m": 1, "km": 1000, "pol": 0.0254, "pe": 0.3048,
                    "jarda": 0.9144, "milha": 1609.344, "milha_nautica": 1852},
    "massa": {"mg": 1e-6, "g": 0.001, "kg": 1, "t": 1000, "libra": 0.45359237,
              "onca": 0.028349523125, "arroba": 15},
    "volume": {"ml": 0.001, "l": 1, "m3": 1000, "xicara": 0.24, "colher_sopa": 0.015,
               "colher_cha": 0.005, "galao": 3.785411784, "copo": 0.2},
    "area": {"cm2": 1e-4, "m2": 1, "km2": 1e6, "hectare": 1e4, "alqueire": 24200, "acre": 4046.8564224},
    "velocidade": {"km_h": 1 / 3.6, "m_s": 1, "mph": 0.44704, "no": 0.514444},
    "tempo": {"s": 1, "min": 60, "h": 3600, "dia": 86400, "semana": 604800, "ano": 31557600},
    "dados": {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12},
}
NOMES = {"mm": "milímetros", "cm": "centímetros", "m": "metros", "km": "quilômetros",
         "pol": "polegadas", "pe": "pés", "jarda": "jardas", "milha": "milhas",
         "milha_nautica": "milhas náuticas", "mg": "miligramas", "g": "gramas", "kg": "quilos",
         "t": "toneladas", "libra": "libras", "onca": "onças", "arroba": "arrobas",
         "ml": "mililitros", "l": "litros", "m3": "metros cúbicos", "xicara": "xícaras",
         "colher_sopa": "colheres de sopa", "colher_cha": "colheres de chá", "galao": "galões",
         "copo": "copos", "cm2": "centímetros quadrados", "m2": "metros quadrados",
         "km2": "quilômetros quadrados", "hectare": "hectares", "alqueire": "alqueires paulistas",
         "acre": "acres", "km_h": "km por hora", "m_s": "metros por segundo",
         "mph": "milhas por hora", "no": "nós", "s": "segundos", "min": "minutos",
         "h": "horas", "dia": "dias", "semana": "semanas", "ano": "anos", "b": "bytes",
         "kb": "kilobytes", "mb": "megabytes", "gb": "gigabytes", "tb": "terabytes",
         "c": "graus Celsius", "f": "graus Fahrenheit", "k": "kelvin"}
TEMPERATURA = {"c", "f", "k"}


def _para_celsius(v, u):
    return v if u == "c" else (v - 32) * 5 / 9 if u == "f" else v - 273.15


def _de_celsius(v, u):
    return v if u == "c" else v * 9 / 5 + 32 if u == "f" else v + 273.15


@plugin.ferramenta(
    descricao="Converte unidades: comprimento, peso, volume (inclusive xícara e colher), área, "
              "velocidade, tempo, dados (GB) e temperatura ('26 milhas em km', '350 graus "
              "Fahrenheit em Celsius', '2 xícaras em ml').",
    parametros={"valor": {"type": "number"},
                "de": {"type": "string", "enum": sorted(NOMES)},
                "para": {"type": "string", "enum": sorted(NOMES)}},
    obrigatorios=["valor", "de", "para"], tempo_maximo=3)
def converter_unidade(valor: float, de: str, para: str) -> Resultado:
    if de in TEMPERATURA or para in TEMPERATURA:
        if not (de in TEMPERATURA and para in TEMPERATURA):
            return Resultado(False, "Temperatura só converte para temperatura.")
        r = _de_celsius(_para_celsius(float(valor), de), para)
    else:
        grandeza = next((g for g, us in UNIDADES.items() if de in us and para in us), None)
        if grandeza is None:
            return Resultado(False, f"Não dá para converter {NOMES.get(de, de)} em "
                                    f"{NOMES.get(para, para)}.")
        r = float(valor) * UNIDADES[grandeza][de] / UNIDADES[grandeza][para]
    casas = 2 if abs(r) >= 1 else 4
    return Resultado(True, f"{fmt(valor, 4)} {NOMES[de]} são {fmt(r, casas)} {NOMES[para]}.",
                     dados={"resultado": r}, verificado=True)


# ------------------------------------------------------------------ moedas
MOEDAS = {"BRL": "reais", "USD": "dólares", "EUR": "euros", "GBP": "libras", "ARS": "pesos "
          "argentinos", "JPY": "ienes", "CAD": "dólares canadenses", "AUD": "dólares "
          "australianos", "CHF": "francos suíços", "CNY": "yuans", "CLP": "pesos chilenos",
          "UYU": "pesos uruguaios", "MXN": "pesos mexicanos", "BTC": "bitcoins", "ETH": "ethereums"}


def _guardadas() -> dict:
    try:
        return json.loads((plugin.pasta / "cotacoes.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def cotacao(moeda: str) -> tuple[float, float]:
    """(quanto 1 moeda vale em reais, idade em segundos). Levanta SemInternet sem nada guardado."""
    if moeda == "BRL":
        return 1.0, 0.0
    guardadas = _guardadas()
    g = guardadas.get(moeda)
    if g and agora() - g["quando"] < CACHE_S:
        return g["valor"], agora() - g["quando"]
    try:
        d = pedir(URL_MOEDAS + f"{moeda}-BRL")
        valor = float(d[f"{moeda}BRL"]["bid"])
    except (SemInternet, KeyError, TypeError, ValueError):
        if g:
            return g["valor"], agora() - g["quando"]
        raise SemInternet("sem cotação")
    guardadas[moeda] = {"valor": valor, "quando": agora()}
    (plugin.pasta / "cotacoes.json").write_text(json.dumps(guardadas), encoding="utf-8")
    return valor, 0.0


def _idade(seg: float) -> str:
    if seg < CACHE_S:
        return ""
    h = seg / 3600
    if h < 1:
        return f" (cotação de {int(seg // 60)} minutos atrás, estou sem internet)"
    if h < 2:
        return " (cotação de 1 hora atrás, estou sem internet)"
    return f" (cotação de {int(h)} horas atrás, estou sem internet)" if h < 48 else \
        f" (cotação de {int(h // 24)} dias atrás, estou sem internet)"


@plugin.ferramenta(
    descricao="Converte dinheiro entre moedas com a cotação do dia ('50 dólares em reais', "
              "'quanto é 200 reais em euro?'). Códigos: BRL, USD, EUR, GBP, ARS, JPY, CAD, AUD, "
              "CHF, CNY, CLP, UYU, MXN, BTC, ETH. Só mostra: nunca compra nem troca dinheiro.",
    parametros={"valor": {"type": "number"},
                "de": {"type": "string", "enum": list(MOEDAS)},
                "para": {"type": "string", "enum": list(MOEDAS)}},
    obrigatorios=["valor", "de"], tempo_maximo=12)
def converter_moeda(valor: float, de: str, para: str = "BRL") -> Resultado:
    para = para or "BRL"
    if de == para:
        return Resultado(False, "É a mesma moeda.")
    try:
        v_de, idade1 = cotacao(de)
        v_para, idade2 = cotacao(para)
    except SemInternet:
        return Resultado(False, "Estou sem internet e não tenho cotação guardada.")
    r = float(valor) * v_de / v_para
    texto = reais(r) if para == "BRL" else f"{fmt(r, 2 if para not in ('BTC', 'ETH') else 6)} " \
                                           f"{MOEDAS[para]}"
    origem = reais(valor) if de == "BRL" else f"{fmt(valor, 6)} {MOEDAS[de]}"
    return Resultado(True, f"{origem} dá {texto}.{_idade(max(idade1, idade2))}",
                     dados={"resultado": r}, verificado=True)


# ------------------------------------------------------------------ dividir a conta
@plugin.ferramenta(
    descricao="Divide a conta do restaurante/lanche entre pessoas ('divide 186 por 4 com os "
              "10%'). taxa_servico em % (10 = os 10% do garçom); gorjeta em reais, se tiver.",
    parametros={"total": {"type": "number"}, "pessoas": {"type": "integer", "minimum": 1},
                "taxa_servico": {"type": "number"}, "gorjeta": {"type": "number"}},
    obrigatorios=["total", "pessoas"], tempo_maximo=3)
def dividir_conta(total: float, pessoas: int, taxa_servico: float = 0,
                  gorjeta: float = 0) -> Resultado:
    pessoas = max(1, int(pessoas))
    com = float(total) * (1 + float(taxa_servico or 0) / 100) + float(gorjeta or 0)
    cada = com / pessoas
    extra = f" Com a taxa, o total é {reais(com)}." if com != float(total) else ""
    centavos = round(com * 100) - round(cada * 100) * pessoas
    sobra = ""
    if centavos > 0:
        sobra = (" Sobra 1 centavo" if centavos == 1 else f" Sobram {centavos} centavos") + \
            ": alguém paga um pouquinho a mais."
    return Resultado(True, f"Fica {reais(cada)} para cada um.{extra}{sobra}",
                     dados={"cada": round(cada, 2), "total": round(com, 2)}, verificado=True)
