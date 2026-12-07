"""De onde vem a voz do Atlas, e a reserva automática na Piper.

Todas as vozes têm o mesmo jeito (o que a voz/thalita.py usa):
  pedir(texto)  -> gera pedaços de áudio (MP3 ou WAV; a Thalita descobre pelo começo)
  aquecer()     -> prepara a conexão/modelo antes de precisar
  id_cache      -> nome que separa o cache de frases curtas de uma voz e de outra

  edge    Microsoft Edge (voz/nuvem_edge.py). Padrão. Grátis, mas não é um serviço oficial.
  piper   Piper no próprio PC (pip "piper-tts" + o modelo pt_BR em <DADOS>/piper). Grátis, sem
          internet. É também a RESERVA: se a voz principal falhar VOZ_FALHAS_RESERVA vezes
          seguidas, a frase sai pela Piper, e as próximas também por VOZ_RESERVA_MINUTOS; depois
          ele tenta a principal de novo.
  openai  OpenAI (gpt-4o-mini-tts). A pessoa paga a OpenAI. Sai do ar em 06/01/2027 (aviso da
          própria OpenAI); depois disso, a Piper assume sozinha pela reserva.
"""
from __future__ import annotations

import io
import logging
import os
import threading
import time
import wave
from pathlib import Path

from config import ajustes

log = logging.getLogger("atlas.voz.provedores")


class ErroVoz(RuntimeError):
    pass


# ------------------------------------------------------------------ Piper
def arquivo_piper(nome: str | None = None) -> Path:
    nome = nome or ajustes.PIPER_VOZ
    return Path(ajustes.DADOS) / "piper" / f"{nome}.onnx"


def _modulo_piper():
    """O pacote novo chama piper_tts; o antigo, piper."""
    try:
        import piper_tts as m
    except ImportError:
        import piper as m
    return m


def piper_instalada() -> bool:
    import importlib.util
    for nome in ("piper_tts", "piper"):
        try:
            if importlib.util.find_spec(nome) is not None:
                return True
        except (ImportError, ValueError):
            pass
    return False


def piper_pronta() -> bool:
    """Pacote instalado e o modelo de voz (.onnx + .onnx.json) baixado."""
    arq = arquivo_piper()
    return piper_instalada() and arq.exists() and arq.with_suffix(".onnx.json").exists()


class VozPiper:
    formato = "wav"

    def __init__(self, modelo: str | Path | None = None, carregar=None):
        self.modelo = Path(modelo) if modelo else arquivo_piper()
        self.id_cache = "piper:" + self.modelo.stem
        self._carregar = carregar          # nos testes: função que devolve uma voz falsa
        self._voz = None
        self._trava = threading.Lock()

    def _pegar(self):
        with self._trava:
            if self._voz is None:
                if self._carregar:
                    self._voz = self._carregar(self.modelo)
                else:
                    if not self.modelo.exists():
                        raise ErroVoz("a voz Piper não foi baixada")
                    self._voz = _modulo_piper().PiperVoice.load(str(self.modelo))
            return self._voz

    def aquecer(self):
        threading.Thread(target=self._aquecer, daemon=True, name="piper-aquecer").start()

    def _aquecer(self):
        try:
            self._pegar()
        except Exception as e:
            log.info("Piper não carregou (%s)", e)

    def pedir(self, texto: str):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            self._pegar().synthesize_wav(texto, w)
        dados = buf.getvalue()
        if len(dados) <= 44:
            raise ErroVoz("a Piper voltou vazia")
        yield dados


# ------------------------------------------------------------------ OpenAI
class VozOpenAI:
    URL = "https://api.openai.com/v1/audio/speech"
    formato = "mp3"
    INSTRUCOES = "Fale em português do Brasil, com jeito natural, calmo e um pouco seco."

    def __init__(self, voz: str | None = None, modelo: str | None = None, transporte=None):
        self.voz = voz or next(iter(ajustes.VOZES_OPENAI))
        self.modelo = modelo or ajustes.MODELO_VOZ_OPENAI
        self.id_cache = f"openai:{self.modelo}:{self.voz}"
        self.transporte = transporte
        self._http = None

    def http(self):
        if self._http is None:
            import httpx
            self._http = httpx.Client(timeout=httpx.Timeout(15.0, connect=8.0),
                                      transport=self.transporte)
        return self._http

    def aquecer(self):
        pass

    def pedir(self, texto: str):
        chave = os.environ.get("OPENAI_API_KEY", "").strip()
        if not chave:
            raise ErroVoz("falta a chave da OpenAI para falar")
        corpo = {"model": self.modelo, "voice": self.voz, "input": texto,
                 "response_format": "mp3", "instructions": self.INSTRUCOES}
        with self.http().stream("POST", self.URL, json=corpo,
                                headers={"Authorization": f"Bearer {chave}"}) as r:
            if r.status_code >= 400:
                r.read()
                raise ErroVoz(f"a OpenAI recusou a voz (HTTP {r.status_code})")
            veio = False
            for pedaco in r.iter_bytes():
                if pedaco:
                    veio = True
                    yield pedaco
        if not veio:
            raise ErroVoz("a OpenAI voltou vazia")


# ------------------------------------------------------------------ reserva automática
class VozComReserva:
    """A voz principal; depois de `limite` falhas seguidas, a reserva (Piper).

    Só troca antes de sair som: se a principal cair no meio de uma frase, o erro sobe (a
    Thalita fala o que já chegou). Frases ditas pela reserva ficam em `pela_reserva`, para a
    Thalita não guardar no cache como se fossem da voz principal.
    """

    def __init__(self, principal, reserva, limite: int | None = None,
                 minutos: float | None = None, relogio=time.time):
        self.principal = principal
        self.reserva = reserva
        self.limite = limite or ajustes.VOZ_FALHAS_RESERVA
        self.segundos = 60 * (ajustes.VOZ_RESERVA_MINUTOS if minutos is None else minutos)
        self.relogio = relogio
        self.falhas = 0
        self.caiu_em = None
        self.pela_reserva: set = set()
        self.ao_trocar = []                  # funções(na_reserva: bool)
        self._trava = threading.Lock()       # a Thalita pede 2 frases ao mesmo tempo
        self.id_cache = getattr(principal, "id_cache", "")

    @property
    def na_reserva(self) -> bool:
        return self.caiu_em is not None and self.relogio() - self.caiu_em < self.segundos

    def aquecer(self):
        alvo = self.reserva if self.na_reserva else self.principal
        alvo.aquecer()

    def _avisar(self, na_reserva):
        for f in list(self.ao_trocar):
            try:
                f(na_reserva)
            except Exception:
                log.exception("ao_trocar")

    def _pela_reserva(self, texto):
        self.pela_reserva.add(texto)
        if len(self.pela_reserva) > 200:
            self.pela_reserva = set(list(self.pela_reserva)[-100:])
        yield from self.reserva.pedir(texto)

    def pedir(self, texto: str):
        if self.na_reserva:
            yield from self._pela_reserva(texto)
            return
        while True:
            saiu = False
            try:
                for pedaco in self.principal.pedir(texto):
                    saiu = True
                    yield pedaco
            except GeneratorExit:
                raise
            except Exception as e:
                if saiu:
                    raise
                with self._trava:
                    self.falhas += 1
                    falhas = self.falhas
                    caiu_agora = falhas >= self.limite and self.caiu_em is None
                    if falhas >= self.limite:
                        self.caiu_em = self.relogio()
                log.warning("Voz principal falhou (%d seguida%s): %s", falhas,
                            "s" if falhas > 1 else "", e)
                if falhas < self.limite:
                    continue                 # tenta a principal mais uma vez
                if caiu_agora:
                    log.warning("Voz: falando pela Piper (reserva).")
                    self._avisar(True)
                yield from self._pela_reserva(texto)
                return
            with self._trava:
                voltou = self.caiu_em is not None
                self.falhas, self.caiu_em = 0, None
            if voltou:
                log.info("Voz principal voltou.")
                self._avisar(False)
            return


# ------------------------------------------------------------------ escolha
def criar(provedor: str | None = None, voz: str | None = None):
    """A voz escolhida (configurador/Ajustes), com a Piper de reserva quando ela está pronta."""
    if provedor is None:
        try:
            from config import primeiro_uso
            provedor = primeiro_uso.voz_provedor()
            if provedor == "openai":
                voz = voz or primeiro_uso.voz_openai()
        except Exception:
            provedor = "edge"
    if provedor == "piper":
        return VozPiper()
    if provedor == "openai":
        principal = VozOpenAI(voz)
    else:
        from voz.nuvem_edge import NuvemEdge
        principal = NuvemEdge(voz or ajustes.VOZ)
        principal.id_cache = voz or ajustes.VOZ      # o cache antigo do Edge continua valendo
    if piper_pronta():
        return VozComReserva(principal, VozPiper())
    log.info("Voz sem reserva: a Piper não está instalada (./instalar.sh baixa ela).")
    return principal


def amostra(provedor: str, voz: str | None, texto: str) -> tuple[bytes, str]:
    """Uma frase inteira para tocar de exemplo no configurador: (bytes, extensão)."""
    if provedor == "piper":
        v = VozPiper()
    elif provedor == "openai":
        v = VozOpenAI(voz)
    else:
        from voz.nuvem_edge import NuvemEdge
        v = NuvemEdge(voz or ajustes.VOZ)
    dados = b"".join(v.pedir(texto))
    return dados, (".wav" if dados[:4] == b"RIFF" else ".mp3")
