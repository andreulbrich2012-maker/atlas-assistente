"""Roda só a animação da chegada (sem precisar sair) e, se pedir, salva quadros.

Uso:  ./atlas.sh chegada [opções]
  --duracao N      segundos da animação (padrão: o de config/ajustes.py)
  --fora MIN       finge que você saiu há MIN minutos (padrão 137)
  --preta S        antes, mostra a tela preta do "vou sair" por S segundos
  --so-preta S     só a tela preta por S segundos (testa abrir e fechar), sem animação
  --quadros PASTA  salva fotos da tela em alguns momentos e mede a CPU
  --teste          agenda de mentira numa pasta temporária (não lê os dados reais)
  --musica ARQ     usa este arquivo como a música (copiado para uma pasta temporária,
                   junto com o chegada.json que o detector de refrão criar)
  --mudo           não toca som nenhum

No fim mostra quanto de CPU o Atlas gastou durante e depois da animação e se sobrou
algum processo do QtWebEngine.
"""
import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from config import ajustes
from hud.chegada.controle import ControleChegada

TIQUES = os.sysconf("SC_CLK_TCK")


# ---------------- medidas ----------------
def _processos():
    """{pid: (ppid, nome, tiques de CPU)} de todos os processos."""
    tabela = {}
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            texto = (d / "stat").read_text()
        except OSError:
            continue
        nome = texto[texto.index("(") + 1:texto.rindex(")")]
        campos = texto[texto.rindex(")") + 2:].split()
        tabela[int(d.name)] = (int(campos[1]), nome, int(campos[11]) + int(campos[12]))
    return tabela


def arvore():
    """Este processo e todos os filhos: {pid: (nome, tiques)}."""
    tabela = _processos()
    meus, fila = {}, [os.getpid()]
    while fila:
        pid = fila.pop()
        if pid in tabela and pid not in meus:
            meus[pid] = (tabela[pid][1], tabela[pid][2])
            fila += [p for p, (pai, _, _) in tabela.items() if pai == pid]
    return meus


class Medidor:
    def __init__(self):
        self.inicio = None

    def comecar(self):
        self.inicio = (time.monotonic(), arvore())

    def terminar(self) -> float:
        """% de UM núcleo gasto pela árvore desde comecar() (processos vivos nas duas leituras)."""
        t0, a0 = self.inicio
        t1, a1 = time.monotonic(), arvore()
        gasto = sum(a1[p][1] - a0[p][1] for p in a1 if p in a0)
        return 100.0 * gasto / TIQUES / max(0.01, t1 - t0)


def webengine_vivos():
    vivos = []
    for p, (nome, _) in arvore().items():
        if "WebEngine" in nome:
            try:
                cmd = Path(f"/proc/{p}/cmdline").read_bytes().split(b"\0")
                tipo = next((c.decode()[7:] for c in cmd if c.startswith(b"--type=")), "?")
            except OSError:
                tipo = "?"
            vivos.append(f"{p}:{tipo}")
    return vivos


# ---------------- agenda de mentira ----------------
def agenda_de_teste():
    from tempo import banco
    pasta = Path(tempfile.mkdtemp(prefix="atlas_chegada_"))
    banco.definir_pasta(pasta)
    agora = time.time()
    banco.criar("compromisso", agora + 2 * 3600, "Treino de futebol")
    banco.criar("alarme", agora + 14 * 3600, "Acordar para a escola")
    banco.criar("lembrete", agora + 26 * 3600, "Entregar o trabalho de ciências")
    banco.criar("timer", agora + 600, "")
    return pasta


def main():
    ap = argparse.ArgumentParser(description="Teste da animação da chegada")
    ap.add_argument("--duracao", type=float, default=ajustes.CHEGADA_DURACAO)
    ap.add_argument("--fora", type=float, default=137)
    ap.add_argument("--preta", type=float, default=0)
    ap.add_argument("--so-preta", type=float, default=0)
    ap.add_argument("--quadros", type=Path)
    ap.add_argument("--teste", action="store_true")
    ap.add_argument("--musica", type=Path)
    ap.add_argument("--mudo", action="store_true")
    args = ap.parse_args()

    if args.teste:
        print("agenda de teste em", agenda_de_teste(), flush=True)

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    controle = ControleChegada(duracao=args.duracao)
    controle.ao_bem_vindo = lambda texto: print("Thalita falaria:", texto, flush=True)
    controle.mudo = args.mudo
    if args.musica:
        import shutil
        sons = Path(tempfile.mkdtemp(prefix="atlas_sons_"))
        shutil.copy(args.musica, sons / (ajustes.CHEGADA_MUSICA + args.musica.suffix))
        controle.pasta_sons = sons
        print("música de teste em", sons, flush=True)
    medidor = Medidor()
    resumo = {}

    def depois_de_fechar():
        print("janelas fechadas; estado:", controle.estado, "fora_de_casa:", controle.fora_de_casa, flush=True)
        medidor.comecar()

        def conferir():
            resumo["cpu_depois"] = medidor.terminar()
            vivos = webengine_vivos()
            print(f"CPU depois de fechar: {resumo['cpu_depois']:.1f}% de um núcleo (4 s)", flush=True)
            if "cpu_durante" in resumo:
                print(f"CPU durante a animação (Atlas + processo da animação + QtWebEngine): "
                      f"{resumo['cpu_durante']:.1f}% de um núcleo", flush=True)
            print("processos do QtWebEngine sobrando:", len(vivos), vivos, flush=True)
            app.quit()
        QTimer.singleShot(4000, conferir)

    controle.ao_terminar = lambda: QTimer.singleShot(1500, depois_de_fechar)

    # ---- só a tela preta ----
    if args.so_preta:
        def sair():
            controle.saiu_em = None
            print("vou sair:", controle.sair(), flush=True)
            for t in controle.telas:
                g = t.geometry()
                print(f"  tela preta {g.width()}x{g.height()}+{g.x()}+{g.y()} visível={t.isVisible()}", flush=True)
            QTimer.singleShot(int(args.so_preta * 1000), voltar)

        def voltar():
            print("voltar (Home):", controle.voltar("teste"), "telas:", len(controle.telas), flush=True)
            QTimer.singleShot(500, lambda: (print("telas depois:", len(controle.telas), flush=True),
                                            depois_de_fechar()))
        QTimer.singleShot(300, sair)
        return app.exec()

    # ---- animação ----
    controle.quadros = args.quadros         # o processo da animação salva os quadros
    original = controle._ao_comecar

    def ao_comecar(inicio):
        original(inicio)
        falta = inicio - time.time()
        print(f"animação começa em {falta:.2f} s; música a partir de {controle.inicio_musica:.1f} s; "
              f"duração {controle.duracao:.0f} s", flush=True)
        # mede a CPU do meio da animação (sem o carregamento e sem o fim)
        QTimer.singleShot(int((falta + 1.5) * 1000), medidor.comecar)
        QTimer.singleShot(int((falta + controle.duracao - 1) * 1000),
                          lambda: resumo.__setitem__("cpu_durante", medidor.terminar()))
    controle._ao_comecar = ao_comecar

    def chegar():
        controle.saiu_em = time.time() - args.fora * 60
        print("3 palmas (simulado):", controle.chegar(), flush=True)

    if args.preta:
        def sair():
            controle.sair()
            print("tela preta por", args.preta, "s", flush=True)
            QTimer.singleShot(int(args.preta * 1000), chegar)
        QTimer.singleShot(300, sair)
    else:
        controle.estado = "fora"            # pula a saída: começa direto na chegada
        QTimer.singleShot(300, chegar)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
