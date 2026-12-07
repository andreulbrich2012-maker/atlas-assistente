# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Tarefas: lista própria (no PC) ou Todoist.

Lista própria: <dados>/tarefas.json, com lista ("escola", "casa"...) e prazo (AAAA-MM-DD).
Todoist: API v1 (api.todoist.com/api/v1) com o token que a pessoa cola em Configurar; as
"listas" são os projetos do Todoist.
Achar uma tarefa: pelo número que o ver_tarefas falou, ou pelas palavras ("a de matemática").
"""
from __future__ import annotations

import json
import threading
import uuid
import unicodedata
import urllib.error
import urllib.request
from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

TODOIST = "https://api.todoist.com/api/v1"
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


class SemInternet(Exception):
    pass


class SemLogin(Exception):
    pass


def hoje() -> date:
    return date.today()


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def _data(texto: str) -> str:
    """'2026-12-11' (ou com hora) -> '2026-12-11'; inválido -> ''."""
    try:
        return date.fromisoformat((texto or "")[:10]).isoformat()
    except ValueError:
        return ""


# ------------------------------------------------------------------ onde ficam
class Local:
    nome = "no Atlas"

    def __init__(self):
        self.trava = threading.Lock()

    def _arq(self):
        return plugin.pasta / "tarefas.json"

    def _ler(self) -> list:
        try:
            d = json.loads(self._arq().read_text(encoding="utf-8"))
            return d if isinstance(d, list) else []
        except Exception:
            return []

    def _gravar(self, lista: list):
        tmp = self._arq().with_suffix(".tmp")
        tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self._arq())

    def listar(self) -> list:
        with self.trava:
            return [t for t in self._ler() if not t.get("feita")]

    def adicionar(self, texto: str, lista: str, prazo: str) -> dict:
        with self.trava:
            todas = self._ler()
            novo = {"id": uuid.uuid4().hex[:12], "texto": texto, "lista": lista,
                    "prazo": prazo, "feita": False}
            todas.append(novo)
            self._gravar(todas)
            return novo

    def _mudar(self, id_: str, apagar: bool):
        with self.trava:
            todas = self._ler()
            if apagar:
                todas = [t for t in todas if t["id"] != id_]
            else:
                for t in todas:
                    if t["id"] == id_:
                        t["feita"], t["feita_em"] = True, hoje().isoformat()
            # guarda só as feitas dos últimos 30 dias
            limite = (hoje() - timedelta(days=30)).isoformat()
            todas = [t for t in todas if not t.get("feita") or t.get("feita_em", "") >= limite]
            self._gravar(todas)

    def concluir(self, t: dict):
        self._mudar(t["id"], apagar=False)

    def apagar(self, t: dict):
        self._mudar(t["id"], apagar=True)


def pedir(metodo: str, caminho: str, token: str, corpo: dict | None = None):
    """Chamada à API do Todoist. Os testes trocam."""
    req = urllib.request.Request(TODOIST + caminho, method=metodo,
                                 data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"Authorization": f"Bearer {token}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            bruto = r.read()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise SemLogin("token recusado") from e
        raise SemInternet(str(e)) from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SemInternet(str(e)) from e
    return json.loads(bruto) if bruto.strip() else None


def _resultados(resp) -> list:
    if isinstance(resp, dict):
        return resp.get("results") or []
    return resp or []


class Todoist:
    nome = "no Todoist"

    def _token(self) -> str:
        tok = plugin.token("todoist")
        if not tok:
            raise SemLogin("sem token")
        return tok

    def _projetos(self, tok) -> dict:
        return {p["id"]: p.get("name", "") for p in _resultados(pedir("GET", "/projects", tok))}

    def listar(self) -> list:
        tok = self._token()
        projetos = self._projetos(tok)
        out = []
        for t in _resultados(pedir("GET", "/tasks", tok)):
            if t.get("checked") or t.get("is_completed"):
                continue
            lista = projetos.get(t.get("project_id"), "")
            out.append({"id": str(t["id"]), "texto": t.get("content", ""),
                        "lista": "" if lista.lower() in ("inbox", "entrada") else lista,
                        "prazo": _data(((t.get("due") or {}).get("date")) or "")})
        return out

    def adicionar(self, texto: str, lista: str, prazo: str) -> dict:
        tok = self._token()
        corpo = {"content": texto}
        if prazo:
            corpo["due_date"] = prazo
        if lista:
            alvo = _normal(lista)
            pid = next((i for i, n in self._projetos(tok).items() if _normal(n) == alvo), None)
            if pid is None:
                pid = pedir("POST", "/projects", tok, {"name": lista.strip().capitalize()})["id"]
            corpo["project_id"] = pid
        t = pedir("POST", "/tasks", tok, corpo) or {}
        return {"id": str(t.get("id", "")), "texto": texto, "lista": lista, "prazo": prazo}

    def concluir(self, t: dict):
        pedir("POST", f"/tasks/{t['id']}/close", self._token())

    def apagar(self, t: dict):
        pedir("DELETE", f"/tasks/{t['id']}", self._token())


_local = Local()
_todoist = Todoist()
_ultima_lista: list = []


def _onde():
    return _todoist if plugin.configuracao("onde", "atlas") == "todoist" else _local


def _erro(e: Exception) -> Resultado:
    if isinstance(e, SemLogin):
        return Resultado(False, "O Todoist não está ligado: cole o token em Configurar, no "
                                "plugin Tarefas.")
    return Resultado(False, "Estou sem internet para falar com o Todoist.")


# ------------------------------------------------------------------ falar
def _quando(prazo: str) -> str:
    if not prazo:
        return ""
    d = date.fromisoformat(prazo)
    dif = (d - hoje()).days
    if dif < 0:
        return "atrasada" if dif < -1 else "era para ontem"
    if dif == 0:
        return "para hoje"
    if dif == 1:
        return "para amanhã"
    if dif < 7:
        return f"para {DIAS[d.weekday()]}"
    return f"para {d.day:02d}/{d.month:02d}"


def _ordenar(lista: list) -> list:
    return sorted(lista, key=lambda t: (t.get("prazo") or "9999", t.get("texto", "")))


def _achar(qual: str, lista: list) -> tuple[dict | None, list]:
    """(achada, opcoes): pelo número do ver_tarefas ou pelas palavras."""
    q = (qual or "").strip()
    if q.isdigit() and _ultima_lista and 1 <= int(q) <= len(_ultima_lista):
        alvo = _ultima_lista[int(q) - 1]
        return next((t for t in lista if t["id"] == alvo["id"]), None), []
    alvo = _normal(q)
    if not alvo:
        return None, []
    exatas = [t for t in lista if _normal(t["texto"]) == alvo]
    if exatas:
        return exatas[0], []
    palavras = [p for p in alvo.split() if len(p) > 2] or alvo.split()
    pontos = []
    for t in lista:
        n = _normal(t["texto"])
        p = sum(1 for w in palavras if w in n)
        if p:
            pontos.append((p, t))
    if not pontos:
        return None, []
    pontos.sort(key=lambda x: -x[0])
    melhores = [t for p, t in pontos if p == pontos[0][0]]
    return (melhores[0], []) if len(melhores) == 1 else (None, melhores)


@plugin.ferramenta(
    descricao="Anota uma tarefa na lista ('põe na lista: comprar cartolina', 'tenho que "
              "entregar o trabalho de história até sexta'). prazo em AAAA-MM-DD se ele disser "
              "um dia; lista se ele disser qual (escola, casa...). Para lembrar numa hora "
              "certa, use criar_lembrete; compromisso com hora, a agenda.",
    parametros={"texto": {"type": "string", "description": "A tarefa, curta."},
                "prazo": {"type": "string", "description": "AAAA-MM-DD, ou vazio."},
                "lista": {"type": "string", "description": "Nome da lista, ou vazio."}},
    obrigatorios=["texto"], nivel="avisa", tempo_maximo=15)
def adicionar_tarefa(texto: str, prazo: str = "", lista: str = "") -> Resultado:
    texto = (texto or "").strip().rstrip(".")
    if not texto:
        return Resultado(False, "Qual tarefa?")
    prazo = _data(prazo)
    try:
        t = _onde().adicionar(texto, (lista or "").strip().lower(), prazo)
    except (SemLogin, SemInternet) as e:
        return _erro(e)
    quando = f", {_quando(prazo)}" if prazo else ""
    em = f" na lista {t['lista']}" if t.get("lista") else ""
    return Resultado(True, f"Anotei{em}: {texto}{quando}.", verificado=True)


@plugin.ferramenta(
    descricao="Diz as tarefas que faltam ('o que eu tenho para fazer?', 'tem algo para hoje?', "
              "'o que tem na lista da escola?'). periodo: hoje (inclui atrasadas), semana ou "
              "todas.",
    parametros={"periodo": {"type": "string", "enum": ["hoje", "semana", "todas"]},
                "lista": {"type": "string", "description": "Só uma lista, se ele disser."}},
    tempo_maximo=15)
def ver_tarefas(periodo: str = "todas", lista: str = "") -> Resultado:
    try:
        tarefas = _onde().listar()
    except (SemLogin, SemInternet) as e:
        return _erro(e)
    if lista:
        alvo = _normal(lista)
        tarefas = [t for t in tarefas if alvo in _normal(t.get("lista", ""))]
    limite = {"hoje": hoje(), "semana": hoje() + timedelta(days=7)}.get(periodo)
    if limite:
        tarefas = [t for t in tarefas if t.get("prazo") and t["prazo"] <= limite.isoformat()]
    tarefas = _ordenar(tarefas)
    _ultima_lista[:] = tarefas
    if not tarefas:
        onde = {"hoje": " para hoje", "semana": " para esta semana"}.get(periodo, "")
        em = f" na lista {lista}" if lista else ""
        return Resultado(True, f"Não tem tarefa{onde}{em}. Tudo em dia!", verificado=True)
    partes = []
    for n, t in enumerate(tarefas[:12], 1):
        extra = ", ".join(x for x in (_quando(t.get("prazo", "")),
                                       (f"lista {t['lista']}" if t.get("lista") and not lista
                                        else "")) if x)
        partes.append(f"{n}) {t['texto']}" + (f" ({extra})" if extra else ""))
    total = "1 tarefa" if len(tarefas) == 1 else f"{len(tarefas)} tarefas"
    resto = f" E mais {len(tarefas) - 12}." if len(tarefas) > 12 else ""
    return Resultado(True, f"{total}: " + "; ".join(partes) + "." + resto,
                     dados={"quantas": len(tarefas)}, verificado=True)


def _mexer(qual: str, apagar: bool) -> Resultado:
    onde = _onde()
    try:
        tarefas = onde.listar()
        t, opcoes = _achar(qual, tarefas)
        if t is None:
            if opcoes:
                return Resultado(False, "Qual delas? " + "; ".join(o["texto"] for o in opcoes[:4])
                                 + ".")
            return Resultado(False, f"Não achei a tarefa {qual} na lista.")
        onde.apagar(t) if apagar else onde.concluir(t)
    except (SemLogin, SemInternet) as e:
        return _erro(e)
    if apagar:
        return Resultado(True, f"Apaguei: {t['texto']}.", verificado=True)
    faltam = len(tarefas) - 1
    resto = "Acabou a lista!" if faltam == 0 else f"Faltam {faltam}."
    return Resultado(True, f"Feito: {t['texto']}. {resto}", verificado=True)


@plugin.ferramenta(
    descricao="Marca uma tarefa como feita ('terminei a lição de matemática', 'pode riscar a "
              "2'). qual = o número do ver_tarefas ou as palavras da tarefa.",
    parametros={"qual": {"type": "string"}}, obrigatorios=["qual"], nivel="avisa",
    tempo_maximo=15)
def concluir_tarefa(qual: str) -> Resultado:
    return _mexer(qual, apagar=False)


@plugin.ferramenta(
    descricao="Apaga uma tarefa da lista sem marcar como feita ('tira a tarefa de arrumar o "
              "quarto', 'não preciso mais fazer X'). Se ele terminou, use concluir_tarefa.",
    parametros={"qual": {"type": "string"}}, obrigatorios=["qual"], nivel="confirma",
    tempo_maximo=15)
def apagar_tarefa(qual: str) -> Resultado:
    return _mexer(qual, apagar=True)
