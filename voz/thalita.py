"""Voz do Atlas em streaming, frase por frase, sem pausas (a Thalita do Edge é o padrão;
de onde vem a voz e a reserva na Piper ficam em voz/provedores.py).

Para onde ia o tempo (medido em dez/2026, logs "primeiro som 4–6 s" e "pausas de 1,4–10 s"):
  * cada frase abria uma conexão nova com a Microsoft: ~0,8 s até o 1º byte, às vezes 3–14 s
    (a nuvem engasga e o tempo limite era 8 s);
  * o "resto" da resposta só era sintetizado depois de TODAS as frases chegarem (inclusive
    depois da ferramenta rodar e o Haiku voltar): daí as pausas no meio;
  * o "hmm" tocava quase sempre (bastava 0,2 s sem resposta) e atrasava o começo.

Agora:
  * conexão aberta e reaproveitada (voz/nuvem_edge.py), aquecida quando ele começa a ouvir,
    com uma 2ª conexão de reforço se a 1ª não responder em 1,2 s;
  * pipeline: a frase N+1 é sintetizada enquanto a N toca; cada frase começa a tocar assim
    que o ffmpeg devolve os primeiros pedaços (o MP3 vai entrando nele enquanto chega);
  * frases curtas repetidas ("Pronto.", "Feito.", "Posso?") ficam guardadas em disco;
  * o "hmm" só toca se nada estiver pronto ESPERA_ENCHIMENTO s depois do fim da fala do usuário;
  * a frase N+1 é pedida assim que o texto dela chega (até EM_PARALELO pedidos ao mesmo tempo),
    sem esperar a N terminar de chegar;
  * (desligado: ALVO_PRIMEIRO = 0) a 1ª frase pode ser SEGURADA um pouco: se a próxima não vai ficar pronta antes da 1ª acabar
    de tocar (pela demora medida da nuvem), começar mais tarde troca a pausa no meio da
    resposta por um "pensando" no começo, que soa natural. Nunca passa de ALVO_PRIMEIRO s
    depois do fim da fala do usuário.
"""
import hashlib
import logging
import os
import queue
import random
import subprocess
import threading
import time

import numpy as np
import sounddevice as sd

from config import ajustes

log = logging.getLogger("atlas.voz")
TAXA_SAIDA = 24000

# Falas de pensar: curtas, geradas UMA vez pela nuvem e guardadas no PC. Só tocam quando a
# resposta está demorando de verdade.
ENCHIMENTOS = ["Hmm...", "Hum...", "Deixa eu ver...", "Só um instante...", "Um segundo..."]
ESPERA_ENCHIMENTO = 2.5      # s depois do fim da fala do usuário sem som nenhum: fala um "hmm"
PAUSA_DEPOIS = 0.12          # respiro entre o "hmm" e a resposta
PASTA_ENCHIMENTOS = ajustes.DADOS / "sons" / "enchimentos"

# Frases curtas guardadas em disco (a mesma confirmação não vai de novo para a nuvem)
PASTA_CACHE = ajustes.DADOS / "sons" / "voz_cache"
CACHE_MAX_LETRAS = 60
CACHE_MAX_ARQUIVOS = 400
FRASES_COMUNS = ["Pronto.", "Feito.", "Tá na TV.", "Posso?", "Tá bom, não fiz.", "Tá bom.",
                 "Beleza.", "Opa.", "Certo."]

LIMIAR = 200                 # amostra acima disso já é voz (abaixo é o silêncio da nuvem)
FOLGA_INICIO = 0.04          # s de silêncio deixados antes da voz
FOLGA_FIM = 0.14             # s deixados depois (vira o respiro entre as frases)
SEGURA_FIM = 0.35            # s guardados no fim de cada pedaço até saber se é silêncio final

EM_PARALELO = 5              # frases sendo pedidas à nuvem ao mesmo tempo. Medido em 06/12/2026
                             # (5 frases, Edge demorando 1–4 s por frase): de 2 em 2 ficava tudo
                             # pronto em 7–10 s; 5 juntas, em 4–7 s. Tudo num pedido só é pior
                             # (a Edge manda o som mais devagar do que ele toca).
ALVO_PRIMEIRO = 0.0          # s: segurar a 1ª frase só até aqui (0 = desligado). Medido em
                             # 06/12/2026 com a Edge: a demora varia demais (0,2 a 6 s) para prever,
                             # e segurar piorou (1º som 1,1 → 2,4 s, pausas iguais). Ligar com
                             # uma voz de demora estável (ex.: Piper local), uns 2,4 s.
LETRAS_POR_S = 15.0          # a Thalita fala ~15 letras por segundo (estimar a duração)
FOLGA_SEGURAR = 0.2          # s: atraso previsto menor que isso não vale segurar
ESPERA_TEXTO = 0.35          # s: 1ª frase curta e o Haiku ainda escrevendo: espera a 2ª chegar


class Thalita:
    def __init__(self, ao_volume=lambda v: None, ao_comecar=lambda frase: None, nuvem=None):
        self.ao_volume = ao_volume
        self.ao_comecar = ao_comecar          # chamada quando o som de cada frase começa a sair
        self._parar = threading.Event()       # a fala que está saindo agora (cada fala tem a sua)
        self.latencia = 1.0                   # s até o 1º som de um pedido (média que se ajusta)
        self._boca = threading.Lock()         # um alto-falante: só uma fala toca por vez
        self._trava_vez = threading.Lock()
        self.enchimentos = {}                 # texto -> áudio pronto
        self._ultimos = []                    # para não repetir o mesmo "hmm" seguido
        self._nuvem = nuvem
        self._prontas = {}                    # frase -> áudio já na memória (sem internet etc.)
        self._trava_prontas = threading.Lock()
        self.ultima_medida = {}               # números da última fala (para testes e logs)
        threading.Thread(target=self._preparar, daemon=True, name="hmm").start()

    # ---------- nuvem ----------
    @property
    def nuvem(self):
        if self._nuvem is None:
            # a voz escolhida (Edge, Piper ou OpenAI), com a Piper de reserva: voz/provedores.py
            from voz import provedores
            self._nuvem = provedores.criar()
            global _ID_VOZ
            _ID_VOZ = getattr(self._nuvem, "id_cache", None) or ajustes.VOZ
        return self._nuvem

    def _pode_guardar(self, texto) -> bool:
        """Frase dita pela reserva (Piper) não vai para o cache da voz principal."""
        return texto not in getattr(getattr(self, "_nuvem", None), "pela_reserva", ())

    def aquecer(self):
        """Abre a conexão com a voz antes de precisar (chamado quando ele começa a ouvir)."""
        try:
            self.nuvem.aquecer()
        except Exception:
            log.exception("aquecer a voz")

    def _preparar(self):
        """Carrega os "hmm" do disco; o que faltar é gerado uma vez e guardado. Depois
        deixa as confirmações curtas mais comuns prontas no cache."""
        PASTA_ENCHIMENTOS.mkdir(parents=True, exist_ok=True)
        for texto in ENCHIMENTOS:
            arq = PASTA_ENCHIMENTOS / (texto.strip(". ").replace(",", "").replace(" ", "_").lower() + ".npy")
            try:
                if arq.exists():
                    self.enchimentos[texto] = _aparar_silencio(np.load(arq))
                    continue
                audio = self._sintetizar(texto)
                if self._pode_guardar(texto):
                    np.save(arq, audio)
                self.enchimentos[texto] = _aparar_silencio(audio)
            except Exception as e:
                log.warning("Não preparei o enchimento %r: %s", texto, e)
        for texto in FRASES_COMUNS:
            try:
                if _ler_cache(texto) is None:
                    audio = self._sintetizar(texto)
                    if self._pode_guardar(texto):
                        _guardar_cache(texto, audio)
            except Exception as e:
                log.info("Não guardei %r no cache: %s", texto, e)

    def _escolher_enchimento(self):
        opcoes = [t for t in self.enchimentos if t not in self._ultimos] or list(self.enchimentos)
        if not opcoes:
            return None
        texto = random.choice(opcoes)
        self._ultimos = (self._ultimos + [texto])[-3:]
        return texto, self.enchimentos[texto]

    def interromper(self):
        with self._trava_vez:
            self._parar.set()

    # ---------- falar ----------
    def falar(self, frases, enchimento=False, desde=None):
        """Fala as frases (um iterável que pode ir chegando aos poucos), sem pausas.

        Uma thread sintetiza as frases em ordem (a próxima enquanto a anterior toca) e esta
        toca cada uma assim que os primeiros pedaços de som chegam. Com enchimento=True, se
        nada estiver pronto ESPERA_ENCHIMENTO s depois de `desde` (o fim da fala do usuário;
        sem ele, agora), fala um "hmm" curto enquanto espera.
        Devolve quando terminar de falar ou quando for interrompida.

        Uma voz só: se outra fala ainda está saindo (um aviso do jogo, um lembrete), ela é
        calada e esta espera o alto-falante ficar livre. A fala mais nova sempre ganha, porque
        é a que responde ao que acabou de acontecer. Antes, as duas tocavam juntas.

        Devolve False se foi calada por uma fala mais nova (quem chamou não deve mexer no
        estado nem voltar a ouvir: a outra fala é que manda agora); True nos outros casos.
        """
        parar = threading.Event()
        parar.substituida = False
        with self._trava_vez:
            self._parar.substituida = True    # cala a fala anterior, se ainda estiver saindo
            self._parar.set()
            self._parar = parar
        with self._boca:
            if not parar.is_set():            # uma fala mais nova pode ter chegado enquanto eu esperava
                self._falar(frases, enchimento, desde, parar)
        return not parar.substituida

    def _falar(self, frases, enchimento, desde, parar):
        t0 = time.time()
        desde = desde or t0
        prontas = queue.Queue(maxsize=12)     # _Frase na ordem de falar
        primeiro_audio = threading.Event()
        medida = {"pausas": [], "primeiro_som": None, "hmm": False, "segurou": 0.0}
        self.ultima_medida = medida

        def por(item):                        # não fica preso se ninguém mais vai tirar
            while True:
                try:
                    prontas.put(item, timeout=0.2)
                    return
                except queue.Full:
                    if parar.is_set():
                        return

        todas = []                            # as _Frase na ordem (para prever a próxima)
        fim_texto = threading.Event()         # o Haiku terminou de escrever
        vagas = threading.Semaphore(EM_PARALELO)

        def produzir(fr):
            try:
                self._produzir(fr, primeiro_audio, parar)
            finally:
                vagas.release()

        def sintetizar():
            try:
                for frase in frases:
                    if parar.is_set():
                        break
                    if not frase:
                        continue
                    fr = _Frase(frase)
                    todas.append(fr)
                    por(fr)
                    while not vagas.acquire(timeout=0.2):
                        if parar.is_set():
                            break
                    if parar.is_set():
                        break
                    threading.Thread(target=produzir, args=(fr,), daemon=True,
                                     name="tts-frase").start()
            except Exception as e:            # erro no Haiku: avisa quem chamou
                por(e)
            fim_texto.set()
            por(None)

        threading.Thread(target=sintetizar, daemon=True, name="tts").start()
        erro = None
        with sd.OutputStream(samplerate=TAXA_SAIDA, channels=1, dtype="int16") as saida:
            if enchimento:
                espera = max(0.0, desde + ESPERA_ENCHIMENTO - time.time())
                if not primeiro_audio.wait(espera) and not parar.is_set():
                    hmm = self._escolher_enchimento()
                    if hmm:
                        medida["hmm"] = True
                        log.info("Voz: nada pronto em %.1f s; \"%s\"", time.time() - desde, hmm[0])
                        self._avisar_comeco(hmm[0])
                        self._tocar(saida, hmm[1], parar)
                        saida.write(np.zeros((int(TAXA_SAIDA * PAUSA_DEPOIS), 1), dtype=np.int16))
            fim_anterior = [None]

            def comecou(frase):
                agora = time.time()
                if fim_anterior[0] is None:
                    medida["primeiro_som"] = agora - desde
                    log.info("Voz: primeiro som da resposta %.2f s depois do fim da fala "
                             "(%.2f s depois de começar)", agora - desde, agora - t0)
                elif agora - fim_anterior[0] > 0.3:
                    medida["pausas"].append(agora - fim_anterior[0])
                    log.info("Voz: pausa de %.2f s no meio da resposta", agora - fim_anterior[0])
                self._avisar_comeco(frase)

            while True:
                try:
                    item = prontas.get(timeout=0.1)
                except queue.Empty:
                    if parar.is_set():        # calada: solta o alto-falante já, sem esperar
                        break                 # o resto da resposta chegar
                    continue
                if item is None:
                    break
                if isinstance(item, Exception):
                    erro = item
                    continue
                if parar.is_set():
                    continue                  # esvazia a fila sem tocar
                if fim_anterior[0] is None:
                    medida["segurou"] = self._segurar_comeco(item, todas, fim_texto, desde, parar)
                falha = self._tocar_frase(saida, item, comecou, parar)
                if falha is not None:
                    erro = erro or falha
                else:
                    fim_anterior[0] = time.time()
        self.ao_volume(0.0)
        if erro and medida["primeiro_som"] is None and not parar.is_set():
            raise erro                        # não saiu som nenhum: o núcleo avisa do problema
        if erro:
            log.warning("Voz: parte da resposta não saiu (%s)", erro)

    def _segurar_comeco(self, fr, todas, fim_texto, desde, parar) -> float:
        """Espera o 1º som da 1ª frase e decide quando começar: se alguma frase seguinte vai
        ficar pronta depois da hora de tocar, começa mais tarde (até ALVO_PRIMEIRO). Devolve
        quanto segurou além do som já estar pronto."""
        while not fr.pronta.wait(0.05):
            if parar.is_set() or fr.erro or fr.completa:
                return 0.0
        pronto_em = time.time()
        limite = desde + ALVO_PRIMEIRO
        while not parar.is_set():
            agora = time.time()
            if agora >= limite:
                break
            # 1ª frase curta e o Haiku ainda escrevendo: dá um tempinho para a 2ª aparecer
            if (len(todas) < 2 and not fim_texto.is_set() and fr.duracao() < 1.2
                    and agora - pronto_em < ESPERA_TEXTO):
                time.sleep(0.03)
                continue
            if agora >= self._comeco_ideal(todas, agora) - FOLGA_SEGURAR:
                break
            time.sleep(0.03)
        segurou = time.time() - pronto_em
        if segurou > 0.1:
            log.info("Voz: segurei a 1ª frase %.2f s (a próxima ia atrasar)", segurou)
        return segurou

    def _comeco_ideal(self, todas, agora) -> float:
        """A hora de começar a 1ª para nenhuma das seguintes (já escritas) chegar atrasada:
        cada frase j precisa estar pronta quando as anteriores acabarem de tocar."""
        ideal, tocado = agora, 0.0
        for j, fr in enumerate(list(todas)):
            if j > 0:
                ideal = max(ideal, fr.previsao(agora, self.latencia) - tocado)
            tocado += fr.duracao()
        return ideal

    def _produzir(self, fr, primeiro_audio, parar):
        """Sintetiza uma frase, colocando o som (PCM) na fila dela conforme chega."""
        fr.t_pedido = time.time()
        try:
            pronto = getattr(self, "_prontas", {}).get(fr.texto)
            if pronto is None:
                pronto = _ler_cache(fr.texto)
            if pronto is not None:
                fr.chegou(pronto)
                fr.fila.put(pronto)
                primeiro_audio.set()
                fr.completa = True
                fr.fila.put(None)
                return
            guardar = len(fr.texto) <= CACHE_MAX_LETRAS
            pedacos = [] if guardar else None
            dec = _Decodificador(fr.fila, pedacos, primeiro_audio, fr)
            _contar_tts(fr.texto)
            try:
                for mp3 in self.nuvem.pedir(fr.texto):
                    if parar.is_set():
                        break
                    dec.colocar(mp3)
            finally:
                dec.fechar()
            if fr.t_primeiro is not None:      # aprende a demora da nuvem (média móvel)
                self.latencia = 0.7 * self.latencia + 0.3 * (fr.t_primeiro - fr.t_pedido)
            if guardar and pedacos and not parar.is_set() and self._pode_guardar(fr.texto):
                _guardar_cache(fr.texto, np.concatenate(pedacos))
            fr.completa = True
            fr.fila.put(None)
        except Exception as e:
            fr.erro = True
            fr.fila.put(e)

    def _tocar_frase(self, saida, fr, comecou, parar):
        """Toca uma frase conforme o som chega, sem o silêncio do começo e do fim."""
        folga_ini = int(TAXA_SAIDA * FOLGA_INICIO)
        segura = int(TAXA_SAIDA * SEGURA_FIM)
        pend = np.zeros(0, dtype=np.int16)
        comecou_frase = False
        while True:
            try:
                bloco = _pegar(fr.fila, parar, 20)
            except queue.Empty:
                if parar.is_set():
                    return None
                return RuntimeError("a voz parou no meio")
            if isinstance(bloco, Exception):
                if comecou_frase:
                    self._tocar(saida, _aparar_fim(pend), parar)
                return bloco
            if bloco is None:
                break
            if parar.is_set():
                continue
            pend = np.concatenate([pend, bloco])
            if not comecou_frase:
                alto = np.flatnonzero(np.abs(pend) > LIMIAR)
                if not len(alto):
                    pend = pend[-folga_ini:]
                    continue
                pend = pend[max(0, alto[0] - folga_ini):]
                comecou_frase = True
                comecou(fr.texto)
            if len(pend) > segura:
                self._tocar(saida, pend[:-segura], parar)
                pend = pend[-segura:]
        if comecou_frase and not parar.is_set():
            self._tocar(saida, _aparar_fim(pend), parar)
        return None

    def _avisar_comeco(self, frase):
        try:
            self.ao_comecar(frase)
        except Exception:
            log.exception("ao_comecar")

    def preaquecer(self, frases):
        """Deixa frases curtas prontas no cache (xadrez: "Boa.", "Xeque!"), sem tocar."""
        def fazer():
            for frase in frases:
                try:
                    if _ler_cache(frase) is None:
                        audio = _aparar_fim(self._sintetizar(frase))
                        if self._pode_guardar(frase):
                            _guardar_cache(frase, audio)
                except Exception:
                    log.warning("preaquecer falhou em %r", frase)
        threading.Thread(target=fazer, daemon=True, name="voz-preaquecer").start()

    def _sintetizar(self, frase: str) -> np.ndarray:
        """Frase inteira de uma vez (para os "hmm" e o cache)."""
        pronta = getattr(self, "_prontas", {}).get(frase)
        if pronta is not None:
            return pronta
        _contar_tts(frase)
        fila = queue.Queue()
        pedacos = []
        dec = _Decodificador(fila, pedacos, threading.Event())
        try:
            for mp3 in self.nuvem.pedir(frase):
                dec.colocar(mp3)
        finally:
            dec.fechar()
        if not pedacos:
            raise RuntimeError("a voz voltou vazia")
        return np.concatenate(pedacos)

    def _tocar(self, saida, audio: np.ndarray, parar: threading.Event):
        pedaco = TAXA_SAIDA // 25              # 40 ms
        for i in range(0, len(audio), pedaco):
            if parar.is_set():
                break
            bloco = audio[i:i + pedaco]
            self.ao_volume(min(1.0, float(np.sqrt(np.mean((bloco / 32768.0) ** 2))) * 6))
            saida.write(bloco.reshape(-1, 1))


def _pegar(fila: queue.Queue, parar: threading.Event, limite: float):
    """fila.get com limite, mas desiste logo se a fala for calada."""
    fim = time.time() + limite
    while True:
        try:
            return fila.get(timeout=0.1)
        except queue.Empty:
            if parar.is_set() or time.time() > fim:
                raise


class _Frase:
    def __init__(self, texto):
        self.texto = texto
        self.fila = queue.Queue()             # np.int16 | None (fim) | Exception
        self.pronta = threading.Event()       # já chegou som de voz
        self.t_pedido = None                  # quando foi pedida à nuvem
        self.t_primeiro = None                # quando chegou o 1º som de voz
        self.amostras = 0
        self.completa = False
        self.erro = False

    def chegou(self, pcm):
        self.amostras += len(pcm)
        if self.t_primeiro is None and np.abs(pcm).max(initial=0) > LIMIAR:
            self.t_primeiro = time.time()
            self.pronta.set()

    def duracao(self) -> float:
        """Quanto tempo ela vai tocar (a real se já chegou toda; senão pelo tamanho do texto)."""
        estimada = len(self.texto) / LETRAS_POR_S
        if self.completa:
            return max(0.2, self.amostras / TAXA_SAIDA - 0.25)    # sem o silêncio aparado
        return max(estimada, self.amostras / TAXA_SAIDA - 0.25)

    def previsao(self, agora, latencia) -> float:
        """Quando o 1º som dela deve chegar."""
        if self.t_primeiro is not None or self.erro:
            return self.t_primeiro or agora
        if self.t_pedido is None:             # ainda esperando vaga: chega depois das outras
            return agora + latencia + 0.3
        # já esperando há um tempo sem resposta: no mínimo mais um pouco
        return max(agora + 0.15, self.t_pedido + latencia)


class _Decodificador:
    """ffmpeg que recebe o áudio aos pedaços e devolve PCM aos pedaços (sem esperar o fim).

    O ffmpeg só abre no 1º pedaço: começando com "RIFF" é WAV (Piper), senão MP3 (Edge, OpenAI).
    """

    def __init__(self, fila, pedacos, primeiro_audio, frase=None):
        self.fila, self.pedacos, self.primeiro_audio = fila, pedacos, primeiro_audio
        self.frase = frase
        self.proc = None
        self.leitor = None

    def _abrir(self, formato: str):
        # o "probesize 32" faz o MP3 começar logo, mas corta o WAV pela metade: só no MP3
        rapido = (["-probesize", "32", "-analyzeduration", "0", "-fflags", "nobuffer"]
                  if formato == "mp3" else [])
        self.proc = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", *rapido, "-f", formato, "-i", "pipe:0",
             "-f", "s16le", "-ac", "1", "-ar", str(TAXA_SAIDA), "pipe:1"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.leitor = threading.Thread(target=self._ler, daemon=True, name="ffmpeg-voz")
        self.leitor.start()

    def colocar(self, mp3: bytes):
        if self.proc is None:
            self._abrir("wav" if mp3[:4] == b"RIFF" else "mp3")
        try:
            self.proc.stdin.write(mp3)
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            pass

    def fechar(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        self.leitor.join(timeout=5)
        if self.proc.poll() is None:
            self.proc.kill()

    def _ler(self):
        sobra = b""
        fd = self.proc.stdout.fileno()
        while True:
            dados = os.read(fd, 9600)
            if not dados:
                break
            dados = sobra + dados
            corte = len(dados) - len(dados) % 2
            sobra = dados[corte:]
            pcm = np.frombuffer(dados[:corte], dtype=np.int16).copy()
            if not len(pcm):
                continue
            if self.pedacos is not None:
                self.pedacos.append(pcm)
            if self.frase is not None:
                self.frase.chegou(pcm)
            self.fila.put(pcm)
            if np.abs(pcm).max(initial=0) > LIMIAR:
                self.primeiro_audio.set()
        self.proc.wait()


def _contar_tts(frase: str):
    try:                                   # Edge é grátis: só conta os caracteres
        from gastos import contador
        contador.registrar_tts(len(frase))
    except Exception:
        pass


# ---------- cache em disco ----------
_ID_VOZ = None          # id_cache da voz em uso (None = a voz do Edge de ajustes.VOZ)


def _arquivo_cache(texto: str):
    chave = hashlib.sha1(f"{_ID_VOZ or ajustes.VOZ}|{texto.strip()}".encode()).hexdigest()[:20]
    return PASTA_CACHE / f"{chave}.npy"


def _ler_cache(texto: str):
    if len(texto) > CACHE_MAX_LETRAS:
        return None
    arq = _arquivo_cache(texto)
    try:
        if arq.exists():
            audio = np.load(arq)
            os.utime(arq)                     # usado agora: fica por último na faxina
            return audio
    except Exception:
        log.warning("cache da voz estragado: %s", arq.name)
    return None


def _guardar_cache(texto: str, audio: np.ndarray):
    if len(texto) > CACHE_MAX_LETRAS or not len(audio):
        return
    try:
        PASTA_CACHE.mkdir(parents=True, exist_ok=True)
        arq = _arquivo_cache(texto)
        tmp = arq.with_suffix(".tmp.npy")
        np.save(tmp, _aparar_silencio(audio))
        os.replace(tmp, arq)
        arquivos = sorted(PASTA_CACHE.glob("*.npy"), key=lambda a: a.stat().st_mtime)
        for velho in arquivos[:-CACHE_MAX_ARQUIVOS]:
            velho.unlink(missing_ok=True)
    except Exception:
        log.exception("guardar no cache da voz")


def _aparar_fim(audio: np.ndarray) -> np.ndarray:
    alto = np.flatnonzero(np.abs(audio) > LIMIAR)
    if not len(alto):
        return audio[:int(TAXA_SAIDA * FOLGA_FIM)]
    return audio[:alto[-1] + int(TAXA_SAIDA * FOLGA_FIM)]


def _aparar_silencio(audio: np.ndarray, limiar: int = LIMIAR, folga: float = 0.06) -> np.ndarray:
    """Tira o silêncio do começo e do fim (a nuvem põe uns 0,5 s de sobra)."""
    alto = np.flatnonzero(np.abs(audio) > limiar)
    if not len(alto):
        return audio
    f = int(TAXA_SAIDA * folga)
    return audio[max(0, alto[0] - f): alto[-1] + f]
