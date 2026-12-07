"""Horas: normalizar o que o Haiku manda e falar horários e durações por extenso.

O Haiku já entende a frase; aqui só aceitamos bem os formatos:
  "2026-12-06T07:00:00-03:00", "2026-12-06T10:00:00Z", "2026-12-06 07:00" (sem fuso = local),
  "2026-12-06" (dia inteiro: nove da manhã), "07:00", "7:30", "7h", "7h30" (próxima ocorrência).
Fuso local fixo: America/Sao_Paulo.
"""
import datetime as dt
import re
import time
import unicodedata
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")
HORA_DIA_INTEIRO = 9          # "dia 12" sem hora: avisa às nove da manhã

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def sem_acento(t: str) -> str:
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def agora() -> dt.datetime:
    return dt.datetime.now(FUSO)


def de_epoca(seg: float) -> dt.datetime:
    return dt.datetime.fromtimestamp(seg, FUSO)


# ---------------- normalização ----------------
_HHMM = re.compile(r"^(\d{1,2})\s*(?::|h)\s*(\d{2})?(?::(\d{2}))?\s*(?:min)?$")


def _hora_do_dia(texto: str):
    """'07:00', '7:30', '7h', '7h30', '19:05:00' -> (h, m, s) ou None."""
    t = sem_acento(texto).replace(" ", "")
    m = _HHMM.match(t) or (re.match(r"^(\d{1,2})()()$", t) if t.isdigit() and len(t) <= 2 else None)
    if not m:
        return None
    h, mi, s = int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0)
    if h > 24 or mi > 59 or s > 59:
        raise ValueError("Esse horário não existe.")
    if h == 24:
        h = 0
    return h, mi, s


def proxima_ocorrencia(h: int, m: int, s: int = 0, dias: set | None = None,
                       depois: dt.datetime | None = None) -> dt.datetime:
    """Próximo h:m:s local estritamente depois de 'depois', num dos dias (0 = segunda)."""
    depois = depois or agora()
    base = depois.astimezone(FUSO)
    for i in range(0, 8):
        dia = (base + dt.timedelta(days=i)).date()
        cand = dt.datetime(dia.year, dia.month, dia.day, h, m, s, tzinfo=FUSO)
        if cand > depois and (not dias or cand.weekday() in dias):
            return cand
    raise ValueError("Não achei o próximo dia desse horário.")


def normalizar_quando(valor, depois: dt.datetime | None = None) -> dt.datetime:
    """Qualquer formato aceito -> datetime com fuso local. Lança ValueError com frase falável."""
    if isinstance(valor, dt.datetime):
        d = valor
    elif isinstance(valor, (int, float)):
        return de_epoca(float(valor))
    else:
        texto = str(valor or "").strip()
        if not texto:
            raise ValueError("Faltou dizer o horário.")
        hora = _hora_do_dia(texto)
        if hora:
            return proxima_ocorrencia(*hora, depois=depois)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):      # só a data
            dia = dt.date.fromisoformat(texto)
            return dt.datetime(dia.year, dia.month, dia.day, HORA_DIA_INTEIRO, tzinfo=FUSO)
        iso = texto.replace("z", "Z")
        if iso.endswith("Z"):
            iso = iso[:-1] + "+00:00"
        try:
            d = dt.datetime.fromisoformat(iso)
        except ValueError:
            raise ValueError("Não entendi esse horário.") from None
    if d.tzinfo is None:
        d = d.replace(tzinfo=FUSO)
    return d.astimezone(FUSO)


_NOMES_DIA = {
    "seg": 0, "segunda": 0, "segunda-feira": 0, "mon": 0, "monday": 0,
    "ter": 1, "terca": 1, "terca-feira": 1, "tue": 1, "tuesday": 1,
    "qua": 2, "quarta": 2, "quarta-feira": 2, "wed": 2, "wednesday": 2,
    "qui": 3, "quinta": 3, "quinta-feira": 3, "thu": 3, "thursday": 3,
    "sex": 4, "sexta": 4, "sexta-feira": 4, "fri": 4, "friday": 4,
    "sab": 5, "sabado": 5, "sat": 5, "saturday": 5,
    "dom": 6, "domingo": 6, "sun": 6, "sunday": 6,
}
_GRUPOS = {
    "todo dia": set(range(7)), "todos os dias": set(range(7)), "diario": set(range(7)),
    "diariamente": set(range(7)), "sempre": set(range(7)), "daily": set(range(7)),
    "dias uteis": set(range(5)), "dia util": set(range(5)), "semana": set(range(5)),
    "seg-sex": set(range(5)), "segunda a sexta": set(range(5)), "weekdays": set(range(5)),
    "fim de semana": {5, 6}, "fins de semana": {5, 6}, "final de semana": {5, 6}, "weekend": {5, 6},
}
_NAO = {"", "nao", "não", "nunca", "nenhum", "none", "false", "0 vezes", "uma vez", "so uma vez"}


def normalizar_repetir(valor) -> str:
    """'todo dia', 'dias úteis', ['seg','qua'], 'segunda, quarta', [0, 2] -> '0,2' (ou '')."""
    if valor is None or valor is False:
        return ""
    if isinstance(valor, (list, tuple, set)):
        partes = list(valor)
    else:
        t = sem_acento(str(valor))
        if t in _NAO:
            return ""
        if t in _GRUPOS:
            return ",".join(map(str, sorted(_GRUPOS[t])))
        partes = re.split(r"[,;/]|\se\s", t)
    dias = set()
    for p in partes:
        if isinstance(p, int) or (isinstance(p, str) and p.strip().isdigit()):
            n = int(p)
            if not 0 <= n <= 6:
                raise ValueError("Dia da semana inválido.")
            dias.add(n)
            continue
        p = sem_acento(str(p)).strip()
        if not p:
            continue
        if p in _GRUPOS:
            dias |= _GRUPOS[p]
        elif p in _NOMES_DIA:
            dias.add(_NOMES_DIA[p])
        elif p.rstrip("s") in _NOMES_DIA:           # "segundas", "sabados"
            dias.add(_NOMES_DIA[p.rstrip("s")])
        else:
            raise ValueError("Não entendi em que dias repetir.")
    return ",".join(map(str, sorted(dias)))


def dias_de(repetir: str) -> set:
    return {int(x) for x in repetir.split(",") if x.strip()} if repetir else set()


# ---------------- falar ----------------
_UNI = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez",
        "onze", "doze", "treze", "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DEZ = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
_CEM = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos",
        "setecentos", "oitocentos", "novecentos"]


def por_extenso(n: int, feminino: bool = False) -> str:
    n = int(n)
    if n < 0:
        return "menos " + por_extenso(-n, feminino)
    if n >= 1000:
        mil, resto = divmod(n, 1000)
        txt = "mil" if mil == 1 else por_extenso(mil, feminino) + " mil"
        if resto:
            txt += (" e " if resto < 100 or resto % 100 == 0 else " ") + por_extenso(resto, feminino)
        return txt
    if n == 100:
        return "cem"
    if n >= 100:
        c, resto = divmod(n, 100)
        cent = _CEM[c]
        if feminino and c >= 2:
            cent = cent.replace("tos", "tas")
        return cent + (" e " + por_extenso(resto, feminino) if resto else "")
    if n < 20:
        txt = _UNI[n]
    else:
        d, u = divmod(n, 10)
        txt = _DEZ[d] + (" e " + _UNI[u] if u else "")
    if feminino:
        txt = re.sub(r"\bum$", "uma", txt)
        txt = re.sub(r"\bdois$", "duas", txt)
    return txt


def falar_duracao(segundos: float) -> str:
    """600 -> 'dez minutos'; 5400 -> 'uma hora e meia'; 150 -> 'dois minutos e trinta segundos'."""
    s = int(round(segundos))
    if s <= 0:
        return "zero segundos"
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    partes = []
    if d:
        partes.append(por_extenso(d) + (" dia" if d == 1 else " dias"))
    if h:
        partes.append(por_extenso(h, True) + (" hora" if h == 1 else " horas"))
    if m:
        if m == 30 and h and not s and not d:
            partes.append("meia")
        else:
            partes.append(por_extenso(m) + (" minuto" if m == 1 else " minutos"))
    if s and not d and not h:
        partes.append(por_extenso(s) + (" segundo" if s == 1 else " segundos"))
    if len(partes) == 1:
        return partes[0]
    return ", ".join(partes[:-1]) + " e " + partes[-1]


def falar_hora(d: dt.datetime) -> str:
    """7:00 -> 'sete da manhã'; 16:30 -> 'quatro e meia da tarde'; 12:00 -> 'meio-dia'."""
    d = d.astimezone(FUSO)
    h, m = d.hour, d.minute
    if h == 0 and m == 0:
        return "meia-noite"
    if h == 12 and m == 0:
        return "meio-dia"
    if h == 0:
        base, periodo = "meia-noite", ""
    elif h == 12:
        base, periodo = "meio-dia", ""
    else:
        h12 = h if h <= 12 else h - 12
        base = por_extenso(h12, feminino=True)
        periodo = (" da madrugada" if h < 6 else " da manhã" if h < 12
                   else " da tarde" if h < 18 else " da noite")
    if m == 0:
        return base + periodo
    if m == 30:
        return base + " e meia" + periodo
    return base + " e " + por_extenso(m) + periodo


def falar_dia(d: dt.datetime, referencia: dt.datetime | None = None) -> str:
    ref = (referencia or agora()).astimezone(FUSO).date()
    dia = d.astimezone(FUSO).date()
    dif = (dia - ref).days
    if dif == 0:
        return "hoje"
    if dif == 1:
        return "amanhã"
    if dif == -1:
        return "ontem"
    if 1 < dif < 7:
        return DIAS[dia.weekday()]
    return "dia " + por_extenso(dia.day)


def as_hora(d: dt.datetime) -> str:
    """'às sete da manhã', 'à uma da tarde', 'à meia-noite', 'ao meio-dia'."""
    hora = falar_hora(d)
    if hora.startswith("meio-dia"):
        return "ao " + hora
    if hora.startswith("meia-noite") or hora.startswith("uma"):
        return "à " + hora
    return "às " + hora


def falar_quando(d: dt.datetime, referencia: dt.datetime | None = None) -> str:
    """'hoje às quatro da tarde', 'amanhã à meia-noite', 'sexta ao meio-dia'."""
    return f"{falar_dia(d, referencia)} {as_hora(d)}"


def falar_dias(repetir: str) -> str:
    dias = dias_de(repetir)
    if not dias:
        return ""
    if dias == set(range(7)):
        return "todo dia"
    if dias == set(range(5)):
        return "de segunda a sexta"
    if dias == {5, 6}:
        return "no fim de semana"
    ordem = sorted(dias)
    nomes = [DIAS[i] for i in ordem]
    prefixo = "todo " if ordem[0] >= 5 else "toda "
    if len(nomes) == 1:
        return prefixo + nomes[0]
    return prefixo + ", ".join(nomes[:-1]) + " e " + nomes[-1]


def tempo_agora() -> float:
    return time.time()
