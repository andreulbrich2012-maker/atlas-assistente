# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Curiosidades e piadas.

- Curiosidades e piadas guardadas aqui (conteudo.py): funcionam sem internet e não repetem até a
  lista acabar (vistos.json na pasta de dados do plugin).
- "Neste dia": a seleção do dia da Wikipédia em português (api.wikimedia.org, grátis). Sem
  internet ou com a opção desligada, conta uma curiosidade guardada.
- "Sem forçar": nunca fala sozinho. A curiosidade do dia na ilha só aparece se ligar nas
  configurações, uma vez por dia, quando o Atlas é chamado.
"""
import datetime as dt
import gzip
import json
import random
import re
import unicodedata
import urllib.request

from atlas_sdk import Plugin, Resultado

from .conteudo import CURIOSIDADES, PIADAS

plugin = Plugin()
_sorte = random.Random()
AGENTE = "Mozilla/5.0 (X11; Linux x86_64) AtlasAssistente/1.0"
_cache: dict = {}
ASSUNTOS = tuple(CURIOSIDADES)
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]


def sem_acento(t) -> str:
    t = unicodedata.normalize("NFD", str(t or ""))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def baixar(url: str, tempo: float = 8.0) -> dict:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
    with urllib.request.urlopen(pedido, timeout=tempo) as r:
        corpo = r.read()
    if corpo[:2] == b"\x1f\x8b":
        corpo = gzip.decompress(corpo)
    return json.loads(corpo.decode("utf-8"))


# ---------------------------------------------------------------- sem repetir

def _vistos() -> dict:
    try:
        v = json.loads((plugin.pasta / "vistos.json").read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _escolher(grupo: str, lista: list) -> str:
    """Um item que ainda não saiu; quando todos saíram, recomeça (sem repetir o último)."""
    vistos = _vistos()
    ja = [x for x in vistos.get(grupo, []) if x in lista]
    livres = [x for x in lista if x not in ja]
    if not livres:
        livres = [x for x in lista if not ja or x != ja[-1]] or list(lista)
        ja = []
    item = _sorte.choice(livres)
    vistos[grupo] = ja + [item]
    (plugin.pasta / "vistos.json").write_text(json.dumps(vistos, ensure_ascii=False), encoding="utf-8")
    return item


def _assunto(assunto: str) -> str:
    a = sem_acento(assunto).replace("espaço", "espaco")
    sinonimos = {"bicho": "animais", "animal": "animais", "universo": "espaco", "planeta": "espaco",
                 "astronomia": "espaco", "corpo humano": "corpo", "saude": "corpo",
                 "pais": "brasil", "fisica": "ciencia", "quimica": "ciencia"}
    for chave, valor in sinonimos.items():
        if chave in a:
            return valor
    return next((x for x in ASSUNTOS if a.startswith(x[:4])), "")


def curiosidade_qualquer(assunto: str = "") -> tuple:
    assunto = _assunto(assunto)
    if assunto:
        return assunto, _escolher(f"curiosidade:{assunto}", CURIOSIDADES[assunto])
    todas = [(a, c) for a, lista in CURIOSIDADES.items() for c in lista]
    texto = _escolher("curiosidade", [c for _a, c in todas])
    return next(a for a, c in todas if c == texto), texto


# ---------------------------------------------------------------- ferramentas

@plugin.ferramenta(
    descricao="Conta uma curiosidade verdadeira e curta. Assuntos: animais, espaço, corpo "
              "humano, Brasil, ciência ou história (vazio = qualquer um). Não repete.",
    parametros={"assunto": {"type": "string", "enum": ["", *ASSUNTOS]}})
def curiosidade(assunto: str = "") -> Resultado:
    qual, texto = curiosidade_qualquer(assunto)
    plugin.mostrar(f"💡 {texto}")
    return Resultado(True, texto, dados={"assunto": qual})


@plugin.ferramenta(
    descricao="Conta uma piada curta e boba, de criança (sem palavrão). Só quando o usuário pedir "
              "uma piada. Não repete.")
def contar_piada() -> Resultado:
    piada = _escolher("piada", PIADAS)
    return Resultado(True, piada)


def _limpar_wiki(texto: str) -> str:
    texto = re.sub(r"\s*\((?:imagem|na imagem|retratad[oa]s?|foto|figura)[^)]*\)", "", texto)
    return " ".join(texto.split())


def neste_dia(data: dt.date) -> list:
    """[(ano, texto)] da seleção "neste dia" da Wikipédia em português."""
    chave = data.strftime("%m/%d")
    if chave not in _cache:
        d = baixar(f"https://api.wikimedia.org/feed/v1/wikipedia/pt/onthisday/selected/{chave}")
        _cache[chave] = [(int(s["year"]), _limpar_wiki(s["text"])) for s in d.get("selected", [])
                         if s.get("year") and s.get("text")]
    return _cache[chave]


@plugin.ferramenta(
    descricao="Conta algo que aconteceu neste dia (ou noutra data) na história, pela Wikipédia "
              "em português. Sem internet, conta uma curiosidade.",
    parametros={"dia": {"type": "integer", "minimum": 1, "maximum": 31},
                "mes": {"type": "integer", "minimum": 1, "maximum": 12}},
    tempo_maximo=15)
def aconteceu_neste_dia(dia: int = 0, mes: int = 0) -> Resultado:
    hoje = dt.date.today()
    try:
        data = dt.date(2024, int(mes or hoje.month), int(dia or hoje.day))   # 2024: tem 29/2
    except ValueError:
        return Resultado(False, "Essa data não existe.")
    eventos = []
    if plugin.configuracao("neste_dia_internet", True):
        try:
            eventos = neste_dia(data)
        except Exception:
            eventos = []
    if not eventos:
        _a, texto = curiosidade_qualquer("historia")
        return Resultado(True, f"Não consegui ver a história de hoje, mas uma curiosidade: {texto}",
                         dados={"offline": True})
    ano, texto = _sorte.choice(eventos)
    quando = "Hoje" if (data.month, data.day) == (hoje.month, hoje.day) else \
        f"Em {data.day} de {MESES[data.month - 1]}"
    plugin.mostrar(f"📅 {ano}: {texto}")
    if texto.startswith(("É ", "São ")):                # "é assinado...", "são criados..."
        texto = texto[0].lower() + texto[1:]
    return Resultado(True, f"{quando}, em {ano}: {texto}", dados={"ano": ano, "eventos": eventos})


# ---------------------------------------------------------------- curiosidade do dia na ilha

@plugin.ao("acordou")
def acordou(**_dados):
    if not plugin.configuracao("fato_ao_acordar", False):
        return
    hoje = dt.date.today().isoformat()
    if plugin.config.ler("ultimo_fato_dia", "") == hoje:
        return
    plugin.config.salvar(ultimo_fato_dia=hoje)
    _a, texto = curiosidade_qualquer()
    plugin.mostrar(f"💡 Você sabia? {texto}")
