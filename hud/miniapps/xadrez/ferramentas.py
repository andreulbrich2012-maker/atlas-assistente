"""Ferramentas do xadrez para o Haiku (todas LIVRE) + ControleXadrez.

O Qt só mexe em janelas na thread da tela. Por isso o núcleo cria UM ControleXadrez na
thread principal (depois do QApplication); as ferramentas, que rodam na thread do executor,
chamam os métodos dele. Esses métodos fazem as contas na thread de quem chamou e só pedem
para a tela abrir/fechar/redesenhar por sinais (o Qt entrega na thread da tela).

Ligar no núcleo:
    from hud.miniapps.xadrez.ferramentas import ControleXadrez, FERRAMENTAS as F_XADREZ
    xadrez = ControleXadrez()                 # na thread principal, depois do QApplication
    xadrez.fala.connect(lambda falas: falar(falas))   # FalaAoVivo (lances do mouse)
    xadrez.comentarista = haiku.comentar_xadrez        # comentário dos lances interessantes
    ferramentas += F_XADREZ

Lance com o mouse (o caminho de quase toda partida), em paralelo:
    clique ─┬─ análise do lance (quase pronta: o Atlas analisa enquanto o usuário pensa)
            │    └─ comentário: frase local (banal) ou Haiku com limite de TEMPO_HAIKU
            │         └─ FalaAoVivo: a voz começa a falar este comentário na hora
            └─ o Atlas escolhe o lance dele (motor) e espera só o resto da PAUSA_PENSAR
                 └─ animação do bonequinho + às vezes uma frase com a intenção dele
"""
from __future__ import annotations

import logging
import queue
import random
import threading
import time
from typing import Callable, Optional

import chess
from PySide6.QtCore import QObject, Signal, Slot

from executor.contrato import Ferramenta, Nivel, Resultado
from hud.miniapps.xadrez.comentario import (NOME_CLASSE, frase_local, intencao_atlas,
                                            pedido_haiku, tem_notacao)
from hud.miniapps.xadrez.motor import NOME_PECA, Jogada, Partida, nivel_valido

log = logging.getLogger("atlas.xadrez")

_controle: Optional["ControleXadrez"] = None

# Pausa de "pensando" antes do lance do Atlas (s), contada do clique do usuário e já com o
# tempo do motor e da análise dentro. Era 1,0–2,0 s; agora é só um respiro para não
# parecer robô (no difícil ele "pensa" um pouco mais).
PAUSA_PENSAR = {"facil": (0.5, 0.8), "medio": (0.6, 0.9), "dificil": (0.7, 1.1)}
TEMPO_HAIKU = 1.8          # s: se o Haiku não comentou até aqui, vale a frase pronta
ESPERA_ANIMACAO = 5.0      # s no máximo esperando a animação acabar para pré-analisar


class FalaAoVivo:
    """Frases que vão ficando prontas: o comentário do lance do usuário sai logo, a frase do
    Atlas sobre o lance dele chega depois. A voz itera (um consumidor só) enquanto o
    controle ainda produz. `ao_abrir(self)` é chamado uma vez, na primeira frase ou em
    abrir(); se nada for dito, nunca é chamado (o Atlas fica quieto)."""

    ESPERA_MAXIMA = 15.0

    def __init__(self, ao_abrir: Optional[Callable] = None):
        self.frases: list[str] = []
        self.enchimento = False       # True: a voz pode dizer um "hmm" enquanto o Haiku pensa
        self._fila: queue.Queue = queue.Queue()
        self._ao_abrir = ao_abrir
        self._aberta = False
        self._trava = threading.Lock()

    def abrir(self, enchimento: bool = False):
        with self._trava:
            if self._aberta:
                return
            self._aberta = True
            self.enchimento = enchimento
        if self._ao_abrir is not None:
            self._ao_abrir(self)

    def por(self, frase: str):
        frase = (frase or "").strip()
        if not frase:
            return
        self.frases.append(frase)
        self._fila.put(frase)
        self.abrir()

    def fechar(self):
        self._fila.put(None)

    @property
    def aberta(self) -> bool:
        return self._aberta

    def __iter__(self):
        while True:
            try:
                frase = self._fila.get(timeout=self.ESPERA_MAXIMA)
            except queue.Empty:
                return
            if frase is None:
                return
            yield frase

    @property
    def texto(self) -> str:
        return " ".join(self.frases)

    def __str__(self):
        return self.texto


def pausa_pensar(nivel: str, sorteio: Optional[random.Random] = None) -> float:
    baixo, alto = PAUSA_PENSAR.get(nivel, PAUSA_PENSAR["medio"])
    return (sorteio or random).uniform(baixo, alto)


def _retrato(p: Partida) -> dict:
    from hud.miniapps.xadrez.janela import retrato_da_partida
    return retrato_da_partida(p)


class ControleXadrez(QObject):
    fala = Signal(object)              # FalaAoVivo do lance feito com o mouse
    _sinal_mostrar = Signal(object)    # retrato da partida tirado na hora (ou None)
    _sinal_esconder = Signal()

    def __init__(self, usar_stockfish: bool = True, parent=None):
        super().__init__(parent)
        global _controle
        _controle = self
        self.usar_stockfish = usar_stockfish
        self.partida: Optional[Partida] = None
        self.janela = None
        self._mensagem = ""
        self._vez = threading.Lock()   # um lance de cada vez (voz e mouse não se atropelam)
        self.dormir = time.sleep       # o teste troca para não esperar a pausa de verdade
        self.relogio = time.monotonic
        self.comentarista: Optional[Callable[[str], str]] = None   # Haiku (o núcleo liga)
        self.tempo_haiku = TEMPO_HAIKU
        self.rng = random.Random()
        self.recentes: list[str] = []  # o que ele falou há pouco (para não repetir)
        self.ultima_analise = ""       # para o Haiku explicar se o usuário perguntar
        self.tempos: dict = {}         # tempos do último lance (log e teste)
        self.ao_abrir: list[Callable] = []   # ex.: a voz prepara as frases curtas
        self._sinal_mostrar.connect(self._mostrar)
        self._sinal_esconder.connect(self._esconder)

    # ------------------------------------------------------------ thread da tela
    @Slot(object)
    def _mostrar(self, retrato=None):
        from hud.miniapps.xadrez.janela import JanelaXadrez
        grande = getattr(self, "grande", False)
        if self.janela is not None and getattr(self.janela, "grande", False) != grande:
            self._esconder()                  # trocou de jeito (canto <-> festa): refaz a janela
        if self.janela is None:
            self.janela = JanelaXadrez(casa=JanelaXadrez.casa_para_tela() if grande else 56)
            self.janela.grande = grande
            self.janela.lance_mouse.connect(self._ao_lance_mouse)
            self.janela.pediu_fechar.connect(lambda: threading.Thread(
                target=self.fechar, daemon=True).start())
            if grande:
                self.janela.posicionar_no_meio()
            else:
                self.janela.posicionar_no_canto()
        if self.partida is not None:
            self.janela.definir_partida(self.partida, retrato)
        self.janela.mostrar_mensagem(self._mensagem)
        self.janela.show()

    @Slot()
    def _esconder(self):
        if self.janela is not None:
            self.janela.hide()
            self.janela.deleteLater()     # fechado não gasta nada
            self.janela = None

    @Slot(str)
    def _ao_lance_mouse(self, uci: str):
        if self.janela is not None:
            self.janela.definir_pensando(True)
        threading.Thread(target=self._lance_mouse, args=(uci,), daemon=True).start()

    def _emitir_fala(self, falas: "FalaAoVivo"):
        self.fala.emit(falas)

    def _lance_mouse(self, uci: str):
        falas = FalaAoVivo(ao_abrir=lambda f: self._emitir_fala(f))
        try:
            r = self._lance(uci, falas)
            if not r.ok:
                falas.por(r.mensagem)
        except Exception:
            log.exception("Erro no lance do mouse")
        finally:
            falas.fechar()

    # ------------------------------------------------------------ qualquer thread
    def contexto(self) -> str:
        """Para o prompt do Haiku: a partida aberta agora (vazio se não tem tabuleiro)."""
        p = self.partida
        if p is None or self.janela is None:
            return ""
        b = p.board
        try:
            ultimos = b.move_stack[-12:]
            inicio = b.copy()
            for _ in ultimos:
                inicio.pop()
            lances = inicio.variation_san(ultimos)
        except Exception:
            lances = ""
        cor = "brancas" if p.cor_humano else "pretas"
        vez = "do usuário" if p.vez_do_humano else "sua (do Atlas)"
        texto = (f"Xadrez: o tabuleiro está aberto. O usuário joga de {cor}, nível {p.nivel}. "
                 "Ele pode jogar CLICANDO nas peças com o mouse ou falando o lance: os lances "
                 "do mouse entram sozinhos e você já comenta e joga sem ele pedir. "
                 "Não peça para ele falar o lance se ele já jogou no tabuleiro. Ao comentar a "
                 "partida, fale como um amigo jogando junto: curto, elogie lance bom, explique "
                 "o porquê do erro em palavras simples, zoe de leve; não dite casas nem "
                 "notação (ele vê o tabuleiro), a não ser que ele pergunte. Enquanto o "
                 "tabuleiro está aberto você ouve tudo sem ele chamar \"Atlas\": converse "
                 "naturalmente sobre a partida e outras coisas, mas se a fala claramente não "
                 "for com você (ele falando com outra pessoa, TV, barulho), responda só a "
                 "etiqueta [neutro] e mais nada, para ficar quieto.")
        if p.terminou:
            texto += " A partida terminou: " + p.frase_estado()
        else:
            texto += f" Vez {vez}. Últimos lances: {lances or 'nenhum ainda'}. FEN: {b.fen()}"
        if self.ultima_analise:
            texto += " " + self.ultima_analise
        return texto

    def _redesenhar(self, mensagem: Optional[str] = None, pensando: Optional[bool] = None):
        if mensagem is not None:
            self._mensagem = mensagem       # a janela pode ainda não existir (abre pelo sinal)
        j = self.janela
        if j is None:
            return
        if pensando is not None:
            j.pensar(pensando)
        if mensagem is not None:
            j.mostrar_mensagem(mensagem)
        if self.partida is not None:
            j.atualizar(_retrato(self.partida))   # foto tirada aqui, na ordem dos lances
        else:
            j.atualizar()

    def _atlas_joga(self, p: Partida, inicio: Optional[float] = None,
                    pausar: bool = True) -> Jogada:
        """O Atlas pensa (com um respiro), joga e pede a animação do bonequinho.

        Chamado com self._vez seguro. `inicio` = hora do clique do usuário: a pausa conta dali
        (o motor e a análise já correram junto). A partida já fica com o lance feito; a tela
        recebe a posição de antes + o lance + a de depois, e mostra a nova só no fim da
        animação. Não espera a animação: a fala sai junto com ela.
        """
        antes = _retrato(p)["board"]
        inicio = self.relogio() if inicio is None else inicio
        r = p.jogar_atlas()
        if not r.ok:
            return r
        if pausar:
            falta = pausa_pensar(p.nivel, self.rng) - (self.relogio() - inicio)
            if falta > 0:
                self.dormir(falta)
        self.tempos["atlas"] = self.relogio() - inicio
        j = self.janela
        if j is not None:
            j.animar_lance(antes, r.uci, _retrato(p))
        self._preanalisar(p)
        return r

    # ------------------------------------------------------------ análise e comentário
    def _preanalisar(self, p: Partida):
        """Enquanto o usuário pensa, o Atlas já analisa a posição (depois da animação, para
        não disputar a CPU com o bonequinho). Assim o comentário do próximo lance sai na hora."""
        def fazer():
            fim = time.monotonic() + ESPERA_ANIMACAO
            while (self.janela is not None and getattr(self.janela, "animando", False)
                   and time.monotonic() < fim):
                time.sleep(0.1)
            with p.trava:
                if p.terminou or not p.vez_do_humano or self.partida is not p:
                    return
                board = p.board.copy()
            p.analisador.preparar(board)
        threading.Thread(target=fazer, daemon=True, name="xadrez-analise").start()

    def _lembrar(self, frase: str):
        if frase:
            self.recentes = (self.recentes + [frase])[-8:]

    def _haiku(self, pedido: str) -> Optional[str]:
        """Pede o comentário ao Haiku, mas só espera self.tempo_haiku: atrasou, perdeu a vez."""
        if self.comentarista is None:
            return None
        caixa = {}

        def pedir():
            try:
                caixa["texto"] = self.comentarista(pedido)
            except Exception as e:
                caixa["erro"] = e
        t = threading.Thread(target=pedir, daemon=True, name="xadrez-haiku")
        t.start()
        t.join(self.tempo_haiku)
        if "erro" in caixa:
            log.warning("Haiku não comentou o lance: %s", caixa["erro"])
        elif t.is_alive():
            log.info("Haiku demorou mais de %.1f s; vai a frase pronta", self.tempo_haiku)
        texto = (caixa.get("texto") or "").strip()
        if not texto or tem_notacao(texto, casas_toleradas=1):
            return None
        return texto

    def _comentar(self, analise, falas: Optional[FalaAoVivo]) -> str:
        """Comentário do lance do usuário: frase pronta se for banal, Haiku se for interessante."""
        local = frase_local(analise, self.rng, self.recentes)
        if falas is None:
            return local
        texto = local
        fonte = "local" if local else "quieto"
        if analise.interessante and self.comentarista is not None:
            falas.abrir(enchimento=True)        # a voz já começa (e diz um "hmm" se precisar)
            vindo = self._haiku(pedido_haiku(analise, self.recentes))
            if vindo:
                texto, fonte = vindo, "haiku"
        self.tempos["fonte"] = fonte
        self._lembrar(texto)
        falas.por(texto)
        return texto

    def _resumo(self, analise, r: Optional[Jogada]) -> str:
        if analise is None:
            return ""
        partes = [f"Último lance do usuário: {analise.falado} ({NOME_CLASSE[analise.classe]})"]
        if analise.melhor_falado and analise.classe not in ("otimo", "brilhante"):
            partes.append(f"o melhor era {analise.melhor_falado}")
        if analise.deixou is not None and analise.classe in ("erro", "capivarada", "impreciso"):
            partes.append(f"ele deixou {NOME_PECA[analise.deixou]} sem defesa")
        if r is not None and r.ok:
            partes.append(f"sua resposta (Atlas): {r.falado}")
        return "; ".join(partes) + "."

    def _lance(self, lance: str, falas: Optional[FalaAoVivo] = None) -> Resultado:
        """Lance do usuário + resposta do Atlas. falas=None é o caminho da voz (o Haiku
        recebe o resumo e comenta); com falas é o do mouse (o comentário sai na hora)."""
        p = self.partida
        if p is None:
            return Resultado(False, "Não tem partida aberta. Pede para abrir o xadrez.")
        with self._vez:
            t0 = self.relogio()
            self.tempos = {}
            j = p.jogar_humano(lance)
            if not j.ok:
                self._redesenhar(j.mensagem, pensando=False)
                return Resultado(False, j.mensagem, dados=p.estado())
            mv = chess.Move.from_uci(j.uci)
            fim = bool(j.dados.get("fim"))
            self._redesenhar(None, pensando=not fim)

            # o Atlas já pensa no lance dele enquanto o comentário é feito
            atlas: dict = {}
            fio = None
            if not fim:
                def responder():
                    try:
                        atlas["r"] = self._atlas_joga(p, t0, pausar=falas is not None)
                    except Exception:
                        log.exception("Erro no lance do Atlas")
                fio = threading.Thread(target=responder, daemon=True, name="xadrez-atlas")
                fio.start()

            analise = None
            try:
                analise = p.analisar(j.antes, mv)
            except Exception:
                log.exception("Erro na análise do lance")
            self.tempos["analise"] = self.relogio() - t0
            comentario = ""
            if analise is not None:
                comentario = self._comentar(analise, falas)
            elif falas is not None:
                comentario = j.comentario
                falas.por(comentario)
            self.tempos["comentario"] = self.relogio() - t0

            if fio is not None:
                fio.join()
            r = atlas.get("r")
            linha = ""
            if r is not None and r.ok and r.antes is not None:
                mv_atlas = chess.Move.from_uci(r.uci)
                presente = (analise is not None and analise.deixou is not None
                            and r.antes.piece_type_at(mv_atlas.to_square) == analise.deixou)
                linha = intencao_atlas(r.antes, mv_atlas, self.rng, self.recentes,
                                       presente=presente)
                self._lembrar(linha)
            final = p.frase_estado() if p.terminou else ""
            if falas is not None:
                falas.por(linha)
                falas.por(final)
            self.ultima_analise = self._resumo(analise, r)

            falado = " ".join(x for x in (comentario, linha, final) if x)
            tela = falado or (f"Eu joguei {r.falado}." if r is not None and r.ok else "")
            self._redesenhar(tela, pensando=False)
            _contar_fim(p)
            log.info("Xadrez: %s (%s) | análise %.2f s, comentário %.2f s [%s], Atlas %.2f s",
                     j.falado, analise.classe if analise else "?",
                     self.tempos.get("analise", 0), self.tempos.get("comentario", 0),
                     self.tempos.get("fonte", "-"), self.tempos.get("atlas", 0))
            return Resultado(True, self._mensagem_voz(j, analise, r, comentario, linha, final),
                             dados=p.estado(), verificado=True)

    def _mensagem_voz(self, j: Jogada, analise, r: Optional[Jogada], comentario: str,
                      linha: str, final: str) -> str:
        """O que volta para o Haiku quando o usuário FALA o lance (aí é ele quem comenta)."""
        partes = [f"Feito: o usuário jogou {j.falado}."]
        if analise is not None:
            partes.append("Análise: " + pedido_haiku(analise))
        if r is not None and r.ok:
            partes.append(f"Você (Atlas) respondeu {r.falado}."
                          + (f" Sua intenção: {linha}" if linha else ""))
        if final:
            partes.append(final)
        partes.append("Comente como amigo em 1 frase curta (o lance dele e, se valer, o seu), "
                      "sem ditar casas nem notação: ele vê o tabuleiro."
                      + (f" Ideia: {comentario}" if comentario else ""))
        return " ".join(partes)

    def abrir(self, cor: str = "brancas", nivel: str = "medio", continuar: bool = False,
              grande: bool = False) -> Resultado:
        self.grande = grande       # modo festa: tabuleiro grande no meio do monitor da direita
        with self._vez:
            if self.partida is not None:
                self._salvar_e_soltar()
            p = Partida.carregar(usar_stockfish=self.usar_stockfish) if continuar else None
            retomou = p is not None and not p.terminou
            if not retomou:
                p = Partida(cor, nivel, usar_stockfish=self.usar_stockfish)
            elif nivel:
                p.mudar_nivel(nivel)
            self.partida = p
            if not retomou:
                _amizade("xadrez_comecou")
            self._sinal_mostrar.emit(_retrato(p))
            for funcao in self.ao_abrir:
                try:
                    funcao()
                except Exception:
                    log.exception("ao_abrir do xadrez")
            cor_txt = "brancas" if p.cor_humano else "pretas"
            msg = ("Voltei para a partida de antes. " if retomou else
                   f"Tabuleiro aberto. Você joga de {cor_txt}. ")
            if not p.vez_do_humano and not p.terminou:
                self._redesenhar(pensando=True)
                j = self._atlas_joga(p)
                msg += j.mensagem
            else:
                msg += p.frase_estado()
                self._preanalisar(p)
            self._redesenhar(msg, pensando=False)
            return Resultado(True, msg, dados=p.estado(), verificado=True)

    def jogar(self, lance: str) -> Resultado:
        """Lance FALADO (ferramenta do Haiku): sem pausa de pensar, o Haiku já demora."""
        return self._lance(lance, falas=None)

    def desfazer(self) -> Resultado:
        p = self.partida
        if p is None:
            return Resultado(False, "Não tem partida aberta.")
        with self._vez:
            j = p.desfazer()
            if j.ok and not p.vez_do_humano:
                self._redesenhar(pensando=True)
                r = self._atlas_joga(p)
                j.mensagem += " " + r.mensagem
            self._redesenhar(j.mensagem, pensando=False)
            return Resultado(j.ok, j.mensagem, dados=p.estado(), verificado=j.ok)

    def dica(self) -> Resultado:
        p = self.partida
        if p is None:
            return Resultado(False, "Não tem partida aberta.")
        with self._vez:
            j = p.dica()
            if j.ok:
                self._redesenhar("Dica: " + j.falado)
            return Resultado(j.ok, j.mensagem, dados={"lance": j.san} if j.ok else None)

    def abandonar(self) -> Resultado:
        p = self.partida
        if p is None:
            return Resultado(False, "Não tem partida aberta.")
        with self._vez:
            j = p.abandonar()
            self._redesenhar(j.mensagem)
            return Resultado(j.ok, j.mensagem, dados=p.estado(), verificado=j.ok)

    def fechar(self) -> Resultado:
        with self._vez:
            if self.partida is None and self.janela is None:
                return Resultado(True, "O xadrez já estava fechado.")
            caminho = self._salvar_e_soltar()
            self._sinal_esconder.emit()
            msg = "Fechei o xadrez. Guardei a partida para continuar depois." if caminho else "Fechei o xadrez."
            return Resultado(True, msg, dados={"pgn": str(caminho) if caminho else None}, verificado=True)

    def _salvar_e_soltar(self):
        p, self.partida = self.partida, None
        if p is None:
            return None
        caminho = None
        try:
            if p.board.move_stack:
                caminho = p.salvar()
        finally:
            p.fechar()            # fecha o Stockfish: zero CPU fora da partida
        return caminho


# ---------------------------------------------------------------- amizade

def _amizade(tipo: str, detalhe: str = ""):
    from amizade import amizade                 # não faz nada se a amizade não estiver ligada
    amizade.avisar(tipo, detalhe=detalhe)


def _contar_fim(p: Partida):
    """Partida terminada (sem abandono) conta uma vez só para a amizade."""
    if not p.terminou or getattr(p, "_amizade_fim", False):
        return
    p._amizade_fim = True
    e = p.estado()
    if e["motivo"] == "abandono":
        return
    _amizade("xadrez_terminou", {"humano": "vitória", "atlas": "derrota"}.get(e["vencedor"], "empate"))


# ---------------------------------------------------------------- ferramentas

def _sem_tela() -> Resultado:
    return Resultado(False, "A tela do xadrez não está ligada.")


def abrir_xadrez(cor: str = "brancas", nivel: str = "medio", continuar: bool = False,
                 grande: bool = False) -> Resultado:
    return (_controle.abrir(cor, nivel_valido(nivel), bool(continuar), grande=grande)
            if _controle else _sem_tela())


def jogar_lance(lance: str) -> Resultado:
    return _controle.jogar(lance) if _controle else _sem_tela()


def desfazer_lance() -> Resultado:
    return _controle.desfazer() if _controle else _sem_tela()


def dica() -> Resultado:
    return _controle.dica() if _controle else _sem_tela()


def abandonar_partida() -> Resultado:
    return _controle.abandonar() if _controle else _sem_tela()


def mudar_nivel_xadrez(nivel: str) -> Resultado:
    if not _controle or _controle.partida is None:
        return Resultado(False, "Não tem partida de xadrez aberta.")
    _controle.partida.mudar_nivel(nivel_valido(nivel))
    nomes = {"facil": "fácil", "medio": "médio", "dificil": "difícil"}
    return Resultado(True, f"Agora estou jogando no nível {nomes[_controle.partida.nivel]}.", verificado=True)


def fechar_xadrez() -> Resultado:
    return _controle.fechar() if _controle else _sem_tela()


FERRAMENTAS = [
    Ferramenta(
        nome="mudar_nivel_xadrez",
        descricao="Muda a força do Atlas no meio da partida de xadrez. Use quando o usuário pedir "
                  "para pegar leve (facil) ou jogar sério (dificil).",
        parametros={"type": "object", "properties": {
            "nivel": {"type": "string", "enum": ["facil", "medio", "dificil"]},
        }, "required": ["nivel"]},
        nivel=Nivel.LIVRE, funcao=mudar_nivel_xadrez, tags=["xadrez"]),
    Ferramenta(
        nome="abrir_xadrez",
        descricao="Abre o tabuleiro de xadrez na tela para o usuário jogar contra o Atlas "
                  "(por voz ou mouse). Use quando ele pedir para jogar xadrez.",
        parametros={"type": "object", "properties": {
            "cor": {"type": "string", "enum": ["brancas", "pretas"],
                    "description": "Cor das peças do usuário. Padrão: brancas."},
            "nivel": {"type": "string", "enum": ["facil", "medio", "dificil"],
                      "description": "Força do Atlas. Padrão: medio."},
            "continuar": {"type": "boolean",
                          "description": "true se ele pedir para continuar a partida anterior."},
        }, "required": []},
        nivel=Nivel.LIVRE, funcao=abrir_xadrez, tempo_maximo=20.0, tags=["xadrez", "jogo"]),
    Ferramenta(
        nome="jogar_lance",
        descricao="Faz o lance que o usuário FALOU e o Atlas responde com o dele (lances feitos com o mouse no tabuleiro já entram sozinhos: não use para eles). Aceita "
                  "português ('cavalo f3', 'peão come d5', 'roque pequeno') ou notação ('Nf3', 'e2e4').",
        parametros={"type": "object", "properties": {
            "lance": {"type": "string", "description": "O lance como o usuário falou, ex.: 'bispo c4'."},
        }, "required": ["lance"]},
        nivel=Nivel.LIVRE, funcao=jogar_lance, tempo_maximo=20.0, tags=["xadrez"]),
    Ferramenta(
        nome="desfazer_lance",
        descricao="Volta o último lance do usuário (e a resposta do Atlas).",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=desfazer_lance, tempo_maximo=20.0, tags=["xadrez"]),
    Ferramenta(
        nome="dica",
        descricao="Sugere um bom lance para o usuário no xadrez.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=dica, tempo_maximo=15.0, tags=["xadrez"]),
    Ferramenta(
        nome="abandonar_partida",
        descricao="O usuário desiste da partida de xadrez atual.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=abandonar_partida, tags=["xadrez"]),
    Ferramenta(
        nome="fechar_xadrez",
        descricao="Fecha o tabuleiro de xadrez (a partida fica salva para continuar depois).",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=fechar_xadrez, tags=["xadrez"]),
]
