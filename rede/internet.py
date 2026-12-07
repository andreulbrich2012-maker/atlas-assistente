"""Sem internet: perceber a queda, avisar sem a nuvem e perceber a volta.

Não fica testando a rede o tempo todo. Quem fala com a nuvem (Groq, Anthropic, Edge) e
recebe um erro de CONEXÃO chama `vigia.falhou(erro)`; aí uma checagem leve (DNS + TCP na
porta 443, 2 s no máximo) confirma. Confirmada a queda, a mesma checagem roda a cada 30 s
até a internet voltar, e então `ao_voltar` é chamado uma vez.

Erro de conexão = sem resposta do servidor (DNS, recusa, timeout de conexão). Erro com
resposta (400, 429, 500...) é problema da nuvem, não da internet, e não conta.

O que funciona sem internet (é tudo local): alarmes, timers, lembretes e avisos da agenda
(tempo/, banco SQLite + som gerado com numpy), a palavra de ativação "Ei, Atlas" (openWakeWord
local), as palmas, a ilha e as frases de emergência guardadas (rede/frases.py).
"""
from __future__ import annotations

import errno
import logging
import socket
import threading
import time

log = logging.getLogger("atlas.rede")

INTERVALO = 30.0          # s entre checagens enquanto está sem internet
TEMPO_CHECAGEM = 2.0      # s no máximo por tentativa
# Servidores que o Atlas usa de verdade, e um IP fixo (se o DNS cair, o IP ainda responde)
ALVOS = (("api.anthropic.com", 443), ("api.groq.com", 443), ("1.1.1.1", 443))

_NOMES_DE_CONEXAO = ("ConnectionError", "ConnectError", "ConnectTimeout", "APIConnectionError",
                     "APITimeoutError", "ClientConnectorError", "ClientConnectionError",
                     "ServerDisconnectedError", "ConnectionRefusedError", "ConnectionResetError",
                     "NameResolutionError", "gaierror", "WSServerHandshakeError", "TimeoutError")
_ERRNOS = {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ECONNREFUSED, errno.ECONNRESET,
           errno.ETIMEDOUT, errno.ENETDOWN, errno.EHOSTDOWN}


def e_falha_de_rede(erro: BaseException | None) -> bool:
    """O erro (ou a causa dele) é falta de conexão, e não um erro com resposta do servidor?"""
    vistos = 0
    while erro is not None and vistos < 6:
        if isinstance(erro, (socket.gaierror, socket.timeout, ConnectionError, TimeoutError)):
            return True
        if isinstance(erro, OSError) and erro.errno in _ERRNOS:
            return True
        nomes = [c.__name__ for c in type(erro).__mro__]
        if any(n in _NOMES_DE_CONEXAO for n in nomes):
            return True
        if getattr(erro, "status_code", None) is not None:
            return False              # o servidor respondeu: a internet está lá
        erro = erro.__cause__ or erro.__context__
        vistos += 1
    return False


def checar(alvos=ALVOS, tempo: float = TEMPO_CHECAGEM) -> bool:
    """Tem internet? Basta um dos alvos aceitar a conexão TCP."""
    for host, porta in alvos:
        try:
            with socket.create_connection((host, porta), timeout=tempo):
                return True
        except OSError:
            continue
    return False


class VigiaInternet:
    def __init__(self, ao_cair=None, ao_voltar=None, checar=checar, intervalo: float = INTERVALO):
        self.ao_cair = ao_cair or (lambda: None)
        self.ao_voltar = ao_voltar or (lambda: None)
        self._checar = checar
        self.intervalo = intervalo
        self.offline = False
        self.desde = 0.0
        self._trava = threading.Lock()
        self._parar = threading.Event()
        self._thread = None

    def falhou(self, erro: BaseException | None = None) -> bool:
        """Chamado por quem falhou ao falar com a nuvem. Devolve True se está sem internet.
        Erro que não é de conexão não conta (devolve o estado atual)."""
        if erro is not None and not e_falha_de_rede(erro):
            return self.offline
        if self.offline:
            return True
        if self._checar():
            return False              # foi só um tropeço daquele servidor
        self._cair()
        return True

    def rechecar(self) -> bool:
        """Antes de usar a nuvem estando offline: confere já (sem esperar os 30 s).
        Devolve True se continua sem internet."""
        if self.offline and self._checar():
            self._voltar()
        return self.offline

    def funcionou(self):
        """Quem conseguiu falar com a nuvem avisa: se estava offline, a internet voltou."""
        if self.offline:
            self._voltar()

    def _cair(self):
        with self._trava:
            if self.offline:
                return
            self.offline = True
            self.desde = time.time()
            self._parar.clear()
            self._thread = threading.Thread(target=self._laco, daemon=True, name="sem-internet")
            self._thread.start()
        log.warning("Sem internet.")
        try:
            self.ao_cair()
        except Exception:
            log.exception("ao_cair")

    def _voltar(self):
        with self._trava:
            if not self.offline:
                return
            self.offline = False
            self._parar.set()
            fora = time.time() - self.desde
        log.info("A internet voltou (ficou %.0f s fora).", fora)
        try:
            self.ao_voltar()
        except Exception:
            log.exception("ao_voltar")

    def _laco(self):
        while not self._parar.wait(self.intervalo):
            if self._checar():
                self._voltar()
                return

    def parar(self):
        self._parar.set()
