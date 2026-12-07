# SPDX-License-Identifier: MIT
"""Plugin Vídeos curtos: cortar, deixar em pé (9:16), pôr trilha e legendar.

Tudo com o ffmpeg do PC, sempre pela fila de coisas pesadas
(flock /tmp/atlas-pesado.lock nice -n 19): um vídeo por vez, prioridade baixa. O trabalho roda
numa thread; a ferramenta responde na hora ("comecei") e o Atlas avisa quando fica pronto.
A original nunca muda: cada passo salva um arquivo novo em Vídeos/Atlas.

Legenda: o áudio vai para o mesmo "ouvido" que o Atlas usa (Groq, OpenAI ou o modelo no PC),
pedindo os tempos de cada frase; vira um .srt (salvo junto) e é gravada no vídeo.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata
from pathlib import Path

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

VIDEOS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")
AUDIOS = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus")
MAX_LEGENDA_S = 10 * 60
CODIFICAR = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]

_trava = threading.Lock()
_atual: threading.Thread | None = None


# ------------------------------------------------------------------ comuns

def _sem_acento(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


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
    pasta = Path(escolhida).expanduser() if escolhida else _pasta_xdg("VIDEOS", "Vídeos") / "Atlas"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def abrir(caminho: Path):
    """Abre no programa padrão (os testes trocam esta função)."""
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(caminho)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def pesado(cmd: list) -> list:
    fila = ["nice", "-n", "19"] + cmd
    if shutil.which("flock"):
        fila = ["flock", "/tmp/atlas-pesado.lock"] + fila
    return fila


def rodar(cmd: list, cwd: Path | None = None, tempo: float = 1800) -> subprocess.CompletedProcess:
    """Comando pesado pela fila (os testes trocam esta função)."""
    return subprocess.run(pesado(cmd), capture_output=True, timeout=tempo,
                          cwd=str(cwd) if cwd else None)


def sondar(arquivo: Path) -> dict:
    """{"duracao": s, "audio": bool, "largura", "altura"} pelo ffprobe (leve; os testes trocam)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type,width,height", "-of", "json", str(arquivo)],
                       capture_output=True, text=True, timeout=30)
    dados = json.loads(r.stdout or "{}")
    streams = dados.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    return {"duracao": float(dados.get("format", {}).get("duration") or 0),
            "audio": any(s.get("codec_type") == "audio" for s in streams),
            "largura": video.get("width", 0), "altura": video.get("height", 0)}


def segundos(valor) -> float | None:
    """'1:05', '65', '1m5s', '1 minuto e 5' -> 65.0"""
    if valor is None or valor == "":
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    t = _sem_acento(str(valor)).strip().replace(",", ".")
    if re.fullmatch(r"\d+(\.\d+)?", t):
        return float(t)
    if re.fullmatch(r"\d+(:\d{1,2}){1,2}(\.\d+)?", t):
        total = 0.0
        for parte in t.split(":"):
            total = total * 60 + float(parte)
        return total
    h = re.search(r"(\d+)\s*h", t)
    m = re.search(r"(\d+)\s*m(?!s)", t)
    s = re.search(r"(\d+(?:\.\d+)?)\s*s", t) or re.search(r"\be\s+(\d+(?:\.\d+)?)\s*$", t)
    if not (h or m or s):
        return None
    return (int(h.group(1)) * 3600 if h else 0) + (int(m.group(1)) * 60 if m else 0) \
        + (float(s.group(1)) if s else 0)


def _pastas_busca() -> list[Path]:
    return [pasta_saida(), _pasta_xdg("VIDEOS", "Vídeos"), _pasta_xdg("DOWNLOAD", "Downloads"),
            _pasta_xdg("DESKTOP", "Área de trabalho")]


def _arquivos(pastas, exts) -> list[Path]:
    achados = []
    for pasta in pastas:
        if pasta.is_dir():
            achados += [p for p in pasta.iterdir() if p.is_file() and p.suffix.lower() in exts]
    return sorted(achados, key=lambda p: -p.stat().st_mtime)


def achar_video(nome: str = "") -> Path | None:
    """Caminho, parte do nome, ou (vazio) o vídeo mais novo — o último feito aqui conta."""
    if nome:
        p = Path(nome).expanduser()
        if p.is_file():
            return p
        alvo = _sem_acento(nome)
        return next((q for q in _arquivos(_pastas_busca(), VIDEOS) if alvo in _sem_acento(q.name)), None)
    todos = _arquivos(_pastas_busca(), VIDEOS)
    return todos[0] if todos else None


def achar_musica(nome: str = "") -> Path | None:
    """Caminho, parte do nome ou (vazio) a última do plugin Música com IA / a mais nova de Músicas."""
    if nome:
        p = Path(nome).expanduser()
        if p.is_file():
            return p
    pastas = [_pasta_xdg("MUSIC", "Músicas") / "Atlas", _pasta_xdg("MUSIC", "Músicas"),
              _pasta_xdg("DOWNLOAD", "Downloads")]
    todos = _arquivos(pastas, AUDIOS)
    if nome:
        alvo = _sem_acento(nome)
        return next((q for q in todos if alvo in _sem_acento(q.name)), None)
    try:                                           # a última criada pelo plugin Música com IA
        cfg = json.loads((plugin.pasta.parent / "musica_ia" / "config.json").read_text("utf-8"))
        if cfg.get("ultima") and Path(cfg["ultima"]).is_file():
            return Path(cfg["ultima"])
    except (OSError, ValueError, RuntimeError):
        pass
    return todos[0] if todos else None


def _destino(origem: Path, sufixo: str) -> Path:
    base = re.sub(r"_(corte|vertical|trilha|legenda)(_\d+)?$", "", origem.stem)[:60]
    destino = pasta_saida() / f"{base}_{sufixo}.mp4"
    n = 2
    while destino.exists():
        destino = pasta_saida() / f"{base}_{sufixo}_{n}.mp4"
        n += 1
    return destino


# ------------------------------------------------------------------ trabalho em segundo plano

def _comecar(titulo: str, trabalho) -> Resultado:
    """Roda trabalho() -> (ok, frase, arquivo|None) numa thread e avisa no fim."""
    global _atual
    if not shutil.which("ffmpeg"):
        return Resultado(False, "Para editar vídeo eu preciso do ffmpeg instalado.")
    with _trava:
        if _atual is not None and _atual.is_alive():
            return Resultado(False, "Ainda estou terminando o outro vídeo. Te aviso quando acabar.")

        def rodar_trabalho():
            try:
                ok, frase, arquivo = trabalho()
            except subprocess.TimeoutExpired:
                ok, frase, arquivo = False, "O vídeo demorou demais e eu parei.", None
            except Exception as e:                       # nunca derruba o Atlas
                ok, frase, arquivo = False, f"Não deu para {titulo} ({str(e)[:80]}).", None
            if ok and arquivo:
                plugin.config.salvar(ultimo=str(arquivo))
                if plugin.configuracao("abrir", True):
                    abrir(arquivo)
            plugin.avisar(frase)

        _atual = threading.Thread(target=rodar_trabalho, daemon=True, name=f"video-{titulo}")
        _atual.start()
    plugin.mostrar(f"🎬 {titulo}…")
    return Resultado(True, f"Comecei a {titulo}. Te aviso quando ficar pronto.")


def _erro_ffmpeg(r) -> str:
    linhas = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    return linhas[-1][:80] if linhas else "erro do ffmpeg"      # stderr só com espaço não quebra


# ------------------------------------------------------------------ ferramentas

PARAM_ARQUIVO = {"type": "string",
                 "description": "Caminho ou parte do nome. Vazio = o vídeo mais novo (o último editado)."}


@plugin.ferramenta(
    descricao=("Corta um pedaço de um vídeo (do início ao fim pedidos). Tempos como '1:05' ou "
               "'65'. Sem 'fim', vai até o final; com 'duracao', corta essa quantidade."),
    parametros={"inicio": {"type": "string"}, "fim": {"type": "string"},
                "duracao": {"type": "string"}, "arquivo": PARAM_ARQUIVO},
    nivel="avisa", tempo_maximo=15)
def cortar_video(inicio: str = "0", fim: str = "", duracao: str = "", arquivo: str = "") -> Resultado:
    origem = achar_video(arquivo)
    if origem is None:
        return Resultado(False, "Não achei o vídeo. Fala o nome dele ou põe em Vídeos.")
    ini, fi, dur = segundos(inicio) or 0.0, segundos(fim), segundos(duracao)
    if fi is not None and fi <= ini:
        return Resultado(False, "O fim precisa ser depois do começo.")
    tamanho = dur if dur else (fi - ini if fi is not None else None)

    def trabalho():
        destino = _destino(origem, "corte")
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{ini:.3f}", "-i", str(origem)]
        if tamanho:
            cmd += ["-t", f"{tamanho:.3f}"]
        r = rodar(cmd + CODIFICAR + [str(destino)])
        if r.returncode != 0 or not destino.exists():
            return False, f"Não consegui cortar o vídeo ({_erro_ffmpeg(r)}).", None
        return True, "O corte do vídeo ficou pronto.", destino
    return _comecar("cortar o vídeo", trabalho)


@plugin.ferramenta(
    descricao=("Deixa um vídeo em pé (9:16, 1080x1920) para Reels, TikTok e Shorts: o vídeo fica "
               "inteiro no meio com um fundo desfocado dele mesmo, sem cortar nada importante."),
    parametros={"arquivo": PARAM_ARQUIVO}, nivel="avisa", tempo_maximo=15)
def video_vertical(arquivo: str = "") -> Resultado:
    origem = achar_video(arquivo)
    if origem is None:
        return Resultado(False, "Não achei o vídeo. Fala o nome dele ou põe em Vídeos.")
    filtro = ("[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
              "boxblur=20:4,eq=brightness=-0.06[fundo];"
              "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease[frente];"
              "[fundo][frente]overlay=(W-w)/2:(H-h)/2,setsar=1[v]")

    def trabalho():
        destino = _destino(origem, "vertical")
        r = rodar(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(origem),
                   "-filter_complex", filtro, "-map", "[v]", "-map", "0:a?"] + CODIFICAR + [str(destino)])
        if r.returncode != 0 or not destino.exists():
            return False, f"Não consegui deixar o vídeo em pé ({_erro_ffmpeg(r)}).", None
        return True, "O vídeo em pé ficou pronto.", destino
    return _comecar("deixar o vídeo em pé", trabalho)


@plugin.ferramenta(
    descricao=("Coloca uma música de fundo num vídeo, misturada com o som dele. Sem 'musica', usa "
               "a última criada pelo Atlas (plugin Música com IA) ou a mais nova da pasta Músicas. "
               "Só músicas da pessoa ou livres de direitos."),
    parametros={"musica": {"type": "string", "description": "Caminho ou parte do nome (opcional)."},
                "volume": {"type": "integer", "minimum": 5, "maximum": 100,
                           "description": "Volume da música em %."},
                "arquivo": PARAM_ARQUIVO},
    nivel="avisa", tempo_maximo=15)
def colocar_trilha(musica: str = "", volume: int = 0, arquivo: str = "") -> Resultado:
    origem = achar_video(arquivo)
    if origem is None:
        return Resultado(False, "Não achei o vídeo. Fala o nome dele ou põe em Vídeos.")
    trilha = achar_musica(musica)
    if trilha is None:
        return Resultado(False, "Não achei a música. Posso criar uma com o plugin Música com IA.")
    vol = max(5, min(100, int(volume or plugin.configuracao("volume_trilha", 25)))) / 100

    def trabalho():
        info = sondar(origem)
        destino = _destino(origem, "trilha")
        if info["audio"]:
            filtro = (f"[1:a]volume={vol:.2f}[m];[0:a][m]amix=inputs=2:duration=first:"
                      "dropout_transition=0:normalize=0[a]")
        else:
            filtro = f"[1:a]volume={min(1.0, vol * 3):.2f}[a]"
        r = rodar(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(origem),
                   "-stream_loop", "-1", "-i", str(trilha), "-filter_complex", filtro,
                   "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                   "-shortest", str(destino)])
        if r.returncode != 0 or not destino.exists():
            return False, f"Não consegui pôr a trilha ({_erro_ffmpeg(r)}).", None
        return True, "O vídeo com trilha ficou pronto.", destino
    return _comecar("pôr a trilha no vídeo", trabalho)


# ---------- legenda

def _tempo_srt(s: float) -> str:
    ms = int(round(s * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def montar_srt(trechos: list) -> str:
    """trechos: [(inicio, fim, texto)] -> SRT, com frases longas quebradas em 2 linhas."""
    blocos = []
    for i, (a, b, texto) in enumerate((t for t in trechos if t[2].strip()), 1):
        palavras = texto.strip().split()
        if len(texto) > 42 and len(palavras) > 3:
            meio = len(palavras) // 2
            texto = " ".join(palavras[:meio]) + "\n" + " ".join(palavras[meio:])
        blocos.append(f"{i}\n{_tempo_srt(a)} --> {_tempo_srt(b)}\n{texto.strip()}\n")
    return "\n".join(blocos)


def _segmentos(resp) -> list:
    segs = resp.get("segments") if isinstance(resp, dict) else getattr(resp, "segments", None)
    saida = []
    for s in segs or []:
        pegar = s.get if isinstance(s, dict) else (lambda k, s=s: getattr(s, k, None))
        saida.append((float(pegar("start") or 0), float(pegar("end") or 0), str(pegar("text") or "")))
    return saida


def transcrever(audio: Path) -> list:
    """[(inicio, fim, texto)] pelo mesmo ouvido do Atlas (os testes trocam esta função)."""
    try:
        from config import primeiro_uso
        qual = primeiro_uso.ouvido()
    except Exception:
        qual = "groq"
    if qual == "openai":
        import os
        import httpx
        chave = os.environ.get("OPENAI_API_KEY", "")
        if not chave:
            raise RuntimeError("falta a chave da OpenAI")
        r = httpx.post("https://api.openai.com/v1/audio/transcriptions",
                       headers={"Authorization": f"Bearer {chave}"}, timeout=300,
                       data={"model": "whisper-1", "language": "pt", "response_format": "verbose_json"},
                       files={"file": (audio.name, audio.read_bytes(), "audio/mpeg")})
        r.raise_for_status()
        return _segmentos(r.json())
    if qual == "local":
        codigo = ("import json,sys\nfrom faster_whisper import WhisperModel\n"
                  "m=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=2)\n"
                  "s,_=m.transcribe(sys.argv[1],language='pt')\n"
                  "print(json.dumps([[x.start,x.end,x.text] for x in s]))")
        r = rodar([sys.executable, "-c", codigo, str(audio)], tempo=3600)
        if r.returncode != 0:
            raise RuntimeError("o modelo do PC não transcreveu")
        return [tuple(x) for x in json.loads(r.stdout)]
    from groq import Groq
    from config import ajustes
    modelo = ajustes.MODELOS_OUVIDO.get("groq", ajustes.MODELO_TRANSCRICAO)
    resp = Groq(timeout=300, max_retries=1).audio.transcriptions.create(
        file=(audio.name, audio.read_bytes()), model=modelo, language="pt",
        response_format="verbose_json", temperature=0)
    return _segmentos(resp)


@plugin.ferramenta(
    descricao=("Coloca legenda automática num vídeo (o Atlas ouve o que é falado e escreve na tela, "
               "estilo Reels). Também salva o .srt. Vídeos de até 10 minutos."),
    parametros={"arquivo": PARAM_ARQUIVO}, nivel="avisa", tempo_maximo=15)
def legendar_video(arquivo: str = "") -> Resultado:
    origem = achar_video(arquivo)
    if origem is None:
        return Resultado(False, "Não achei o vídeo. Fala o nome dele ou põe em Vídeos.")
    tamanho = 20 if plugin.configuracao("tamanho_legenda", "grande") == "grande" else 15

    def trabalho():
        info = sondar(origem)
        if not info["audio"]:
            return False, "Esse vídeo não tem som, então não tem o que legendar.", None
        if info["duracao"] > MAX_LEGENDA_S:
            return False, "Esse vídeo é longo demais para legendar: corta ele antes.", None
        destino = _destino(origem, "legenda")
        with tempfile.TemporaryDirectory(prefix="atlas-legenda-") as tmp:
            tmp = Path(tmp)
            r = rodar(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(origem),
                       "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(tmp / "audio.mp3")])
            if r.returncode != 0:
                return False, "Não consegui tirar o som do vídeo.", None
            try:
                trechos = transcrever(tmp / "audio.mp3")
            except Exception as e:
                return False, f"Não consegui ouvir o vídeo ({str(e)[:60]}). Sem internet?", None
            srt = montar_srt(trechos)
            if not srt.strip():
                return False, "Não ouvi ninguém falando nesse vídeo.", None
            (tmp / "legenda.srt").write_text(srt, encoding="utf-8")
            estilo = (f"FontName=Sans,FontSize={tamanho},Bold=1,PrimaryColour=&H00FFFFFF,"
                      "OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=60")
            r = rodar(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(origem),
                       "-vf", f"subtitles=legenda.srt:force_style='{estilo}'"] + CODIFICAR
                      + [str(destino)], cwd=tmp)
            if r.returncode != 0 or not destino.exists():
                return False, f"Não consegui gravar a legenda ({_erro_ffmpeg(r)}).", None
            destino.with_suffix(".srt").write_text(srt, encoding="utf-8")
        return True, "O vídeo legendado ficou pronto.", destino
    return _comecar("legendar o vídeo", trabalho)


def esperar(tempo: float = 30) -> bool:
    """Para os testes: espera o trabalho em andamento acabar."""
    t = _atual
    if t is not None:
        t.join(tempo)
        return not t.is_alive()
    return True

