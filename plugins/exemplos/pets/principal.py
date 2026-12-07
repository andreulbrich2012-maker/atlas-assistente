# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Pets (desligado por padrão).

Cada bicho tem nome, espécie, os últimos cuidados (ração, água, passeio, banho, remédio,
vermífugo) e as vacinas com data. Uma thread parada num Event acorda a cada minuto e lembra:
a ração nos horários escolhidos (se ninguém deu nas 2 h antes), o passeio dos cachorros e,
uma vez por dia depois das 9h, as vacinas que vencem logo ou atrasaram. Sem internet.
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata
from datetime import date, datetime, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

CUIDADOS = {"racao": "ração", "agua": "água", "passeio": "passeio", "banho": "banho",
            "remedio": "remédio", "vermifugo": "vermífugo"}
ESPECIES_PASSEIO = ("cachorro", "cao", "cadela", "cachorra")
JANELA_MIN = 15

_trava = threading.RLock()
_parar = threading.Event()
_avisados: dict = {}


def _agora() -> datetime:
    return datetime.now()


def _ler() -> list:
    try:
        with open(plugin.pasta / "pets.json", encoding="utf-8") as f:
            dado = json.load(f)
        return dado if isinstance(dado, list) else []
    except Exception:
        return []


def _gravar(pets: list) -> None:
    destino = plugin.pasta / "pets.json"
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(pets, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(destino)


def _simples(texto) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or "").lower())
    return " ".join("".join(c for c in sem if not unicodedata.combining(c)).split())


def _achar(pets: list, nome: str) -> list:
    """Os pets citados: o nome, 'todos', ou o único que existe se não disse qual."""
    alvo = _simples(nome)
    if not pets:
        return []
    if not alvo and len(pets) == 1:
        return pets
    if alvo in ("todos", "todas", "os dois", "as duas", "tudo", "todos eles"):
        return pets
    return [p for p in pets if _simples(p["nome"]) == alvo or
            (alvo and _simples(p["nome"]) in alvo.split())]


def _data(texto) -> date | None:
    t = str(texto or "").strip().lower()
    hoje = _agora().date()
    if t in ("hoje", ""):
        return hoje if t == "hoje" else None
    if t == "amanha" or t == "amanhã":
        return hoje + timedelta(days=1)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    try:
        if m:
            return date(int(m[1]), int(m[2]), int(m[3]))
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", t)
        if m:
            ano = int(m[3]) if m[3] else hoje.year
            ano += 2000 if ano < 100 else 0
            d = date(ano, int(m[2]), int(m[1]))
            if not m[3] and d < hoje - timedelta(days=60):
                d = d.replace(year=ano + 1)
            return d
    except ValueError:
        return None
    return None


def _ha_quanto(iso: str) -> str:
    try:
        passou = _agora() - datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return "nunca registrado"
    minutos = int(passou.total_seconds() // 60)
    if minutos < 60:
        return f"há {max(minutos, 1)} min"
    if minutos < 48 * 60:
        return f"há {minutos // 60} h"
    return f"há {minutos // 1440} dias"


def _passeia(p: dict) -> bool:
    return _simples(p.get("especie", "")) in ESPECIES_PASSEIO


def _juntar(nomes: list) -> str:
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


# ---------- ferramentas ----------

@plugin.ferramenta(
    descricao="Cadastra um bicho de estimação (nome e espécie: cachorro, gato, peixe, pássaro...).",
    parametros={"nome": {"type": "string"}, "especie": {"type": "string"}},
    obrigatorios=["nome"], nivel="avisa")
def cadastrar_pet(nome: str, especie: str = "") -> Resultado:
    nome = " ".join(str(nome or "").split())[:30].title()
    if not nome:
        return Resultado(False, "Qual é o nome do bicho?")
    with _trava:
        pets = _ler()
        if any(_simples(p["nome"]) == _simples(nome) for p in pets):
            return Resultado(True, f"{nome} já está cadastrado.")
        pets.append({"nome": nome, "especie": _simples(especie) or "pet", "cuidados": {},
                     "historico": [], "vacinas": []})
        _gravar(pets)
    return Resultado(True, f"Cadastrei {nome}.")


@plugin.ferramenta(
    descricao="Registra um cuidado feito com um pet: ração, água, passeio, banho, remédio ou "
              "vermífugo. Use quando disserem 'já dei ração', 'levei para passear'. pet pode ser "
              "'todos'.",
    parametros={"pet": {"type": "string"},
                "cuidado": {"type": "string", "enum": list(CUIDADOS)}},
    obrigatorios=["cuidado"])
def registrar_cuidado_pet(cuidado: str, pet: str = "") -> Resultado:
    if cuidado not in CUIDADOS:
        return Resultado(False, "Não conheço esse cuidado.")
    agora = _agora().isoformat(timespec="minutes")
    with _trava:
        pets = _ler()
        alvo = _achar(pets, pet)
        if not alvo:
            return Resultado(False, "Não achei esse pet." if pets else
                             "Nenhum pet cadastrado ainda.", dados={"pets": [p["nome"] for p in pets]})
        for p in alvo:
            p.setdefault("cuidados", {})[cuidado] = agora
            p["historico"] = (p.get("historico", []) + [{"tipo": cuidado, "quando": agora}])[-60:]
        _gravar(pets)
    return Resultado(True, f"Anotei: {CUIDADOS[cuidado]} para {_juntar([p['nome'] for p in alvo])}.")


@plugin.ferramenta(
    descricao="Marca uma vacina de um pet: a data da próxima dose (o Atlas avisa antes) ou que "
              "já tomou. data em AAAA-MM-DD ou DD/MM.",
    parametros={"pet": {"type": "string"}, "vacina": {"type": "string"},
                "data": {"type": "string"},
                "ja_tomou": {"type": "boolean", "description": "true = já tomou nessa data"}},
    obrigatorios=["vacina", "data"], nivel="avisa")
def marcar_vacina_pet(vacina: str, data: str, pet: str = "", ja_tomou: bool = False) -> Resultado:
    dia = _data(data)
    if not dia:
        return Resultado(False, "Não entendi a data da vacina.")
    vacina = " ".join(str(vacina or "").split())[:40] or "vacina"
    with _trava:
        pets = _ler()
        alvo = _achar(pets, pet)
        if len(alvo) != 1:
            return Resultado(False, "De qual pet é a vacina?",
                             dados={"pets": [p["nome"] for p in pets]})
        p = alvo[0]
        vacinas = [v for v in p.get("vacinas", [])
                   if not (_simples(v["nome"]) == _simples(vacina) and not v.get("feita"))]
        vacinas.append({"nome": vacina, "data": dia.isoformat(), "feita": bool(ja_tomou)})
        p["vacinas"] = sorted(vacinas, key=lambda v: v["data"])[-30:]
        _gravar(pets)
    if ja_tomou:
        return Resultado(True, f"Anotei: {p['nome']} tomou {vacina} em {dia:%d/%m}.")
    return Resultado(True, f"Anotei: {vacina} de {p['nome']} em {dia:%d/%m/%Y}. Eu aviso antes.")


@plugin.ferramenta(
    descricao="Diz como estão os pets: última ração, passeio de hoje, banho e as próximas "
              "vacinas. Sem pet = todos.",
    parametros={"pet": {"type": "string"}})
def como_estao_os_pets(pet: str = "") -> Resultado:
    pets = _ler()
    if not pets:
        return Resultado(True, "Nenhum pet cadastrado ainda.")
    alvo = _achar(pets, pet) if pet else pets
    if not alvo:
        return Resultado(False, "Não achei esse pet.", dados={"pets": [p["nome"] for p in pets]})
    hoje = _agora().date()
    frases, dados = [], {}
    for p in alvo:
        c = p.get("cuidados", {})
        partes = [f"ração {_ha_quanto(c.get('racao'))}"]
        if _passeia(p):
            passeou = str(c.get("passeio", ""))[:10] == hoje.isoformat()
            partes.append("já passeou hoje" if passeou else "ainda não passeou hoje")
        proxima = next((v for v in p.get("vacinas", []) if not v.get("feita")), None)
        if proxima:
            d = date.fromisoformat(proxima["data"])
            dias = (d - hoje).days
            n = abs(dias)
            partes.append(f"{proxima['nome']} " + (f"atrasada {n} dia{'s' if n > 1 else ''}"
                                                   if dias < 0 else "hoje" if dias == 0 else
                                                   f"em {n} dia{'s' if n > 1 else ''}"))
        frases.append(f"{p['nome']}: " + ", ".join(partes))
        dados[p["nome"]] = {"especie": p.get("especie"), "cuidados": c,
                            "vacinas": p.get("vacinas", [])}
    return Resultado(True, ". ".join(frases) + ".", dados=dados)


@plugin.ferramenta(
    descricao="Apaga um pet do cadastro, com todo o histórico dele.",
    parametros={"pet": {"type": "string"}}, obrigatorios=["pet"], nivel="confirma")
def remover_pet(pet: str) -> Resultado:
    with _trava:
        pets = _ler()
        alvo = _achar(pets, pet)
        if len(alvo) != 1:
            return Resultado(False, "Não achei esse pet.")
        pets.remove(alvo[0])
        _gravar(pets)
    return Resultado(True, f"Tirei {alvo[0]['nome']} do cadastro.")


# ---------- lembretes ----------

def _horas(texto) -> list:
    saida = []
    for h, m in re.findall(r"(\d{1,2})(?::|h)?(\d{2})?", str(texto or "")):
        if 0 <= int(h) < 24 and 0 <= int(m or 0) < 60:
            saida.append((int(h), int(m or 0)))
    return saida


def _na_janela(agora: datetime, h: int, m: int) -> bool:
    alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    return alvo <= agora < alvo + timedelta(minutes=JANELA_MIN)


def checar_lembretes() -> None:
    if not plugin.configuracao("lembrar", True):
        return
    agora = _agora()
    hoje = agora.date()
    if _avisados.get("dia") != hoje.isoformat():
        _avisados.clear()
        _avisados["dia"] = hoje.isoformat()
    pets = _ler()
    if not pets:
        return
    for h, m in _horas(plugin.configuracao("horarios_racao", "07:30, 18:30")):
        chave = f"racao{h}:{m}"
        if chave in _avisados or not _na_janela(agora, h, m):
            continue
        _avisados[chave] = True
        limite = (agora.replace(hour=h, minute=m) - timedelta(hours=2)).isoformat()
        sem = [p["nome"] for p in pets if str(p.get("cuidados", {}).get("racao", "")) < limite]
        if sem:
            plugin.avisar(f"Hora da ração: {_juntar(sem)}.")
    for h, m in _horas(plugin.configuracao("hora_passeio", "17:30"))[:1]:
        if "passeio" not in _avisados and _na_janela(agora, h, m):
            _avisados["passeio"] = True
            sem = [p["nome"] for p in pets if _passeia(p)
                   and str(p.get("cuidados", {}).get("passeio", ""))[:10] != hoje.isoformat()]
            if sem:
                plugin.avisar(f"{_juntar(sem)} ainda não passeou hoje.")
    if agora.hour >= 9 and "vacinas" not in _avisados:
        _avisados["vacinas"] = True
        antes = int(plugin.configuracao("dias_vacina", 7))
        frases = []
        for p in pets:
            for v in p.get("vacinas", []):
                if v.get("feita"):
                    continue
                dias = (date.fromisoformat(v["data"]) - hoje).days
                if dias < -30 or dias > antes:
                    continue
                quando = ("está atrasada" if dias < 0 else "é hoje" if dias == 0 else
                          "é amanhã" if dias == 1 else f"é em {dias} dias")
                frases.append(f"a vacina {v['nome']} de {p['nome']} {quando}")
        if frases:
            texto = "; ".join(frases)
            plugin.avisar(texto[0].upper() + texto[1:] + ".")


def _vigiar():
    while not _parar.wait(60):
        try:
            checar_lembretes()
        except Exception:
            pass


@plugin.ao_ligar
def _ligar():
    _avisados.clear()
    _parar.clear()
    threading.Thread(target=_vigiar, daemon=True, name="pets").start()


@plugin.ao_desligar
def _desligar():
    _parar.set()
