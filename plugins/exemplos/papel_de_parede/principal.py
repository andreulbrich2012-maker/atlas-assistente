# SPDX-License-Identifier: MIT
"""Plugin Papel de parede vivo (Linux com GNOME).

Desenha aqui mesmo (numpy, sem internet, sem programa extra) uma paisagem de morros com céu
que segue a hora — madrugada, amanhecer, dia, tarde, pôr do sol, noite com estrelas e lua — e
o clima de lá fora pelo Open-Meteo (nuvens, chuva, neve, tempestade). Troca pelo gsettings,
sem sudo, a cada N minutos (thread parada num Event, sem gastar CPU no meio).

Antes da primeira troca guarda o papel de parede de antes; "voltar" põe ele de novo e pausa.
"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime
from pathlib import Path

import numpy as np

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

FUNDO = "org.gnome.desktop.background"
CHAVES = ("picture-uri", "picture-uri-dark", "picture-options")
AGENTE = "Mozilla/5.0 (compatible; Atlas-assistente/1.0)"
URL_GEO = "https://geocoding-api.open-meteo.com/v1/search"
URL_PREVISAO = "https://api.open-meteo.com/v1/forecast"
LARGURA, ALTURA = 1920, 1080

# período: (céu em cima, céu embaixo, morros longe, morros perto, astro, cor do astro, altura 0..1)
PERIODOS = {
    "madrugada": ((8, 10, 30), (28, 30, 70), (17, 20, 42), (9, 10, 24), "lua", (235, 235, 255), 0.25),
    "amanhecer": ((70, 90, 170), (255, 170, 140), (110, 100, 150), (60, 60, 100), "sol", (255, 215, 160), 0.72),
    "manha": ((90, 160, 240), (190, 225, 255), (110, 170, 130), (60, 130, 90), "sol", (255, 250, 220), 0.35),
    "tarde": ((60, 130, 225), (170, 210, 250), (100, 155, 120), (50, 115, 80), "sol", (255, 245, 200), 0.25),
    "por_do_sol": ((60, 50, 120), (255, 140, 90), (120, 70, 110), (70, 40, 80), "sol", (255, 190, 110), 0.70),
    "noite": ((10, 14, 40), (40, 40, 90), (22, 24, 54), (12, 13, 30), "lua", (240, 240, 255), 0.22),
}
CLIMAS = ("limpo", "nublado", "chuva", "neve", "tempestade")

_parar = threading.Event()
_acordar = threading.Event()
_thread: threading.Thread | None = None


class SemInternet(Exception):
    pass


# ------------------------------------------------------------------ sistema (os testes trocam)

def gsettings(*args: str) -> tuple[bool, str]:
    try:
        r = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5)
        return r.returncode == 0, r.stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)


def baixar(url: str, tempo: float = 8.0):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENTE}),
                                    timeout=tempo) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def agora() -> datetime:
    return datetime.now()


# ------------------------------------------------------------------ desenho

def periodo(hora: float) -> str:
    if hora < 5:
        return "madrugada"
    if hora < 7:
        return "amanhecer"
    if hora < 12:
        return "manha"
    if hora < 17:
        return "tarde"
    if hora < 19:
        return "por_do_sol"
    return "noite"


def _clima_de(codigo: int) -> str:
    if codigo in (95, 96, 99):
        return "tempestade"
    if codigo in (71, 73, 75, 77, 85, 86):
        return "neve"
    if codigo in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "chuva"
    if codigo in (2, 3, 45, 48):
        return "nublado"
    return "limpo"


def desenhar(per: str, clima: str = "limpo", semente: int = 7, w: int = LARGURA,
             h: int = ALTURA) -> np.ndarray:
    """Imagem RGB uint8 (h, w, 3)."""
    topo, baixo, longe, perto, astro, cor_astro, alt = PERIODOS[per]
    rng = np.random.default_rng(semente)
    y = np.linspace(0, 1, h)[:, None, None]
    img = np.array(topo, float) * (1 - y) + np.array(baixo, float) * y
    img = np.broadcast_to(img, (h, w, 3)).copy()
    xs, ys = np.meshgrid(np.arange(w), np.arange(h))
    escuro = clima in ("nublado", "chuva", "tempestade")
    if escuro:                                      # céu acinzentado
        cinza = img.mean(axis=2, keepdims=True)
        img = img * 0.45 + cinza * 0.55 * (0.8 if clima != "nublado" else 1.0)
    if astro == "lua" and not escuro:               # estrelas
        n = 260
        sx, sy = rng.integers(0, w, n), rng.integers(0, int(h * 0.6), n)
        img[sy, sx] = np.clip(img[sy, sx] + rng.integers(120, 230, (n, 1)), 0, 255)
    # sol ou lua com brilho
    cx, cy, r = w * 0.72, h * alt, h * (0.06 if astro == "sol" else 0.045)
    d = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2)
    forca = 0.35 if escuro else 1.0
    brilho = np.exp(-np.maximum(d - r, 0) / (h * 0.12))[..., None] * (0.55 if astro == "sol" else 0.25)
    img = img + (np.array(cor_astro) - img) * brilho * forca
    disco = (d <= r)[..., None] * forca
    img = img * (1 - disco) + np.array(cor_astro, float) * disco
    # nuvens: manchas suaves
    if clima != "limpo" or rng.random() < 0.5:
        quantas = {"limpo": 3, "nublado": 9, "chuva": 12, "neve": 10, "tempestade": 14}[clima]
        cor_nuvem = np.array((235, 235, 240) if not escuro else (120, 122, 132), float)
        if astro == "lua":
            cor_nuvem *= 0.45
        for _ in range(quantas):
            ncx, ncy = rng.uniform(0, w), rng.uniform(h * 0.05, h * 0.45)
            rx, ry = rng.uniform(w * 0.08, w * 0.2), rng.uniform(h * 0.03, h * 0.07)
            m = np.exp(-(((xs - ncx) / rx) ** 2 + ((ys - ncy) / ry) ** 2))[..., None] * 0.8
            img = img * (1 - m) + cor_nuvem * m
    # dois morros
    for cor, base, amp, fase in ((longe, 0.62, 0.07, rng.uniform(0, 6)), (perto, 0.76, 0.06, rng.uniform(0, 6))):
        xn = np.arange(w) / w
        linha = h * (base - amp * (np.sin(xn * 5.5 + fase) * 0.6 + np.sin(xn * 13 + fase * 2) * 0.25))
        mascara = (ys >= linha[None, :])[..., None]
        c = np.array(cor, float) * (0.75 if escuro else 1.0)
        img = np.where(mascara, c, img)
    # chuva, neve, relâmpago
    if clima in ("chuva", "tempestade"):
        n = 900 if clima == "chuva" else 1300
        for x0, y0 in zip(rng.integers(0, w, n), rng.integers(0, h, n)):
            comp = int(rng.integers(14, 28))
            yy = np.clip(np.arange(y0, y0 + comp), 0, h - 1)
            xx = np.clip(x0 - (yy - y0) // 4, 0, w - 1)
            img[yy, xx] = img[yy, xx] * 0.55 + 200 * 0.45
    if clima == "neve":
        n = 700
        sx, sy = rng.integers(1, w - 1, n), rng.integers(1, h - 1, n)
        for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            img[sy + dy, sx + dx] = 245
    if clima == "tempestade":
        img = img * 1.0 + 18
    return np.clip(img, 0, 255).astype(np.uint8)


def gravar_png(img: np.ndarray, destino: Path):
    h, w, _ = img.shape
    cru = b"".join(b"\x00" + img[i].tobytes() for i in range(h))

    def bloco(tipo: bytes, dados: bytes) -> bytes:
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))

    png = (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + bloco(b"IDAT", zlib.compress(cru, 6)) + bloco(b"IEND", b""))
    tmp = destino.with_suffix(".tmp")
    tmp.write_bytes(png)
    tmp.replace(destino)


# ------------------------------------------------------------------ clima e troca

def clima_agora() -> str:
    if not plugin.configuracao("clima", True):
        return "limpo"
    cidade = (plugin.configuracao("cidade", "") or plugin.usuario.get("cidade") or "").strip()
    if not cidade:
        return "limpo"
    try:
        geo = baixar(f"{URL_GEO}?{urllib.parse.urlencode({'name': cidade.split(',')[0].strip(), 'count': 1, 'language': 'pt'})}")
        lugar = (geo.get("results") or [None])[0]
        if not lugar:
            return "limpo"
        q = urllib.parse.urlencode({"latitude": lugar["latitude"], "longitude": lugar["longitude"],
                                    "current": "weather_code", "timezone": "auto"})
        return _clima_de(int(baixar(f"{URL_PREVISAO}?{q}")["current"]["weather_code"]))
    except (SemInternet, KeyError, TypeError, ValueError):
        return "limpo"


def disponivel() -> str | None:
    if not sys.platform.startswith("linux"):
        return "O papel de parede vivo só funciona no Linux com GNOME."
    if not gsettings("get", FUNDO, "picture-uri")[0]:
        return "O papel de parede vivo só funciona no GNOME."
    return None


def _guardar_antes():
    if plugin.config.ler("antes"):
        return
    antes = {}
    for chave in CHAVES:
        ok, valor = gsettings("get", FUNDO, chave)
        if ok:
            antes[chave] = valor.strip().strip("'")
    plugin.config.salvar(antes=antes)


def trocar(per: str | None = None, clima: str | None = None) -> Resultado:
    erro = disponivel()
    if erro:
        return Resultado(False, erro)
    hora = agora()
    per = per if per in PERIODOS else periodo(hora.hour + hora.minute / 60)
    clima = clima if clima in CLIMAS else clima_agora()
    _guardar_antes()
    vez = "a" if plugin.config.ler("vez") != "a" else "b"      # nome novo: o GNOME recarrega
    destino = plugin.pasta / f"papel_{vez}.png"
    gravar_png(desenhar(per, clima, semente=hora.timetuple().tm_yday), destino)
    uri = destino.resolve().as_uri()
    ok = gsettings("set", FUNDO, "picture-uri", uri)[0]
    gsettings("set", FUNDO, "picture-uri-dark", uri)
    gsettings("set", FUNDO, "picture-options", "zoom")
    if not ok:
        return Resultado(False, "O GNOME não deixou trocar o papel de parede.")
    plugin.config.salvar(vez=vez, pausado=False, ultimo={"periodo": per, "clima": clima})
    return Resultado(True, "Pronto, troquei o papel de parede.", verificado=True)


def restaurar() -> Resultado:
    antes = plugin.config.ler("antes")
    if not antes:
        return Resultado(False, "O papel de parede já é o seu de antes.")
    for chave, valor in antes.items():
        if chave in CHAVES:
            gsettings("set", FUNDO, chave, valor)
    plugin.config.salvar(antes=None, pausado=True)
    return Resultado(True, "Pronto, voltei o seu papel de parede de antes. Ele fica assim até você "
                           "pedir o vivo de novo.", verificado=True)


def _laco():
    while not _parar.is_set():
        if not plugin.config.ler("pausado"):
            try:
                trocar()
            except Exception:
                pass
        minutos = max(10, int(plugin.configuracao("intervalo_min", 30) or 30))
        _acordar.wait(minutos * 60)
        _acordar.clear()


@plugin.ao_ligar
def _ligar():
    global _thread
    if disponivel():
        return                                     # fora do GNOME: as ferramentas explicam
    _parar.clear()
    _thread = threading.Thread(target=_laco, daemon=True, name="papel-de-parede")
    _thread.start()


@plugin.ao_desligar
def _desligar():
    _parar.set()
    _acordar.set()
    if plugin.configuracao("voltar_ao_desligar", True) and plugin.config.ler("antes"):
        restaurar()
        plugin.config.salvar(pausado=False)


@plugin.ao_mudar_configuracoes
def _mudou(_novas: dict):
    _acordar.set()


# ------------------------------------------------------------------ ferramentas

NOMES_PERIODO = {"madrugada": "madrugada", "amanhecer": "amanhecer", "manha": "manhã",
                 "tarde": "tarde", "por_do_sol": "pôr do sol", "noite": "noite"}
NOMES_CLIMA = {"nublado": "céu nublado"}           # "de tarde com céu nublado" (não "com nublado")


@plugin.ferramenta(
    descricao=("Liga ou atualiza agora o papel de parede vivo (paisagem que segue a hora e o "
               "clima). Pode forçar um período (madrugada, amanhecer, manha, tarde, por_do_sol, "
               "noite) ou um clima (limpo, nublado, chuva, neve, tempestade); sem eles, segue o "
               "de agora."),
    parametros={"periodo": {"type": "string", "enum": list(PERIODOS)},
                "clima": {"type": "string", "enum": list(CLIMAS)}},
    nivel="avisa", tempo_maximo=30)
def atualizar_papel_de_parede(periodo: str = "", clima: str = "") -> Resultado:
    r = trocar(periodo or None, clima or None)
    if r.ok:
        u = plugin.config.ler("ultimo") or {}
        r.mensagem = (f"Pronto, papel de parede de {NOMES_PERIODO.get(u.get('periodo'), 'agora')}"
                      + (f" com {NOMES_CLIMA.get(u['clima'], u['clima'])}" if u.get("clima") not in (None, "limpo")
                         else "") + ".")
        if periodo or clima:
            r.mensagem += " Na próxima atualização ele volta a seguir a hora."
    return r


@plugin.ferramenta(
    descricao="Volta o papel de parede que a pessoa tinha antes e pausa o papel de parede vivo.",
    nivel="avisa")
def voltar_papel_de_parede() -> Resultado:
    return restaurar()

