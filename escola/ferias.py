"""Férias e dias de aula: quando o Atlas olha o portal e quando lê as notas.

Preferência "ferias" (config/preferencias.py, muda por voz com a ferramenta ferias):
  {"modo": "auto"}                     padrão: férias = hoje fora de todos os trimestres do
                                       boletim (as datas vêm do portal, em notas.json)
  {"modo": "ferias", "ate": "AAAA-MM-DD"|None}   "estou de férias (até ...)"; passou o "ate",
                                       volta para o automático
  {"modo": "aulas"}                    "voltaram as aulas": nunca considera férias

Notas: uma vez por semana, num dia de aula, a partir do dia da semana escolhido na rotina da
noite (padrão segunda). Feriado ou dia sem aula no portal empurra para o próximo dia de aula.
Em férias o portal nem é aberto.
"""
import datetime as dt

MODOS = ("auto", "ferias", "aulas")
DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")


def config() -> dict:
    from config import preferencias
    v = preferencias.extra("ferias")
    if not isinstance(v, dict) or v.get("modo") not in MODOS:
        return {"modo": "auto", "ate": None}
    return {"modo": v["modo"], "ate": v.get("ate")}


def definir(modo: str, ate: str | None = None) -> dict:
    from config import preferencias
    if modo not in MODOS:
        raise ValueError(modo)
    if ate:
        dt.date.fromisoformat(ate)          # data inválida estoura aqui
    valor = {"modo": modo, "ate": ate if modo == "ferias" else None}
    preferencias.salvar_extra("ferias", valor)
    return valor


def _trimestres() -> list:
    from escola import portal
    out = []
    for t in (portal.carregar("notas") or {}).get("trimestres") or []:
        try:
            out.append((dt.date.fromisoformat(t["inicio"]), dt.date.fromisoformat(t["fim"])))
        except (KeyError, TypeError, ValueError):
            pass
    return out


def em_ferias(hoje: dt.date) -> bool:
    c = config()
    if c["modo"] == "aulas":
        return False
    if c["modo"] == "ferias":
        try:
            if not c["ate"] or hoje <= dt.date.fromisoformat(c["ate"]):
                return True
        except ValueError:
            return True
    tri = _trimestres()                    # automático (ou o "até" já passou)
    return bool(tri) and not any(a <= hoje <= b for a, b in tri)


def dia_de_aula(hoje: dt.date) -> bool:
    if hoje.weekday() >= 5 or em_ferias(hoje):
        return False
    from escola import portal
    for i in (portal.carregar("agenda") or {}).get("itens") or []:
        if i.get("data") == str(hoje) and i.get("codigo") in ("S", "F"):   # sem aula / feriado
            return False
    return True


def vez_das_notas(hoje: dt.date, dia_semana: int = 0) -> bool:
    """Ler as notas hoje? Uma vez por semana, no primeiro dia de aula a partir de dia_semana."""
    from escola import proativo
    if not dia_de_aula(hoje) or hoje.weekday() < dia_semana:
        return False
    ultima = proativo._ler("estado.json", {}).get("notas_em")
    try:
        ultima = dt.date.fromisoformat(ultima) if ultima else None
    except ValueError:
        ultima = None
    return ultima is None or ultima.isocalendar()[:2] != hoje.isocalendar()[:2]


def notas_lidas(hoje: dt.date):
    from escola import proativo
    estado = proativo._ler("estado.json", {})
    estado["notas_em"] = str(hoje)
    proativo._gravar("estado.json", estado)


def frase(hoje: dt.date) -> str:
    c = config()
    if c["modo"] == "ferias":
        return "de férias" + (f" até {dt.date.fromisoformat(c['ate']):%d/%m}" if c["ate"] else "")
    if c["modo"] == "aulas":
        return "em período de aulas (marcado por você)"
    return "de férias (fora dos trimestres do portal)" if em_ferias(hoje) else "em período de aulas"
