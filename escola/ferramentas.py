"""Ferramentas da escola para o Haiku (todas LIVRE: só leem; comecar_trabalho só com o sim).

  como_estao_minhas_notas(materia=None)
  o_que_tem_na_escola(quando="hoje"|"amanha"|"semana")
  trabalhos_pendentes()
  comecar_trabalho(trabalho)          ← só depois do "sim" do usuário
  conteudo_do_livro(materia, paginas=None)
  provavel_conteudo(item)

Cache: notas valem 12 h, agenda e programação 6 h; mais velho que isso lê o portal de novo
(o usuário pode pedir "atualiza"). Sem login: usa o cache e avisa.
"""
import datetime as dt
import logging

from executor.contrato import Ferramenta, Nivel, Resultado
from escola import livros, portal, proativo
from tempo import horas

log = logging.getLogger("atlas.escola")

VALIDADE = {"notas": 12, "agenda": 6, "cronograma": 6}     # horas


def _hoje() -> dt.date:
    return horas.agora().astimezone(horas.FUSO).date()


def _obter(nome: str, atualizar: bool = False, leitor=None):
    """(dados, aviso). Usa o cache se for novo; senão lê o portal; se o portal falhar, o cache."""
    dados = portal.carregar(nome)
    if dados and not atualizar and portal.idade_horas(dados) < VALIDADE[nome]:
        return dados, ""
    leitor = leitor or {"notas": portal.ler_notas, "agenda": portal.ler_agenda,
                        "cronograma": portal.ler_cronograma}[nome]
    try:
        return leitor(), ""
    except portal.SemLogin as e:
        texto = str(e) or portal.SEM_LOGIN
        aviso = f"({texto[:1].upper() + texto[1:]}.)"
    except Exception as e:       # noqa: BLE001
        log.warning("escola: leitura de %s falhou (%s)", nome, e)
        aviso = "(Não consegui abrir o portal agora.)"
    if dados:
        return dados, aviso + f" Uso o que li em {str(dados.get('lido_em', ''))[:16].replace('T', ' ')}."
    return None, aviso


# ---------------- notas ----------------
def como_estao_minhas_notas(materia: str = "", atualizar: bool = False) -> Resultado:
    dados, aviso = _obter("notas", atualizar)
    if not dados:
        return Resultado(False, aviso or "Não consegui ver as notas.")
    materias = dados.get("materias") or []
    if materia:
        alvo = horas.sem_acento(materia).lower()
        materias = [m for m in materias if alvo in horas.sem_acento(m["materia"]).lower()
                    or horas.sem_acento(m["materia"]).lower() in alvo]
        if not materias:
            return Resultado(False, f"Não achei a matéria {materia} no boletim.")
    linhas = [f"Boletim {dados.get('ciclo', '')} {dados.get('ano', '')}: média para passar "
              f"{dados.get('media_aprovacao') or '?'}, trimestre atual {dados.get('trimestre_atual') or '?'}º."]
    media = float((dados.get("media_aprovacao") or "6").replace(",", "."))
    for m in materias:
        tri = ", ".join(f"{n}º tri {v}" for n, v in sorted(m["trimestres"].items())) or "sem nota ainda"
        extra = f"; média anual {m['media_anual']}" if m.get("media_anual") else ""
        baixas = [v for v in m["trimestres"].values() if (portal._num(v) or 10) < media]
        alerta = " (abaixo da média!)" if baixas else ""
        linhas.append(f"{m['materia']}: {tri}{extra}{alerta}.")
    if aviso:
        linhas.append(aviso)
    return Resultado(True, "\n".join(linhas), dados={"materias": materias}, verificado=not aviso)


# ---------------- agenda ----------------
def _dias(quando: str):
    hoje = _hoje()
    if quando == "amanha":
        return hoje + dt.timedelta(days=1), hoje + dt.timedelta(days=1)
    if quando == "semana":
        return hoje, hoje + dt.timedelta(days=7)
    return hoje, hoje


def _juntar_aulas(aulas: list) -> str:
    blocos = []
    for _data, ini, fim, materia, _prof, codigo in aulas:
        if blocos and blocos[-1][2] == materia and blocos[-1][1] == ini:
            blocos[-1][1] = fim
        else:
            blocos.append([ini, fim, materia, codigo])
    return ", ".join(f"{i} {m}" + (" (aula extra)" if c == "A" else "") for i, _f, m, c in blocos)


def o_que_tem_na_escola(quando: str = "hoje", atualizar: bool = False) -> Resultado:
    de, ate = _dias(quando)
    agenda, aviso = _obter("agenda", atualizar)
    if not agenda:
        return Resultado(False, aviso or "Não consegui ver a agenda da escola.")
    linhas = []
    dia = de
    while dia <= ate:
        d = str(dia)
        nome = f"{portal.DIAS_SEMANA[dia.weekday()]} {dia:%d/%m}"
        eventos = [i for i in agenda.get("itens") or [] if i["data"] == d]
        aulas = [a for a in agenda.get("aulas") or [] if a[0] == d]
        partes = []
        for e in eventos:
            if e["codigo"] in ("S", "F"):
                partes.append(f"sem aula ({e['titulo']})")
            elif e["codigo"] == "C":
                partes.append(f"{proativo.NOME_CAT.get(e['categoria'], 'atividade')} de {e['materia']}: "
                              f"{e['titulo']}" + (f" — {portal.limpar(e['detalhe'], 160)}" if e.get("detalhe") else ""))
            elif e["codigo"] != "A":
                partes.append(f"{e['tipo']}: {e['titulo']}")
        if quando != "semana" and aulas:
            partes.insert(0, "aulas: " + _juntar_aulas(aulas))
        if partes:
            linhas.append(f"{nome}: " + "; ".join(partes) + ".")
        elif quando != "semana":
            linhas.append(f"{nome}: nada na agenda da escola (sem aula ou fora do período).")
        dia += dt.timedelta(days=1)
    if quando != "semana":                     # o que o professor programou para a aula
        crono, _ = _obter("cronograma", atualizar)
        for d in (crono or {}).get("dias") or []:
            if de <= dt.date.fromisoformat(d["data"]) <= ate:
                prog = [f"{a['materia']}: {portal.limpar(a['previsto'], 140).rstrip('.')}" for a in d["aulas"]
                        if a.get("previsto")]
                vistos = []
                for p in prog:
                    if p not in vistos:
                        vistos.append(p)
                if vistos:
                    linhas.append("Programação: " + " | ".join(vistos) + ".")
    if quando == "semana" and not linhas:
        linhas.append("Nenhuma prova, trabalho ou evento na agenda da escola nos próximos 7 dias.")
    pend = [p for p in proativo.pendentes(agenda, _hoje())
            if dt.date.fromisoformat(p["data"]) > ate][:3]
    if pend:
        linhas.append("Depois: " + "; ".join(
            f"{proativo.NOME_CAT[p['categoria']]} de {p['materia']} {proativo.prazo_falado(p['data'], _hoje())}"
            for p in pend) + ".")
    if aviso:
        linhas.append(aviso)
    return Resultado(True, "\n".join(linhas), verificado=not aviso)


def trabalhos_pendentes(atualizar: bool = False) -> Resultado:
    agenda, aviso = _obter("agenda", atualizar)
    if not agenda:
        return Resultado(False, aviso or "Não consegui ver a agenda da escola.")
    hoje = _hoje()
    pend = proativo.pendentes(agenda, hoje)
    if not pend:
        texto = f"Nenhuma prova, trabalho ou apresentação marcada até {agenda.get('ate', 'as próximas semanas')}."
    else:
        texto = "\n".join(
            f"- {proativo.NOME_CAT[p['categoria']]} de {p['materia']}: {p['titulo']}, "
            f"{proativo.prazo_falado(p['data'], hoje)}"
            + (f". {portal.limpar(p['detalhe'], 180)}" if p.get("detalhe") else "")
            for p in pend)
    if aviso:
        texto += "\n" + aviso
    return Resultado(True, texto, dados={"itens": [p["id"] for p in pend]}, verificado=not aviso)


# ---------------- começar trabalho (só com o sim) ----------------
def _achar_item(texto: str, so_pendentes: bool = True):
    agenda = portal.carregar("agenda") or {}
    hoje = _hoje()
    itens = proativo.pendentes(agenda, hoje) if so_pendentes else [
        i for i in agenda.get("itens") or [] if i.get("codigo") == "C"]
    if not itens:
        return None
    alvo = horas.sem_acento(texto or "").lower()
    for i in itens:
        if i["id"] == texto:
            return i
    melhor, nota = None, 0
    palavras = set(alvo.split())
    for i in itens:
        base = horas.sem_acento(f"{i['materia']} {i['titulo']} {i['categoria']}").lower()
        n = sum(1 for p in palavras if len(p) > 2 and p in base)
        if n > nota:
            melhor, nota = i, n
    return melhor


def comecar_trabalho(trabalho: str) -> Resultado:
    item = _achar_item(trabalho)
    if item is None:
        return Resultado(False, "Não achei esse trabalho na agenda da escola.")
    res = proativo.preparar_trabalho(item)
    if res.ok:
        proativo.esquecer_oferta(item["id"])
    return res


# ---------------- livros (sumário guardado) ----------------
def _livros():
    return livros.livros(), ""


def conteudo_do_livro(materia: str, paginas: str = "") -> Resultado:
    dados, aviso = _livros()
    if not dados:
        return Resultado(False, aviso or "Ainda não tenho o sumário dos livros.")
    if not livros.achar_materia(dados, materia):
        return Resultado(False, f"Não achei livro de {materia}. Tenho: "
                         + ", ".join(dados.get("materias") or {}) + ".")
    if paginas:
        pags = livros.paginas_no_texto(paginas) or livros.faixa_de_paginas(paginas)
        if not pags:
            return Resultado(False, "Não entendi as páginas (ex.: '40 a 58').")
        m = livros._PARTE.search(paginas)
        caps = livros.capitulos_nas_paginas(dados, materia, pags[0], pags[1], int(m.group(1)) if m else None)
        if not caps:
            return Resultado(True, f"Nenhum capítulo de {materia} cobre as páginas {pags[0]} a {pags[1]}.")
        texto = f"Páginas {pags[0]}–{pags[1]} de {materia}: {livros.descrever(caps)}."
        if len({p for p, _ in caps}) > 1:
            texto += " (O livro tem duas partes; se ele disser qual, eu acerto.)"
    else:
        texto = livros.sumario(dados, materia)
    return Resultado(True, texto + (f"\n{aviso}" if aviso else ""), verificado=not aviso)


def provavel_conteudo(item: str) -> Resultado:
    alvo = _achar_item(item, so_pendentes=True) or _achar_item(item, so_pendentes=False)
    if alvo is None:
        return Resultado(False, "Não achei essa prova ou trabalho na agenda da escola.")
    dados, aviso = _livros()
    aulas = []
    try:                         # as últimas duas semanas de aula daquela matéria
        hoje = _hoje()
        cr = portal.parse_cronograma(portal.consultar(
            {"cronograma": [str(hoje - dt.timedelta(days=14)), str(max(hoje, dt.date.fromisoformat(alvo["data"])))]}))
        for d in cr["dias"]:
            for a in d["aulas"]:
                if d["data"] <= alvo["data"]:
                    aulas.append({**a, "data": d["data"]})
    except Exception as e:       # noqa: BLE001
        log.info("escola: sem programação recente (%s)", e)
        for d in (portal.carregar("cronograma") or {}).get("dias") or []:
            aulas += [{**a, "data": d["data"]} for a in d["aulas"]]
    p = livros.palpite(alvo, dados, aulas)
    if not p["texto"]:
        return Resultado(True, f"Não tenho pista do conteúdo de {alvo['titulo']} ({alvo['materia']}). "
                               "Pergunte ao usuário o que o professor falou.")
    texto = (f"{proativo.NOME_CAT[alvo['categoria']].capitalize()} de {alvo['materia']} "
             f"({alvo['data']}): {p['texto']}. É um PALPITE: confirme com o usuário "
             "(ex.: 'acho que vai ser sobre X, confere?').")
    if aviso:
        texto += f"\n{aviso}"
    return Resultado(True, texto, dados={"capitulos": p["capitulos"]})


# ---------------- lista para o Haiku ----------------
def _f(nome, descricao, props, obrig, funcao, tempo=120):
    return Ferramenta(nome=nome, descricao=descricao,
                      parametros={"type": "object", "properties": props, "required": obrig},
                      nivel=Nivel.LIVRE, funcao=funcao, tempo_maximo=tempo, tags=["escola"])


_ATUALIZAR = {"type": "boolean", "description": "true só se ele pedir para olhar o portal de novo agora."}

FERRAMENTAS = [
    _f("como_estao_minhas_notas",
       "Notas do usuário no portal da escola (boletim por trimestre e média anual). Sem matéria = todas.",
       {"materia": {"type": "string", "description": "Opcional: ex. 'matemática'."}, "atualizar": _ATUALIZAR},
       [], como_estao_minhas_notas),
    _f("o_que_tem_na_escola",
       "O que tem na escola: aulas, provas, trabalhos, eventos e dias sem aula (agenda do portal) e o "
       "conteúdo que o professor programou. Use para 'o que tem amanhã na escola?', 'tem prova essa semana?'.",
       {"quando": {"type": "string", "enum": ["hoje", "amanha", "semana"]}, "atualizar": _ATUALIZAR},
       [], o_que_tem_na_escola),
    _f("trabalhos_pendentes",
       "Provas, trabalhos e apresentações da escola que ainda vão acontecer, com data e orientação.",
       {"atualizar": _ATUALIZAR}, [], trabalhos_pendentes),
    _f("comecar_trabalho",
       "Começa a preparar um trabalho/apresentação da escola com o Claude. SÓ chame depois que o usuário "
       "respondeu SIM a 'quer que eu já comece o trabalho X?'. Nunca chame por conta própria.",
       {"trabalho": {"type": "string", "description": "Matéria e/ou título do trabalho (ex.: 'história jornal')."}},
       ["trabalho"], comecar_trabalho, 60),
    _f("conteudo_do_livro",
       "Sumário do livro da matéria (capítulos e páginas, se já estiver guardado) ou o que cai em certas páginas. "
       "Ex.: materia='ciências', paginas='40 a 58' (ou 'parte 2, 40 a 58').",
       {"materia": {"type": "string"}, "paginas": {"type": "string", "description": "Opcional."}},
       ["materia"], conteudo_do_livro, 150),
    _f("provavel_conteudo",
       "Palpite do conteúdo de uma prova ou trabalho da agenda: junta o que o professor escreveu, as "
       "últimas aulas e o sumário do livro. Depois PERGUNTE ao usuário se confere.",
       {"item": {"type": "string", "description": "Matéria e/ou título (ex.: 'prova de história')."}},
       ["item"], provavel_conteudo, 150),
]
