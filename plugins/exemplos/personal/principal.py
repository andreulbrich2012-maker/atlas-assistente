# SPDX-License-Identifier: MIT
"""Pacote Personal e academia: alunos, treinos A/B/C, avaliação física, aulas e mensalidades.

- Treinos por letra (A, B, C...), cada exercício com séries x repetições x carga. "O treino de
  hoje" segue o rodízio: depois do A vem o B, e assim por diante.
- Avaliação física: peso, altura, cintura e quadril; calcula IMC (faixas da OMS), relação
  cintura-quadril (risco pela OMS: 0,90 homens, 0,85 mulheres) e a evolução desde a última.
- Aulas com dia e hora; avisa quando bate com outra (com intervalo configurável).
- Mensalidade: dia de vencimento por aluno; diz quem pagou e quem está atrasado.
- Tudo fica no PC, na pasta do plugin. Não substitui avaliação médica.
"""
from __future__ import annotations

from datetime import date

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "academia.json", {"alunos": [], "aulas": [], "seq": 0})

AVISO = "Não substitui avaliação médica."


def _aluno(d: dict, nome: str) -> dict | None:
    return b.achar(d["alunos"], nome)


def _nao_achei(nome) -> Resultado:
    return Resultado(False, f"Não achei o aluno {nome}. Quer que eu cadastre?")


def _mes(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def _vencimento(ano: int, mes: int, dia: int) -> date:
    for dd in range(min(dia, 31), 0, -1):
        try:
            return date(ano, mes, dd)
        except ValueError:
            continue
    return date(ano, mes, 1)


def _atrasos(a: dict, hj: date) -> list[str]:
    """Meses ('2026-11') vencidos e não pagos desde o cadastro."""
    if not a.get("mensalidade") or not a.get("vencimento"):
        return []
    inicio = date.fromisoformat(a.get("cadastro") or hj.isoformat())
    ano, mes, falta = inicio.year, inicio.month, []
    while (ano, mes) <= (hj.year, hj.month):
        venc = _vencimento(ano, mes, int(a["vencimento"]))
        chave = f"{ano}-{mes:02d}"
        if inicio <= venc < hj and chave not in a.get("pagos", []):
            falta.append(chave)
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return falta


def _mes_falado(chave: str) -> str:
    ano, mes = chave.split("-")
    return f"{b.MESES[int(mes) - 1]}" + (f" de {ano}" if int(ano) != b.hoje().year else "")


# ------------------------------------------------------------------ alunos

@plugin.ferramenta(
    descricao=("Cadastra ou atualiza um aluno do personal/academia: objetivo (hipertrofia, "
               "emagrecimento, condicionamento...), mensalidade em reais, dia do vencimento, "
               "sexo (para a relação cintura-quadril), restrições e contato (fica só no PC)."),
    parametros={"nome": {"type": "string"}, "objetivo": {"type": "string"},
                "mensalidade": {"type": "number", "minimum": 0},
                "dia_vencimento": {"type": "integer", "minimum": 1, "maximum": 31},
                "sexo": {"type": "string", "enum": ["feminino", "masculino"]},
                "restricoes": {"type": "string", "description": "Lesões, liberação médica, cuidados."},
                "telefone": {"type": "string"}},
    obrigatorios=["nome"])
def personal_aluno(nome: str, objetivo: str = "", mensalidade: float | None = None,
                   dia_vencimento: int | None = None, sexo: str = "", restricoes: str = "",
                   telefone: str = "") -> Resultado:
    if not nome.strip():
        return Resultado(False, "Qual o nome do aluno?")
    with banco.mudar() as d:
        a = _aluno(d, nome)
        if a and b.normal(a["nome"]) != b.normal(nome) and not b.normal(a["nome"]).startswith(b.normal(nome)):
            a = None
        novo = a is None
        if novo:
            a = {"nome": nome.strip(), "cadastro": b.hoje().isoformat(), "treinos": {},
                 "ultimo_treino": "", "avaliacoes": [], "pagos": []}
            d["alunos"].append(a)
        for chave, valor in (("objetivo", objetivo.strip()), ("sexo", sexo), ("restricoes", restricoes.strip()),
                             ("telefone", telefone.strip())):
            if valor:
                a[chave] = valor
        if mensalidade is not None:
            a["mensalidade"] = round(float(mensalidade), 2)
        if dia_vencimento:
            a["vencimento"] = int(dia_vencimento)
    msg = f"{'Cadastrei' if novo else 'Atualizei'} {a['nome']}"
    if a.get("objetivo"):
        msg += f", objetivo {a['objetivo']}"
    if a.get("mensalidade"):
        msg += f", mensalidade de {b.reais(a['mensalidade'])}" + (f" todo dia {a['vencimento']}" if a.get("vencimento") else "")
    return Resultado(True, msg + ".", dados={"nome": a["nome"]})


# ------------------------------------------------------------------ treinos

def _exercicio_falado(e: dict) -> str:
    t = e["nome"]
    if e.get("series") and e.get("repeticoes"):
        t += f" {e['series']} séries de {e['repeticoes']}"
    elif e.get("series"):
        t += f" {e['series']} séries"
    elif e.get("repeticoes"):
        t += f" {e['repeticoes']}"
    if e.get("carga"):
        t += f" com {e['carga']}"
    return t


@plugin.ferramenta(
    descricao=("Monta (ou troca) o treino de uma letra (A, B, C...) de um aluno, com a lista de "
               "exercícios: nome, séries, repetições e carga. O personal dita e você organiza."),
    parametros={"aluno": {"type": "string"},
                "letra": {"type": "string", "description": "A, B, C, D ou E."},
                "exercicios": {"type": "array", "items": {"type": "object", "properties": {
                    "nome": {"type": "string"}, "series": {"type": "integer", "minimum": 1},
                    "repeticoes": {"type": "string", "description": "'12', '8 a 12', '30 segundos'."},
                    "carga": {"type": "string", "description": "'40 kg', 'peso do corpo'."}},
                    "required": ["nome"]}},
                "observacao": {"type": "string"}},
    obrigatorios=["aluno", "letra", "exercicios"])
def personal_treino_montar(aluno: str, letra: str, exercicios: list, observacao: str = "") -> Resultado:
    letra = b.normal(letra).replace("treino", "").strip().upper()[:1]
    if letra not in "ABCDE" or not letra:
        return Resultado(False, "Use as letras A, B, C, D ou E.")
    lista = [{"nome": str(e.get("nome", "")).strip(), "series": e.get("series"),
              "repeticoes": str(e.get("repeticoes") or "").strip(), "carga": str(e.get("carga") or "").strip()}
             for e in (exercicios or []) if isinstance(e, dict) and str(e.get("nome", "")).strip()]
    if not lista:
        return Resultado(False, "Quais exercícios vão no treino?")
    with banco.mudar() as d:
        a = _aluno(d, aluno)
        if not a:
            return _nao_achei(aluno)
        a["treinos"][letra] = {"exercicios": lista, "obs": observacao.strip(), "montado": b.hoje().isoformat()}
        letras = sorted(a["treinos"])
    return Resultado(True, f"Treino {letra} de {a['nome']} com {len(lista)} exercícios. "
                     f"Ele tem os treinos {b.lista_falada(letras)}.")


@plugin.ferramenta(
    descricao=("Diz o treino de hoje de um aluno, pelo rodízio A, B, C (ou a letra pedida), "
               "com séries, repetições e carga. Com concluido=true, marca que ele fez o treino "
               "e o rodízio anda."),
    parametros={"aluno": {"type": "string"},
                "letra": {"type": "string", "description": "Só se pedir uma letra específica."},
                "concluido": {"type": "boolean", "description": "True quando o aluno terminou o treino."}},
    obrigatorios=["aluno"])
def personal_treino_hoje(aluno: str, letra: str = "", concluido: bool = False) -> Resultado:
    with banco.mudar() as d:
        a = _aluno(d, aluno)
        if not a:
            return _nao_achei(aluno)
        letras = sorted(a["treinos"])
        if not letras:
            return Resultado(False, f"{a['nome']} ainda não tem treino montado.")
        pedida = b.normal(letra).replace("treino", "").strip().upper()[:1]
        if pedida:
            if pedida not in a["treinos"]:
                return Resultado(False, f"{a['nome']} não tem treino {pedida}. Tem {b.lista_falada(letras)}.")
            atual = pedida
        else:
            ult = a.get("ultimo_treino")
            atual = letras[(letras.index(ult) + 1) % len(letras)] if ult in letras else letras[0]
        if concluido:
            a["ultimo_treino"] = atual
            a.setdefault("feitos", []).append([b.hoje().isoformat(), atual])
            proximo = letras[(letras.index(atual) + 1) % len(letras)]
            return Resultado(True, f"Anotei: {a['nome']} fez o treino {atual}. O próximo é o {proximo}.")
        t = a["treinos"][atual]
    partes = [_exercicio_falado(e) for e in t["exercicios"]]
    msg = f"Hoje {a['nome']} faz o treino {atual}: " + "; ".join(partes) + "."
    if t.get("obs"):
        msg += f" Obs.: {t['obs']}."
    if a.get("restricoes"):
        msg += f" Cuidado: {a['restricoes']}."
    plugin.mostrar(f"🏋️ {a['nome']} – treino {atual}")
    return Resultado(True, msg, dados={"letra": atual, "exercicios": t["exercicios"]})


# ------------------------------------------------------------------ avaliação física

def faixa_imc(imc: float) -> str:
    if imc < 18.5:
        return "abaixo do peso"
    if imc < 25:
        return "peso adequado"
    if imc < 30:
        return "sobrepeso"
    if imc < 35:
        return "obesidade grau 1"
    if imc < 40:
        return "obesidade grau 2"
    return "obesidade grau 3"


@plugin.ferramenta(
    descricao=("Registra a avaliação física de um aluno (peso em kg, altura, cintura e quadril "
               "em cm) e calcula IMC, relação cintura-quadril e a evolução desde a última "
               "avaliação. Sem medidas, diz a última avaliação. Não substitui avaliação médica."),
    parametros={"aluno": {"type": "string"},
                "peso": {"type": "number", "minimum": 20, "maximum": 400},
                "altura": {"type": "number", "description": "Em metros (1,75) ou centímetros (175)."},
                "cintura": {"type": "number", "minimum": 30, "maximum": 250},
                "quadril": {"type": "number", "minimum": 30, "maximum": 250}},
    obrigatorios=["aluno"])
def personal_avaliacao(aluno: str, peso: float | None = None, altura: float | None = None,
                       cintura: float | None = None, quadril: float | None = None) -> Resultado:
    with banco.mudar() as d:
        a = _aluno(d, aluno)
        if not a:
            return _nao_achei(aluno)
        anterior = a["avaliacoes"][-1] if a["avaliacoes"] else None
        if peso is None and cintura is None and quadril is None:
            if not anterior:
                return Resultado(False, f"{a['nome']} ainda não tem avaliação. Me diga peso, altura, cintura e quadril.")
            atual, anterior, nova = anterior, (a["avaliacoes"][-2] if len(a["avaliacoes"]) > 1 else None), False
        else:
            if altura:
                alt = float(altura) / 100 if float(altura) > 3 else float(altura)
                if not 1.0 <= alt <= 2.5:
                    return Resultado(False, "Essa altura não parece certa. Diga em metros, como 1,75.")
                a["altura"] = alt
            atual = {"data": b.hoje().isoformat(), "peso": peso, "altura": a.get("altura"),
                     "cintura": cintura, "quadril": quadril}
            if atual["peso"] and atual["altura"]:
                atual["imc"] = round(atual["peso"] / atual["altura"] ** 2, 1)
            if cintura and quadril:
                atual["rcq"] = round(cintura / quadril, 2)
            a["avaliacoes"].append(atual)
            nova = True
        sexo = a.get("sexo", "")
    partes = []
    if atual.get("imc"):
        partes.append(f"IMC {b.numero(atual['imc'])}, {faixa_imc(atual['imc'])}")
    elif atual.get("peso") and not atual.get("altura"):
        partes.append("falta a altura para o IMC")
    if atual.get("rcq"):
        rcq = f"relação cintura-quadril {b.numero(atual['rcq'], 2)}"
        limite = {"masculino": 0.90, "feminino": 0.85}.get(sexo)
        if limite:
            rcq += ", risco aumentado" if atual["rcq"] >= limite else ", dentro do recomendado"
        partes.append(rcq)
    msg = (f"{a['nome']}: " if nova else f"Última avaliação de {a['nome']}, {b.data_falada(date.fromisoformat(atual['data']))}: ") \
        + (", ".join(partes) or "anotado") + "."
    if anterior:
        mud = []
        for campo, nome_c, un in (("peso", "peso", "quilos"), ("cintura", "cintura", "centímetros"),
                                  ("quadril", "quadril", "centímetros")):
            if atual.get(campo) is not None and anterior.get(campo) is not None:
                dif = round(atual[campo] - anterior[campo], 1)
                if dif:
                    mud.append(f"{nome_c} {'subiu' if dif > 0 else 'caiu'} {b.numero(abs(dif))} {un}")
                else:
                    mud.append(f"{nome_c} igual")
        if mud:
            msg += f" Desde {b.data_falada(date.fromisoformat(anterior['data']))}: " + ", ".join(mud) + "."
    if nova:
        plugin.mostrar(f"📏 {a['nome']}: " + " | ".join(partes))
    return Resultado(True, msg, dados=atual)


# ------------------------------------------------------------------ aulas

def _duracao() -> int:
    return int(plugin.configuracao("duracao_aula", 60) or 60)


def _batida(aulas, dia: str, hora: str, dur: int, ignorar=None):
    intv = int(plugin.configuracao("intervalo", 0) or 0)
    ini = max(0, b.minutos(hora) - intv)
    return b.conflito(aulas, dia, b.hhmm(ini), dur + (b.minutos(hora) - ini) + intv, ignorar)


@plugin.ferramenta(
    descricao=("Aulas do personal: 'marcar' uma aula com um aluno (dia e hora; avisa se bate com "
               "outra e não marca) ou 'ver' as aulas de um dia (padrão hoje)."),
    parametros={"acao": {"type": "string", "enum": ["marcar", "ver"]},
                "aluno": {"type": "string"},
                "data": {"type": "string", "description": "'hoje', 'quinta', '15/12'."},
                "hora": {"type": "string", "description": "'7h', '18:30'."},
                "duracao": {"type": "integer", "minimum": 15, "maximum": 240},
                "local": {"type": "string"}},
    obrigatorios=["acao"])
def personal_aula(acao: str, aluno: str = "", data: str = "hoje", hora: str = "",
                  duracao: int | None = None, local: str = "") -> Resultado:
    dia = b.ler_data(data or "hoje")
    if not dia:
        return Resultado(False, "Não entendi o dia.")
    dur = int(duracao or _duracao())
    if acao == "marcar":
        h = b.ler_hora(hora)
        if not aluno.strip() or not h:
            return Resultado(False, "Preciso do aluno, do dia e da hora.")
        with banco.mudar() as d:
            a = _aluno(d, aluno)
            nome = a["nome"] if a else aluno.strip()
            bate = _batida(d["aulas"], dia.isoformat(), h, dur)
            if bate:
                return Resultado(False, f"Bate com a aula de {bate['aluno']} às {b.hora_falada(bate['hora'])} "
                                 f"{b.data_falada(dia)}. Quer outro horário?")
            d["aulas"].append({"id": banco.novo_id(d), "aluno": nome, "data": dia.isoformat(),
                               "hora": h, "duracao": dur, "local": local.strip()})
        extra = "" if a else " Esse aluno ainda não está cadastrado."
        return Resultado(True, f"Aula com {nome} marcada {b.data_falada(dia)} às {b.hora_falada(h)}.{extra}")
    aulas = sorted((x for x in banco.ler()["aulas"] if x["data"] == dia.isoformat()
                    and (not aluno or b.normal(aluno) in b.normal(x["aluno"]))), key=lambda x: x["hora"])
    if not aulas:
        return Resultado(True, f"Nenhuma aula {b.data_falada(dia)}.")
    partes = [f"{b.hora_falada(x['hora'])} {x['aluno']}" for x in aulas]
    return Resultado(True, f"{b.data_falada(dia).capitalize()}: " + "; ".join(partes) + ".", dados=aulas)


@plugin.ferramenta(
    descricao="Desmarca a aula de um aluno num dia (pergunta antes).",
    parametros={"aluno": {"type": "string"}, "data": {"type": "string"},
                "hora": {"type": "string", "description": "Se o aluno tiver mais de uma aula no dia."}},
    obrigatorios=["aluno", "data"], nivel="confirma")
def personal_aula_desmarcar(aluno: str, data: str, hora: str = "") -> Resultado:
    dia = b.ler_data(data)
    if not dia:
        return Resultado(False, "Não entendi o dia.")
    h = b.ler_hora(hora) if hora else None
    with banco.mudar() as d:
        achadas = [x for x in d["aulas"] if x["data"] == dia.isoformat()
                   and b.normal(aluno) in b.normal(x["aluno"]) and (not h or x["hora"] == h)]
        if not achadas:
            return Resultado(False, f"Não achei aula de {aluno} {b.data_falada(dia)}.")
        x = achadas[0]
        d["aulas"].remove(x)
    return Resultado(True, f"Desmarquei a aula de {x['aluno']} {b.data_falada(dia)} às {b.hora_falada(x['hora'])}.")


# ------------------------------------------------------------------ mensalidades

@plugin.ferramenta(
    descricao=("Mensalidades dos alunos: 'pagar' anota que o aluno pagou (o mês atual ou o mais "
               "antigo atrasado, ou o mês dito); 'ver' diz quem está atrasado (e quanto) ou a "
               "situação de um aluno."),
    parametros={"acao": {"type": "string", "enum": ["pagar", "ver"]},
                "aluno": {"type": "string"},
                "mes": {"type": "string", "description": "Mês pago: 'dezembro', '11/2026'. Padrão: o mais antigo em aberto."}},
    obrigatorios=["acao"])
def personal_mensalidade(acao: str, aluno: str = "", mes: str = "") -> Resultado:
    hj = b.hoje()
    if acao == "pagar":
        if not aluno.strip():
            return Resultado(False, "Qual aluno pagou?")
        with banco.mudar() as d:
            a = _aluno(d, aluno)
            if not a:
                return _nao_achei(aluno)
            if mes:
                t = b.normal(mes)
                nomes = [b.normal(m) for m in b.MESES]
                if t.split()[0] in nomes:
                    n = nomes.index(t.split()[0]) + 1
                    ano = int(t.split()[-1]) if t.split()[-1].isdigit() else (hj.year if n <= hj.month + 1 else hj.year - 1)
                    chave = f"{ano}-{n:02d}"
                elif "/" in t:
                    m_, a_ = t.split("/")[:2]
                    chave = f"{int(a_) + (2000 if int(a_) < 100 else 0)}-{int(m_):02d}"
                else:
                    return Resultado(False, "Não entendi o mês.")
            else:
                atrasos = _atrasos(a, hj)
                chave = atrasos[0] if atrasos else _mes(hj)
            if chave not in a["pagos"]:
                a["pagos"].append(chave)
            falta = _atrasos(a, hj)
        msg = f"Anotei: {a['nome']} pagou {_mes_falado(chave)}."
        if falta:
            msg += f" Ainda deve {b.lista_falada([_mes_falado(m) for m in falta])}."
        return Resultado(True, msg, dados={"mes": chave})
    d = banco.ler()
    if aluno.strip():
        a = _aluno(d, aluno)
        if not a:
            return _nao_achei(aluno)
        falta = _atrasos(a, hj)
        if not a.get("mensalidade"):
            return Resultado(True, f"{a['nome']} não tem mensalidade cadastrada.")
        if falta:
            return Resultado(True, f"{a['nome']} está devendo {b.lista_falada([_mes_falado(m) for m in falta])}, "
                             f"{b.reais(a['mensalidade'] * len(falta))}.", dados=falta)
        return Resultado(True, f"{a['nome']} está em dia.", dados=[])
    atrasados = [(a, _atrasos(a, hj)) for a in d["alunos"]]
    atrasados = [(a, f) for a, f in atrasados if f]
    if not atrasados:
        return Resultado(True, "Ninguém com mensalidade atrasada.")
    partes = [f"{a['nome']} ({len(f)} {'mês' if len(f) == 1 else 'meses'}, {b.reais(a['mensalidade'] * len(f))})"
              for a, f in atrasados]
    total = sum(a["mensalidade"] * len(f) for a, f in atrasados)
    return Resultado(True, "Atrasados: " + "; ".join(partes) + f". Total {b.reais(total)}.",
                     dados=[a["nome"] for a, _ in atrasados])
