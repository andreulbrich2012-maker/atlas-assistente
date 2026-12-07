# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Rotina das crianças (desligado por padrão).

Tarefas do dia (manhã, tarde, noite) com hora opcional. Cada tarefa feita vale 1 estrelinha;
fazer todas no mesmo dia vale mais 2. Com a meta batida, dá para trocar pelo prêmio (pergunta
antes). Uma thread parada num Event acorda a cada 30 s e lembra a tarefa na hora dela (só
dentro de 15 min, para não falar coisa velha quando o PC liga tarde) e a hora de dormir.
Tudo fica na pasta de dados do plugin; funciona sem internet.
"""
from __future__ import annotations

import difflib
import json
import threading
import unicodedata
from datetime import datetime, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

PERIODOS = ("manha", "tarde", "noite")
NOME_PERIODO = {"manha": "manhã", "tarde": "tarde", "noite": "noite"}
PADRAO_TAREFAS = [
    {"nome": "escovar os dentes de manhã", "periodo": "manha", "hora": "07:15"},
    {"nome": "arrumar a cama", "periodo": "manha", "hora": ""},
    {"nome": "fazer a tarefa de casa", "periodo": "tarde", "hora": "16:00"},
    {"nome": "arrumar a mochila", "periodo": "tarde", "hora": "18:00"},
    {"nome": "tomar banho", "periodo": "noite", "hora": "19:30"},
    {"nome": "escovar os dentes antes de dormir", "periodo": "noite", "hora": ""},
]
BONUS_DIA = 2
JANELA_MIN = 15

_trava = threading.RLock()
_parar = threading.Event()
_avisados: dict = {}


def _agora() -> datetime:
    return datetime.now()


def _ler(nome: str, padrao):
    try:
        with open(plugin.pasta / nome, encoding="utf-8") as f:
            dado = json.load(f)
        return dado if isinstance(dado, type(padrao)) else padrao
    except Exception:
        return padrao


def _gravar(nome: str, dado) -> None:
    destino = plugin.pasta / nome
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(dado, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(destino)


def _simples(texto: str) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or "").lower())
    return " ".join("".join(c for c in sem if not unicodedata.combining(c)).split())


def _nome() -> str:
    return (plugin.configuracao("nome_crianca", "") or plugin.usuario.get("nome", "")).strip()


def _periodo(texto: str, hora: str = "") -> str:
    p = _simples(texto)
    if p.startswith("man"):
        return "manha"
    if p in PERIODOS:
        return p
    if hora:
        h = int(hora.split(":")[0])
        return "manha" if h < 12 else "tarde" if h < 18 else "noite"
    return "tarde"


def _hora(texto) -> str:
    try:
        h, m = (str(texto).strip().replace("h", ":") + ":0").split(":")[:2]
        h, m = int(h), int(m or 0)
        return f"{h:02d}:{m:02d}" if 0 <= h < 24 and 0 <= m < 60 else ""
    except (ValueError, AttributeError):
        return ""


def tarefas() -> list:
    lista = _ler("tarefas.json", [])
    return lista if lista else [dict(t) for t in PADRAO_TAREFAS]


def _feitas(dia: str) -> list:
    return _ler("feitas.json", {}).get(dia, [])


def achar(pedido: str, lista: list) -> dict | None:
    alvo = _simples(pedido)
    if not alvo:
        return None
    nomes = [_simples(t["nome"]) for t in lista]
    for i, n in enumerate(nomes):
        if alvo == n:
            return lista[i]
    palavras = [p for p in alvo.split() if len(p) > 2]
    cheias = [t for t, n in zip(lista, nomes) if palavras and all(p in n for p in palavras)]
    if len(cheias) == 1:
        return cheias[0]
    if cheias:                     # "escovar os dentes": o do período de agora
        agora = _agora().hour
        atual = "manha" if agora < 12 else "tarde" if agora < 18 else "noite"
        return next((t for t in cheias if t["periodo"] == atual), cheias[-1])
    perto = difflib.get_close_matches(alvo, nomes, n=1, cutoff=0.6)
    return lista[nomes.index(perto[0])] if perto else None


def _estrelas() -> dict:
    return {"total": 0, "gastas": 0, **_ler("estrelas.json", {})}


def saldo() -> int:
    e = _estrelas()
    return int(e["total"]) - int(e["gastas"])


# ---------- ferramentas ----------

@plugin.ferramenta(
    descricao="Mostra a rotina das crianças de hoje: o que já foi feito e o que falta (manhã, "
              "tarde, noite).",
    parametros={"periodo": {"type": "string", "enum": ["manha", "tarde", "noite", "todos"]}})
def rotina_de_hoje(periodo: str = "todos") -> Resultado:
    hoje = _agora().date().isoformat()
    feitas = set(_feitas(hoje))
    lista = [t for t in tarefas() if periodo in ("", "todos", None) or t["periodo"] == periodo]
    faltam = [t["nome"] for t in lista if t["nome"] not in feitas]
    prontas = [t["nome"] for t in lista if t["nome"] in feitas]
    dados = {p: [{"tarefa": t["nome"], "hora": t.get("hora", ""), "feita": t["nome"] in feitas}
                 for t in lista if t["periodo"] == p] for p in PERIODOS}
    if not lista:
        return Resultado(True, "Não tem tarefa nesse período.")
    if not faltam:
        return Resultado(True, "Tudo feito! Mandou muito bem.", dados=dados)
    texto = "Falta: " + ", ".join(faltam) + "."
    if prontas:
        texto = f"Já fez {len(prontas)} de {len(lista)}. " + texto
    return Resultado(True, texto, dados=dados)


@plugin.ferramenta(
    descricao="Marca uma tarefa da rotina das crianças como feita e dá uma estrelinha. Use quando "
              "a criança disser que já fez (ex.: 'já escovei os dentes', 'terminei a tarefa').",
    parametros={"tarefa": {"type": "string"}}, obrigatorios=["tarefa"])
def marcar_tarefa_feita(tarefa: str) -> Resultado:
    lista = tarefas()
    achada = achar(tarefa, lista)
    if not achada:
        return Resultado(False, "Essa tarefa não está na rotina.",
                         dados={"tarefas": [t["nome"] for t in lista]})
    hoje = _agora().date().isoformat()
    with _trava:
        todas = _ler("feitas.json", {})
        feitas = todas.setdefault(hoje, [])
        if achada["nome"] in feitas:
            return Resultado(True, f"Essa já estava marcada hoje: {achada['nome']}.")
        feitas.append(achada["nome"])
        for velho in sorted(todas)[:-40]:
            todas.pop(velho, None)
        _gravar("feitas.json", todas)
        estrelas = _estrelas()
        ganhou = 1
        completo = all(t["nome"] in feitas for t in lista)
        if completo:
            ganhou += BONUS_DIA
        estrelas["total"] = int(estrelas["total"]) + ganhou
        _gravar("estrelas.json", estrelas)
    plugin.mostrar("⭐" * min(ganhou, 5) + f" {saldo()}")
    nome = _nome()
    texto = f"Boa{', ' + nome if nome else ''}! Ganhou uma estrelinha."
    if completo:
        texto = f"Rotina de hoje completa{', ' + nome if nome else ''}! Ganhou {ganhou} estrelinhas."
    meta = int(plugin.configuracao("meta_estrelas", 30))
    if saldo() >= meta:
        texto += " Já dá para trocar pelo prêmio!"
    return Resultado(True, texto, dados={"estrelas": saldo(), "meta": meta})


@plugin.ferramenta(
    descricao="Diz quantas estrelinhas a criança tem e quanto falta para o prêmio.",
    parametros={})
def estrelinhas_da_rotina() -> Resultado:
    meta = int(plugin.configuracao("meta_estrelas", 30))
    premio = plugin.configuracao("premio", "uma surpresa dos pais") or "uma surpresa dos pais"
    s = saldo()
    if s >= meta:
        return Resultado(True, f"Você tem {s} estrelinhas: já dá para trocar por {premio}!")
    return Resultado(True, f"Você tem {s} estrelinha{'s' if s != 1 else ''}. Faltam {meta - s} "
                           f"para {premio}.", dados={"estrelas": s, "meta": meta})


@plugin.ferramenta(
    descricao="Troca as estrelinhas da rotina pelo prêmio combinado com os pais (gasta as "
              "estrelas da meta).",
    parametros={}, nivel="confirma")
def trocar_estrelas_pelo_premio() -> Resultado:
    meta = int(plugin.configuracao("meta_estrelas", 30))
    premio = plugin.configuracao("premio", "uma surpresa dos pais") or "uma surpresa dos pais"
    with _trava:
        if saldo() < meta:
            return Resultado(False, f"Ainda faltam {meta - saldo()} estrelinhas.")
        e = _estrelas()
        e["gastas"] = int(e["gastas"]) + meta
        e.setdefault("premios", []).append({"dia": _agora().date().isoformat(), "premio": premio})
        _gravar("estrelas.json", e)
    plugin.avisar(f"Prêmio conquistado: {premio}! Avisem os pais.")
    return Resultado(True, f"Parabéns! Trocou {meta} estrelinhas por {premio}.")


@plugin.ferramenta(
    descricao="Coloca uma tarefa nova na rotina das crianças, com período e hora opcional.",
    parametros={"tarefa": {"type": "string"},
                "periodo": {"type": "string", "enum": ["manha", "tarde", "noite"]},
                "hora": {"type": "string", "description": "HH:MM, opcional: lembra nessa hora"}},
    obrigatorios=["tarefa"], nivel="avisa")
def adicionar_tarefa_na_rotina(tarefa: str, periodo: str = "", hora: str = "") -> Resultado:
    nome = " ".join(str(tarefa or "").split())[:60]
    if not nome:
        return Resultado(False, "Qual tarefa?")
    hora = _hora(hora) if hora else ""
    with _trava:
        lista = tarefas()
        if any(_simples(t["nome"]) == _simples(nome) for t in lista):
            return Resultado(True, f"{nome} já está na rotina.")
        lista.append({"nome": nome, "periodo": _periodo(periodo, hora), "hora": hora})
        _gravar("tarefas.json", lista)
    quando = NOME_PERIODO[lista[-1]["periodo"]] + (f", às {hora}" if hora else "")
    return Resultado(True, f"Coloquei {nome} na rotina da {quando}.")


@plugin.ferramenta(
    descricao="Tira uma tarefa da rotina das crianças.",
    parametros={"tarefa": {"type": "string"}}, obrigatorios=["tarefa"], nivel="confirma")
def tirar_tarefa_da_rotina(tarefa: str) -> Resultado:
    with _trava:
        lista = tarefas()
        achada = achar(tarefa, lista)
        if not achada:
            return Resultado(False, "Essa tarefa não está na rotina.")
        lista.remove(achada)
        _gravar("tarefas.json", lista)
    return Resultado(True, f"Tirei {achada['nome']} da rotina.")


# ---------- lembretes ----------

def _dentro(agora: datetime, hora: str) -> bool:
    if not _hora(hora):
        return False
    h, m = map(int, _hora(hora).split(":"))
    alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    return alvo <= agora < alvo + timedelta(minutes=JANELA_MIN)


def checar_lembretes() -> None:
    agora = _agora()
    hoje = agora.date().isoformat()
    if _avisados.get("dia") != hoje:
        _avisados.clear()
        _avisados["dia"] = hoje
    nome = _nome()
    oi = f"{nome}, " if nome else ""
    feitas = set(_feitas(hoje))
    if plugin.configuracao("lembrar", True):
        for t in tarefas():
            chave = "t:" + t["nome"]
            if t["nome"] in feitas or chave in _avisados or not _dentro(agora, t.get("hora", "")):
                continue
            _avisados[chave] = True
            plugin.avisar(f"{oi}hora de {t['nome']}!")
    dormir = _hora(plugin.configuracao("hora_de_dormir", "21:00")) or "21:00"
    h, m = map(int, dormir.split(":"))
    alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    if alvo - timedelta(minutes=15) <= agora < alvo and "antes_dormir" not in _avisados:
        _avisados["antes_dormir"] = True
        faltam = [t["nome"] for t in tarefas() if t["periodo"] == "noite" and t["nome"] not in feitas]
        plugin.avisar(f"{oi}daqui a 15 minutos é hora de dormir."
                      + (f" Ainda falta: {', '.join(faltam)}." if faltam else ""))
    elif _dentro(agora, dormir) and "dormir" not in _avisados:
        _avisados["dormir"] = True
        plugin.avisar(f"{oi}hora de dormir. Boa noite!")


def _vigiar():
    while not _parar.wait(30):
        try:
            checar_lembretes()
        except Exception:
            pass


@plugin.ao_ligar
def _ligar():
    _avisados.clear()
    _parar.clear()
    threading.Thread(target=_vigiar, daemon=True, name="rotina-criancas").start()


@plugin.ao_desligar
def _desligar():
    _parar.set()
