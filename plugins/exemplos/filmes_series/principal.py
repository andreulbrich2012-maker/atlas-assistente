# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Filmes e séries.

- Onde assistir: API pública do JustWatch (sem login), streamings do Brasil.
- Assistir: abre o link do título no streaming que o usuário assina (configurações) no
  navegador. Na TV quem cuida é o plugin TV (assistir_na_tv); aqui é o PC.
- Continuar a série: caderninho local (<dados>/series.json) com o último episódio visto; o
  próximo vem da lista de episódios do TVmaze (grátis, sem chave). Sem internet, soma 1.
- Próximo episódio: TVmaze (data de estreia). Lista "quero ver": local.
Nada sai do PC além das buscas pelo nome do título.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

AGENTE = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
URL_JW = "https://apis.justwatch.com/graphql"
URL_TVMAZE = "https://api.tvmaze.com/singlesearch/shows"
CONSULTA = """query Busca($pais: Country!, $lingua: Language!, $texto: String!, $n: Int!) {
  popularTitles(country: $pais, first: $n, filter: {searchQuery: $texto}) {
    edges { node { objectType
      content(country: $pais, language: $lingua) { title originalTitle originalReleaseYear }
      offers(country: $pais, platform: WEB) {
        monetizationType presentationType standardWebURL package { technicalName clearName } } } } } }"""

# chave da configuração -> (nome falado, pacotes do JustWatch, busca do site)
SERVICOS = {
    "netflix": ("Netflix", {"netflix", "netflixbasicwithads"}, "https://www.netflix.com/search?q="),
    "prime": ("Prime Video", {"amazonprime", "amazonprimevideo"},
              "https://www.primevideo.com/search/ref=atv_nb_sug?phrase="),
    "disney": ("Disney+", {"disneyplus"}, "https://www.disneyplus.com/pt-br/search?q="),
    "max": ("HBO Max", {"max", "hbomax"}, "https://play.hbomax.com/search?q="),
    "globoplay": ("Globoplay", {"globoplay"}, "https://globoplay.globo.com/busca/?q="),
}
ASSINATURA = ("FLATRATE", "ADS", "FREE")
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]


class SemInternet(Exception):
    pass


def pedir(url: str, corpo: dict | None = None, tempo: float = 8.0):
    """GET (ou POST JSON) que devolve JSON. Erro de rede vira SemInternet. Os testes trocam."""
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(url, data=dados, headers={
        "User-Agent": AGENTE, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise SemInternet(str(e)) from e
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def abrir(url: str):
    subprocess.Popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def hoje() -> date:
    return date.today()


def _normal(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


# ------------------------------------------------------------------ caderninho
_trava = threading.Lock()


def _ler() -> dict:
    try:
        d = json.loads((plugin.pasta / "series.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _gravar(d: dict):
    arq = plugin.pasta / "series.json"
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def _assina() -> list:
    return [k for k in SERVICOS if plugin.configuracao(k, k == "netflix")]


# ------------------------------------------------------------------ JustWatch
def buscar_titulo(titulo: str) -> dict | None:
    """{"nome", "ano", "serie", "ofertas": [{servico|None, nome, tipo, url}]} ou None."""
    bruto = pedir(URL_JW, {"query": CONSULTA, "variables": {
        "pais": "BR", "lingua": "pt-BR", "texto": titulo, "n": 5}})
    try:
        nos = [e["node"] for e in bruto["data"]["popularTitles"]["edges"]]
    except (KeyError, TypeError):
        return None
    nos = [n for n in nos if (n.get("content") or {}).get("title")]
    if not nos:
        return None
    alvo = _normal(titulo)
    no = next((n for n in nos if alvo in (_normal(n["content"]["title"]),
                                          _normal(n["content"].get("originalTitle") or ""))),
              nos[0])
    ofertas, vistos = [], set()
    for o in no.get("offers") or []:
        pac = ((o.get("package") or {}).get("technicalName") or "").lower()
        servico = next((k for k, (_, pacs, _) in SERVICOS.items() if pac in pacs), None)
        nome = SERVICOS[servico][0] if servico else (o.get("package") or {}).get("clearName", pac)
        tipo = "assinatura" if o.get("monetizationType") in ASSINATURA else "aluguel"
        if (nome, tipo) in vistos:
            continue
        vistos.add((nome, tipo))
        ofertas.append({"servico": servico, "nome": nome, "tipo": tipo,
                        "url": o.get("standardWebURL", "")})
    c = no["content"]
    return {"nome": c["title"], "ano": c.get("originalReleaseYear"),
            "serie": no.get("objectType") == "SHOW", "ofertas": ofertas}


FEMININOS = {"Netflix", "HBO Max", "Apple TV", "Claro tv+", "Pluto TV", "Crunchyroll"}


def _no(nome: str) -> str:
    """'Netflix' -> 'na Netflix'; 'Globoplay' -> 'no Globoplay'."""
    return ("na " if nome in FEMININOS else "no ") + nome


def _lista_falada(nomes: list, artigo: bool = False) -> str:
    nomes = list(dict.fromkeys(nomes))
    if artigo:
        nomes = [_no(n) for n in nomes]
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


@plugin.ferramenta(
    descricao="Diz em qual streaming do Brasil dá para assistir um filme, série, anime ou "
              "desenho ('onde eu assisto X?', 'X tá na Netflix?'), e se é de graça, na "
              "assinatura ou só alugando. Não abre nada.",
    parametros={"titulo": {"type": "string"}}, obrigatorios=["titulo"], tempo_maximo=12)
def onde_assistir(titulo: str) -> Resultado:
    try:
        achado = buscar_titulo(titulo)
    except SemInternet:
        return Resultado(False, "Estou sem internet para procurar onde passa.")
    if not achado:
        return Resultado(False, f"Não achei {titulo} em nenhum streaming do Brasil.")
    nome = achado["nome"] + (f" ({achado['ano']})" if achado.get("ano") else "")
    inclusos = [o["nome"] for o in achado["ofertas"] if o["tipo"] == "assinatura"]
    aluga = [o["nome"] for o in achado["ofertas"] if o["tipo"] == "aluguel"]
    if not inclusos and not aluga:
        return Resultado(True, f"{nome} não está em nenhum streaming do Brasil agora.",
                         dados=achado)
    partes = []
    if inclusos:
        partes.append(f"{nome} está {_lista_falada(inclusos, True)}")
        tem = [o["nome"] for o in achado["ofertas"]
               if o["tipo"] == "assinatura" and o["servico"] in _assina()]
        if tem:
            partes.append("Você assina " + _lista_falada(tem))
    if aluga:
        partes.append(("Para alugar ou comprar: " if inclusos else
                       f"{nome} só dá para alugar ou comprar: ") + _lista_falada(aluga))
    return Resultado(True, ". ".join(partes) + ".", dados=achado)


def _abrir_no_servico(titulo: str, servico: str = "") -> tuple[bool, str, dict]:
    """(ok, frase, dados). Abre o link do título num serviço que ele assina."""
    servicos = [servico] if servico else _assina()
    achado = buscar_titulo(titulo)
    if achado:
        for s in servicos:
            o = next((o for o in achado["ofertas"]
                      if o["servico"] == s and o["tipo"] == "assinatura" and o["url"]), None)
            if o:
                abrir(o["url"])
                return True, f"Abri {achado['nome']} {_no(o['nome'])}.", {
                    "nome": achado["nome"], "servico": s, "url": o["url"]}
        inclusos = [o["nome"] for o in achado["ofertas"] if o["tipo"] == "assinatura"]
        if inclusos:
            return False, (f"{achado['nome']} está {_lista_falada(inclusos, True)}, que não "
                           "está nas suas assinaturas. Pergunte se quer abrir mesmo assim."), achado
        return False, f"{achado['nome']} não está em nenhum streaming que você tem.", achado
    if servicos:
        s = servicos[0]
        abrir(SERVICOS[s][2] + urllib.parse.quote_plus(titulo))
        return True, f"Abri a busca de {titulo} {_no(SERVICOS[s][0])}.", {"servico": s}
    return False, f"Não achei {titulo}.", {}


@plugin.ferramenta(
    descricao="Abre a página do filme ou série no streaming que o usuário assina, no navegador "
              "normal do PC (não dá play). Se existir a ferramenta assistir (Navegador do "
              "Atlas, que dá play sozinho), prefira ela; para a TV, as ferramentas da TV. Para "
              "continuar a série de onde parou, continuar_serie.",
    parametros={"titulo": {"type": "string"},
                "servico": {"type": "string", "enum": list(SERVICOS),
                            "description": "Só se ele disser onde."}},
    obrigatorios=["titulo"], tempo_maximo=12, nome="abrir_no_streaming")
def assistir(titulo: str, servico: str = "") -> Resultado:
    try:
        ok, frase, dados = _abrir_no_servico(titulo, servico)
    except SemInternet:
        return Resultado(False, "Estou sem internet para abrir o streaming.")
    return Resultado(ok, frase, dados=dados)


# ------------------------------------------------------------------ séries
def _chave(nome: str) -> str:
    return _normal(nome)


def _tvmaze(serie: str) -> dict | None:
    return pedir(URL_TVMAZE + "?" + urllib.parse.urlencode(
        [("q", serie), ("embed[]", "episodes"), ("embed[]", "nextepisode")]))


def _proximo(eps: list, temporada: int, episodio: int) -> dict | None:
    ordem = sorted((e for e in eps if e.get("season") and e.get("number")),
                   key=lambda e: (e["season"], e["number"]))
    return next((e for e in ordem if (e["season"], e["number"]) > (temporada, episodio)), None)


@plugin.ferramenta(
    descricao="Guarda em que episódio o usuário parou numa série ('parei no episódio 5 da "
              "segunda temporada de Stranger Things', 'terminei o 3', 'vi até o fim da "
              "temporada 1'). Sem temporada dita, use a que já estava guardada (ou 1).",
    parametros={"serie": {"type": "string"},
                "temporada": {"type": "integer", "minimum": 1},
                "episodio": {"type": "integer", "minimum": 0,
                             "description": "O último episódio que ele VIU."}},
    obrigatorios=["serie", "episodio"], nivel="avisa", tempo_maximo=5)
def marcar_episodio(serie: str, episodio: int, temporada: int = 0) -> Resultado:
    with _trava:
        d = _ler()
        series = d.setdefault("series", {})
        chave = _chave(serie)
        atual = series.get(chave, {"nome": serie.strip()})
        atual.update(temporada=int(temporada or atual.get("temporada") or 1),
                     episodio=int(episodio), quando=int(time.time()))
        series[chave] = atual
        d["ultima"] = chave
        _gravar(d)
    return Resultado(True, f"Guardei: {atual['nome']}, temporada {atual['temporada']}, "
                           f"episódio {atual['episodio']}.", verificado=True)


@plugin.ferramenta(
    descricao="Continua uma série de onde o usuário parou ('continua a série', 'bota o próximo "
              "de Stranger Things'): diz qual é o próximo episódio e abre a série no "
              "streaming. Sem série dita = a última que ele estava vendo. Depois que ele "
              "disser que viu, use marcar_episodio.",
    parametros={"serie": {"type": "string", "description": "Vazio = a última."}},
    tempo_maximo=15)
def continuar_serie(serie: str = "") -> Resultado:
    d = _ler()
    series = d.get("series", {})
    chave = _chave(serie) if serie else d.get("ultima", "")
    guardada = series.get(chave)
    if guardada is None and serie:
        chave = next((k for k in series if chave in k or k in chave), "")
        guardada = series.get(chave)
    if guardada is None:
        if serie:
            return Resultado(False, f"Não sei onde você parou em {serie}. Pergunte em qual "
                                    "episódio ele está.")
        return Resultado(False, "Ainda não sei de nenhuma série que você está vendo.")
    nome, t, e = guardada["nome"], guardada.get("temporada", 1), guardada.get("episodio", 0)
    prox_txt = f"temporada {t}, episódio {e + 1}"
    try:
        show = _tvmaze(nome)
        prox = _proximo(((show or {}).get("_embedded") or {}).get("episodes") or [], t, e)
        if show and prox is None:
            return Resultado(True, f"Você já viu tudo de {nome} até o último episódio que saiu.",
                             dados={"serie": nome})
        if prox:
            prox_txt = f"temporada {prox['season']}, episódio {prox['number']}"
            if prox.get("name"):
                prox_txt += f", {prox['name']}"
        ok, frase, dados = _abrir_no_servico(nome, guardada.get("servico", ""))
    except SemInternet:
        return Resultado(True, f"Você parou em {nome}, temporada {t}, episódio {e}. O próximo é "
                               f"o {e + 1}. Estou sem internet para abrir o streaming.")
    if ok and dados.get("servico"):
        with _trava:
            d = _ler()
            d.setdefault("series", {}).setdefault(chave, guardada)["servico"] = dados["servico"]
            d["ultima"] = chave
            _gravar(d)
    return Resultado(ok, f"Agora é {prox_txt}. {frase}", dados={"serie": nome, **dados})


def _data_falada(iso: str) -> str:
    try:
        dia = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    diff = (dia - hoje()).days
    if diff == 0:
        return "hoje"
    if diff == 1:
        return "amanhã"
    if 1 < diff < 7:
        return ["na segunda", "na terça", "na quarta", "na quinta", "na sexta", "no sábado",
                "no domingo"][dia.weekday()]
    ano = f" de {dia.year}" if dia.year != hoje().year else ""
    return f"em {dia.day} de {MESES[dia.month - 1]}{ano}"


@plugin.ferramenta(
    descricao="Diz quando sai o próximo episódio de uma série ou se ela já acabou ('quando "
              "sai o próximo de The Last of Us?', 'Stranger Things acabou?').",
    parametros={"serie": {"type": "string"}}, obrigatorios=["serie"], tempo_maximo=10)
def proximo_episodio(serie: str) -> Resultado:
    try:
        show = _tvmaze(serie)
    except SemInternet:
        return Resultado(False, "Estou sem internet para ver isso.")
    if not show:
        return Resultado(False, f"Não achei a série {serie}.")
    nome = show.get("name") or serie
    prox = (show.get("_embedded") or {}).get("nextepisode")
    if prox and prox.get("airdate"):
        return Resultado(True, f"O próximo de {nome} (temporada {prox['season']}, episódio "
                               f"{prox['number']}) sai {_data_falada(prox['airdate'])}.",
                         dados=prox)
    if show.get("status") == "Ended":
        return Resultado(True, f"{nome} já acabou: não tem episódio novo.")
    return Resultado(True, f"{nome} ainda não tem data para o próximo episódio.")


# ------------------------------------------------------------------ lista "quero ver"
@plugin.ferramenta(
    descricao="A lista do que o usuário quer assistir: adicionar ('quero ver Duna depois'), "
              "ver ('o que eu queria assistir?') ou tirar ('já vi Duna, tira da lista').",
    parametros={"acao": {"type": "string", "enum": ["adicionar", "ver", "tirar"]},
                "titulo": {"type": "string"}},
    obrigatorios=["acao"], nivel="avisa", tempo_maximo=5)
def lista_para_assistir(acao: str, titulo: str = "") -> Resultado:
    with _trava:
        d = _ler()
        lista = d.setdefault("lista", [])
        if acao == "ver":
            if not lista:
                return Resultado(True, "Sua lista para assistir está vazia.", verificado=True)
            return Resultado(True, "Na sua lista: " + _lista_falada(lista) + ".",
                             dados=list(lista), verificado=True)
        titulo = (titulo or "").strip()
        if not titulo:
            return Resultado(False, "Qual título?")
        achado = next((x for x in lista if _normal(x) == _normal(titulo)), None)
        if acao == "adicionar":
            if achado:
                return Resultado(True, f"{achado} já está na lista.")
            lista.append(titulo)
            _gravar(d)
            return Resultado(True, f"Pus {titulo} na sua lista.", verificado=True)
        achado = achado or next((x for x in lista if _normal(titulo) in _normal(x)), None)
        if not achado:
            return Resultado(False, f"{titulo} não estava na lista.")
        lista.remove(achado)
        _gravar(d)
        return Resultado(True, f"Tirei {achado} da lista.", verificado=True)
