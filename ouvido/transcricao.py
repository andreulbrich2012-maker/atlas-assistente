"""Transcrição: o que o usuário falou vira texto.

De onde vem (preferência "ouvido", escolhida no configurador ou nos Ajustes):
  groq    Groq Whisper (o padrão; grátis no plano gratuito do Groq)
  openai  OpenAI (gpt-transcribe; a pessoa paga a OpenAI por minuto)
  local   faster-whisper no próprio PC (grátis, sem internet; modelo "base", ~145 MB,
          baixado uma vez para <DADOS>/whisper; roda com 4 núcleos para não esquentar o PC)
O filtro de "alucinação" (TV, música, "obrigado." no silêncio) vale para todos.
"""
import logging
import re

from config import ajustes

log = logging.getLogger("atlas.transcricao")

# Frases que o Whisper costuma "inventar" em áudio quase vazio
ALUCINACOES = {"", "obrigado.", "obrigada.", "legendas pela comunidade amara.org",
               "tchau.", "e aí", "...", "obrigado por assistir."}


def repetida(texto: str) -> bool:
    """O Whisper, ouvindo música ou TV, inventa a mesma frase várias vezes seguidas
    ("a bateria, a bateria, a bateria..."). Gente não fala assim."""
    partes = [p.strip() for p in re.split(r"[,.!?;]+", texto.lower()) if p.strip()]
    if len(partes) < 3:
        return False
    mais = max(partes.count(p) for p in set(partes))
    if mais < 3 or mais / len(partes) < 0.6:
        return False
    # "Não, não, não. É pra tu colocar Naruto na TV": o usuário repete para cortar o Atlas, mas
    # tem um pedido junto. Só é invenção se quase não sobrar nada além da repetição.
    repetido = max(set(partes), key=partes.count)
    resto = sum(len(p.split()) for p in partes if p != repetido)
    return resto < 3


class _Groq:
    def __init__(self):
        from groq import Groq
        self.cliente = Groq(timeout=20, max_retries=2)
        self.modelo = ajustes.MODELOS_OUVIDO.get("groq", ajustes.MODELO_TRANSCRICAO)

    def __call__(self, wav: bytes) -> str:
        r = self.cliente.audio.transcriptions.create(
            file=("fala.wav", wav), model=self.modelo, language="pt", temperature=0)
        from gastos import contador          # o Groq cobra por segundo de áudio (mínimo 10 s)
        contador.registrar_groq(contador.duracao_wav(wav), self.modelo)
        return r.text or ""


class _OpenAI:
    URL = "https://api.openai.com/v1/audio/transcriptions"

    def __init__(self, transporte=None):
        import httpx
        self.http = httpx.Client(timeout=httpx.Timeout(20.0, connect=10.0), transport=transporte)
        self.modelo = ajustes.MODELOS_OUVIDO.get("openai", "gpt-transcribe")

    def __call__(self, wav: bytes) -> str:
        import os
        chave = os.environ.get("OPENAI_API_KEY", "").strip()
        if not chave:
            raise RuntimeError("falta a chave da OpenAI para ouvir")
        r = self.http.post(self.URL, headers={"Authorization": f"Bearer {chave}"},
                           files={"file": ("fala.wav", wav, "audio/wav")},
                           data={"model": self.modelo, "language": "pt",
                                 "response_format": "json"})
        if r.status_code >= 400:
            raise RuntimeError(f"OpenAI recusou a transcrição (HTTP {r.status_code})")
        return (r.json() or {}).get("text") or ""


class _Local:
    """faster-whisper no PC. O modelo carrega na 1ª fala (uns segundos) e fica na memória."""

    def __init__(self, modelo_cls=None):
        self.modelo_cls = modelo_cls
        self.modelo = None
        self.nome = ajustes.MODELOS_OUVIDO.get("local", "base")

    def _carregar(self):
        if self.modelo is None:
            cls = self.modelo_cls
            if cls is None:
                from faster_whisper import WhisperModel as cls
            self.modelo = cls(self.nome, device="cpu", compute_type="int8", cpu_threads=4,
                              download_root=str(ajustes.DADOS / "whisper"))
        return self.modelo

    def __call__(self, wav: bytes) -> str:
        import io
        segmentos, _info = self._carregar().transcribe(
            io.BytesIO(wav), language="pt", beam_size=1, vad_filter=False,
            condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segmentos)


def criar_motor(qual: str, **kw):
    return {"groq": _Groq, "openai": _OpenAI, "local": _Local}.get(qual, _Groq)(**kw)


class Transcritor:
    def __init__(self, qual: str | None = None, motor=None):
        if qual is None:
            try:
                from config import primeiro_uso
                qual = primeiro_uso.ouvido()
            except Exception:
                qual = "groq"
        self.qual = qual
        self.motor = motor or criar_motor(qual)
        log.info("Ouvido: %s", qual)

    @property
    def cliente(self):                      # compatível com quem usava o cliente do Groq
        return getattr(self.motor, "cliente", None)

    def transcrever(self, wav: bytes) -> str:
        texto = (self.motor(wav) or "").strip()
        if texto.lower() in ALUCINACOES or repetida(texto):
            if texto:
                log.info("Ignorei (parece TV/música, não o usuário): %s", texto)
            return ""
        return texto
