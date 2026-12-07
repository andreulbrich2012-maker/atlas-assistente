"""Análise de cada lance e o comentário que o Atlas fala (sem Qt).

Depois do lance do usuário:
  1. Analisador.analisar(antes, lance) mede a avaliação antes/depois (Stockfish com limite
     curto ou, sem ele, a busca curta do AdversarioSimples), o melhor lance, a perda, e os
     fatos do lance (captura, xeque, ameaça, garfo, peça pendurada, sacrifício, mate perdido);
  2. classificar() põe o lance numa classe: brilhante, otimo, bom, impreciso, erro, capivarada;
  3. lance banal → frase_local() (um modelo pronto, rápido, às vezes nada);
     lance interessante → pedido_haiku() resume em poucas palavras para o Haiku comentar
     como um amigo (com limite de tempo; se atrasar, vale a frase local).
Depois do lance do Atlas, intencao_atlas() às vezes diz o que ele está tramando.

Nada aqui fala notação ("e4", "Cf3") por padrão: o usuário vê o lance no tabuleiro.
"""
from __future__ import annotations

import math
import random
import re
import threading
from dataclasses import dataclass, field
from typing import Optional

import chess

from hud.miniapps.xadrez.motor import (MATE, NOME_PECA, VALOR, AdversarioSimples,
                                       lance_falado, nome_com_artigo)

CLASSES = ("brilhante", "otimo", "bom", "impreciso", "erro", "capivarada")
NOME_CLASSE = {"brilhante": "brilhante", "otimo": "ótimo", "bom": "bom",
               "impreciso": "impreciso", "erro": "erro", "capivarada": "capivarada (erro feio)"}

# perda em chance de vitória (0..1) até onde cada classe vai
LIMITES = (("otimo", 0.02), ("bom", 0.05), ("impreciso", 0.10), ("erro", 0.18))

TEMPO_ANALISE = 0.12     # s de Stockfish por posição analisada


def chance(cp: int) -> float:
    """Chance de vitória (0..1) de quem tem `cp` centipeões a favor (curva do lichess)."""
    cp = max(-MATE, min(MATE, cp))
    return 1.0 / (1.0 + math.exp(-0.00368208 * cp))


# ---------------------------------------------------------------- fatos do tabuleiro

def peca_capturada(antes: chess.Board, mv: chess.Move) -> Optional[int]:
    if antes.is_en_passant(mv):
        return chess.PAWN
    p = antes.piece_at(mv.to_square)
    return p.piece_type if p else None


def pendurada(board: chess.Board, casa: int) -> bool:
    """A peça em `casa` pode ser comida com lucro (sem defesa, ou atacada por peça menor)."""
    peca = board.piece_at(casa)
    if peca is None or peca.piece_type == chess.KING:
        return False
    atacantes = board.attackers(not peca.color, casa)
    if not atacantes:
        return False
    if not board.attackers(peca.color, casa):
        return True
    menor = min(VALOR[board.piece_type_at(c)] or 1000 for c in atacantes)
    return menor < VALOR[peca.piece_type]


def penduradas(board: chess.Board, cor: bool, minimo: int = 300) -> list[int]:
    """Casas das peças de `cor` (valendo >= minimo) que estão penduradas, da mais cara."""
    casas = [c for c, p in board.piece_map().items()
             if p.color == cor and VALOR[p.piece_type] >= minimo and pendurada(board, c)]
    return sorted(casas, key=lambda c: -VALOR[board.piece_type_at(c)])


def alvos(board: chess.Board, casa: int) -> list[int]:
    """Peças inimigas valiosas (ou o rei) que a peça em `casa` ataca."""
    peca = board.piece_at(casa)
    if peca is None:
        return []
    saida = []
    for c in board.attacks(casa):
        alvo = board.piece_at(c)
        if alvo is None or alvo.color == peca.color:
            continue
        if alvo.piece_type == chess.KING or (
                VALOR[alvo.piece_type] >= 300
                and (VALOR[alvo.piece_type] > VALOR[peca.piece_type] or pendurada(board, c))):
            saida.append(c)
    return saida


def descrever(board: chess.Board, mv: chess.Move, infinitivo: bool = False,
              dono: str = "", vitima: str = "") -> str:
    """O lance sem casas: 'a dama comeu o cavalo', 'moveu o bispo', 'fez o roque'
    (infinitivo: 'a dama comer o cavalo', 'mover o bispo', 'fazer o roque')."""
    if board.is_castling(mv):
        return "fazer o roque" if infinitivo else "fez o roque"
    tipo = board.piece_type_at(mv.from_square)
    if tipo is None:
        return "mover uma peça" if infinitivo else "moveu uma peça"
    come = peca_capturada(board, mv)
    if come is not None:
        verbo = "comer" if infinitivo else "comeu"
        return f"{_art(tipo)}{dono} {verbo} {_art(come)}{vitima}"
    if tipo == chess.PAWN:
        texto = "avançar um peão" if infinitivo else "avançou um peão"
    else:
        texto = f"{'mover' if infinitivo else 'moveu'} {_art(tipo)}{dono}"
    if mv.promotion:
        texto += f" e virar {NOME_PECA[mv.promotion]}" if infinitivo else f" e virou {NOME_PECA[mv.promotion]}"
    return texto


# ---------------------------------------------------------------- análise

@dataclass
class Analise:
    falado: str                      # "cavalo f3" (só para logs/Haiku, não para a fala)
    cor: bool                        # quem jogou
    aval_antes: int                  # centipeões a favor de quem jogou, antes
    aval_depois: int                 # e depois do lance
    melhor: Optional[chess.Move] = None
    melhor_falado: str = ""
    descricao: str = ""              # "a dama comeu o cavalo" (sem casas: vai para o Haiku)
    melhor_descricao: str = ""       # "o bispo comer o peão"
    perda: int = 0                   # centipeões perdidos em relação ao melhor
    perda_chance: float = 0.0        # chance de vitória perdida (0..1)
    classe: str = "bom"
    captura: Optional[int] = None    # tipo da peça comida
    xeque: bool = False
    mate: bool = False
    promocao: Optional[int] = None
    roque: bool = False
    sacrificio: bool = False
    garfo: list = field(default_factory=list)       # tipos atacados de uma vez pela peça
    ameaca: Optional[int] = None                    # peça minha que ele passou a ameaçar
    deixou: Optional[int] = None                    # peça dele que ficou pendurada
    refutacao: Optional[chess.Move] = None          # a melhor resposta (a minha)
    refutacao_come: Optional[int] = None            # o que a minha melhor resposta come
    refutacao_xeque: bool = False
    tinha_mate: bool = False                        # ele tinha mate e não deu
    tinha_captura: Optional[int] = None             # o melhor lance comia esta peça
    lance_numero: int = 0

    @property
    def interessante(self) -> bool:
        """Vale chamar o Haiku: erro, lance bonito ou algo marcante."""
        return (self.classe in ("brilhante", "erro", "capivarada") or self.mate
                or self.tinha_mate or bool(self.garfo)
                or (self.captura is not None and VALOR[self.captura] >= 300)
                or (self.promocao is not None))


def classificar(perda_chance: float, sacrificio: bool = False, aval_depois: int = 0) -> str:
    if sacrificio and perda_chance <= 0.02 and aval_depois >= -50:
        return "brilhante"
    for nome, limite in LIMITES:
        if perda_chance <= limite:
            return nome
    return "capivarada"


def montar_analise(antes: chess.Board, mv: chess.Move, aval_antes: int, aval_depois: int,
                   melhor: Optional[chess.Move] = None,
                   refutacao: Optional[chess.Move] = None) -> Analise:
    """Junta os números do motor (centipeões a favor de quem jogou) com os fatos do lance."""
    cor = antes.turn
    depois = antes.copy(stack=False)
    depois.push(mv)
    if melhor == mv:
        aval_antes = max(aval_antes, aval_depois)    # o motor curto às vezes discorda de si
    perda = max(0, aval_antes - aval_depois)
    perda_chance = max(0.0, chance(aval_antes) - chance(aval_depois))
    a = Analise(falado=lance_falado(antes, mv), cor=cor, aval_antes=aval_antes,
                aval_depois=aval_depois, melhor=melhor, perda=perda, perda_chance=perda_chance,
                lance_numero=antes.fullmove_number,
                descricao=descrever(antes, mv, dono=" (do usuário)", vitima=" (seu, do Atlas)"))
    if melhor is not None and melhor in antes.legal_moves:
        a.melhor_falado = lance_falado(antes, melhor)
        a.melhor_descricao = descrever(antes, melhor, infinitivo=True, dono=" (do usuário)",
                                       vitima=" (seu, do Atlas)")
        b = antes.copy(stack=False)
        b.push(melhor)
        a.tinha_mate = b.is_checkmate() and not depois.is_checkmate()
        come = peca_capturada(antes, melhor)
        if melhor != mv and come is not None and VALOR[come] >= 300:
            a.tinha_captura = come
    a.captura = peca_capturada(antes, mv)
    a.xeque = depois.is_check()
    a.mate = depois.is_checkmate()
    a.promocao = mv.promotion
    a.roque = antes.is_castling(mv)

    # sacrifício: a peça que andou fica pendurada, vale mais do que comeu e o motor
    # acha que está tudo bem (se perdeu muito, foi só peça pendurada mesmo)
    movida = depois.piece_at(mv.to_square)
    if (movida is not None and VALOR[movida.piece_type] >= 300 and pendurada(depois, mv.to_square)
            and VALOR[movida.piece_type] > (VALOR[a.captura] if a.captura else 0) + 50
            and perda_chance <= 0.05):
        a.sacrificio = True

    # garfo e ameaça (o que a peça que andou ataca agora)
    if not a.mate:
        atacadas = alvos(depois, mv.to_square)
        if len(atacadas) >= 2:
            a.garfo = sorted((depois.piece_type_at(c) for c in atacadas),
                             key=lambda t: -(VALOR[t] or 2000))
        novas = [c for c in penduradas(depois, not cor) if c not in penduradas(antes, not cor)]
        if novas:
            a.ameaca = depois.piece_type_at(novas[0])

    # o que ficou pendurado do lado dele (ou o que a minha melhor resposta come)
    if refutacao is not None and refutacao in depois.legal_moves:
        a.refutacao = refutacao
        a.refutacao_come = peca_capturada(depois, refutacao)
        r = depois.copy(stack=False)
        r.push(refutacao)
        a.refutacao_xeque = r.is_check()
    proprias = [c for c in penduradas(depois, cor) if c not in penduradas(antes, cor)
                or c == mv.to_square]
    if a.sacrificio:
        pass                     # a peça "pendurada" é de propósito
    elif a.refutacao_come is not None and VALOR[a.refutacao_come] >= 300:
        a.deixou = a.refutacao_come
    elif proprias:
        a.deixou = depois.piece_type_at(proprias[0])

    a.classe = classificar(perda_chance, a.sacrificio, aval_depois)
    return a


class Analisador:
    """Avalia posições com o motor da partida, guardando o que já viu (por FEN).

    Com o Stockfish: analyse() com limite curto (TEMPO_ANALISE). Sem ele: a busca de 2 lances
    do AdversarioSimples pontua TODOS os lances de uma vez, então a mesma busca já diz quanto
    valia o lance do usuário e qual era o melhor. preparar() faz essa conta em segundo plano
    enquanto o usuário pensa; analisar() aproveita.
    """

    def __init__(self, stockfish=None):
        self.stockfish = stockfish            # MotorStockfish ou None
        self._cache: dict[str, dict] = {}     # fen → {"aval": cp (de quem joga), "melhor", "notas"}
        self._trava = threading.Lock()
        self._fazendo: dict[str, threading.Event] = {}

    @staticmethod
    def _chave(board: chess.Board) -> str:
        return " ".join(board.fen().split()[:4])

    def posicao(self, board: chess.Board, profunda: bool = True) -> dict:
        """{"aval": cp a favor de quem joga, "melhor": lance, "notas": {lance: cp}}."""
        chave = self._chave(board)
        with self._trava:
            pronto = self._cache.get(chave)
            if pronto is not None and (pronto["profunda"] or not profunda):
                return pronto
            evento = self._fazendo.get(chave)
        if evento is not None and profunda:
            evento.wait(3.0)                  # outra thread já está calculando: espera
            with self._trava:
                if chave in self._cache:
                    return self._cache[chave]
        evento = threading.Event()
        with self._trava:
            self._fazendo[chave] = evento
        try:
            info = self._calcular(board, profunda)
            with self._trava:
                self._cache[chave] = info
                if len(self._cache) > 400:
                    self._cache.pop(next(iter(self._cache)))
            return info
        finally:
            evento.set()
            with self._trava:
                self._fazendo.pop(chave, None)

    def _calcular(self, board: chess.Board, profunda: bool) -> dict:
        if board.is_checkmate():
            return {"aval": -MATE, "melhor": None, "notas": {}, "profunda": True}
        if board.is_game_over(claim_draw=False):
            return {"aval": 0, "melhor": None, "notas": {}, "profunda": True}
        if self.stockfish is not None:
            try:
                aval, melhor = self.stockfish.analisar(board, TEMPO_ANALISE)
                return {"aval": aval, "melhor": melhor, "notas": {}, "profunda": True}
            except Exception:
                pass
        # uma busca nova por vez: o AdversarioSimples guarda contador e não é thread-safe
        notas = AdversarioSimples("dificil").pontuar(board, 2 if profunda else 1)
        return {"aval": notas[0][0], "melhor": notas[0][1], "notas": {m: v for v, m in notas},
                "profunda": profunda}

    def preparar(self, board: chess.Board):
        """Calcula a posição agora (chame numa thread enquanto o usuário pensa)."""
        try:
            self.posicao(board.copy(stack=False))
        except Exception:
            pass

    def analisar(self, antes: chess.Board, mv: chess.Move) -> Analise:
        antes = antes.copy(stack=False)
        info = self.posicao(antes)
        depois = antes.copy(stack=False)
        depois.push(mv)
        if mv in info["notas"]:
            aval_depois = info["notas"][mv]
            resposta = self.posicao(depois, profunda=False)
        else:
            resposta = self.posicao(depois)
            aval_depois = -resposta["aval"]
        if depois.is_checkmate():
            aval_depois = MATE
        return montar_analise(antes, mv, info["aval"], aval_depois, info["melhor"],
                              resposta.get("melhor"))


# ---------------------------------------------------------------- frases locais

def _o(tipo: int, poss: str = "") -> str:
    return nome_com_artigo(tipo, poss)


def _art(tipo: int) -> str:
    return ("a " if tipo in (chess.ROOK, chess.QUEEN) else "o ") + NOME_PECA[tipo]


def _escolher(opcoes: list[str], rng: random.Random, recentes: list[str]) -> str:
    livres = [o for o in opcoes if o not in recentes] or opcoes
    return rng.choice(livres)


def _cap(texto: str) -> str:
    return texto[:1].upper() + texto[1:] if texto else texto


# chance de ficar quieto num lance banal (sem narrar todo lance)
QUIETO = {"otimo": 0.5, "bom": 0.65}


def frase_local(a: Analise, rng: Optional[random.Random] = None,
                recentes: Optional[list[str]] = None) -> str:
    """Comentário pronto (rápido) sobre o lance do usuário. Pode voltar "" (fica quieto)."""
    rng = rng or random
    recentes = recentes or []
    e = lambda opcoes: _escolher(opcoes, rng, recentes)   # noqa: E731

    if a.mate:
        return e(["Xeque-mate! Você me pegou.", "Mate! Essa eu não vi chegando.",
                  "Xeque-mate... bem jogado, hein."])
    if a.classe == "brilhante":
        return e(["Uau, que lance! Nem vi isso.", "Que coragem! Entregou a peça de propósito, né?",
                  "Lance brilhante, hein. Agora eu tô preocupado."])
    if a.classe == "capivarada":
        if a.tinha_mate:
            return e(["Ih, você tinha mate ali e deixou passar!", "Eita, tinha mate! Passou batido."])
        if a.deixou is not None:
            d = _o(a.deixou, "seu")
            return e([f"Capivarada! {_cap(d)} ficou de graça.", f"Eita, entregou {d}!",
                      f"Ih, {d} ficou sem defesa. Vou aceitar o presente.",
                      f"Opa, deixou {d} pendurad{'a' if a.deixou in (chess.ROOK, chess.QUEEN) else 'o'}!"])
        if a.refutacao_xeque:
            return e(["Ih, isso deixou seu rei bem exposto.", "Eita, abriu a guarda do rei."])
        return e(["Capivarada! Essa doeu.", "Ih, essa foi feia.", "Eita, essa não foi boa não."])
    if a.classe == "erro":
        if a.tinha_mate:
            return e(["Você tinha mate ali, viu? Deixou passar.", "Hmm, tinha mate nessa!"])
        if a.deixou is not None:
            d = _o(a.deixou, "seu")
            return e([f"Hmm, {d} ficou sem defesa.", f"Essa não foi boa: deixou {d} na mira.",
                      f"Cuidado, {d} tá desprotegid{'a' if a.deixou in (chess.ROOK, chess.QUEEN) else 'o'}."])
        if a.tinha_captura is not None:
            return e([f"Hmm, dava pra pegar {_o(a.tinha_captura, 'meu')} ali.",
                      f"Você deixou escapar {_o(a.tinha_captura, 'meu')}."])
        if a.refutacao_xeque:
            return e(["Hmm, isso abre seu rei.", "Essa deixa seu rei meio exposto."])
        return e(["Hmm, essa não foi das melhores.", "Ih, acho que isso não foi bom.",
                  "Essa me deu uma chance, viu?"])
    if a.classe == "impreciso":
        if a.tinha_captura is not None:
            return e([f"Hmm, dava pra pegar {_o(a.tinha_captura, 'meu')}.",
                      f"Passou batido: {_o(a.tinha_captura, 'meu')} tava ali dando sopa."])
        return e(["Hmm, tinha coisa melhor.", "Não é o melhor, mas dá pra jogar.",
                  "Meio tímido esse lance.", "Ok, mas eu esperava mais."])

    # ótimo / bom
    if a.garfo:
        return e([f"Garfo! {_cap(_art(a.garfo[0]))} e {_art(a.garfo[1])} na mira. Boa!",
                  "Que garfo bonito, hein.", "Opa, garfo! Mandou bem."])
    if a.captura is not None and VALOR[a.captura] >= 300:
        c = _o(a.captura, "meu")
        return e([f"Boa, pegou {c}.", f"Ai, {c}! Bem jogado.", f"Pois é, eu vacilei com {c}.",
                  f"Levou {c}. Mereceu."])
    if a.promocao is not None:
        return e([f"Virou {NOME_PECA[a.promocao]}! Agora complicou pra mim."])
    if a.ameaca is not None and VALOR[a.ameaca] >= 300:
        m = _o(a.ameaca, "meu")
        return e([f"Opa, tá de olho n{'a' if a.ameaca in (chess.ROOK, chess.QUEEN) else 'o'} "
                  f"{NOME_PECA[a.ameaca]}, né?", f"Hmm, agora {m} tá em perigo.",
                  f"Boa, ameaçou {m}."])
    if a.xeque:
        return e(["Xeque, hein?", "Xeque! Calma aí.", "Opa, xeque."])
    if a.roque and a.lance_numero <= 15:
        if rng.random() < 0.5:
            return e(["Rei guardadinho, boa.", "Roque na hora certa."])
    if rng.random() < QUIETO.get(a.classe, 0.6):
        return ""
    if a.classe == "otimo":
        return e(["Boa.", "Lance sólido.", "Gostei.", "Bem jogado.", "Faz sentido.",
                  "Isso aí."])
    return e(["Ok.", "Tá bom.", "Hum, beleza.", "Justo.", "Certo."])


# frases curtas que vale guardar o áudio pronto (o núcleo pede para a voz preparar)
FRASES_CURTAS = ["Boa.", "Lance sólido.", "Gostei.", "Bem jogado.", "Faz sentido.", "Isso aí.",
                 "Ok.", "Tá bom.", "Hum, beleza.", "Justo.", "Certo.", "Xeque, hein?",
                 "Xeque! Calma aí.", "Opa, xeque.", "Xeque!", "Sua vez.",
                 "Hmm, tinha coisa melhor.", "Não é o melhor, mas dá pra jogar.",
                 "Hmm, essa não foi das melhores.", "Rei guardadinho, boa.",
                 "Vou guardar meu rei.", "Vamos ver o que você faz agora."]


def pedido_haiku(a: Analise, recentes: Optional[list[str]] = None, quem: str = "usuário") -> str:
    """O lance em poucas palavras para o Haiku comentar (sem números de avaliação)."""
    fatos = []
    if a.mate:
        fatos.append("deu xeque-mate no Atlas")
    if a.sacrificio:
        fatos.append("entregou a peça de propósito (sacrifício)")
    if a.garfo:
        fatos.append("fez um garfo atacando de uma vez " + " e ".join(_art(t) for t in a.garfo[:2]) + " do Atlas")
    elif a.ameaca is not None:
        fatos.append(f"ameaça {_art(a.ameaca)} do Atlas")
    if a.xeque and not a.mate:
        fatos.append("deu xeque")
    if a.promocao:
        fatos.append(f"promoveu um peão a {NOME_PECA[a.promocao]}")
    if a.roque:
        fatos.append("fez o roque")
    if a.classe in ("impreciso", "erro", "capivarada"):
        if a.tinha_mate:
            fatos.append("ele TINHA xeque-mate e deixou passar")
        if a.deixou is not None:
            fatos.append(f"deixou {_art(a.deixou)} dele sem defesa, o Atlas pode comer")
        elif a.refutacao_xeque:
            fatos.append("deixou o rei dele exposto")
        if a.tinha_captura is not None:
            fatos.append(f"podia ter comido {_art(a.tinha_captura)} do Atlas")
        if a.melhor_descricao and a.melhor != a.refutacao:
            fatos.append(f"o lance certo para ele era {a.melhor_descricao}")
    situacao = _situacao(a.aval_depois)
    texto = (f"Lance do {quem}: {a.descricao}. Classe: {NOME_CLASSE[a.classe]}. "
             + ("Fatos: " + "; ".join(fatos) + ". " if fatos else "")
             + f"Como ficou a partida para ele: {situacao}.")
    if recentes:
        texto += " Não repita estas falas recentes: " + " | ".join(recentes[-5:])
    return texto


def _situacao(cp: int) -> str:
    if cp >= MATE // 2:
        return "ganhou"
    if cp <= -MATE // 2:
        return "perdido"
    for limite, nome in ((-500, "perdendo feio"), (-150, "pior"), (-50, "um pouco pior"),
                         (50, "equilibrada"), (150, "um pouco melhor"), (500, "melhor")):
        if cp < limite:
            return nome
    return "ganhando bem"


# ---------------------------------------------------------------- o lance do Atlas

QUIETO_ATLAS = 0.8      # num lance sem nada de especial ele quase sempre fica quieto


def intencao_atlas(antes: chess.Board, mv: chess.Move, rng: Optional[random.Random] = None,
                   recentes: Optional[list[str]] = None, presente: bool = False) -> str:
    """O que o Atlas fala do próprio lance (às vezes nada). presente=True: o usuário tinha
    deixado essa peça de graça."""
    rng = rng or random
    recentes = recentes or []
    e = lambda opcoes: _escolher(opcoes, rng, recentes)   # noqa: E731
    depois = antes.copy(stack=False)
    depois.push(mv)
    if depois.is_checkmate():
        return e(["Xeque-mate!", "E é mate!"])
    comida = peca_capturada(antes, mv)
    partes = []
    if comida is not None and (VALOR[comida] >= 300 or rng.random() < 0.4):
        c = _o(comida, "seu")
        if presente and VALOR[comida] >= 300:
            partes.append(e([f"Obrigado pel{'a' if comida in (chess.ROOK, chess.QUEEN) else 'o'} "
                             f"{NOME_PECA[comida]}!", f"Esse presente eu aceito: {c}.",
                             f"Peguei {c}, valeu!"]))
        else:
            partes.append(e([f"Peguei {c}.", f"Comi {c}.", f"Esse {NOME_PECA[comida]} é meu."
                             if comida not in (chess.ROOK, chess.QUEEN)
                             else f"Essa {NOME_PECA[comida]} é minha."]))
    atacadas = alvos(depois, mv.to_square)
    if len([c for c in atacadas if depois.piece_type_at(c) != chess.KING]) >= 1 and len(atacadas) >= 2:
        tipos = sorted((depois.piece_type_at(c) for c in atacadas), key=lambda t: -(VALOR[t] or 2000))
        partes.append(e([f"Garfo! {_cap(_art(tipos[0]))} e {_art(tipos[1])}.",
                         "Olha o garfo aí.", "Garfo! Escolhe o que salvar."]))
    elif depois.is_check():
        partes.append(e(["Xeque!", "Xeque, cuidado com o rei."]))
    else:
        mira = [depois.piece_type_at(c) for c in atacadas if depois.piece_type_at(c) != chess.KING]
        if chess.QUEEN in mira:
            partes.append(e(["Vou atrás da sua dama.", "Sua dama tá na mira.",
                             "Cuidado com a dama, hein."]))
        elif mira:
            partes.append(e([f"Tô de olho n{'a' if mira[0] == chess.ROOK else 'o'} "
                             f"{NOME_PECA[mira[0]]}.", f"{_cap(_o(mira[0], 'seu'))} tá na mira."]))
    if not partes and antes.is_castling(mv) and rng.random() < 0.5:
        partes.append(e(["Vou guardar meu rei.", "Rei pro cantinho."]))
    if not partes and mv.promotion:
        partes.append(f"Virou {NOME_PECA[mv.promotion]}!")
    if not partes and rng.random() > QUIETO_ATLAS:
        partes.append(e(["Sua vez.", "Vamos ver o que você faz agora.", "Agora quero ver."]))
    return " ".join(partes)


# ---------------------------------------------------------------- notação na fala

_SAN = re.compile(r"\b(?:[NBRQK][a-h]?[1-8]?x?[a-h][1-8]|O-O(?:-O)?|[a-h]x[a-h][1-8])\b")
_CASA = re.compile(r"\b[a-h][1-8]\b")


def tem_notacao(texto: str, casas_toleradas: int = 0) -> bool:
    """True se a frase dita lances (SAN como 'Nf3', 'O-O') ou casas demais ('e4 e5')."""
    if _SAN.search(texto or ""):
        return True
    return len(_CASA.findall(texto or "")) > casas_toleradas
