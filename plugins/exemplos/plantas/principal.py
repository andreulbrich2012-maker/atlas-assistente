# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Plantas (desligado por padrão).

Cada planta tem apelido, tipo, de quantos em quantos dias regar e adubar, e onde fica. O tipo
vem de uma tabela das plantas mais comuns no Brasil (rega, sol, adubo e uma dica); se o tipo
não está na tabela, usa um padrão de meio-termo e a pessoa pode mudar os dias. Uma thread
parada num Event avisa uma vez por dia, na hora escolhida, o que precisa de água ou adubo.
Sem internet.
"""
from __future__ import annotations

import json
import threading
import unicodedata
from datetime import date, datetime, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

# tipo: (regar a cada N dias, sol, adubar a cada N dias, dica)
TABELA = {
    "suculenta": (7, "sol pleno ou muita luz", 60, "Só regue com a terra bem seca; água demais apodrece."),
    "cacto": (14, "sol pleno", 90, "No inverno, regue ainda menos."),
    "samambaia": (2, "meia-sombra, sem sol direto", 30, "Gosta de umidade: borrife água nas folhas."),
    "orquidea": (4, "luz forte sem sol do meio-dia", 15, "Regue as raízes e deixe escorrer bem."),
    "espada de sao jorge": (10, "aguenta de sombra a sol", 60, "Quase não precisa de água."),
    "zamioculca": (12, "meia-sombra", 60, "Aguenta esquecer a rega; não aguenta encharcar."),
    "jiboia": (4, "meia-sombra", 30, "Folhas murchas = sede; amarelas = água demais."),
    "costela de adao": (5, "luz forte sem sol direto", 30, "Limpe as folhas com pano úmido."),
    "lirio da paz": (3, "sombra ou meia-sombra", 30, "Murcha quando tem sede e volta depois da rega."),
    "violeta": (3, "luz forte sem sol direto", 20, "Não molhe as folhas: regue por baixo."),
    "manjericao": (1, "sol pleno (4 h ou mais)", 20, "Tire as flores para render mais folhas."),
    "hortela": (1, "meia-sombra", 30, "Gosta de terra sempre úmida; plante sozinha, ela se espalha."),
    "alecrim": (4, "sol pleno", 45, "Prefere terra seca; pouca água."),
    "cebolinha": (2, "sol pleno ou meia-sombra", 30, "Corte rente e ela brota de novo."),
    "salsinha": (2, "meia-sombra", 30, "Não deixe a terra secar de vez."),
    "babosa": (10, "sol pleno", 90, "É suculenta: pouca água."),
    "rosa": (2, "sol pleno", 30, "Pode os galhos secos depois da florada."),
    "tomate": (1, "sol pleno", 15, "Regue a terra, não as folhas, de manhã."),
    "morango": (1, "sol pleno", 20, "Fruta tocando o chão apodrece: forre com palha."),
    "girassol": (2, "sol pleno", 30, "Vira para o sol: gire o vaso para crescer reto."),
    "bromelia": (5, "meia-sombra", 60, "Deixe um pouco de água no copinho do centro."),
    "anturio": (3, "meia-sombra", 30, "Gosta de umidade, mas sem encharcar."),
    "planta": (3, "luz boa sem sol forte", 30, "Enfie o dedo na terra: se estiver seca, regue."),
}
APELIDOS = {"orquidea": ["orquidea", "orquideas"], "espada de sao jorge": ["espada"],
            "costela de adao": ["costela"], "lirio da paz": ["lirio"],
            "manjericao": ["manjericao", "basilico"], "hortela": ["hortela", "menta"],
            "cacto": ["cacto", "cactos", "cactus"], "suculenta": ["suculenta", "suculentas"]}

_trava = threading.RLock()
_parar = threading.Event()
_avisados: dict = {}


def _agora() -> datetime:
    return datetime.now()


def _simples(texto) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or "").lower()).replace("-", " ")
    return " ".join("".join(c for c in sem if not unicodedata.combining(c)).split())


def tipo_de(texto: str) -> str:
    alvo = _simples(texto)
    for tipo in TABELA:
        if _simples(tipo) in alvo:
            return tipo
    for tipo, nomes in APELIDOS.items():
        if any(n in alvo.split() for n in nomes):
            return tipo
    return "planta"


def _ler() -> list:
    try:
        with open(plugin.pasta / "plantas.json", encoding="utf-8") as f:
            dado = json.load(f)
        return dado if isinstance(dado, list) else []
    except Exception:
        return []


def _gravar(plantas: list) -> None:
    destino = plugin.pasta / "plantas.json"
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(plantas, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(destino)


def _achar(plantas: list, nome: str) -> list:
    alvo = _simples(nome)
    if alvo in ("todas", "todas as plantas", "tudo", "todos", "") and plantas:
        return plantas if alvo else (plantas if len(plantas) == 1 else [])
    exatas = [p for p in plantas if _simples(p["nome"]) == alvo]
    if exatas:
        return exatas
    return [p for p in plantas if alvo in _simples(p["nome"]) or _simples(p["nome"]) in alvo
            or tipo_de(alvo) == p["tipo"] != "planta"]


def _proxima(p: dict, campo: str, dias: int) -> date:
    ultima = p.get(campo)
    if not ultima:
        return _agora().date()
    return date.fromisoformat(ultima) + timedelta(days=int(dias))


def pendentes(dia: date) -> tuple[list, list]:
    plantas = _ler()
    regar = [p for p in plantas if _proxima(p, "regada", p["rega_dias"]) <= dia]
    adubar = [p for p in plantas if _proxima(p, "adubada", p["adubo_dias"]) <= dia
              and p.get("adubada")]
    return regar, adubar


def _juntar(nomes: list) -> str:
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


# ---------- ferramentas ----------

@plugin.ferramenta(
    descricao="Cadastra uma planta da casa (apelido e tipo, ex.: 'samambaia da sala'). Os dias de "
              "rega e adubo vêm do tipo; dá para mudar com rega_dias e adubo_dias.",
    parametros={"nome": {"type": "string"}, "tipo": {"type": "string"},
                "lugar": {"type": "string", "description": "Ex.: varanda, sala"},
                "rega_dias": {"type": "integer", "minimum": 1, "maximum": 60},
                "adubo_dias": {"type": "integer", "minimum": 7, "maximum": 365}},
    obrigatorios=["nome"], nivel="avisa")
def cadastrar_planta(nome: str, tipo: str = "", lugar: str = "", rega_dias: int = 0,
                     adubo_dias: int = 0) -> Resultado:
    nome = " ".join(str(nome or "").split())[:40]
    if not nome:
        return Resultado(False, "Qual planta?")
    t = tipo_de(tipo or nome)
    rega, sol, adubo, dica = TABELA[t]
    with _trava:
        plantas = _ler()
        velha = next((p for p in plantas if _simples(p["nome"]) == _simples(nome)), None)
        nova = {"nome": nome, "tipo": t, "lugar": str(lugar or "")[:30],
                "rega_dias": int(rega_dias or rega), "adubo_dias": int(adubo_dias or adubo),
                "regada": "", "adubada": ""}
        if velha:
            nova.update({k: velha[k] for k in ("regada", "adubada") if velha.get(k)})
            plantas.remove(velha)
        plantas.append(nova)
        _gravar(plantas)
    dias = nova["rega_dias"]
    texto = (f"Cadastrei {nome}. Regar a cada {dias} dia{'s' if dias > 1 else ''}"
             + (f", {sol}." if t != "planta" else ". Não conheço esse tipo; usei um meio-termo."))
    return Resultado(True, texto, dados=nova)


@plugin.ferramenta(
    descricao="Registra que regou uma planta (ou 'todas').",
    parametros={"planta": {"type": "string"}})
def reguei_planta(planta: str = "todas") -> Resultado:
    return _registrar(planta, "regada", "Anotei a rega")


@plugin.ferramenta(
    descricao="Registra que adubou uma planta (ou 'todas').",
    parametros={"planta": {"type": "string"}}, obrigatorios=["planta"])
def adubei_planta(planta: str) -> Resultado:
    return _registrar(planta, "adubada", "Anotei o adubo")


def _registrar(planta: str, campo: str, frase: str) -> Resultado:
    hoje = _agora().date().isoformat()
    with _trava:
        plantas = _ler()
        alvo = _achar(plantas, planta or "todas")
        if not alvo:
            return Resultado(False, "Não achei essa planta." if plantas else
                             "Nenhuma planta cadastrada ainda.",
                             dados={"plantas": [p["nome"] for p in plantas]})
        for p in alvo:
            p[campo] = hoje
        _gravar(plantas)
    return Resultado(True, f"{frase}: {_juntar([p['nome'] for p in alvo])}.")


@plugin.ferramenta(
    descricao="Diz quais plantas precisam de água ou adubo hoje (ou num dia: AAAA-MM-DD) e quando "
              "é a próxima rega de cada uma.",
    parametros={"dia": {"type": "string"}})
def quais_plantas_regar(dia: str = "") -> Resultado:
    try:
        quando = date.fromisoformat(dia) if dia else _agora().date()
    except ValueError:
        quando = _agora().date()
    plantas = _ler()
    if not plantas:
        return Resultado(True, "Nenhuma planta cadastrada ainda.")
    regar, adubar = pendentes(quando)
    proximas = {p["nome"]: _proxima(p, "regada", p["rega_dias"]).isoformat() for p in plantas}
    partes = []
    if regar:
        partes.append(f"Precisa regar: {_juntar([p['nome'] for p in regar])}.")
    if adubar:
        partes.append(f"Hora de adubar: {_juntar([p['nome'] for p in adubar])}.")
    if not partes:
        prox = min(proximas.values())
        partes.append(f"Nenhuma precisa de água. A próxima rega é dia "
                      f"{date.fromisoformat(prox):%d/%m}.")
    return Resultado(True, " ".join(partes), dados={"proximas_regas": proximas})


@plugin.ferramenta(
    descricao="Dicas de cuidado de um tipo de planta: rega, sol e adubo (funciona sem cadastrar).",
    parametros={"tipo": {"type": "string"}}, obrigatorios=["tipo"])
def dicas_da_planta(tipo: str) -> Resultado:
    cadastrada = next((p for p in _ler() if _simples(p["nome"]) == _simples(tipo)), None)
    t = cadastrada["tipo"] if cadastrada else tipo_de(tipo)
    if t == "planta":
        dica = TABELA[t][3]
        return Resultado(True, "Não conheço essa planta. Regra geral: " + dica.lower()
                         + " Luz boa sem sol forte.")
    rega, sol, adubo, dica = TABELA[t]
    return Resultado(True, f"Regar a cada {rega} dia{'s' if rega > 1 else ''}, {sol}, adubo a "
                           f"cada {adubo} dias. {dica}",
                     dados={"tipo": t, "rega_dias": rega, "sol": sol, "adubo_dias": adubo})


@plugin.ferramenta(
    descricao="Tira uma planta do cadastro.",
    parametros={"planta": {"type": "string"}}, obrigatorios=["planta"], nivel="confirma")
def remover_planta(planta: str) -> Resultado:
    with _trava:
        plantas = _ler()
        alvo = [p for p in plantas if _simples(p["nome"]) == _simples(planta)] or _achar(plantas, planta)
        if len(alvo) != 1:
            return Resultado(False, "Não achei essa planta (ou achei mais de uma).")
        plantas.remove(alvo[0])
        _gravar(plantas)
    return Resultado(True, f"Tirei {alvo[0]['nome']} do cadastro.")


# ---------- aviso do dia ----------

def checar_aviso() -> None:
    if not plugin.configuracao("avisar", True):
        return
    agora = _agora()
    hoje = agora.date().isoformat()
    if _avisados.get("dia") == hoje:
        return
    try:
        h, m = map(int, str(plugin.configuracao("hora_aviso", "08:00")).split(":"))
    except ValueError:
        h, m = 8, 0
    if (agora.hour, agora.minute) < (h, m) or agora.hour >= 21:
        return
    _avisados["dia"] = hoje
    regar, adubar = pendentes(agora.date())
    partes = []
    if regar:
        partes.append(f"Hoje é dia de regar: {_juntar([p['nome'] for p in regar])}.")
    if adubar:
        partes.append(f"E de adubar: {_juntar([p['nome'] for p in adubar])}.")
    if partes:
        plugin.avisar(" ".join(partes))


def _vigiar():
    while not _parar.wait(60):
        try:
            checar_aviso()
        except Exception:
            pass


@plugin.ao_ligar
def _ligar():
    _avisados.clear()
    _parar.clear()
    threading.Thread(target=_vigiar, daemon=True, name="plantas").start()


@plugin.ao_desligar
def _desligar():
    _parar.set()
