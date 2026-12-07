# SPDX-License-Identifier: MIT
"""Plugin Imagens: cria desenhos e imagens por voz e edita fotos.

Quem desenha (configuração "servico"):
  pollinations  https://pollinations.ai — grátis, sem conta e sem chave (padrão).
  openai        gpt-image-1 com a chave da própria pessoa (campo login, cofre de segredos).

Editar foto usa o ffmpeg do PC pela fila de coisas pesadas
(flock /tmp/atlas-pesado.lock nice -n 19), e nunca estraga a original: salva uma cópia nova.

Não desenha personagens nem marcas de outras pessoas (Mickey, Pokémon, Nike...): oferece um
personagem original no lugar.
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

AGENTE = "Mozilla/5.0 (compatible; Atlas-assistente/1.0)"
URL_POLLINATIONS = "https://image.pollinations.ai/prompt/"
URL_OPENAI = "https://api.openai.com/v1/images/generations"
TAMANHOS = {"quadrada": (1024, 1024), "paisagem": (1344, 768), "retrato": (768, 1344)}
TAMANHOS_OPENAI = {"quadrada": "1024x1024", "paisagem": "1536x1024", "retrato": "1024x1536"}
ESTILOS = {
    "desenho": "colorful cartoon illustration, clean lines",
    "foto": "realistic photo, natural light, high detail",
    "pintura": "painting, visible brush strokes, rich colors",
    "anime": "anime style illustration, original character design",
    "pixel": "pixel art, 16-bit, crisp pixels",
    "3d": "3d render, soft lighting, cute toy-like",
    "logo": "simple flat vector logo, minimal, centered, plain background",
}
EXTRA = "original artwork, no watermark, no third-party logos or characters"
IMAGENS = (".png", ".jpg", ".jpeg", ".webp")

# Personagens e marcas de outras pessoas: o plugin não desenha (pede um original no lugar).
DE_TERCEIROS = [
    "mickey", "minnie", "disney", "pixar", "marvel", "dc comics", "homem aranha", "homem-aranha",
    "spider-man", "spiderman", "batman", "superman", "super-homem", "hulk", "homem de ferro",
    "iron man", "capitao america", "wolverine", "deadpool", "pikachu", "pokemon", "mario bros",
    "super mario", "luigi", "sonic", "zelda", "minecraft", "creeper", "fortnite", "roblox",
    "among us", "naruto", "goku", "dragon ball", "one piece", "luffy", "bob esponja", "spongebob",
    "peppa", "frozen", "barbie", "harry potter", "star wars", "darth vader", "yoda", "shrek",
    "minions", "hello kitty", "kuromi", "sanrio", "coca-cola", "coca cola", "pepsi", "nike",
    "adidas", "mcdonald", "nintendo", "playstation", "xbox", "lego", "hot wheels",
    "patrulha canina", "paw patrol", "turma da monica", "cebolinha", "bluey", "stitch",
    "toy story", "buzz lightyear", "genshin", "kirby", "pac-man", "pacman", "hogwarts",
]


class SemInternet(Exception):
    pass


# ------------------------------------------------------------------ comuns

def _sem_acento(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def de_terceiros(texto: str) -> str | None:
    """O personagem/marca de outra pessoa citado no texto (ou None)."""
    t = " " + re.sub(r"[^a-z0-9\- ]+", " ", _sem_acento(texto)) + " "
    for nome in DE_TERCEIROS:
        if re.search(r"(?<![a-z0-9])" + re.escape(nome) + r"(?![a-z0-9])", t):
            return nome
    return None


def _slug(texto: str, maximo: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", _sem_acento(texto)).strip("-")
    return (s[:maximo].rstrip("-") or "imagem")


def _pasta_xdg(chave: str, padrao: str) -> Path:
    try:
        r = subprocess.run(["xdg-user-dir", chave], capture_output=True, text=True, timeout=3)
        p = Path(r.stdout.strip())
        if r.returncode == 0 and p.is_absolute() and p != Path.home():
            return p
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / padrao


def pasta_saida() -> Path:
    escolhida = (plugin.configuracao("pasta", "") or "").strip()
    pasta = Path(escolhida).expanduser() if escolhida else _pasta_xdg("PICTURES", "Imagens") / "Atlas"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def abrir(caminho: Path):
    """Abre no programa padrão (os testes trocam esta função)."""
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(caminho)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def pesado(cmd: list) -> list:
    """Coisa pesada passa pela fila do PC (um por vez, prioridade baixa)."""
    fila = ["nice", "-n", "19"] + cmd
    if shutil.which("flock"):
        fila = ["flock", "/tmp/atlas-pesado.lock"] + fila
    return fila


def rodar(cmd: list, tempo: float = 120) -> subprocess.CompletedProcess:
    """Os testes trocam esta função."""
    return subprocess.run(pesado(cmd), capture_output=True, timeout=tempo)


# ------------------------------------------------------------------ rede

def baixar(url: str, dados: bytes | None = None, cabecalhos: dict | None = None,
           tempo: float = 60.0) -> tuple[bytes, str]:
    """(bytes, content-type). Erro de rede vira SemInternet (os testes trocam esta função)."""
    pedido = urllib.request.Request(url, data=dados, headers={"User-Agent": AGENTE,
                                                              **(cabecalhos or {})})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            return r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        corpo = e.read()[:300].decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {e.code}: {corpo}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SemInternet(str(e)) from e


def _pollinations(prompt: str, formato: str, semente: int) -> tuple[bytes, str]:
    w, h = TAMANHOS.get(formato, TAMANHOS["quadrada"])
    q = urllib.parse.urlencode({"width": w, "height": h, "seed": semente, "nologo": "true",
                                "safe": "true", "model": "flux"})
    dados, tipo = baixar(URL_POLLINATIONS + urllib.parse.quote(prompt, safe="") + "?" + q)
    if not tipo.startswith("image/") or len(dados) < 1000:
        raise RuntimeError("o serviço não devolveu uma imagem")
    return dados, (".png" if "png" in tipo else ".jpg")


def _openai(prompt: str, formato: str, chave: str) -> tuple[bytes, str]:
    corpo = json.dumps({"model": "gpt-image-1", "prompt": prompt, "n": 1,
                        "size": TAMANHOS_OPENAI.get(formato, "1024x1024")}).encode()
    dados, _ = baixar(URL_OPENAI, corpo, {"Authorization": f"Bearer {chave}",
                                          "Content-Type": "application/json"}, tempo=120)
    resp = json.loads(dados)
    return base64.b64decode(resp["data"][0]["b64_json"]), ".png"


# ------------------------------------------------------------------ ferramentas

@plugin.ferramenta(
    descricao=("Cria uma imagem ou desenho novo com IA (ilustração, foto, logo, pixel art, "
               "papel de parede...). Use quando pedirem para desenhar, criar ou gerar uma imagem. "
               "Escreva 'descricao' EM INGLÊS e bem detalhada (traduza e enriqueça o pedido). "
               "Não serve para personagens ou marcas de outras pessoas."),
    parametros={
        "descricao": {"type": "string", "description": "O que desenhar, em inglês, detalhado."},
        "estilo": {"type": "string", "enum": list(ESTILOS)},
        "formato": {"type": "string", "enum": list(TAMANHOS)},
    },
    obrigatorios=["descricao"], nivel="avisa", tempo_maximo=150)
def criar_imagem(descricao: str, estilo: str = "", formato: str = "") -> Resultado:
    descricao = (descricao or "").strip()
    if not descricao:
        return Resultado(False, "O que você quer que eu desenhe?")
    marca = de_terceiros(descricao)
    if marca:
        return Resultado(False, f"Não desenho {marca}: é personagem ou marca de outra pessoa. "
                                "Posso criar um personagem original parecido com a ideia?")
    formato = formato if formato in TAMANHOS else plugin.configuracao("formato", "quadrada")
    prompt = ", ".join(p for p in (descricao, ESTILOS.get(estilo, ""), EXTRA) if p)
    servico = plugin.configuracao("servico", "pollinations")
    plugin.mostrar("🎨 Desenhando…")
    try:
        if servico == "openai":
            chave = plugin.token("openai_imagens")
            if not chave:
                return Resultado(False, "Falta a chave da OpenAI: coloque em Plugins, Imagens, "
                                        "Configurar. Ou escolha a Pollinations, que é grátis.")
            dados, ext = _openai(prompt, formato, chave)
        else:
            dados, ext = _pollinations(prompt, formato, int(time.time()) % 100000)
    except SemInternet:
        return Resultado(False, "Estou sem internet, então não dá para criar imagem agora.")
    except Exception as e:                      # serviço fora do ar, recusou, resposta estranha
        return Resultado(False, f"O serviço de imagem não respondeu direito ({str(e)[:80]}). "
                                "Tenta de novo daqui a pouco?")
    destino = pasta_saida() / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{_slug(descricao)}{ext}"
    destino.write_bytes(dados)
    plugin.config.salvar(ultima=str(destino))
    plugin.mostrar("🎨 Imagem pronta")
    if plugin.configuracao("abrir", True):
        abrir(destino)
    return Resultado(True, f"Pronto, salvei em {destino.parent.name}.",
                     dados={"arquivo": str(destino)}, verificado=True)


EDICOES = {
    "preto_e_branco": ("hue=s=0", "em preto e branco"),
    "clarear": ("eq=brightness=0.08:contrast=1.05", "mais clara"),
    "escurecer": ("eq=brightness=-0.08", "mais escura"),
    "mais_cores": ("eq=saturation=1.45", "com mais cor"),
    "sepia": ("colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131", "envelhecida"),
    "girar_direita": ("transpose=1", "girada para a direita"),
    "girar_esquerda": ("transpose=2", "girada para a esquerda"),
    "espelhar": ("hflip", "espelhada"),
    "quadrada": ("crop='min(iw,ih)':'min(iw,ih)'", "quadrada"),
    "diminuir": ("scale='min(1280,iw)':-2", "menor"),
}


def _imagem_recente() -> Path | None:
    """A última criada por aqui; senão a imagem mais nova de Imagens, Downloads ou Área de trabalho."""
    ultima = plugin.config.ler("ultima")
    if ultima and Path(ultima).exists():
        return Path(ultima)
    achadas = []
    for pasta in (pasta_saida(), _pasta_xdg("PICTURES", "Imagens"),
                  _pasta_xdg("DOWNLOAD", "Downloads"), _pasta_xdg("DESKTOP", "Área de trabalho")):
        if pasta.is_dir():
            achadas += [p for p in pasta.iterdir() if p.suffix.lower() in IMAGENS and p.is_file()]
    return max(achadas, key=lambda p: p.stat().st_mtime) if achadas else None


def achar_imagem(nome: str) -> Path | None:
    if not nome:
        return _imagem_recente()
    p = Path(nome).expanduser()
    if p.is_file():
        return p
    alvo = _sem_acento(nome)
    for pasta in (pasta_saida(), _pasta_xdg("PICTURES", "Imagens"), _pasta_xdg("DOWNLOAD", "Downloads"),
                  _pasta_xdg("DESKTOP", "Área de trabalho")):
        if pasta.is_dir():
            for q in sorted(pasta.iterdir(), key=lambda q: -q.stat().st_mtime):
                if q.suffix.lower() in IMAGENS and alvo in _sem_acento(q.name):
                    return q
    return None


@plugin.ferramenta(
    descricao=("Edita uma foto ou imagem do PC: preto e branco, clarear, escurecer, mais cores, "
               "sépia, girar, espelhar, deixar quadrada ou diminuir o tamanho. Sem 'arquivo', usa "
               "a última imagem criada (ou a mais nova de Imagens/Downloads). Salva uma cópia: a "
               "original não muda."),
    parametros={
        "acao": {"type": "string", "enum": list(EDICOES)},
        "arquivo": {"type": "string", "description": "Caminho ou parte do nome (opcional)."},
    },
    obrigatorios=["acao"], nivel="avisa", tempo_maximo=90)
def editar_imagem(acao: str, arquivo: str = "") -> Resultado:
    if acao not in EDICOES:
        return Resultado(False, "Essa edição eu não sei fazer.")
    if not shutil.which("ffmpeg"):
        return Resultado(False, "Para editar foto eu preciso do ffmpeg instalado.")
    origem = achar_imagem(arquivo)
    if origem is None:
        return Resultado(False, "Não achei a imagem. Fala o nome dela ou cria uma primeiro.")
    filtro, como = EDICOES[acao]
    ext = origem.suffix.lower() if origem.suffix.lower() in (".png", ".jpg", ".jpeg") else ".png"
    destino = origem.with_name(f"{origem.stem}_{acao}{ext}")
    n = 2
    while destino.exists():
        destino = origem.with_name(f"{origem.stem}_{acao}_{n}{ext}")
        n += 1
    try:
        r = rodar(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(origem),
                   "-vf", filtro, "-frames:v", "1", str(destino)], tempo=80)
    except (OSError, subprocess.SubprocessError):      # fila pesada demorou ou faltou programa
        destino.unlink(missing_ok=True)
        return Resultado(False, "Não consegui editar essa imagem agora. Tenta de novo daqui a pouco?")
    if r.returncode != 0 or not destino.exists():
        return Resultado(False, "Não consegui editar essa imagem.")
    plugin.config.salvar(ultima=str(destino))
    if plugin.configuracao("abrir", True):
        abrir(destino)
    return Resultado(True, f"Pronto, a imagem ficou {como}. Salvei uma cópia, a original continua igual.",
                     dados={"arquivo": str(destino)}, verificado=True)
