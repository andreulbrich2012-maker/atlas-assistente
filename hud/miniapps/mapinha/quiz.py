"""A ponte entre o joguinho do modo estudo e os flashcards (Python puro, sem Qt).

O jogo (thread da tela) chega num ponto de questão e chama pedir(); a resposta chega por
responder(), de qualquer thread: do Haiku (o usuário falou "é a B") ou da janela (teclas 1–4,
A–D ou clique). O jogo lê resultado() a cada passo e anima: acertou = comemora e segue;
errou = a gotinha morre e volta ao checkpoint (e o card volta no fim da fila).

Cada resposta vai para a repetição espaçada do estudo.py (Sessao.marcar: caixa, data e
histórico), e o placar do estudo (acertos, erros, sequência) fica aqui.
"""
from __future__ import annotations

import random
import re
import threading
from typing import Callable, Optional

from hud.miniapps.mapinha import estudo
from hud.miniapps.mapinha.estudo import LETRAS, Questao

# "não sei", "pula", "passo": conta como erro (mostra a certa)
_NAO_SEI = re.compile(r"\b(nao sei|sei la|nem ideia|nao lembro|pula|passo|desisto)\b")
_LETRA = re.compile(r"^(?:(?:e|eh|acho que e|acho que|resposta|alternativa|letra|opcao|a resposta e)\s+)*"
                    r"(?:a\s+|o\s+|letra\s+|alternativa\s+)?([abcd1-4])"
                    r"(?:\s+(?:mesmo|ne|atlas|com certeza|certeza|eu acho|acho))*$")
_NUMEROS = {"um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3", "quatro": "4",
            "primeira": "1", "segunda": "2", "terceira": "3", "quarta": "4"}


def _normal(texto: str) -> str:
    from executor.ferramentas._comum import normalizar
    return normalizar(texto)


def interpretar(resposta, q: Questao) -> Optional[int]:
    """Qual alternativa ele escolheu: letra ("é a B", "b"), número (1–4, "a segunda") ou o
    texto da alternativa ("fotossíntese"). -1 = "não sei"; None = não deu para entender."""
    n = len(q.opcoes)
    if isinstance(resposta, int):
        return resposta if 0 <= resposta < n else None
    bruto = str(resposta or "").strip()
    if len(bruto) == 1 and bruto.upper() in LETRAS[:n]:
        return LETRAS.index(bruto.upper())
    t = _normal(bruto)
    if not t:
        return None
    if _NAO_SEI.search(t):
        return -1
    # o texto de uma alternativa (o mais longo que aparece inteiro vence)
    achou = [(len(_normal(o)), i) for i, o in enumerate(q.opcoes)
             if _normal(o) and (_normal(o) == t or (len(_normal(o)) >= 4 and _normal(o) in t))]
    if achou:
        return max(achou)[1]
    for palavra, num in _NUMEROS.items():
        t = re.sub(rf"\b{palavra}\b", num, t)
    m = _LETRA.match(t) or re.search(r"\b(?:letra|alternativa|opcao)\s+([abcd1-4])\b", t)
    if m:
        c = m.group(1)
        i = int(c) - 1 if c.isdigit() else "abcd".index(c)
        return i if i < n else None
    # parecido: a alternativa com mais palavras em comum (pelo menos metade das dela)
    palavras = set(t.split())
    melhor, nota = None, 0.0
    for i, o in enumerate(q.opcoes):
        po = {p for p in _normal(o).split() if len(p) > 2}
        if not po:
            continue
        s = len(po & palavras) / len(po)
        if s > nota:
            melhor, nota = i, s
    return melhor if nota >= 0.5 else None


class Quiz:
    def __init__(self, sessao: Callable[[], Optional[estudo.Sessao]],
                 rng: Optional[random.Random] = None):
        self._sessao = sessao                  # o ControleModos devolve a sessão aberta
        self.rng = rng or random.Random()
        self.atual: Optional[Questao] = None   # na tela esperando resposta
        self.ultimo: Optional[dict] = None     # o último resultado (a tela mostra certo/errado)
        self._pendente: Optional[dict] = None  # resultado que o jogo ainda não leu
        self.acertos = 0
        self.erros = 0
        self.sequencia = 0
        self.melhor = 0
        self.feitas = 0
        self.ao_perguntar: list = []           # funções(Questao): o Atlas lê em voz
        self.ao_responder: list = []           # funções(dict)
        self._trava = threading.RLock()

    # ------------------------------------------------------------ o jogo pede
    def pedir(self) -> Optional[Questao]:
        """Uma questão nova do card da vez (None = sem baralho ou acabou a rodada)."""
        with self._trava:
            if self.atual is not None:
                return self.atual
            s = self._sessao()
            if s is None or s.terminou or not s.baralho.cards:
                return None
            self.atual = estudo.montar_questao(s.baralho, s.indice, self.rng)
            pl = s.placar()
            self.atual.numero = f"{pl['card']}/{pl['total']}"
            self.ultimo = None
            q = self.atual
        for f in list(self.ao_perguntar):
            try:
                f(q)
            except Exception:
                pass
        return q

    def resultado(self) -> Optional[dict]:
        """O jogo consome a resposta (uma vez)."""
        with self._trava:
            r, self._pendente = self._pendente, None
            return r

    def cancelar(self):
        """Trocou de baralho (ou saiu) com questão na tela: some sem marcar nada."""
        with self._trava:
            if self.atual is not None:
                self._pendente = {"cancelada": True, "certo": True}
            self.atual = None

    def zerar(self):
        """Entrou no modo estudo de novo: placar do zero."""
        with self._trava:
            self.atual, self.ultimo, self._pendente = None, None, None
            self.acertos = self.erros = self.sequencia = self.melhor = self.feitas = 0

    # ------------------------------------------------------------ a resposta chega
    def responder(self, resposta) -> dict:
        """{ok, certo, escolhida, certa, ...}; ok=False se não tem questão ou não entendeu."""
        with self._trava:
            q = self.atual
            if q is None:
                return {"ok": False, "erro": "sem_questao"}
            i = interpretar(resposta, q)
            if i is None:
                return {"ok": False, "erro": "nao_entendi", "questao": q.para_dict()}
            certo = i == q.certa
            s = self._sessao()
            if s is not None and s.indice == q.card:
                s.marcar(certo)                 # repetição espaçada + histórico; errou: volta no fim
            self.feitas += 1
            if certo:
                self.acertos += 1
                self.sequencia += 1
                self.melhor = max(self.melhor, self.sequencia)
            else:
                self.erros += 1
                self.sequencia = 0
            r = {"ok": True, "certo": certo, "escolhida": i, "certa": q.certa,
                 "letra": LETRAS[i] if i >= 0 else "", "letra_certa": q.letra_certa,
                 "texto": q.opcoes[i] if i >= 0 else "", "texto_certo": q.opcoes[q.certa],
                 "pergunta": q.pergunta, "placar": self.placar()}
            self.ultimo = dict(r, opcoes=list(q.opcoes))
            self._pendente = r
            self.atual = None
        for f in list(self.ao_responder):
            try:
                f(r)
            except Exception:
                pass
        return r

    def placar(self) -> dict:
        return {"acertos": self.acertos, "erros": self.erros, "sequencia": self.sequencia,
                "melhor": self.melhor, "feitas": self.feitas}


def texto_para_ler(q: Questao) -> str:
    """O que o Atlas fala quando a questão aparece (curto)."""
    alternativas = ". ".join(f"{LETRAS[i]}: {o}" for i, o in enumerate(q.opcoes))
    return f"{q.pergunta} {alternativas}."
