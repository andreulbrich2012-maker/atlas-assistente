"""Som de alarme gerado na hora com numpy (sem arquivo) e tocado com sounddevice.

  som.tocar()   começa (não bloqueia); repete o toque, com volume subindo devagar
  som.parar()   para na hora (o núcleo chama quando o usuário fala "para" / "tá bom")
  som.tocando() está tocando?

Usa um OutputStream próprio, então não atrapalha a voz nem os bipes de voz/sons.py.
Para sozinho depois de DURACAO_MAXIMA segundos.

O plugin "lembretes" (plugins/exemplos/lembretes) muda, pelas configurações do app:
  ESTILO      "classico" (padrão), "suave" ou "insistente" (ESTILOS)
  ATE_OUVIR   True (padrão): o despertador toca até as 3 palmas (o núcleo usa ALARME_MAXIMO);
              False: para sozinho como o timer (DURACAO_MAXIMA)
Sem o plugin valem os padrões (o mesmo som de sempre).
"""
import threading

import numpy as np

TAXA = 44100
DURACAO_MAXIMA = 60.0
VOLUME_INICIAL = 0.25
VOLUME_FINAL = 0.7
SUBIDA = 20.0              # segundos até o volume máximo

ESTILOS = {"classico": "Clássico (bipes duplos)", "suave": "Suave (notas mais graves)",
           "insistente": "Insistente (bipes rápidos)"}
ESTILO = "classico"
ATE_OUVIR = True

_trava = threading.Lock()
_fluxo = None
_padroes: dict = {}


def definir(estilo: str | None = None, ate_ouvir: bool | None = None) -> None:
    """Chamado pelo plugin lembretes. Valor desconhecido = mantém o atual."""
    global ESTILO, ATE_OUVIR
    if estilo in ESTILOS:
        ESTILO = estilo
    if ate_ouvir is not None:
        ATE_OUVIR = bool(ate_ouvir)


def gerar_padrao(taxa: int = TAXA, estilo: str = "classico") -> np.ndarray:
    """Dois bipes duplos agudos e uma pausa (~1,2 s), em float32 mono entre -1 e 1.
    "suave": três notas mais graves e uma pausa longa; "insistente": bipes curtos sem parar."""
    def bipe(freq, dur=0.11):
        t = np.arange(int(taxa * dur)) / taxa
        onda = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * freq * 2 * t)
        env = np.minimum(1.0, np.minimum(t, dur - t) / 0.008)   # sem estalo no começo/fim
        return (onda * env / 1.3).astype(np.float32)

    def pausa(dur):
        return np.zeros(int(taxa * dur), np.float32)

    if estilo == "suave":
        return np.concatenate([bipe(523.25, 0.22), pausa(0.08), bipe(659.25, 0.22), pausa(0.08),
                               bipe(783.99, 0.3), pausa(0.9)]) * np.float32(0.9)
    if estilo == "insistente":
        curto = np.concatenate([bipe(1568.0, 0.07), pausa(0.05)])
        return np.concatenate([curto] * 4 + [pausa(0.2)])
    duplo = np.concatenate([bipe(1046.5), pausa(0.06), bipe(1318.5)])
    return np.concatenate([duplo, pausa(0.12), duplo, pausa(0.5)])


def tocando() -> bool:
    return _fluxo is not None


def tocar(duracao_maxima: float = DURACAO_MAXIMA) -> bool:
    """Começa o alarme. Devolve False se não deu para abrir a saída de som."""
    global _fluxo
    import sounddevice as sd

    with _trava:
        if _fluxo is not None:
            return True
        estilo = ESTILO if ESTILO in ESTILOS else "classico"
        if estilo not in _padroes:
            _padroes[estilo] = gerar_padrao(estilo=estilo)
        padrao = _padroes[estilo]
        estado = {"pos": 0, "feito": 0}
        total = int(duracao_maxima * TAXA)

        def callback(saida, quadros, tempo, status):
            idx = (estado["pos"] + np.arange(quadros)) % len(padrao)
            seg = estado["feito"] / TAXA
            vol = VOLUME_INICIAL + (VOLUME_FINAL - VOLUME_INICIAL) * min(1.0, seg / SUBIDA)
            saida[:, 0] = padrao[idx] * vol
            estado["pos"] = (estado["pos"] + quadros) % len(padrao)
            estado["feito"] += quadros
            if estado["feito"] >= total:
                raise sd.CallbackStop

        def acabou():
            global _fluxo
            with _trava:
                if _fluxo is not fluxo:
                    return              # quem parou foi parar(), que já fecha
                _fluxo = None
            threading.Thread(target=_fechar, args=(fluxo,), daemon=True).start()

        try:
            fluxo = sd.OutputStream(samplerate=TAXA, channels=1, dtype="float32",
                                    blocksize=2048, callback=callback, finished_callback=acabou)
            fluxo.start()
        except Exception:
            return False
        _fluxo = fluxo
        return True


def _fechar(fluxo):
    try:
        fluxo.close()
    except Exception:
        pass


def parar() -> None:
    """Para o alarme na hora. Pode chamar de qualquer thread, mesmo sem nada tocando."""
    global _fluxo
    with _trava:
        fluxo, _fluxo = _fluxo, None
    if fluxo is not None:
        try:
            fluxo.abort()
        except Exception:
            pass
        _fechar(fluxo)
