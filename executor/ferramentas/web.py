"""Abrir sites e pesquisar no Google ou no YouTube (no navegador padrão, via xdg-open)."""
import re
from urllib.parse import quote_plus, urlparse

from executor.contrato import Ferramenta, Nivel, Resultado
from executor.ferramentas._comum import abrir_destacado, normalizar, tem

# nomes falados -> endereço
SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "email": "https://mail.google.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "github": "https://github.com",
    "netflix": "https://www.netflix.com",
    "twitch": "https://www.twitch.tv",
    "roblox": "https://www.roblox.com",
    "wikipedia": "https://pt.wikipedia.org",
    "tradutor": "https://translate.google.com",
    "google tradutor": "https://translate.google.com",
}
# Sites favoritos do usuário (plugin "controle_pc" → configurações): falado (normalizado) -> URL.
FAVORITOS: dict = {}
BUSCAS = {
    "google": "https://www.google.com/search?q=",
    "youtube": "https://www.youtube.com/results?search_query=",
}
DOMINIO = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+(:\d+)?(/\S*)?$", re.I)


def montar_endereco(endereco: str):
    """'youtube' -> https://www.youtube.com; 'g1.globo.com' -> https://g1.globo.com. None se inválido."""
    endereco = (endereco or "").strip()
    conhecido = FAVORITOS.get(normalizar(endereco)) or SITES.get(normalizar(endereco))
    if conhecido:
        return conhecido
    sem_esquema = re.sub(r"^https?://", "", endereco, flags=re.I)
    if " " in sem_esquema or not DOMINIO.match(sem_esquema):
        return None
    url = endereco if re.match(r"^https?://", endereco, re.I) else "https://" + endereco
    return url if urlparse(url).scheme in ("http", "https") else None


def _abrir(url: str):
    if not tem("xdg-open"):
        raise FileNotFoundError("xdg-open")
    abrir_destacado(["xdg-open", url])


def abrir_site(endereco: str) -> Resultado:
    url = montar_endereco(endereco)
    if not url:
        return Resultado(False, "Não entendi o endereço desse site.")
    _abrir(url)
    return Resultado(True, f"Abrindo {urlparse(url).netloc.removeprefix('www.')}.", dados={"url": url})


def pesquisar(termo: str, onde: str = "google") -> Resultado:
    termo = termo.strip()
    if not termo:
        return Resultado(False, "Faltou dizer o que pesquisar.")
    url = BUSCAS[onde] + quote_plus(termo)
    _abrir(url)
    lugar = "no YouTube" if onde == "youtube" else "no Google"
    return Resultado(True, f"Pesquisando {termo} {lugar}.", dados={"url": url})


FERRAMENTAS = [
    Ferramenta(
        nome="abrir_site",
        descricao="Abre um site no navegador. Aceita endereço (ex.: g1.globo.com) ou nome "
                  "conhecido (youtube, gmail, whatsapp, netflix...).",
        parametros={
            "type": "object",
            "properties": {"endereco": {"type": "string"}},
            "required": ["endereco"],
        },
        nivel=Nivel.LIVRE, funcao=abrir_site, tempo_maximo=5, tags=["web"]),
    Ferramenta(
        nome="pesquisar",
        descricao="Pesquisa algo no Google ou no YouTube e abre o resultado no navegador.",
        parametros={
            "type": "object",
            "properties": {
                "termo": {"type": "string"},
                "onde": {"type": "string", "enum": ["google", "youtube"]},
            },
            "required": ["termo"],
        },
        nivel=Nivel.LIVRE, funcao=pesquisar, tempo_maximo=5, tags=["web"]),
]
