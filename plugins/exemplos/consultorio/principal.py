# SPDX-License-Identifier: MIT
"""Pacote Consultório (médico, dentista, psicólogo, nutricionista, fisioterapeuta): agenda de
atendimentos, horários livres, retornos e faltas.

Privacidade e limites, de propósito:
- NÃO existe campo para sintoma, queixa, diagnóstico, CID, exame, remédio ou anotação clínica.
  O tipo de atendimento é uma lista fechada (primeira consulta, retorno, sessão...).
- O que o Atlas fala e manda para a IA leva só o primeiro nome e a inicial do sobrenome
  ("modo discreto", ligado por padrão). O nome completo fica só no PC, na pasta do plugin.
- Números longos (CPF, telefone, carteirinha) ditos junto do nome são apagados antes de guardar.
- Com o plugin ligado, o Atlas é instruído a nunca diagnosticar nem indicar remédio ou dose.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "consultorio.json",
                {"atendimentos": [], "retornos": [], "seq": 0, "aviso_em": ""})

TIPOS = ["primeira consulta", "retorno", "sessão", "procedimento", "avaliação"]

REGRA = ("Pacote Consultório ligado: você só cuida da agenda do consultório. Nunca dê "
         "diagnóstico, hipótese, conduta, remédio ou dose, nem comente sintomas ou exames de "
         "pacientes: diga que isso é decisão do profissional. Não peça nem repita dados de saúde, "
         "documentos ou telefones de pacientes; use só o primeiro nome.")


@plugin.filtro("prompt")
def sem_diagnostico(texto: str) -> str:
    return f"{texto}\n\n{REGRA}" if REGRA not in texto else texto


# ------------------------------------------------------------------ nomes

def limpar_nome(nome: str) -> str:
    """Tira números longos (CPF, telefone, carteirinha) e espaços sobrando."""
    sem_numeros = re.sub(r"[\d.\-/() ]{6,}", " ", str(nome or ""))
    sem_numeros = re.sub(r"\d{3,}", " ", sem_numeros)
    return re.sub(r"\s+", " ", sem_numeros).strip(" ,.-")


def falado(nome: str) -> str:
    """'Maria Souza Lima' -> 'Maria S.' no modo discreto."""
    partes = nome.split()
    if not plugin.configuracao("modo_discreto", True) or len(partes) < 2:
        return nome
    return f"{partes[0]} {partes[-1][0].upper()}."


def _achar_paciente(itens, nome):
    alvo = b.normal(limpar_nome(nome))
    exatos = [i for i in itens if b.normal(i["paciente"]) == alvo]
    if exatos:
        return exatos
    # só o primeiro nome ("a Maria") acha pelo primeiro nome; com sobrenome ("Maria Lima") não
    # pode cair na Maria Souza
    return [i for i in itens if alvo and (alvo in b.normal(i["paciente"])
                                          or (" " not in alvo
                                              and b.normal(i["paciente"]).split()[0] == alvo))]


# ------------------------------------------------------------------ horários

def _ocupados(d, dia: str) -> list:
    """Atendimentos do dia + o intervalo de almoço da configuração."""
    itens = [a for a in d["atendimentos"] if a["data"] == dia and not a.get("cancelado")]
    m = re.fullmatch(r"\s*(\d{1,2}[:h]?\d{0,2})\s*-\s*(\d{1,2}[:h]?\d{0,2})\s*",
                     plugin.configuracao("intervalo", "12:00-13:00") or "")
    if m:
        ini, fim = b.ler_hora(m.group(1)), b.ler_hora(m.group(2))
        if ini and fim and b.minutos(fim) > b.minutos(ini):
            itens.append({"id": -1, "data": dia, "hora": ini, "duracao": b.minutos(fim) - b.minutos(ini),
                          "paciente": "intervalo"})
    return itens


def _expediente(dia: date) -> bool:
    dias = plugin.configuracao("dias_atendimento", "seg-sex")
    if dia in b.feriados_nacionais(dia.year):
        return False
    if dias == "seg-sab":
        return dia.weekday() < 6
    return dia.weekday() < 5


# ------------------------------------------------------------------ ferramentas

@plugin.ferramenta(
    descricao=("Marca um atendimento no consultório: paciente (primeiro nome e sobrenome), dia, "
               "hora e tipo (primeira consulta, retorno, sessão, procedimento ou avaliação). "
               "Não aceita sintomas nem motivo clínico."),
    parametros={"paciente": {"type": "string"}, "data": {"type": "string"},
                "hora": {"type": "string"}, "tipo": {"type": "string", "enum": TIPOS},
                "duracao": {"type": "integer", "minimum": 10, "maximum": 240, "description": "Minutos (padrão da configuração)."}},
    obrigatorios=["paciente", "data", "hora"])
def consulta_marcar(paciente: str, data: str, hora: str, tipo: str = "primeira consulta",
                    duracao: int = 0) -> Resultado:
    nome = limpar_nome(paciente)
    dia, h = b.ler_data(data), b.ler_hora(hora)
    if not nome:
        return Resultado(False, "Qual o nome do paciente?")
    if not dia or not h:
        return Resultado(False, "Preciso do dia e da hora.")
    dur = int(duracao or plugin.configuracao("duracao", 50))
    tipo = tipo if tipo in TIPOS else "primeira consulta"
    with banco.mudar() as d:
        batida = b.conflito(_ocupados(d, dia.isoformat()), dia.isoformat(), h, dur)
        if batida:
            quem = "o intervalo" if batida["id"] == -1 else f"{falado(batida['paciente'])} às {b.hora_falada(batida['hora'])}"
            livres = b.horarios_livres(_ocupados(d, dia.isoformat()), dia.isoformat(),
                                       plugin.configuracao("abre", "08:00"), plugin.configuracao("fecha", "18:00"),
                                       dur, passo=10, depois_de=h)
            sugestao = f" O próximo livre é às {b.hora_falada(livres[0])}." if livres else ""
            return Resultado(False, f"Esse horário bate com {quem}.{sugestao}")
        d["atendimentos"].append({"id": banco.novo_id(d), "paciente": nome, "data": dia.isoformat(),
                                  "hora": h, "duracao": dur, "tipo": tipo})
        # um retorno pendente desse paciente foi agendado
        for r in d["retornos"]:
            if not r.get("feito") and b.normal(r["paciente"]) == b.normal(nome):
                r["feito"] = True
    aviso = "" if _expediente(dia) else " Atenção: esse dia não é de atendimento."
    marcado = "marcado" if tipo in ("retorno", "procedimento") else "marcada"
    return Resultado(True, f"{tipo.capitalize()} de {falado(nome)} {marcado} para {b.data_falada(dia)} às {b.hora_falada(h)}.{aviso}")


@plugin.ferramenta(
    descricao="Lista os atendimentos de um dia do consultório (só primeiro nome, hora e tipo).",
    parametros={"data": {"type": "string", "description": "'hoje' por padrão."}})
def consultas_do_dia(data: str = "hoje") -> Resultado:
    dia = b.ler_data(data)
    if not dia:
        return Resultado(False, "Não entendi o dia.")
    itens = sorted((a for a in banco.ler()["atendimentos"]
                    if a["data"] == dia.isoformat() and not a.get("cancelado")), key=lambda a: a["hora"])
    quando = b.data_falada(dia)
    if not itens:
        return Resultado(True, f"Nenhum atendimento {quando}.")
    partes = [f"{b.hora_falada(a['hora'])} {falado(a['paciente'])} ({a['tipo']})" for a in itens]
    return Resultado(True, f"{len(itens)} atendimento{'s' if len(itens) > 1 else ''} {quando}: " + "; ".join(partes) + ".",
                     dados=[{"hora": a["hora"], "paciente": falado(a["paciente"]), "tipo": a["tipo"]} for a in itens])


@plugin.ferramenta(
    descricao="Horários livres para atendimento num dia, conforme o expediente configurado.",
    parametros={"data": {"type": "string"},
                "duracao": {"type": "integer", "minimum": 10, "maximum": 240}},
    obrigatorios=["data"])
def consulta_horarios_livres(data: str, duracao: int = 0) -> Resultado:
    dia = b.ler_data(data)
    if not dia:
        return Resultado(False, "Não entendi o dia.")
    if not _expediente(dia):
        return Resultado(True, f"{b.data_falada(dia).capitalize()} não tem atendimento.")
    dur = int(duracao or plugin.configuracao("duracao", 50))
    depois = None
    if dia == b.hoje():
        depois = b.hhmm(b.agora().hour * 60 + b.agora().minute)
    livres = b.horarios_livres(_ocupados(banco.ler(), dia.isoformat()), dia.isoformat(),
                               plugin.configuracao("abre", "08:00"), plugin.configuracao("fecha", "18:00"),
                               dur, depois_de=depois)
    if not livres:
        return Resultado(True, f"{b.data_falada(dia).capitalize()} está lotado.")
    return Resultado(True, f"{b.data_falada(dia).capitalize()} tem {len(livres)} horário{'s' if len(livres) > 1 else ''}: "
                     + b.lista_falada([b.hora_falada(h) for h in livres[:8]])
                     + (" e outros" if len(livres) > 8 else "") + ".", dados=livres)


@plugin.ferramenta(
    descricao="Desmarca o próximo atendimento de um paciente (ou o daquele dia).",
    parametros={"paciente": {"type": "string"}, "data": {"type": "string"}},
    obrigatorios=["paciente"], nivel="confirma")
def consulta_desmarcar(paciente: str, data: str = "") -> Resultado:
    dia = b.ler_data(data) if data else None
    with banco.mudar() as d:
        futuros = [a for a in d["atendimentos"] if not a.get("cancelado")
                   and a["data"] >= b.hoje().isoformat() and (not dia or a["data"] == dia.isoformat())]
        achados = sorted(_achar_paciente(futuros, paciente), key=lambda a: (a["data"], a["hora"]))
        if not achados:
            return Resultado(False, f"Não achei atendimento marcado de {paciente}.")
        a = achados[0]
        a["cancelado"] = True
    return Resultado(True, f"Desmarquei {falado(a['paciente'])}, {b.data_falada(date.fromisoformat(a['data']))} às {b.hora_falada(a['hora'])}.")


@plugin.ferramenta(
    descricao=("Anota que um paciente precisa voltar: daqui a tantos dias ou numa data. Fica na "
               "lista de retornos para agendar."),
    parametros={"paciente": {"type": "string"},
                "em_dias": {"type": "integer", "minimum": 1, "maximum": 730},
                "data": {"type": "string"}},
    obrigatorios=["paciente"])
def consulta_retorno(paciente: str, em_dias: int = 0, data: str = "") -> Resultado:
    nome = limpar_nome(paciente)
    quando = b.ler_data(data) if data else (b.hoje() + timedelta(days=int(em_dias)) if em_dias else None)
    if not nome or not quando:
        return Resultado(False, "Preciso do paciente e de quando ele volta.")
    with banco.mudar() as d:
        d["retornos"].append({"paciente": nome, "data": quando.isoformat(), "feito": False})
    return Resultado(True, f"Retorno de {falado(nome)} anotado para {b.data_falada(quando)}.")


@plugin.ferramenta(
    descricao="Retornos que estão para vencer (ou já venceram) e ainda não foram agendados.",
    parametros={"dias": {"type": "integer", "minimum": 1, "maximum": 120}})
def consulta_retornos_pendentes(dias: int = 14) -> Resultado:
    ate = (b.hoje() + timedelta(days=int(dias))).isoformat()
    itens = sorted((r for r in banco.ler()["retornos"] if not r.get("feito") and r["data"] <= ate),
                   key=lambda r: r["data"])
    if not itens:
        return Resultado(True, f"Nenhum retorno pendente nos próximos {dias} dias.")
    partes = [f"{falado(r['paciente'])} {'(atrasado) ' if r['data'] < b.hoje().isoformat() else ''}"
              f"{b.data_falada(date.fromisoformat(r['data']))}" for r in itens[:8]]
    return Resultado(True, f"{len(itens)} retorno{'s' if len(itens) > 1 else ''} para agendar: " + "; ".join(partes) + ".")


@plugin.ferramenta(
    descricao="Registra que o paciente faltou ao atendimento de hoje e diz quantas faltas ele já tem.",
    parametros={"paciente": {"type": "string"}, "data": {"type": "string"}},
    obrigatorios=["paciente"], nivel="avisa")
def consulta_faltou(paciente: str, data: str = "hoje") -> Resultado:
    dia = b.ler_data(data) or b.hoje()
    with banco.mudar() as d:
        do_dia = [a for a in d["atendimentos"] if a["data"] == dia.isoformat() and not a.get("cancelado")]
        achados = _achar_paciente(do_dia, paciente)
        if not achados:
            return Resultado(False, f"{paciente} não tinha atendimento {b.data_falada(dia)}.")
        achados[0]["faltou"] = True
        nome = achados[0]["paciente"]
        total = sum(1 for a in d["atendimentos"] if a.get("faltou") and b.normal(a["paciente"]) == b.normal(nome))
    return Resultado(True, f"Falta anotada. {falado(nome)} já faltou {total} vez{'es' if total > 1 else ''}.")


@plugin.ao("acordou")
def resumo_do_dia(**_):
    """Uma vez por dia, só na ilha: quantos atendimentos hoje e o primeiro horário."""
    hj = b.hoje().isoformat()
    with banco.mudar() as d:
        if d.get("aviso_em") == hj:
            return
        d["aviso_em"] = hj
        itens = sorted((a for a in d["atendimentos"] if a["data"] == hj and not a.get("cancelado")),
                       key=lambda a: a["hora"])
    if itens:
        plugin.mostrar(f"🩺 Hoje: {len(itens)} atendimento{'s' if len(itens) > 1 else ''}, o primeiro às {b.hora_falada(itens[0]['hora'])}")
