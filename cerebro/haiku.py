"""Conversa com o Claude Haiku em streaming, entregando a resposta frase por frase.

A voz começa a falar a primeira frase enquanto o resto ainda está chegando.
"""
import logging
import re
import time

import anthropic

from config import ajustes
from memoria import memoria

log = logging.getLogger("atlas.haiku")

FIM_FRASE = re.compile(r"(.+?[.!?…:;])(\s+|$)", re.S)
HISTORICO_MAX = 20           # mensagens guardadas na conversa atual
CONVERSA_ESFRIA = 15 * 60    # segundos sem falar: começa conversa nova


class Haiku:
    def __init__(self):
        self.cliente = anthropic.Anthropic(timeout=30, max_retries=2)
        self.historico = []
        self.arquivadas = 0          # quantas mensagens do histórico já foram para a memória
        self.ultima = 0.0

    def para_arquivar(self) -> list:
        """Mensagens desta conversa que a memória ainda não leu."""
        novas = self.historico[self.arquivadas:]
        self.arquivadas = len(self.historico)
        return novas

    def responder(self, pergunta: str):
        """Gera as frases da resposta, uma de cada vez."""
        if time.time() - self.ultima > CONVERSA_ESFRIA:
            self.historico = []
            self.arquivadas = 0
        self.ultima = time.time()
        self.historico.append({"role": "user", "content": pergunta})
        mensagens = self.historico[-HISTORICO_MAX:]
        while mensagens and mensagens[0]["role"] != "user":
            mensagens = mensagens[1:]

        sistema = ajustes.PERSONALIDADE + "\nAgora são " + time.strftime("%H:%M de %d/%m/%Y") + "."
        try:
            from config import primeiro_uso
            sistema += ("\n" + primeiro_uso.sobre_idade()).rstrip()
        except Exception:
            pass
        try:
            sistema += "\n\n" + memoria.contexto()
        except Exception:
            log.exception("Não consegui ler a memória")
        completo, buffer = "", ""
        try:
            with self.cliente.messages.stream(
                model=ajustes.MODELO_CONVERSA,
                max_tokens=600,
                # conversa de voz: sem raciocínio longo, a primeira frase sai mais rápido
                thinking={"type": "disabled"},
                system=sistema,
                messages=mensagens,
            ) as fluxo:
                for pedaco in fluxo.text_stream:
                    buffer += pedaco
                    completo += pedaco
                    while True:
                        m = FIM_FRASE.match(buffer)
                        # espera frases com pelo menos ~20 letras, para a voz não soar picada
                        if not m or (len(m.group(1)) < 20 and len(buffer) < 200):
                            break
                        yield limpar(m.group(1))
                        buffer = buffer[m.end():]
            if buffer.strip():
                yield limpar(buffer)
        finally:
            if completo.strip():
                self.historico.append({"role": "assistant", "content": completo.strip()})
            else:
                self.historico.pop()          # pergunta sem resposta não fica no histórico


def limpar(texto: str) -> str:
    """Tira markdown e símbolos que a voz leria em voz alta."""
    texto = re.sub(r"[*_#`>|]", "", texto)
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()
