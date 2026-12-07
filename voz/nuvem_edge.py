"""Conexão com a voz da Microsoft (Edge TTS) que fica ABERTA entre uma frase e outra.

Medido num PC de teste (dez/2026):
  conexão nova por frase (o edge_tts.Communicate faz isso)  1º byte ~0,8 s, às vezes 3–14 s
  mesma conexão já aberta                                   1º byte ~0,18 s

Então:
  * guardamos um websocket "quente" (já com o speech.config mandado) e reaproveitamos;
  * aquecer() abre um enquanto o usuário ainda está falando;
  * se o 1º byte não vier em ESPERA_REFORCO s (a nuvem às vezes engasga), pedimos a mesma
    frase numa segunda conexão e fica valendo a que responder primeiro.

Tudo roda num laço asyncio próprio, numa thread; quem chama usa pedir(), que devolve um
iterador (síncrono) de pedaços de MP3 conforme chegam.
"""
import asyncio
import logging
import queue
import threading
import time
from xml.sax.saxutils import escape

log = logging.getLogger("atlas.voz.nuvem")

ESPERA_REFORCO = 1.2      # s sem o 1º byte: pede de novo numa 2ª conexão (e numa 3ª em 3,5 s)
ESPERA_TERCEIRA = 3.5
PRAZO_TOTAL = 12.0        # s: desiste da frase
IDADE_MAXIMA = 45.0       # s: parada há mais tempo, a Microsoft já pode ter fechado: abre outra
FORMATO = "audio-24khz-48kbitrate-mono-mp3"


class ErroVoz(RuntimeError):
    pass


class _Ws:
    """Um websocket aberto com a Microsoft, pronto para receber SSML."""

    def __init__(self, ws):
        self.ws = ws
        self.usado = time.time()

    @property
    def velho(self):
        return self.ws.closed or time.time() - self.usado > IDADE_MAXIMA


class NuvemEdge:
    def __init__(self, voz: str):
        self.voz = voz
        self._laco = asyncio.new_event_loop()
        self._sessao = None
        self._livres: list = []           # websockets quentes, prontos para a próxima frase
        self._abrindo = None              # tarefa que está abrindo um websocket
        threading.Thread(target=self._rodar, daemon=True, name="voz-nuvem").start()

    def _rodar(self):
        asyncio.set_event_loop(self._laco)
        self._laco.run_forever()

    # ---------- API síncrona ----------
    def aquecer(self):
        """Abre (sem esperar) uma conexão, se não houver uma boa guardada."""
        asyncio.run_coroutine_threadsafe(self._garantir_quente(), self._laco)

    def pedir(self, texto: str):
        """Gera os pedaços de MP3 da frase conforme chegam. Levanta ErroVoz se falhar."""
        fila = queue.Queue()
        futuro = asyncio.run_coroutine_threadsafe(self._sintetizar(texto, fila), self._laco)
        try:
            while True:
                item = fila.get(timeout=PRAZO_TOTAL + 2)
                if item is None:
                    break
                if isinstance(item, BaseException):
                    raise item
                yield item
        except queue.Empty:
            raise ErroVoz("a voz não respondeu") from None
        finally:
            if not futuro.done():
                futuro.cancel()

    # ---------- conexões ----------
    async def _abrir(self) -> _Ws:
        import aiohttp
        from edge_tts.constants import SEC_MS_GEC_VERSION, WSS_HEADERS, WSS_URL
        from edge_tts.drm import DRM
        from edge_tts.network import SSL_CTX
        from edge_tts.protocol import connect_id, date_to_string
        if self._sessao is None or self._sessao.closed:
            self._sessao = aiohttp.ClientSession(trust_env=True)
        url = (f"{WSS_URL}&ConnectionId={connect_id()}&Sec-MS-GEC={DRM.generate_sec_ms_gec()}"
               f"&Sec-MS-GEC-Version={SEC_MS_GEC_VERSION}")
        try:
            ws = await asyncio.wait_for(self._sessao.ws_connect(
                url, compress=15, headers=DRM.headers_with_muid(WSS_HEADERS), ssl=SSL_CTX,
                heartbeat=None), timeout=6)
        except aiohttp.WSServerHandshakeError as e:
            if e.status == 403:                     # relógio adiantado/atrasado: a lib acerta
                DRM.handle_client_response_error(e)
            raise
        await ws.send_str(
            f"X-Timestamp:{date_to_string()}\r\n"
            "Content-Type:application/json; charset=utf-8\r\n"
            "Path:speech.config\r\n\r\n"
            '{"context":{"synthesis":{"audio":{"metadataoptions":{'
            '"sentenceBoundaryEnabled":"false","wordBoundaryEnabled":"false"},'
            f'"outputFormat":"{FORMATO}"' "}}}}\r\n")
        return _Ws(ws)

    async def _garantir_quente(self):
        for w in list(self._livres):
            if w.velho:
                self._livres.remove(w)
                await _fechar(w)
        if self._livres or (self._abrindo and not self._abrindo.done()):
            return
        self._abrindo = asyncio.ensure_future(self._abrir())
        try:
            self._livres.append(await self._abrindo)
        except Exception as e:
            log.info("Não abri a conexão da voz agora (%s).", type(e).__name__)

    async def _pegar(self) -> _Ws:
        while self._livres:
            w = self._livres.pop()
            if not w.velho:
                return w
            await _fechar(w)
        if self._abrindo and not self._abrindo.done():   # já estava abrindo: aproveita
            try:
                w = await asyncio.shield(self._abrindo)
                await asyncio.sleep(0)                    # deixa o _garantir_quente guardá-la
                if w in self._livres:
                    self._livres.remove(w)
                    return w
            except Exception:
                pass
        return await self._abrir()

    # ---------- uma frase ----------
    async def _tentar(self, texto, estado, n, fila):
        """Uma tentativa numa conexão. Só a primeira a receber áudio entrega os pedaços."""
        import aiohttp
        from edge_tts.config import TTSConfig
        from edge_tts.protocol import (connect_id, date_to_string, get_headers_and_data, mkssml,
                                       ssml_headers_plus_data)
        w = await self._pegar()
        try:
            cfg = TTSConfig(self.voz, "+0%", "+0%", "+0Hz", "SentenceBoundary")
            await w.ws.send_str(ssml_headers_plus_data(connect_id(), date_to_string(),
                                                       mkssml(cfg, escape(texto))))
            recebeu = False
            while True:
                m = await w.ws.receive(timeout=8)
                if m.type == aiohttp.WSMsgType.TEXT:
                    if "Path:turn.end" in m.data:
                        break
                elif m.type == aiohttp.WSMsgType.BINARY:
                    tam = int.from_bytes(m.data[:2], "big")
                    _, dados = get_headers_and_data(m.data, tam)
                    if not dados:
                        continue
                    if estado["dono"] is None:
                        estado["dono"] = n
                        estado["primeiro"].set()
                        log.debug("Voz: 1º byte em %.2f s (tentativa %d)",
                                  time.time() - estado["t0"], n + 1)
                    if estado["dono"] != n:          # outra tentativa ganhou: larga esta
                        raise asyncio.CancelledError
                    recebeu = True
                    fila.put(dados)
                else:
                    raise ErroVoz(f"a conexão fechou ({w.ws.close_code})")
            if not recebeu:
                raise ErroVoz("a voz voltou vazia")
            w.usado = time.time()
            self._livres.append(w)                 # deu certo: fica guardada para a próxima
        except BaseException:
            await _fechar(w)
            raise

    async def _sintetizar(self, texto, fila):
        t0 = time.time()
        estado = {"dono": None, "primeiro": asyncio.Event(), "t0": t0}
        tarefas = []
        try:
            prazos = [0.0, ESPERA_REFORCO, ESPERA_TERCEIRA]
            while True:
                pendentes = [t for t in tarefas if not t.done()]
                if estado["dono"] is not None:
                    vencedora = tarefas[estado["dono"]]
                    await vencedora                  # levanta se a vencedora falhar no meio
                    break
                if len(tarefas) < len(prazos) and (not pendentes or
                                                   time.time() - t0 >= prazos[len(tarefas)]):
                    if tarefas:
                        log.info("Voz: %s s sem resposta; pedindo de novo noutra conexão.",
                                 f"{time.time() - t0:.1f}")
                    tarefas.append(asyncio.ensure_future(
                        self._tentar(texto, estado, len(tarefas), fila)))
                    continue
                if not pendentes:
                    erros = [t.exception() for t in tarefas if not t.cancelled() and t.exception()]
                    raise ErroVoz(f"a voz falhou: {erros[-1] if erros else '?'}")
                if time.time() - t0 > PRAZO_TOTAL:
                    raise ErroVoz("a voz demorou demais")
                proximo = prazos[len(tarefas)] if len(tarefas) < len(prazos) else PRAZO_TOTAL
                espera = max(0.05, min(proximo, PRAZO_TOTAL) - (time.time() - t0))
                ev = asyncio.ensure_future(estado["primeiro"].wait())
                await asyncio.wait(pendentes + [ev], timeout=espera,
                                   return_when=asyncio.FIRST_COMPLETED)
                ev.cancel()
            fila.put(None)
        except BaseException as e:
            fila.put(e if isinstance(e, Exception) else ErroVoz("cancelada"))
        finally:
            for t in tarefas:
                if not t.done():
                    t.cancel()
                t.add_done_callback(_sem_aviso)     # o erro da tentativa perdida já foi tratado
            asyncio.ensure_future(self._garantir_quente())   # deixa uma pronta para a próxima


def _sem_aviso(t):
    if not t.cancelled():
        t.exception()


async def _fechar(w):
    try:
        await w.ws.close()
    except Exception:
        pass
