"""O modo em que o Atlas ouve sem precisar chamar: "conversa" (livre) ou "estudo" (Ultron).

Python puro (o relógio é trocável nos testes). O núcleo pergunta:
  ativo / nome           para o modo_conversa (ouve sem "Atlas")
  tocar()                alguém falou (o usuário ou o Atlas): zera o relógio do silêncio
  expirou()              3 min sem ninguém falar: sai sozinho
  e_saida(texto)         "chega de conversa", "acabou o estudo", "pode parar", tchau...
"""
from __future__ import annotations

import re
import threading
import time
from typing import Callable, Optional

SILENCIO_MAXIMO = 3 * 60        # s sem ninguém falar: sai do modo

MODOS = ("conversa", "estudo")

# frases de saída que valem nos dois modos (curtas; a despedida comum do núcleo também vale)
_SAIR_COMUM = (r"chega de (conversa|papo|estudar|estudo)|pode parar|para (o|de) modo|"
               r"sai(r)? do modo|desliga o modo|fim do modo|encerra(r)? (o modo|a conversa|o estudo)|"
               r"vamos parar")
_SAIR_ESTUDO = (r"(acabou|terminou|chega|fim) (o |do |de )?(estudo|estudar)|"
                r"sai(r)? do (modo )?(estudo|ultron)|para(r)? de estudar|"
                r"desliga o (modo )?ultron|modo ultron desligado")
_SAIR_CONVERSA = r"(acabou|chega|fim) (a |da |de )?conversa|para(r)? de conversar"

SAIDA = {
    "conversa": re.compile(rf"\b({_SAIR_COMUM}|{_SAIR_CONVERSA})\b", re.I),
    "estudo": re.compile(rf"\b({_SAIR_COMUM}|{_SAIR_ESTUDO})\b", re.I),
}

NOTA_CONVERSA = (
    "## Modo conversa livre (ativo)\n"
    "O usuário disse \"vamos conversar\": o mapinha está aberto com você andando nele e você ouve "
    "tudo sem ele chamar \"Atlas\". Converse de verdade, como amigo: reaja, comente, pergunte de "
    "volta e puxe assunto quando a conversa morrer, sempre em 1 ou 2 frases faladas. Se a fala "
    "claramente não for com você (ele falando com outra pessoa, TV, jogo, barulho), responda só "
    "a etiqueta [neutro] e mais nada, para ficar quieto. Ele sai dizendo tchau, \"chega de "
    "conversa\" ou \"pode parar\" (use parar_conversa se ele pedir para sair de outro jeito).")

NOTA_ULTRON = (
    "## MODO ULTRON (estudo) ativo\n"
    "Agora você está no modo de estudo: fica vermelho e sério. Sem piadas, sem brincadeira, sem "
    "provocar e sem falar da amizade. Seja focado, objetivo e preciso: antes de responder, "
    "raciocine com cuidado (em silêncio) e confira o que vai dizer; prefira estar certo a ser "
    "rápido, e se não tiver certeza, diga. Explique o essencial em poucas frases faladas e "
    "termine com uma pergunta curta para o usuário fixar quando fizer sentido. Use as emoções "
    "[neutro], [pensando] ou [feliz] (só quando ele acertar).\n"
    "Jogo de questões: o mapinha (monitor da direita) mostra a gotinha vermelha jogando uma "
    "fase; nos checkpoints o jogo PAUSA e aparece uma questão de múltipla escolha (A–D) feita do "
    "baralho aberto. Quando o assunto vier, gere de 5 a 12 cards com criar_flashcards (frente = "
    "pergunta curta; verso = resposta curta e correta; alternativas = 3 respostas ERRADAS mas "
    "plausíveis, do mesmo tipo e tamanho do verso). Para um baralho que já existe, use "
    "revisar_flashcards. A questão é lida em voz sozinha quando aparece: NÃO leia de novo. "
    "Quando ele responder FALANDO (\"é a B\", \"a segunda\", \"fotossíntese\", \"não sei\"), "
    "chame responder_questao com o que ele disse; acertou: comemore em poucas palavras; errou: "
    "diga a certa e explique em UMA frase. \"Deixa eu jogar\" = modo_jogo_estudo(quem=\"eu\"); "
    "\"joga você\" = modo_jogo_estudo(quem=\"atlas\"). O app do Claude fica no monitor da "
    "esquerda para ele pesquisar. \"Mostra os cards\" = mostrar_cards (aí vale o card simples: "
    "virar_card, marcar_card, proximo_card; mostrar_cards(liga=false) volta ao jogo). Ouve tudo "
    "sem \"Atlas\"; se a fala não for com você, responda só [neutro]. Ele sai com \"acabou o "
    "estudo\", \"sair do modo estudo\" ou tchau.")


class ModoLivre:
    def __init__(self, relogio: Callable[[], float] = time.monotonic):
        self.relogio = relogio
        self.nome: Optional[str] = None
        self.desde = 0.0
        self.ultima = 0.0
        self._trava = threading.Lock()

    @property
    def ativo(self) -> bool:
        return self.nome is not None

    def entrar(self, nome: str) -> Optional[str]:
        """Liga o modo (trocando o anterior). Devolve o modo que estava antes."""
        if nome not in MODOS:
            raise ValueError(f"modo desconhecido: {nome}")
        with self._trava:
            antes, self.nome = self.nome, nome
            self.desde = self.ultima = self.relogio()
            return antes

    def sair(self) -> Optional[str]:
        with self._trava:
            antes, self.nome = self.nome, None
            return antes

    def tocar(self):
        self.ultima = self.relogio()

    def silencio(self) -> float:
        return self.relogio() - self.ultima if self.ativo else 0.0

    def expirou(self) -> bool:
        return self.ativo and self.silencio() >= SILENCIO_MAXIMO

    def e_saida(self, texto: str) -> bool:
        """A fala pede para sair do modo ativo? (frase curta, não pergunta)"""
        if not self.ativo:
            return False
        return e_saida(self.nome, texto)

    def nota(self) -> str:
        """Texto para o prompt do Haiku enquanto o modo está ligado."""
        return {"conversa": NOTA_CONVERSA, "estudo": NOTA_ULTRON}.get(self.nome or "", "")


def e_saida(modo: str, texto: str) -> bool:
    texto = (texto or "").strip()
    if not texto or len(texto.split()) > 10 or texto.endswith("?"):
        return False
    padrao = SAIDA.get(modo)
    return bool(padrao and padrao.search(texto))
