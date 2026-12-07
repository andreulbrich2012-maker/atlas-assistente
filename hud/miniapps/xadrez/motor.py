"""Motor do xadrez do Atlas — regras, adversário e comentários (sem Qt, sem IA).

- Partida: guarda o tabuleiro (python-chess), entende o lance do usuário (SAN, UCI ou
  português falado já normalizado: "cavalo f3", "peão come d5", "roque pequeno"),
  responde com o lance do Atlas e calcula um comentário curto para o Atlas falar.
- O Stockfish só é aberto quando a partida precisa dele e é fechado em fechar():
  1 thread, Hash de 16 MB, 0,3 s por lance, prioridade baixa (nice). Se ele não estiver
  instalado, joga o AdversarioSimples (Python puro, leve).
- A análise de cada lance (classe, perda, fatos) e o comentário de verdade ficam em
  comentario.py; aqui o comentar() é só o rápido (captura, xeque, mate), sem motor.
"""
from __future__ import annotations

import random
import re
import shutil
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

import chess
import chess.engine
import chess.pgn

# Pasta de dados: None = config.ajustes.DADOS. Os testes trocam por uma pasta temporária.
PASTA_DADOS: Optional[Path] = None

TEMPO_LANCE = 0.3       # segundos por lance do Stockfish
TEMPO_AVALIAR = 0.1     # segundos para avaliar uma posição (comentários)

# nível → Skill Level do Stockfish (0–20) e profundidade do adversário simples
# Os níveis foram suavizados: fácil erra muito, médio vê só um lance e às vezes vacila,
# difícil é o que antes era o médio. "folga" = quantos centésimos de peão abaixo do melhor
# lance ainda valem como "parecido" (quanto maior, mais ele escolhe lances piores).
NIVEIS = {
    "facil": {"skill": 0, "profundidade": 1, "aleatorio": 0.45, "folga": 150},
    "medio": {"skill": 3, "profundidade": 1, "aleatorio": 0.15, "folga": 60},
    "dificil": {"skill": 8, "profundidade": 2, "aleatorio": 0.0, "folga": 15},
}

NOME_PECA = {chess.PAWN: "peão", chess.KNIGHT: "cavalo", chess.BISHOP: "bispo",
             chess.ROOK: "torre", chess.QUEEN: "dama", chess.KING: "rei"}
FEMININO = {chess.ROOK, chess.QUEEN}
VALOR = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
         chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
MATE = 100000

# palavras faladas → peça
PALAVRA_PECA = {"peao": chess.PAWN, "peoes": chess.PAWN, "cavalo": chess.KNIGHT,
                "bispo": chess.BISHOP,
                "torre": chess.ROOK, "dama": chess.QUEEN, "rainha": chess.QUEEN,
                "rei": chess.KING}
NUMEROS = {"um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "quatro": "4",
           "cinco": "5", "seis": "6", "sete": "7", "oito": "8"}


def pasta_xadrez() -> Path:
    base = PASTA_DADOS
    if base is None:
        from config.ajustes import DADOS
        base = DADOS
    pasta = Path(base) / "xadrez"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def nivel_valido(nivel: str) -> str:
    n = _sem_acento(str(nivel or "medio").lower()).strip()
    if n.startswith("fac"):
        return "facil"
    if n.startswith("dif"):
        return "dificil"
    return "medio"


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def nome_com_artigo(tipo: int, possessivo: str = "") -> str:
    """'meu cavalo', 'minha dama', 'seu bispo', 'sua torre'."""
    nome = NOME_PECA[tipo]
    if not possessivo:
        return nome
    fem = tipo in FEMININO
    poss = {"meu": "minha", "seu": "sua"}[possessivo] if fem else possessivo
    return f"{poss} {nome}"


def lance_falado(board: chess.Board, move: chess.Move) -> str:
    """Como o Atlas fala o lance: 'cavalo f3', 'peão come d5', 'roque pequeno'."""
    if board.is_castling(move):
        return "roque pequeno" if chess.square_file(move.to_square) == 6 else "roque grande"
    peca = board.piece_at(move.from_square)
    nome = NOME_PECA[peca.piece_type] if peca else "peça"
    destino = chess.square_name(move.to_square)
    if board.is_capture(move):
        texto = f"{nome} come {destino}"
    else:
        texto = f"{nome} {destino}"
    if move.promotion:
        texto += f" e vira {NOME_PECA[move.promotion]}"
    return texto


# ---------------------------------------------------------------- entender o lance falado

class LanceInvalido(ValueError):
    """Mensagem já em português, pronta para o Atlas falar."""


def normalizar_fala(texto: str) -> str:
    t = _sem_acento(texto.lower())
    t = re.sub(r"[.,;!?]", " ", t)
    # "e quatro" → "e4", "f 3" → "f3"
    t = re.sub(r"\b([a-h])\s*(" + "|".join(NUMEROS) + r")\b", lambda m: m.group(1) + NUMEROS[m.group(2)], t)
    t = re.sub(r"\b([a-h])\s+([1-8])\b", r"\1\2", t)
    return " ".join(t.split())


def interpretar_lance(board: chess.Board, texto: str) -> chess.Move:
    """Converte SAN, UCI ou português falado em um lance legal. Erro → LanceInvalido."""
    bruto = (texto or "").strip()
    if not bruto:
        raise LanceInvalido("Não entendi o lance.")
    # 1) SAN ou UCI exatos ("Nf3", "e2e4", "O-O", "e8=Q")
    for tentativa in (bruto, bruto.replace(" ", "")):
        try:
            return board.parse_san(tentativa)
        except chess.IllegalMoveError:
            if re.fullmatch(r"[NBRQK][a-h]?[1-8]?x?[a-h][1-8][+#]?|O-O(-O)?", tentativa):
                raise LanceInvalido("Esse lance não pode agora.")
        except chess.AmbiguousMoveError:
            raise LanceInvalido("Tem mais de uma peça que faz esse lance. Fala de qual casa ela sai.")
        except ValueError:
            pass
        try:
            mv = chess.Move.from_uci(tentativa.lower())
            if mv in board.legal_moves:
                return mv
            # promoção sem a letra: e7e8 → dama
            mv_q = chess.Move(mv.from_square, mv.to_square, chess.QUEEN)
            if mv_q in board.legal_moves:
                return mv_q
        except ValueError:
            pass

    t = normalizar_fala(bruto)
    legais = list(board.legal_moves)

    # 2) roque
    if "roque" in t:
        grande = "grande" in t or "longo" in t or "lado da dama" in t
        for mv in legais:
            if board.is_castling(mv):
                eh_grande = chess.square_file(mv.to_square) == 2
                if eh_grande == grande:
                    return mv
        raise LanceInvalido("Agora não dá para fazer o roque " + ("grande." if grande else "pequeno."))

    palavras = t.split()
    casas = re.findall(r"\b([a-h][1-8])\b", t)
    # a peça que anda é a citada ANTES da casa de destino ("e8 vira cavalo" é promoção)
    antes_destino = t[:t.rfind(casas[-1])] if casas else t
    tipo = None
    for p in antes_destino.split():
        if p in PALAVRA_PECA:
            tipo = PALAVRA_PECA[p]
            break
    captura = any(p in ("come", "comer", "captura", "toma", "x", "pega") for p in palavras) or "x" in t.replace(" ", "")
    # promoção: "e8 dama", "vira cavalo", "promove a torre" — peça citada DEPOIS da casa de destino
    promocao = None
    m = re.search(r"\b[a-h][1-8]\b(.*)$", t)
    if m:
        for p in m.group(1).split():
            if p in PALAVRA_PECA and PALAVRA_PECA[p] not in (chess.PAWN, chess.KING):
                promocao = PALAVRA_PECA[p]
    # coluna de origem: "peão do e come d5", "cavalo de b vai d2"
    coluna_origem = None
    m = re.search(r"\b(?:de|do|da)\s+([a-h])\b(?![1-8])", t)
    if m:
        coluna_origem = chess.FILE_NAMES.index(m.group(1))

    if not casas:
        raise LanceInvalido("Não entendi para qual casa. Fala a peça e a casa, tipo 'cavalo f3'.")
    destino = chess.parse_square(casas[-1])
    origem = chess.parse_square(casas[-2]) if len(casas) >= 2 else None
    if tipo is None and origem is None and not captura:
        tipo = chess.PAWN   # "e4" sozinho já foi pelo SAN; aqui é algo como "peao e4" sem a palavra

    candidatos = []
    for mv in legais:
        if mv.to_square != destino:
            continue
        if origem is not None and mv.from_square != origem:
            continue
        peca = board.piece_at(mv.from_square)
        if tipo is not None and origem is None and peca.piece_type != tipo:
            continue
        if coluna_origem is not None and chess.square_file(mv.from_square) != coluna_origem:
            continue
        if captura and not board.is_capture(mv):
            continue
        candidatos.append(mv)

    # promoção: fica só com a peça pedida (ou dama)
    if any(mv.promotion for mv in candidatos):
        quer = promocao or chess.QUEEN
        candidatos = [mv for mv in candidatos if mv.promotion == quer]

    if len(candidatos) == 1:
        return candidatos[0]
    if not candidatos:
        nome = NOME_PECA[tipo] if tipo is not None else "nenhuma peça"
        raise LanceInvalido(f"Esse lance não pode: {nome} não vai para {chess.square_name(destino)} agora.")
    origens = " ou ".join(sorted({chess.square_name(mv.from_square) for mv in candidatos}))
    raise LanceInvalido(f"Tem mais de uma peça que vai para {chess.square_name(destino)}: de {origens}. Qual?")


# ---------------------------------------------------------------- adversário simples

# bônus pequeno por posição (centro), do ponto de vista das brancas
_CENTRO = [0, 1, 2, 3, 3, 2, 1, 0]


def _bonus(tipo: int, casa: int, cor: bool) -> int:
    f, r = chess.square_file(casa), chess.square_rank(casa)
    if cor == chess.BLACK:
        r = 7 - r
    if tipo == chess.PAWN:
        return r * 6 + (_CENTRO[f] * 4 if 2 <= r <= 4 else 0)
    if tipo in (chess.KNIGHT, chess.BISHOP):
        return (_CENTRO[f] + _CENTRO[r]) * 5 - (12 if r == 0 else 0)
    if tipo == chess.KING:
        return 10 if r == 0 and f in (1, 2, 6) else 0
    return 0


def avaliar_material(board: chess.Board) -> int:
    """Centipeões do ponto de vista de quem joga agora."""
    total = 0
    for casa, peca in board.piece_map().items():
        v = VALOR[peca.piece_type] + _bonus(peca.piece_type, casa, peca.color)
        total += v if peca.color == chess.WHITE else -v
    return total if board.turn == chess.WHITE else -total


def _ordenar(board: chess.Board, lances):
    def chave(mv):
        if board.is_capture(mv):
            vitima = board.piece_at(mv.to_square)
            atacante = board.piece_at(mv.from_square)
            return -(VALOR[vitima.piece_type] if vitima else 100) * 10 + VALOR[atacante.piece_type] // 100
        return 1000 if not mv.promotion else -9000
    return sorted(lances, key=chave)


class AdversarioSimples:
    """Busca alfa-beta curta (1 a 3 lances) com material + captura até acalmar. Leve."""

    LIMITE_NOS = 25000

    def __init__(self, nivel: str = "medio", semente: Optional[int] = None):
        self.nivel = nivel_valido(nivel)
        self.rng = random.Random(semente)
        self.nos = 0

    def _quieto(self, board, alfa, beta, prof):
        self.nos += 1
        parado = avaliar_material(board)
        if parado >= beta or prof == 0:
            return parado
        alfa = max(alfa, parado)
        for mv in _ordenar(board, [m for m in board.legal_moves if board.is_capture(m)]):
            board.push(mv)
            v = -self._quieto(board, -beta, -alfa, prof - 1)
            board.pop()
            if v >= beta:
                return v
            alfa = max(alfa, v)
        return alfa

    def _negamax(self, board, prof, alfa, beta, ply):
        self.nos += 1
        if board.is_checkmate():
            return -MATE + ply
        if board.is_stalemate() or board.is_insufficient_material() or board.can_claim_threefold_repetition():
            return 0
        if prof == 0 or self.nos > self.LIMITE_NOS:
            return self._quieto(board, alfa, beta, 4)
        melhor = -MATE * 2
        for mv in _ordenar(board, board.legal_moves):
            board.push(mv)
            v = -self._negamax(board, prof - 1, -beta, -alfa, ply + 1)
            board.pop()
            if v > melhor:
                melhor = v
            alfa = max(alfa, v)
            if alfa >= beta:
                break
        return melhor

    def pontuar(self, board: chess.Board, prof: int):
        """[(nota, lance)] do ponto de vista de quem joga."""
        b = board.copy(stack=False)
        notas = []
        for mv in _ordenar(b, b.legal_moves):
            b.push(mv)
            v = -self._negamax(b, prof - 1, -MATE * 2, MATE * 2, 1)
            b.pop()
            notas.append((v, mv))
        notas.sort(key=lambda x: x[0], reverse=True)
        return notas

    def escolher(self, board: chess.Board) -> chess.Move:
        cfg = NIVEIS[self.nivel]
        self.nos = 0
        notas = self.pontuar(board, cfg["profundidade"])
        if not notas:
            raise ValueError("sem lances")
        if cfg["aleatorio"] and self.rng.random() < cfg["aleatorio"]:
            return self.rng.choice(notas)[1]
        melhor = notas[0][0]
        folga = cfg["folga"]
        parecidos = [mv for v, mv in notas if v >= melhor - folga]
        return self.rng.choice(parecidos)

    def avaliar(self, board: chess.Board) -> int:
        """Centipeões do ponto de vista das BRANCAS."""
        if board.is_checkmate():
            return -MATE if board.turn == chess.WHITE else MATE
        if board.is_game_over():
            return 0
        self.nos = 0
        v = self.pontuar(board, 1)[0][0]
        return v if board.turn == chess.WHITE else -v


# ---------------------------------------------------------------- Stockfish

def caminho_stockfish() -> Optional[str]:
    for nome in ("stockfish", "/usr/games/stockfish"):
        achou = shutil.which(nome)
        if achou:
            return achou
    return None


class MotorStockfish:
    """Um processo só para jogar e para analisar; a trava põe um pedido de cada vez
    (o python-chess não aceita dois comandos ao mesmo tempo no mesmo motor)."""

    def __init__(self, caminho: str, nivel: str = "medio"):
        from plataforma import sistema as plat_sistema
        comando = plat_sistema.prioridade_baixa([caminho], 10)
        self.trava = threading.Lock()
        self.engine = chess.engine.SimpleEngine.popen_uci(comando)
        self.engine.configure({"Threads": 1, "Hash": 16})
        self.mudar_nivel(nivel)

    def mudar_nivel(self, nivel: str):
        self.nivel = nivel_valido(nivel)
        with self.trava:
            self.engine.configure({"Skill Level": NIVEIS[self.nivel]["skill"]})

    def escolher(self, board: chess.Board) -> chess.Move:
        with self.trava:
            return self.engine.play(board, chess.engine.Limit(time=TEMPO_LANCE)).move

    def melhor(self, board: chess.Board) -> chess.Move:
        """Para a dica: força total por um instante."""
        with self.trava:
            self.engine.configure({"Skill Level": 20})
            try:
                return self.engine.play(board, chess.engine.Limit(time=TEMPO_LANCE)).move
            finally:
                self.engine.configure({"Skill Level": NIVEIS[self.nivel]["skill"]})

    def analisar(self, board: chess.Board, tempo: float = TEMPO_AVALIAR):
        """(centipeões a favor de quem joga, melhor lance) com limite curto de tempo."""
        with self.trava:
            info = self.engine.analyse(board, chess.engine.Limit(time=tempo))
        pv = info.get("pv") or [None]
        return info["score"].pov(board.turn).score(mate_score=MATE), pv[0]

    def avaliar(self, board: chess.Board) -> int:
        if board.is_game_over():
            return AdversarioSimples().avaliar(board)
        with self.trava:
            info = self.engine.analyse(board, chess.engine.Limit(time=TEMPO_AVALIAR))
        return info["score"].white().score(mate_score=MATE)

    def fechar(self):
        try:
            self.engine.quit()
        except Exception:
            try:
                self.engine.close()
            except Exception:
                pass


# ---------------------------------------------------------------- partida

@dataclass
class Jogada:
    ok: bool
    mensagem: str                    # o que o Atlas fala
    san: str = ""
    uci: str = ""
    falado: str = ""
    comentario: str = ""
    dados: dict = field(default_factory=dict)
    antes: Optional[chess.Board] = None  # posição antes do lance (para a análise)


class Partida:
    """Uma partida usuário × Atlas. Todos os métodos são protegidos por trava (thread-safe)."""

    def __init__(self, cor_humano: str = "brancas", nivel: str = "medio",
                 usar_stockfish: bool = True, semente: Optional[int] = None):
        self.board = chess.Board()
        self.cor_humano = chess.BLACK if _sem_acento(str(cor_humano).lower()).startswith("pret") else chess.WHITE
        self.nivel = nivel_valido(nivel)
        self.usar_stockfish = usar_stockfish
        self.semente = semente
        self.trava = threading.RLock()
        self.abandonou: Optional[bool] = None    # cor de quem abandonou
        self._motor = None
        self._simples = AdversarioSimples(self.nivel, semente)
        self._analisador = None

    # --- motor (só abre quando precisa) ---
    @property
    def motor(self):
        if self._motor is None:
            caminho = caminho_stockfish() if self.usar_stockfish else None
            if caminho:
                try:
                    self._motor = MotorStockfish(caminho, self.nivel)
                except Exception:
                    self._motor = self._simples
            else:
                self._motor = self._simples
        return self._motor

    @property
    def usa_stockfish(self) -> bool:
        return isinstance(self._motor, MotorStockfish)

    def mudar_nivel(self, nivel: str):
        with self.trava:
            self.nivel = nivel_valido(nivel)
            self._simples.nivel = self.nivel
            if isinstance(self._motor, MotorStockfish):
                self._motor.mudar_nivel(self.nivel)

    def fechar(self):
        """Fecha o Stockfish (libera a CPU)."""
        with self.trava:
            if isinstance(self._motor, MotorStockfish):
                self._motor.fechar()
            self._motor = None
            self._analisador = None

    @property
    def analisador(self):
        """Analisador dos lances (comentario.py), com o mesmo motor da partida."""
        if self._analisador is None:
            from hud.miniapps.xadrez.comentario import Analisador
            m = self.motor
            self._analisador = Analisador(m if isinstance(m, MotorStockfish) else None)
        return self._analisador

    def analisar(self, antes: chess.Board, mv: chess.Move):
        """Analise do lance `mv` feito a partir de `antes` (não segura a trava)."""
        return self.analisador.analisar(antes, mv)

    # --- estado ---
    @property
    def vez_do_humano(self) -> bool:
        return self.board.turn == self.cor_humano

    @property
    def terminou(self) -> bool:
        return self.abandonou is not None or self.board.is_game_over(claim_draw=True)

    def estado(self) -> dict:
        with self.trava:
            b = self.board
            fim = self.terminou
            vencedor = None
            motivo = ""
            if self.abandonou is not None:
                vencedor = "atlas" if self.abandonou == self.cor_humano else "humano"
                motivo = "abandono"
            elif b.is_checkmate():
                vencedor = "humano" if b.turn != self.cor_humano else "atlas"
                motivo = "xeque-mate"
            elif fim:
                motivo = {chess.Termination.STALEMATE: "afogamento",
                          chess.Termination.INSUFFICIENT_MATERIAL: "material insuficiente",
                          chess.Termination.THREEFOLD_REPETITION: "repetição",
                          chess.Termination.FIFTY_MOVES: "regra dos 50 lances",
                          chess.Termination.FIVEFOLD_REPETITION: "repetição",
                          chess.Termination.SEVENTYFIVE_MOVES: "regra dos 75 lances",
                          }.get(b.outcome(claim_draw=True).termination, "empate")
            ultimo = ""
            if b.move_stack:
                mv = b.peek()
                antes = b.copy()
                antes.pop()
                ultimo = lance_falado(antes, mv)
            return {
                "vez": "humano" if self.vez_do_humano else "atlas",
                "cor_humano": "brancas" if self.cor_humano == chess.WHITE else "pretas",
                "nivel": self.nivel,
                "xeque": b.is_check(),
                "mate": b.is_checkmate(),
                "empate": fim and vencedor is None,
                "fim": fim,
                "vencedor": vencedor,
                "motivo": motivo,
                "lances": len(b.move_stack),
                "ultimo_lance": ultimo,
                "fen": b.fen(),
                "motor": "stockfish" if self.usa_stockfish else "simples",
            }

    def frase_estado(self) -> str:
        e = self.estado()
        if e["fim"]:
            if e["vencedor"] == "humano":
                return "Você ganhou! " + ("Eu abandonei." if e["motivo"] == "abandono" else "Xeque-mate, mandou bem!")
            if e["vencedor"] == "atlas":
                return "Você abandonou. Fica pra próxima!" if e["motivo"] == "abandono" else "Xeque-mate. Ganhei essa!"
            return f"Empate por {e['motivo']}."
        texto = "Sua vez." if e["vez"] == "humano" else "Minha vez."
        if e["xeque"]:
            texto = "Xeque! " + texto
        return texto

    # --- lances ---
    def jogar_humano(self, texto: str) -> Jogada:
        """Aplica o lance do usuário (texto ou UCI). Não joga pelo Atlas."""
        with self.trava:
            if self.terminou:
                return Jogada(False, "A partida já acabou. " + self.frase_estado())
            if not self.vez_do_humano:
                return Jogada(False, "Calma, agora é a minha vez.")
            try:
                mv = interpretar_lance(self.board, texto)
            except LanceInvalido as erro:
                return Jogada(False, str(erro))
            return self._aplicar(mv, do_humano=True)

    def jogar_atlas(self) -> Jogada:
        """O Atlas pensa e joga (até ~0,3 s com Stockfish)."""
        with self.trava:
            if self.terminou:
                return Jogada(False, self.frase_estado())
            if self.vez_do_humano:
                return Jogada(False, "Agora é a sua vez.")
            motor = self.motor
            copia = self.board.copy()
        # pensa fora da trava: a janela continua desenhando enquanto isso
        try:
            mv = motor.escolher(copia)
        except Exception:
            mv = self._simples.escolher(copia)
        with self.trava:
            if self.board.fen() != copia.fen():
                return Jogada(False, "A posição mudou enquanto eu pensava.")
            return self._aplicar(mv, do_humano=False)

    def _aplicar(self, mv: chess.Move, do_humano: bool) -> Jogada:
        """Só aplica (rápido): a análise com o motor fica para comentario.py, fora da trava."""
        antes = self.board.copy()
        falado = lance_falado(antes, mv)
        san = antes.san(mv)
        self.board.push(mv)
        comentario = comentar(antes, mv, self.board, do_humano)
        if do_humano:
            mensagem = comentario
        else:
            mensagem = f"Eu jogo {falado}." + (f" {comentario}" if comentario else "")
        if self.terminou:
            mensagem = (mensagem + " " + self.frase_estado()).strip()
        return Jogada(True, mensagem.strip(), san=san, uci=mv.uci(), falado=falado,
                      comentario=comentario, dados=self.estado(), antes=antes)

    def desfazer(self) -> Jogada:
        """Volta até ser a vez do usuário de novo (desfaz o lance dele e a resposta do Atlas)."""
        with self.trava:
            if self.abandonou is not None:
                self.abandonou = None
            if not self.board.move_stack:
                return Jogada(False, "Não tem lance para desfazer.")
            self.board.pop()
            while self.board.move_stack and not self.vez_do_humano:
                self.board.pop()
            if not self.vez_do_humano:   # o Atlas tinha começado de brancas
                return Jogada(True, "Voltei tudo. Minha vez de novo.", dados=self.estado())
            return Jogada(True, "Pronto, desfiz. Sua vez.", dados=self.estado())

    def abandonar(self) -> Jogada:
        with self.trava:
            if self.terminou:
                return Jogada(False, "A partida já tinha acabado.")
            self.abandonou = self.cor_humano
            return Jogada(True, "Tudo bem, você abandonou. Foi uma boa partida!", dados=self.estado())

    def dica(self) -> Jogada:
        with self.trava:
            if self.terminou or not self.vez_do_humano:
                return Jogada(False, "Agora não é a sua vez.")
            try:
                mv = self.motor.melhor(self.board) if isinstance(self.motor, MotorStockfish) \
                    else AdversarioSimples("medio").pontuar(self.board, 2)[0][1]
            except Exception:
                mv = AdversarioSimples("medio").pontuar(self.board, 2)[0][1]
            falado = lance_falado(self.board, mv)
            return Jogada(True, f"Tenta {falado}.", san=self.board.san(mv), uci=mv.uci(), falado=falado)

    # --- salvar / carregar ---
    def para_pgn(self) -> str:
        with self.trava:
            jogo = chess.pgn.Game.from_board(self.board)
            from config.ajustes import nome_usuario
            humano, atlas = nome_usuario() or "Você", "Atlas"
            jogo.headers["Event"] = f"{humano} × Atlas"
            jogo.headers["Date"] = date.today().strftime("%Y.%m.%d")
            jogo.headers["White"] = humano if self.cor_humano == chess.WHITE else atlas
            jogo.headers["Black"] = atlas if self.cor_humano == chess.WHITE else humano
            jogo.headers["AtlasNivel"] = self.nivel
            if self.abandonou is not None:
                jogo.headers["Result"] = "0-1" if self.abandonou == chess.WHITE else "1-0"
                jogo.headers["Termination"] = "abandono"
            else:
                jogo.headers["Result"] = self.board.result(claim_draw=True)
            return str(jogo)

    def salvar(self, caminho: Optional[Path] = None) -> Path:
        caminho = Path(caminho) if caminho else pasta_xadrez() / "ultima.pgn"
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(self.para_pgn() + "\n", encoding="utf-8")
        return caminho

    @classmethod
    def carregar(cls, caminho: Optional[Path] = None, usar_stockfish: bool = True) -> Optional["Partida"]:
        caminho = Path(caminho) if caminho else pasta_xadrez() / "ultima.pgn"
        if not caminho.exists():
            return None
        import io
        jogo = chess.pgn.read_game(io.StringIO(caminho.read_text(encoding="utf-8")))
        if jogo is None:
            return None
        cor = "pretas" if jogo.headers.get("White") == "Atlas" else "brancas"
        p = cls(cor, jogo.headers.get("AtlasNivel", "medio"), usar_stockfish)
        for mv in jogo.mainline_moves():
            p.board.push(mv)
        if jogo.headers.get("Termination") == "abandono":
            p.abandonou = chess.WHITE if jogo.headers.get("Result") == "0-1" else chess.BLACK
        return p


# ---------------------------------------------------------------- comentário (sem IA)

def comentar(antes: chess.Board, mv: chess.Move, depois: chess.Board, do_humano: bool) -> str:
    """Só os fatos do lance (captura, promoção, xeque, mate), sem motor e sem nota.
    O comentário de verdade (bom/erro/porquê) é o de comentario.py."""
    if depois.is_checkmate():
        return "Xeque-mate!"
    partes = []
    vitima = antes.piece_at(mv.to_square)
    if antes.is_en_passant(mv):
        vitima = chess.Piece(chess.PAWN, not antes.turn)
    if vitima:
        if do_humano:
            partes.append(f"Você comeu {nome_com_artigo(vitima.piece_type, 'meu')}.")
        else:
            partes.append(f"Comi {nome_com_artigo(vitima.piece_type, 'seu')}.")
    if mv.promotion and do_humano:
        partes.append(f"Virou {NOME_PECA[mv.promotion]}!")
    if depois.is_check():
        partes.append("Xeque!")
    return " ".join(partes)
