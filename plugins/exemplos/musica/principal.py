# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Música: música (YouTube Music, YouTube, Spotify), rádios do Brasil, podcasts
e sons para focar e dormir.

- Música: acha o primeiro vídeo da busca do YouTube (sem chave) e abre no navegador, que já
  começa a tocar. No Spotify só abre a busca: tocar pede a conta Premium ligada.
- Rádio: Radio Browser (api.radio-browser.info, grátis e aberta), toca o stream no VLC (cvlc,
  que aparece no controle de mídia: "pausa" funciona) ou no ffplay.
- Podcast: busca do iTunes (grátis, sem chave) -> feed RSS -> último episódio.
- Sons para relaxar: chuva, mar, ruído branco/rosa/marrom e ventilador são GERADOS no PC pelo
  ffplay (funcionam sem internet); "lofi" é uma rádio de lofi.

Pausar, pular e "o que está tocando" continuam nas ferramentas do núcleo (controlar_midia,
o_que_esta_tocando): este plugin não duplica.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

AGENTE = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
RADIOS = "https://de1.api.radio-browser.info/json/stations/search"
PODCASTS = "https://itunes.apple.com/search"
YOUTUBE = "https://www.youtube.com/results?sp=EgIQAQ%253D%253D&search_query="   # só vídeos

# Sons gerados pelo ffmpeg (filtro lavfi): nada de baixar, funciona sem internet.
SONS = {
    "chuva": "anoisesrc=color=pink:amplitude=0.35,highpass=f=300,lowpass=f=7000",
    "mar": "anoisesrc=color=brown:amplitude=0.7,tremolo=f=0.12:d=0.8,lowpass=f=1800",
    "ventilador": "anoisesrc=color=brown:amplitude=0.6,lowpass=f=450",
    "ruido_branco": "anoisesrc=color=white:amplitude=0.18",
    "ruido_rosa": "anoisesrc=color=pink:amplitude=0.3",
    "ruido_marrom": "anoisesrc=color=brown:amplitude=0.6",
}
NOMES_SONS = {"chuva": "Som de chuva", "mar": "Som do mar", "ventilador": "Ventilador",
              "ruido_branco": "Ruído branco", "ruido_rosa": "Ruído rosa",
              "ruido_marrom": "Ruído marrom", "lofi": "Lofi para focar"}


class SemInternet(Exception):
    pass


def baixar(url: str, tempo: float = 8.0, como: str = "json"):
    """GET: "json", "texto" ou "bytes". Erro de rede vira SemInternet (os testes trocam)."""
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE,
                                                  "Accept-Language": "pt-BR,pt;q=0.9"})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            bruto = r.read(3_000_000)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SemInternet(str(e)) from e
    if como == "bytes":
        return bruto
    texto = bruto.decode("utf-8", "replace")
    if como == "texto":
        return texto
    try:
        return json.loads(texto)
    except ValueError as e:
        raise SemInternet("resposta estranha") from e


def abrir(url: str):
    """Abre no navegador/app padrão sem prender o Atlas (os testes trocam)."""
    subprocess.Popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def iniciar(cmd: list) -> subprocess.Popen:
    """Começa a tocar (os testes trocam)."""
    return subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def tem(programa: str) -> bool:
    return shutil.which(programa) is not None


# ------------------------------------------------------------------ o que o Atlas toca
_trava = threading.Lock()
_tocando: dict = {"proc": None, "nome": "", "timer": None}


def _volume() -> int:
    try:
        return max(10, min(100, int(plugin.configuracao("volume", 70))))
    except (TypeError, ValueError):
        return 70


def parar_tudo() -> bool:
    """Para o que este plugin começou. True se tinha algo tocando."""
    with _trava:
        proc, timer = _tocando["proc"], _tocando["timer"]
        _tocando.update(proc=None, nome="", timer=None)
    if timer is not None:
        timer.cancel()
    if proc is None or proc.poll() is not None:
        return False
    proc.terminate()
    try:
        proc.wait(2)
    except subprocess.TimeoutExpired:
        proc.kill()
    return True


def _comecar(cmd: list, nome: str, minutos: float | None = None):
    parar_tudo()
    proc = iniciar(cmd)
    timer = None
    if minutos:
        timer = threading.Timer(minutos * 60, parar_tudo)
        timer.daemon = True
        timer.start()
    with _trava:
        _tocando.update(proc=proc, nome=nome, timer=timer)


def comando_stream(url: str, nome: str) -> list | None:
    """VLC sem janela (aparece no controle de mídia, "pausa" funciona) ou ffplay."""
    vol = _volume()
    if tem("cvlc"):
        return ["cvlc", "--intf", "dummy", "--control", "dbus", "--no-video",
                "--play-and-exit", "--gain", f"{vol / 100:.2f}", "--meta-title", nome, url]
    if tem("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(vol), url]
    return None


# ------------------------------------------------------------------ música
def _primeiro_video(busca: str) -> str | None:
    html = baixar(YOUTUBE + urllib.parse.quote_plus(busca), como="texto")
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', html) or \
        re.search(r'"videoId":"([\w-]{11})"', html)
    return m.group(1) if m else None


@plugin.ferramenta(
    descricao="Toca uma música, artista, álbum ou playlist ('toca Legião Urbana', 'coloca uma "
              "música animada', 'quero ouvir o álbum novo da Anitta'). Abre no serviço que o "
              "usuário escolheu e começa a tocar. Para rádio use tocar_radio; podcast, "
              "tocar_podcast; chuva/ruído para dormir ou focar, sons_para_relaxar. Pausar e "
              "pular são do controlar_midia.",
    parametros={"pedido": {"type": "string", "description": "O que tocar, como ele falou."},
                "onde": {"type": "string", "enum": ["youtube_music", "youtube", "spotify"],
                         "description": "Só se ele disser onde. Vazio = o das configurações."}},
    obrigatorios=["pedido"], tempo_maximo=15)
def tocar_musica(pedido: str, onde: str = "") -> Resultado:
    pedido = (pedido or "").strip()
    if not pedido:
        return Resultado(False, "Faltou dizer o que tocar.")
    onde = onde or plugin.configuracao("servico", "youtube_music")
    if onde == "spotify":
        if tem("spotify") or tem("com.spotify.Client"):
            abrir("spotify:search:" + urllib.parse.quote(pedido))
        else:
            abrir("https://open.spotify.com/search/" + urllib.parse.quote(pedido))
        return Resultado(True, f"Abri {pedido} no Spotify. É só dar o play.",
                         dados={"onde": "spotify"})
    try:
        video = _primeiro_video(pedido)
    except SemInternet:
        return Resultado(False, "Estou sem internet, então não consigo tocar música agora. "
                                "Posso pôr um som de chuva, que funciona sem internet.")
    if not video:
        base = "https://music.youtube.com/search?q=" if onde == "youtube_music" else \
            "https://www.youtube.com/results?search_query="
        abrir(base + urllib.parse.quote_plus(pedido))
        return Resultado(True, f"Não achei direto, então abri a busca de {pedido}.")
    if onde == "youtube_music":
        url = f"https://music.youtube.com/watch?v={video}"
    else:
        url = f"https://www.youtube.com/watch?v={video}"
    abrir(url)
    parar_tudo()                         # a rádio não fica tocando por cima
    nome = "YouTube Music" if onde == "youtube_music" else "YouTube"
    return Resultado(True, f"Tocando {pedido} no {nome}.", dados={"url": url, "onde": onde})


# ------------------------------------------------------------------ rádio
def _radios(termo: str) -> list:
    base = {"countrycode": "BR", "hidebroken": "true", "order": "clickcount",
            "reverse": "true", "limit": "8"}
    achadas = baixar(RADIOS + "?" + urllib.parse.urlencode({**base, "name": termo}))
    if not achadas:                                   # "rádio de rock" -> pela etiqueta
        achadas = baixar(RADIOS + "?" + urllib.parse.urlencode({**base, "tag": termo}))
    return [r for r in achadas or [] if (r.get("url_resolved") or r.get("url"))]


def _limpar_termo(texto: str) -> str:
    t = re.sub(r"^\s*(a\s+)?r[aá]dio\s+(da\s+|de\s+|do\s+)?", "", texto or "", flags=re.I)
    return t.strip() or (texto or "").strip()


@plugin.ferramenta(
    descricao="Toca uma rádio do Brasil ao vivo pelo nome ou pelo estilo ('coloca a rádio "
              "Atlântida', 'uma rádio de rock', 'Jovem Pan', 'rádio de notícias'). Toca no PC "
              "sem abrir janela.",
    parametros={"nome": {"type": "string", "description": "Nome da rádio ou estilo."}},
    obrigatorios=["nome"], tempo_maximo=15)
def tocar_radio(nome: str) -> Resultado:
    termo = _limpar_termo(nome)
    if not termo:
        return Resultado(False, "Qual rádio?")
    try:
        lista = _radios(termo)
    except SemInternet:
        return Resultado(False, "Estou sem internet, então a rádio não toca agora.")
    if not lista:
        return Resultado(False, f"Não achei nenhuma rádio {termo}. Pergunte o nome de outro "
                                "jeito, em uma frase curta.")
    radio = lista[0]
    titulo = (radio.get("name") or termo).strip()
    cmd = comando_stream(radio.get("url_resolved") or radio["url"], titulo)
    if cmd is None:
        return Resultado(False, "Falta o VLC ou o ffmpeg no PC para tocar rádio.")
    _comecar(cmd, titulo)
    plugin.mostrar(f"📻 {titulo}")
    return Resultado(True, f"Tocando a {titulo}.", dados={"radio": titulo})


# ------------------------------------------------------------------ podcast
def pedacos(url: str, tempo: float = 12.0):
    """GET em pedaços (feeds de podcast passam de 10 MB). Os testes trocam."""
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            while True:
                bloco = r.read(65536)
                if not bloco:
                    return
                yield bloco
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SemInternet(str(e)) from e


def _episodios(feed: str, maximo: int = 50) -> list:
    """Lê o RSS aos poucos e para nos primeiros episódios (não baixa o feed inteiro)."""
    leitor = ET.XMLPullParser(events=("end",))
    eps = []
    for bloco in pedacos(feed):
        leitor.feed(bloco)
        for _, el in leitor.read_events():
            if el.tag != "item":
                continue
            enc = el.find("enclosure")
            if enc is not None and enc.get("url"):
                eps.append({"titulo": (el.findtext("title") or "").strip(), "url": enc.get("url")})
            el.clear()
            if len(eps) >= maximo:
                return eps
    return eps


@plugin.ferramenta(
    descricao="Toca um podcast pelo nome ('toca o Nerdcast', 'o episódio de ontem do Café da "
              "Manhã', 'o penúltimo do Flow'). Por padrão o episódio mais novo; numero=2 é o "
              "anterior, e assim por diante.",
    parametros={"nome": {"type": "string", "description": "Nome do podcast."},
                "numero": {"type": "integer", "minimum": 1, "maximum": 50,
                           "description": "1 = o mais novo (padrão), 2 = o anterior..."}},
    obrigatorios=["nome"], tempo_maximo=25)
def tocar_podcast(nome: str, numero: int = 1) -> Resultado:
    nome = (nome or "").strip()
    if not nome:
        return Resultado(False, "Qual podcast?")
    try:
        achados = baixar(PODCASTS + "?" + urllib.parse.urlencode(
            {"media": "podcast", "country": "BR", "limit": "5", "term": nome}))
        podcasts = [p for p in (achados or {}).get("results", []) if p.get("feedUrl")]
        if not podcasts:
            return Resultado(False, f"Não achei o podcast {nome}.")
        pod = podcasts[0]
        eps = _episodios(pod["feedUrl"])
    except SemInternet:
        return Resultado(False, "Estou sem internet, então o podcast não toca agora.")
    except ET.ParseError:
        return Resultado(False, "O podcast respondeu de um jeito estranho. Tenta outro?")
    numero = max(1, int(numero or 1))
    if len(eps) < numero:
        return Resultado(False, f"Esse podcast só tem {len(eps)} episódios aqui.")
    ep = eps[numero - 1]
    titulo = pod.get("collectionName") or nome
    cmd = comando_stream(ep["url"], f"{titulo}: {ep['titulo']}")
    if cmd is None:
        return Resultado(False, "Falta o VLC ou o ffmpeg no PC para tocar podcast.")
    _comecar(cmd, titulo)
    plugin.mostrar(f"🎙️ {titulo}")
    return Resultado(True, f"Tocando {titulo}: {ep['titulo']}.",
                     dados={"podcast": titulo, "episodio": ep["titulo"]})


# ------------------------------------------------------------------ sons para relaxar
@plugin.ferramenta(
    descricao="Toca um som contínuo para focar, relaxar ou dormir: chuva, mar, ventilador, "
              "ruído branco, rosa ou marrom (feitos no PC, funcionam sem internet) ou lofi "
              "(rádio). Para dormir, pare sozinho depois de um tempo: minutos (se ele disser "
              "'por meia hora' = 30; 'para dormir' sem tempo = deixe vazio).",
    parametros={"tipo": {"type": "string", "enum": [*SONS, "lofi"]},
                "minutos": {"type": "integer", "minimum": 1, "maximum": 600,
                            "description": "Parar depois de quanto tempo. Vazio = o padrão "
                                           "para dormir, ou sem fim se for para focar."},
                "para_dormir": {"type": "boolean", "description": "Ele falou em dormir."}},
    obrigatorios=["tipo"], tempo_maximo=15)
def sons_para_relaxar(tipo: str, minutos: int = 0, para_dormir: bool = False) -> Resultado:
    if not minutos and para_dormir:
        minutos = int(plugin.configuracao("minutos_dormir", 45) or 45)
    nome = NOMES_SONS.get(tipo, "Som")
    if tipo == "lofi":
        try:
            lista = _radios("lofi")
        except SemInternet:
            return Resultado(False, "O lofi precisa de internet. Quer chuva ou ruído branco? "
                                    "Esses funcionam sem internet.")
        if not lista:
            return Resultado(False, "Não achei rádio de lofi agora.")
        cmd = comando_stream(lista[0].get("url_resolved") or lista[0]["url"], nome)
        if cmd is None:
            return Resultado(False, "Falta o VLC ou o ffmpeg no PC para tocar.")
    elif tipo in SONS:
        if not tem("ffplay"):
            return Resultado(False, "Falta o ffmpeg (ffplay) no PC para fazer esse som.")
        cmd =["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume",
               str(_volume()), "-f", "lavfi", "-i", _com_duracao(tipo, minutos)]
    else:
        return Resultado(False, "Não conheço esse som.")
    _comecar(cmd, nome, minutos or None)
    plugin.mostrar(f"🌙 {nome}" if para_dormir else f"🎧 {nome}")
    fim = f" por {minutos} minutos" if minutos else ""
    return Resultado(True, f"{nome} tocando{fim}.", dados={"tipo": tipo, "minutos": minutos})


def _com_duracao(tipo: str, minutos: int) -> str:
    """A duração vai no anoisesrc (o primeiro filtro), para o ffplay terminar sozinho."""
    fonte, _, resto = SONS[tipo].partition(",")
    if minutos:
        fonte += f":d={int(minutos * 60)}"
    return fonte + ("," + resto if resto else "")


@plugin.ferramenta(
    descricao="Para a rádio, o podcast ou o som de relaxar que o Atlas está tocando ('para o "
              "som', 'desliga a rádio', 'chega de chuva'). Música no navegador ou Spotify se "
              "pausa com controlar_midia.",
    tempo_maximo=5)
def parar_som() -> Resultado:
    nome = _tocando["nome"]
    if parar_tudo():
        return Resultado(True, f"Parei: {nome}." if nome else "Parei o som.")
    return Resultado(False, "Não estou tocando rádio, podcast nem som agora. Se é música no "
                            "navegador, use controlar_midia para pausar.")


@plugin.ao_desligar
def desligar():
    parar_tudo()
