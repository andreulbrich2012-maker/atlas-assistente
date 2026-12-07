"""Outro programa está usando o microfone? (ex.: o ditado por voz do Claude, uma chamada)

Quando o usuário dita para outro programa, ele fala "o Atlas", "do Atlas"... e isso parece
"Ei, Atlas": o Atlas acordava sozinho e respondia uma conversa que não era com ele. Então,
enquanto outro programa grava do microfone, o "Ei, Atlas" não vale (a tecla Home vale sempre).

Lê o PipeWire (pw-dump) só na hora em que a palavra dispara: não custa nada no resto do tempo.
"""
import json
import logging
import os
import shutil
import subprocess

log = logging.getLogger("atlas.microfone")

# fluxos de gravação que não são "outro programa": o próprio Atlas e os filtros do PipeWire
NOSSOS = ("python", "pipewire", "wireplumber", "echo-cancel", "microfone do fone")


def gravando_agora(dump=None) -> list:
    """Nomes dos programas (fora o Atlas) com o microfone aberto e rodando."""
    if dump is None:
        if not shutil.which("pw-dump"):
            return []
        try:
            r = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=3)
            dump = json.loads(r.stdout or "[]")
        except (OSError, subprocess.SubprocessError, ValueError):
            return []
    meu_pid = str(os.getpid())
    nomes = []
    for o in dump or []:
        info = o.get("info") or {}
        p = info.get("props") or {}
        if p.get("media.class") != "Stream/Input/Audio" or info.get("state") != "running":
            continue
        if str(p.get("application.process.id", "")) == meu_pid:
            continue
        nome = " ".join(str(p.get(k) or "") for k in
                        ("application.name", "application.process.binary", "media.name")).strip()
        if not nome or any(n in nome.lower() for n in NOSSOS):
            continue
        nomes.append(nome)
    return nomes


def outro_programa_ouvindo() -> bool:
    nomes = gravando_agora()
    if nomes:
        log.info("\"Ei, Atlas\" ignorado: o microfone está com %s", nomes[0][:60])
    return bool(nomes)
