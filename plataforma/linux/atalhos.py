"""Linux: atalhos personalizados do GNOME (gsettings) e soquete AF_UNIX."""
import ast
import logging
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("atlas.atalho")

ESQUEMA = "org.gnome.settings-daemon.plugins.media-keys"
CAMINHO = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/atlas/"
CAMINHO_PRIVADO = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/atlas-privado/"
TECLAS_PADRAO = {"acordar": "Home", "privado": "<Super><Shift>m"}


class ServidorCanal:
    def __init__(self, caminho: Path, ao_receber):
        self.ao_receber = ao_receber
        if caminho.exists():
            caminho.unlink()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(str(caminho))
        os.chmod(caminho, 0o600)
        threading.Thread(target=self._laco, daemon=True, name="atalho").start()

    def _laco(self):
        while True:
            try:
                dados = self.sock.recv(256).decode(errors="ignore").strip()
                if dados:
                    self.ao_receber(dados)
            except Exception:
                # um erro num comando não pode matar a thread: a tecla Home pararia de vez
                log.exception("Atalho: erro ao tratar um comando; sigo ouvindo.")
                time.sleep(0.2)


def enviar(caminho: Path, comando: str) -> bool:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.sendto(comando.encode(), str(caminho))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _gs(*args):
    return subprocess.run(["gsettings", *args], capture_output=True, text=True,
                          timeout=5).stdout.strip()


def instalar_atalhos(raiz: Path, ao_receber=None, teclas: dict | None = None) -> str:
    """Cadastra a tecla Home e o Super+Shift+M (modo privado) como atalhos do GNOME.
    Fora do GNOME (ou com o gsettings travado) só avisa: o Atlas liga do mesmo jeito.
    ao_receber não é usado aqui: o GNOME roda `atlas.sh`, que fala pelo canal."""
    try:
        _instalar_atalho_gnome(raiz, teclas or TECLAS_PADRAO)
        return "ok"
    except FileNotFoundError:
        log.warning("gsettings não encontrado: atalho da tecla Home não cadastrado.")
        return "sem gsettings"
    except Exception as e:
        log.warning("Atalhos do GNOME não cadastrados (%s): use `atlas.sh acordar`.", e)
        return "falhou"


def _instalar_atalho_gnome(raiz: Path, teclas: dict):
    lista = _gs("get", ESQUEMA, "custom-keybindings")
    # sem o esquema do GNOME o gsettings não escreve nada na saída (só o erro)
    atuais = [] if lista.startswith("@as") else ast.literal_eval(lista)
    if not isinstance(atuais, list):
        raise ValueError(f"resposta estranha do gsettings: {lista[:60]!r}")
    novos = [c for c in (CAMINHO, CAMINHO_PRIVADO) if c not in atuais]
    if novos:
        _gs("set", ESQUEMA, "custom-keybindings", str(atuais + novos))
    for caminho, nome, comando, tecla in (
            (CAMINHO, "Atlas: acordar", "acordar", teclas["acordar"]),
            (CAMINHO_PRIVADO, "Atlas: modo privado (microfone)", "privado", teclas["privado"])):
        rel = f"{ESQUEMA}.custom-keybinding:{caminho}"
        _gs("set", rel, "name", nome)
        _gs("set", rel, "command", str(raiz / "atlas.sh") + " " + comando)
        _gs("set", rel, "binding", tecla)
    log.info("Atalhos do GNOME prontos: %s acorda o Atlas, %s liga/desliga o modo privado.",
             teclas["acordar"], teclas["privado"])
