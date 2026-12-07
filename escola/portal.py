"""Leitura do portal do aluno da escola (GVdasa, <escola>.aluno.gvdasa.com.br) pelo Chrome do Atlas.

Só funciona se a escola usa o portal GVdasa: o endereço vem do .env (ESCOLA_PORTAL, por
exemplo "minhaescola.aluno.gvdasa.com.br"). Sem ele, tudo daqui devolve SemPortal e o Atlas
segue sem o portal (as ferramentas dizem que ele não está configurado).

Como lê (leve e estável): numa aba do portal, um evaluate faz fetch na MESMA API JSON que o
front usa (api.gvdasa.com.br, sessão por cookie, credentials: "include"). Nada de clicar,
passar o mouse ou ler HTML. Uma chamada por vez, com pausa entre elas (PC fraco).

Endpoints (descobertos olhando o XHR do front, dezembro de 2026):
  portal/api/v1/Alunos/Enturmacoes?idPessoa=        matrículas (turma regular + eletivas)
  portal/api/v1/Enturmacoes/ComponentesCurriculares matérias e professores
  portal/api/v1/Ciclos?idCurso&idCiclo&ano&semestre trimestres e o trimestre atual
  portal/api/v1/Avaliacoes/Template/{curso}/{ciclo} id do boletim
  templatesboletins/api/v1/Avaliacoes?...           boletim (notas por trimestre, faltas)
  portal/api/v1/Alunos/HorariosAula?idsPessoas&dataInicial&dataFinal
        a agenda inteira: tipoEvento N=aula normal (verde), C=compromisso (LARANJA: prova,
        trabalho, apresentação, com título e "detalhe"), A=aula adicional, S=dia sem aula,
        F=feriado, R=reunião, M=evento do mural, G=evento
  portal/api/v1/Enturmacoes/Cronograma?idEnturmacao&dataAula&idTurma
        programação de aula de UM dia (conteúdo previsto/realizado de cada período);
        traz dataPosterior = próximo dia letivo

Login: a sessão é do usuário. Se cair na tela de login (loginservice) ou a
API responder 401/403, para e devolve SemLogin ("preciso que o usuário entre no portal de novo").
Nunca digita nada e nunca clica em "Sair".

Cache: <DADOS>/escola/{notas,agenda,cronograma}.json com "lido_em".
"""
import datetime as dt
import json
import logging
import re
import time
from collections import Counter
from pathlib import Path

from tempo import horas

log = logging.getLogger("atlas.escola")

SEM_PORTAL = "o portal da escola não está configurado (ESCOLA_PORTAL no .env)"
SEM_LOGIN = "preciso que o usuário entre no portal de novo"
PAUSA_MS = 1200                 # entre uma chamada e outra da API (PC fraco, servidor alheio)
ESPERA_ABA = 45.0               # s esperando uma aba nova do portal carregar

TIPOS = {"N": "aula", "A": "aula adicional", "C": "compromisso", "S": "dia sem aula",
         "F": "feriado", "R": "reunião", "M": "evento do mural", "G": "evento"}
DIAS_SEMANA = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")

_pasta: Path | None = None


class SemLogin(Exception):
    """O portal pediu login: só o usuário pode entrar."""


class SemPortal(SemLogin):
    """Nenhum portal configurado (ESCOLA_PORTAL vazio)."""


def host() -> str:
    """O endereço do portal do aluno (sem https://), do .env; vazio = sem portal."""
    import importlib
    import os
    importlib.import_module("config.ajustes")      # carrega o .env
    h = os.getenv("ESCOLA_PORTAL", "").strip()
    return h.removeprefix("https://").removeprefix("http://").split("/")[0]


def inicio() -> str:
    return f"https://{host()}/pagina-inicial"


class ErroPortal(Exception):
    pass


# ---------------- pasta e cache ----------------
def definir_pasta(pasta) -> None:
    """Troca a pasta de dados (os testes usam uma pasta temporária)."""
    global _pasta
    _pasta = Path(pasta) if pasta is not None else None


def pasta() -> Path:
    base = _pasta
    if base is None:
        from config import ajustes
        base = ajustes.DADOS
    p = base / "escola"
    p.mkdir(parents=True, exist_ok=True)
    return p


def salvar(nome: str, dados: dict, agora: dt.datetime | None = None) -> dict:
    dados = dict(dados)
    dados["lido_em"] = (agora or horas.agora()).astimezone(horas.FUSO).isoformat(timespec="seconds")
    caminho = pasta() / f"{nome}.json"
    tmp = caminho.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(caminho)
    return dados


def carregar(nome: str) -> dict | None:
    try:
        return json.loads((pasta() / f"{nome}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def idade_horas(dados: dict | None, agora: dt.datetime | None = None) -> float:
    """Há quantas horas o cache foi lido (infinito se não tem)."""
    try:
        lido = dt.datetime.fromisoformat(dados["lido_em"])
    except (TypeError, KeyError, ValueError):
        return float("inf")
    return ((agora or horas.agora()) - lido).total_seconds() / 3600


# ---------------- o JavaScript que roda dentro da aba do portal ----------------
_JS = r"""async () => {
  const P = __PEDIDO__;
  if (/loginservice/i.test(location.href))
    return {login: true, url: location.href};
  if (!/gvdasa\.com\.br$/i.test(location.host)) return {carregando: true, url: location.href};
  const API = 'https://api.gvdasa.com.br';
  const dorme = ms => new Promise(r => setTimeout(r, ms));
  const pega = async (caminho) => {
    const r = await fetch(API + caminho, {credentials: 'include', headers: {Accept: 'application/json'}});
    if (r.status === 401 || r.status === 403) throw new Error('login');
    if (!r.ok) throw new Error('HTTP ' + r.status + ' ' + caminho.split('?')[0]);
    const t = await r.text();
    try { return JSON.parse(t); } catch (e) { return t; }
  };
  try {
    const idPessoa = localStorage.getItem('idAluno');
    const aluno = JSON.parse(localStorage.getItem('alunoAtual') || 'null');
    if (!idPessoa || !aluno) return {login: true, url: location.href};
    const ent = await pega('/portal/api/v1/Alunos/Enturmacoes?idPessoa=' + idPessoa);
    const reg = ent.find(e => e.ativa && e.cursoRegular) || ent.find(e => e.ativa) || ent[0];
    if (!reg) return {erro: 'sem matrícula'};
    const mats = aluno.matriculas || [];
    const mat = mats.find(m => m.idEstabelecimento === reg.idEstabelecimento) || mats[0] || {};
    const out = {
      enturmacoes: ent.map(e => ({curso: e.curso, ciclo: e.ciclo, turma: (e.turma || '').trim(),
        turno: e.turno, disciplina: e.descricaoDisciplina, regular: e.cursoRegular, ativa: e.ativa,
        ano: e.ano, inicio: e.dataInicioTurma, fim: e.dataTerminoTurma})),
      turma: {ano: reg.ano, ciclo: reg.ciclo, turma: (reg.turma || '').trim(), turno: reg.turno,
        curso: reg.curso, inicio: reg.dataInicioTurma, fim: reg.dataTerminoTurma}};
    if (P.notas) {
      out.componentes = (await pega('/portal/api/v1/Enturmacoes/ComponentesCurriculares?idEnturmacao=' + reg.idEnturmacao))
        .map(c => ({materia: c.descricao, professor: c.professor}));
      await dorme(P.pausa);
      const ciclos = await pega(`/portal/api/v1/Ciclos?idCurso=${reg.idCurso}&idCiclo=${reg.idCiclo}&ano=${reg.ano}&semestre=${reg.periodo}`);
      const c0 = (ciclos && ciclos[0]) || {};
      out.ciclo = {atual: c0.moduloAtual, modulos: (c0.modulos || []).map(m => ({n: m.numero, descricao: m.descricao, inicio: m.dataInicio, fim: m.dataTermino}))};
      await dorme(P.pausa);
      let tpl = await pega(`/portal/api/v1/Avaliacoes/Template/${reg.idCurso}/${reg.idCiclo}?estabelecimento=${reg.idEstabelecimento}`);
      tpl = String(tpl).replace(/"/g, '').trim();
      await dorme(P.pausa);
      const b = await pega(`/templatesboletins/api/v1/Avaliacoes?idEnturmacao=${reg.idEnturmacao}&idTemplate=${tpl}&idCurso=${reg.idCurso}&ano=${reg.ano}&idCiclo=${reg.idCiclo}&idTurma=${reg.idTurma}&idAluno=${mat.idAluno}&periodo=${reg.periodo}`);
      out.boletim = (b.cursos || []).map(c => ({media: c.mediaAprovacao,
        modulos: (c.modulos || []).map(m => ({n: m.nroModulo, descricao: m.descricao, final: m.ehModuloFinal,
          tipos: (m.tiposAvaliacao || []).map(t => ({id: String(t.idTipoAvaliacao), d: t.descricao}))})),
        disciplinas: (c.disciplinas || []).map(d => ({nome: d.descricao, area: d.descricaoAreaConhecimento,
          extra: d.extraCurricular, modulos: (d.modulos || []).map(m => ({n: m.nroModulo,
            av: (m.avaliacoes || []).map(a => ({t: String(a.idTipoAvaliacao), v: a.valor, f: a.numeroFaltas, p: a.percentualFrequencia}))}))}))}));
      await dorme(P.pausa);
    }
    if (P.agenda) {
      const h = await pega(`/portal/api/v1/Alunos/HorariosAula?idsPessoas=${idPessoa}&dataInicial=${P.agenda[0]}&dataFinal=${P.agenda[1]}`);
      out.horarios = ((h && h[0]) || {}).horariosAula || [];
      out.horarios = out.horarios.map(x => ({titulo: x.titulo, ini: x.dataInicio, fim: x.dataTermino, tipo: x.tipoEvento,
        materia: x.descricaoDisciplina, professor: x.nomeProfessor, detalhe: x.detalhe, id: x.idPlanoAvaliacao}));
      await dorme(P.pausa);
    }
    if (P.cronograma) {
      out.cronograma = [];
      let d = P.cronograma[0];
      for (let i = 0; i < 15 && d && d <= P.cronograma[1]; i++) {
        const c = await pega(`/portal/api/v1/Enturmacoes/Cronograma?idEnturmacao=${reg.idEnturmacao}&dataAula=${d}&idTurma=${reg.idTurma}`);
        const conteudo = (a, nome) => ((a.conteudoAula || []).find(x => new RegExp(nome, 'i').test(x.titulo || '')) || {}).conteudo || '';
        out.cronograma.push({data: c.dataAula, letivo: c.diaLetivo, feriado: c.feriado, descricaoFeriado: c.descricaoFeriado,
          aulas: (c.aulas || []).map(a => ({materia: a.disciplina, professor: a.professor, horario: a.horario,
            ini: a.horarioInicio, fim: a.horarioTermino, avaliacao: a.avaliacao, descAvaliacao: a.descricaoAvaliacao,
            evento: a.eventoPedagogicoDescricao, cancelada: a.aulaCancelada, adicional: a.aulaAdicional,
            previsto: conteudo(a, 'previsto'), realizado: conteudo(a, 'realizado')}))});
        const prox = (c.dataPosterior || '').slice(0, 10);
        if (!prox || prox <= d) break;
        d = prox;
        await dorme(P.pausa);
      }
    }
    return out;
  } catch (e) {
    const m = String((e && e.message) || e);
    return m === 'login' ? {login: true, url: location.href} : {erro: m};
  }
}"""


def montar_js(pedido: dict) -> str:
    pedido = dict(pedido)
    pedido.setdefault("pausa", PAUSA_MS)
    return _JS.replace("__PEDIDO__", json.dumps(pedido, ensure_ascii=False))


# ---------------- conversa com o Chrome do Atlas ----------------
def _alvo(aba: dict) -> str:
    return aba.get("targetId") or aba.get("suggestedTargetId") or aba.get("tabId")


def consultar(pedido: dict, nav=None, espera: float = ESPERA_ABA) -> dict:
    """Roda o JS na aba do portal e devolve o JSON cru. Usa a aba que já existe; se não tem,
    abre uma (e fecha no fim). Deixa o gateway como estava. SemLogin se precisar entrar."""
    if not host():
        raise SemPortal(SEM_PORTAL)
    if nav is None:
        from executor.ferramentas import navegador as nav
    gateway_estava = nav.gateway_no_ar()
    minha = None
    try:
        nav.garantir()
        abas = nav.api("GET", "/tabs").get("tabs", [])
        aba = next((a for a in abas if host() in (a.get("url") or "")), None)
        if aba is None:
            if any("loginservice" in (a.get("url") or "") for a in abas):
                raise SemLogin(SEM_LOGIN)
            aba = nav.api("POST", "/tabs/open", {"url": inicio()})
            minha = _alvo(aba)
            time.sleep(4)
        alvo = _alvo(aba)
        js = montar_js(pedido)
        limite = time.time() + espera
        while True:
            r = nav.agir({"kind": "evaluate", "fn": js, "targetId": alvo}, 150).get("result")
            if isinstance(r, dict) and r.get("login"):
                raise SemLogin(SEM_LOGIN)
            if isinstance(r, dict) and r.get("erro"):
                raise ErroPortal(str(r["erro"]))
            if isinstance(r, dict) and not r.get("carregando"):
                return r
            if time.time() > limite:
                raise ErroPortal("o portal não carregou")
            time.sleep(2)
    finally:
        if minha:
            try:
                nav.api("DELETE", f"/tabs/{minha}")
            except Exception:   # noqa: BLE001
                pass
        if not gateway_estava:
            try:
                nav.descer_gateway()
            except Exception:   # noqa: BLE001
                pass


# ---------------- limpeza de texto ----------------
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_FONE = re.compile(r"(\+?55\s?)?\(?\d{2}\)?\s?9?\d{4}[-\s]?\d{4}")


def limpar(texto, limite: int = 600) -> str:
    """Sem email e telefone, espaços normais, cortado no limite."""
    t = _EMAIL.sub("[email]", str(texto or ""))
    t = _FONE.sub("[telefone]", t)
    t = " ".join(t.split())
    return t if len(t) <= limite else t[:limite - 1].rstrip() + "…"


def _num(valor):
    try:
        return float(str(valor).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def _nota_txt(valor) -> str:
    v = str(valor or "").strip()
    return v if v and _num(v) is not None else ""


# ---------------- notas ----------------
def parse_notas(cru: dict) -> dict:
    turma = cru.get("turma") or {}
    profs = {c["materia"]: c.get("professor") or "" for c in cru.get("componentes") or []}
    ciclo = cru.get("ciclo") or {}
    materias, media = [], None
    for curso in cru.get("boletim") or []:
        media = media or curso.get("media")
        tipos_final = {}
        for m in curso.get("modulos") or []:
            if m.get("final"):
                tipos_final = {t["id"]: t.get("d") or "" for t in m.get("tipos") or []}
        for d in curso.get("disciplinas") or []:
            item = {"materia": d.get("nome") or "", "professor": profs.get(d.get("nome"), ""),
                    "area": d.get("area") or "", "trimestres": {}, "faltas": {},
                    "media_anual": "", "situacao": ""}
            for m in d.get("modulos") or []:
                n = str(m.get("n"))
                av = m.get("av") or []
                if n != "0":
                    for a in av:
                        if a.get("t") == "2" and _nota_txt(a.get("v")):
                            item["trimestres"][n] = _nota_txt(a["v"])
                        elif a.get("t") == "10" and str(a.get("f") or a.get("v") or "").strip().isdigit():
                            item["faltas"][n] = int(str(a.get("f") or a.get("v")).strip())
                    continue
                for a in av:                    # módulo final: média anual e situação
                    desc = tipos_final.get(a.get("t"), "")
                    v = str(a.get("v") or "").strip()
                    if not item["media_anual"] and re.search(r"m[ée]dia", desc, re.I) and _nota_txt(v):
                        item["media_anual"] = _nota_txt(v)
                    if re.search(r"aprovad|reprovad|recupera|exame|cursando", v, re.I):
                        item["situacao"] = v
            if item["materia"]:
                materias.append(item)
    return {"ano": turma.get("ano") or "", "ciclo": turma.get("ciclo") or "",
            "turma": turma.get("turma") or "", "turno": turma.get("turno") or "",
            "media_aprovacao": (str(media).replace(".", ",").rstrip("0").rstrip(",") if media else ""),
            "trimestre_atual": str(ciclo.get("atual") or ""),
            "trimestres": ciclo.get("modulos") or [], "materias": materias}


# ---------------- agenda ----------------
_PROVA = re.compile(r"\b(prova|avaliac|teste|exame|recuperac|simulado|quiz)")
_APRESENTACAO = re.compile(r"\b(apresenta|seminari|debate|cupula|exposic|feira)")
_TRABALHO = re.compile(r"\b(trabalho|maquete|pesquisa|mapa mental|linha do tempo|jornal|entrega|"
                       r"reels|video|cartaz|redac|relatorio|projeto|resenha|portfolio|lista de exerc)")


def categoria(titulo: str, detalhe: str = "") -> str:
    """prova | apresentacao | trabalho | atividade (pelo título primeiro, depois o detalhe)."""
    t = horas.sem_acento(titulo or "").lower()
    d = horas.sem_acento(detalhe or "").lower()
    if _PROVA.search(t) and not t.startswith("revisao"):
        return "prova"
    if _APRESENTACAO.search(t):
        return "apresentacao"
    if _TRABALHO.search(t):
        return "apresentacao" if _APRESENTACAO.search(d) else "trabalho"
    if _APRESENTACAO.search(d):
        return "apresentacao"
    if _PROVA.search(d) and not t.startswith("revisao"):
        return "prova"
    if _TRABALHO.search(d):
        return "trabalho"
    return "atividade"


def _data_hora(texto: str):
    """'2026-12-07T07:30:00+00:00' → ('2026-12-07', '07:30'). O fuso que a API manda é falso:
    o horário já é o local (o próprio front ignora o fuso)."""
    texto = str(texto or "")
    return texto[:10], texto[11:16]


def parse_agenda(cru: dict) -> dict:
    itens, aulas, vistos = [], [], {}
    for h in sorted(cru.get("horarios") or [], key=lambda x: str(x.get("ini"))):
        data, ini = _data_hora(h.get("ini"))
        _, fim = _data_hora(h.get("fim"))
        codigo = h.get("tipo") or ""
        materia = (h.get("materia") or "").strip()
        if codigo in ("N", "A"):
            aulas.append([data, ini, fim, materia, h.get("professor") or "", codigo])
            if codigo == "N":
                continue
        titulo = limpar(h.get("titulo"), 120)
        detalhe = limpar(h.get("detalhe"), 600)
        chave = h.get("id") or f"{data}|{materia}|{titulo}".lower()
        if chave in vistos:                       # o mesmo compromisso em dois períodos seguidos
            vistos[chave]["fim"] = max(vistos[chave]["fim"], fim)
            continue
        if codigo == "C":
            cat = categoria(titulo, detalhe)
        elif codigo in ("S", "F"):
            cat = "sem_aula"
        elif codigo == "A":
            cat = "aula_extra"
        else:
            cat = "evento"
        item = {"id": chave, "data": data, "inicio": ini, "fim": fim, "codigo": codigo,
                "tipo": TIPOS.get(codigo, codigo), "categoria": cat,
                "materia": materia if codigo not in ("S", "F") else "",
                "professor": h.get("professor") or "", "titulo": titulo, "detalhe": detalhe}
        vistos[chave] = item
        itens.append(item)
    return {"itens": itens, "aulas": aulas}


def grade_semanal(aulas: list) -> dict:
    """{0..6: [[ini, fim, materia], ...]}: a sequência de aulas mais comum de cada dia da semana."""
    por_dia = {}
    for data, ini, fim, materia, _prof, codigo in aulas:
        if codigo != "N":
            continue
        por_dia.setdefault(data, []).append((ini, fim, materia))
    contagem = {}
    for data, lista in por_dia.items():
        try:
            wd = dt.date.fromisoformat(data).weekday()
        except ValueError:
            continue
        contagem.setdefault(wd, Counter())[tuple(sorted(lista))] += 1
    return {wd: [list(x) for x in c.most_common(1)[0][0]] for wd, c in sorted(contagem.items())}


# ---------------- programação de aula ----------------
_PERIODO = re.compile(r"(\d+)\s*º")


def parse_cronograma(cru: dict) -> dict:
    dias = []
    for d in cru.get("cronograma") or []:
        aulas = []
        for a in d.get("aulas") or []:
            m = _PERIODO.search(a.get("horario") or "")
            aulas.append({"periodo": int(m.group(1)) if m else None,
                          "inicio": a.get("ini") or "", "fim": a.get("fim") or "",
                          "materia": a.get("materia") or "", "professor": a.get("professor") or "",
                          "previsto": limpar(a.get("previsto"), 500),
                          "realizado": limpar(a.get("realizado"), 500),
                          "avaliacao": bool(a.get("avaliacao")),
                          "cancelada": bool(a.get("cancelada")), "adicional": bool(a.get("adicional")),
                          "evento": limpar(a.get("evento"), 200)})
        dias.append({"data": str(d.get("data") or "")[:10], "letivo": bool(d.get("letivo")),
                     "feriado": bool(d.get("feriado")),
                     "descricao_feriado": limpar(d.get("descricaoFeriado"), 120), "aulas": aulas})
    return {"dias": dias}


def periodos(cronograma: dict) -> list:
    """[[n, ini, fim], ...] dos períodos que apareceram na programação de aula."""
    vistos = {}
    for d in (cronograma or {}).get("dias") or []:
        for a in d.get("aulas") or []:
            if a.get("periodo") and a.get("inicio"):
                vistos.setdefault(a["periodo"], [a["periodo"], a["inicio"], a["fim"]])
    return [vistos[k] for k in sorted(vistos)]


# ---------------- leituras (com cache) ----------------
def _hoje(agora=None) -> dt.date:
    return (agora or horas.agora()).astimezone(horas.FUSO).date()


def ler_tudo(dias_agenda: int = 21, dias_cronograma: int = 3, desde_dias: int = 0, nav=None,
             agora: dt.datetime | None = None, notas: bool = True) -> dict:
    """Uma visita ao portal: notas + agenda + programação de aula. Grava os três caches."""
    hoje = _hoje(agora)
    pedido = {"notas": notas,
              "agenda": [str(hoje - dt.timedelta(days=desde_dias)), str(hoje + dt.timedelta(days=dias_agenda))],
              "cronograma": [str(hoje), str(hoje + dt.timedelta(days=dias_cronograma))]}
    cru = consultar(pedido, nav=nav)
    saida = {"turma": cru.get("turma") or {}, "enturmacoes": cru.get("enturmacoes") or []}
    if notas:
        saida["notas"] = salvar("notas", parse_notas(cru), agora)
    ag = parse_agenda(cru)
    ag.update({"de": pedido["agenda"][0], "ate": pedido["agenda"][1], "turma": saida["turma"],
               "enturmacoes": saida["enturmacoes"]})
    saida["agenda"] = salvar("agenda", ag, agora)
    cr = parse_cronograma(cru)
    cr.update({"de": pedido["cronograma"][0], "ate": pedido["cronograma"][1]})
    saida["cronograma"] = salvar("cronograma", cr, agora)
    return saida


def ler_notas(nav=None, agora=None) -> dict:
    cru = consultar({"notas": True}, nav=nav)
    return salvar("notas", parse_notas(cru), agora)


def ler_agenda(dias: int = 21, desde_dias: int = 0, nav=None, agora=None) -> dict:
    hoje = _hoje(agora)
    de, ate = str(hoje - dt.timedelta(days=desde_dias)), str(hoje + dt.timedelta(days=dias))
    cru = consultar({"agenda": [de, ate]}, nav=nav)
    ag = parse_agenda(cru)
    ag.update({"de": de, "ate": ate, "turma": cru.get("turma") or {},
               "enturmacoes": cru.get("enturmacoes") or []})
    return salvar("agenda", ag, agora)


def ler_cronograma(dias: int = 7, nav=None, agora=None) -> dict:
    hoje = _hoje(agora)
    de, ate = str(hoje), str(hoje + dt.timedelta(days=dias))
    cr = parse_cronograma(consultar({"cronograma": [de, ate]}, nav=nav))
    cr.update({"de": de, "ate": ate})
    return salvar("cronograma", cr, agora)
