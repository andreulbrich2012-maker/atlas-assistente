"""Flashcards do modo estudo (Ultron), com repetição espaçada simples (caixas de Leitner).

Python puro. Cada assunto é um baralho em <DADOS>/estudos/<assunto>.json; cada resposta vai
também para <DADOS>/estudos/historico.jsonl (para ver o progresso depois).

Questões de múltipla escolha (o joguinho do modo estudo): montar_questao transforma um card
em pergunta com 2 a 4 alternativas (A–D). As erradas vêm de card.alternativas (o Haiku cria
junto com os cards); faltando, entram versos de OUTROS cards do mesmo baralho (os de tamanho
parecido primeiro), nunca iguais à resposta certa.

Caixas: o card começa na caixa 0. Acertou: sobe uma caixa e volta daqui a INTERVALOS[caixa]
dias. Errou: volta para a caixa 0 e repete ainda nesta sessão (vai para o fim da fila).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

PASTA_DADOS: Optional[Path] = None      # os testes trocam; None = config.ajustes.DADOS
INTERVALOS = [0, 1, 2, 4, 8, 16, 32]    # dias até rever, por caixa
MAX_CARDS = 30                          # por chamada de criar_flashcards
_trava = threading.Lock()


def pasta_estudos() -> Path:
    base = PASTA_DADOS
    if base is None:
        from config.ajustes import DADOS
        base = DADOS
    pasta = Path(base) / "estudos"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def _normal(texto: str) -> str:
    from executor.ferramentas._comum import normalizar
    return normalizar(texto)


def nome_arquivo(assunto: str) -> str:
    return (_normal(assunto).replace(" ", "-") or "geral")[:60] + ".json"


@dataclass
class Card:
    frente: str
    verso: str
    caixa: int = 0
    proxima: str = ""            # data ISO em que volta; "" = novo (já vale hoje)
    acertos: int = 0
    erros: int = 0
    visto: str = ""              # última vez que ele respondeu (data ISO)
    alternativas: list = field(default_factory=list)   # respostas ERRADAS plausíveis (distratores)

    def vence(self, hoje: dt.date) -> bool:
        return not self.proxima or dt.date.fromisoformat(self.proxima) <= hoje

    def responder(self, acertou: bool, hoje: dt.date):
        if acertou:
            self.acertos += 1
            self.caixa = min(self.caixa + 1, len(INTERVALOS) - 1)
        else:
            self.erros += 1
            self.caixa = 0
        self.proxima = (hoje + dt.timedelta(days=INTERVALOS[self.caixa])).isoformat()
        self.visto = hoje.isoformat()


@dataclass
class Baralho:
    assunto: str
    cards: list = field(default_factory=list)
    criado: str = ""

    @property
    def caminho(self) -> Path:
        return pasta_estudos() / nome_arquivo(self.assunto)

    def adicionar(self, cards: list) -> int:
        """Junta cards novos ([{frente, verso}]); ignora repetidos e vazios. Devolve quantos entraram."""
        existentes = {_normal(c.frente) for c in self.cards}
        novos = 0
        for c in cards[:MAX_CARDS]:
            if isinstance(c, Card):
                frente, verso, erradas = c.frente, c.verso, list(c.alternativas)
            elif isinstance(c, dict):
                frente, verso = str(c.get("frente", "")).strip(), str(c.get("verso", "")).strip()
                erradas = c.get("alternativas") or c.get("erradas") or []
            else:
                continue
            chave = _normal(frente)
            if not frente or not verso or chave in existentes:
                continue
            existentes.add(chave)
            self.cards.append(Card(frente[:300], verso[:400], alternativas=_limpar_erradas(erradas, verso)))
            novos += 1
        return novos

    def para_revisar(self, hoje: Optional[dt.date] = None) -> list:
        """Índices dos cards que vencem hoje: os mais difíceis (caixa baixa) primeiro."""
        hoje = hoje or dt.date.today()
        venc = [i for i, c in enumerate(self.cards) if c.vence(hoje)]
        return sorted(venc, key=lambda i: (self.cards[i].caixa, self.cards[i].proxima or "", i))

    def salvar(self):
        self.criado = self.criado or dt.date.today().isoformat()
        dados = {"assunto": self.assunto, "criado": self.criado,
                 "cards": [asdict(c) for c in self.cards]}
        destino = self.caminho
        tmp = destino.with_suffix(".tmp")
        with _trava:
            tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, destino)

    @classmethod
    def carregar(cls, assunto: str) -> Optional["Baralho"]:
        caminho = pasta_estudos() / nome_arquivo(assunto)
        if not caminho.exists():
            return None
        return cls._ler(caminho)

    @classmethod
    def _ler(cls, caminho: Path) -> Optional["Baralho"]:
        try:
            d = json.loads(caminho.read_text(encoding="utf-8"))
            cards = [Card(**{k: v for k, v in c.items() if k in Card.__dataclass_fields__})
                     for c in d.get("cards", [])]
            return cls(d.get("assunto") or caminho.stem, cards, d.get("criado", ""))
        except (OSError, ValueError, TypeError):
            return None

    @classmethod
    def abrir_ou_criar(cls, assunto: str) -> "Baralho":
        return cls.carregar(assunto) or cls(assunto.strip() or "geral")


def _limpar_erradas(erradas, verso: str) -> list:
    """Até 3 distratores únicos, curtos, diferentes da resposta certa."""
    if isinstance(erradas, str):
        erradas = [erradas]
    vistos = {_normal(verso)}
    saida = []
    for e in erradas if isinstance(erradas, (list, tuple)) else []:
        e = str(e).strip()[:200]
        if e and _normal(e) not in vistos:
            vistos.add(_normal(e))
            saida.append(e)
    return saida[:3]


LETRAS = "ABCD"


@dataclass
class Questao:
    pergunta: str
    opcoes: list                 # 2 a 4 textos, na ordem A, B, C, D
    certa: int                   # índice da certa em opcoes
    card: int                    # índice do card no baralho
    assunto: str = ""
    numero: str = ""             # "3/10" (card da vez na rodada), para o cabeçalho

    @property
    def letra_certa(self) -> str:
        return LETRAS[self.certa]

    def para_dict(self) -> dict:
        return {"pergunta": self.pergunta, "opcoes": list(self.opcoes), "certa": self.certa,
                "letra_certa": self.letra_certa, "card": self.card, "assunto": self.assunto, "numero": self.numero}


def distratores(baralho: Baralho, indice: int, rng=None, n: int = 3) -> list:
    """As alternativas erradas do card: as dele primeiro; o resto, versos de outros cards
    do mesmo baralho (tamanho parecido primeiro, com um pouco de sorte)."""
    import random as _random
    rng = rng or _random.Random()
    card = baralho.cards[indice]
    usados = {_normal(card.verso)}
    saida = []
    for e in card.alternativas:
        if _normal(e) not in usados and len(saida) < n:
            usados.add(_normal(e))
            saida.append(e)
    if len(saida) < n:
        outros = [c.verso for i, c in enumerate(baralho.cards) if i != indice]
        rng.shuffle(outros)
        outros.sort(key=lambda v: abs(len(v) - len(card.verso)) // 12)    # estável: sorte entre parecidos
        for v in outros:
            if len(saida) >= n:
                break
            if _normal(v) not in usados:
                usados.add(_normal(v))
                saida.append(v)
    return saida


def montar_questao(baralho: Baralho, indice: int, rng=None) -> Questao:
    """O card `indice` como questão de múltipla escolha (a certa numa posição sorteada)."""
    import random as _random
    rng = rng or _random.Random()
    card = baralho.cards[indice]
    erradas = distratores(baralho, indice, rng)
    opcoes = erradas + [card.verso]
    rng.shuffle(opcoes)
    return Questao(card.frente, opcoes, opcoes.index(card.verso), indice, baralho.assunto)


def listar_baralhos(hoje: Optional[dt.date] = None) -> list:
    """[{assunto, cards, para_hoje}] de todos os baralhos guardados."""
    hoje = hoje or dt.date.today()
    saida = []
    for caminho in sorted(pasta_estudos().glob("*.json")):
        b = Baralho._ler(caminho)
        if b is not None:
            saida.append({"assunto": b.assunto, "cards": len(b.cards),
                          "para_hoje": len(b.para_revisar(hoje))})
    return saida


def achar_baralho(pedido: str) -> Optional[Baralho]:
    """Acha o baralho pelo nome falado ("o de biologia" -> "Biologia celular")."""
    b = Baralho.carregar(pedido)
    if b is not None:
        return b
    palavras = set(_normal(pedido).split()) - {"o", "a", "de", "do", "da", "sobre", "baralho"}
    melhor, nota = None, 0
    for caminho in pasta_estudos().glob("*.json"):
        cand = Baralho._ler(caminho)
        if cand is None:
            continue
        n = len(palavras & set(_normal(cand.assunto).split()))
        if n > nota:
            melhor, nota = cand, n
    return melhor


class Sessao:
    """Uma rodada de estudo: fila de cards, o card na tela e se ele está virado."""

    def __init__(self, baralho: Baralho, hoje: Optional[dt.date] = None, todos: bool = False):
        self.baralho = baralho
        self.hoje = hoje or dt.date.today()
        self.fila = list(range(len(baralho.cards))) if todos else baralho.para_revisar(self.hoje)
        self.pos = 0
        self.virado = False
        self.acertos = 0
        self.erros = 0

    @property
    def card(self) -> Optional[Card]:
        if self.pos < len(self.fila):
            return self.baralho.cards[self.fila[self.pos]]
        return None

    @property
    def terminou(self) -> bool:
        return self.card is None

    @property
    def indice(self) -> Optional[int]:
        """Índice no baralho do card da vez."""
        return self.fila[self.pos] if self.pos < len(self.fila) else None

    def virar(self) -> Optional[Card]:
        self.virado = not self.virado if self.card else False
        return self.card

    def proximo(self) -> Optional[Card]:
        if self.pos < len(self.fila):
            self.pos += 1
        self.virado = False
        return self.card

    def marcar(self, acertou: bool) -> Optional[Card]:
        """Registra a resposta do card atual, guarda e passa para o próximo."""
        c = self.card
        if c is None:
            return None
        c.responder(acertou, self.hoje)
        if acertou:
            self.acertos += 1
        else:
            self.erros += 1
            self.fila.append(self.fila[self.pos])     # errou: pergunta de novo no fim
        self.baralho.salvar()
        _historico(self.baralho.assunto, c, acertou)
        return self.proximo()

    def placar(self) -> dict:
        return {"assunto": self.baralho.assunto, "card": min(self.pos + 1, len(self.fila)),
                "total": len(self.fila), "acertos": self.acertos, "erros": self.erros,
                "terminou": self.terminou}


def _historico(assunto: str, card: Card, acertou: bool):
    linha = {"quando": dt.datetime.now().isoformat(timespec="seconds"), "assunto": assunto,
             "frente": card.frente, "acertou": acertou, "caixa": card.caixa}
    try:
        with _trava, open(pasta_estudos() / "historico.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    except OSError:
        pass
