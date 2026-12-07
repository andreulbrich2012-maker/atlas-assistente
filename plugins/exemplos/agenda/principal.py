# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial e obrigatório: Agenda do Atlas.

Compromissos com título, quando, duração, lugar (opcional) e repetição, guardados no PC
(dados.py: tabela eventos do núcleo + agenda_extra). Avisa antes pela ilha com uma frase curta
(tempo/aviso_agenda.py, que este plugin configura). Lê a agenda de fora por um endereço .ics
(Google, Outlook e Apple), só leitura (ics.py).

Ferramentas: marcar_compromisso, ver_agenda, desmarcar_compromisso, mudar_compromisso,
atualizar_agenda_de_fora.
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time

from atlas_sdk import Plugin, Resultado
from tempo import aviso_agenda, banco, horas
from tempo import ferramentas as tempo_ferramentas

from . import dados, ics

log = logging.getLogger("atlas.plugin.agenda")
plugin = Plugin()

LIMITE_FALADO = 6
_QUANDO = ("Data e hora em ISO 8601 no fuso America/Sao_Paulo (ex.: 2026-12-11T14:00:00), "
           "ou só 'HH:MM' para a próxima vez que essa hora chegar. Só a data = nove da manhã.")
_REPETIR = ("Dias em que repete: 'todo dia', 'dias úteis', 'fim de semana' ou dias separados por "
            "vírgula ('segunda, quarta'). Vazio = uma vez.")
_DE_FORA = "Esse veio da agenda de fora, que o Atlas só lê. Mude por lá."


# ---------------- frases ----------------
def _falar(c: dict, ref: dt.datetime, com_dia: bool = True) -> str:
    q = horas.de_epoca(c["quando"])
    quando = horas.falar_quando(q, ref) if com_dia else horas.as_hora(q)
    texto = (c.get("texto") or "compromisso").strip()
    partes = [f"{texto} {quando}"]
    if c.get("lugar"):
        partes.append(c["lugar"])
    if c.get("repetir"):
        partes.append(horas.falar_dias(c["repetir"]))
    return ", ".join(partes)


def _publico(c: dict) -> dict:
    return {"id": c["id"], "titulo": c.get("texto", ""),
            "quando": horas.de_epoca(c["quando"]).isoformat(timespec="seconds"),
            "duracao_min": c.get("duracao_min", 0), "lugar": c.get("lugar", ""),
            "repetir": horas.falar_dias(c.get("repetir", "")),
            "de_fora": c.get("origem") == "ics"}


def _completo(ev_id: int) -> dict | None:
    return next((c for c in dados.compromissos() if c["id"] == ev_id), None)


def _bate_com(inicio: float, duracao_s: float, ignorar: int | None = None) -> dict | None:
    """Outro compromisso no mesmo horário (para avisar, não para impedir)."""
    fim = inicio + max(duracao_s, 60)
    padrao = float(plugin.configuracao("duracao_min", 60) or 0) * 60
    for c in dados.compromissos(desde=inicio - 12 * 3600, ate=fim):
        if c["id"] == ignorar:
            continue
        c_fim = c["quando"] + max((c["duracao_min"] * 60) or padrao, 60)
        if c["quando"] < fim and inicio < c_fim:
            return c
    return None


# ---------------- ferramentas ----------------
@plugin.ferramenta(
    descricao="Marca um compromisso na agenda do Atlas (avisa antes). Ex.: 'dentista sexta às "
              "duas no shopping', 'treino toda terça às cinco'. Para tocar som use criar_alarme; "
              "para só lembrar de algo, criar_lembrete.",
    parametros={
        "quando": {"type": "string", "description": _QUANDO},
        "titulo": {"type": "string", "description": "O compromisso, curto: 'dentista', 'aula de inglês'."},
        "duracao_min": {"type": "integer", "description": "Quanto dura, em minutos. Vazio = o padrão."},
        "lugar": {"type": "string", "description": "Onde, com preposição como se fala: 'no shopping', "
                                                   "'na escola'. Pode ficar vazio."},
        "repetir": {"type": "string", "description": _REPETIR},
    },
    obrigatorios=["quando", "titulo"])
def marcar_compromisso(quando, titulo: str, duracao_min=None, lugar: str = "",
                       repetir: str = "") -> Resultado:
    titulo = (titulo or "").strip()
    if not titulo:
        return Resultado(False, "Qual é o compromisso?")
    try:
        rep = horas.normalizar_repetir(repetir)
        d = horas.normalizar_quando(quando)
        if rep:
            d = horas.proxima_ocorrencia(d.hour, d.minute, d.second, horas.dias_de(rep))
        elif d.timestamp() < time.time() - 30:
            raise ValueError("Esse horário já passou.")
    except ValueError as e:
        return Resultado(False, str(e) or "Não entendi o horário.")
    if duracao_min in (None, ""):
        duracao_min = plugin.configuracao("duracao_min", 60)
    try:
        duracao_s = max(0.0, min(float(duracao_min), 24 * 60)) * 60
    except (TypeError, ValueError):
        duracao_s = 0.0
    lugar = (lugar or "").strip().rstrip(".")
    conflito = _bate_com(d.timestamp(), duracao_s)
    ev = banco.criar("compromisso", d.timestamp(), texto=titulo, repetir=rep)
    dados.guardar_extra(ev["id"], duracao=duracao_s, lugar=lugar, origem="atlas")
    c = _completo(ev["id"]) or {**ev, "lugar": lugar, "duracao_min": round(duracao_s / 60)}
    if rep:
        msg = f"Anotei: {titulo}, {horas.falar_dias(rep)} {horas.as_hora(d)}"
    else:
        msg = f"Anotei: {titulo}, {horas.falar_quando(d)}"
    msg += f", {lugar}." if lugar else "."
    if conflito:
        msg += f" Bate com {conflito['texto']}."
    return Resultado(True, msg, dados=_publico(c), verificado=_completo(ev["id"]) is not None)


def _intervalo(periodo: str):
    hoje = horas.agora().replace(hour=0, minute=0, second=0, microsecond=0)
    p = horas.sem_acento(periodo or "proximos")
    if p in ("hoje", "dia"):
        return hoje, hoje + dt.timedelta(days=1), "hoje"
    if p in ("amanha",):
        return hoje + dt.timedelta(days=1), hoje + dt.timedelta(days=2), "amanhã"
    if p in ("semana", "esta semana", "proximos dias"):
        return hoje, hoje + dt.timedelta(days=7), "nos próximos sete dias"
    return None, None, ""


@plugin.ferramenta(
    descricao="Lê a agenda do Atlas: compromissos de hoje, amanhã, da semana ou os próximos, "
              "com hora e lugar (inclui a agenda de fora, se ligada).",
    parametros={"periodo": {"type": "string", "enum": ["hoje", "amanha", "semana", "proximos"]}})
def ver_agenda(periodo: str = "proximos") -> Resultado:
    inicio, fim, falado = _intervalo(periodo)
    agora = time.time()
    cs = dados.compromissos(desde=max(agora, inicio.timestamp()) if inicio else agora,
                            ate=fim.timestamp() if fim else None)
    if not cs:
        return Resultado(True, f"Nada na agenda {falado}." if falado else "A agenda está vazia.",
                         dados=[], verificado=True)
    ref = horas.agora()
    um_dia = falado in ("hoje", "amanhã")
    itens = [_falar(c, ref, com_dia=not um_dia) for c in cs[:LIMITE_FALADO]]
    resto = len(cs) - len(itens)
    abre = f"{falado[0].upper()}{falado[1:]}: " if falado else "Próximos: "
    msg = abre + "; ".join(itens)
    msg += f"; e mais {horas.por_extenso(resto)}." if resto > 0 else "."
    return Resultado(True, msg, dados=[_publico(c) for c in cs], verificado=True)


def _achar(id_=None, texto: str = ""):
    """(compromisso, None) ou (None, Resultado de erro)."""
    cs = dados.compromissos()
    if id_ not in (None, ""):
        try:
            achado = next((c for c in cs if c["id"] == int(id_)), None)
        except (TypeError, ValueError):
            achado = None
        if achado:
            return achado, None
        if not texto:
            return None, Resultado(False, "Não achei esse compromisso.")
    notas = sorted(((tempo_ferramentas._nota(texto or "", c), c) for c in cs), key=lambda x: -x[0])
    notas = [(n, c) for n, c in notas if n >= 0.5]
    if not notas:
        return None, Resultado(False, "Não achei esse compromisso na agenda.")
    melhor = notas[0][0]
    empatados = [c for n, c in notas if n >= melhor - 0.01]
    if len(empatados) > 1:
        ref = horas.agora()
        nomes = "; ".join(_falar(c, ref) for c in empatados[:4])
        return None, Resultado(False, f"Tem mais de um: {nomes}. Qual deles?",
                               dados=[_publico(c) for c in empatados])
    return empatados[0], None


@plugin.ferramenta(
    descricao="Desmarca (cancela) um compromisso da agenda pelo id (de ver_agenda) ou pelo nome "
              "('o dentista', 'treino de terça').",
    parametros={"id": {"type": "integer"},
                "texto": {"type": "string", "description": "Como o usuário chamou o compromisso."}},
    nivel="avisa")
def desmarcar_compromisso(id=None, texto: str = "") -> Resultado:      # noqa: A002
    c, erro = _achar(id, texto)
    if erro:
        return erro
    if c["origem"] == "ics":
        return Resultado(False, _DE_FORA, dados=_publico(c))
    banco.atualizar(c["id"], estado="cancelado")
    ok = banco.pegar(c["id"])["estado"] == "cancelado"
    return Resultado(ok, f"Desmarquei {c['texto']}.", dados=_publico(c), verificado=ok)


@plugin.ferramenta(
    descricao="Muda um compromisso da agenda: outro horário, nome, duração, lugar ou repetição. "
              "Ex.: 'passa o dentista para as quatro', 'o treino agora é na quadra'.",
    parametros={
        "id": {"type": "integer"},
        "texto": {"type": "string", "description": "Como o usuário chamou o compromisso."},
        "quando": {"type": "string", "description": "Novo horário. " + _QUANDO},
        "titulo": {"type": "string", "description": "Novo nome."},
        "duracao_min": {"type": "integer"},
        "lugar": {"type": "string", "description": "Novo lugar, com preposição. '-' tira o lugar."},
        "repetir": {"type": "string", "description": _REPETIR + " 'não' = deixa de repetir."},
    },
    nivel="avisa")
def mudar_compromisso(id=None, texto: str = "", quando=None, titulo=None, duracao_min=None,   # noqa: A002
                      lugar=None, repetir=None) -> Resultado:
    c, erro = _achar(id, texto)
    if erro:
        return erro
    if c["origem"] == "ics":
        return Resultado(False, _DE_FORA, dados=_publico(c))
    campos, extra = {}, {}
    try:
        rep = c["repetir"] if repetir in (None, "") else horas.normalizar_repetir(repetir)
        if quando not in (None, ""):
            d = horas.normalizar_quando(quando)
            if not rep and d.timestamp() < time.time() - 30:
                raise ValueError("Esse horário já passou.")
        else:
            d = horas.de_epoca(c["quando"])
        if rep and (quando not in (None, "") or rep != c["repetir"]):
            d = horas.proxima_ocorrencia(d.hour, d.minute, d.second, horas.dias_de(rep))
    except ValueError as e:
        return Resultado(False, str(e) or "Não entendi o horário.")
    if d.timestamp() != c["quando"]:
        campos["quando"] = d.timestamp()
    if rep != c["repetir"]:
        campos["repetir"] = rep
    if titulo and titulo.strip() and titulo.strip() != c["texto"]:
        campos["texto"] = titulo.strip()
    if lugar is not None and lugar != "":
        extra["lugar"] = "" if lugar.strip() in ("-", "nenhum", "sem lugar") else lugar.strip().rstrip(".")
    if duracao_min not in (None, ""):
        try:
            extra["duracao"] = max(0.0, min(float(duracao_min), 24 * 60)) * 60
        except (TypeError, ValueError):
            pass
    if not campos and not extra:
        return Resultado(False, "O que eu mudo nele?")
    if campos:
        banco.atualizar(c["id"], **campos)
    if extra:
        dados.guardar_extra(c["id"], **extra)
    novo = _completo(c["id"])
    if novo is None:
        return Resultado(False, "Não consegui mudar.")
    return Resultado(True, f"Mudei: {_falar(novo, horas.agora())}.", dados=_publico(novo),
                     verificado=True)


@plugin.ferramenta(
    descricao="Lê de novo agora a agenda de fora (Google, Outlook ou Apple pelo endereço .ics "
              "configurado). Só quando o usuário pedir para atualizar a agenda.",
    tempo_maximo=40)
def atualizar_agenda_de_fora() -> Resultado:
    endereco = str(plugin.configuracao("agenda_de_fora", "") or "").strip()
    if not endereco:
        return Resultado(False, "Não tem agenda de fora ligada. Dá para colar o endereço .ics "
                                "no app do Atlas, em Plugins, Agenda, Configurar.")
    try:
        novos, mudados, tirados = sincronizar(endereco)
    except Exception as e:      # noqa: BLE001 — sem internet, endereço errado...
        log.warning("agenda de fora: %s", e)
        return Resultado(False, "Não consegui ler a agenda de fora agora.")
    partes = [f"{horas.por_extenso(n)} {p}" for n, p in
              ((novos, "novos" if novos != 1 else "novo"), (mudados, "mudados" if mudados != 1 else "mudado"),
               (tirados, "tirados" if tirados != 1 else "tirado")) if n]
    return Resultado(True, "Agenda atualizada" + (": " + ", ".join(partes) + "." if partes else ", nada mudou."),
                     verificado=True)


# ---------------- agenda de fora (.ics, só leitura) ----------------
_trava_sync = threading.Lock()


def sincronizar(endereco: str, texto: str | None = None) -> tuple[int, int, int]:
    """Lê o .ics e deixa o banco igual: cria os novos, atualiza os mudados e cancela os que
    sumiram de lá. Devolve (novos, mudados, tirados). texto: o .ics já lido (testes)."""
    if texto is None:
        texto = ics.baixar(endereco)
    itens = ics.ler(texto)
    novos = mudados = tirados = 0
    with _trava_sync:
        atuais = dados.externos("ics")
        vistos = set()
        for it in itens:
            vistos.add(it["uid"])
            q = it["inicio"].timestamp()
            c = atuais.get(it["uid"])
            if c is None:
                ev = banco.criar("compromisso", q, texto=it["titulo"], repetir=it["repetir"])
                dados.guardar_extra(ev["id"], duracao=it["duracao"], lugar=it["lugar"],
                                    origem="ics", id_externo=it["uid"])
                novos += 1
                continue
            campos = {k: v for k, v in (("quando", q), ("texto", it["titulo"]),
                                        ("repetir", it["repetir"])) if c[k] != v}
            if campos.get("quando") and it["repetir"] and c["repetir"] == it["repetir"]:
                campos.pop("quando")           # repetido: o agendador já cuida do próximo
            mudou_extra = (round(it["duracao"] / 60) != c["duracao_min"] or it["lugar"] != c["lugar"])
            if campos:
                banco.atualizar(c["id"], **campos)
            if mudou_extra:
                dados.guardar_extra(c["id"], duracao=it["duracao"], lugar=it["lugar"])
            mudados += bool(campos or mudou_extra)
        for uid, c in atuais.items():
            if uid not in vistos:
                banco.atualizar(c["id"], estado="cancelado")
                tirados += 1
    if novos or mudados or tirados:
        log.info("agenda de fora: %d novos, %d mudados, %d tirados", novos, mudados, tirados)
    return novos, mudados, tirados


def tirar_externos() -> int:
    """Parou de sincronizar: tira da agenda o que veio de fora."""
    with _trava_sync:
        atuais = dados.externos("ics")
        for c in atuais.values():
            banco.atualizar(c["id"], estado="cancelado")
    return len(atuais)


class _Sincronizador:
    """Thread que lê a agenda de fora de tempos em tempos (dorme entre uma e outra)."""

    def __init__(self):
        self._parar = threading.Event()
        self._acordar = threading.Event()
        self._thread = None

    def iniciar(self):
        self._parar.clear()
        self._thread = threading.Thread(target=self._laco, daemon=True, name="agenda-de-fora")
        self._thread.start()

    def parar(self):
        self._parar.set()
        self._acordar.set()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(2.0)

    def acordar(self):
        self._acordar.set()

    def _laco(self):
        while not self._parar.is_set():
            self._acordar.clear()
            try:
                self._uma_vez()
            except Exception as e:      # noqa: BLE001 — sem internet, banco ocupado: tenta depois
                log.warning("agenda de fora não leu: %s", e)
            if self._parar.is_set():
                break
            minutos = float(plugin.configuracao("sincronizar_min", 30) or 30)
            self._acordar.wait(max(15.0, minutos) * 60)

    @staticmethod
    def _uma_vez():
        endereco = str(plugin.configuracao("agenda_de_fora", "") or "").strip()
        if endereco:
            sincronizar(endereco)
        elif dados.externos("ics"):            # tiraram o endereço: tira o que veio de lá
            tirar_externos()


_sinc = _Sincronizador()


def _detalhes(ev: dict) -> dict:
    return {"lugar": dados.extra(ev["id"])["lugar"]}


@plugin.ao_ligar
def ligar():
    aviso_agenda.DETALHES = _detalhes
    aviso_agenda.definir_minutos(plugin.configuracao("aviso_min", 15))
    _sinc.iniciar()


@plugin.ao_mudar_configuracoes
def mudou(novas: dict):
    aviso_agenda.definir_minutos(novas.get("aviso_min", 15))
    _sinc.acordar()


@plugin.ao_desligar
def desligar():
    _sinc.parar()
    if aviso_agenda.DETALHES is _detalhes:
        aviso_agenda.DETALHES = None
