"""Mostra o orbe passando por todos os estados e salva uma foto de cada um.

Uso:  ./atlas.sh orbe [pasta_das_fotos]
"""
import base64
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from hud.orbe import JanelaOrbe

ESTADOS = ["dormindo", "ouvindo", "pensando", "falando", "erro"]


def main():
    pasta = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    app = QApplication(sys.argv)
    janela = JanelaOrbe()
    janela.show()
    passo = {"i": 0}

    def foto(nome):
        if not pasta:
            return
        def salvar(dados):
            if dados:
                pasta.mkdir(parents=True, exist_ok=True)
                (pasta / f"orbe_{nome}.png").write_bytes(base64.b64decode(dados.split(",", 1)[1]))
                print("foto:", nome, flush=True)
            else:
                print("sem foto (o orbe não carregou?)", flush=True)
        janela.view.page().runJavaScript("window.atlas && window.atlas.foto()", 0, salvar)

    def proximo():
        i = passo["i"]
        if i > 0:
            foto(ESTADOS[i - 1])
        if i >= len(ESTADOS):
            QTimer.singleShot(500, app.quit)
            return
        janela.estado(ESTADOS[i])
        print("estado:", ESTADOS[i], flush=True)
        passo["i"] += 1
        QTimer.singleShot(3000, proximo)

    voz = QTimer()
    voz.timeout.connect(lambda: janela.volume(__import__("random").random() ** 2
                                              if ESTADOS[max(0, passo["i"] - 1)] in ("ouvindo", "falando") else 0))
    voz.start(90)
    QTimer.singleShot(1500, proximo)
    app.exec()


if __name__ == "__main__":
    main()
