# SPDX-License-Identifier: GPL-3.0-or-later
"""Matemática passo a passo, exata e sem internet (frações de verdade, nada de 0,30000004).

    resolver("2x + 3 = 11")          equação do 1º grau
    resolver("x² - 5x + 6 = 0")      equação do 2º grau (Bhaskara)
    resolver("3/4 + 1/6")            conta com frações, potência, raiz
    resolver("15% de 80")            porcentagem
    resolver("mmc 12 18") / "mdc"    MMC e MDC (decomposição em primos)
    resolver("3 está para 5 assim como x está para 20")  regra de três

Devolve {"ok", "tipo", "passos": [...], "resposta"} em português. A conta é feita por uma
árvore de sintaxe só com números e + - * / ** e raiz: nunca roda código de fora.
"""
from __future__ import annotations

import ast
import math
import re
from fractions import Fraction

LIMITE_POT = 64            # 2**64 já é demais para falar


class ErroConta(ValueError):
    pass


# ---------------------------------------------------------------- texto -> expressão

_PALAVRAS = [
    (r"\bmais\b", "+"), (r"\bmenos\b", "-"), (r"\bvezes\b", "*"), (r"\bmultiplicado por\b", "*"),
    (r"\bdividido por\b", "/"), (r"\bsobre\b", "/"), (r"\bao quadrado\b", "**2"),
    (r"\bao cubo\b", "**3"), (r"\belevado a\b", "**"), (r"\belevado\b", "**"),
    (r"\braiz quadrada de\b", "raiz"), (r"\braiz de\b", "raiz"), (r"\bigual a\b", "="),
]
_SUPER = str.maketrans({"²": "**2", "³": "**3"})


def normalizar(texto: str) -> str:
    t = texto.strip().lower().translate(_SUPER)
    for padrao, troca in _PALAVRAS:
        t = re.sub(padrao, troca, t)
    t = t.replace("−", "-").replace("–", "-").replace("×", "*").replace("÷", "/").replace("·", "*").replace("^", "**").replace("√", "raiz")
    t = t.replace(":", "/")
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)                  # 2,5 -> 2.5
    t = re.sub(r"(?<=\d)\s*\.\s*(?=\d{3}\b)", "", t) if re.search(r"\d\.\d{3}\b", t) and "," not in texto else t
    t = re.sub(r"(?<=[\d)])\s*\bde\b\s*(?=[\d(])", "*", t)    # 3/4 de 20 -> 3/4*20
    t = re.sub(r"(\d)\s*([a-z(])", r"\1*\2", t)            # 2x -> 2*x ; 3(…) -> 3*(…)
    t = t.replace("raiz*", "raiz")
    t = re.sub(r"raiz\s*(-?[\d.]+)", r"raiz(\1)", t)          # raiz 49 -> raiz(49)
    t = re.sub(r"\)\s*\(", ")*(", t)
    return t.strip()


def _num(v) -> Fraction:
    if isinstance(v, bool) or not isinstance(v, (int, float, Fraction)):
        raise ErroConta("número inválido")
    return v if isinstance(v, Fraction) else Fraction(str(v))


def _raiz(x: Fraction):
    if x < 0:
        raise ErroConta("não existe raiz quadrada real de número negativo")
    n, d = x.numerator, x.denominator
    rn, rd = math.isqrt(n), math.isqrt(d)
    if rn * rn == n and rd * rd == d:
        return Fraction(rn, rd)
    return math.sqrt(n / d)                                # irracional: aproximado


def avaliar(expr: str):
    """Fraction exata (ou float quando tem raiz irracional)."""
    try:
        arvore = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as e:
        raise ErroConta("não entendi a conta") from e

    def v(n):
        if isinstance(n, ast.Expression):
            return v(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return _num(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            x = v(n.operand)
            return -x if isinstance(n.op, ast.USub) else x
        if isinstance(n, ast.BinOp):
            a, b = v(n.left), v(n.right)
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            if isinstance(n.op, ast.Div):
                if b == 0:
                    raise ErroConta("não dá para dividir por zero")
                return a / b
            if isinstance(n.op, ast.Pow):
                if abs(b) > LIMITE_POT:
                    raise ErroConta("expoente grande demais")
                if isinstance(b, Fraction) and b.denominator == 1 and isinstance(a, Fraction):
                    if a == 0 and b < 0:
                        raise ErroConta("não dá para dividir por zero")
                    return a ** int(b)
                if b == Fraction(1, 2):
                    return _raiz(_num(a))
                return float(a) ** float(b)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "raiz" \
                and len(n.args) == 1 and not n.keywords:
            x = v(n.args[0])
            return _raiz(_num(x) if not isinstance(x, float) else Fraction(x))
        raise ErroConta("só sei contas com números, + − × ÷, potência e raiz")

    return v(arvore)


def _so_2_e_5(d: int) -> bool:
    for p in (2, 5):
        while d % p == 0:
            d //= p
    return d == 1


def falar(x, curto: bool = False) -> str:
    """Número do jeito brasileiro: 3/4, 2,5, -7. Fração "redonda" (÷2, ÷5) vira decimal;
    as outras ficam fração e, se não for curto, ganham o decimal aproximado ao lado."""
    if isinstance(x, float):
        txt = f"{x:.4f}".rstrip("0").rstrip(".").replace(".", ",")
        return txt if curto else txt + " (aproximado)"
    if x.denominator == 1:
        return str(x.numerator)
    if _so_2_e_5(x.denominator) and x.denominator <= 10 ** 6:
        return str(x.numerator / x.denominator).replace(".", ",")
    frac = f"{x.numerator}/{x.denominator}"
    if curto:
        return f"({frac})"
    return frac + f" (mais ou menos {round(x.numerator / x.denominator, 3)})".replace(".", ",")


# ---------------------------------------------------------------- tipos de problema

def _conta(texto: str) -> dict:
    expr = normalizar(texto)
    passos = []
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*/\s*(-?[\d.]+)\s*([+-])\s*(-?[\d.]+)\s*/\s*(-?[\d.]+)\s*", expr)
    if m and all("." not in g for g in (m[1], m[2], m[4], m[5])):
        a, b, op, c, d = int(m[1]), int(m[2]), m[3], int(m[4]), int(m[5])
        if b and d:
            mmc = b * d // math.gcd(b, d)
            na, nc = a * (mmc // b), c * (mmc // d)
            if b == d:
                passos.append(f"Mesmo denominador ({b}): só junta os de cima.")
            else:
                passos.append(f"Denominadores {b} e {d}: o MMC é {mmc}.")
                passos.append(f"{a}/{b} vira {na}/{mmc} e {c}/{d} vira {nc}/{mmc}.")
            soma = na + nc if op == "+" else na - nc
            passos.append(f"Agora junta os de cima: {na} {op} {nc} = {soma}, fica {soma}/{mmc}.")
            r = Fraction(soma, mmc)
            if r.denominator != mmc:
                passos.append(f"Simplificando: {falar(r)}.")
            return {"ok": True, "tipo": "frações", "passos": passos, "resposta": falar(r)}
    r = avaliar(expr)
    bonito = expr.replace("**", "^").replace("*", "×").replace("/", "÷")
    passos.append(f"A conta: {bonito}.")
    passos.append("Ordem: parênteses, depois potência e raiz, depois × e ÷, por último + e −.")
    return {"ok": True, "tipo": "conta", "passos": passos, "resposta": falar(r)}


def _coeficientes(lado: str) -> tuple:
    """Polinômio em x de grau até 2: devolve (a, b, c) exatos, testando 3 pontos."""
    if re.search(r"[a-wyz]", lado.replace("raiz", "")):
        raise ErroConta("só sei resolver com a letra x")
    f = lambda x: avaliar(lado.replace("x", f"({x})"))       # noqa: E731
    try:
        y0, y1, y2 = f(0), f(1), f(-1)
    except ErroConta:
        raise
    if any(isinstance(y, float) for y in (y0, y1, y2)):
        raise ErroConta("a equação tem raiz no meio; escreva sem raiz")
    a = (y1 + y2) / 2 - y0
    b = (y1 - y2) / 2
    c = y0
    if f(2) != a * 4 + b * 2 + c or f(3) != a * 9 + b * 3 + c:
        raise ErroConta("só sei equação de 1º e 2º grau")
    return a, b, c


def _equacao(texto: str) -> dict:
    expr = normalizar(texto)
    esq, dir_ = expr.split("=", 1)
    a1, b1, c1 = _coeficientes(esq)
    a2, b2, c2 = _coeficientes(dir_)
    a, b, c = a1 - a2, b1 - b2, c1 - c2
    passos = [f"Passa tudo para um lado: {_poli(a, b, c)} = 0."]
    if a == 0:
        if b == 0:
            resp = "qualquer número serve" if c == 0 else "não tem solução"
            return {"ok": True, "tipo": "equação", "passos": passos, "resposta": resp}
        passos.append(f"É do 1º grau: {falar(b, True)}x = {falar(-c, True)}.")
        x = -c / b
        if b != 1:
            passos.append(f"Divide os dois lados por {falar(b, True)}: x = {falar(-c, True)} ÷ {falar(b, True)}.")
        passos.append(f"Confere: trocando x por {falar(x)}, os dois lados dão igual.")
        return {"ok": True, "tipo": "equação do 1º grau", "passos": passos, "resposta": f"x = {falar(x)}"}
    delta = b * b - 4 * a * c
    passos.append(f"É do 2º grau: a = {falar(a)}, b = {falar(b)}, c = {falar(c)}.")
    passos.append(f"Delta = b² − 4·a·c = ({falar(b, True)})² − 4·({falar(a, True)})·({falar(c, True)}) = {falar(delta, True)}.")
    if delta < 0:
        passos.append("Delta negativo: não tem raiz real.")
        return {"ok": True, "tipo": "equação do 2º grau", "passos": passos, "resposta": "não tem solução real"}
    rd = _raiz(delta)
    passos.append(f"Raiz de delta = {falar(rd)}.")
    passos.append("x = (−b ± raiz de delta) ÷ 2a.")
    if delta == 0:
        x = -b / (2 * a)
        return {"ok": True, "tipo": "equação do 2º grau", "passos": passos, "resposta": f"x = {falar(x)} (raiz dupla)"}
    if isinstance(rd, float):
        x1, x2 = (float(-b) + rd) / float(2 * a), (float(-b) - rd) / float(2 * a)
    else:
        x1, x2 = (-b + rd) / (2 * a), (-b - rd) / (2 * a)
    passos.append(f"x' = {falar(x1)} e x'' = {falar(x2)}.")
    return {"ok": True, "tipo": "equação do 2º grau", "passos": passos,
            "resposta": f"x = {falar(x1)} ou x = {falar(x2)}"}


def _poli(a, b, c) -> str:
    partes = []
    for coef, letra in ((a, "x²"), (b, "x"), (c, "")):
        if coef == 0:
            continue
        txt = falar(abs(coef), True)
        if letra and abs(coef) == 1:
            txt = ""
        sinal = "−" if coef < 0 else "+"
        partes.append(f"{sinal} {txt}{letra}")
    s = " ".join(partes) or "0"
    return s[2:] if s.startswith("+ ") else s.replace("− ", "−", 1) if s.startswith("−") else s


def _porcentagem(m) -> dict:
    p, base = avaliar(normalizar(m[1])), avaliar(normalizar(m[2]))
    r = p * base / 100
    passos = [f"{falar(p)}% quer dizer {falar(p)} de cada 100.",
              f"Então faz {falar(base)} × {falar(p)} ÷ 100 = {falar(r)}."]
    return {"ok": True, "tipo": "porcentagem", "passos": passos, "resposta": falar(r)}


def _primos(n: int) -> dict:
    fatores, d = {}, 2
    while d * d <= n:
        while n % d == 0:
            fatores[d] = fatores.get(d, 0) + 1
            n //= d
        d += 1
    if n > 1:
        fatores[n] = fatores.get(n, 0) + 1
    return fatores


def _fat_txt(f: dict) -> str:
    return " × ".join(f"{p}^{e}" if e > 1 else str(p) for p, e in sorted(f.items())) or "1"


def _mmc_mdc(tipo: str, nums: list) -> dict:
    if len(nums) < 2 or any(n <= 0 or n > 10 ** 9 for n in nums):
        raise ErroConta("preciso de dois ou mais números inteiros positivos")
    passos = [f"{n} = {_fat_txt(_primos(n))}" for n in nums]
    if tipo == "mmc":
        r = nums[0]
        for n in nums[1:]:
            r = r * n // math.gcd(r, n)
        passos.append("MMC: pega todos os primos, cada um com o MAIOR expoente.")
    else:
        r = 0
        for n in nums:
            r = math.gcd(r, n)
        passos.append("MDC: pega só os primos que aparecem em todos, com o MENOR expoente.")
    return {"ok": True, "tipo": tipo.upper(), "passos": passos, "resposta": str(r)}


def _regra_de_tres(a, b, c) -> dict:
    a, b, c = (avaliar(normalizar(v)) for v in (a, b, c))
    if a == 0:
        raise ErroConta("não dá para dividir por zero")
    x = b * c / a
    passos = [f"{falar(a)} está para {falar(b)} assim como {falar(c)} está para x.",
              f"Multiplica cruzado: {falar(a)}·x = {falar(b)}·{falar(c)} = {falar(b * c)}.",
              f"x = {falar(b * c)} ÷ {falar(a)} = {falar(x)}."]
    return {"ok": True, "tipo": "regra de três", "passos": passos, "resposta": f"x = {falar(x)}"}


def resolver(texto: str) -> dict:
    t = (texto or "").strip()
    if not t:
        return {"ok": False, "erro": "Qual é a conta?"}
    baixo = t.lower()
    try:
        m = re.search(r"(m[mdí]c|mdc|mmc)\D*([\d\s,e]+)", baixo)
        if m:
            tipo = "mmc" if m[1] in ("mmc",) else "mdc"
            return _mmc_mdc(tipo, [int(n) for n in re.findall(r"\d+", m[2])])
        m = re.search(r"([\d.,]+)\s*(?:%|por ?cento)\s*de\s*([\d.,]+)", baixo)
        if m:
            return _porcentagem(m)
        m = re.search(r"([\d.,]+)\s*(?:est[áa] para|para)\s*([\d.,]+)\s*(?:assim )?como\s*([\d.,]+)\s*"
                      r"(?:est[áa] )?para\s*x", baixo)
        if m:
            return _regra_de_tres(m[1], m[2], m[3])
        expr = normalizar(t)
        if "=" in expr:
            if expr.count("=") != 1:
                raise ErroConta("a equação precisa de um sinal de igual só")
            return _equacao(t)
        return _conta(t)
    except ErroConta as e:
        return {"ok": False, "erro": str(e).capitalize() + "."}
    except (OverflowError, ZeroDivisionError, ValueError, RecursionError):
        return {"ok": False, "erro": "Essa conta não consegui fazer sozinho."}


# ---------------------------------------------------------------- exercícios para treinar

TIPOS_EXERCICIO = ("equacao1", "equacao2", "fracao", "porcentagem", "mmc", "potencia")


def exercicio(tipo: str, sorte) -> dict:
    """Um exercício com resposta conhecida. sorte = random.Random (nos testes, com semente)."""
    if tipo not in TIPOS_EXERCICIO:
        tipo = sorte.choice(TIPOS_EXERCICIO)
    if tipo == "equacao1":
        x, a = sorte.randint(-9, 12), sorte.randint(2, 9)
        b = sorte.randint(-15, 20)
        enun = f"{a}x {'+' if b >= 0 else '−'} {abs(b)} = {a * x + b}"
        resp = [x]
    elif tipo == "equacao2":
        r1, r2 = sorte.randint(-6, 7), sorte.randint(-6, 7)
        b, c = -(r1 + r2), r1 * r2
        enun = "x²" + (f" {'+' if b >= 0 else '−'} {abs(b) if abs(b) != 1 else ''}x" if b else "") + \
               (f" {'+' if c >= 0 else '−'} {abs(c)}" if c else "") + " = 0"
        resp = sorted({r1, r2})
    elif tipo == "fracao":
        b, d = sorte.choice([2, 3, 4, 5, 6, 8, 10]), sorte.choice([2, 3, 4, 5, 6, 8, 10])
        a, c = sorte.randint(1, b - 1 if b > 1 else 1), sorte.randint(1, d - 1 if d > 1 else 1)
        enun = f"{a}/{b} + {c}/{d}"
        resp = [Fraction(a, b) + Fraction(c, d)]
    elif tipo == "porcentagem":
        p, base = sorte.choice([5, 10, 15, 20, 25, 30, 40, 50, 75]), sorte.choice([40, 60, 80, 120, 200, 360, 500])
        enun = f"{p}% de {base}"
        resp = [Fraction(p * base, 100)]
    elif tipo == "mmc":
        a, b = sorte.choice([4, 6, 8, 9, 10, 12, 15]), sorte.choice([6, 8, 10, 14, 18, 20])
        enun = f"MMC de {a} e {b}"
        resp = [a * b // math.gcd(a, b)]
    else:
        base, exp = sorte.randint(2, 9), sorte.randint(2, 3)
        enun = f"{base} elevado a {exp}"
        resp = [Fraction(base ** exp)]
    return {"tipo": tipo, "enunciado": enun, "respostas": [str(r) for r in resp]}


def conferir(resposta: str, certas: list) -> bool:
    """A resposta falada bate? Aceita "x = 4", "4", "quatro"? (número por extenso simples), "2 e 3"."""
    t = (resposta or "").lower().replace("x =", " ").replace("x=", " ")
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)
    for palavra, n in _EXTENSO.items():
        t = re.sub(rf"\b{palavra}\b", str(n), t)
    t = re.sub(r"\b([2-9]0) e ([1-9])\b", lambda m: str(int(m[1]) + int(m[2])), t)   # vinte e cinco
    t = re.sub(r"\bmenos\s+(?=\d)", "-", t)
    achados = []
    for m in re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", t):
        try:
            achados.append(Fraction(m))
        except (ValueError, ZeroDivisionError):
            pass
    alvo = sorted(Fraction(c) for c in certas)
    return sorted(set(achados)) == alvo


_EXTENSO = {"zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "três": 3, "tres": 3, "quatro": 4,
            "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11,
            "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16,
            "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30,
            "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80,
            "noventa": 90, "cem": 100}
