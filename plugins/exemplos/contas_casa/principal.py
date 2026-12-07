# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Contas da casa (desligado por padrão).

Só ANOTA: valor, vencimento e se já foi paga. Não paga, não abre banco, não guarda código de
barras, número de conta nem documento. Cada conta lembra o dia de vencimento de sempre, então
no mês seguinte o Atlas já avisa mesmo antes de o valor ser anotado. Compara o valor com o
mês anterior e com a média dos 3 últimos. Uma thread parada num Event avisa uma vez por dia,
na hora escolhida, o que vence logo ou atrasou. Sem internet.
"""
from __future__ import annotations

import calendar
import json
import re
import threading
import unicodedata
from datetime import date, datetime, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

# chave: (nome falado, palavras que levam a ela)
CONTAS = {
    "luz": ("luz", ["luz", "energia", "eletrica", "celesc", "cemig", "enel", "copel", "cpfl", "rge"]),
    "agua": ("água", ["agua", "saneamento", "sabesp", "corsan", "sanepar", "cedae", "esgoto"]),
    "internet": ("internet", ["internet", "wifi", "banda larga", "fibra"]),
    "gas": ("gás", ["gas", "botijao"]),
    "aluguel": ("aluguel", ["aluguel"]),
    "condominio": ("condomínio", ["condominio"]),
    "celular": ("celular", ["celular", "telefone", "plano do celular"]),
    "tv": ("TV", ["tv", "televisao", "streaming"]),
    "iptu": ("IPTU", ["iptu"]),
    "escola": ("escola", ["escola", "mensalidade", "colegio"]),
}

_trava = threading.RLock()
_parar = threading.Event()
_avisados: dict = {}


def _agora() -> datetime:
    return datetime.now()


def _simples(texto) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or "").lower())
    return " ".join("".join(c for c in sem if not unicodedata.combining(c)).split())


def chave_da_conta(texto: str) -> str:
    alvo = _simples(texto)
    alvo = re.sub(r"^(a |o )?(conta|boleto|fatura)( de| da| do)? ", "", alvo).strip()
    for chave, (_, palavras) in CONTAS.items():
        if any(re.search(rf"\b{re.escape(p)}\b", alvo) for p in palavras):
            return chave
    return re.sub(r"[^a-z0-9 ]", "", alvo)[:30].strip()


def nome_da_conta(chave: str) -> str:
    return CONTAS.get(chave, (chave, []))[0]


def reais(valor: float) -> str:
    inteiro, centavos = f"{abs(valor):.2f}".split(".")
    inteiro = f"{int(inteiro):,}".replace(",", ".")
    texto = f"R$ {inteiro}" + (f",{centavos}" if centavos != "00" else "")
    return ("-" if valor < 0 else "") + texto


def _valor(v) -> float | None:
    if isinstance(v, (int, float)):
        return round(float(v), 2) if v >= 0 else None
    t = re.sub(r"[^\d,.]", "", str(v or ""))
    if not t:
        return None
    if "," in t or re.fullmatch(r"\d{1,3}(\.\d{3})+", t):     # 1.234,56 ou 1.234
        t = t.replace(".", "").replace(",", ".")
    try:
        return round(float(t), 2)
    except ValueError:
        return None


def _ler() -> dict:
    try:
        with open(plugin.pasta / "contas.json", encoding="utf-8") as f:
            dado = json.load(f)
        if isinstance(dado, dict):
            dado.setdefault("contas", {})
            dado.setdefault("lancamentos", [])
            return dado
    except Exception:
        pass
    return {"contas": {}, "lancamentos": []}


def _gravar(dado: dict) -> None:
    destino = plugin.pasta / "contas.json"
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(dado, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(destino)


def _mes(texto: str = "") -> str:
    t = str(texto or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}", t):
        return t
    hoje = _agora().date()
    if _simples(t) in ("mes passado", "anterior"):
        hoje = hoje.replace(day=1) - timedelta(days=1)
    return f"{hoje:%Y-%m}"


def _mes_antes(mes: str, n: int = 1) -> str:
    ano, m = map(int, mes.split("-"))
    total = ano * 12 + (m - 1) - n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _dia_no_mes(mes: str, dia: int) -> date:
    ano, m = map(int, mes.split("-"))
    return date(ano, m, min(max(1, dia), calendar.monthrange(ano, m)[1]))


def _vencimento(texto, mes: str, dia_padrao: int | None) -> date | None:
    t = str(texto or "").strip()
    if not t:
        return _dia_no_mes(mes, dia_padrao) if dia_padrao else None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", t)
    try:
        if m:
            return date(int(m[1]), int(m[2]), int(m[3]))
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", t)
        if m:
            ano = int(m[3]) if m[3] else int(mes[:4])
            return date(ano + (2000 if ano < 100 else 0), int(m[2]), int(m[1]))
        m = re.search(r"\d{1,2}", t)
        return _dia_no_mes(mes, int(m.group())) if m else None
    except ValueError:
        return None


def _lanc(dado: dict, chave: str, mes: str) -> dict | None:
    return next((l for l in dado["lancamentos"] if l["conta"] == chave and l["mes"] == mes), None)


def comparar(dado: dict, chave: str, mes: str) -> dict:
    atual = _lanc(dado, chave, mes)
    antes = _lanc(dado, chave, _mes_antes(mes))
    tres = [l["valor"] for n in (1, 2, 3) if (l := _lanc(dado, chave, _mes_antes(mes, n)))]
    saida = {"valor": atual["valor"] if atual else None,
             "anterior": antes["valor"] if antes else None,
             "media3": round(sum(tres) / len(tres), 2) if tres else None}
    if atual and antes and antes["valor"]:
        saida["diferenca"] = round(atual["valor"] - antes["valor"], 2)
        saida["porcento"] = round(100 * saida["diferenca"] / antes["valor"])
    return saida


def _frase_comparacao(c: dict) -> str:
    if c.get("porcento") is None:
        return ""
    p, d = c["porcento"], c["diferenca"]
    if abs(p) < 3:
        return "Ficou quase igual ao mês passado."
    return (f"{'Subiu' if d > 0 else 'Desceu'} {abs(p)}% ({reais(abs(d))} "
            f"{'a mais' if d > 0 else 'a menos'}) em relação ao mês passado.")


# ---------- ferramentas ----------

@plugin.ferramenta(
    descricao="Anota uma conta da casa: qual (luz, água, internet...), valor e vencimento (dia do "
              "mês ou AAAA-MM-DD). Diz na hora se subiu em relação ao mês passado. Só anota.",
    parametros={"conta": {"type": "string"},
                "valor": {"type": "number", "description": "Em reais"},
                "vencimento": {"type": "string", "description": "Dia (\"10\") ou AAAA-MM-DD"},
                "mes": {"type": "string", "description": "AAAA-MM; vazio = este mês"}},
    obrigatorios=["conta", "valor"], nivel="avisa")
def registrar_conta(conta: str, valor, vencimento: str = "", mes: str = "") -> Resultado:
    chave = chave_da_conta(conta)
    v = _valor(valor)
    if not chave or v is None:
        return Resultado(False, "Preciso de qual conta e do valor.")
    mes = _mes(mes)
    with _trava:
        dado = _ler()
        info = dado["contas"].setdefault(chave, {"dia": None})
        venc = _vencimento(vencimento, mes, info.get("dia"))
        if venc:
            info["dia"] = venc.day
        velho = _lanc(dado, chave, mes)
        if velho:
            dado["lancamentos"].remove(velho)
        dado["lancamentos"].append({"conta": chave, "mes": mes, "valor": v,
                                    "vencimento": venc.isoformat() if venc else "",
                                    "paga": bool(velho and velho.get("paga"))})
        dado["lancamentos"] = sorted(dado["lancamentos"], key=lambda l: l["mes"])[-400:]
        _gravar(dado)
        c = comparar(dado, chave, mes)
    texto = f"Anotei {nome_da_conta(chave)}: {reais(v)}"
    texto += f", vence dia {venc:%d/%m}." if venc else ". Qual o dia do vencimento?"
    extra = _frase_comparacao(c)
    return Resultado(True, f"{texto} {extra}".strip(), dados=c)


def _pendencias(dado: dict, hoje: date) -> list:
    """[(vencimento, chave, lançamento ou None)] do que não foi pago."""
    mes = f"{hoje:%Y-%m}"
    saida = []
    for l in dado["lancamentos"]:
        if not l.get("paga") and l.get("vencimento"):
            saida.append((date.fromisoformat(l["vencimento"]), l["conta"], l))
    for chave, info in dado["contas"].items():
        if info.get("dia") and not _lanc(dado, chave, mes):
            saida.append((_dia_no_mes(mes, info["dia"]), chave, None))
    return sorted(saida, key=lambda x: x[0])


@plugin.ferramenta(
    descricao="Diz quais contas da casa ainda faltam pagar, as atrasadas e as que vencem logo.",
    parametros={})
def contas_a_pagar() -> Resultado:
    dado = _ler()
    hoje = _agora().date()
    pend = _pendencias(dado, hoje)
    if not pend:
        return Resultado(True, "Nenhuma conta pendente anotada." if dado["contas"] else
                         "Ainda não tem conta anotada.")
    frases, lista = [], []
    for venc, chave, l in pend:
        dias = (venc - hoje).days
        quando = (f"atrasada {-dias} dia{'s' if dias < -1 else ''}" if dias < 0 else
                  "vence hoje" if dias == 0 else "vence amanhã" if dias == 1 else
                  f"vence dia {venc:%d/%m}")
        valor = reais(l["valor"]) if l else "valor ainda não anotado"
        frases.append(f"{nome_da_conta(chave)}, {valor}, {quando}")
        lista.append({"conta": chave, "vencimento": venc.isoformat(),
                      "valor": l["valor"] if l else None})
    total = sum(l["valor"] for _, _, l in pend if l)
    return Resultado(True, "; ".join(frases[:6]) + f". Total anotado: {reais(total)}.",
                     dados=lista)


@plugin.ferramenta(
    descricao="Marca uma conta da casa como paga (só anota; não paga nada).",
    parametros={"conta": {"type": "string"},
                "mes": {"type": "string", "description": "AAAA-MM; vazio = a mais antiga em aberto"}},
    obrigatorios=["conta"], nivel="avisa")
def marcar_conta_paga(conta: str, mes: str = "") -> Resultado:
    chave = chave_da_conta(conta)
    with _trava:
        dado = _ler()
        abertos = [l for l in dado["lancamentos"] if l["conta"] == chave and not l.get("paga")
                   and (not mes or l["mes"] == _mes(mes))]
        if not abertos:
            if chave in dado["contas"] and not mes:
                dado["lancamentos"].append({"conta": chave, "mes": _mes(), "valor": 0.0,
                                            "vencimento": "", "paga": True, "sem_valor": True})
                _gravar(dado)
                return Resultado(True, f"Anotei a conta de {nome_da_conta(chave)} como paga. Quer dizer o valor?")
            return Resultado(False, f"Não achei a conta de {nome_da_conta(chave)} em aberto.")
        l = abertos[0]
        l["paga"], l["paga_em"] = True, _agora().date().isoformat()
        _gravar(dado)
    return Resultado(True, f"Anotei: {nome_da_conta(chave)} de {l['mes'][5:]}/{l['mes'][:4]} paga.")


@plugin.ferramenta(
    descricao="Diz quanto uma conta da casa subiu ou desceu: comparada ao mês passado e à média "
              "dos 3 meses anteriores.",
    parametros={"conta": {"type": "string"}, "mes": {"type": "string"}},
    obrigatorios=["conta"])
def quanto_subiu_conta(conta: str, mes: str = "") -> Resultado:
    chave = chave_da_conta(conta)
    dado = _ler()
    mes = _mes(mes)
    if not _lanc(dado, chave, mes):
        anteriores = sorted(l["mes"] for l in dado["lancamentos"] if l["conta"] == chave
                            and not l.get("sem_valor"))
        if not anteriores:
            return Resultado(False, f"Não tenho a conta de {nome_da_conta(chave)} anotada.")
        mes = anteriores[-1]
    c = comparar(dado, chave, mes)
    if c["anterior"] is None:
        return Resultado(True, f"A conta de {nome_da_conta(chave)} veio {reais(c['valor'])}. Ainda não "
                               "tenho o mês anterior para comparar.", dados=c)
    texto = f"A conta de {nome_da_conta(chave)} veio {reais(c['valor'])}. {_frase_comparacao(c)}"
    if c["media3"] is not None:
        texto += f" A média dos 3 meses antes é {reais(c['media3'])}."
    return Resultado(True, texto, dados=c)


@plugin.ferramenta(
    descricao="Resumo das contas da casa de um mês: total, quanto já foi pago e quanto falta.",
    parametros={"mes": {"type": "string", "description": "AAAA-MM; vazio = este mês"}})
def resumo_contas_do_mes(mes: str = "") -> Resultado:
    mes = _mes(mes)
    dado = _ler()
    do_mes = [l for l in dado["lancamentos"] if l["mes"] == mes and not l.get("sem_valor")]
    if not do_mes:
        return Resultado(True, "Nenhuma conta anotada nesse mês.")
    total = sum(l["valor"] for l in do_mes)
    pago = sum(l["valor"] for l in do_mes if l.get("paga"))
    antes = [l for l in dado["lancamentos"] if l["mes"] == _mes_antes(mes) and not l.get("sem_valor")]
    texto = f"Em {mes[5:]}/{mes[:4]}: {reais(total)} em {len(do_mes)} conta{'s' if len(do_mes) > 1 else ''}. Pago {reais(pago)}, falta {reais(total - pago)}."
    if antes:
        dif = total - sum(l["valor"] for l in antes)
        if abs(dif) >= 1:
            texto += f" {reais(abs(dif))} {'a mais' if dif > 0 else 'a menos'} que o mês anterior."
    return Resultado(True, texto, dados=[{k: l[k] for k in ("conta", "valor", "vencimento", "paga")}
                                         for l in do_mes])


@plugin.ferramenta(
    descricao="Esquece uma conta da casa (para de avisar e apaga o histórico dela).",
    parametros={"conta": {"type": "string"}}, obrigatorios=["conta"], nivel="confirma")
def esquecer_conta(conta: str) -> Resultado:
    chave = chave_da_conta(conta)
    with _trava:
        dado = _ler()
        if chave not in dado["contas"] and not any(l["conta"] == chave for l in dado["lancamentos"]):
            return Resultado(False, f"Não tenho a conta de {nome_da_conta(chave)} anotada.")
        dado["contas"].pop(chave, None)
        dado["lancamentos"] = [l for l in dado["lancamentos"] if l["conta"] != chave]
        _gravar(dado)
    return Resultado(True, f"Esqueci a conta de {nome_da_conta(chave)}.")


# ---------- aviso do dia ----------

def checar_aviso() -> None:
    if not plugin.configuracao("avisar", True):
        return
    agora = _agora()
    hoje = agora.date()
    if _avisados.get("dia") == hoje.isoformat():
        return
    try:
        h, m = map(int, str(plugin.configuracao("hora_aviso", "09:00")).split(":"))
    except ValueError:
        h, m = 9, 0
    if (agora.hour, agora.minute) < (h, m) or agora.hour >= 21:
        return
    _avisados["dia"] = hoje.isoformat()
    antes = int(plugin.configuracao("dias_antes", 3))
    frases = []
    for venc, chave, l in _pendencias(_ler(), hoje):
        dias = (venc - hoje).days
        if dias < -15 or dias > antes:
            continue
        nome = nome_da_conta(chave)
        if dias < 0:
            frases.append(f"a conta de {nome} está atrasada")
        elif dias == 0:
            frases.append(f"a conta de {nome} vence hoje")
        else:
            frases.append(f"a conta de {nome} vence {'amanhã' if dias == 1 else f'em {dias} dias'}")
    if frases:
        texto = "; ".join(frases)
        plugin.avisar(texto[0].upper() + texto[1:] + ".")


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
    threading.Thread(target=_vigiar, daemon=True, name="contas-casa").start()


@plugin.ao_desligar
def _desligar():
    _parar.set()
