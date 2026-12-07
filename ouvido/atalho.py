"""Tecla Home acorda o Atlas.

No Wayland um programa não pode "escutar" o teclado inteiro, então quem escuta a tecla
é o próprio GNOME: um atalho personalizado roda `atlas.sh acordar`, que avisa o Atlas
por um soquete local (~/.atlas/atlas.sock).

Atalhos cadastrados:
  Home              `atlas.sh acordar`  acorda o Atlas (e tira do modo privado)
  Super+Shift+M     `atlas.sh privado`  liga/desliga o modo privado (microfone mudo)
                    (Super+M já é do GNOME: lista de notificações; Super+Shift+M está livre)
"""
import ast
import logging
import os
import socket
import subprocess
import threading
import time

from config import ajustes

log = logging.getLogger("atlas.atalho")

ESQUEMA = "org.gnome.settings-daemon.plugins.media-keys"
CAMINHO = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/atlas/"
TECLA = "Home"
CAMINHO_PRIVADO = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/atlas-privado/"
TECLA_PRIVADO = "<Super><Shift>m"


class ServidorAtalho:
    """Escuta o soquete e chama `ao_receber(comando)` para cada mensagem."""

    def __init__(self, ao_receber):
        self.ao_receber = ao_receber
        if ajustes.SOQUETE.exists():
            ajustes.SOQUETE.unlink()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(str(ajustes.SOQUETE))
        os.chmod(ajustes.SOQUETE, 0o600)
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


def enviar(comando="acordar") -> bool:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.sendto(comando.encode(), str(ajustes.SOQUETE))
        return True
    except OSError:
        return False


def _gs(*args):
    return subprocess.run(["gsettings", *args], capture_output=True, text=True,
                          timeout=5).stdout.strip()


def instalar_atalho_gnome():
    """Cadastra a tecla Home e o Super+Shift+M (modo privado) como atalhos do GNOME.
    Fora do GNOME (ou com o gsettings travado) só avisa: o Atlas liga do mesmo jeito."""
    try:
        _instalar_atalho_gnome()
    except FileNotFoundError:
        log.warning("gsettings não encontrado: atalho da tecla Home não cadastrado.")
    except Exception as e:
        log.warning("Atalhos do GNOME não cadastrados (%s): use `atlas.sh acordar`.", e)


def _instalar_atalho_gnome():
    lista = _gs("get", ESQUEMA, "custom-keybindings")
    # sem o esquema do GNOME o gsettings não escreve nada na saída (só o erro)
    atuais = [] if lista.startswith("@as") else ast.literal_eval(lista)
    if not isinstance(atuais, list):
        raise ValueError(f"resposta estranha do gsettings: {lista[:60]!r}")
    novos = [c for c in (CAMINHO, CAMINHO_PRIVADO) if c not in atuais]
    if novos:
        _gs("set", ESQUEMA, "custom-keybindings", str(atuais + novos))
    for caminho, nome, comando, tecla in (
            (CAMINHO, "Atlas: acordar", "acordar", TECLA),
            (CAMINHO_PRIVADO, "Atlas: modo privado (microfone)", "privado", TECLA_PRIVADO)):
        rel = f"{ESQUEMA}.custom-keybinding:{caminho}"
        _gs("set", rel, "name", nome)
        _gs("set", rel, "command", str(ajustes.RAIZ / "atlas.sh") + " " + comando)
        _gs("set", rel, "binding", tecla)
    log.info("Atalhos do GNOME prontos: %s acorda o Atlas, %s liga/desliga o modo privado.",
             TECLA, TECLA_PRIVADO)
