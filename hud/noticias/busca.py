"""Busca as notícias do dia por RSS, grátis e sem chave de API.

Fontes:
  Google Notícias  tópico Tecnologia em pt-BR (a seleção editorial do dia)
  Bing Notícias    buscas dos interesses do usuário (ajustes.NOTICIAS_INTERESSES) e da cidade
                   (ajustes.NOTICIAS_LOCAL). O Bing já traz o link de verdade e uma miniatura.

O link do Google é um redirecionamento do próprio Google: para achar a página de verdade
(e a foto), procuramos a mesma manchete no Bing Notícias.

Só as notícias escolhidas são "enriquecidas": a página é baixada (no máximo 400 KB) para
pegar a og:image e um pedaço do texto (o resumo maior sai dele, não da imaginação do Haiku).
A foto vai para um cache pequeno em ~/.atlas/noticias/imagens (as mais velhas saem sozinhas).

Tudo com timeout curto: o PC é fraco e a internet pode estar ruim. Nenhum erro sobe daqui
(quem chama recebe listas vazias ou campos em branco).
"""
from __future__ import annotations

import concurrent.futures as cf
import difflib
import email.utils
import hashlib
import html
import logging
import re
import time
import unicodedata
import urllib.parse as up
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass

import requests

from config import ajustes

log = logging.getLogger("atlas.noticias")

TIMEOUT = (3.0, 5.0)              # conectar, ler
LIMITE_PAGINA = 400_000           # bytes lidos de cada página de notícia
LIMITE_IMAGEM = 3_000_000
CACHE_MAX = 40                    # fotos guardadas
CACHE_DIAS = 3
IDADE_TEC_H = 36                  # horas: notícia de tecnologia mais velha que isso não entra
IDADE_LOCAL_H = 72
AGENTE = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/131.0 Safari/537.36")

GOOGLE_TEC = ("https://news.google.com/rss/headlines/section/topic/TECHNOLOGY"
              "?hl=pt-BR&gl=BR&ceid=BR:pt-419")


def url_google_busca(termo: str) -> str:
    return ("https://news.google.com/rss/search?q=" + up.quote_plus(f'"{termo}" when:2d')
            + "&hl=pt-BR&gl=BR&ceid=BR:pt-419")


def url_bing(termo: str) -> str:
    return ("https://www.bing.com/news/search?q=" + up.quote_plus(termo)
            + "&format=rss&setlang=pt-BR&cc=BR&mkt=pt-BR")


@dataclass
class Noticia:
    titulo: str
    fonte: str = ""
    link: str = ""                # página de verdade (vazio enquanto só tiver o do Google)
    link_rss: str = ""            # o link como veio no RSS
    quando: float = 0.0           # segundos desde 1970 (0 = sem data)
    descricao: str = ""
    imagem_url: str = ""
    tipo: str = "tecnologia"      # "tecnologia" ou "local"
    origem: str = ""              # "google", "bing"
    imagem: str = ""              # arquivo da foto no cache (depois de enriquecer)
    texto: str = ""               # pedaço do texto da página
    manchete: str = ""            # o que vai no cartão (o Haiku encurta)
    curto: str = ""               # UMA frase falada ao aparecer
    longo: str = ""               # o resumo maior (clique no cartão)

    def para_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def de_dict(cls, d: dict) -> "Noticia":
        campos = cls.__dataclass_fields__
        return cls(**{k: v for k, v in d.items() if k in campos})


# ------------------------------------------------------------------ texto
def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def limpar_html(texto: str) -> str:
    texto = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", texto or "", flags=re.S | re.I)
    texto = re.sub(r"<[^>]+>", " ", texto)
    return " ".join(html.unescape(texto).split())


def parecidas(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, normalizar(a), normalizar(b)).ratio()


def _data(texto: str) -> float:
    try:
        return email.utils.parsedate_to_datetime(texto).timestamp()
    except Exception:
        return 0.0


def idade_texto(quando: float, agora: float | None = None) -> str:
    """'há 3 h', 'há 20 min', 'ontem' (para o rodapé do cartão)."""
    if not quando:
        return ""
    s = max(0.0, (agora or time.time()) - quando)
    if s < 3600:
        return f"há {max(1, int(s // 60))} min"
    if s < 24 * 3600:
        return f"há {int(s // 3600)} h"
    return "ontem" if s < 48 * 3600 else f"há {int(s // 86400)} dias"


# ------------------------------------------------------------------ RSS
def ler_rss(xml: str | bytes, tipo: str = "tecnologia") -> list[Noticia]:
    """Itens de um RSS do Google Notícias ou do Bing Notícias."""
    try:
        raiz = ET.fromstring(xml)
    except ET.ParseError as e:
        log.info("RSS quebrado: %s", e)
        return []
    saida = []
    for item in raiz.iter("item"):
        campos = {}
        for filho in item:
            nome = filho.tag.split("}")[-1].lower()     # News:Image -> image
            campos.setdefault(nome, filho)
        titulo = html.unescape((campos["title"].text or "").strip()) if "title" in campos else ""
        if not titulo:
            continue
        link = (campos["link"].text or "").strip() if "link" in campos else ""
        fonte = ""
        if "source" in campos:
            fonte = (campos["source"].text or "").strip()
            if fonte.islower():                     # o Bing manda "tecmundo": "Tecmundo"
                fonte = fonte[:1].upper() + fonte[1:]
        n = Noticia(titulo=titulo, fonte=fonte, link_rss=link, tipo=tipo,
                    quando=_data(campos["pubdate"].text) if "pubdate" in campos else 0.0)
        if "news.google.com" in link:
            n.origem = "google"
            if fonte and n.titulo.endswith(" - " + fonte):        # "Manchete - G1"
                n.titulo = n.titulo[: -len(fonte) - 3].rstrip()
        else:
            n.origem = "bing" if "bing.com" in link else "rss"
            real = up.parse_qs(up.urlparse(link).query).get("url")
            n.link = real[0] if real else link
            if not n.fonte and n.link:
                n.fonte = up.urlparse(n.link).netloc.removeprefix("www.")
        if "description" in campos:
            desc = limpar_html(campos["description"].text or "")
            if n.origem != "google":                       # a do Google só repete a manchete
                n.descricao = desc[:400]
        if "image" in campos and campos["image"].text:
            n.imagem_url = campos["image"].text.strip()
        saida.append(n)
    return saida


def _sessao() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": AGENTE, "Accept-Language": "pt-BR,pt;q=0.9"})
    return s


def baixar(sessao, url: str, limite: int = LIMITE_PAGINA, timeout=TIMEOUT):
    """(bytes, content-type, url final) lendo no máximo `limite` bytes; None se falhar."""
    try:
        with sessao.get(url, timeout=timeout, stream=True, allow_redirects=True) as r:
            if r.status_code != 200:
                return None
            partes, total = [], 0
            for pedaco in r.iter_content(16384):
                partes.append(pedaco)
                total += len(pedaco)
                if total >= limite:
                    break
            return b"".join(partes), r.headers.get("content-type", ""), r.url
    except Exception as e:      # noqa: BLE001 — sem internet, timeout, SSL...
        log.info("Não baixei %s: %s", url[:90], e)
        return None


def _feeds() -> list[tuple[str, str]]:
    feeds = [(GOOGLE_TEC, "tecnologia")]
    feeds += [(url_bing(t), "tecnologia") for t in getattr(ajustes, "NOTICIAS_INTERESSES", [])]
    local = getattr(ajustes, "NOTICIAS_LOCAL", "")
    if local:
        feeds += [(url_bing(local), "local"), (url_google_busca(local), "local")]
    return feeds


def buscar(sessao=None, agora: float | None = None, feeds=None) -> list[Noticia]:
    """Candidatas do dia (sem repetir manchete), das mais novas para as mais velhas."""
    sessao = sessao or _sessao()
    agora = agora or time.time()
    feeds = feeds if feeds is not None else _feeds()

    def um(par):
        url, tipo = par
        r = baixar(sessao, url, limite=1_500_000)
        return ler_rss(r[0], tipo) if r else []

    todas = []
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        for lista in ex.map(um, feeds):
            todas.extend(lista)
    saida, vistos = [], []
    for n in sorted(todas, key=lambda n: -n.quando):
        limite = (IDADE_LOCAL_H if n.tipo == "local" else IDADE_TEC_H) * 3600
        if n.quando and agora - n.quando > limite:
            continue
        chave = normalizar(n.titulo)
        if any(difflib.SequenceMatcher(None, chave, v).ratio() > 0.8 for v in vistos):
            continue
        vistos.append(chave)
        saida.append(n)
    log.info("Notícias: %d candidatas (%d locais).", len(saida),
             sum(1 for n in saida if n.tipo == "local"))
    return saida


# ------------------------------------------------------------------ página e foto
_META = re.compile(r"<meta\b[^>]*>", re.I)
_ATRIB = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')


def metas(pagina: str) -> dict:
    """{'og:image': ..., 'og:description': ..., 'twitter:image': ...} da página."""
    saida = {}
    for tag in _META.findall(pagina[:200_000]):
        attrs = {m.group(1).lower(): html.unescape(m.group(3) if m.group(3) is not None else m.group(4))
                 for m in _ATRIB.finditer(tag)}
        chave = (attrs.get("property") or attrs.get("name") or "").lower()
        if chave and "content" in attrs:
            saida.setdefault(chave, attrs["content"].strip())
    return saida


def texto_da_pagina(pagina: str, limite: int = 2500) -> str:
    """Os parágrafos de verdade da notícia (os curtinhos de menu e rodapé ficam de fora)."""
    corpo = re.sub(r"<(script|style|nav|footer|header|aside)[^>]*>.*?</\1>", " ", pagina,
                   flags=re.S | re.I)
    saida, total = [], 0
    for p in re.findall(r"<p\b[^>]*>(.*?)</p>", corpo, flags=re.S | re.I):
        t = limpar_html(p)
        if len(t) < 60 or "cookie" in t.lower():
            continue
        saida.append(t)
        total += len(t)
        if total >= limite:
            break
    return " ".join(saida)[:limite]


def pasta_imagens():
    p = ajustes.DADOS / "noticias" / "imagens"
    p.mkdir(parents=True, exist_ok=True)
    return p


def limpar_cache(pasta=None):
    pasta = pasta or pasta_imagens()
    arquivos = sorted(pasta.glob("*.jpg"), key=lambda a: a.stat().st_mtime, reverse=True)
    velho = time.time() - CACHE_DIAS * 86400
    for i, a in enumerate(arquivos):
        if i >= CACHE_MAX or a.stat().st_mtime < velho:
            try:
                a.unlink()
            except OSError:
                pass


def guardar_imagem(sessao, url: str) -> str:
    """Baixa a foto, reduz para 640 px de largura e guarda em JPEG. Devolve o caminho ou ''."""
    if not url:
        return ""
    destino = pasta_imagens() / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".jpg")
    if destino.exists() and destino.stat().st_size > 0:
        return str(destino)
    r = baixar(sessao, url, limite=LIMITE_IMAGEM)
    if not r or (r[1] and not r[1].startswith("image")):
        return ""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    img = QImage()
    if not img.loadFromData(r[0]) or img.width() < 120 or img.height() < 80:
        return ""
    if img.width() > 640:
        img = img.scaledToWidth(640, Qt.SmoothTransformation)
    if not img.save(str(destino), "JPG", 84):
        return ""
    return str(destino)


def achar_no_bing(sessao, n: Noticia) -> Noticia | None:
    """A mesma manchete no Bing Notícias (para o link de verdade de uma notícia do Google)."""
    r = baixar(sessao, url_bing(n.titulo[:150]), limite=600_000)
    if not r:
        return None
    melhor, nota = None, 0.0
    for c in ler_rss(r[0], n.tipo):
        v = parecidas(c.titulo, n.titulo)
        if v > nota:
            melhor, nota = c, v
    return melhor if nota >= 0.62 else None


def enriquecer(n: Noticia, sessao=None) -> Noticia:
    """Link de verdade, foto (og:image) e um pedaço do texto. Nunca levanta erro."""
    sessao = sessao or _sessao()
    try:
        if not n.link and n.origem == "google":
            igual = achar_no_bing(sessao, n)
            if igual is not None:
                n.link = igual.link
                n.imagem_url = n.imagem_url or igual.imagem_url
                n.descricao = n.descricao or igual.descricao
        foto = ""
        if n.link:
            r = baixar(sessao, n.link)
            if r:
                pagina = r[0].decode("utf-8", "replace")
                m = metas(pagina)
                foto = m.get("og:image") or m.get("twitter:image") or m.get("og:image:url") or ""
                if foto:
                    foto = up.urljoin(r[2], foto)
                n.texto = texto_da_pagina(pagina)
                n.descricao = n.descricao or m.get("og:description", "")[:400]
        n.imagem = guardar_imagem(sessao, foto)
        if not n.imagem and n.imagem_url:          # a miniatura do Bing, maior
            url = n.imagem_url + ("&" if "?" in n.imagem_url else "?") + "w=640&h=360&c=14"
            n.imagem = guardar_imagem(sessao, url)
    except Exception:
        log.exception("Não enriqueci a notícia %s", n.titulo[:60])
    return n


def enriquecer_todas(lista: list[Noticia], sessao=None) -> list[Noticia]:
    sessao = sessao or _sessao()
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(lambda n: enriquecer(n, sessao), lista))
    limpar_cache()
    return lista


__all__ = ["Noticia", "buscar", "enriquecer", "enriquecer_todas", "ler_rss", "idade_texto"]
