# SPDX-License-Identifier: MIT
"""Plugin Música com IA: cria músicas instrumentais e jingles.

  local       Um compositor pequeno feito aqui (numpy): escala e acordes do clima pedido,
              melodia que nasce da descrição (a mesma descrição dá a mesma música), baixo e
              bateria. Grátis, sem internet, leva menos de 1 s. Tudo original.
  elevenlabs  Eleven Music (https://elevenlabs.io), com a chave da própria pessoa (cofre de
              segredos da base). Música de verdade, e cantada se vier letra.

Não imita artista, música ou marca de outra pessoa.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

AGENTE = "Mozilla/5.0 (compatible; Atlas-assistente/1.0)"
URL_ELEVEN = "https://api.elevenlabs.io/v1/music"
TAXA = 22050
AUDIOS = (".wav", ".mp3", ".ogg", ".flac", ".m4a")

MAIOR = [0, 2, 4, 5, 7, 9, 11]
MENOR = [0, 2, 3, 5, 7, 8, 10]
# estilo: escala, batidas por minuto, acordes (graus da escala), bateria, timbre da melodia, inglês
ESTILOS = {
    "alegre": (MAIOR, 120, [0, 4, 5, 3], "pop", "quadrada", "happy upbeat"),
    "calma": (MAIOR, 72, [0, 5, 3, 4], None, "seno", "calm relaxing lo-fi"),
    "epica": (MENOR, 92, [0, 5, 2, 6], "epica", "serra", "epic cinematic orchestral"),
    "misteriosa": (MENOR, 80, [0, 3, 0, 4], "leve", "seno", "mysterious dark ambient"),
    "festa": (MAIOR, 126, [5, 3, 0, 4], "festa", "quadrada", "party dance electronic"),
    "infantil": (MAIOR, 110, [0, 3, 4, 0], "leve", "sino", "cheerful playful kids"),
}

DE_TERCEIROS = [
    "taylor swift", "anitta", "beyonce", "drake", "billie eilish", "the weeknd", "michael jackson",
    "beatles", "ac/dc", "acdc", "coldplay", "imagine dragons", "bad bunny", "ed sheeran",
    "marilia mendonca", "henrique e juliano", "ze felipe", "ludmilla", "bts", "blackpink",
    "disney", "pokemon", "super mario", "minecraft", "star wars", "harry potter", "coca-cola",
    "coca cola", "mcdonald", "nike", "netflix",
]


class SemInternet(Exception):
    pass


def _sem_acento(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def de_terceiros(texto: str) -> str | None:
    t = " " + re.sub(r"[^a-z0-9/\- ]+", " ", _sem_acento(texto)) + " "
    for nome in DE_TERCEIROS:
        if re.search(r"(?<![a-z0-9])" + re.escape(nome) + r"(?![a-z0-9])", t):
            return nome
    return None


def _slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _sem_acento(texto)).strip("-")[:40].rstrip("-") or "musica"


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
    pasta = Path(escolhida).expanduser() if escolhida else _pasta_xdg("MUSIC", "Músicas") / "Atlas"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def abrir(caminho: Path):
    """Toca no programa padrão (os testes trocam esta função)."""
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(caminho)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


# ------------------------------------------------------------------ compositor local

def _nota(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _onda(freq: float, n: int, timbre: str) -> np.ndarray:
    t = np.arange(n) / TAXA
    fase = 2 * np.pi * freq * t
    if timbre == "quadrada":
        return 0.6 * np.sign(np.sin(fase)) * 0.5 + 0.5 * np.sin(fase)
    if timbre == "serra":
        return 0.7 * (2 * ((freq * t) % 1.0) - 1) * 0.6 + 0.4 * np.sin(fase)
    if timbre == "sino":
        return np.sin(fase) + 0.4 * np.sin(2 * fase) * np.exp(-t * 6) + 0.2 * np.sin(3.01 * fase)
    return np.sin(fase)


def _envelope(n: int, ataque: float = 0.01, queda: float = 4.0) -> np.ndarray:
    t = np.arange(n) / TAXA
    return np.minimum(1.0, t / max(ataque, 1e-4)) * np.exp(-t * queda)


def _somar(pista: np.ndarray, som: np.ndarray, inicio: int):
    fim = min(len(pista), inicio + len(som))
    if fim > inicio:
        pista[inicio:fim] += som[: fim - inicio]


def compor(descricao: str, estilo: str = "alegre", segundos: float = 20.0,
           jingle: bool = False) -> np.ndarray:
    """Áudio mono float32 (-1..1). A mesma descrição + estilo dá sempre a mesma música."""
    escala, bpm, acordes, bateria, timbre, _ = ESTILOS.get(estilo, ESTILOS["alegre"])
    semente = int(hashlib.sha1(f"{estilo}|{descricao}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(semente)
    tonica = 57 + int(rng.integers(0, 7))                       # lá a mi
    batida = 60.0 / bpm
    compassos = max(2, int(round(segundos / (4 * batida))))
    if jingle:
        compassos = min(compassos, 6)
    n_total = int((compassos * 4 + 2) * batida * TAXA)
    pista = np.zeros(n_total, dtype=np.float64)
    nb = int(batida * TAXA)

    def grau(g: int, oitava: int = 0) -> int:
        return tonica + escala[g % 7] + 12 * (g // 7 + oitava)

    # motivo de 8 colcheias que se repete com variação (dá cara de "música")
    motivo = [int(rng.integers(0, 5)) for _ in range(8)]
    ritmo = [1 if rng.random() < 0.7 else 0 for _ in range(8)]
    ritmo[0] = 1
    for c in range(compassos):
        g = acordes[c % len(acordes)]
        if jingle and c == compassos - 1:
            g = 0                                               # termina em casa
        inicio = c * 4 * nb
        # acordes (pad) e baixo
        for d in (0, 2, 4):
            som = _onda(_nota(grau(g + d)), 4 * nb, "seno") * _envelope(4 * nb, 0.05, 0.6) * 0.10
            _somar(pista, som, inicio)
        for b in range(4):
            som = _onda(_nota(grau(g, -2)), nb, "seno") * _envelope(nb, 0.005, 3.0) * 0.22
            _somar(pista, som, inicio + b * nb)
        # melodia em colcheias: notas do acorde + passos do motivo
        variacao = c % 4 == 3
        for k in range(8):
            if not ritmo[k] or (variacao and k > 5):
                continue
            passo = motivo[k] + (int(rng.integers(-1, 2)) if variacao else 0)
            midi = grau(g + [0, 2, 4, 1, 3][passo % 5], 1)
            n = nb // 2 if k < 7 else nb
            som = _onda(_nota(midi), n, timbre) * _envelope(n, 0.01, 5.0) * 0.16
            _somar(pista, som, inicio + k * (nb // 2))
        # bateria
        if bateria:
            for b in range(4):
                pos = inicio + b * nb
                if bateria in ("pop", "festa", "epica") or b % 2 == 0:
                    n = int(0.18 * TAXA)
                    t = np.arange(n) / TAXA
                    bumbo = np.sin(2 * np.pi * (50 + 90 * np.exp(-t * 30)) * t) * np.exp(-t * 18)
                    _somar(pista, bumbo * (0.45 if bateria == "epica" else 0.35), pos)
                if bateria in ("pop", "festa") and b % 2 == 1:
                    n = int(0.12 * TAXA)
                    caixa = rng.standard_normal(n) * _envelope(n, 0.001, 25) * 0.12
                    _somar(pista, caixa, pos)
                if bateria != "epica":
                    n = int(0.04 * TAXA)
                    chimbal = rng.standard_normal(n) * _envelope(n, 0.001, 80) * 0.05
                    _somar(pista, chimbal, pos + nb // 2)
    # acorde final (jingle) e saída suave
    final = compassos * 4 * nb
    for d in (0, 2, 4, 7):
        _somar(pista, _onda(_nota(grau(d, 1 if d == 7 else 0)), 2 * nb, "seno")
               * _envelope(2 * nb, 0.01, 1.5) * 0.12, final)
    fade = min(len(pista), int(1.5 * TAXA))
    pista[-fade:] *= np.linspace(1, 0, fade)
    pico = float(np.max(np.abs(pista))) or 1.0
    return (pista / pico * 0.85).astype(np.float32)


def gravar_wav(audio: np.ndarray, destino: Path):
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


# ------------------------------------------------------------------ ElevenLabs

def baixar(url: str, dados: bytes, cabecalhos: dict, tempo: float = 150.0) -> tuple[bytes, str]:
    """POST que devolve (bytes, content-type). Os testes trocam esta função."""
    pedido = urllib.request.Request(url, data=dados, headers={"User-Agent": AGENTE, **cabecalhos})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            return r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read()[:200].decode('utf-8', 'replace')}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SemInternet(str(e)) from e


def _eleven(prompt: str, segundos: float, chave: str) -> bytes:
    corpo = json.dumps({"prompt": prompt, "music_length_ms": int(segundos * 1000),
                        "model_id": "music_v1"}).encode()
    dados, tipo = baixar(URL_ELEVEN, corpo, {"xi-api-key": chave,
                                             "Content-Type": "application/json"})
    if "audio" not in tipo and dados[:3] != b"ID3" and dados[:2] != b"\xff\xfb":
        raise RuntimeError("a ElevenLabs não devolveu áudio")
    return dados


# ------------------------------------------------------------------ ferramentas

@plugin.ferramenta(
    descricao=("Cria uma música nova (instrumental) ou um jingle curto, por exemplo para estudar, "
               "para um vídeo ou para uma loja. 'descricao' em inglês, curta (clima, instrumentos, "
               "para quê). 'letra' só se a pessoa quiser música cantada (precisa da ElevenLabs). "
               "Não imita artista, música ou marca de outra pessoa."),
    parametros={
        "descricao": {"type": "string"},
        "estilo": {"type": "string", "enum": list(ESTILOS)},
        "segundos": {"type": "integer", "minimum": 5, "maximum": 120},
        "jingle": {"type": "boolean", "description": "Curtinha, com final marcante."},
        "letra": {"type": "string", "description": "Letra em português (opcional)."},
    },
    obrigatorios=["descricao"], nivel="avisa", tempo_maximo=180)
def criar_musica(descricao: str, estilo: str = "alegre", segundos: int = 0, jingle: bool = False,
                 letra: str = "") -> Resultado:
    descricao = (descricao or "").strip() or estilo
    marca = de_terceiros(f"{descricao} {letra}")
    if marca:
        return Resultado(False, f"Não faço música imitando {marca}: é de outra pessoa. "
                                "Posso criar uma original com o mesmo clima?")
    estilo = estilo if estilo in ESTILOS else "alegre"
    segundos = int(segundos or (10 if jingle else 30))
    segundos = max(5, min(120, segundos))
    servico = plugin.configuracao("servico", "local")
    nome = f"{time.strftime('%Y-%m-%d_%H%M%S')}_{'jingle' if jingle else 'musica'}-{_slug(descricao)}"
    plugin.mostrar("🎵 Compondo…")
    aviso = ""
    if servico == "elevenlabs":
        chave = plugin.token("elevenlabs")
        if not chave:
            return Resultado(False, "Falta a chave da ElevenLabs: coloque em Plugins, Música com "
                                    "IA, Configurar. Ou escolha compor no PC, que é grátis.")
        prompt = f"{ESTILOS[estilo][5]} {'short catchy jingle' if jingle else 'song'}: {descricao}."
        prompt += f" Sung in Brazilian Portuguese, lyrics: {letra}" if letra else " Instrumental only."
        try:
            destino = pasta_saida() / (nome + ".mp3")
            destino.write_bytes(_eleven(prompt, segundos, chave))
        except SemInternet:
            servico, aviso = "local", "Sem internet, então fiz aqui no PC. "
        except Exception as e:
            return Resultado(False, f"A ElevenLabs não aceitou ({str(e)[:80]}).")
    if servico != "elevenlabs":
        if letra:
            aviso += "Cantada só com a ElevenLabs; fiz a parte instrumental. "
        destino = pasta_saida() / (nome + ".wav")
        gravar_wav(compor(descricao, estilo, segundos, jingle), destino)
    plugin.config.salvar(ultima=str(destino))
    plugin.mostrar("🎵 Música pronta")
    if plugin.configuracao("tocar", True):
        abrir(destino)
    return Resultado(True, aviso + f"Pronto, {'o jingle' if jingle else 'a música'} está em "
                               f"{destino.parent.name}.", dados={"arquivo": str(destino)},
                     verificado=True)


@plugin.ferramenta(
    descricao="Toca de novo a última música ou jingle criado pelo Atlas.",
    nivel="livre")
def tocar_ultima_musica() -> Resultado:
    ultima = plugin.config.ler("ultima")
    if not ultima or not Path(ultima).exists():
        return Resultado(False, "Ainda não criei nenhuma música.")
    abrir(Path(ultima))
    return Resultado(True, "Tocando a última que eu criei.")
