"""O ciclo das notícias na tela: aparecer, ler os resumos, clique, 10 s, sumir.

  1. mostrar(noticias): o líquido sai do bonequinho e forma os cartões;
  2. formados, o Atlas fala o resumo curto de cada um, na ordem, e o cartão da vez fica em
     destaque (o destaque acompanha o som: muda quando a frase COMEÇA a sair);
  3. clique num cartão: corta o que estiver falando e fala o resumo maior daquele cartão;
  4. acabou de falar e ninguém clicou: os cartões ficam ESPERA_S segundos e o líquido volta;
  5. clique fora (ou Esc): o líquido volta na hora.
Nada é falado além dos resumos.

Tela cheia (ler(numeros), a ferramenta ler_noticia do Haiku): "me fala mais da segunda" faz o
cartão 2 crescer até virar uma página grande e o Atlas lê o resumo maior; "e a outra?" desliza
para a próxima; "de todas" lê uma depois da outra. No fim de tudo a página espera ESPERA_S e
encolhe de volta para o bonequinho. Esc, clique fora ou fechar() encolhe na hora.
Quem escolhe qual notícia é o Haiku, pelas ferramentas (ferramentas.py): detalhe(indice) abre
uma, todas(a_partir_de) lê da N até a última sozinho, so_essa() para a fila e fecha logo depois
de acabar a atual, ler(numeros) lê várias escolhidas.

Quem fala é o núcleo (falar = função(frases, fim) que volta na hora e chama fim() quando
terminar de falar; interromper() corta a voz). Sem núcleo (testes), as funções são falsas.

preparar() busca e escolhe as notícias numa thread com nice (o PC é fraco); a chegada da
tela da noite chama isso no começo da animação, para as notícias já estarem prontas no fim.
Os métodos públicos podem ser chamados de qualquer thread.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal, Slot

log = logging.getLogger("atlas.noticias")

ESPERA_S = 10.0           # depois de falar tudo, os cartões ficam isso antes de sumir
ESPERA_SO_ESSA_S = 3.0    # "só essa": acabou de ler, a página fecha logo

_controle: Optional["ControleNoticias"] = None


def controle() -> Optional["ControleNoticias"]:
    return _controle


def _nice():
    """Esta thread (só ela) com prioridade baixa: a busca não atrapalha o resto do PC."""
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)
    except (OSError, AttributeError):
        pass


class ControleNoticias(QObject):
    _sinal_mostrar = Signal(list)
    _sinal_frase = Signal(str)
    _sinal_fim_fala = Signal(int)
    _sinal_sumir = Signal()
    _sinal_ler = Signal(list)
    _sinal_so_essa = Signal()
    # "aparecendo", "lendo", "esperando", "tela_cheia", "sumindo", "fechado"
    mudou = Signal(str)

    def __init__(self, preparar: Callable = None, falar: Callable = None,
                 interromper: Callable = None, ilha=None, popup: bool = True, parent=None):
        super().__init__(parent)
        global _controle
        _controle = self
        if preparar is None:
            from hud.noticias.escolha import preparar
        self.preparar_fn = preparar
        self.falar = falar or (lambda frases, fim: fim())
        self.interromper = interromper or (lambda: None)
        self.ilha = ilha
        self.popup = popup
        self.janela = None
        self.tela = None                  # a página de uma notícia em tela cheia
        self.animar = True
        self.noticias: list = []
        self._fila: list = []             # as próximas notícias a ler em tela cheia
        self.modo = ""                    # tela cheia: "uma", "varias", "todas" ou "so_essa"
        self._mostradas_em = 0.0
        self.estado = "fechado"
        self.espera_s = ESPERA_S
        self.espera_so_essa_s = ESPERA_SO_ESSA_S
        self._fala_id = 0
        self._falando = False
        self._frases: dict = {}           # frase -> índice do cartão
        self._prontas = None              # resultado do preparar em segundo plano
        self._thread: Optional[threading.Thread] = None
        self._trava = threading.Lock()
        self._mostrar_quando_pronto = False
        self._espera = QTimer(self)
        self._espera.setSingleShot(True)
        self._espera.timeout.connect(self.sumir)
        self._sinal_mostrar.connect(self._mostrar)
        self._sinal_frase.connect(self._frase_comecou)
        self._sinal_fim_fala.connect(self._fim_fala)
        self._sinal_sumir.connect(self._sumir)
        self._sinal_ler.connect(self._ler)
        self._sinal_so_essa.connect(self._so_essa)

    # ------------------------------------------------------------ qualquer thread
    @property
    def ativo(self) -> bool:
        return self.estado != "fechado"

    def preparar(self):
        """Começa a buscar em segundo plano (se já não estiver buscando)."""
        with self._trava:
            if self._thread is not None and self._thread.is_alive():
                return
            self._prontas = None
            self._thread = threading.Thread(target=self._rodar_preparar, daemon=True,
                                            name="noticias")
            self._thread.start()

    def _rodar_preparar(self):
        _nice()
        try:
            lista = self.preparar_fn() or []
        except Exception:
            log.exception("Não preparei as notícias")
            lista = []
        with self._trava:
            self._prontas = lista
            mostrar, self._mostrar_quando_pronto = self._mostrar_quando_pronto, False
        if mostrar and lista:
            self._sinal_mostrar.emit(list(lista))

    def obter(self, espera: float = 25.0) -> list:
        """As notícias prontas (busca agora se precisar), esperando no máximo `espera` s."""
        self.preparar()
        t = self._thread
        if t is not None:
            t.join(espera)
        with self._trava:
            return list(self._prontas or [])

    def mostrar_quando_pronto(self):
        """Fim da chegada: mostra assim que a busca terminar (já pronta: na hora)."""
        with self._trava:
            pronto = self._prontas is not None and (self._thread is None
                                                     or not self._thread.is_alive())
            lista = list(self._prontas or [])
            if not pronto:
                self._mostrar_quando_pronto = True
        if pronto and lista:
            self._sinal_mostrar.emit(lista)
        elif pronto:
            log.info("Sem notícias para mostrar depois da chegada.")

    def mostrar(self, noticias: list):
        self._sinal_mostrar.emit(list(noticias))

    def frase_comecou(self, frase: str):
        """O núcleo avisa quando o som de uma frase começa a sair (para o destaque)."""
        if self.ativo:
            self._sinal_frase.emit(frase)

    def sumir_agora(self):
        self._sinal_sumir.emit()

    @property
    def em_tela_cheia(self):
        """Índice (0..) da notícia na página grande, ou None."""
        return self.tela.atual if self.tela is not None and not self.tela.fechando else None

    def recentes(self) -> list:
        """As notícias da tela agora, ou as mostradas nos últimos 30 min (para "e a segunda?")."""
        if self.ativo or (self._mostradas_em and time.monotonic() - self._mostradas_em < 1800):
            return list(self.noticias)
        return []

    @property
    def lendo_cartao(self):
        """Índice (0..) do cartão que a voz está lendo agora (cartões pequenos), ou None."""
        if self.janela is not None and self.tela is None:
            return self.janela.alvo
        return None

    def detalhe(self, numero) -> bool:
        """ "Me fala mais dessa": só a notícia `numero` (1 = a primeira) em tela cheia."""
        return self.ler([numero], modo="uma")

    def todas(self, a_partir_de=1) -> bool:
        """ "Fala de todas": da `a_partir_de` até a última, uma por uma, sozinho."""
        try:
            k = max(1, int(a_partir_de or 1))
        except (TypeError, ValueError):
            k = 1
        return self.ler(list(range(k, len(self.recentes()) + 1)), modo="todas")

    def so_essa(self) -> bool:
        """ "Só essa": esquece a fila, termina a notícia da página e fecha logo depois."""
        if self.em_tela_cheia is None:
            return False
        self._sinal_so_essa.emit()
        return True

    def ler(self, numeros: list, modo: str = "") -> bool:
        """Abre em tela cheia e lê as notícias `numeros` (1 = a primeira), uma depois da outra."""
        lista = self.recentes()
        indices = []
        for x in numeros or []:
            try:
                i = int(x) - 1
            except (TypeError, ValueError):
                continue
            if 0 <= i < len(lista) and i not in indices:
                indices.append(i)
        if not indices:
            return False
        self._sinal_ler.emit([modo or ("uma" if len(indices) == 1 else "varias")] + indices)
        return True

    def contexto(self) -> str:
        """Para o Haiku entender "fala mais da segunda" enquanto os cartões estão na tela."""
        lista = self.recentes()
        if not lista:
            return ""
        linhas = ["Notícias na tela agora (cartões em ordem; o usuário pode pedir mais de uma):"
                  if self.ativo else "Notícias que o Atlas mostrou há pouco (já saíram da tela):"]
        from config import ajustes
        cidade = ajustes.NOTICIAS_LOCAL or "a cidade da pessoa"
        for i, n in enumerate(self.noticias, 1):
            local = (f" [notícia local: de {cidade} ou da região]"
                     if getattr(n, "tipo", "") == "local" else "")
            linhas.append(f"{i}. {n.manchete or n.titulo} ({n.fonte}){local}. Resumo: {n.longo}")
        linhas.append("Se ele pedir mais de uma pelo assunto ou lugar (\"a da minha cidade\", \"a do chip\"), "
                      "escolha a que mais combina e chame ler_noticia; não diga que não achou.")
        atual = self.em_tela_cheia
        if atual is not None:
            linhas.append(f"Em tela cheia agora: a {atual + 1}."
                          + (f" Depois vêm: {', '.join(str(k + 1) for k in self._fila)}."
                             if self._fila else "")
                          + (f" \"E a outra?\" / \"a próxima\" = a {atual + 2}."
                             if atual + 1 < len(lista) else " É a última."))
        elif self.lendo_cartao is not None:
            linhas.append(f"O Atlas está lendo agora o cartão {self.lendo_cartao + 1} "
                          "(\"essa\" / \"dessa\" = ela).")
        return "\n".join(linhas)

    # ------------------------------------------------------------ thread da tela
    def _mudar(self, estado: str):
        if estado != self.estado:
            log.info("notícias: %s → %s", self.estado, estado)
            self.estado = estado
            self.mudou.emit(estado)

    @Slot(list)
    def _mostrar(self, noticias):
        if not noticias:
            return
        if self.janela is not None:
            self._fechar_janela()
        from hud.noticias.janela import JanelaNoticias
        ilha = self.ilha
        if ilha is None:
            try:
                from hud.ilha.janela import ilha_atual
                ilha = ilha_atual()
            except Exception:
                ilha = None
        if self.tela is not None:
            self._fechar_tela()
        self._fila = []
        self.noticias = list(noticias)
        self._mostradas_em = time.monotonic()
        self._indexar()
        j = JanelaNoticias(self.noticias, ilha=ilha, popup=self.popup)
        j.formada.connect(self._formada)
        j.clicou.connect(self._clicou)
        j.fora.connect(self._sumir)
        j.sumiu.connect(self._sumiu)
        self.janela = j
        self._mudar("aparecendo")
        j.mostrar()

    def _indexar(self):
        self._frases = {}
        for i, n in enumerate(self.noticias):
            self._frases[n.curto] = i
            for frase in _partir(n.longo):
                self._frases.setdefault(frase, i)

    # ------------------------------------------------------------ tela cheia
    def _ilha(self):
        if self.ilha is not None:
            return self.ilha
        try:
            from hud.ilha.janela import ilha_atual
            return ilha_atual()
        except Exception:
            return None

    def _rosto_global(self):
        ilha = self._ilha()
        try:
            if ilha is not None and ilha.isVisible():
                from PySide6.QtCore import QRectF
                return ilha._area_rosto().translated(QRectF(ilha.geometry()).topLeft())
        except (RuntimeError, AttributeError):
            pass
        return None

    @Slot(list)
    def _ler(self, pedido):
        modo, indices = (pedido[0], pedido[1:]) if pedido and isinstance(pedido[0], str) \
            else (self.modo or "uma", list(pedido))
        if not indices:
            return
        if not self.noticias or max(indices) >= len(self.noticias):
            return
        self._espera.stop()
        self.modo = modo
        self._fila = list(indices[1:])
        primeira = indices[0]
        if self.tela is None or self.tela.fechando:
            if self.tela is not None:
                self._fechar_tela()
            de = None
            if self.janela is not None:
                r = self.janela.cena.cartoes[primeira]
                de = r.translated(self.janela.origem)
            de = de or self._rosto_global()
            ilha = self._ilha()
            tela = None
            try:
                tela = ilha.screen().geometry() if ilha is not None else None
            except (RuntimeError, AttributeError):
                tela = None
            if self.janela is not None:
                self._fechar_janela()          # o cartão vira a página
            from hud.noticias.tela_cheia import TelaNoticia
            t = TelaNoticia(self.noticias, tela=tela, animar=self.animar)
            t.fora.connect(self._sumir)
            t.passar.connect(self._passar)
            t.sumiu.connect(self._sumiu)
            self.tela = t
            self._mudar("tela_cheia")
            t.abrir(primeira, de, self._rosto_global())
        else:
            self.tela.ir_para(primeira)
            self._mudar("tela_cheia")
        self._mostrar_fila()
        self._ler_atual()

    def _mostrar_fila(self):
        """A etiqueta da página: "Todas · 2 de 3" enquanto passa sozinha."""
        if self.tela is None:
            return
        if self.modo == "todas" or self._fila:
            total = self.tela.atual + 1 + len(self._fila)
            self.tela.mostrar_fila(self.tela.atual + 1, total)
        else:
            self.tela.mostrar_fila(None, None)

    @Slot()
    def _so_essa(self):
        if self.tela is None or self.tela.fechando:
            return
        self.modo = "so_essa"
        self._fila = []
        self._mostrar_fila()
        if not self._falando:                    # já acabou de ler: fecha logo
            self._espera.start(int(self.espera_so_essa_s * 1000))

    def _ler_atual(self):
        n = self.noticias[self.tela.atual]
        log.info("Tela cheia: notícia %d: %s", self.tela.atual + 1, n.manchete)
        self._dizer(_partir(n.longo) or [n.curto])

    @Slot(int)
    def _passar(self, d):
        if self.tela is None or self.tela.fechando:
            return
        i = self.tela.atual + d
        if 0 <= i < len(self.noticias):
            self._ler(["uma", i])

    def _fechar_tela(self):
        t, self.tela = self.tela, None
        if t is None:
            return
        for sinal in (t.fora, t.passar, t.sumiu):
            try:
                sinal.disconnect()
            except (RuntimeError, TypeError):
                pass
        t.hide()
        t.deleteLater()

    def _formada(self):
        if self.janela is None:
            return
        self._mudar("lendo")
        self._dizer([n.curto for n in self.noticias if n.curto])

    def _dizer(self, frases: list):
        self._espera.stop()
        if self._falando:
            self.interromper()
        self._fala_id += 1
        meu = self._fala_id
        self._falando = True
        if frases and self.tela is not None:
            self.tela.destacar_frase(frases[0])
        elif frases:
            i = self._frases.get(frases[0])
            if self.janela is not None and i is not None:
                self.janela.destacar(i)          # já destaca: a voz demora um tiquinho

        def fim(meu=meu):
            self._sinal_fim_fala.emit(meu)
        try:
            self.falar(list(frases), fim)
        except Exception:
            log.exception("Não consegui falar as notícias")
            fim()

    @Slot(str)
    def _frase_comecou(self, frase):
        i = self._frases.get(frase)
        if i is None:                            # a voz juntou ou cortou a frase diferente
            for f, k in self._frases.items():
                if f and (f in frase or frase in f):
                    i = k
                    break
        if self.tela is not None:
            if i == self.tela.atual:
                self.tela.destacar_frase(frase)
        elif i is not None and self.janela is not None:
            self.janela.destacar(i)

    @Slot(int)
    def _fim_fala(self, qual):
        if qual != self._fala_id:
            return                               # uma fala que foi cortada por outra
        self._falando = False
        if self.estado in ("sumindo", "fechado"):
            return
        if self.tela is not None:
            self.tela.destacar_frase(None)
            if self._fila:                       # "de todas": a próxima
                self._ler([self.modo] + self._fila)
            else:
                espera = self.espera_so_essa_s if self.modo == "so_essa" else self.espera_s
                self._espera.start(int(espera * 1000))
            return
        if self.janela is None:
            return
        self.janela.destacar(None)
        self._mudar("esperando")
        self._espera.start(int(self.espera_s * 1000))

    @Slot(int)
    def _clicou(self, i):
        if self.janela is None or not (0 <= i < len(self.noticias)):
            return
        n = self.noticias[i]
        log.info("Clicou na notícia %d: %s", i + 1, n.manchete)
        self._mudar("lendo")
        self.janela.destacar(i)
        self._dizer(_partir(n.longo) or [n.curto])

    def sumir(self):
        self._sumir()

    @Slot()
    def _sumir(self):
        self._espera.stop()
        self._fila = []
        self.modo = ""
        if self.estado in ("sumindo", "fechado") or (self.janela is None and self.tela is None):
            return
        if self._falando:
            self._fala_id += 1                   # o fim da fala cortada não vale mais
            self._falando = False
            self.interromper()
        self._mudar("sumindo")
        if self.tela is not None:
            self.tela.recolher()
            return
        self.janela.destacar(None)
        self.janela.recolher()

    @Slot()
    def _sumiu(self):
        self._fechar_janela()
        self._fechar_tela()
        self._mudar("fechado")

    def _fechar_janela(self):
        j, self.janela = self.janela, None
        if j is None:
            return
        for sinal in (j.formada, j.clicou, j.fora, j.sumiu):
            try:
                sinal.disconnect()
            except (RuntimeError, TypeError):
                pass
        j.hide()
        j.deleteLater()


def _partir(texto: str) -> list:
    """O resumo maior em frases (a voz começa a falar antes e o destaque acha cada uma)."""
    import re
    return [f.strip() for f in re.split(r"(?<=[.!?])\s+", texto or "") if f.strip()]
