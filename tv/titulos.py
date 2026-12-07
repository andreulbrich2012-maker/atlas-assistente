"""Achar o número do título no streaming sem abrir o Chrome do Atlas.

1. Caderninho: <DADOS>/tv_titulos.json guarda {título normalizado -> serviço, número, tipo,
   nome certo}. O mesmo pedido de novo abre direto, sem pesquisar nada.
2. Busca leve: a API pública do JustWatch (sem login, ~0,5 s) diz em quais streamings do
   Brasil o título está, com o link que já tem o número da Netflix/Disney/Prime.
Só se os dois não acharem, o assistir_na_tv cai no Chrome do Atlas como antes.
"""
import json
import logging
import re
import threading
import time
from pathlib import Path

import requests

from executor.ferramentas import navegador_texto as nt
from executor.ferramentas._comum import normalizar

log = logging.getLogger("atlas.tv")

_TRAVA = threading.Lock()


# ---------------------------------------------------------------- número no link
_PADROES = {"netflix": r"(?:/(?:watch|title)/|[?&]jbv=)(\d+)",
            "disney": r"(?:entity-|/movies/[^/]+/|/series/[^/]+/|/video/)([\w-]+)",
            "prime": r"(?:[?&]gti=|detail/|dp/)([\w.-]+)"}


def numero_do_link(servico: str, url: str) -> str | None:
    m = re.search(_PADROES[servico], url or "")
    return m.group(1) if m else None


# ---------------------------------------------------------------- caderninho
def _arquivo(pasta: Path | None = None) -> Path:
    if pasta is None:
        from config import ajustes
        pasta = ajustes.DADOS
    return Path(pasta) / "tv_titulos.json"


def _chave(texto: str) -> str:
    return nt.titulo_normal(normalizar(texto or ""))


def _ler(pasta=None) -> dict:
    try:
        dados = json.loads(_arquivo(pasta).read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}


def _gravar(dados: dict, pasta=None):
    arq = _arquivo(pasta)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def lembrar(pedido: str, servicos: list, pasta=None) -> dict | None:
    """O título guardado para esse pedido, se estiver num dos serviços aceitos."""
    chave = _chave(pedido)
    if not chave:
        return None
    with _TRAVA:
        item = _ler(pasta).get(chave)
    if item and item.get("servico") in servicos and item.get("numero"):
        return item
    return None


def guardar(nomes: list, servico: str, numero: str, tipo: str, nome: str, pasta=None):
    """Guarda o título com todos os jeitos que ele foi pedido (e o nome certo)."""
    item = {"servico": servico, "numero": numero, "tipo": tipo, "nome": nome,
            "quando": int(time.time())}
    with _TRAVA:
        dados = _ler(pasta)
        for n in [*nomes, nome]:
            if _chave(n):
                dados[_chave(n)] = item
        _gravar(dados, pasta)


def esquecer(servico: str, numero: str, pasta=None):
    """O código guardado não abriu: apaga todas as entradas dele."""
    with _TRAVA:
        dados = _ler(pasta)
        novos = {k: v for k, v in dados.items()
                 if not (v.get("servico") == servico and v.get("numero") == numero)}
        if len(novos) != len(dados):
            _gravar(novos, pasta)


# ---------------------------------------------------------------- busca leve (JustWatch)
LIGADA = True               # o plugin desliga quando o usuário quer só o Chrome
URL_JW = "https://apis.justwatch.com/graphql"
TEMPO_JW = 4
_CONSULTA = """query Busca($pais: Country!, $lingua: Language!, $texto: String!, $n: Int!) {
  popularTitles(country: $pais, first: $n, filter: {searchQuery: $texto}) {
    edges { node { objectType
      content(country: $pais, language: $lingua) { title originalTitle }
      offers(country: $pais, platform: WEB) {
        monetizationType presentationType standardWebURL package { technicalName clearName } } } } } }"""

ASSINATURA = ("FLATRATE", "ADS")
# pacotes do JustWatch que são o próprio streaming, com ou sem anúncio (os canais dentro do
# Prime, tipo "amazoncrunchyroll", são outra assinatura e ficam de fora)
PREFIXOS = {"netflix": ("netflix",), "disney": ("disneyplus",), "prime": ("amazonprime",)}


def servico_do_pacote(tecnico: str) -> str | None:
    tecnico = (tecnico or "").lower()
    return next((s for s, ps in PREFIXOS.items() if tecnico.startswith(ps)), None)


def _pedir_justwatch(texto: str) -> dict | None:
    """Resposta crua da API (separada para os testes trocarem por uma gravada)."""
    resp = requests.post(URL_JW, timeout=TEMPO_JW,
                         json={"query": _CONSULTA,
                               "variables": {"pais": "BR", "lingua": "pt-BR", "texto": texto, "n": 6}},
                         headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    resp.raise_for_status()
    return resp.json()


def _serie(tipo: str) -> bool | None:
    t = normalizar(tipo or "")
    if not t:
        return None
    return t in ("serie", "anime", "desenho")


def buscar_leve(titulo: str, tipo: str, alternativo: str, servicos: list) -> dict:
    """{"estado": "achou", servico, numero, nome, tipo} | {"estado": "duvida", opcoes} |
    {"estado": "fora", nome, onde (outros streamings), meus (streamings do usuário fora dos
    pedidos), alugar} | {"estado": "nada"} (não conhece o título).
    Nunca levanta erro: sem internet ou API fora do ar vira "nada" (e o Chrome tenta)."""
    if not LIGADA:
        return {"estado": "nada"}
    try:
        bruto = _pedir_justwatch(titulo)
        nos = [e["node"] for e in bruto["data"]["popularTitles"]["edges"]]
    except Exception as e:
        log.info("assistir_na_tv: busca leve falhou (%s); vai pelo Chrome.", e)
        return {"estado": "nada"}
    serie = _serie(tipo)
    if serie is not None:
        do_tipo = [n for n in nos if (n.get("objectType") == "SHOW") == serie]
        nos = do_tipo or nos
    cands = []
    for i, n in enumerate(nos):
        c = n.get("content") or {}
        if c.get("title"):
            cands.append({"nome": c["title"].strip(), "original": (c.get("originalTitle") or "").strip(),
                          "i": i})
    melhor, opcoes = nt.escolher(titulo, cands, alternativo)
    if melhor is None and not opcoes:
        orig = [dict(c, nome=c["original"]) for c in cands if c["original"]]
        melhor, opcoes = nt.escolher(alternativo or titulo, orig, titulo)
        if melhor:
            melhor = next(c for c in cands if c["i"] == melhor["i"])
    if opcoes:
        return {"estado": "duvida", "opcoes": opcoes}
    if melhor is None:
        return {"estado": "nada"}
    # a melhor imagem primeiro: a Netflix às vezes lista um número velho só na oferta SD
    qualidade = {"_4K": 0, "HD": 1, "SD": 2}
    ofertas = sorted(nos[melhor["i"]].get("offers") or [],
                     key=lambda o: qualidade.get(o.get("presentationType"), 3))
    for servico in servicos:
        for o in ofertas:
            pacote = ((o.get("package") or {}).get("technicalName") or "").lower()
            if servico_do_pacote(pacote) == servico and o.get("monetizationType") in ASSINATURA:
                numero = numero_do_link(servico, o.get("standardWebURL", ""))
                if numero:
                    return {"estado": "achou", "servico": servico, "numero": numero,
                            "nome": melhor["nome"],
                            "tipo": "serie" if nos[melhor["i"]].get("objectType") == "SHOW" else "filme"}
    # o JustWatch conhece o título, mas ele não está nos streamings pedidos: diz onde está
    onde, meus, alugar = [], [], False
    for o in ofertas:
        pacote = o.get("package") or {}
        tecnico = (pacote.get("technicalName") or "").lower()
        if o.get("monetizationType") in ("RENT", "BUY"):
            alugar = True
            continue
        if o.get("monetizationType") not in ASSINATURA + ("FREE",):
            continue
        dono = servico_do_pacote(tecnico)
        if dono:
            if dono not in meus:
                meus.append(dono)
            continue
        nome = re.sub(r"\s+(Amazon Channel|Standard with Ads|with Ads)$", "",
                      (pacote.get("clearName") or "").strip())
        if nome and nome not in onde:
            onde.append(nome)
    return {"estado": "fora", "nome": melhor["nome"], "onde": onde[:3], "meus": meus,
            "alugar": alugar}
