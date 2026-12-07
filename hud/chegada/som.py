"""Som da chegada: a música escolhida (se a pessoa colocou o arquivo) ou um "whoosh" curto.

A música fica em ~/.atlas/sons/chegada.mp3 (ou .ogg, .wav, .m4a, .flac) e é tocada
pelo ffplay a partir do refrão (chegada.json ou o detector), com fade in de 0,3 s e
fade out nos últimos 3 segundos. Nada é baixado.
Se não houver música, toca só um whoosh sintetizado com numpy (1,4 s).
"""
import logging
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np

log = logging.getLogger("atlas.chegada")

EXTENSOES = (".mp3", ".ogg", ".wav", ".m4a", ".flac", ".opus")
FADE_SAIDA = 3.0
TAXA = 44100


# O que toca na chegada (o plugin obrigatório "rotinas" muda pelas configurações):
#   "musica"  a música escolhida (ARQUIVO, ou sons/chegada.* se ARQUIVO estiver vazio);
#             sem música, o whoosh, como sempre foi;
#   "whoosh"  só o whoosh curto;
#   "silencio" nada (a animação e o "bem-vindo" continuam).
MODOS = ("musica", "whoosh", "silencio")
MODO = "musica"
ARQUIVO = ""


def definir(modo=None, arquivo=None) -> None:
    global MODO, ARQUIVO
    if modo in MODOS:
        MODO = modo
    if isinstance(arquivo, str):
        ARQUIVO = arquivo.strip()


def achar_musica(pasta: Path, nome: str):
    for ext in EXTENSOES:
        p = Path(pasta) / (nome + ext)
        if p.is_file():
            return p
    return None


def musica_escolhida(pasta: Path, nome: str):
    """A música que vai tocar na chegada, ou None (whoosh ou silêncio)."""
    if MODO != "musica":
        return None
    if ARQUIVO:
        p = Path(ARQUIVO).expanduser()
        if p.is_file() and p.suffix.lower() in EXTENSOES:
            return p
        log.warning("Música da chegada escolhida não existe ou não é áudio: %s", p.name)
    return achar_musica(pasta, nome)


# ---------------- de onde começar a música (o refrão) ----------------
def _decodificar(arquivo: Path, taxa: int, inicio: float = 0.0, duracao: float = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "quiet", "-ss", f"{inicio:.2f}"]
    if duracao:
        cmd += ["-t", f"{duracao:.2f}"]
    cmd += ["-i", str(arquivo), "-ac", "1", "-ar", str(taxa), "-f", "s16le", "-"]
    bruto = subprocess.run(cmd, capture_output=True, timeout=60, stdin=subprocess.DEVNULL).stdout
    return np.frombuffer(bruto, dtype=np.int16).astype(np.float32) / 32768.0


def achar_refrao(arquivo: Path, trecho: float = 20.0) -> float:
    """Palpite do refrão: o ponto em que começa o trecho de maior energia SUSTENTADA
    logo depois de um trecho mais calmo. Barato: a música inteira em mono 4 kHz,
    energia em janelas de 0,5 s. Devolve o segundo onde começar."""
    taxa, janela = 4000, 0.5
    x = _decodificar(arquivo, taxa)
    passo = int(taxa * janela)
    n = len(x) // passo
    if n * janela < 24:
        return 0.0
    e = np.sqrt(np.mean(x[:n * passo].reshape(n, passo) ** 2, axis=1))
    e = e / (e.max() + 1e-9)
    depois, antes = int(10 / janela), int(6 / janela)
    soma = np.concatenate([[0.0], np.cumsum(e)])
    media = lambda a, b: (soma[b] - soma[a]) / max(1, b - a)
    melhor, onde = -1e9, 0
    ultimo = n - depois                        # precisa caber a janela de 10 s
    for i in range(antes, max(antes + 1, ultimo)):
        forte, calmo = media(i, min(n, i + depois)), media(i - antes, i)
        nota = forte + 0.8 * (forte - calmo) - 0.1 * (i / n)   # leve preferência pelo primeiro refrão
        if nota > melhor:
            melhor, onde = nota, i
    # recua até o ataque: o primeiro pedaço da subida que já passa da metade da força
    while onde > 0 and e[onde - 1] > 0.5 * e[onde] and e[onde - 1] > e[max(0, onde - antes):onde].mean():
        onde -= 1
    return round(onde * janela, 2)


def configuracao_musica(arquivo: Path, inicio_padrao: float, duracao_padrao: float) -> dict:
    """Lê <música>.json ao lado da música (ex.: {"inicio": 65.0, "duracao": 22}).

    O que estiver escrito à mão sempre manda. Se não houver "inicio", o detector de
    refrão roda UMA vez e guarda o palpite no .json (marcado "detectado": true, com o
    tamanho do arquivo; se a música mudar, detecta de novo)."""
    import json
    cfg_arq = Path(arquivo).with_suffix(".json")
    cfg = {}
    if cfg_arq.is_file():
        try:
            cfg = json.loads(cfg_arq.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError) as e:
            log.warning("Não li %s (%s); uso o padrão.", cfg_arq.name, e)
            cfg = {}
    tamanho = Path(arquivo).stat().st_size
    manual = "inicio" in cfg and not cfg.get("detectado")
    valido = "inicio" in cfg and (manual or cfg.get("tamanho") == tamanho)
    if not valido:
        try:
            cfg["inicio"] = achar_refrao(arquivo, float(cfg.get("duracao", duracao_padrao)))
            cfg.update(detectado=True, tamanho=tamanho)
            cfg_arq.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            log.info("Refrão detectado em %.1f s (guardado em %s).", cfg["inicio"], cfg_arq.name)
        except Exception as e:
            log.warning("Não detectei o refrão (%s): começo em %.1f s.", e, inicio_padrao)
            cfg["inicio"] = inicio_padrao
    try:
        inicio = max(0.0, float(cfg.get("inicio", inicio_padrao)))
        duracao = float(cfg.get("duracao", duracao_padrao))
        fade = float(cfg["fade"]) if "fade" in cfg else None
    except (TypeError, ValueError):
        inicio, duracao, fade = inicio_padrao, duracao_padrao, None
    duracao = min(60.0, max(8.0, duracao))
    return {"inicio": inicio, "duracao": duracao,
            "fade": None if fade is None else min(max(0.5, fade), duracao - 1)}


class Musica:
    """Toca um arquivo por `duracao` segundos com fade; parar() corta na hora."""

    def __init__(self, arquivo: Path, duracao: float, inicio: float = 0.0, fade: float = None):
        self.arquivo, self.duracao, self.inicio = Path(arquivo), float(duracao), float(inicio)
        self.fade = fade        # segundos de fade out no fim (None = padrão)
        self.processo = None

    def tocar(self) -> bool:
        if not shutil.which("ffplay"):
            log.warning("ffplay não encontrado: a chegada fica sem música.")
            return False
        fade = self.fade if self.fade is not None else min(FADE_SAIDA, self.duracao / 3)
        filtro = (f"asetpts=PTS-STARTPTS,afade=t=in:st=0:d=0.3,"
                  f"afade=t=out:st={self.duracao - fade:.2f}:d={fade:.2f}")
        cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet",
               "-ss", f"{self.inicio:.2f}", "-t", f"{self.duracao:.2f}", "-af", filtro, str(self.arquivo)]
        self.processo = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
        log.info("Música da chegada: %s", self.arquivo.name)
        return True

    def parar(self):
        p, self.processo = self.processo, None
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()


BPM_PADRAO = 94.0            # andamento padrão quando não há música para analisar


def batidas_fixas(duracao: float, bpm: float = BPM_PADRAO, primeira: float = 0.6) -> list:
    """Sem música (ou se a análise falhar): batidas num BPM fixo. [[segundo, força], ...]"""
    passo = 60.0 / bpm
    n = int((duracao - primeira) / passo) + 1
    return [[round(primeira + i * passo, 3), 1.0 if i % 4 == 0 else 0.6] for i in range(n)]


def analisar_batidas(arquivo: Path, duracao: float, inicio: float = 0.0,
                     bpm: float = BPM_PADRAO) -> list:
    """Acha as batidas do trecho que vai tocar: [[segundo, força 0-1], ...].

    Análise simples e barata (menos de 1 s): o ffmpeg decodifica só o trecho em mono
    11 kHz; a energia de cada pedacinho de 46 ms vira uma curva de "ataques"; o tempo
    é procurado perto do BPM esperado (±10%) e a fase é a que mais coincide com os ataques.
    """
    taxa, salto = 11025, 512
    cmd = ["ffmpeg", "-v", "quiet", "-ss", f"{inicio:.2f}", "-t", f"{duracao:.2f}", "-i", str(arquivo),
           "-ac", "1", "-ar", str(taxa), "-f", "s16le", "-"]
    bruto = subprocess.run(cmd, capture_output=True, timeout=15, stdin=subprocess.DEVNULL).stdout
    x = np.frombuffer(bruto, dtype=np.int16).astype(np.float32) / 32768.0
    n = len(x) // salto
    if n < 64:
        raise ValueError("áudio curto demais")
    energia = np.sqrt(np.mean(x[:n * salto].reshape(n, salto) ** 2, axis=1)) + 1e-5
    ataque = np.maximum(0.0, np.diff(np.log(energia), prepend=np.log(energia[0])))
    ataque -= np.convolve(ataque, np.ones(16) / 16, mode="same")     # tira a média local
    ataque = np.maximum(0.0, ataque)
    por_seg = taxa / salto

    melhor = None
    for b in np.arange(bpm * 0.9, bpm * 1.1, 0.25):
        periodo = 60.0 / b * por_seg
        for fase in np.arange(0, periodo, 0.5):
            idx = np.round(np.arange(fase, n - 1, periodo)).astype(int)
            nota = ataque[idx].mean()
            if melhor is None or nota > melhor[0]:
                melhor = (nota, periodo, fase)
    _, periodo, fase = melhor
    idx = np.round(np.arange(fase, n - 1, periodo)).astype(int)
    forca = np.array([energia[max(0, i - 2):i + 3].max() for i in idx])
    forca = np.clip(forca / (np.percentile(forca, 90) + 1e-6), 0.2, 1.0)
    log.info("Batidas: %.1f BPM, primeira em %.2f s", 60.0 * por_seg / periodo, fase / por_seg)
    return [[round(float(i / por_seg), 3), round(float(f), 2)] for i, f in zip(idx, forca)]


def whoosh(duracao: float = 1.4) -> np.ndarray:
    """Ruído que sobe de agudo e some: o 'vuuush' do orbe entrando."""
    n = int(TAXA * duracao)
    t = np.arange(n) / TAXA
    rng = np.random.default_rng(7)
    ruido = rng.standard_normal(n)
    # filtro passa-banda que varre de 300 Hz a 3 kHz (um passa-baixa de 1 polo móvel)
    corte = 300 * (10 ** (t / duracao))
    a = np.exp(-2 * np.pi * corte / TAXA)
    saida = np.empty(n)
    y = 0.0
    for i in range(n):
        y = (1 - a[i]) * ruido[i] + a[i] * y
        saida[i] = y
    saida = np.diff(saida, prepend=0.0) * 3 + saida      # um pouco de brilho
    envelope = np.sin(np.pi * np.clip(t / duracao, 0, 1)) ** 2 * np.exp(-1.5 * t / duracao)
    saida *= envelope
    return (0.35 * saida / (np.max(np.abs(saida)) + 1e-9)).astype(np.float32)


def tocar_whoosh():
    def _tocar():
        try:
            import sounddevice as sd
            sd.play(whoosh(), TAXA)
            sd.wait()
        except Exception as e:
            log.warning("Whoosh não tocou: %s", e)
    threading.Thread(target=_tocar, daemon=True, name="whoosh").start()
