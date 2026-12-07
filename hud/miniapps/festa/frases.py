"""Comentários curtinhos e locais do Atlas durante os joguinhos (sem Haiku, sem coordenadas).

O Haiku comenta de verdade quando o usuário fala (ele recebe o contexto do jogo). Estas frases
só cobrem os lances feitos com o mouse, e com moderação: começo, fim e lance que chamou
atenção, nunca mais de uma a cada INTERVALO segundos (o fim sempre fala).
"""
from __future__ import annotations

import random
from typing import Optional

INTERVALO = 14.0          # s entre comentários de lance (fim e começo não contam)
CHANCE_LANCE = 0.45       # nem todo lance bom/ruim vira comentário

FRASES = {
    "comecou": ["Bora! Valendo.", "Vamos ver quem manda nessa.", "Pode vir, tô preparado.",
                "Prepara que hoje eu tô inspirado.", "Valendo a honra!"],
    "humano_boa": ["Boa jogada!", "Opa, essa foi boa.", "Eita, essa eu não vi vindo.",
                  "Hum, tá jogando sério hoje.", "Caramba, mandou bem."],
    "humano_ruim": ["Hmm, tem certeza disso?", "Obrigado pelo presente!", "Ih, deu mole.",
                   "Vou fingir que não vi essa.", "Essa vai doer, hein."],
    "atlas_boa": ["Toma essa!", "Hehe, essa foi minha.", "Tá vendo? Eu treino.",
                  "Gostou dessa?"],
    "humano_venceu": ["Você ganhou! Tá bom, tá bom, foi merecido.", "Ganhou! Revanche?",
                     "Ah não! Essa eu quero de volta.", "Parabéns, campeão. Revanche já."],
    "atlas_venceu": ["Ganhei! Quer revanche?", "Vitória minha! Mais uma?",
                     "Essa foi minha. Bora de novo?", "Ganhei, mas foi suado."],
    "empate": ["Empate! Ninguém perde a pose.", "Deu empate. Desempata?"],
    "juntos": ["Conseguimos! Que dupla.", "Fechou! Time bom é assim."],
    "nao_deu": ["Não deu dessa vez. Tenta de novo comigo?"],
}


class Comentarista:
    def __init__(self, rng: Optional[random.Random] = None, relogio=None):
        import time
        self.rng = rng or random.Random()
        self.relogio = relogio or time.monotonic
        self.ultima = -1e9

    def frase(self, chave: str) -> str:
        return self.rng.choice(FRASES[chave])

    def do_evento(self, jogo, ev) -> str:
        """Comentário para depois de um lance (vazio = fica quieto)."""
        if jogo.terminou:
            self.ultima = self.relogio()
            if jogo.cooperativo:
                return self.frase("juntos" if jogo.vencedor == "juntos" else "nao_deu")
            return self.frase({"humano": "humano_venceu", "atlas": "atlas_venceu"}.get(
                jogo.vencedor, "empate"))
        if ev is None or not ev.qualidade:
            return ""
        if self.relogio() - self.ultima < INTERVALO or self.rng.random() > CHANCE_LANCE:
            return ""
        chave = f"{'humano' if ev.quem == 'humano' else 'atlas'}_{ev.qualidade}"
        if chave not in FRASES:
            return ""
        self.ultima = self.relogio()
        return self.frase(chave)
