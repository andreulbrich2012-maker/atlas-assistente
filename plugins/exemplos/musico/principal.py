# SPDX-License-Identifier: MIT
"""Pacote Músico: cifras, harmonia, metrônomo, nota de referência, afinador, repertório e ensaios.

- Tudo offline. Cifra no jeito brasileiro: C9 = C com nona adicionada; C7(9) = com sétima.
- Metrônomo numa thread que escreve os cliques (numpy) direto na saída de som (sounddevice),
  acento no 1º tempo; desliga sozinho depois do tempo configurado.
- Afinador: grava alguns segundos do microfone e acha a frequência por autocorrelação (FFT).
"""
from __future__ import annotations

import math
import re
import threading
from datetime import date

import numpy as np

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "musico.json",
                {"repertorio": [], "ensaios": [], "seq": 0})

TAXA = 44100
LETRAS = "CDEFGAB"
NAT = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SUST = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
BEMOL = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
PT = {"C": "Dó", "D": "Ré", "E": "Mi", "F": "Fá", "G": "Sol", "A": "Lá", "B": "Si"}
PT_LETRA = {"do": "C", "re": "D", "mi": "E", "fa": "F", "sol": "G", "la": "A", "si": "B"}
TONS_BEMOL_MAIOR = {"F", "Bb", "Eb", "Ab", "Db", "Gb"}
TONS_BEMOL_MENOR = {"D", "G", "C", "F", "Bb", "Eb"}

# cordas soltas em MIDI, da 1ª (mais aguda) para a última
CORDAS = {
    "violao": [64, 59, 55, 50, 45, 40],
    "baixo": [43, 38, 33, 28],
    "cavaquinho": [74, 71, 67, 62],                       # Ré5 Si4 Sol4 Ré4 (afinação DGBD)
    "ukulele": [69, 64, 60, 67],
}


# ------------------------------------------------------------------ notas

def acidente(texto: str) -> int:
    return texto.count("#") + texto.count("♯") - texto.count("b") - texto.count("♭")


def nome_pt(nome: str) -> str:
    """'F#' -> 'Fá sustenido'; 'Bb' -> 'Si bemol'."""
    base = PT[nome[0]]
    resto = nome[1:]
    if resto == "#":
        return base + " sustenido"
    if resto == "b":
        return base + " bemol"
    if resto == "##":
        return base + " dobrado sustenido"
    if resto == "bb":
        return base + " dobrado bemol"
    return base


def soletrar(letra: str, pc_raiz: int, semitons: int, grau: int) -> str:
    """Nome da nota que fica `semitons` acima da raiz, no `grau` (1..13), com a letra certa."""
    alvo = (pc_raiz + semitons) % 12
    nova = LETRAS[(LETRAS.index(letra) + grau - 1) % 7]
    dif = (alvo - NAT[nova]) % 12
    acc = {0: "", 1: "#", 2: "##", 11: "b", 10: "bb"}.get(dif)
    if acc is None or len(acc) > 1:                     # dobrados: troca pelo enarmônico simples
        return SUST[alvo] if (acc or "").startswith("#") else BEMOL[alvo]
    return nova + acc


def ler_nota(texto) -> tuple[str, int, int | None] | None:
    """'lá', 'A', 'A4', 'fá sustenido', 'Bb', 'si bemol 3' -> (nome, classe 0-11, oitava)."""
    t = str(texto or "").strip()
    m = re.fullmatch(r"([A-Ga-g])([#b♯♭]?)\s*(-?\d)?", t)
    if m:
        letra, acc = m.group(1).upper(), m.group(2).replace("♯", "#").replace("♭", "b")
    else:
        n = b.normal(t)
        m = re.fullmatch(r"(do|re|mi|fa|sol|la|si)\s*(sustenido|bemol)?\s*(-?\d)?", n)
        if not m:
            return None
        letra = PT_LETRA[m.group(1)]
        acc = {"sustenido": "#", "bemol": "b"}.get(m.group(2) or "", "")
    pc = (NAT[letra] + acidente(acc)) % 12
    oitava = int(m.group(3)) if m.group(3) else None
    return letra + acc, pc, oitava


def ler_tom(texto) -> tuple[str, int, bool] | None:
    """'G', 'Em', 'mi menor', 'si bemol maior', 'F#m' -> (nome da tônica, classe, menor?)."""
    t = str(texto or "").strip()
    m = re.fullmatch(r"([A-Ga-g][#b♯♭]?)\s*(m|min|menor|maior|M)?", t)
    if m:
        nota = ler_nota(m.group(1))
        menor = (m.group(2) or "") in ("m", "min", "menor")
    else:
        n = b.normal(t)
        menor = bool(re.search(r"\bmenor\b", n))
        n = re.sub(r"\b(menor|maior|tom|de|em)\b", " ", n).strip()
        nota = ler_nota(n)
    if not nota:
        return None
    return nota[0], nota[1], menor


def frequencia(midi: float) -> float:
    la = float(plugin.configuracao("la_referencia", 440) or 440)
    return la * 2 ** ((midi - 69) / 12)


def midi_nome(midi: int) -> tuple[str, int]:
    return SUST[midi % 12], midi // 12 - 1


# ------------------------------------------------------------------ acordes

ACORDE = re.compile(r"([A-G])([#b♯♭]?)((?:[^/\s]|/(?=\d))*)(?:/([A-G])([#b♯♭]?))?")
QUALIDADE = re.compile(r"(?:maj|min|dim|aug|sus|add|m|M|º|°|ø|\+|-|\(|\)|[#b♯♭]|\d|,|/(?=\d))*")
EXTENSOES = {"9": (14, 9), "b9": (13, 9), "#9": (15, 9), "11": (17, 11), "#11": (18, 11),
             "13": (21, 13), "b13": (20, 13), "6": (9, 6), "2": (14, 9), "4": (17, 11)}


def eh_acorde(token: str) -> bool:
    m = ACORDE.fullmatch(token)
    return bool(m) and bool(QUALIDADE.fullmatch(m.group(3)))


def intervalos(q: str) -> list[tuple[int, int]] | None:
    """Qualidade do acorde -> [(semitons, grau)]. None se não entender."""
    s = (q.replace("°", "dim").replace("º", "dim").replace("ø", "m7b5").replace("♯", "#")
          .replace("♭", "b").replace("maj", "M").replace("min", "m")
          .replace("(", "").replace(")", "").replace(",", "").replace("/", ""))
    terca, quinta, setima, ext = 4, 7, None, []
    if s.startswith("dim"):
        terca, quinta, s = 3, 6, s[3:]
        if s.startswith("7"):
            setima, s = 9, s[1:]
    elif s.startswith("m"):
        terca, s = 3, s[1:]
    if s.startswith("aug"):
        quinta, s = 8, s[3:]
    elif s.startswith("+") and not s[1:2].isdigit():
        quinta, s = 8, s[1:]
    for tok in re.findall(r"7M|M7|M9|7\+|M|sus4|sus2|sus|add\d+|[#b+-]\d+|13|11|\d|.", s):
        if tok in ("7M", "M7", "7+", "M"):
            setima = 11
        elif tok == "M9":
            setima = 11
            ext.append(EXTENSOES["9"])
        elif tok in ("sus4", "sus"):
            terca = 5
        elif tok == "sus2":
            terca = 2
        elif tok.startswith("add") and tok[3:] in EXTENSOES:
            ext.append(EXTENSOES[tok[3:]])
        elif tok in ("b5", "-5"):
            quinta = 6
        elif tok in ("#5", "+5"):
            quinta = 8
        elif tok.replace("+", "#").replace("-", "b") in EXTENSOES:
            ext.append(EXTENSOES[tok.replace("+", "#").replace("-", "b")])
        elif tok == "7":
            setima = setima or 10
        elif tok == "5" and terca in (3, 4) and quinta == 7:
            terca = None                                   # power chord (C5)
        elif tok == "4" and not ext:
            terca = 5                                      # C4 = sus4
        elif tok in EXTENSOES:
            ext.append(EXTENSOES[tok])
        else:
            return None
    notas = [(0, 1)]
    if terca is not None:
        notas.append((terca, 4 if terca == 5 else 2 if terca == 2 else 3))
    notas.append((quinta, 5))
    if setima is not None:
        notas.append((setima, 7))
    for e in ext:
        if e not in notas:
            notas.append(e)
    return notas


def notas_do_acorde(cifra: str) -> tuple[list[str], str | None] | None:
    m = ACORDE.fullmatch(cifra.strip())
    if not m:
        return None
    letra, acc, q = m.group(1), m.group(2).replace("♯", "#").replace("♭", "b"), m.group(3)
    ints = intervalos(q)
    if ints is None:
        return None
    pc = (NAT[letra] + acidente(acc)) % 12
    nomes = [soletrar(letra, pc, s, g) for s, g in ints]
    baixo = (m.group(4) + m.group(5).replace("♯", "#").replace("♭", "b")) if m.group(4) else None
    return nomes, baixo


def transpor_nota(nome: str, n: int, bemois: bool) -> str:
    pc = (NAT[nome[0]] + acidente(nome[1:]) + n) % 12
    return (BEMOL if bemois else SUST)[pc]


def transpor_acorde(token: str, n: int, bemois: bool) -> str:
    m = ACORDE.fullmatch(token)
    raiz = transpor_nota(m.group(1) + m.group(2), n, bemois)
    saida = raiz + m.group(3)
    if m.group(4):
        saida += "/" + transpor_nota(m.group(4) + m.group(5), n, bemois)
    return saida


def _linha_de_acordes(linha: str) -> bool:
    toks = [t for t in re.split(r"\s+", linha.strip()) if t and t not in ("|", "||", "-", "%", "x2", "x3", "x4")]
    toks = [t.strip("()|") for t in toks]
    toks = [t for t in toks if t]
    return bool(toks) and all(eh_acorde(t) for t in toks)


def transpor_texto(texto: str, n: int, bemois: bool) -> tuple[str, list[str]]:
    """Troca os acordes das linhas só de acordes e os [acordes] entre colchetes."""
    achados: list[str] = []

    def troca(m):
        tok = m.group(0)
        if eh_acorde(tok):
            novo = transpor_acorde(tok, n, bemois)
            achados.append(novo)
            return novo
        return tok

    linhas = []
    for linha in texto.split("\n"):
        if _linha_de_acordes(linha):
            linhas.append(re.sub(r"[^\s|()]+", troca, linha))
        else:
            linhas.append(re.sub(r"\[([^\]\s]+)\]",
                                 lambda m: "[" + troca(re.match(r".+", m.group(1))) + "]", linha))
    return "\n".join(linhas), achados


def _usar_bemois(tom_nome: str, menor: bool) -> bool:
    return tom_nome in (TONS_BEMOL_MENOR if menor else TONS_BEMOL_MAIOR)


@plugin.ferramenta(
    descricao=("Transpõe uma cifra (ou uma lista de acordes) para outro tom, sem internet: por "
               "semitons (1 tom = 2 semitons) ou do tom de origem para o de destino. Entende "
               "sustenido e bemol, baixo invertido (G/B), m7, 7M, sus4, dim, 9 e acordes entre "
               "colchetes. Mantém a letra da música."),
    parametros={
        "cifra": {"type": "string", "description": "A cifra como veio (linhas de acordes e letra) ou 'G D Em C'."},
        "semitons": {"type": "integer", "minimum": -11, "maximum": 11, "description": "Positivo sobe, negativo desce."},
        "de_tom": {"type": "string", "description": "Tom atual: G, Em, sol menor."},
        "para_tom": {"type": "string", "description": "Tom desejado."},
        "bemois": {"type": "boolean", "description": "Forçar escrever com bemóis (true) ou sustenidos (false)."},
    },
    obrigatorios=["cifra"])
def musico_transpor(cifra: str, semitons: int | None = None, de_tom: str = "",
                    para_tom: str = "", bemois: bool | None = None) -> Resultado:
    if not cifra.strip():
        return Resultado(False, "Me passe a cifra ou os acordes.")
    destino = ler_tom(para_tom) if para_tom.strip() else None
    if para_tom.strip() and not destino:
        return Resultado(False, f"Não entendi o tom {para_tom}.")
    _, primeiros = transpor_texto(cifra, 0, False)
    if not primeiros:
        return Resultado(False, "Não achei acordes nessa cifra.")
    if semitons is None:
        if not destino:
            return Resultado(False, "Quantos semitons, ou para qual tom?")
        origem = ler_tom(de_tom) if de_tom.strip() else None
        if de_tom.strip() and not origem:
            return Resultado(False, f"Não entendi o tom {de_tom}.")
        if not origem:                                     # tom = o primeiro acorde
            m = ACORDE.fullmatch(primeiros[0])
            origem = ler_tom(m.group(1) + m.group(2) + ("m" if m.group(3).startswith("m")
                                                        and not m.group(3).startswith("maj") else ""))
        semitons = (destino[1] - origem[1]) % 12
        if semitons > 6:
            semitons -= 12
    n = int(semitons)
    if bemois is None:
        if destino:
            bemois = _usar_bemois(destino[0], destino[2])
        else:
            m = ACORDE.fullmatch(primeiros[0])
            novo = transpor_nota(m.group(1) + m.group(2), n, False)
            menor = m.group(3).startswith("m") and not m.group(3).startswith("maj")
            bemois = _usar_bemois(BEMOL[SUST.index(novo)], menor)
    texto, novos = transpor_texto(cifra, n, bool(bemois))
    sentido = "acima" if n > 0 else "abaixo"
    passo = f"{abs(n)} semiton{'s' if abs(n) != 1 else ''} {sentido}" if n else "no mesmo tom"
    plugin.mostrar("🎸 " + texto[:400])
    unicos = list(dict.fromkeys(novos))
    if len(novos) <= 16 and "\n" not in cifra.strip():
        msg = f"Transpondo {passo}: {' '.join(novos)}."
    else:
        destino_arq = b.salvar_texto(plugin.pasta / "cifras", f"cifra {passo}", texto, ".txt")
        msg = (f"Transpus {passo}. Os acordes ficam {' '.join(unicos[:10])}. "
               f"A cifra inteira está na ilha e na pasta de cifras.")
        return Resultado(True, msg, dados={"cifra": texto, "semitons": n, "arquivo": str(destino_arq)})
    return Resultado(True, msg, dados={"cifra": texto, "semitons": n})


# ------------------------------------------------------------------ harmonia

MAIOR = ([0, 2, 4, 5, 7, 9, 11], ["", "m", "m", "", "", "m", "dim"],
         ["7M", "m7", "m7", "7M", "7", "m7", "m7(b5)"], ["I", "ii", "iii", "IV", "V", "vi", "vii°"])
MENOR = ([0, 2, 3, 5, 7, 8, 10], ["m", "dim", "", "m", "m", "", ""],
         ["m7", "m7(b5)", "7M", "m7", "m7", "7M", "7"], ["i", "ii°", "III", "iv", "v", "VI", "VII"])


def campo_harmonico(tom: str, menor: bool) -> dict:
    letra, pc = tom[0], (NAT[tom[0]] + acidente(tom[1:])) % 12
    semis, triades, tetrades, graus = MENOR if menor else MAIOR
    notas = [soletrar(letra, pc, s, i + 1) for i, s in enumerate(semis)]
    return {"notas": notas, "triades": [n + q for n, q in zip(notas, triades)],
            "tetrades": [n + q for n, q in zip(notas, tetrades)], "graus": graus}


@plugin.ferramenta(
    descricao=("Teoria musical offline: o campo harmônico maior ou menor de um tom (tríades e "
               "tétrades com os graus) OU as notas de um acorde (Am7, G/B, F#m7(b5), Csus4, Bdim)."),
    parametros={"tom": {"type": "string", "description": "Para o campo harmônico: G, Em, mi menor, si bemol."},
                "modo": {"type": "string", "enum": ["maior", "menor"]},
                "acorde": {"type": "string", "description": "Para saber as notas de um acorde."}})
def musico_harmonia(tom: str = "", modo: str = "", acorde: str = "") -> Resultado:
    if acorde.strip():
        cifra = acorde.strip()
        r = notas_do_acorde(cifra)
        if not r:
            return Resultado(False, f"Não reconheci o acorde {cifra}. Escreva como Am7, G/B ou F#m7(b5).")
        notas, baixo = r
        msg = f"{cifra}: {b.lista_falada(notas)}."
        if baixo:
            msg += f" Com {baixo} no baixo."
        plugin.mostrar(f"🎵 {cifra} = {' '.join(notas)}")
        return Resultado(True, msg, dados={"notas": notas, "baixo": baixo})
    t = ler_tom(tom)
    if not t:
        return Resultado(False, "Diga o tom, por exemplo sol maior ou mi menor.")
    menor = t[2] if not modo else modo == "menor"
    c = campo_harmonico(t[0], menor)
    nome = f"{t[0]}{'m' if menor else ''}"
    msg = f"Campo harmônico de {nome}: {' '.join(c['triades'])}. Com sétimas: {' '.join(c['tetrades'])}."
    if menor:
        dom = soletrar(t[0][0], t[1], 7, 5)
        msg += f" Na menor harmônica, o quinto grau vira {dom}7."
    plugin.mostrar(f"🎼 {nome}: " + "  ".join(f"{g} {a}" for g, a in zip(c["graus"], c["triades"])))
    return Resultado(True, msg, dados=c)


# ------------------------------------------------------------------ som

def _volume() -> float:
    try:
        return max(0.05, min(1.0, float(plugin.configuracao("volume", 60)) / 100))
    except (TypeError, ValueError):
        return 0.6


def _abrir_saida(taxa: int):
    """Saída de som contínua (os testes trocam esta função)."""
    import sounddevice as sd
    s = sd.OutputStream(samplerate=taxa, channels=1, dtype="float32")
    s.start()
    return s


def _tocar(audio, taxa: int):
    """Toca sem esperar acabar (os testes trocam esta função)."""
    import sounddevice as sd
    sd.play(audio, taxa)


def _gravar(segundos: float, taxa: int):
    """Grava do microfone e devolve um vetor mono (os testes trocam esta função)."""
    import sounddevice as sd
    dados = sd.rec(int(segundos * taxa), samplerate=taxa, channels=1, dtype="float32")
    sd.wait()
    return dados[:, 0]


def clique(acento: bool, taxa: int = TAXA, volume: float = 0.6) -> np.ndarray:
    dur = 0.03
    t = np.arange(int(dur * taxa)) / taxa
    freq = 1600.0 if acento else 1000.0
    onda = np.sin(2 * np.pi * freq * t) * np.exp(-t * 120)
    return (onda * volume * (1.0 if acento else 0.6)).astype(np.float32)


def tempo_do_metronomo(bpm: int, compasso: int, taxa: int = TAXA, volume: float = 0.6) -> list:
    """Um buffer por tempo do compasso: clique + silêncio até o próximo tempo."""
    n = int(round(taxa * 60 / bpm))
    tempos = []
    for i in range(compasso):
        buf = np.zeros(n, dtype=np.float32)
        c = clique(i == 0, taxa, volume)
        buf[:min(len(c), n)] = c[:n]
        tempos.append(buf)
    return tempos


class Metronomo:
    def __init__(self):
        self.parar = threading.Event()
        self.thread: threading.Thread | None = None
        self.bpm = 0
        self.compasso = 4

    @property
    def tocando(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def ligar(self, bpm: int, compasso: int, minutos: float, volume: float):
        self.desligar()
        self.parar = threading.Event()
        self.bpm, self.compasso = bpm, compasso
        tempos = tempo_do_metronomo(bpm, compasso, TAXA, volume)
        saida = _abrir_saida(TAXA)
        limite = int(minutos * bpm)
        parar = self.parar

        def rodar():
            try:
                i = 0
                while not parar.is_set() and i < limite:
                    saida.write(tempos[i % compasso])
                    i += 1
            except Exception:
                pass
            finally:
                try:
                    saida.close()
                except Exception:
                    pass

        self.thread = threading.Thread(target=rodar, name="metronomo", daemon=True)
        self.thread.start()

    def desligar(self):
        self.parar.set()
        if self.thread:
            self.thread.join(timeout=3)
        self.thread = None


metronomo = Metronomo()


@plugin.ao_desligar
def _parar_tudo():
    metronomo.desligar()


@plugin.ferramenta(
    descricao=("Liga ou para o metrônomo, com acento no primeiro tempo. Recebe o andamento em "
               "bpm e o compasso (3 para 3/4, 4 para 4/4...). Se disser uma música do "
               "repertório, usa o bpm dela."),
    parametros={"bpm": {"type": "integer", "minimum": 30, "maximum": 300},
                "compasso": {"type": "integer", "minimum": 1, "maximum": 12, "description": "Tempos por compasso."},
                "musica": {"type": "string", "description": "Música do repertório, para usar o bpm dela."},
                "parar": {"type": "boolean"}})
def musico_metronomo(bpm: int = 0, compasso: int = 4, musica: str = "",
                     parar: bool = False) -> Resultado:
    if parar:
        if not metronomo.tocando:
            return Resultado(True, "O metrônomo já estava parado.")
        metronomo.desligar()
        return Resultado(True, "Metrônomo parado.")
    if not bpm and musica.strip():
        m = b.achar(banco.ler()["repertorio"], musica)
        if not m or not m.get("bpm"):
            return Resultado(False, f"Não tenho o bpm de {musica}. Diga o andamento.")
        bpm = m["bpm"]
    bpm = int(bpm or 0)
    if not 30 <= bpm <= 300:
        return Resultado(False, "Diga um andamento entre 30 e 300 bpm.")
    compasso = max(1, min(12, int(compasso or 4)))
    try:
        minutos = float(plugin.configuracao("metronomo_minutos", 30) or 30)
        metronomo.ligar(bpm, compasso, minutos, _volume())
    except Exception:
        return Resultado(False, "Não consegui abrir a saída de som.")
    plugin.mostrar(f"🥁 {bpm} bpm · {compasso}/4")
    return Resultado(True, f"Metrônomo a {bpm} bpm, em {compasso} tempos. É só pedir para parar.",
                     dados={"bpm": bpm, "compasso": compasso})


def _corda(numero: int) -> int | None:
    cordas = CORDAS.get(plugin.configuracao("instrumento", "violao"), CORDAS["violao"])
    if 1 <= numero <= len(cordas):
        return cordas[numero - 1]
    return None


@plugin.ferramenta(
    descricao=("Toca uma nota de referência para afinar ou cantar: o Lá 440 (padrão), qualquer "
               "nota (dó, fá sustenido, Bb3) ou a nota solta de uma corda do instrumento "
               "configurado (1 = a mais aguda)."),
    parametros={"nota": {"type": "string", "description": "Lá, dó, fá sustenido, E2... Vazio = Lá 4."},
                "corda": {"type": "integer", "minimum": 1, "maximum": 6},
                "segundos": {"type": "number", "minimum": 0.5, "maximum": 10}})
def musico_nota_referencia(nota: str = "", corda: int = 0, segundos: float = 2.5) -> Resultado:
    if corda:
        midi = _corda(int(corda))
        if midi is None:
            return Resultado(False, "Esse instrumento não tem essa corda.")
    elif nota.strip():
        n = ler_nota(nota)
        if not n:
            return Resultado(False, f"Não entendi a nota {nota}.")
        oit = n[2] if n[2] is not None else 4
        midi = (oit + 1) * 12 + n[1]
    else:
        midi = 69
    f = frequencia(midi)
    seg = max(0.5, min(10.0, float(segundos or 2.5)))
    t = np.arange(int(seg * TAXA)) / TAXA
    env = np.minimum(1, t / 0.02) * np.minimum(1, (seg - t) / 0.3)
    audio = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t)) * env * _volume() * 0.6
    try:
        _tocar(audio.astype(np.float32), TAXA)
    except Exception:
        return Resultado(False, "Não consegui tocar a nota: a saída de som não respondeu.")
    nome, oit = midi_nome(midi)
    falado = nome_pt(nome)
    plugin.mostrar(f"🎵 {nome}{oit} · {b.numero(f, 2)} Hz")
    pre = f"Corda {corda}: " if corda else ""
    return Resultado(True, f"{pre}{falado} {oit}, {b.numero(f, 2)} hertz.",
                     dados={"nota": f"{nome}{oit}", "frequencia": round(f, 2), "midi": midi})


# ------------------------------------------------------------------ afinador

def achar_frequencia(sinal, taxa: int = TAXA, fmin: float = 30.0, fmax: float = 1400.0) -> float | None:
    """Frequência fundamental por autocorrelação (via FFT), com interpolação parabólica."""
    x = np.asarray(sinal, dtype=np.float64)
    if x.size < taxa * 0.2:
        return None
    x = x - x.mean()
    if np.sqrt(np.mean(x ** 2)) < 0.005:
        return None
    meio = x[len(x) // 6: len(x) - len(x) // 6] if len(x) > taxa else x
    meio = meio * np.hanning(len(meio))
    n = len(meio)
    espectro = np.fft.rfft(meio, 2 * n)
    ac = np.fft.irfft(np.abs(espectro) ** 2)[:n]
    if ac[0] <= 0:
        return None
    ac = ac / ac[0]
    lo, hi = int(taxa / fmax), min(int(taxa / fmin), n - 2)
    if hi <= lo + 2:
        return None
    trecho = ac[lo:hi]
    pico = float(trecho.max())
    if pico < 0.3:
        return None
    # primeiro pico local que chega perto do maior: evita pular uma oitava abaixo
    lag = None
    for k in range(lo + 1, hi):
        if ac[k] >= 0.9 * pico and ac[k] >= ac[k - 1] and ac[k] >= ac[k + 1]:
            lag = k
            break
    if lag is None:
        lag = lo + int(trecho.argmax())
    a, b0, c = ac[lag - 1], ac[lag], ac[lag + 1]
    den = a - 2 * b0 + c
    ajuste = 0.5 * (a - c) / den if den else 0.0
    return taxa / (lag + ajuste)


def _cents(f: float, alvo: float) -> float:
    return 1200 * math.log2(f / alvo)


@plugin.ferramenta(
    descricao=("Afinador: ouve o microfone por uns segundos enquanto o músico toca UMA nota ou "
               "corda solta, e diz a nota, a frequência e quantos cents está acima ou abaixo. "
               "Se disser a corda, compara com a nota certa dela."),
    parametros={"corda": {"type": "integer", "minimum": 1, "maximum": 6,
                          "description": "Corda que vai tocar (1 = a mais aguda)."},
                "segundos": {"type": "number", "minimum": 1, "maximum": 5}},
    tempo_maximo=15)
def musico_afinador(corda: int = 0, segundos: float = 2.5) -> Resultado:
    alvo_midi = None
    if corda:
        alvo_midi = _corda(int(corda))
        if alvo_midi is None:
            return Resultado(False, "Esse instrumento não tem essa corda.")
    seg = max(1.0, min(5.0, float(segundos or 2.5)))
    try:
        sinal = _gravar(seg, TAXA)
    except Exception:
        return Resultado(False, "Não consegui ouvir o microfone.")
    f = achar_frequencia(sinal, TAXA)
    if not f:
        return Resultado(False, "Não ouvi uma nota clara. Toque uma corda solta, perto do microfone.")
    la = float(plugin.configuracao("la_referencia", 440) or 440)
    midi_real = 69 + 12 * math.log2(f / la)
    perto = int(round(midi_real))
    if alvo_midi is not None and abs(midi_real - alvo_midi) < 6:
        perto = alvo_midi
    cents = _cents(f, frequencia(perto))
    nome, oit = midi_nome(perto)
    dados = {"frequencia": round(f, 2), "nota": f"{nome}{oit}", "cents": round(cents, 1)}
    base = f"{nome_pt(nome)} {oit}, {b.numero(f, 1)} hertz"
    if alvo_midi is not None and perto != alvo_midi:
        an, ao = midi_nome(alvo_midi)
        dif = midi_real - alvo_midi
        dados["alvo"] = f"{an}{ao}"
        return Resultado(True, f"Ouvi {base}, longe do {nome_pt(an)} da corda {corda}: "
                               f"{'aperte' if dif < 0 else 'afrouxe'} bastante e toque de novo.", dados=dados)
    c = int(round(cents))
    if abs(c) <= 5:
        msg = f"{base}. Afinado!"
    elif c < 0:
        msg = f"{base}, {abs(c)} cents abaixo: aperte um pouco."
    else:
        msg = f"{base}, {c} cents acima: afrouxe um pouco."
    plugin.mostrar(f"🎚️ {nome}{oit} {'+' if c > 0 else ''}{c} cents")
    return Resultado(True, msg, dados=dados)


# ------------------------------------------------------------------ repertório e ensaios

@plugin.ferramenta(
    descricao=("Repertório do músico ou da banda: adiciona ou atualiza uma música com tom, bpm "
               "e artista, lista o repertório (ou só as de um tom) ou tira uma música da lista "
               "ativa (fica guardada)."),
    parametros={"acao": {"type": "string", "enum": ["adicionar", "listar", "tirar"]},
                "musica": {"type": "string"}, "artista": {"type": "string"},
                "tom": {"type": "string"}, "bpm": {"type": "integer", "minimum": 30, "maximum": 300},
                "observacao": {"type": "string", "description": "Capotraste, quem canta, afinação..."}},
    obrigatorios=["acao"], nivel="avisa")
def musico_repertorio(acao: str, musica: str = "", artista: str = "", tom: str = "",
                      bpm: int = 0, observacao: str = "") -> Resultado:
    if acao == "listar":
        musicas = [m for m in banco.ler()["repertorio"] if m.get("ativa", True)]
        if tom.strip():
            t = ler_tom(tom)
            musicas = [m for m in musicas if t and ler_tom(m.get("tom", "")) and
                       ler_tom(m["tom"])[1:] == t[1:]]
        if musica.strip():
            m = b.achar(musicas, musica)
            if not m:
                return Resultado(False, f"{musica} não está no repertório.")
            partes = [m["nome"]] + ([m["artista"]] if m.get("artista") else [])
            if m.get("tom"):
                partes.append(f"tom {m['tom']}")
            if m.get("bpm"):
                partes.append(f"{m['bpm']} bpm")
            if m.get("observacao"):
                partes.append(m["observacao"])
            return Resultado(True, ", ".join(partes) + ".", dados=m)
        if not musicas:
            return Resultado(True, "O repertório está vazio." if not tom else f"Nenhuma música em {tom}.", dados=[])
        musicas.sort(key=lambda m: b.normal(m["nome"]))
        falado = "; ".join(f"{m['nome']}" + (f" em {m['tom']}" if m.get("tom") else "")
                           + (f" a {m['bpm']}" if m.get("bpm") else "") for m in musicas[:8])
        extra = f" E mais {len(musicas) - 8}." if len(musicas) > 8 else ""
        return Resultado(True, f"{len(musicas)} música{'s' if len(musicas) > 1 else ''}: {falado}.{extra}",
                         dados=musicas)
    if not musica.strip():
        return Resultado(False, "Qual música?")
    if tom.strip() and not ler_tom(tom):
        return Resultado(False, f"Não entendi o tom {tom}.")
    with banco.mudar() as d:
        m = next((x for x in d["repertorio"] if b.normal(x["nome"]) == b.normal(musica)), None)
        if acao == "tirar":
            m = m or b.achar(d["repertorio"], musica)
            if not m or not m.get("ativa", True):
                return Resultado(False, f"{musica} não está no repertório.")
            m["ativa"] = False
            return Resultado(True, f"Tirei {m['nome']} do repertório ativo.")
        nova = m is None
        if nova:
            m = {"id": banco.novo_id(d), "nome": musica.strip(), "artista": "", "tom": "",
                 "bpm": 0, "observacao": "", "ativa": True}
            d["repertorio"].append(m)
        m["ativa"] = True
        if artista.strip():
            m["artista"] = artista.strip()
        if tom.strip():
            t = ler_tom(tom)
            m["tom"] = t[0] + ("m" if t[2] else "")
        if bpm:
            m["bpm"] = int(bpm)
        if observacao.strip():
            m["observacao"] = observacao.strip()
        salvo = dict(m)
    detalhes = ", ".join(x for x in (f"tom {salvo['tom']}" if salvo["tom"] else "",
                                     f"{salvo['bpm']} bpm" if salvo["bpm"] else "") if x)
    return Resultado(True, f"{'Coloquei' if nova else 'Atualizei'} {salvo['nome']} no repertório"
                           + (f", {detalhes}" if detalhes else "") + ".", dados=salvo)


@plugin.ferramenta(
    descricao=("Marca um ensaio (dia, hora, local, duração e músicas a passar) avisando se bate "
               "com outro, ou, sem dia, lista os próximos ensaios."),
    parametros={"data": {"type": "string", "description": "'sábado', '20/12'. Vazio = listar."},
                "hora": {"type": "string"}, "local": {"type": "string"},
                "duracao": {"type": "integer", "minimum": 15, "maximum": 600, "description": "Minutos (padrão 120)."},
                "musicas": {"type": "string", "description": "Músicas para passar, separadas por vírgula."}},
    nivel="avisa")
def musico_ensaio(data: str = "", hora: str = "", local: str = "", duracao: int = 120,
                  musicas: str = "") -> Resultado:
    hj = b.hoje()
    if not data.strip():
        ens = sorted((e for e in banco.ler()["ensaios"] if e["data"] >= hj.isoformat()),
                     key=lambda e: (e["data"], e["hora"]))
        if not ens:
            return Resultado(True, "Nenhum ensaio marcado.", dados=[])
        partes = []
        for e in ens[:5]:
            t = f"{b.data_falada(date.fromisoformat(e['data']))} às {b.hora_falada(e['hora'])}"
            if e.get("local"):
                t += f" no {e['local']}"
            if e.get("musicas"):
                t += f", passar {b.lista_falada(e['musicas'])}"
            partes.append(t)
        return Resultado(True, "Ensaios: " + "; ".join(partes) + ".", dados=ens)
    dia, h = b.ler_data(data), b.ler_hora(hora)
    if not dia or not h:
        return Resultado(False, "Preciso do dia e da hora do ensaio.")
    if dia < hj:
        return Resultado(False, "Esse dia já passou.")
    lista = [x.strip() for x in re.split(r",|;", musicas) if x.strip()]
    with banco.mudar() as d:
        batida = b.conflito(d["ensaios"], dia.isoformat(), h, int(duracao or 120))
        d["ensaios"].append({"id": banco.novo_id(d), "data": dia.isoformat(), "hora": h,
                             "duracao": int(duracao or 120), "local": local.strip(),
                             "musicas": lista})
    msg = f"Ensaio marcado para {b.data_falada(dia)} às {b.hora_falada(h)}"
    if local.strip():
        msg += f" no {local.strip()}"
    msg += "."
    if batida:
        msg += f" Atenção: bate com o ensaio das {b.hora_falada(batida['hora'])}."
    plugin.mostrar(f"🎤 Ensaio {b.data_curta(dia)} {h}")
    return Resultado(True, msg)
