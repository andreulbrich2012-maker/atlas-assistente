"""Modo festa: ControleFesta + ferramentas do Haiku (todas LIVRE).

"modo festa" / "bora jogar" / "vamos jogar"  -> abrir_modo_festa
    1. liga o modo conversa do mapinha (ControleModos.entrar("conversa", lado="esquerdo"), o
       mesmo do "vamos conversar": ouve sem "Atlas") — o mapinha SEMPRE no monitor da esquerda;
    2. a tela de joguinhos SEMPRE no monitor da direita (ordem pela posição x real das telas;
       cada uma ocupa o monitor inteiro menos a barra do GNOME; com um monitor só, por cima).
Escolher: clicando no card ou falando (escolher_jogo). Sair: "acabou a festa", "chega de jogo",
despedida (o núcleo chama e_saida/sair) ou fechando o mapinha (o modo conversa saiu).

Threads (como no xadrez): o controle nasce na thread da tela; as ferramentas rodam na do
executor; os cliques chegam na da tela. Tudo que mexe no jogo passa por self.trava. O lance do
Atlas roda num laço em thread própria: copia o jogo, pensa FORA da trava (IA local, nunca o
Haiku), espera a pausinha (0,5 a 1,5 s) e só aplica se nada mudou. Cada lance novo do usuário
troca a "geração" e o laço velho morre sozinho.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal, Slot

from executor.contrato import Ferramenta, Nivel, Resultado
from hud.miniapps.festa import catalogo
from hud.miniapps.festa.base import ATLAS, Invalido
from hud.miniapps.festa.frases import Comentarista
from hud.miniapps.festa.ia import NOME_NIVEL, nivel_valido

log = logging.getLogger("atlas.festa")

_controle: Optional["ControleFesta"] = None

SAIDA = re.compile(r"\b(acabou a festa|fim da festa|chega de (jogo|jogos|jogar|festa)|"
                   r"para(r)? de jogar|sai(r)? do modo festa|desliga o modo festa|"
                   r"encerra(r)? a festa|cansei de jogar|acabou o jogo por hoje)\b", re.I)

NOTA = (
    "## Modo festa (ativo)\n"
    "O usuário está jogando joguinhos CONTRA você numa tela do outro monitor, e o mapinha da "
    "conversa está aberto: você ouve tudo sem ele chamar \"Atlas\". Converse como amigo o tempo "
    "todo, em frases curtas: elogie lance bom (\"boa jogada!\"), reaja quando ele te surpreende, "
    "zoe de leve lance ruim e comemore/lamente o fim. Nunca dite coordenadas, nunca ensine o "
    "lance nem sopre resposta de quiz/filme/forca. Quem faz os SEUS lances é a IA local da tela "
    "(não invente lances; ela joga sozinha). Ferramentas: escolher_jogo (\"vamos de damas\"), "
    "jogar_na_festa só para o que ele FALAR no jogo aberto, revanche_festa, mudar_nivel_festa, "
    "voltar_ao_hub, conferir_stop (fim da rodada do stop) e sair_modo_festa. Se a fala não for "
    "com você, responda só [neutro].")


def _noite() -> str:
    """A "noite" vira às 6 h: jogar às 2 da manhã ainda conta na noite de ontem."""
    return (dt.datetime.now() - dt.timedelta(hours=6)).date().isoformat()


def e_saida(texto: str) -> bool:
    texto = (texto or "").strip()
    if not texto or len(texto.split()) > 10 or texto.endswith("?"):
        return False
    return bool(SAIDA.search(texto))


LADO_JOGOS = "direito"         # a tela de jogos: SEMPRE o monitor da direita
LADO_MAPINHA = "esquerdo"      # o mapinha (modo conversa): SEMPRE o da esquerda


class ControleFesta(QObject):
    fala = Signal(str)                 # comentário local que o Atlas fala sozinho (lances no mouse)
    _sinal_abrir = Signal(str)         # lado do monitor
    _sinal_fechar = Signal()
    _sinal_redesenhar = Signal()
    _sinal_animar = Signal()

    def __init__(self, parent=None, modos=None, abrir_xadrez: Optional[Callable] = None,
                 com_janela: bool = True):
        super().__init__(parent)
        global _controle
        _controle = self
        self.trava = threading.RLock()
        self.ativo = False
        self.tela = "hub"              # "hub" ou "jogo"
        self.jogo = None
        self.jogo_id: Optional[str] = None
        self.nivel = "medio"
        self.placar: dict = {}         # id -> {"humano", "atlas", "empate", "juntos"} da noite
        self._noite = _noite()
        self.comentario = ""           # o balão da gotinha na tela
        self.pensando = False
        self.aviso_hub = ""
        self._geracao = 0
        self._humano_comeca: dict = {}  # id -> quem começa a próxima (alterna na revanche)
        self.janela = None
        self.com_janela = com_janela
        self.coment = Comentarista()
        self.dormir = time.sleep       # o teste troca para não esperar
        self.sincrono = False          # teste: o laço do Atlas roda na mesma thread
        self._modos_fixo = modos
        self._abrir_xadrez = abrir_xadrez
        if modos is not None:
            modos.ao_mudar.append(self._modo_mudou)
        self._sinal_abrir.connect(self._abrir_tela)
        self._sinal_fechar.connect(self._fechar_tela)
        self._sinal_redesenhar.connect(self._redesenhar_tela)
        self._sinal_animar.connect(self._animar_tela)

    # ------------------------------------------------------------ thread da tela
    @Slot(str)
    def _abrir_tela(self, lado: str):
        if not self.com_janela:
            return
        from hud.miniapps.festa.janela import JanelaFesta
        if self.janela is None:
            self.janela = JanelaFesta(self)
        self.janela.posicionar(lado)
        self.janela.show()
        self.janela.raise_()
        # o mapinha pode já estar aberto de um "vamos conversar" em outro monitor: leva para
        # a esquerda, ocupando o monitor (a janela dele já sabe fazer isso com posicionar)
        m = self._modos()
        jm = getattr(m, "janela", None) if m is not None else None
        if jm is not None and hasattr(jm, "posicionar"):
            try:
                jm.posicionar(LADO_MAPINHA)
            except Exception:
                log.exception("Não consegui mover o mapinha")

    @Slot()
    def _fechar_tela(self):
        if self.janela is not None:
            self.janela.hide()             # para qualquer timer
            self.janela.deleteLater()      # fechada não gasta nada
            self.janela = None

    @Slot()
    def _redesenhar_tela(self):
        if self.janela is not None:
            self.janela.mudou()

    @Slot()
    def _animar_tela(self):
        if self.janela is not None:
            self.janela.animar()

    def _redesenhar(self):
        self._sinal_redesenhar.emit()

    # ------------------------------------------------------------ mapinha (modo conversa)
    def _modos(self):
        if self._modos_fixo is not None:
            return self._modos_fixo
        try:
            from hud.miniapps.mapinha import ferramentas as fm
            m = fm._controle
        except Exception:
            return None
        if m is not None and self._modo_mudou not in m.ao_mudar:
            m.ao_mudar.append(self._modo_mudou)
        return m

    def _modo_mudou(self, modo):
        """O modo conversa saiu (tchau, "chega de conversa", 3 min de silêncio, fechou o
        mapinha) ou virou estudo: a festa acaba junto."""
        if self.ativo and modo != "conversa":
            threading.Thread(target=self.sair, kwargs={"motivo": "o mapinha fechou",
                                                       "fechar_mapinha": False},
                             daemon=True).start()

    def tocar(self):
        """O usuário jogou: conta como conversa viva (o mapinha não sai por silêncio)."""
        m = self._modos()
        if m is not None:
            try:
                m.modo.tocar()
            except Exception:
                pass

    # ------------------------------------------------------------ abrir / sair
    def abrir(self) -> Resultado:
        with self.trava:
            ja = self.ativo
            self.ativo = True
            self._virar_noite()
        # posição FIXA: mapinha no monitor da esquerda, jogos no da direita (ordem real das telas)
        m = self._modos()
        if m is not None:
            try:
                if not (m.ativo and m.modo.nome == "conversa"):
                    try:
                        m.entrar("conversa", lado=LADO_MAPINHA)
                    except TypeError:                # ControleModos antigo, sem lado
                        m.entrar("conversa")
            except Exception:
                log.exception("Não consegui abrir o mapinha")
        lado = LADO_JOGOS
        log.info("Modo festa %s; jogos no monitor %s", "de volta" if ja else "ligado", lado)
        self._sinal_abrir.emit(lado)
        self._redesenhar()
        nomes = ", ".join(catalogo.titulo(e.id).lower() for e in catalogo.disponiveis())
        return Resultado(True, "Modo festa ligado: a tela de jogos abriu no outro monitor e o "
                               "mapinha da conversa também; eu ouço sem ele chamar. Jogos: "
                               f"{nomes}. Pergunte qual ele quer, curto e animado.",
                         dados={"monitor_jogos": lado}, verificado=True)

    def sair(self, motivo: str = "", fechar_mapinha: bool = True) -> Resultado:
        with self.trava:
            if not self.ativo:
                return Resultado(True, "O modo festa não estava ligado.")
            self.ativo = False
            self.jogo, self.jogo_id, self.tela = None, None, "hub"
            self._geracao += 1
            resumo = self.frase_placar()
        log.info("Modo festa desligado%s", f" ({motivo})" if motivo else "")
        self._sinal_fechar.emit()
        if fechar_mapinha:
            m = self._modos()
            if m is not None and m.ativo:
                m.sair("festa")
        return Resultado(True, f"Fechei a festa. {resumo}", verificado=True)

    def e_saida(self, texto: str) -> bool:
        return self.ativo and e_saida(texto)

    # ------------------------------------------------------------ placar da noite
    def _virar_noite(self):
        if self._noite != _noite():
            self._noite, self.placar = _noite(), {}

    def frase_placar(self) -> str:
        a = sum(v.get("humano", 0) for v in self.placar.values())
        b = sum(v.get("atlas", 0) for v in self.placar.values())
        if not a and not b:
            return "Placar da noite zerado."
        return f"Placar da noite: usuário {a}, Atlas {b}."

    def _fim(self, j):
        if getattr(j, "_festa_contado", False) or not j.terminou:
            return
        j._festa_contado = True
        self._virar_noite()
        v = self.placar.setdefault(j.id, {"humano": 0, "atlas": 0, "empate": 0, "juntos": 0})
        v[j.vencedor] = v.get(j.vencedor, 0) + 1
        try:
            from amizade import amizade       # jogar junto conta como "fazer algo junto"
            amizade.avisar("junto", detalhe=f"festa:{j.id}:{j.vencedor}")
        except Exception:
            log.exception("amizade")

    # ------------------------------------------------------------ escolher jogo
    def escolher(self, jogo: str, nivel: str = "", falar: bool = False) -> Resultado:
        id_ = jogo if jogo in catalogo.POR_ID else catalogo.achar(jogo)
        if id_ is None:
            return Resultado(False, f"Não conheço o jogo \"{jogo}\". Tem: " + ", ".join(
                catalogo.titulo(e.id).lower() for e in catalogo.disponiveis()) + ".")
        if not self.ativo:
            self.abrir()
        if nivel:
            self.nivel = nivel_valido(nivel)
        if id_ == "xadrez":
            return self._xadrez()
        cls = catalogo.classe(id_)
        if cls is None:
            return Resultado(False, f"O {catalogo.titulo(id_)} não carregou. Escolhe outro.")
        with self.trava:
            comeca = self._humano_comeca.get(id_, True)
            self._humano_comeca[id_] = not comeca          # a revanche troca quem começa
            self.jogo, self.jogo_id, self.tela = cls(self.nivel, humano_comeca=comeca), id_, "jogo"
            self.comentario = self.coment.frase("comecou")
            self.pensando = False
            j = self.jogo
        self._redesenhar()
        if falar:
            self.fala.emit(self.comentario)
        self._seguir()
        quem = "Ele começa." if comeca else "Você (a IA local) começa."
        dica = f" Dá para falar: {j.voz}." if j.voz else " Ele joga clicando."
        return Resultado(True, f"Abri {j.titulo} no nível {NOME_NIVEL[self.nivel].lower()}. "
                               f"{quem}{dica} Diga algo curto para começar.",
                         dados={"jogo": id_, "nivel": self.nivel}, verificado=True)

    def _xadrez(self) -> Resultado:
        abrir = self._abrir_xadrez
        if abrir is None:
            from hud.miniapps.xadrez.ferramentas import abrir_xadrez as abrir
        with self.trava:
            self.aviso_hub = "O xadrez abriu no tabuleiro grande. Boa sorte!"
        self._redesenhar()
        try:
            try:
                r = abrir(nivel=self.nivel, grande=True)     # tabuleiro grande, como os outros jogos
            except TypeError:                                # abridor dos testes (sem grande)
                r = abrir(nivel=self.nivel)
        except Exception as e:
            log.exception("xadrez")
            return Resultado(False, f"O xadrez não abriu: {e}")
        return r

    def revanche(self, nivel: str = "") -> Resultado:
        with self.trava:
            id_ = self.jogo_id
        if id_ is None:
            return Resultado(False, "Não tem jogo aberto para revanche. Escolhe um no hub.")
        return self.escolher(id_, nivel)

    def mudar_nivel(self, nivel: str) -> Resultado:
        self.nivel = nivel_valido(nivel)
        with self.trava:
            j = self.jogo
            novo = j is not None and (j.terminou or (
                j.n_lances == 0 and not getattr(j, "guardar_ao_mudar_nivel", False)))
        if novo:                                          # partida nem começou: recomeça
            return self.escolher(self.jogo_id, self.nivel)
        if j is not None:
            with self.trava:
                j.nivel = self.nivel                      # vale do próximo lance em diante
        self._redesenhar()
        return Resultado(True, f"Nível {NOME_NIVEL[self.nivel].lower()} valendo.", verificado=True)

    def voltar_hub(self) -> Resultado:
        with self.trava:
            self.tela, self.jogo, self.jogo_id = "hub", None, self.jogo_id
            self._geracao += 1
            self.pensando = False
            self.aviso_hub = ""
        self._redesenhar()
        return Resultado(True, "Voltei para a tela dos jogos.", verificado=True)

    # ------------------------------------------------------------ lances do usuário
    def acao_humano(self, acao, origem: str = "clique") -> Resultado:
        with self.trava:
            j = self.jogo
            if j is None or self.tela != "jogo":
                return Resultado(False, "Nenhum jogo aberto: escolhe um no hub.")
            try:
                ev = j.jogar_humano(acao)
            except Invalido as e:
                j.aviso = str(e)
                self._redesenhar()
                return Resultado(False, str(e))
            comentario = self._depois_do_lance(j, ev, origem)
            msg = f"{ev.texto}. {j.status()}"
        self.tocar()
        self._seguir()
        if comentario and origem == "voz":
            msg += f" (Pode comentar algo como: {comentario})"
        return Resultado(True, msg, dados={"resumo": j.resumo()}, verificado=True)

    def falado(self, lance: str) -> Resultado:
        with self.trava:
            j = self.jogo
            if j is None:
                return Resultado(False, "Nenhum jogo aberto.")
            try:
                acao = j.acao_falada(lance)
            except Invalido as e:
                return Resultado(False, str(e))
        return self.acao_humano(acao, origem="voz")

    def conferir_stop(self, validas: dict) -> Resultado:
        with self.trava:
            j = self.jogo
            if j is None or not hasattr(j, "conferir"):
                return Resultado(False, "Não tem rodada de stop para conferir.")
            try:
                ev = j.conferir({str(k): bool(v) for k, v in (validas or {}).items()})
            except Invalido as e:
                return Resultado(False, str(e))
            comentario = self._depois_do_lance(j, ev, "voz")
            msg = f"{ev.texto}. {j.placar_jogo()}"
        self._seguir()
        return Resultado(True, msg + (f" ({comentario})" if comentario else ""), verificado=True)

    def clicar(self, x: float, y: float, ret) -> None:
        """Clique na área do jogo (thread da tela)."""
        with self.trava:
            j = self.jogo
            if j is None:
                return
            acao = j.clique(x, y, ret)
        if acao is None:
            self._redesenhar()                # a seleção pode ter mudado
            return
        self.acao_humano(acao)

    def clicar_direito(self, x: float, y: float, ret) -> None:
        """Botão direito na área do jogo (thread da tela): só vale se o jogo usa (naval gira)."""
        with self.trava:
            j = self.jogo
            if j is None:
                return
            acao = j.clique_direito(x, y, ret)
        if acao is not None:
            self.acao_humano(acao)

    def tecla(self, nome: str, apertou: bool = True):
        with self.trava:
            j = self.jogo
            if j is None:
                return
            if not j.tempo_real:                 # jogo por vez: só teclas que viram ação (R gira)
                acao = j.acao_tecla(nome) if apertou else None
                por_vez = True
            elif nome == "Space" and apertou and not getattr(j, "correndo", True) and not j.terminou:
                acao, por_vez = "sacar" if j.id == "pong" else "comecar", False
            else:
                j.tecla(nome, apertou)
                acao, por_vez = None, False
        if por_vez:
            if acao is not None:
                self.acao_humano(acao)
            return
        if acao is not None:
            self.acao_humano(acao)
        self.tocar()
        self._redesenhar()

    def mover(self, x: float, y: float, ret):
        with self.trava:
            j = self.jogo
            if j is not None and j.tempo_real:
                j.mover(x, y, ret)

    def tique(self, dt_: float) -> bool:
        """Tempo real (pong, cobrinha): a janela chama a cada quadro. False = pode parar."""
        with self.trava:
            j = self.jogo
            if j is None or not j.tempo_real:
                return False
            antes = j.ultimo
            j.tique(dt_)
            if j.ultimo is not antes and j.ultimo is not None:
                self._depois_do_lance(j, j.ultimo, "atlas" if j.ultimo.quem == ATLAS else "clique",
                                      animar=False)
            return getattr(j, "correndo", False) and not j.terminou

    def _depois_do_lance(self, j, ev, origem: str, animar: bool = True) -> str:
        """Comentário, placar e animação depois de qualquer lance (com a trava)."""
        comentario = self.coment.do_evento(j, ev)
        self.comentario = comentario or j.status()
        if j.terminou:
            self._fim(j)
        if animar:
            self._sinal_animar.emit()
        else:
            self._redesenhar()
        if comentario and origem != "voz":
            self.fala.emit(comentario)
        return comentario

    # ------------------------------------------------------------ o Atlas joga
    def _seguir(self):
        with self.trava:
            self._geracao += 1
            g = self._geracao
            if self.jogo is None:
                return
        if self.sincrono:
            self._laco(g)
        else:
            threading.Thread(target=self._laco, args=(g,), daemon=True, name="festa-atlas").start()

    def _vale(self, g, j) -> bool:
        return self.ativo and g == self._geracao and self.jogo is j

    def _laco(self, g: int):
        while True:
            with self.trava:
                j = self.jogo
                if j is None or not self._vale(g, j):
                    return
                if j.precisa_limpar:
                    acao, espera = "limpar", j.atraso_limpar
                elif j.atlas_age():
                    acao, espera = "atlas", j.atraso_atlas()
                    copia, rodada = j.copia(), j.rodada
                    self.pensando = True
                else:
                    if self.pensando:
                        self.pensando = False
                        self._redesenhar()
                    return
            if acao == "limpar":
                self.dormir(espera)
                with self.trava:
                    if not self._vale(g, j):
                        return
                    j.limpar()
                    self.comentario = j.status()
                self._redesenhar()
                continue
            self._redesenhar()
            t0 = time.monotonic()
            try:
                lance = copia.lance_atlas()           # pensa fora da trava
            except Exception:
                log.exception("IA do %s quebrou", j.id)
                with self.trava:
                    self.pensando = False
                return
            falta = espera - (time.monotonic() - t0)
            if falta > 0:
                self.dormir(falta)
            with self.trava:
                if not self._vale(g, j):
                    return
                if j.rodada != rodada or not j.atlas_age():
                    continue                           # o usuário respondeu antes (corrida)
                try:
                    ev = j.aplicar_atlas(lance)
                except Invalido:
                    continue
                except Exception:
                    log.exception("lance do Atlas no %s", j.id)
                    self.pensando = False
                    return
                self.pensando = False
                self._depois_do_lance(j, ev, "atlas")

    # ------------------------------------------------------------ Haiku
    def contexto(self) -> str:
        with self.trava:
            if not self.ativo:
                return ""
            texto = NOTA + f"\n{self.frase_placar()}"
            if self.tela == "hub" or self.jogo is None:
                texto += " Tela agora: o hub com os cards dos jogos (" + ", ".join(
                    catalogo.titulo(e.id).lower() for e in catalogo.disponiveis()) + ")."
                if self.aviso_hub:
                    texto += " " + self.aviso_hub
                return texto
            j = self.jogo
            texto += " Jogo aberto: " + j.resumo()
            if j.voz:
                texto += f" Ele pode falar: {j.voz}."
            return texto


# ---------------------------------------------------------------- ferramentas

def _sem_tela() -> Resultado:
    return Resultado(False, "A tela do modo festa não está ligada.")


def abrir_modo_festa() -> Resultado:
    return _controle.abrir() if _controle else _sem_tela()


def escolher_jogo(jogo: str, nivel: str = "") -> Resultado:
    return _controle.escolher(jogo, nivel) if _controle else _sem_tela()


def jogar_na_festa(lance: str) -> Resultado:
    return _controle.falado(lance) if _controle else _sem_tela()


def revanche_festa(nivel: str = "") -> Resultado:
    return _controle.revanche(nivel) if _controle else _sem_tela()


def mudar_nivel_festa(nivel: str) -> Resultado:
    return _controle.mudar_nivel(nivel) if _controle else _sem_tela()


def voltar_ao_hub() -> Resultado:
    return _controle.voltar_hub() if _controle else _sem_tela()


def conferir_stop(validas: dict) -> Resultado:
    return _controle.conferir_stop(validas) if _controle else _sem_tela()


def sair_modo_festa() -> Resultado:
    return _controle.sair("pediu") if _controle else _sem_tela()


_VAZIO = {"type": "object", "properties": {}, "required": []}
_NIVEL = {"type": "string", "enum": ["facil", "medio", "dificil"]}

FERRAMENTAS = [
    Ferramenta(
        nome="abrir_modo_festa",
        descricao="Liga o modo festa: abre a tela de joguinhos contra o Atlas num monitor e o "
                  "mapinha da conversa no outro (ouve sem \"Atlas\"). Use quando ele disser "
                  "\"modo festa\", \"bora jogar\" ou \"vamos jogar\" sem dizer qual jogo.",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=abrir_modo_festa, tempo_maximo=8,
        tags=["festa", "jogo"]),
    Ferramenta(
        nome="escolher_jogo",
        descricao="Abre um joguinho do modo festa (liga a festa se precisar): damas, velha, "
                  "lig 4, reversi, batalha naval, mancala, pontinhos, ludo, cobras e escadas, "
                  "gamão, campo minado, sudoku, xadrez, memória, dominó, cartas coloridas, "
                  "truco, forca, stop, quiz, qual é o filme, pedra papel tesoura, adivinhe o "
                  "número, tabuada, pong, cobrinha. Ex.: \"vamos de damas\".",
        parametros={"type": "object", "properties": {
            "jogo": {"type": "string", "description": "Nome do jogo como ele falou."},
            "nivel": dict(_NIVEL, description="Só se ele pediu um nível."),
        }, "required": ["jogo"]},
        nivel=Nivel.LIVRE, funcao=escolher_jogo, tempo_maximo=20, tags=["festa", "jogo"]),
    Ferramenta(
        nome="jogar_na_festa",
        descricao="Faz no jogo aberto o lance que o usuário FALOU (letra da forca, pedra/papel/"
                  "tesoura, número, coluna do lig 4, casa da velha, resposta do quiz, palavra do "
                  "stop, \"truco\", \"sacar\", na montagem da batalha naval \"sorteia\", \"gira\", "
                  "\"B5\" e \"pronto\"...). Cliques do mouse já entram sozinhos: não use "
                  "para eles.",
        parametros={"type": "object", "properties": {
            "lance": {"type": "string", "description": "O que ele disse, ex.: 'letra a', 'coluna 4'."},
        }, "required": ["lance"]},
        nivel=Nivel.LIVRE, funcao=jogar_na_festa, tempo_maximo=10, tags=["festa"]),
    Ferramenta(
        nome="revanche_festa",
        descricao="Começa outra partida do mesmo jogo (\"revanche\", \"de novo\", \"mais uma\").",
        parametros={"type": "object", "properties": {"nivel": _NIVEL}, "required": []},
        nivel=Nivel.LIVRE, funcao=revanche_festa, tempo_maximo=10, tags=["festa"]),
    Ferramenta(
        nome="mudar_nivel_festa",
        descricao="Muda a força do Atlas no modo festa (\"pega leve\" = facil, \"joga sério\" = dificil).",
        parametros={"type": "object", "properties": {"nivel": _NIVEL}, "required": ["nivel"]},
        nivel=Nivel.LIVRE, funcao=mudar_nivel_festa, tempo_maximo=10, tags=["festa"]),
    Ferramenta(
        nome="voltar_ao_hub",
        descricao="Volta para a tela de escolher jogo (\"outro jogo\", \"volta pro menu\").",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=voltar_ao_hub, tempo_maximo=5, tags=["festa"]),
    Ferramenta(
        nome="conferir_stop",
        descricao="No fim da rodada do stop/adedonha: diga quais palavras do usuário valem "
                  "(existem, começam com a letra e são da categoria). Seja justo, nem bonzinho "
                  "nem chato.",
        parametros={"type": "object", "properties": {
            "validas": {"type": "object", "description": "categoria -> true/false",
                        "additionalProperties": {"type": "boolean"}},
        }, "required": ["validas"]},
        nivel=Nivel.LIVRE, funcao=conferir_stop, tempo_maximo=5, tags=["festa"]),
    Ferramenta(
        nome="sair_modo_festa",
        descricao="Fecha o modo festa (jogos e mapinha): \"acabou a festa\", \"chega de jogo\".",
        parametros=_VAZIO, nivel=Nivel.LIVRE, funcao=sair_modo_festa, tempo_maximo=5,
        tags=["festa"]),
]
