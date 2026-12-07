"""Ferramentas de tempo para o Haiku: timer, alarme, lembrete, agenda, listar, cancelar, soneca.

O Haiku entende a frase e manda os parâmetros já prontos (segundos, ou data/hora ISO 8601 no
fuso America/Sao_Paulo, ou "HH:MM" = próxima vez que essa hora chegar). Aqui só normalizamos,
gravamos no banco (o Agendador acorda sozinho) e devolvemos uma frase curta para falar.

Quem registra estas ferramentas no Haiku é o plugin obrigatório "lembretes"
(plugins/exemplos/lembretes); a agenda (compromissos) é do plugin "agenda". A lista
FERRAMENTAS fica aqui como reserva: se o plugin lembretes não ligar, o núcleo a registra.
"""
import datetime as dt
import difflib
import re
import time

from executor.contrato import Ferramenta, Nivel, Resultado
from tempo import banco
from tempo import horas
from tempo.agendador import _de, nome_evento

SONECA_PADRAO = 5          # minutos
SONECA_JANELA = 2 * 3600   # só adia o que tocou nas últimas duas horas
LIMITE_FALADO = 6          # eventos lidos em voz alta numa listagem


def _erro(e: Exception) -> Resultado:
    return Resultado(False, str(e) or "Não consegui.")


def _quando_futuro(quando) -> dt.datetime:
    d = horas.normalizar_quando(quando)
    if d.timestamp() < time.time() - 30:
        raise ValueError("Esse horário já passou.")
    return d


def _publico(ev: dict) -> dict:
    """O que vai em dados para o Haiku (com horário legível)."""
    return {"id": ev["id"], "tipo": ev["tipo"], "texto": ev["texto"],
            "quando": horas.de_epoca(ev["quando"]).isoformat(timespec="seconds"),
            "repetir": horas.falar_dias(ev["repetir"]), "estado": ev["estado"]}


# ---------------- criar ----------------
def criar_timer(segundos, nome: str = "") -> Resultado:
    try:
        s = float(segundos)
    except (TypeError, ValueError):
        return Resultado(False, "Faltou dizer quanto tempo.")
    if s < 1:
        return Resultado(False, "O timer precisa de pelo menos um segundo.")
    if s > 7 * 86400:
        return Resultado(False, "Timer de mais de uma semana não dá. Melhor um lembrete.")
    nome = (nome or "").strip()
    ev = banco.criar("timer", time.time() + s, texto=nome, duracao=s)
    para = f" para {nome}" if nome else ""
    return Resultado(True, f"Timer de {horas.falar_duracao(s)}{para}, começando agora.",
                     dados=_publico(ev), verificado=banco.pegar(ev["id"]) is not None)


def criar_alarme(hora, repetir=None, texto: str = "") -> Resultado:
    try:
        rep = horas.normalizar_repetir(repetir)
        d = horas.normalizar_quando(hora)
        if rep:   # repetido: a hora vale, o dia é o próximo da lista
            d = horas.proxima_ocorrencia(d.hour, d.minute, d.second, horas.dias_de(rep))
        elif d.timestamp() < time.time() - 30:
            raise ValueError("Esse horário já passou.")
    except ValueError as e:
        return _erro(e)
    ev = banco.criar("alarme", d.timestamp(), texto=(texto or "").strip(), repetir=rep)
    if rep:
        msg = f"Alarme {horas.as_hora(d)}, {horas.falar_dias(rep)}."
    else:
        msg = f"Alarme para {horas.falar_quando(d)}."
    return Resultado(True, msg[0].upper() + msg[1:], dados=_publico(ev), verificado=True)


def criar_lembrete(quando, texto: str) -> Resultado:
    try:
        d = _quando_futuro(quando)
    except ValueError as e:
        return _erro(e)
    texto = (texto or "").strip()
    ev = banco.criar("lembrete", d.timestamp(), texto=texto)
    sobre = f": {texto}" if texto else ""
    return Resultado(True, f"Lembrete marcado para {horas.falar_quando(d)}{sobre}.",
                     dados=_publico(ev), verificado=True)


def criar_compromisso(quando, texto: str) -> Resultado:
    try:
        d = _quando_futuro(quando)
    except ValueError as e:
        return _erro(e)
    texto = (texto or "").strip()
    if not texto:
        return Resultado(False, "Qual é o compromisso?")
    ev = banco.criar("compromisso", d.timestamp(), texto=texto)
    return Resultado(True, f"Anotei na agenda: {texto}, {horas.falar_quando(d)}.",
                     dados=_publico(ev), verificado=True)


# ---------------- consultar ----------------
def _intervalo(periodo: str):
    hoje = horas.agora().replace(hour=0, minute=0, second=0, microsecond=0)
    p = horas.sem_acento(periodo or "todos")
    if p in ("hoje", "dia"):
        return hoje, hoje + dt.timedelta(days=1), "hoje"
    if p in ("amanha",):
        return hoje + dt.timedelta(days=1), hoje + dt.timedelta(days=2), "amanhã"
    if p in ("semana", "esta semana", "proximos dias"):
        return hoje, hoje + dt.timedelta(days=7), "nos próximos sete dias"
    return None, None, ""


def _falar_item(ev: dict, ref: dt.datetime) -> str:
    q = horas.de_epoca(ev["quando"])
    texto = (ev["texto"] or "").strip()
    if ev["tipo"] == "timer":
        falta = horas.falar_duracao(max(0, ev["quando"] - time.time()))
        return f"timer {_de(texto)} com {falta} faltando" if texto else f"timer com {falta} faltando"
    quando = horas.falar_quando(q, ref)
    if ev["tipo"] == "alarme":
        rep = f", {horas.falar_dias(ev['repetir'])}" if ev["repetir"] else ""
        return f"alarme {quando}{rep}" + (f", {texto}" if texto else "")
    nome = "lembrete" if ev["tipo"] == "lembrete" else "compromisso"
    return f"{nome} {quando}" + (f": {texto}" if texto else "")


def listar_eventos(periodo: str = "todos") -> Resultado:
    inicio, fim, falado = _intervalo(periodo)
    evs = banco.pendentes(ate=fim.timestamp() if fim else None)
    if inicio:
        evs = [e for e in evs if e["quando"] >= inicio.timestamp()]
    if not evs:
        return Resultado(True, f"Nada marcado {falado}." if falado else "Não tem nada marcado.",
                         dados=[], verificado=True)
    ref = horas.agora()
    itens = [_falar_item(e, ref) for e in evs[:LIMITE_FALADO]]
    resto = len(evs) - len(itens)
    inicio_frase = f"{falado[0].upper()}{falado[1:]} você tem" if falado else "Você tem"
    msg = f"{inicio_frase}: " + "; ".join(itens)
    msg += f"; e mais {horas.por_extenso(resto)}." if resto > 0 else "."
    return Resultado(True, msg, dados=[_publico(e) for e in evs], verificado=True)


def _texto_busca(ev: dict) -> str:
    q = horas.de_epoca(ev["quando"])
    partes = [ev["tipo"], ev["texto"] or "", horas.falar_hora(q), q.strftime("%H:%M"), f"{q.hour}h"]
    if ev["tipo"] == "compromisso":
        partes.append("agenda")
    return horas.sem_acento(" ".join(partes))


_VAZIAS = {"o", "a", "os", "as", "de", "da", "do", "das", "dos", "para", "pra", "e", "meu", "minha",
           "cancela", "cancelar", "apaga", "tira", "esse", "essa", "aquele", "aquela", "que", "um", "uma"}


def _nota(busca: str, ev: dict) -> float:
    alvo = _texto_busca(ev)
    palavras = [p for p in re.findall(r"[\w:]+", horas.sem_acento(busca)) if p not in _VAZIAS]
    if not palavras:
        return 0.0
    alvo_palavras = set(re.findall(r"[\w:]+", alvo))
    acertos = 0.0
    for p in palavras:
        if p in alvo_palavras:
            acertos += 1
        else:
            parecida = difflib.get_close_matches(p, alvo_palavras, n=1, cutoff=0.8)
            acertos += 0.8 if parecida else 0
    return acertos / len(palavras)


def achar_evento(busca: str) -> tuple[dict | None, list]:
    """Devolve (evento, []) se achou um só, ou (None, candidatos) se ficou em dúvida/nada."""
    evs = banco.pendentes()
    notas = sorted(((_nota(busca, e), e) for e in evs), key=lambda x: -x[0])
    notas = [(n, e) for n, e in notas if n >= 0.5]
    if not notas:
        return None, []
    melhor = notas[0][0]
    empatados = [e for n, e in notas if n >= melhor - 0.01]
    if len(empatados) == 1:
        return empatados[0], []
    return None, empatados


def cancelar_evento(id=None, texto: str = "") -> Resultado:
    ev = None
    if id not in (None, ""):
        try:
            ev = banco.pegar(int(id))
        except (TypeError, ValueError):
            ev = None
        if not ev or ev["estado"] not in banco.PENDENTES:
            ev = None
            if not texto:
                return Resultado(False, "Não achei esse evento.")
    if ev is None:
        ev, duvida = achar_evento(texto or "")
        if ev is None and duvida:
            nomes = "; ".join(nome_evento(e) for e in duvida[:4])
            return Resultado(False, f"Tem mais de um: {nomes}. Qual deles?",
                             dados=[_publico(e) for e in duvida])
        if ev is None:
            return Resultado(False, "Não achei nada parecido para cancelar.")
    banco.atualizar(ev["id"], estado="cancelado")
    ok = banco.pegar(ev["id"])["estado"] == "cancelado"
    return Resultado(ok, f"Cancelei {nome_evento(ev)}.", dados=_publico(ev), verificado=ok)


def adiar(minutos=SONECA_PADRAO) -> Resultado:
    try:
        m = float(minutos) if minutos not in (None, "") else SONECA_PADRAO
    except (TypeError, ValueError):
        m = SONECA_PADRAO
    if m <= 0 or m > 24 * 60:
        return Resultado(False, "Dá para adiar de um minuto a um dia.")
    ev = banco.ultimo_disparado()
    agora = time.time()
    if not ev or agora - (ev["disparado_em"] or 0) > SONECA_JANELA:
        return Resultado(False, "Nada tocou agora há pouco para eu adiar.")
    quando = agora + m * 60
    if ev["repetir"] or ev["estado"] not in ("disparado", "adiado"):
        # o repetido segue a vida dele; a soneca é uma cópia que toca uma vez só
        novo = banco.criar(ev["tipo"], quando, texto=ev["texto"], duracao=ev["duracao"], estado="adiado")
    else:
        novo = banco.atualizar(ev["id"], quando=quando, estado="adiado")
    return Resultado(True, f"Beleza, mais {horas.falar_duracao(m * 60)}.",
                     dados=_publico(novo), verificado=True)


def quanto_falta(nome: str = "") -> Resultado:
    evs = banco.pendentes()
    if not evs:
        return Resultado(True, "Não tem nada rodando.", verificado=True)
    timers = [e for e in evs if e["tipo"] == "timer"]
    ev = None
    if nome and nome.strip():
        ev, duvida = achar_evento(nome)
        if ev is None and duvida:
            ev = min(duvida, key=lambda e: e["quando"])
        if ev is None:
            return Resultado(False, "Não achei esse timer.")
    elif timers:
        ev = timers[0]          # o que acaba primeiro
    else:
        ev = evs[0]
    falta = horas.falar_duracao(max(1, ev["quando"] - time.time()))
    texto = (ev["texto"] or "").strip()
    if ev["tipo"] == "timer":
        alvo = f" para {texto}" if texto else " no timer"
    else:
        alvo = f" para {nome_evento(ev)}"
    verbo = "Falta" if falta.startswith(("um ", "uma ")) else "Faltam"
    return Resultado(True, f"{verbo} {falta}{alvo}.", dados=_publico(ev), verificado=True)


def apagar_todos_eventos() -> Resultado:
    n = banco.cancelar_todos()
    if not n:
        return Resultado(True, "Não tinha nada marcado.", verificado=True)
    plural = "evento" if n == 1 else "eventos"
    return Resultado(True, f"Cancelei tudo: {horas.por_extenso(n)} {plural}.",
                     verificado=not banco.pendentes())


# ---------------- registro ----------------
_QUANDO = ("Data e hora em ISO 8601 no fuso America/Sao_Paulo (ex.: 2026-12-06T16:00:00), "
           "ou só 'HH:MM' para a próxima vez que essa hora chegar.")

FERRAMENTAS = [
    Ferramenta(
        nome="criar_timer",
        descricao="Começa um timer (contagem regressiva). Ex.: 'timer de dez minutos para a pizza'.",
        parametros={"type": "object", "properties": {
            "segundos": {"type": "integer", "description": "Duração total em segundos."},
            "nome": {"type": "string", "description": "Para quê, com artigo, como se fala depois de "
                                                      "'para': 'a pizza', 'o miojo'. Pode ficar vazio."}},
            "required": ["segundos"]},
        nivel=Nivel.LIVRE, funcao=criar_timer, tags=["tempo"]),
    Ferramenta(
        nome="criar_alarme",
        descricao="Cria um alarme que toca som. Ex.: 'me acorda amanhã às sete', "
                  "'alarme às seis e meia de segunda a sexta'.",
        parametros={"type": "object", "properties": {
            "hora": {"type": "string", "description": _QUANDO},
            "repetir": {"type": "string", "description": "Dias em que repete: 'todo dia', 'dias úteis', "
                        "'fim de semana' ou dias separados por vírgula ('segunda, quarta'). Vazio = uma vez."},
            "texto": {"type": "string", "description": "Rótulo opcional, ex.: 'hora da escola'."}},
            "required": ["hora"]},
        nivel=Nivel.LIVRE, funcao=criar_alarme, tags=["tempo"]),
    Ferramenta(
        nome="criar_lembrete",
        descricao="Lembra o usuário de algo num horário. Ex.: 'me lembra de estudar às quatro'.",
        parametros={"type": "object", "properties": {
            "quando": {"type": "string", "description": _QUANDO},
            "texto": {"type": "string", "description": "Do que lembrar, curto: 'estudar'."}},
            "required": ["quando", "texto"]},
        nivel=Nivel.LIVRE, funcao=criar_lembrete, tags=["tempo"]),
    Ferramenta(
        nome="criar_compromisso",
        descricao="Anota um compromisso na agenda (avisa na hora). Ex.: 'dentista sexta às duas'.",
        parametros={"type": "object", "properties": {
            "quando": {"type": "string", "description": _QUANDO + " Só a data = nove da manhã."},
            "texto": {"type": "string", "description": "O compromisso: 'dentista'."}},
            "required": ["quando", "texto"]},
        nivel=Nivel.LIVRE, funcao=criar_compromisso, tags=["tempo", "agenda"]),
    Ferramenta(
        nome="listar_eventos",
        descricao="Diz o que está marcado: timers, alarmes, lembretes e agenda.",
        parametros={"type": "object", "properties": {
            "periodo": {"type": "string", "enum": ["hoje", "amanha", "semana", "todos"]}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=listar_eventos, tags=["tempo", "agenda"]),
    Ferramenta(
        nome="cancelar_evento",
        descricao="Cancela um timer, alarme, lembrete ou compromisso pelo id (de listar_eventos) "
                  "ou por um texto aproximado ('alarme das sete', 'pizza').",
        parametros={"type": "object", "properties": {
            "id": {"type": "integer"},
            "texto": {"type": "string", "description": "Como o usuário chamou o evento."}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=cancelar_evento, tags=["tempo"]),
    Ferramenta(
        nome="adiar",
        descricao="Soneca: adia o último alarme/timer/lembrete que tocou. Ex.: 'mais cinco minutos'.",
        parametros={"type": "object", "properties": {
            "minutos": {"type": "integer", "description": "Padrão: 5."}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=adiar, tags=["tempo"]),
    Ferramenta(
        nome="quanto_falta",
        descricao="Diz quanto falta para um timer (ou para o próximo evento).",
        parametros={"type": "object", "properties": {
            "nome": {"type": "string", "description": "Nome do timer, ex.: 'pizza'. Vazio = o próximo."}},
            "required": []},
        nivel=Nivel.LIVRE, funcao=quanto_falta, tags=["tempo"]),
    Ferramenta(
        nome="apagar_todos_eventos",
        descricao="Cancela TODOS os timers, alarmes, lembretes e compromissos. Só se ele pedir tudo.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.CONFIRMA, funcao=apagar_todos_eventos, tags=["tempo"]),
]
