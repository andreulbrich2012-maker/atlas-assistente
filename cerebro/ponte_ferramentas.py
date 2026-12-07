"""As ferramentas do Atlas para quem está fora do processo (o Claude Code da assinatura).

O núcleo abre um socket Unix em <DADOS>/ferramentas.sock (só o dono lê e escreve). Cada
conexão manda uma linha JSON e recebe uma linha JSON:
  {"op": "listar"}                                -> {"ferramentas": [<formato da API>]}
  {"op": "executar", "nome": ..., "argumentos": {...}} -> {"texto": ..., "ok": bool}

Quem fala com ele é cerebro/mcp_ponte.py, o servidor MCP que o Claude Code abre. As regras
continuam as do Registro: o que precisa do "posso?" volta pedindo confirmação, e o sim do
usuário é tratado na fala seguinte, como no Haiku da API.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import threading
from pathlib import Path

from config import ajustes

log = logging.getLogger("atlas.ponte")

_servidor = None


def caminho() -> Path:
    return Path(ajustes.DADOS) / "ferramentas.sock"


def responder(pedido: dict, registro) -> dict:
    from cerebro.ferramentas_haiku import _texto_do_resultado
    op = pedido.get("op")
    if op == "listar":
        return {"ferramentas": registro.para_api()}
    if op == "executar":
        nome = str(pedido.get("nome") or "")
        args = pedido.get("argumentos") or {}
        if not isinstance(args, dict):
            args = {}
        log.info("Ferramenta (assinatura): %s %s", nome, args)
        res = registro.executar(nome, args)
        return {"texto": _texto_do_resultado(res), "ok": bool(res.ok)}
    return {"erro": f"op desconhecida: {op}"}


class Servidor:
    def __init__(self, registro, arquivo: Path | None = None):
        self.registro = registro
        self.arquivo = Path(arquivo or caminho())
        self._sock = None

    def iniciar(self):
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.arquivo.unlink()
        except FileNotFoundError:
            pass
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        antes = os.umask(0o177)                 # o socket nasce 600
        try:
            s.bind(str(self.arquivo))
        finally:
            os.umask(antes)
        s.listen(4)
        self._sock = s
        threading.Thread(target=self._aceitar, daemon=True, name="ponte-ferramentas").start()
        return self

    def _aceitar(self):
        while True:
            try:
                conexao, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._atender, args=(conexao,), daemon=True).start()

    def _atender(self, conexao):
        with conexao, conexao.makefile("rwb") as f:
            for linha in f:
                try:
                    pedido = json.loads(linha)
                    resposta = responder(pedido if isinstance(pedido, dict) else {}, self.registro)
                except Exception as e:          # noqa: BLE001
                    log.exception("ponte de ferramentas")
                    resposta = {"erro": type(e).__name__}
                f.write(json.dumps(resposta, ensure_ascii=False, default=str).encode() + b"\n")
                f.flush()

    def parar(self):
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        try:
            self.arquivo.unlink()
        except FileNotFoundError:
            pass


def garantir(registro) -> Path:
    """Abre o socket uma vez (na primeira fala pela assinatura) e devolve o caminho."""
    global _servidor
    if _servidor is None or _servidor.registro is not registro:
        if _servidor is not None:
            _servidor.parar()
        _servidor = Servidor(registro).iniciar()
    return _servidor.arquivo
