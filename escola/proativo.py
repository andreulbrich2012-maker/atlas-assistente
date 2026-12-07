"""Escola proativa: uma verificação por dia e avisos curtos.

  verificacao_diaria()  1x por dia lê o portal (notas + agenda + programação), atualiza o cache e
                        a memória e descobre o que é NOVO (prova, trabalho, apresentação que
                        ainda não tinha visto). Roda de manhã, junto do resumo da manhã
                        (tempo/manha.py → ler_escola). Se o portal pedir login, não insiste.
  itens_para_manha()    o que o bom dia fala da escola: o que é novo + o que vence em até 3 dias.
  conferir_do_dia()     rotina de reserva (13:30): se a manhã não verificou (não teve despertador),
                        verifica e, se tiver novidade, avisa curto (respeita o horário silencioso).
  oferta / contexto()   para trabalho ou apresentação, o Atlas PERGUNTA "quer que eu já comece o
                        trabalho X?" e guarda a oferta; o Haiku vê a oferta no prompt e só chama
                        comecar_trabalho se o usuário disser sim.
  preparar_trabalho()   o gancho: chama a ferramenta pedir_ao_claude pelo registro em tempo de
                        execução; se ela ainda não existe, só anota em escola/para_comecar.json.
                        NUNCA é chamado sozinho.
"""
import datetime as dt
import json
import logging

from executor.contrato import Resultado
from escola import memoria_escola, portal
from tempo import horas

log = logging.getLogger("atlas.escola")

DIAS_LEMBRAR = 3              # prova/trabalho que vence em até 3 dias entra no bom dia
DIAS_AGENDA = 21              # quanto à frente a agenda é lida
DIAS_ATRAS = 14               # e quanto para trás (o histórico dos trabalhos na memória)
HORA_CONFERIR = (13, 30)      # rotina de reserva, depois da aula
VALIDADE_OFERTA = 2           # dias que a pergunta "quer que eu comece?" fica valendo
IMPORTANTES = ("prova", "trabalho", "apresentacao")
NOME_CAT = {"prova": "prova", "trabalho": "trabalho", "apresentacao": "apresentação",
            "atividade": "atividade"}


# ---------------- estado (o que já foi visto/avisado) ----------------
def _arq(nome):
    return portal.pasta() / nome


def _ler(nome, padrao):
    try:
        return json.loads(_arq(nome).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def _gravar(nome, dados):
    tmp = _arq(nome).with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_arq(nome))


def _agora(agora=None) -> dt.datetime:
    return (agora or horas.agora()).astimezone(horas.FUSO)


# ---------------- datas faladas ----------------
def falta_dias(data: str, hoje: dt.date) -> int:
    try:
        return (dt.date.fromisoformat(data) - hoje).days
    except ValueError:
        return 999


def prazo_falado(data: str, hoje: dt.date) -> str:
    n = falta_dias(data, hoje)
    try:
        d = dt.date.fromisoformat(data)
    except ValueError:
        return data
    dia = portal.DIAS_SEMANA[d.weekday()]
    if n == 0:
        return f"hoje ({dia})"
    if n == 1:
        return f"amanhã ({dia})"
    if 1 < n < 7:
        return f"{dia}, {d:%d/%m} (em {n} dias)"
    return f"{dia}, {d:%d/%m}"


# ---------------- pendentes ----------------
def pendentes(agenda: dict | None, hoje: dt.date, categorias=IMPORTANTES) -> list:
    """Provas, trabalhos e apresentações de hoje em diante, em ordem de data."""
    itens = [i for i in (agenda or {}).get("itens") or []
             if i.get("codigo") == "C" and i.get("categoria") in categorias
             and falta_dias(i.get("data", ""), hoje) >= 0]
    return sorted(itens, key=lambda i: (i["data"], i["inicio"]))


def item_para_manha(i: dict, hoje: dt.date, novo: bool) -> dict:
    return {"id": i["id"], "materia": i.get("materia") or "", "categoria": i["categoria"],
            "tarefa": f"{NOME_CAT.get(i['categoria'], i['categoria'])}: {i['titulo']}",
            "prazo": prazo_falado(i["data"], hoje), "data": i["data"], "novo": novo,
            "titulo": i["titulo"], "detalhe": portal.limpar(i.get("detalhe"), 160)}


def _palpite_offline(i: dict) -> str:
    """Capítulo provável de uma prova só com o que já está guardado (sem abrir o navegador)."""
    from escola import livros as mod_livros
    livros = portal.carregar("livros")
    if not livros:
        return ""
    aulas = [{**a, "data": d["data"]} for d in (portal.carregar("cronograma") or {}).get("dias") or []
             for a in d.get("aulas") or []]
    caps = mod_livros.palpite(i, livros, aulas)["capitulos"]
    return "; ".join(c["nome"].split(" - ", 1)[-1] for c in caps[:2])


def itens_para_manha(agenda: dict | None, hoje: dt.date, novos_ids=()) -> list:
    out = []
    for i in pendentes(agenda, hoje):
        novo = i["id"] in novos_ids
        if novo or falta_dias(i["data"], hoje) <= DIAS_LEMBRAR:
            t = item_para_manha(i, hoje, novo)
            if i["categoria"] == "prova":
                try:
                    t["conteudo_provavel"] = _palpite_offline(i)
                except Exception:      # noqa: BLE001
                    log.exception("escola: palpite da prova")
            out.append(t)
    return out[:6]


# ---------------- verificação diária ----------------
def verificacao_diaria(nav=None, agora=None, forcar: bool = False, ler=None) -> dict:
    """{"ok", "erro", "itens" (para o bom dia), "novos" (ids)}. Lê o portal no máximo 1x por dia."""
    agora = _agora(agora)
    hoje = agora.date()
    estado = _ler("estado.json", {})
    if estado.get("verificado_em") == str(hoje) and not forcar and estado.get("ultimo"):
        return estado["ultimo"]
    from escola import ferias
    if ferias.em_ferias(hoje) and not forcar:          # férias: o portal nem é aberto
        return {"ok": True, "erro": None, "novos": [], "itens": [], "ferias": True}
    ler = ler or portal.ler_tudo
    notas = forcar or ferias.vez_das_notas(hoje, _dia_notas())
    try:
        dados = ler(dias_agenda=DIAS_AGENDA, dias_cronograma=3, desde_dias=DIAS_ATRAS, nav=nav,
                    agora=agora, notas=notas)
    except portal.SemLogin as e:
        log.warning("escola: portal sem login ou sem configurar")
        agenda = portal.carregar("agenda")
        return {"ok": False, "erro": str(e) or portal.SEM_LOGIN, "novos": [],
                "itens": itens_para_manha(agenda, hoje)}
    except Exception as e:       # noqa: BLE001 — sem portal o dia continua
        log.warning("escola: não consegui ler o portal (%s)", e)
        agenda = portal.carregar("agenda")
        return {"ok": False, "erro": "não consegui olhar o portal", "novos": [],
                "itens": itens_para_manha(agenda, hoje)}
    try:
        memoria_escola.atualizar(dados)
    except Exception:            # noqa: BLE001
        log.exception("escola: erro gravando a memória")
    vistos = estado.get("vistos") or {}
    primeira_vez = not vistos
    pend = pendentes(dados.get("agenda"), hoje)
    novos = [] if primeira_vez else [i["id"] for i in pend if i["id"] not in vistos]
    for i in (dados.get("agenda") or {}).get("itens") or []:
        if i.get("codigo") == "C":
            vistos.setdefault(i["id"], str(hoje))
    resultado = {"ok": True, "erro": None, "novos": novos, "notas": bool(notas),
                 "itens": itens_para_manha(dados.get("agenda"), hoje, set(novos))}
    estado.update({"verificado_em": str(hoje), "vistos": vistos, "ultimo": resultado})
    if notas:
        estado["notas_em"] = str(hoje)
    _gravar("estado.json", estado)
    guardar_oferta(resultado["itens"], hoje)
    return resultado


def _dia_notas() -> int:
    try:
        from tempo import noite
        return noite.config()["dia_notas"]
    except Exception:            # noqa: BLE001
        return 0


def ja_verificou_hoje(agora=None) -> bool:
    return _ler("estado.json", {}).get("verificado_em") == str(_agora(agora).date())


# ---------------- oferta "quer que eu já comece?" ----------------
def guardar_oferta(itens: list, hoje: dt.date):
    ofertas = [{"id": i["id"], "materia": i["materia"], "titulo": i["titulo"],
                "categoria": i["categoria"], "data": i["data"], "oferecida_em": str(hoje)}
               for i in itens if i["categoria"] in ("trabalho", "apresentacao")]
    if ofertas:
        _gravar("oferta.json", ofertas)


def ofertas_validas(agora=None) -> list:
    hoje = _agora(agora).date()
    return [o for o in _ler("oferta.json", [])
            if falta_dias(o.get("oferecida_em", ""), hoje) >= -VALIDADE_OFERTA
            and falta_dias(o.get("data", ""), hoje) >= 0]


def esquecer_oferta(item_id: str):
    _gravar("oferta.json", [o for o in _ler("oferta.json", []) if o.get("id") != item_id])


def plugin_ligado() -> bool:
    """O plugin "escola" (plugins/exemplos/escola) está ligado? Desligado, a escola fica quieta:
    sem conferir o portal depois da aula e sem a pergunta de começar trabalho no prompt."""
    try:
        from config import preferencias
        return bool(((preferencias.extra("plugins") or {}).get("escola") or {}).get("ligado"))
    except Exception:            # noqa: BLE001
        return False


def contexto(agora=None) -> str:
    """Para o prompt do Haiku: a pergunta de começar trabalho que está esperando resposta."""
    if not plugin_ligado():
        return ""
    ofertas = ofertas_validas(agora)
    if not ofertas:
        return ""
    partes = [f"{NOME_CAT.get(o['categoria'])} de {o['materia']} \"{o['titulo']}\" (para {o['data']})"
              for o in ofertas[:3]]
    return ("## Escola\nVocê pode ter perguntado ao usuário se quer que você já comece: "
            + "; ".join(partes) + ". Só chame comecar_trabalho se ele disser claramente que sim.")


# ---------------- frases do aviso ----------------
def texto_haiku(itens: list) -> str:
    """Linhas da escola para o bom dia (tempo/manha.py)."""
    if not itens:
        return ""
    partes = []
    for t in itens:
        novo = "NOVO " if t.get("novo") else ""
        palpite = (f" (conteúdo provável: {t['conteudo_provavel']}; confirme com ele)"
                   if t.get("conteudo_provavel") else "")
        partes.append(f"{novo}{t['tarefa']} de {t['materia']} para {t['prazo']}{palpite}".strip())
    linhas = ["Escola (portal): " + "; ".join(partes) + "."]
    if any(t["categoria"] in ("trabalho", "apresentacao") for t in itens):
        linhas.append("Para trabalho ou apresentação, pergunte curto se ele quer que você já comece "
                      "(ex.: 'quer que eu já comece o trabalho de História?'). Só comece com o sim "
                      "dele (ferramenta comecar_trabalho).")
    return "\n".join(linhas)


def frase_aviso(itens: list) -> str:
    """Aviso falado curto (rotina da tarde): no máximo duas coisas."""
    if not itens:
        return ""
    partes = [f"{t['tarefa'].split(':')[0]} de {t['materia']} {t['prazo'].split(' (')[0]}"
              for t in itens[:2]]
    novo = any(t.get("novo") for t in itens[:2])
    frase = ("Novidade da escola: " if novo else "Lembrete da escola: ") + " e ".join(partes) + "."
    oferta = next((t for t in itens[:2] if t["categoria"] in ("trabalho", "apresentacao")), None)
    if oferta:
        frase += f" Quer que eu já comece {'o trabalho' if oferta['categoria'] == 'trabalho' else 'a apresentação'} de {oferta['materia']}?"
    return frase


def conferir_do_dia(avisar=None, agora=None, nav=None, silencio=None) -> dict | None:
    """Rotina de reserva: se a manhã não verificou, verifica agora e avisa se tiver novidade."""
    if not plugin_ligado() or ja_verificou_hoje(agora):
        return None
    r = verificacao_diaria(nav=nav, agora=agora)
    itens = [t for t in r.get("itens") or [] if t.get("novo") or t["prazo"].startswith(("hoje", "amanhã"))]
    if not itens or avisar is None:
        return r
    if silencio is None:
        try:
            from config import preferencias
            silencio = preferencias.em_silencio
        except Exception:        # noqa: BLE001
            silencio = lambda: False      # noqa: E731
    if silencio():
        return r
    avisar(frase_aviso(itens))
    return r


# ---------------- o gancho para começar um trabalho ----------------
def _pedido_claude(item: dict) -> str:
    return (f"Trabalho da escola do usuário: {NOME_CAT.get(item.get('categoria'), 'trabalho')} "
            f"de {item.get('materia')}, \"{item.get('titulo')}\", para {item.get('data')}. "
            f"Orientações do professor: {portal.limpar(item.get('detalhe'), 1500) or '(sem orientações no portal)'}. "
            "Prepare um primeiro rascunho e um plano curto do que falta o usuário fazer; "
            "o trabalho é dele, então deixe claro o que ele precisa revisar e escrever com as palavras dele.")


def preparar_trabalho(item: dict, registro=None) -> Resultado:
    """Chama pedir_ao_claude pelo registro (se existir). Só depois do sim do usuário."""
    if registro is None:
        from executor import registro as mod_registro
        registro = mod_registro.atual()
    pedido = _pedido_claude(item)
    f = registro.ferramentas.get("pedir_ao_claude") if registro is not None else None
    if f is None:
        anotados = _ler("para_comecar.json", [])
        if not any(a.get("id") == item.get("id") for a in anotados):
            anotados.append({"id": item.get("id"), "materia": item.get("materia"),
                             "titulo": item.get("titulo"), "data": item.get("data"), "pedido": pedido})
            _gravar("para_comecar.json", anotados)
        return Resultado(True, f"Anotei o trabalho de {item.get('materia')} para começar assim que "
                               "eu puder chamar o Claude.", dados={"anotado": True})
    props = (f.parametros or {}).get("properties", {})
    obrig = (f.parametros or {}).get("required", [])
    campo = next((c for c in obrig if props.get(c, {}).get("type") == "string"), None) \
        or next((c for c in ("pedido", "tarefa", "texto", "prompt", "mensagem") if c in props), None) \
        or next((c for c, v in props.items() if v.get("type") == "string"), "pedido")
    args = {campo: pedido}
    for c in obrig:                       # outros obrigatórios de texto: um título curto
        if c not in args and props.get(c, {}).get("type") == "string":
            args[c] = f"Escola: {item.get('materia')} - {item.get('titulo')}"[:80]
    # o sim do usuário à pergunta "quer que eu comece?" é a confirmação
    return registro.executar("pedir_ao_claude", args, confirmado=True)
