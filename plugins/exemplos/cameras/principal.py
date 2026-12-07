# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Câmeras.

Mostra o vídeo ao vivo de uma câmera IP (RTSP ou HTTP/MJPEG) numa janelinha sem borda logo
embaixo da ilha, com o ffplay (que só toca: não tem como gravar). Sem som, fecha sozinha
depois de um tempo e nunca guarda nada no disco. O endereço da câmera pode ter senha: ele
nunca vai para o log nem para a ilha.
"""
import logging
import re
import subprocess
import threading

from atlas_sdk import Plugin, Resultado
from executor.ferramentas._comum import normalizar

log = logging.getLogger("atlas.cameras")
plugin = Plugin()

LARGURA, ALTURA = 480, 270
_trava = threading.Lock()
_aberta: dict = {}                 # {"proc", "timer", "nome"}


def cameras(config: dict) -> list:
    """As câmeras configuradas: [{"nome", "endereco"}] (só as com endereço válido)."""
    saida = []
    for n in (1, 2, 3):
        endereco = (config.get(f"camera{n}_endereco") or "").strip()
        if not re.match(r"^(rtsps?|https?)://", endereco, re.I):
            continue
        nome = (config.get(f"camera{n}_nome") or "").strip() or f"câmera {n}"
        saida.append({"nome": nome, "endereco": endereco})
    return saida


def escondida(endereco: str) -> str:
    """rtsp://usuario:senha@ip/... -> rtsp://***@ip/... (para log)."""
    return re.sub(r"//[^/@]+@", "//***@", endereco)


def _escolher(pedido: str, lista: list) -> dict | None:
    if not lista:
        return None
    alvo = normalizar(pedido or "")
    if not alvo or len(lista) == 1:
        return lista[0] if (not alvo or len(lista) == 1) else None
    for c in lista:
        n = normalizar(c["nome"])
        if n in alvo or alvo in n:
            return c
    return None


def _posicao() -> tuple[int, int]:
    """Logo embaixo da ilha, no meio da tela principal."""
    try:
        from PySide6.QtGui import QGuiApplication
        tela = QGuiApplication.primaryScreen()
        if tela is not None:
            g = tela.geometry()
            return g.x() + (g.width() - LARGURA) // 2, g.y() + 70
    except Exception:
        pass
    return 720, 70


def comando(endereco: str, nome: str) -> list:
    x, y = _posicao()
    cmd = ["ffplay", "-loglevel", "quiet", "-an", "-noborder", "-alwaysontop",
           "-window_title", f"Câmera: {nome}", "-x", str(LARGURA), "-y", str(ALTURA),
           "-left", str(x), "-top", str(y), "-fflags", "nobuffer", "-flags", "low_delay",
           "-framedrop"]
    if endereco.lower().startswith("rtsp"):
        cmd += ["-rtsp_transport", "tcp"]
    return cmd + ["-i", endereco]


def _fechar() -> bool:
    with _trava:
        proc, timer = _aberta.pop("proc", None), _aberta.pop("timer", None)
        _aberta.clear()
    if timer is not None:
        timer.cancel()
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(3)
        except subprocess.TimeoutExpired:
            proc.kill()
        return True
    return False


@plugin.ferramenta(
    descricao="Mostra ao vivo uma câmera da casa (porta, portão, quintal, garagem) numa janelinha "
              "embaixo da ilha. Só mostra, nunca grava. Use em 'quem está na porta?', "
              "'mostra a câmera do quintal'.",
    parametros={"nome": {"type": "string", "description": "Qual câmera; vazio = a primeira."}})
def ver_camera(nome: str = "") -> Resultado:
    lista = cameras(plugin.configuracoes)
    if not lista:
        return Resultado(False, "Nenhuma câmera configurada. Ponha o endereço em Plugins → "
                                "Câmeras → Configurar.")
    camera = _escolher(nome, lista)
    if camera is None:
        return Resultado(False, f"Não achei a câmera {nome}. Tenho: " +
                         ", ".join(c["nome"] for c in lista) + ".")
    _fechar()
    try:
        proc = subprocess.Popen(comando(camera["endereco"], camera["nome"]),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except OSError:
        return Resultado(False, "Para ver a câmera preciso do ffplay (pacote ffmpeg).")
    segundos = int(plugin.configuracao("fechar_apos_s", 60) or 60)
    timer = threading.Timer(segundos, _fechar)
    timer.daemon = True
    timer.start()
    with _trava:
        _aberta.update(proc=proc, timer=timer, nome=camera["nome"])
    log.info("Câmera %s aberta (%s)", camera["nome"], escondida(camera["endereco"]))
    plugin.mostrar(f"📷 {camera['nome']}")
    try:
        proc.wait(2.5)                         # morreu logo: endereço errado ou câmera fora
        return Resultado(False, f"A câmera {camera['nome']} não respondeu.")
    except subprocess.TimeoutExpired:
        pass
    return Resultado(True, f"Mostrando a câmera {camera['nome']}.")


@plugin.ferramenta(descricao="Fecha a janelinha da câmera.")
def fechar_camera() -> Resultado:
    return Resultado(True, "Fechei a câmera." if _fechar() else "Nenhuma câmera aberta.")


@plugin.ao_desligar
def desligar():
    _fechar()
