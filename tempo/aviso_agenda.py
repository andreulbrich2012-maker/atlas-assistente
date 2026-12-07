"""Aviso da agenda: alguns minutos antes de cada compromisso, o Atlas fala sozinho
("Daqui a dez minutos tem a reunião com o Caio.") e mostra na ilha.

A agenda do Atlas é a tabela eventos (tempo/banco.py), tipo "compromisso" (ferramenta
marcar_compromisso do plugin agenda). Alarmes, timers e lembretes NÃO entram: eles já tocam na hora
(não duplicar). Usa o Agendador.antes_de, então não gasta CPU esperando.

Quantos minutos antes: o plugin "agenda" (plugins/exemplos/agenda, configuração "Avisar
antes") chama definir_minutos() quando liga e quando o usuário muda no app, sem reiniciar.
Sem o plugin vale preferencias.json "aviso_agenda_min" (padrão 10; 0 desliga).
O plugin também põe em DETALHES uma função que devolve o lugar ("no shopping") do compromisso.

Gancho simples para agenda de fora: sincronizar(eventos) grava compromissos externos no banco
local (sem repetir). O plugin agenda tem a sincronização completa (.ics do Google, Outlook e
Apple, com atualização e remoção pelo UID).
"""
import logging
import time

from tempo import banco
from tempo import horas

log = logging.getLogger("atlas.agenda")

PADRAO_MIN = 10
DETALHES = None              # função(ev) -> {"lugar": "no shopping"} (posta pelo plugin agenda)
_atual = None                # o último aviso ligado (o do Atlas)


def e_compromisso(ev: dict) -> bool:
    return ev.get("tipo") == "compromisso"


def filtro(minutos: float):
    """Compromisso criado com folga (criado em cima da hora não ganha aviso: ele acabou de marcar)."""
    antecedencia = minutos * 60

    def passa(ev: dict) -> bool:
        return e_compromisso(ev) and (ev.get("criado") or 0) < ev["quando"] - antecedencia
    return passa


def _lugar(ev: dict) -> str:
    if DETALHES is None:
        return ""
    try:
        return str((DETALHES(ev) or {}).get("lugar") or "").strip().rstrip(".")
    except Exception:
        log.exception("agenda: erro lendo o lugar")
        return ""


def frase(ev: dict, agora: float | None = None) -> str:
    """'Daqui a dez minutos tem dentista.' ou '... tem dentista, no shopping.'"""
    agora = time.time() if agora is None else agora
    falta = max(60.0, ev["quando"] - agora)
    minutos = round(falta / 60)
    quanto = horas.falar_duracao(minutos * 60)
    texto = (ev.get("texto") or "").strip().rstrip(".")
    lugar = _lugar(ev)
    onde = f", {lugar}" if lugar else ""
    if texto:
        return f"Daqui a {quanto} tem {texto}{onde}."
    return f"Daqui a {quanto} tem um compromisso na agenda{onde}."


def texto_ilha(ev: dict, agora: float | None = None) -> str:
    agora = time.time() if agora is None else agora
    minutos = max(1, round((ev["quando"] - agora) / 60))
    nome = (ev.get("texto") or "compromisso").strip()
    return f"Em {minutos} min: {nome}"


class _Aviso:
    """O aviso ligado num agendador; os minutos podem mudar depois (definir_minutos)."""

    def __init__(self, agendador, avisar, mostrar, minutos: float):
        self.agendador, self.avisar, self.mostrar = agendador, avisar, mostrar
        self.minutos = minutos
        self.registrado = False

    def registrar(self):
        if self.registrado:
            return
        self.registrado = True
        self.agendador.antes_de(lambda: max(0.0, self.minutos) * 60, self.passa, self.ao_chegar)

    def passa(self, ev: dict) -> bool:
        return self.minutos > 0 and filtro(self.minutos)(ev)

    def ao_chegar(self, ev):
        agora = self.agendador.relogio()
        f = frase(ev, agora)
        log.info("agenda: %s", f)
        if self.mostrar is not None:
            try:
                self.mostrar(texto_ilha(ev, agora))
            except Exception:
                log.exception("agenda: erro ao mostrar na ilha")
        self.avisar(f)


def ligar(agendador, avisar, mostrar=None, minutos: float | None = None) -> float:
    """Registra no agendador. avisar(frase) fala; mostrar(texto) põe na ilha (opcional).
    Devolve os minutos usados (0 = desligado; definir_minutos liga depois)."""
    global _atual
    if minutos is None:
        try:
            from config import preferencias
            minutos = preferencias.extra("aviso_agenda_min")
        except Exception:
            minutos = PADRAO_MIN
    minutos = float(minutos or 0)
    _atual = _Aviso(agendador, avisar, mostrar, minutos)
    if minutos <= 0:
        log.info("aviso da agenda desligado")
        return 0
    _atual.registrar()
    return minutos


def definir_minutos(minutos: float) -> bool:
    """Muda a antecedência do aviso ligado (0 = não avisa). False se o aviso não foi ligado
    (ex.: plugin testado fora do Atlas)."""
    a = _atual
    if a is None:
        return False
    a.minutos = max(0.0, float(minutos or 0))
    if a.minutos > 0:
        a.registrar()
    log.info("aviso da agenda: %s", f"{a.minutos:g} min antes" if a.minutos else "desligado")
    a.agendador.acordar()
    return True


def minutos_atuais() -> float:
    return _atual.minutos if _atual is not None else 0.0


def sincronizar(eventos: list) -> int:
    """GANCHO: grava compromissos de outra agenda ([{"quando": epoch ou ISO, "texto": str}]) no
    banco local, sem repetir (mesmo texto e mesmo minuto). Devolve quantos entraram."""
    existentes = {(e["texto"].strip().lower(), int(e["quando"] // 60))
                  for e in banco.pendentes() if e["tipo"] == "compromisso"}
    novos = 0
    for e in eventos:
        try:
            quando = horas.normalizar_quando(e["quando"]).timestamp()
        except (KeyError, ValueError):
            continue
        texto = str(e.get("texto") or "").strip()
        chave = (texto.lower(), int(quando // 60))
        if not texto or quando < time.time() or chave in existentes:
            continue
        banco.criar("compromisso", quando, texto=texto)
        existentes.add(chave)
        novos += 1
    return novos
