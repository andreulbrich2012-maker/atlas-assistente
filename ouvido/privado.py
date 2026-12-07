"""Modo privado (microfone mudo): o Atlas para de ouvir de verdade.

Liga com:  "Atlas, para de ouvir" / "modo privado" (frase reconhecida no núcleo, sem passar
           pelo Haiku), a ferramenta modo_privado (o Haiku, para outros jeitos de pedir),
           o atalho Super+Shift+M (GNOME → `atlas.sh privado`) ou o celular/relógio.
Desliga com: tecla Home, Super+Shift+M, celular/relógio (protocolo "privado" ou a ferramenta
           pelo chat). NUNCA por voz: ele não ouve.

Enquanto mudo, o núcleo fecha o stream do microfone (nem palavra de ativação, nem palmas, nem
corte); alarmes, timers e lembretes continuam tocando e falando (o despertador, que só parava
com 3 palmas, passa a parar no clique da ilha ou na tecla Home). Depois de 1 h mudo, um
lembrete curto aparece só na ilha ("Ainda estou no modo privado"), e de novo a cada hora.

Este módulo só guarda o estado e conversa com quem liga/desliga; quem fecha o microfone é o
núcleo (nucleo/principal.py), que se registra com `ligar_controle`.
"""
from __future__ import annotations

import logging
import re
import threading
import time

from executor.contrato import Ferramenta, Nivel, Resultado

log = logging.getLogger("atlas.privado")

LEMBRETE_DEPOIS = 60 * 60       # s mudo até o primeiro lembrete na ilha (e entre os seguintes)
TEXTO_ILHA = "Modo privado · não estou ouvindo"
TEXTO_LEMBRETE = "Ainda estou no modo privado"
FRASE_ENTRAR = "Parei de ouvir. Volto na tecla Home."

PEDIDO = re.compile(
    r"\b(modo privado|modo surdo|modo mudo|para(r)? de (me )?ouvir|p[aá]ra de (me )?escutar|"
    r"parar de escutar|n[aã]o (me )?(ou[cç]a|escute) mais|desliga (o )?(seu )?microfone|"
    r"(fica|fique) surdo|tampa (os|o) ouvidos?)\b", re.I)


def e_pedido(texto: str) -> bool:
    """A frase é um pedido para entrar no modo privado? (curta, sem ser pergunta sobre ele)"""
    texto = (texto or "").strip()
    if not texto or len(texto.split()) > 10:
        return False
    if texto.endswith("?") and not re.search(r"\b(pode|podia|consegue)\b", texto, re.I):
        return False                    # "o que é o modo privado?" não liga
    return bool(PEDIDO.search(texto))


class ControlePrivado:
    """Estado do modo privado e o relógio do lembrete. O núcleo passa as funções de verdade."""

    def __init__(self, ao_entrar=None, ao_sair=None, ao_lembrar=None,
                 lembrete: float = LEMBRETE_DEPOIS, relogio=time.time):
        self.ao_entrar = ao_entrar or (lambda motivo: None)
        self.ao_sair = ao_sair or (lambda motivo: None)
        self.ao_lembrar = ao_lembrar or (lambda horas: None)
        self.lembrete = lembrete
        self.relogio = relogio
        self.ligado = False
        self.desde = 0.0
        self._trava = threading.Lock()
        self._timer = None

    def entrar(self, motivo: str = "") -> bool:
        with self._trava:
            if self.ligado:
                return False
            self.ligado = True
            self.desde = self.relogio()
            self._agendar_lembrete(1)
        log.info("Modo privado ligado (%s): microfone desligado.", motivo or "?")
        self.ao_entrar(motivo)
        return True

    def sair(self, motivo: str = "") -> bool:
        with self._trava:
            if not self.ligado:
                return False
            self.ligado = False
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            minutos = (self.relogio() - self.desde) / 60
        log.info("Modo privado desligado (%s) depois de %.0f min.", motivo or "?", minutos)
        self.ao_sair(motivo)
        return True

    def alternar(self, motivo: str = "") -> bool:
        """Liga se estava desligado e vice-versa. Devolve o estado novo."""
        if self.ligado:
            self.sair(motivo)
        else:
            self.entrar(motivo)
        return self.ligado

    def _agendar_lembrete(self, horas: int):
        if self.lembrete <= 0:
            return
        self._timer = threading.Timer(self.lembrete, self._lembrar, args=(horas,))
        self._timer.daemon = True
        self._timer.start()

    def _lembrar(self, horas: int):
        with self._trava:
            if not self.ligado:
                return
            self._agendar_lembrete(horas + 1)
        try:
            self.ao_lembrar(horas)
        except Exception:
            log.exception("lembrete do modo privado")


# ------------------------------------------------------------------ o controle do núcleo
_controle: ControlePrivado | None = None


def ligar_controle(c: ControlePrivado | None):
    global _controle
    _controle = c


def controle() -> ControlePrivado | None:
    return _controle


# ------------------------------------------------------------------ ferramenta
def modo_privado(ligar: bool = True) -> Resultado:
    c = controle()
    if c is None:
        return Resultado(False, "O modo privado não está disponível agora.")
    if ligar:
        if c.ligado:
            return Resultado(True, "Já estou no modo privado.", verificado=True)
        c.entrar("ferramenta")
        return Resultado(True, "Modo privado ligado: o microfone foi desligado. Responda só: '"
                         + FRASE_ENTRAR + "'", verificado=c.ligado)
    if not c.ligado:
        return Resultado(True, "O modo privado já estava desligado; estou ouvindo.", verificado=True)
    c.sair("ferramenta")
    return Resultado(True, "Modo privado desligado: voltei a ouvir.", verificado=not c.ligado)


FERRAMENTAS = [
    Ferramenta(
        nome="modo_privado",
        descricao="Liga o modo privado (microfone mudo: você para de ouvir tudo, até a palavra "
                  "de ativação) quando o usuário pedir privacidade ('para de ouvir', 'modo "
                  "privado', 'não escuta agora'). Volta com ligar=false, pela tecla Home, pelo "
                  "atalho Super+Shift+M ou pelo celular.",
        parametros={"type": "object", "properties": {
            "ligar": {"type": "boolean", "description": "true liga (padrão), false desliga."}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=modo_privado, tempo_maximo=5, tags=["sistema"]),
]
