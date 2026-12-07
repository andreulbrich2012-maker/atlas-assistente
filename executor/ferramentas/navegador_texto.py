"""Parte "sem rede" das mãos do navegador: resumir a página, achar botões perigosos,
achar campos de senha/cartão e escolher o filme certo mesmo com a transcrição ruim.

Tudo aqui é função pura (texto entra, texto sai), para dar para testar sem Chrome.
"""
import re
from difflib import SequenceMatcher

from executor.ferramentas._comum import normalizar

# ---------------------------------------------------------------------------
# Resumo da página (snapshot do OpenClaw -> lista curta e numerada para o Haiku)
# ---------------------------------------------------------------------------

# linha do snapshot "ai" do OpenClaw:  - link "Nome" [ref=e12] [url=https://...] value="..."
_LINHA = re.compile(r'^\s*-\s+(?P<papel>[a-zA-Z]+)(?:\s+"(?P<nome>(?:[^"\\]|\\.)*)")?(?P<resto>.*)$')
_REF = re.compile(r"\[ref=(?P<ref>[a-z0-9]+)\]")
_URL = re.compile(r"\[url=(?P<url>[^\]\s]+)\]")
_VALOR = re.compile(r'value="(?P<valor>(?:[^"\\]|\\.)*)"')

PAPEIS = {
    "link": "link", "button": "botão", "textbox": "campo", "searchbox": "busca",
    "combobox": "busca", "checkbox": "caixa", "radio": "opção", "tab": "aba",
    "menuitem": "menu", "option": "opção", "switch": "chave", "slider": "barra",
    "spinbutton": "número", "menuitemcheckbox": "menu", "menuitemradio": "menu",
}
CAMPOS = {"textbox", "searchbox", "combobox", "spinbutton"}
# nomes que só fazem barulho para o Haiku
_RUIDO = {"menu de acoes", "pular navegacao", "action menu", "skip navigation", "mais acoes",
          "more actions", "guia", "fechar anuncio"}
_DURACAO_YT = re.compile(r"\s+\d+\s+(hora|horas|minuto|minutos|segundo|segundos)\b.*$", re.I)

MAX_ITENS = 40
MAX_CARACTERES = 2500
MAX_NOME = 70


def ler_snapshot(texto: str) -> list:
    """Snapshot do OpenClaw -> lista de dicts {ref, papel, nome, url, valor}, na ordem da tela."""
    itens = []
    for linha in (texto or "").splitlines():
        m = _LINHA.match(linha)
        if not m:
            continue
        r = _REF.search(m.group("resto") or "")
        if not r:
            continue
        resto = m.group("resto") or ""
        u = _URL.search(resto)
        v = _VALOR.search(resto)
        itens.append({
            "ref": r.group("ref"),
            "papel": m.group("papel").lower(),
            "nome": (m.group("nome") or "").replace('\\"', '"').strip(),
            "url": u.group("url") if u else "",
            "valor": (v.group("valor") if v else "").replace('\\"', '"'),
        })
    return itens


def limpar_nome(nome: str) -> str:
    nome = _DURACAO_YT.sub("", " ".join((nome or "").split()))
    return nome if len(nome) <= MAX_NOME else nome[:MAX_NOME - 1].rstrip() + "…"


def compactar(itens: list, filtro: str = "", max_itens: int = MAX_ITENS,
              max_caracteres: int = MAX_CARACTERES):
    """Escolhe os elementos úteis e numera 1..N.

    Devolve (texto, mapa) — mapa: número -> item (com a ref do OpenClaw).
    Só papéis clicáveis/digitáveis; tira repetidos e ruído; corta no tamanho máximo.
    """
    palavras = normalizar(filtro).split()
    vistos = set()
    linhas, mapa = [], {}
    total = 0
    sobrou = 0
    for it in itens:
        papel = it["papel"]
        if papel not in PAPEIS:
            continue
        nome = limpar_nome(it["nome"])
        chave_nome = normalizar(nome)
        if chave_nome in _RUIDO:
            continue
        if not nome and papel not in CAMPOS:
            continue                     # botão sem nome não ajuda o Haiku
        chave = (papel, chave_nome, it.get("url", ""))
        if chave in vistos:
            continue
        vistos.add(chave)
        if palavras and not all(p in chave_nome for p in palavras):
            continue
        n = len(mapa) + 1
        linha = f'{n} {PAPEIS[papel]} "{nome}"' if nome else f"{n} {PAPEIS[papel]}"
        if it.get("valor"):
            linha += f' = "{limpar_nome(it["valor"])}"'
        if len(mapa) >= max_itens or total + len(linha) + 1 > max_caracteres:
            sobrou += 1
            continue
        mapa[n] = dict(it, nome=nome)
        linhas.append(linha)
        total += len(linha) + 1
    if sobrou:
        linhas.append(f"(mais {sobrou} itens; use filtro ou role a página)")
    return "\n".join(linhas), mapa


# ---------------------------------------------------------------------------
# Segurança: botões que enviam/compram e campos de senha/cartão
# ---------------------------------------------------------------------------

_PERIGOSOS = [
    r"\benviar\b", r"\benvia\b", r"\bsend\b", r"\bmandar\b",
    r"\bcomprar\b", r"\bcompre\b", r"\bbuy\b", r"\bfinalizar\b", r"\bcheckout\b",
    r"\bfinalizar compra\b", r"\bfazer pedido\b", r"\bplace order\b", r"\bpedir agora\b",
    r"\bpagar\b", r"\bpague\b", r"\bpay\b", r"\bpagamento\b", r"\bpix\b",
    r"\bassinar\b", r"\bassine\b", r"\bsubscribe now\b", r"\bplano\b", r"\bupgrade\b",
    r"\balugar\b", r"\brent\b", r"\bdoar\b", r"\bdonate\b",
    r"\bapagar\b", r"\bexcluir\b", r"\bdeletar\b", r"\bdelete\b", r"\bremover\b",
    r"\bconfirmar\b", r"\bconfirm\b", r"\bpublicar\b", r"\bpostar\b", r"\bpost\b",
    r"\bsair da conta\b", r"\bdesconectar\b", r"\blog ?out\b",
]
_PERIGOSO = re.compile("|".join(_PERIGOSOS))


def botao_perigoso(*textos: str) -> bool:
    """'Enviar mensagem', 'Comprar agora', 'Assinar', 'Excluir' -> True."""
    t = " ".join(normalizar(x) for x in textos if x)
    return bool(t) and bool(_PERIGOSO.search(t))


_SECRETO_NOME = re.compile(
    r"\b(senha|password|passcode|pin|cartao|card|cvv|cvc|codigo de seguranca|security code|"
    r"validade|expira|expiry|numero do cartao|cpf|token|codigo de verificacao|"
    r"verification code|2fa|one time)\b")
_AUTOCOMPLETE_SECRETO = ("password", "cc-", "one-time-code")


def campo_secreto(nome: str = "", tipo: str = "", autocomplete: str = "", extra: str = "") -> bool:
    """Campo de senha, cartão, código de verificação... -> True (nunca digitar)."""
    if (tipo or "").lower() == "password":
        return True
    ac = (autocomplete or "").lower()
    if any(a in ac for a in _AUTOCOMPLETE_SECRETO):
        return True
    return bool(_SECRETO_NOME.search(normalizar(f"{nome} {extra}")))


def parece_cartao(texto: str) -> bool:
    """13 a 19 dígitos seguidos (com espaço ou traço) = cara de número de cartão."""
    digitos = re.sub(r"[\s.-]", "", texto or "")
    return digitos.isdigit() and 13 <= len(digitos) <= 19


# ---------------------------------------------------------------------------
# Títulos: tolerante a erro de transcrição
# ---------------------------------------------------------------------------

_NUMEROS = {"um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "quatro": "4",
            "cinco": "5", "seis": "6", "sete": "7", "oito": "8", "nove": "9", "dez": "10",
            "ii": "2", "iii": "3", "iv": "4", "two": "2", "three": "3", "one": "1"}
_VAZIAS = {"o", "a", "os", "as", "the", "de", "do", "da", "dos", "das", "e", "and", "filme",
           "serie", "movie", "parte", "part", "temporada"}


def _palavras(texto: str) -> list:
    return [_NUMEROS.get(p, p) for p in normalizar(texto).split()]


def titulo_normal(texto: str) -> str:
    return " ".join(_palavras(texto))


def fonetica(texto: str) -> str:
    """Chave de som aproximada (português + inglês): 'Interestelar' ~ 'Interstellar'."""
    t = titulo_normal(texto)
    trocas = [("ph", "f"), ("th", "t"), ("sh", "x"), ("ch", "x"), ("lh", "li"), ("nh", "ni"),
              ("qu", "k"), ("ck", "k"), ("gue", "ge"), ("gui", "gi"), ("ce", "se"), ("ci", "si"),
              ("c", "k"), ("z", "s"), ("w", "v"), ("y", "i"), ("h", ""), ("ou", "o"),
              ("ee", "i"), ("oo", "u")]
    for a, b in trocas:
        t = t.replace(a, b)
    t = re.sub(r"(.)\1+", r"\1", t)                 # letras dobradas
    t = re.sub(r"([a-z])e\b", r"\1i", t)            # final -e soa i
    t = re.sub(r"([a-z])o\b", r"\1u", t)            # final -o soa u
    return t


def esqueleto(texto: str) -> str:
    """Só as consoantes: 'interestelar' -> 'ntrstlr' (pega 'er'/'ar', vogal comida...)."""
    return re.sub(r"[aeiou ]", "", fonetica(texto))


def _razao(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def pontuar(pedido: str, candidato: str) -> float:
    """0..1: quanto o candidato parece com o que o usuário pediu."""
    a, b = titulo_normal(pedido), titulo_normal(candidato)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    inteiro = max(_razao(a, b), _razao(fonetica(a), fonetica(b)))
    ea, eb = esqueleto(a), esqueleto(b)
    if len(ea) >= 4 and len(eb) >= 4:
        inteiro = max(inteiro, 0.95 * _razao(ea, eb))

    # quantas palavras do pedido aparecem no candidato (aceitando palavra parecida)
    pa = [p for p in a.split() if p not in _VAZIAS] or a.split()
    pb = b.split()
    fb = [fonetica(p) for p in pb]
    achadas = 0.0
    for p in pa:
        fp = fonetica(p)
        melhor = max((max(_razao(p, q), _razao(fp, fq)) for q, fq in zip(pb, fb)), default=0)
        achadas += 1.0 if melhor >= 0.85 else (melhor if melhor >= 0.7 else 0)
    contido = achadas / len(pa)
    nota = max(inteiro, 0.9 * contido if len(pa) >= 1 else 0)

    # número de sequência: "Divertida Mente 2" não é "Divertida Mente"
    na = {p for p in a.split() if p.isdigit()}
    nb = {p for p in b.split() if p.isdigit()}
    if na - nb:
        nota -= 0.15
    if nb - na and not na:
        nota -= 0.08
    return max(0.0, min(1.0, nota))


BOA = 0.6           # abaixo disso, não é o filme
EMPATE = 0.06       # diferença pequena entre os dois primeiros = perguntar


def escolher(pedido: str, candidatos: list, alternativo: str = ""):
    """candidatos: lista de dicts com "nome". Devolve (melhor, opcoes_para_perguntar).

    - (item, []) quando achou;
    - (None, [nome1, nome2]) quando ficou em dúvida;
    - (None, []) quando nada parece.
    """
    notas = []
    for c in candidatos:
        n = pontuar(pedido, c["nome"])
        if alternativo:
            n = max(n, pontuar(alternativo, c["nome"]))
        notas.append((n, c))
    notas.sort(key=lambda x: -x[0])
    if not notas or notas[0][0] < BOA:
        return None, []
    n1, c1 = notas[0]
    if n1 >= 0.99:
        return c1, []
    for n2, c2 in notas[1:]:
        if titulo_normal(c2["nome"]) == titulo_normal(c1["nome"]):
            continue                    # o mesmo título repetido na página
        if n2 >= 0.75 and n1 - n2 < EMPATE:
            return None, [c1["nome"], c2["nome"]]
        break
    return c1, []
