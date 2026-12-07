# SPDX-License-Identifier: MIT
"""Pacote Professor (sala de aula): turmas, chamada e frequência, notas e médias, correção de
prova por gabarito, plano de aula e lista de questões.

- Frequência: presenças / aulas registradas. A LDB (Lei 9.394/1996, art. 24, VI) pede 75% do
  total de horas letivas; o mínimo é configurável porque a regra da rede pode mudar a conta.
- O texto do plano de aula e das questões vem pronto do Haiku: aqui o plugin confere (minutos
  que somam a duração, gabarito que existe nas alternativas) e salva organizado em .md.
- Tudo fica no PC, na pasta do plugin.
"""
from __future__ import annotations

import re

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "sala.json", {"turmas": [], "gabaritos": [], "seq": 0})

LETRAS = "ABCDEFGH"


# ------------------------------------------------------------------ ajudas

def _cfg_num(chave, padrao):
    try:
        return float(plugin.configuracao(chave, padrao))
    except (TypeError, ValueError):
        return float(padrao)


def nomes_falados(valor) -> list[str]:
    """['Ana', 'João'] ou 'Ana, João e Pedro' -> lista de nomes."""
    if isinstance(valor, (list, tuple)):
        partes = [str(v) for v in valor]
    else:
        partes = re.split(r"\s*(?:,|;|\n| e )\s*", str(valor or ""))
    return [p.strip() for p in partes if p and p.strip() and b.normal(p) not in ("ninguem", "nenhum")]


def ler_numero(texto) -> float | None:
    t = b.normal(texto).replace(" e meio", ".5").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def ler_notas(valor) -> dict[str, float] | None:
    """{'Ana': 8} ou 'Ana 8; João 7,5' -> {'Ana': 8.0, 'João': 7.5}."""
    if isinstance(valor, dict):
        saida = {}
        for k, v in valor.items():
            n = ler_numero(v)
            if n is None:
                return None
            saida[str(k).strip()] = n
        return saida
    achados = re.findall(r"([^\W\d_][^\W\d_ ]*?(?: [^\W\d_]+)*)\s*[:=\-]?\s*(\d+(?:[.,]\d+)?)",
                         str(valor or ""))
    return {n.strip(): float(v.replace(",", ".")) for n, v in achados} or None


ORDINAIS = {"primeiro": "1", "primeira": "1", "segundo": "2", "segunda": "2", "terceiro": "3",
            "terceira": "3", "quarto": "4", "quinto": "5", "sexto": "6", "setimo": "7",
            "oitavo": "8", "nono": "9"}


def chave_turma(nome) -> str:
    """'Sétimo ano A' e '7º A' -> '7 a'."""
    t = b.normal(str(nome).replace("º", " ").replace("ª", " "))
    t = re.sub(r"(\d+)o\b", r"\1", t)
    t = re.sub(r"\b(\d+)([a-z])\b", r"\1 \2", t)
    palavras = [ORDINAIS.get(p, p) for p in t.split() if p not in ("ano", "serie", "turma", "do", "da", "de")]
    return " ".join(palavras)


def achar_turma(d, nome):
    """Turma igual (sem ligar para 'ano', 'º', ordinal por extenso); senão a única que contém o
    nome. Nunca 'parecida' (7º A e 7º B são turmas diferentes)."""
    alvo = chave_turma(nome)
    if not alvo:
        return None
    iguais = [t for t in d["turmas"] if chave_turma(t["nome"]) == alvo]
    if iguais:
        return iguais[0]
    contem = [t for t in d["turmas"] if re.search(rf"\b{re.escape(alvo)}\b", chave_turma(t["nome"]))]
    return contem[0] if len(contem) == 1 else None


def turma_nao_achada(d, nome) -> Resultado:
    if not d["turmas"]:
        return Resultado(False, "Ainda não tem turma cadastrada. Diga o nome da turma e os alunos.")
    return Resultado(False, f"Não achei a turma {nome}. Tenho: "
                     + b.lista_falada([t["nome"] for t in d["turmas"]]) + ".")


def casar_alunos(turma, nomes) -> tuple[list[str], list[str]]:
    """(nomes da lista da turma, nomes falados que não achei)."""
    lista = [{"nome": a} for a in turma["alunos"]]
    achados, faltando = [], []
    for n in nomes:
        alvo = b.normal(n)
        iguais = [a for a in turma["alunos"] if b.normal(a) == alvo]
        comeca = [a for a in turma["alunos"] if b.normal(a).startswith(alvo + " ")]
        if iguais:
            achados.append(iguais[0])
        elif len(comeca) == 1:
            achados.append(comeca[0])
        elif len(comeca) > 1:                      # "Ana" com Ana Clara e Ana Paula: pergunta
            faltando.append(n)
        else:
            a = b.achar(lista, n)
            (achados if a else faltando).append(a["nome"] if a else n)
    return achados, faltando


def nota_falada(v) -> str:
    return b.numero(v, 1)


def frequencia(turma, aluno) -> tuple[int, int, float]:
    """(aulas presentes, aulas dadas, porcentagem)."""
    dadas = presentes = 0
    for ch in turma["chamadas"].values():
        n = int(ch.get("aulas", 1))
        dadas += n
        if aluno not in ch.get("faltas", []):
            presentes += n
    return presentes, dadas, (100.0 * presentes / dadas if dadas else 100.0)


def media(turma, aluno) -> float | None:
    soma = pesos = 0.0
    for av in turma["avaliacoes"]:
        if aluno in av["notas"]:
            p = float(av.get("peso", 1) or 1)
            soma += av["notas"][aluno] * p
            pesos += p
    return soma / pesos if pesos else None


# ------------------------------------------------------------------ turmas

@plugin.ferramenta(
    descricao=("Cadastra uma turma do professor com a lista de alunos, ou junta/tira alunos de "
               "uma turma que já existe. Use antes de chamada, notas e correção."),
    parametros={"turma": {"type": "string", "description": "Nome da turma: '7º A', 'Terceirão'."},
                "alunos": {"type": "array", "items": {"type": "string"},
                           "description": "Nomes dos alunos para cadastrar ou juntar."},
                "remover": {"type": "array", "items": {"type": "string"},
                            "description": "Alunos que saíram da turma."},
                "disciplina": {"type": "string"}},
    obrigatorios=["turma"], nivel="avisa")
def sala_turma(turma: str, alunos=None, remover=None, disciplina: str = "") -> Resultado:
    novos = nomes_falados(alunos)
    sair = nomes_falados(remover)
    with banco.mudar() as d:
        t = achar_turma(d, turma)
        if t and chave_turma(t["nome"]) != chave_turma(turma) and novos:
            t = None                                   # cadastrar turma nova, não juntar
        if not t:
            if not novos:
                return Resultado(False, f"Diga os alunos da turma {turma} para eu cadastrar.")
            t = {"id": banco.novo_id(d), "nome": turma.strip(), "disciplina": disciplina.strip(),
                 "alunos": [], "chamadas": {}, "avaliacoes": []}
            d["turmas"].append(t)
        if disciplina.strip():
            t["disciplina"] = disciplina.strip()
        ja = {b.normal(a) for a in t["alunos"]}
        juntados = [n for n in novos if b.normal(n) not in ja and not ja.add(b.normal(n))]
        t["alunos"].extend(juntados)
        tirados, nao = casar_alunos(t, sair)
        t["alunos"] = [a for a in t["alunos"] if a not in tirados]
        t["alunos"].sort(key=b.normal)
        total = len(t["alunos"])
        nome = t["nome"]
    msg = f"Turma {nome} com {total} alunos."
    if juntados:
        msg += f" Entraram {len(juntados)}."
    if tirados:
        msg += f" Saíram: {b.lista_falada(tirados)}."
    if nao:
        msg += f" Não achei {b.lista_falada(nao)}."
    return Resultado(True, msg, dados={"turma": nome, "alunos": total})


# ------------------------------------------------------------------ chamada e frequência

@plugin.ferramenta(
    descricao=("Faz a chamada de uma turma: guarda quem faltou no dia (os outros ficam presentes) "
               "e avisa quem ficou abaixo da frequência mínima. Se ninguém faltou, mande faltaram vazio."),
    parametros={"turma": {"type": "string"},
                "faltaram": {"type": "array", "items": {"type": "string"}},
                "data": {"type": "string", "description": "'hoje' (padrão), 'ontem', '05/12'."},
                "aulas": {"type": "integer", "minimum": 1, "maximum": 10,
                          "description": "Quantas aulas seguidas foram nesse dia (padrão 1)."}},
    obrigatorios=["turma"], nivel="avisa")
def sala_chamada(turma: str, faltaram=None, data: str = "hoje", aulas: int = 1) -> Resultado:
    dia = b.ler_data(data or "hoje")
    if not dia:
        return Resultado(False, "Não entendi o dia da chamada.")
    minimo = _cfg_num("frequencia_minima", 75)
    with banco.mudar() as d:
        t = achar_turma(d, turma)
        if not t:
            return turma_nao_achada(d, turma)
        faltas, nao = casar_alunos(t, nomes_falados(faltaram))
        if nao:
            return Resultado(False, f"Não achei {b.lista_falada(nao)} na turma {t['nome']}. "
                             "Quer que eu cadastre?")
        t["chamadas"][dia.isoformat()] = {"aulas": int(aulas or 1), "faltas": faltas}
        alerta = [(a, frequencia(t, a)[2]) for a in faltas]
        alerta = [(a, p) for a, p in alerta if p < minimo]
        nome, presentes = t["nome"], len(t["alunos"]) - len(faltas)
    quando = b.data_falada(dia)
    if not faltas:
        msg = f"Chamada de {quando} no {nome}: todos os {presentes} presentes."
    else:
        msg = (f"Chamada de {quando} no {nome}: {presentes} presentes, "
               f"{len(faltas)} {'falta' if len(faltas) == 1 else 'faltas'} ({b.lista_falada(faltas)}).")
    if alerta:
        msg += " Atenção, abaixo de " + b.numero(minimo, 0) + "%: " + b.lista_falada(
            f"{a} com {b.numero(p, 0)}%" for a, p in alerta) + "."
        plugin.mostrar("📋 Frequência baixa: " + ", ".join(a for a, _ in alerta))
    return Resultado(True, msg, dados={"faltas": faltas, "alerta": [a for a, _ in alerta]})


@plugin.ferramenta(
    descricao=("Mostra a frequência de uma turma (quem está abaixo do mínimo, 75% pela LDB) ou de "
               "um aluno (aulas, faltas e porcentagem)."),
    parametros={"turma": {"type": "string"}, "aluno": {"type": "string"}},
    obrigatorios=["turma"])
def sala_frequencia(turma: str, aluno: str = "") -> Resultado:
    d = banco.ler()
    t = achar_turma(d, turma)
    if not t:
        return turma_nao_achada(d, turma)
    if not t["chamadas"]:
        return Resultado(True, f"Ainda não tem chamada no {t['nome']}.")
    minimo = _cfg_num("frequencia_minima", 75)
    if aluno.strip():
        achados, _ = casar_alunos(t, [aluno])
        if not achados:
            return Resultado(False, f"Não achei {aluno} no {t['nome']}.")
        a = achados[0]
        pres, dadas, pct = frequencia(t, a)
        msg = f"{a}: {dadas - pres} faltas em {dadas} aulas, {b.numero(pct, 0)}% de frequência."
        if pct < minimo:
            msg += f" Está abaixo de {b.numero(minimo, 0)}%."
        return Resultado(True, msg, dados={"aluno": a, "porcentagem": round(pct, 1), "aulas": dadas})
    baixos = sorted(((frequencia(t, a)[2], a) for a in t["alunos"]))
    baixos = [(p, a) for p, a in baixos if p < minimo]
    dadas = frequencia(t, "")[1]
    if not baixos:
        return Resultado(True, f"No {t['nome']}, todos estão com {b.numero(minimo, 0)}% ou mais, em {dadas} aulas.")
    lista = b.lista_falada(f"{a} com {b.numero(p, 0)}%" for p, a in baixos[:8])
    extra = f" e mais {len(baixos) - 8}" if len(baixos) > 8 else ""
    return Resultado(True, f"No {t['nome']}, abaixo de {b.numero(minimo, 0)}%: {lista}{extra}.",
                     dados=[{"aluno": a, "porcentagem": round(p, 1)} for p, a in baixos])


# ------------------------------------------------------------------ notas e médias

def _resumo_medias(t) -> tuple[str, dict]:
    minimo = _cfg_num("media_minima", 6)
    medias = {a: m for a in t["alunos"] if (m := media(t, a)) is not None}
    if not medias:
        return "Ainda sem notas.", {}
    geral = sum(medias.values()) / len(medias)
    abaixo = sorted((m, a) for a, m in medias.items() if m < minimo)
    msg = f"Média da turma {nota_falada(geral)}."
    if abaixo:
        msg += f" Abaixo de {nota_falada(minimo)}: " + b.lista_falada(
            f"{a} ({nota_falada(m)})" for m, a in abaixo[:8]) + "."
    else:
        msg += f" Ninguém abaixo de {nota_falada(minimo)}."
    return msg, {a: round(m, 2) for a, m in medias.items()}


def lancar(t, avaliacao: str, notas: dict, peso: float = 1) -> tuple[list, list]:
    """Grava as notas na avaliação (cria se não existe). (lançados, não achados)."""
    nomes = list(notas)
    achados, nao = casar_alunos(t, nomes)
    if nao:
        return [], nao
    av = b.achar(t["avaliacoes"], avaliacao)
    if not av or b.normal(av["nome"]) != b.normal(avaliacao):
        av = next((x for x in t["avaliacoes"] if b.normal(x["nome"]) == b.normal(avaliacao)), None)
    if not av:
        av = {"nome": avaliacao.strip() or f"Avaliação {len(t['avaliacoes']) + 1}", "peso": peso, "notas": {}}
        t["avaliacoes"].append(av)
    elif peso and peso != 1:
        av["peso"] = peso
    for falado, aluno in zip(nomes, achados):
        av["notas"][aluno] = round(float(notas[falado]), 2)
    return achados, []


@plugin.ferramenta(
    descricao=("Lança notas de uma avaliação (prova, trabalho) para alunos de uma turma e diz as "
               "médias (ponderadas pelo peso). Sem notas, só diz as médias da turma ou de um aluno."),
    parametros={"turma": {"type": "string"},
                "avaliacao": {"type": "string", "description": "Nome: 'Prova 1', 'Trabalho de ciências'."},
                "notas": {"type": "object", "additionalProperties": {"type": "number"},
                          "description": "Aluno -> nota. Ex.: {\"Ana\": 8, \"João\": 7.5}"},
                "peso": {"type": "number", "minimum": 0.1, "maximum": 10},
                "aluno": {"type": "string", "description": "Só as notas deste aluno."}},
    obrigatorios=["turma"], nivel="avisa")
def sala_notas(turma: str, avaliacao: str = "", notas=None, peso: float = 1,
               aluno: str = "") -> Resultado:
    maxima = _cfg_num("nota_maxima", 10)
    with banco.mudar() as d:
        t = achar_turma(d, turma)
        if not t:
            return turma_nao_achada(d, turma)
        msg = ""
        if notas:
            lidas = ler_notas(notas)
            if not lidas:
                return Resultado(False, "Não entendi as notas. Diga o nome e a nota de cada aluno.")
            fora = [n for n, v in lidas.items() if not 0 <= v <= maxima]
            if fora:
                return Resultado(False, f"Nota fora de 0 a {nota_falada(maxima)}: {b.lista_falada(fora)}.")
            lancados, nao = lancar(t, avaliacao, lidas, float(peso or 1))
            if nao:
                return Resultado(False, f"Não achei {b.lista_falada(nao)} no {t['nome']}.")
            msg = f"Lancei {len(lancados)} notas de {avaliacao or 'avaliação'} no {t['nome']}. "
        if aluno.strip():
            achados, _ = casar_alunos(t, [aluno])
            if not achados:
                return Resultado(False, f"Não achei {aluno} no {t['nome']}.")
            a = achados[0]
            tem = [(av["nome"], av["notas"][a]) for av in t["avaliacoes"] if a in av["notas"]]
            if not tem:
                return Resultado(True, msg + f"{a} ainda não tem nota.")
            m = media(t, a)
            return Resultado(True, msg + f"{a}: " + "; ".join(f"{n} {nota_falada(v)}" for n, v in tem)
                             + f". Média {nota_falada(m)}.", dados={"aluno": a, "media": round(m, 2)})
        resumo, medias = _resumo_medias(t)
    return Resultado(True, (msg + resumo).strip(), dados={"medias": medias})


# ------------------------------------------------------------------ correção por gabarito

def limpar_respostas(texto) -> str:
    """'A B C, d a' -> 'ABCDA'. Espaço e vírgula não contam; '-', '_', '.' = em branco."""
    return re.sub(r"[\s,;/|]+", "", str(texto or "")).upper().replace("_", "-").replace(".", "-")


def ler_respostas(valor) -> dict[str, str]:
    if isinstance(valor, dict):
        return {str(k).strip(): limpar_respostas(v) for k, v in valor.items()}
    saida = {}
    for pedaco in re.split(r"[;\n]+", str(valor or "")):
        m = re.fullmatch(r"\s*(.+?)\s*[:=\-]\s*(.+?)\s*", pedaco) or \
            re.fullmatch(r"\s*(.*[^\W\d_])\s+([A-Za-z](?:[\s,]*[A-Za-z\-_.])*)\s*", pedaco)
        if m:
            saida[m.group(1).strip()] = limpar_respostas(m.group(2))
    return saida


@plugin.ferramenta(
    descricao=("Corrige prova de múltipla escolha pelo gabarito (ex.: 'ABCDA'; '*' = questão "
               "anulada, vale para todos) e dá a nota de cada aluno, a média e a questão mais errada. "
               "Pode usar o gabarito de uma lista de questões salva. Com turma e avaliação, já lança as notas."),
    parametros={"gabarito": {"type": "string", "description": "Letras na ordem das questões: 'ABCDA'."},
                "respostas": {"type": "object", "additionalProperties": {"type": "string"},
                              "description": "Aluno -> letras marcadas na ordem. '-' = em branco."},
                "lista": {"type": "string", "description": "Título de uma lista de questões salva, para usar o gabarito dela."},
                "valor": {"type": "number", "description": "Quanto vale a prova (padrão: a nota máxima configurada)."},
                "turma": {"type": "string"},
                "avaliacao": {"type": "string", "description": "Nome da avaliação para lançar as notas."}},
    obrigatorios=["respostas"], nivel="avisa")
def sala_corrigir_prova(respostas, gabarito: str = "", lista: str = "", valor: float = 0,
                        turma: str = "", avaliacao: str = "") -> Resultado:
    gab = limpar_respostas(gabarito)
    if not gab and lista:
        g = b.achar(banco.ler()["gabaritos"], lista, campo="titulo")
        if not g:
            return Resultado(False, f"Não achei a lista {lista}. Diga o gabarito.")
        gab = g["gabarito"]
    if not gab or not re.fullmatch(r"[A-Z*]+", gab):
        return Resultado(False, "Preciso do gabarito, uma letra por questão, como A B C D A.")
    resp = ler_respostas(respostas)
    if not resp:
        return Resultado(False, "Não entendi as respostas. Diga o nome do aluno e as letras que ele marcou.")
    valor = float(valor or _cfg_num("nota_maxima", 10))
    n = len(gab)
    tamanho_errado = [a for a, r in resp.items() if len(r) != n]
    if tamanho_errado:
        return Resultado(False, f"O gabarito tem {n} questões, mas as respostas de "
                         f"{b.lista_falada(tamanho_errado)} não. Confira.")
    notas, acertos_q = {}, [0] * n
    for aluno, r in resp.items():
        certas = 0
        for i, (g, x) in enumerate(zip(gab, r)):
            if g == "*" or g == x:
                certas += 1
                acertos_q[i] += 1
        notas[aluno] = (certas, round(certas * valor / n, 1))
    msg_lanc = ""
    if turma.strip():
        with banco.mudar() as d:
            t = achar_turma(d, turma)
            if not t:
                return turma_nao_achada(d, turma)
            _, nao = lancar(t, avaliacao or "Prova", {a: v for a, (_, v) in notas.items()})
            if nao:
                return Resultado(False, f"Corrigi, mas não achei {b.lista_falada(nao)} no {t['nome']}. Não lancei.")
            msg_lanc = f" Notas lançadas em {avaliacao or 'Prova'} do {t['nome']}."
    partes = [f"{a} {nota_falada(v)} ({c} de {n})" for a, (c, v) in notas.items()]
    msg = "; ".join(partes[:10]) + (f" e mais {len(partes) - 10}" if len(partes) > 10 else "") + "."
    if len(notas) > 1:
        msg += f" Média {nota_falada(sum(v for _, v in notas.values()) / len(notas))}."
        valendo = [i for i in range(n) if gab[i] != "*"]
        if valendo:
            pior = min(valendo, key=lambda i: acertos_q[i])
            if acertos_q[pior] < len(notas):
                msg += f" A mais errada foi a {pior + 1}: {acertos_q[pior]} de {len(notas)} acertaram."
    return Resultado(True, msg + msg_lanc,
                     dados={"notas": {a: v for a, (_, v) in notas.items()},
                            "acertos": {a: c for a, (c, _) in notas.items()},
                            "acertos_por_questao": acertos_q})


# ------------------------------------------------------------------ plano de aula e questões

def cabecalho(titulo: str, serie: str, extra: str = "") -> str:
    prof = plugin.configuracao("professor", "") or ""
    escola = plugin.configuracao("escola", "") or ""
    linhas = [f"# {titulo}", ""]
    if escola:
        linhas.append(f"**Escola:** {escola}  ")
    if prof:
        linhas.append(f"**Professor(a):** {prof}  ")
    if serie:
        linhas.append(f"**Série/ano:** {serie}  ")
    if extra:
        linhas.append(extra)
    linhas.append(f"**Data:** {b.data_curta(b.hoje())}")
    return "\n".join(linhas) + "\n"


@plugin.ferramenta(
    descricao=("Salva um plano de aula que VOCÊ (Haiku) já escreveu: tema, série, duração, objetivos, "
               "etapas com minutos, recursos e avaliação. Confere se os minutos das etapas somam a "
               "duração da aula e guarda em .md organizado na pasta de planos."),
    parametros={"tema": {"type": "string"}, "serie": {"type": "string", "description": "'6º ano', '2ª série do médio'."},
                "duracao": {"type": "integer", "minimum": 5, "maximum": 600, "description": "Minutos da aula."},
                "objetivos": {"type": "array", "items": {"type": "string"}},
                "etapas": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"nome": {"type": "string"}, "minutos": {"type": "integer"},
                                   "descricao": {"type": "string"}},
                    "required": ["nome", "minutos"]}},
                "recursos": {"type": "array", "items": {"type": "string"}},
                "avaliacao": {"type": "string", "description": "Como vai avaliar a aprendizagem."},
                "disciplina": {"type": "string"},
                "habilidades_bncc": {"type": "array", "items": {"type": "string"},
                                     "description": "Códigos da BNCC, se souber com certeza."}},
    obrigatorios=["tema", "serie", "duracao", "objetivos", "etapas", "avaliacao"], nivel="avisa")
def sala_plano_aula(tema: str, serie: str, duracao: int, objetivos, etapas, avaliacao: str,
                    recursos=None, disciplina: str = "", habilidades_bncc=None) -> Resultado:
    objetivos = [str(o).strip() for o in (objetivos or []) if str(o).strip()]
    if not objetivos:
        return Resultado(False, "O plano precisa de pelo menos um objetivo.")
    lidas = []
    for e in etapas or []:
        if not isinstance(e, dict) or not str(e.get("nome", "")).strip():
            return Resultado(False, "Cada etapa precisa de nome e minutos.")
        try:
            m = int(e.get("minutos"))
        except (TypeError, ValueError):
            return Resultado(False, f"A etapa {e.get('nome')} está sem minutos.")
        if m <= 0:
            return Resultado(False, f"A etapa {e['nome']} está com {m} minutos.")
        lidas.append((str(e["nome"]).strip(), m, str(e.get("descricao", "") or "").strip()))
    if not lidas:
        return Resultado(False, "O plano precisa das etapas com os minutos.")
    soma = sum(m for _, m, _ in lidas)
    if soma != int(duracao):
        return Resultado(False, f"As etapas somam {soma} minutos, mas a aula tem {duracao}. "
                         "Ajuste os minutos e mande de novo.", dados={"soma": soma})
    extra = f"**Duração:** {duracao} minutos  "
    if disciplina:
        extra = f"**Disciplina:** {disciplina}  \n" + extra
    texto = [cabecalho(f"Plano de aula: {tema.strip()}", serie.strip(), extra), "## Objetivos", ""]
    texto += [f"- {o}" for o in objetivos]
    hab = [str(h).strip() for h in (habilidades_bncc or []) if str(h).strip()]
    if hab:
        texto += ["", "## Habilidades da BNCC", "", *[f"- {h}" for h in hab],
                  "", "_Confira os códigos em basenacionalcomum.mec.gov.br._"]
    rec = [str(r).strip() for r in (recursos or []) if str(r).strip()]
    if rec:
        texto += ["", "## Recursos", "", *[f"- {r}" for r in rec]]
    texto += ["", "## Etapas", "", "| Etapa | Minutos | Como |", "|---|---|---|"]
    texto += [f"| {n} | {m} | {desc.replace('|', '/')} |" for n, m, desc in lidas]
    texto += [f"| **Total** | **{soma}** | |", "", "## Avaliação", "", avaliacao.strip(), ""]
    destino = b.salvar_texto(plugin.pasta / "planos", f"{serie} {tema}", "\n".join(texto))
    plugin.mostrar(f"📝 {destino}")
    return Resultado(True, f"Plano de aula de {tema} salvo: {duracao} minutos em {len(lidas)} etapas.",
                     dados={"arquivo": str(destino)})


@plugin.ferramenta(
    descricao=("Salva uma lista de questões que VOCÊ (Haiku) já escreveu, com gabarito: múltipla "
               "escolha (alternativas + letra certa) ou discursiva (resposta esperada). Confere o "
               "gabarito, salva em .md (questões e, no fim, o gabarito) e guarda o gabarito para "
               "corrigir a prova depois."),
    parametros={"titulo": {"type": "string", "description": "Nome da lista: 'Prova 1 de frações'."},
                "tema": {"type": "string"}, "serie": {"type": "string"},
                "questoes": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"enunciado": {"type": "string"},
                                   "alternativas": {"type": "array", "items": {"type": "string"}},
                                   "resposta": {"type": "string", "description": "Letra certa (A, B...) ou a resposta esperada."},
                                   "explicacao": {"type": "string"}},
                    "required": ["enunciado", "resposta"]}}},
    obrigatorios=["titulo", "questoes"], nivel="avisa")
def sala_questoes(titulo: str, questoes, tema: str = "", serie: str = "") -> Resultado:
    if not questoes:
        return Resultado(False, "A lista está sem questões.")
    corpo, gab_md, letras = [], [], []
    for i, q in enumerate(questoes, 1):
        if not isinstance(q, dict) or not str(q.get("enunciado", "")).strip():
            return Resultado(False, f"A questão {i} está sem enunciado.")
        resp = str(q.get("resposta", "")).strip()
        alts = [str(a).strip() for a in (q.get("alternativas") or []) if str(a).strip()]
        if not resp:
            return Resultado(False, f"A questão {i} está sem resposta.")
        corpo += [f"**{i}.** {q['enunciado'].strip()}", ""]
        explic = str(q.get("explicacao", "") or "").strip()
        if alts:
            if len(alts) > len(LETRAS):
                return Resultado(False, f"A questão {i} tem alternativas demais.")
            letra = resp[:1].upper()
            if len(resp.rstrip(").")) > 1 or letra not in LETRAS[:len(alts)]:
                return Resultado(False, f"A resposta da questão {i} precisa ser uma letra de A a {LETRAS[len(alts) - 1]}.")
            alts = [re.sub(r"^[A-Ha-h][).]\s*", "", a) for a in alts]
            corpo += [f"{LETRAS[j].lower()}) {a}  " for j, a in enumerate(alts)] + [""]
            letras.append(letra)
            gab_md.append(f"{i}. {letra}" + (f" — {explic}" if explic else ""))
        else:
            corpo += ["_____________________________________________", ""]
            letras.append("*")
            gab_md.append(f"{i}. (discursiva) {resp}" + (f" — {explic}" if explic else ""))
    texto = [cabecalho(titulo.strip(), serie.strip(), f"**Tema:** {tema}  " if tema else ""),
             "**Nome:** ______________________________  **Turma:** ______", "", *corpo,
             "---", "", "## Gabarito (professor)", "", *gab_md, ""]
    destino = b.salvar_texto(plugin.pasta / "questoes", titulo, "\n".join(texto))
    gab = "".join(letras)
    with banco.mudar() as d:
        d["gabaritos"] = [g for g in d["gabaritos"] if b.normal(g["titulo"]) != b.normal(titulo)]
        d["gabaritos"].append({"titulo": titulo.strip(), "gabarito": gab, "arquivo": str(destino),
                               "data": b.hoje().isoformat()})
    plugin.mostrar(f"📝 {destino}")
    objetivas = sum(1 for x in letras if x != "*")
    msg = f"Lista {titulo} salva com {len(letras)} questões"
    msg += f", {objetivas} de múltipla escolha. Guardei o gabarito para corrigir depois." if objetivas else "."
    return Resultado(True, msg, dados={"arquivo": str(destino), "gabarito": gab})
