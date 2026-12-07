"""Processo separado que mostra a animação da chegada (uma janela por monitor).

Por que um processo à parte: o QtWebEngine deixa processos auxiliares (GPU, zygote)
vivos até o programa que o carregou terminar. Rodando aqui, quando a animação acaba
este processo sai e leva TODOS junto: o Atlas volta a CPU zero, sem nada sobrando.

Conversa com o Atlas pela entrada/saída padrão:
  entrada  uma linha com o JSON dos dados (hud/chegada/dados.py + "batidas")
  saída    "inicio <segundos desde 1970>"  a animação começa nesse instante (para a música)
           "tecla"                         Home/Esc apertado
           "fim"                           acabou (as janelas já foram destruídas)

Uso direto (teste):  python -m hud.chegada.processo [--quadros PASTA] < dados.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

from PySide6.QtCore import QRect, QTimer
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from hud.chegada.janelas import JanelaChegada

ESPERA_CARREGAR = 8.0         # segundos: se uma janela não carregar, começa assim mesmo
FOLGA_INICIO = 0.35           # segundos entre combinar o início e começar (as janelas se acertam)
QUADROS = (("1_inicio", 0.12), ("2_viagem", 0.28), ("3_paineis", 0.5), ("4_meio", 0.62),
           ("5_online", 0.78), ("6_fim", 0.9))


def dizer(texto: str):
    print(texto, flush=True)


def ret(r: QRect) -> list:
    return [r.x(), r.y(), r.width(), r.height()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quadros", type=Path, help="pasta para salvar quadros (teste)")
    args = ap.parse_args()
    dados = json.loads(sys.stdin.readline() or "{}")

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    telas = QGuiApplication.screens()
    principal = QGuiApplication.primaryScreen()
    total = QRect()
    for t in telas:
        total = total.united(t.geometry())

    janelas, carregadas = [], set()
    estado = {"comecou": False, "acabou": False, "inicio": 0.0}

    def acabar():
        if estado["acabou"]:
            return
        estado["acabou"] = True
        for j in janelas:
            j.destruir()
        janelas.clear()
        dizer("fim")
        QTimer.singleShot(300, app.quit)

    def comecar():
        if estado["comecou"] or estado["acabou"]:
            return
        estado["comecou"] = True
        inicio = time.time() + FOLGA_INICIO
        estado["inicio"] = inicio
        for j in janelas:
            j.comecar(inicio * 1000)
        dizer(f"inicio {inicio:.3f}")
        if args.quadros:
            duracao = float(dados.get("duracao", 20))
            for nome, fr in QUADROS:
                QTimer.singleShot(int((FOLGA_INICIO + fr * duracao) * 1000), lambda n=nome: foto(n))

    def ao_carregar(j):
        carregadas.add(id(j))
        if len(carregadas) == len(janelas):
            comecar()

    def foto(nome):
        if estado["acabou"] or not janelas:
            return
        args.quadros.mkdir(parents=True, exist_ok=True)
        # junta os monitores numa imagem só, do jeito que estão lado a lado
        img = QPixmap(total.width(), total.height())
        img.fill()
        pintor = QPainter(img)
        for j in janelas:
            g = j.geometry()
            pintor.drawPixmap(g.x() - total.x(), g.y() - total.y(), j.grab())
        pintor.end()
        arquivo = args.quadros / f"chegada_{nome}.png"
        img.save(str(arquivo))
        dizer(f"quadro {arquivo}")

    for tela in telas:
        if len(telas) == 1:
            papel = "unica"
        else:
            papel = "principal" if tela is principal else "lateral"
        d = dict(dados, papel=papel, tela=ret(tela.geometry()), total=ret(total),
                 principal=ret(principal.geometry()))
        j = JanelaChegada(d, tela)
        j.tecla.connect(lambda: dizer("tecla"))
        j.terminou.connect(acabar)
        j.carregou.connect(lambda j=j: ao_carregar(j))
        janelas.append(j)
    for j in janelas:
        j.mostrar()
    QTimer.singleShot(int(ESPERA_CARREGAR * 1000), comecar)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
