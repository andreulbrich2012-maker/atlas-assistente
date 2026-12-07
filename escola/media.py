"""Quanto o usuário precisa tirar em cada matéria para fechar o ano na média (a do boletim; 6 se não vier).

A média anual do boletim é a média simples dos trimestres (ex.: 9,0 + 8,8 + 9,1 → 9,0).
Então o que falta é:
    precisa = (média × trimestres − soma das notas que já saíram) / trimestres sem nota
"""
import math


def _nota(v) -> float | None:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _num(v, padrao: float) -> float:
    n = _nota(v)
    return n if n else padrao


def precisa(notas: dict | None) -> list:
    """[{"materia", "precisa", "faltam", "media_atual", "situacao"}] de cada matéria.

    precisa: nota mínima em cada trimestre que falta (arredondada para cima, 1 casa);
             None quando todos os trimestres já têm nota.
    situacao: "garantido" (precisa ≤ 0), "folga" (≤ 5), "atencao" (≤ 7), "perigo" (≤ 10),
              "impossivel" (> 10), "fechado" (sem trimestre faltando: aprovado ou abaixo)."""
    if not notas:
        return []
    media = _num(notas.get("media_aprovacao"), 6.0)
    total = len(notas.get("trimestres") or []) or 3
    out = []
    for m in notas.get("materias") or []:
        tri = {k: _nota(v) for k, v in (m.get("trimestres") or {}).items()}
        tem = {k: v for k, v in tri.items() if v is not None}
        faltam = [str(n) for n in range(1, total + 1) if str(n) not in tem]
        atual = round(sum(tem.values()) / len(tem), 1) if tem else None
        item = {"materia": m.get("materia", ""), "faltam": faltam, "media_atual": atual,
                "precisa": None}
        if not faltam:
            final = _nota(m.get("media_anual")) or atual
            item["situacao"] = "fechado"
            item["abaixo"] = final is not None and final < media
            out.append(item)
            continue
        p = (media * total - sum(tem.values())) / len(faltam)
        p = math.ceil(p * 10 - 1e-9) / 10
        item["precisa"] = max(p, 0.0)
        item["situacao"] = ("garantido" if p <= 0 else "folga" if p <= 5 else
                            "atencao" if p <= 7 else "perigo" if p <= 10 else "impossivel")
        out.append(item)
    return out


def frase(itens: list, media: float = 6.0) -> str:
    """Texto curto para o Haiku: só o que pede atenção (o resto ele não precisa falar)."""
    def br(v):
        return f"{v:.1f}".replace(".", ",")
    risco = [i for i in itens if i.get("situacao") in ("atencao", "perigo", "impossivel")]
    abaixo = [i for i in itens if i.get("situacao") == "fechado" and i.get("abaixo")]
    partes = [f"{i['materia']} precisa de {br(i['precisa'])} no {'/'.join(i['faltam'])}º trimestre"
              + (" (não dá mais para fechar com " + br(media) + ")" if i["situacao"] == "impossivel" else "")
              for i in risco]
    partes += [f"{i['materia']} fechou abaixo da média" for i in abaixo]
    if partes:
        return "Notas: " + "; ".join(partes) + "."
    if any(i.get("precisa") is not None for i in itens):
        return "Notas: em todas as matérias ele fecha com " + br(media) + " tirando 5 ou menos."
    return ""
