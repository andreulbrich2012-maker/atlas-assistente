# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Saúde e rotina: água, postura, alongar, sono e remédios.

Tudo fica só no PC (<dados>/saude.json); nada vai para a nuvem nem para a memória do Atlas.
O Atlas NÃO é médico: só lembra o que a pessoa mandou lembrar (nome e horário do remédio),
nunca sugere, troca ou ajusta dose.

Uma thread olha o relógio a cada 30 s (passo()):
- remédio: avisa (ilha + voz) no horário; se não marcou "tomei" em 30 min, avisa de novo uma vez;
- água e postura: lembretes de tempos em tempos, só entre "inicio" e "fim" e só quando o
  Atlas está sendo usado no PC; por padrão só na ilha (Configurar → falar).
"""
from __future__ import annotations

import json
import random
import threading
import unicodedata
from datetime import datetime, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

ALONGAMENTOS = [
    ["Gire os ombros para trás 10 vezes", "incline a cabeça para cada lado, 15 segundos",
     "entrelace os dedos e estique os braços para a frente, 15 segundos"],
    ["Levante, estique os braços para cima e fique na ponta dos pés, 10 segundos",
     "gire o tronco devagar para cada lado", "sacuda as mãos e os pulsos por 10 segundos"],
    ["Olhe para algo longe pela janela por 20 segundos", "pisque devagar 10 vezes",
     "puxe o queixo para trás, alinhando a cabeça, 5 vezes"],
]
POSTURA = ["Postura: costas no encosto, ombros soltos, tela na altura dos olhos.",
           "Hora de levantar um pouquinho e alongar.",
           "Descansa os olhos: olha para longe por 20 segundos."]
INTERVALO_REMEDIO = timedelta(minutes=30)

_trava = threading.RLock()
_ultimos: dict = {}            # "agua"/"postura" -> datetime do último lembrete


def agora() -> datetime:
    return datetime.now()


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def _ler() -> dict:
    try:
        d = json.loads((plugin.pasta / "saude.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _gravar(d: dict):
    # guarda só 60 dias de água/remédios tomados e 60 noites de sono
    limite = (agora() - timedelta(days=60)).date().isoformat()
    for chave in ("agua", "tomados"):
        d[chave] = {k: v for k, v in d.get(chave, {}).items() if k >= limite}
    d["sono"] = d.get("sono", [])[-60:]
    arq = plugin.pasta / "saude.json"
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def _hoje() -> str:
    return agora().date().isoformat()


def _hora(texto: str) -> str | None:
    try:
        h, m = (str(texto or "").strip().replace("h", ":") + ":0").split(":")[:2]   # '20' = 20:00
        h, m = int(h), int(m or 0)
        return f"{h:02d}:{m:02d}" if 0 <= h < 24 and 0 <= m < 60 else None
    except ValueError:
        return None


# ------------------------------------------------------------------ água
@plugin.ferramenta(
    descricao="Anota copos de água que a pessoa bebeu ('bebi água', 'tomei dois copos', 'uma "
              "garrafinha' = 2 copos) e diz quanto falta para a meta do dia.",
    parametros={"copos": {"type": "integer", "minimum": 1, "maximum": 10}},
    nivel="avisa", tempo_maximo=3)
def bebi_agua(copos: int = 1) -> Resultado:
    with _trava:
        d = _ler()
        agua = d.setdefault("agua", {})
        agua[_hoje()] = agua.get(_hoje(), 0) + int(copos or 1)
        total = agua[_hoje()]
        _gravar(d)
    meta = int(plugin.configuracao("meta_agua", 8) or 8)
    _ultimos["agua"] = agora()
    if total >= meta:
        return Resultado(True, f"{total} copos hoje: meta batida!", verificado=True)
    return Resultado(True, f"{total} de {meta} copos hoje.", verificado=True)


# ------------------------------------------------------------------ remédios
@plugin.ferramenta(
    descricao="Remédios que a pessoa mandou lembrar: adicionar (nome e horários HH:MM, ex.: "
              "'antialérgico às 8 e às 20'), ver ou tirar. Só lembra: nunca sugira remédio, "
              "dose ou mudança; isso é com o médico.",
    parametros={"acao": {"type": "string", "enum": ["adicionar", "ver", "tirar"]},
                "nome": {"type": "string"},
                "horarios": {"type": "array", "items": {"type": "string"},
                             "description": "HH:MM, ex.: [\"08:00\", \"20:00\"]"}},
    obrigatorios=["acao"], nivel="avisa", tempo_maximo=3)
def remedios(acao: str, nome: str = "", horarios: list | None = None) -> Resultado:
    with _trava:
        d = _ler()
        lista = d.setdefault("remedios", [])
        if acao == "ver":
            if not lista:
                return Resultado(True, "Nenhum remédio para lembrar.", verificado=True)
            partes = [f"{r['nome']} às {', '.join(r['horarios'])}" for r in lista]
            return Resultado(True, "Lembro de: " + "; ".join(partes) + ".", verificado=True)
        nome = (nome or "").strip()
        if not nome:
            return Resultado(False, "Qual remédio?")
        atual = next((r for r in lista if _normal(r["nome"]) == _normal(nome)), None)
        if acao == "tirar":
            atual = atual or next((r for r in lista if _normal(nome) in _normal(r["nome"])), None)
            if not atual:
                return Resultado(False, f"Não tinha o {nome} na lista.")
            lista.remove(atual)
            _gravar(d)
            return Resultado(True, f"Não lembro mais do {atual['nome']}.", verificado=True)
        horas = sorted({h for h in (_hora(x) for x in horarios or []) if h})
        if not horas:
            return Resultado(False, "Em que horários?")
        if atual:
            atual["horarios"] = horas
        else:
            lista.append({"nome": nome, "horarios": horas})
        _gravar(d)
    return Resultado(True, f"Vou lembrar do {nome} às {', '.join(horas)}.", verificado=True)


@plugin.ferramenta(
    descricao="Marca que a pessoa tomou o remédio ('tomei o remédio', 'já tomei o da alergia'). "
              "Sem nome = o que estava na hora.",
    parametros={"nome": {"type": "string"}}, nivel="avisa", tempo_maximo=3)
def tomei_remedio(nome: str = "") -> Resultado:
    with _trava:
        d = _ler()
        lista = d.get("remedios", [])
        if not lista:
            return Resultado(False, "Não tenho remédio nenhum para lembrar.")
        if nome:
            r = next((x for x in lista if _normal(nome) in _normal(x["nome"])
                      or _normal(x["nome"]) in _normal(nome)), None)
        else:
            r = min(lista, key=lambda x: min(abs(_minutos(h) - _minutos(agora().strftime("%H:%M")))
                                             for h in x["horarios"]))
        if r is None:
            return Resultado(False, f"Não tenho o {nome} na lista.")
        hora = _horario_da_vez(r)
        tomados = d.setdefault("tomados", {}).setdefault(_hoje(), {})
        tomados.setdefault(r["nome"], [])
        if hora not in tomados[r["nome"]]:
            tomados[r["nome"]].append(hora)
        _gravar(d)
    return Resultado(True, f"Anotado: {r['nome']} das {hora}.", verificado=True)


def _minutos(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _horario_da_vez(r: dict) -> str:
    """O horário mais perto de agora (o 'da vez')."""
    agora_m = _minutos(agora().strftime("%H:%M"))
    return min(r["horarios"], key=lambda h: abs(_minutos(h) - agora_m))


# ------------------------------------------------------------------ sono
@plugin.ferramenta(
    descricao="Anota o sono. acao: 'dormi' (indo dormir agora ou às HH:MM), 'acordei' (agora "
              "ou às HH:MM; fecha a noite e diz quanto dormiu) ou 'noite' (a noite inteira: "
              "'fui dormir às onze e acordei às sete' -> dormiu 23:00, acordou 07:00).",
    parametros={"acao": {"type": "string", "enum": ["dormi", "acordei", "noite"]},
                "dormiu": {"type": "string", "description": "HH:MM; vazio = agora."},
                "acordou": {"type": "string", "description": "HH:MM; vazio = agora."}},
    obrigatorios=["acao"], nivel="avisa", tempo_maximo=3)
def anotar_sono(acao: str, dormiu: str = "", acordou: str = "") -> Resultado:
    agora_ = agora()
    with _trava:
        d = _ler()
        sono = d.setdefault("sono", [])
        if acao == "dormi":
            inicio = _quando(_hora(dormiu), agora_, passado=True) if _hora(dormiu) else \
                agora_.isoformat(timespec="minutes")
            if sono_aberto(sono):
                sono.pop()
            sono.append({"dormiu": inicio, "acordou": ""})
            _gravar(d)
            return Resultado(True, "Anotei. Boa noite!", verificado=True)
        fim = _quando(_hora(acordou), agora_, passado=True) if _hora(acordou) else \
            agora_.isoformat(timespec="minutes")
        if _hora(dormiu):
            inicio = _quando(_hora(dormiu), datetime.fromisoformat(fim), passado=True)
            if sono_aberto(sono):
                sono.pop()
        elif sono_aberto(sono):
            inicio = sono.pop()["dormiu"]
        else:
            return Resultado(False, "A que horas você foi dormir?")
        sono.append({"dormiu": inicio, "acordou": fim})
        _gravar(d)
    horas = (datetime.fromisoformat(fim) - datetime.fromisoformat(inicio)).total_seconds() / 3600
    return Resultado(True, f"Você dormiu {_duracao(horas)}." + (
        " Pouco: tenta deitar mais cedo hoje." if horas < 7 else ""), verificado=True)


def sono_aberto(sono: list) -> bool:
    return bool(sono) and not sono[-1].get("acordou")


def _quando(hhmm: str, referencia: datetime, passado: bool) -> str:
    """HH:MM -> data e hora; se passado, a ocorrência mais recente antes da referência."""
    h, m = map(int, hhmm.split(":"))
    t = referencia.replace(hour=h, minute=m, second=0, microsecond=0)
    if passado and t > referencia:
        t -= timedelta(days=1)
    return t.isoformat(timespec="minutes")


def _duracao(horas: float) -> str:
    h, m = int(horas), int(round((horas - int(horas)) * 60))
    if m == 60:
        h, m = h + 1, 0
    return f"{h} horas" + (f" e {m} minutos" if m else "")


# ------------------------------------------------------------------ resumo e alongar
@plugin.ferramenta(
    descricao="Como foi a saúde e a rotina hoje e na semana: água, remédios tomados e sono "
              "('como estou de água?', 'quanto eu dormi essa semana?', 'tomei todos os "
              "remédios hoje?').",
    tempo_maximo=3)
def como_esta_minha_rotina() -> Resultado:
    d = _ler()
    meta = int(plugin.configuracao("meta_agua", 8) or 8)
    partes = [f"Água: {d.get('agua', {}).get(_hoje(), 0)} de {meta} copos hoje"]
    tomados = d.get("tomados", {}).get(_hoje(), {})
    agora_hhmm = agora().strftime("%H:%M")
    faltam = [f"{r['nome']} das {h}" for r in d.get("remedios", []) for h in r["horarios"]
              if h <= agora_hhmm and h not in tomados.get(r["nome"], [])]
    if d.get("remedios"):
        partes.append("remédios em dia" if not faltam else "falta marcar: " + ", ".join(faltam))
    noites = [s for s in d.get("sono", []) if s.get("acordou")][-7:]
    if noites:
        horas = [(datetime.fromisoformat(s["acordou"]) - datetime.fromisoformat(s["dormiu"]))
                 .total_seconds() / 3600 for s in noites]
        partes.append(f"sono: média de {_duracao(sum(horas) / len(horas))} nas últimas "
                      f"{len(horas)} noites")
    return Resultado(True, "; ".join(partes) + ".", verificado=True)


@plugin.ferramenta(
    descricao="Passa um alongamento rápido de 1 minuto para fazer na cadeira ('me passa um "
              "alongamento', 'tô com as costas duras'). Fale passo a passo, com calma.",
    tempo_maximo=3)
def alongamento() -> Resultado:
    passos = random.choice(ALONGAMENTOS)
    _ultimos["postura"] = agora()
    return Resultado(True, "Alongamento de 1 minuto: " + "; depois, ".join(passos) + ".")


# ------------------------------------------------------------------ relógio
def _no_horario(t: datetime) -> bool:
    inicio = plugin.configuracao("inicio", "08:00") or "08:00"
    fim = plugin.configuracao("fim", "22:00") or "22:00"
    return inicio <= t.strftime("%H:%M") < fim


def usando_pc() -> bool:
    """A pessoa está no PC? (tela ligada e sem o Atlas dormindo a noite). Os testes trocam."""
    try:
        from config import preferencias
        return not preferencias.em_silencio()
    except Exception:      # noqa: BLE001
        return True


def _lembrar(texto: str):
    if plugin.configuracao("falar", False):
        plugin.avisar(texto)
    else:
        plugin.mostrar(texto)


def passo(t: datetime | None = None) -> list:
    """Uma olhada no relógio. Devolve o que lembrou (para os testes)."""
    t = t or agora()
    feitos = []
    with _trava:
        d = _ler()
        tomados = d.get("tomados", {}).get(t.date().isoformat(), {})
        avisos = d.setdefault("avisos_remedio", {})
        hhmm = t.strftime("%H:%M")
        for r in d.get("remedios", []):
            for h in r["horarios"]:
                if h in tomados.get(r["nome"], []):
                    continue
                chave = f"{t.date().isoformat()} {r['nome']} {h}"
                marcado = datetime.fromisoformat(f"{t.date().isoformat()}T{h}")
                if h <= hhmm and chave not in avisos and t - marcado < timedelta(hours=2):
                    avisos[chave] = 1
                    feitos.append(f"Hora do remédio: {r['nome']}.")
                elif avisos.get(chave) == 1 and t - marcado >= INTERVALO_REMEDIO:
                    avisos[chave] = 2
                    feitos.append(f"Lembrete: você tomou o {r['nome']} das {h}? Se sim, me "
                                  "diz \"tomei\".")
        d["avisos_remedio"] = {k: v for k, v in avisos.items()
                               if k[:10] >= (t - timedelta(days=2)).date().isoformat()}
        if feitos:
            _gravar(d)
    for f in feitos:
        plugin.avisar(f)
    if not (_no_horario(t) and usando_pc()):
        return feitos
    meta = int(plugin.configuracao("meta_agua", 8) or 8)
    copos = d.get("agua", {}).get(t.date().isoformat(), 0)
    for chave, minutos, texto in (
            ("agua", int(plugin.configuracao("lembrar_agua", 60) or 0),
             f"Bebe uma água? {copos} de {meta} copos hoje."),
            ("postura", int(plugin.configuracao("lembrar_postura", 50) or 0),
             random.choice(POSTURA))):
        if not minutos or (chave == "agua" and copos >= meta):
            continue
        ultimo = _ultimos.setdefault(chave, t)
        if t - ultimo >= timedelta(minutes=minutos):
            _ultimos[chave] = t
            _lembrar(texto)
            feitos.append(texto)
    return feitos


_parar = threading.Event()


def _rodar():
    while not _parar.wait(30):
        try:
            passo()
        except Exception:      # noqa: BLE001
            import logging
            logging.getLogger("atlas.plugin.saude").exception("saúde: relógio falhou")


@plugin.ao_ligar
def ligar():
    _ultimos.clear()
    _parar.clear()
    threading.Thread(target=_rodar, name="atlas-saude", daemon=True).start()


@plugin.ao_desligar
def desligar():
    _parar.set()
