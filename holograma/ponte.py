"""Ponte Atlas → holograma: o ventilador de LED mostra o mesmo rosto da ilha.

O ESP32 do holograma avisa que existe por broadcast UDP (porta AVISO, JSON com "colunas").
Enquanto ele estiver aparecendo, cada mudança do rosto da ilha (ModeloRosto.mudou) vira um
quadro polar (holograma/imagem.py) mandado por UDP, no máximo FPS por segundo, numa thread
com prioridade baixa. Sem holograma na rede: só escuta o aviso (nada é pintado nem mandado).
Se o Atlas some, o ESP32 volta sozinho para a carinha guardada depois de 10 s.

O microfone e o alto-falante do holograma já funcionam no firmware ({"cmd":"mic"} e pacotes
"AS"); ligar os dois ao ouvido e à voz do Atlas é o próximo passo.
"""
import json
import logging
import os
import socket
import threading
import time

log = logging.getLogger("atlas.holograma")

AVISO = 47800
PORTA = 47801
FPS = 12
SUMIU = 8.0                    # s sem aviso: o holograma saiu da rede


class Ponte:
    def __init__(self, abrir_socket=None, relogio=time.monotonic):
        self._abrir = abrir_socket or self._socket_aviso
        self._relogio = relogio
        self.endereco = None           # (ip, porta) do holograma
        self.colunas = 200
        self.visto_em = 0.0
        self.estado = {}
        self._q = None
        self._sujo = threading.Event()
        self._parar = threading.Event()
        self._envio = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._ident = 0

    # ---------------- descobrir ----------------
    @staticmethod
    def _socket_aviso():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", AVISO))
        s.settimeout(1.0)
        return s

    def aviso(self, dados: bytes, ip: str) -> bool:
        """Trata um aviso recebido; True se era do holograma."""
        try:
            d = json.loads(dados.decode("utf-8", "replace"))
        except ValueError:
            return False
        if d.get("atlas") != "holograma":
            return False
        novo = self.endereco is None
        self.endereco = (ip, PORTA)
        self.colunas = int(d.get("colunas") or 200)
        self.estado = d
        self.visto_em = self._relogio()
        if novo:
            log.info("holograma apareceu em %s (%d colunas)", ip, self.colunas)
            self._sujo.set()
        return True

    def presente(self) -> bool:
        return self.endereco is not None and self._relogio() - self.visto_em < SUMIU

    def _escutar(self):
        try:
            s = self._abrir()
        except OSError as e:
            log.warning("holograma: não consegui escutar a porta %d (%s)", AVISO, e)
            return
        while not self._parar.is_set():
            try:
                dados, (ip, _) = s.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            self.aviso(dados, ip)

    # ---------------- mandar ----------------
    def mudou(self, q: dict):
        """Chamado na thread da tela a cada quadro do rosto: só guarda (barato)."""
        self._q = q
        if self.presente():
            self._sujo.set()

    def mandar_quadro(self, q: dict) -> int:
        from holograma import imagem
        quadro = imagem.polar(q, self.colunas)
        self._ident = (self._ident + 1) & 0xFFFF
        n = 0
        for pacote in imagem.pedacos(quadro, self._ident, self.colunas):
            self._envio.sendto(pacote, self.endereco)
            n += 1
        return n

    def comando(self, **cmd):
        if self.presente():
            self._envio.sendto(json.dumps(cmd).encode(), self.endereco)

    def _enviar(self):
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
        except (OSError, AttributeError):
            pass
        while not self._parar.is_set():
            if not self._sujo.wait(timeout=2.0):
                if self.presente() and self._q is not None:
                    self._sujo.set()           # de vez em quando reenvia (pacote perdido)
                continue
            self._sujo.clear()
            if not self.presente() or self._q is None:
                continue
            comeco = self._relogio()
            try:
                self.mandar_quadro(dict(self._q))
            except OSError as e:
                log.debug("holograma: envio falhou (%s)", e)
            except Exception:                  # noqa: BLE001
                log.exception("holograma: quadro")
            espera = 1 / FPS - (self._relogio() - comeco)
            if espera > 0:
                time.sleep(espera)

    def iniciar(self):
        for alvo, nome in ((self._escutar, "holograma-aviso"), (self._enviar, "holograma-envio")):
            threading.Thread(target=alvo, daemon=True, name=nome).start()

    def parar(self):
        self._parar.set()
        self._sujo.set()


_ponte: Ponte | None = None


def ligar(modelo) -> Ponte:
    """Liga a ponte ao ModeloRosto da ilha (hud/ilha/rosto.py)."""
    global _ponte
    if _ponte is None:
        _ponte = Ponte()
        _ponte.iniciar()
    modelo.mudou.connect(lambda: _ponte.mudou(modelo.quadro()))
    _ponte.mudou(modelo.quadro())
    return _ponte
