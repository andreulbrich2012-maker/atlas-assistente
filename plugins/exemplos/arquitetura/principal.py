# SPDX-License-Identifier: MIT
"""Pacote Arquitetura e engenharia: áreas, conversões, estimativa de materiais e cronograma
de obra em dias úteis.

As contas de material são estimativas de orçamento (com perda configurável). Não substituem
o projeto nem o responsável técnico (ART/RRT). Tudo fica no PC, na pasta do plugin.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "obras.json", {"obras": {}})

ESTIMATIVA = "É estimativa: confirme com o responsável técnico."

# ------------------------------------------------------------------ áreas

PORTA_M2 = 0.80 * 2.10
JANELA_M2 = 1.20 * 1.00


@plugin.ferramenta(
    descricao=("Calcula a área de um piso, terreno ou peça: retângulo, quadrado, triângulo, "
               "círculo ou trapézio, em metros. Também soma vários cômodos retangulares "
               "('3 por 4 e 2,5 por 3')."),
    parametros={
        "forma": {"type": "string", "enum": ["retangulo", "quadrado", "triangulo", "circulo", "trapezio", "comodos"]},
        "largura": {"type": "number"}, "comprimento": {"type": "number"},
        "raio": {"type": "number"}, "base_menor": {"type": "number"}, "altura": {"type": "number"},
        "comodos": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
                    "description": "Lista de [largura, comprimento] em metros."},
    },
    obrigatorios=["forma"])
def obra_area(forma: str, largura: float = 0, comprimento: float = 0, raio: float = 0,
              base_menor: float = 0, altura: float = 0, comodos: list | None = None) -> Resultado:
    if forma == "comodos":
        pares = [p for p in (comodos or []) if len(p) == 2 and p[0] > 0 and p[1] > 0]
        if not pares:
            return Resultado(False, "Diga as medidas de cada cômodo, largura por comprimento.")
        area = sum(x * y for x, y in pares)
        return Resultado(True, f"Somando {len(pares)} cômodos: {b.numero(area, 2)} metros quadrados.",
                         dados={"area_m2": round(area, 4)})
    if forma == "quadrado":
        area = largura ** 2 if largura else comprimento ** 2
    elif forma == "retangulo":
        area = largura * comprimento
    elif forma == "triangulo":
        area = (largura or comprimento) * altura / 2
    elif forma == "circulo":
        area = math.pi * raio ** 2
    elif forma == "trapezio":
        area = ((largura or comprimento) + base_menor) * altura / 2
    else:
        return Resultado(False, "Formas: retângulo, quadrado, triângulo, círculo, trapézio ou cômodos.")
    if area <= 0:
        return Resultado(False, "Faltou alguma medida para essa forma.")
    return Resultado(True, f"Dá {b.numero(area, 2)} metros quadrados.", dados={"area_m2": round(area, 4)})


@plugin.ferramenta(
    descricao=("Área de parede para pintura, reboco ou revestimento: perímetro (ou largura e "
               "comprimento do cômodo) vezes o pé-direito, descontando portas e janelas."),
    parametros={"largura": {"type": "number"}, "comprimento": {"type": "number"},
                "perimetro": {"type": "number"}, "pe_direito": {"type": "number"},
                "portas": {"type": "integer", "minimum": 0}, "janelas": {"type": "integer", "minimum": 0}},
    obrigatorios=[])
def obra_area_parede(largura: float = 0, comprimento: float = 0, perimetro: float = 0,
                     pe_direito: float = 0, portas: int = 1, janelas: int = 1) -> Resultado:
    per = perimetro or 2 * (largura + comprimento)
    pe = pe_direito or float(plugin.configuracao("pe_direito", 2.7))
    if per <= 0:
        return Resultado(False, "Preciso da largura e do comprimento do cômodo, ou do perímetro.")
    bruta = per * pe
    area = max(0.0, bruta - portas * PORTA_M2 - janelas * JANELA_M2)
    return Resultado(True, f"{b.numero(area, 2)} metros quadrados de parede, já descontando "
                     f"{portas} porta{'s' if portas != 1 else ''} e {janelas} janela{'s' if janelas != 1 else ''}.",
                     dados={"area_m2": round(area, 4), "bruta_m2": round(bruta, 4)})


# ------------------------------------------------------------------ conversões

UNIDADES = {
    # comprimento (metro)
    "m": ("comprimento", 1.0), "cm": ("comprimento", 0.01), "mm": ("comprimento", 0.001),
    "km": ("comprimento", 1000.0), "pe": ("comprimento", 0.3048), "polegada": ("comprimento", 0.0254),
    "jarda": ("comprimento", 0.9144), "milha": ("comprimento", 1609.344),
    # área (metro quadrado)
    "m2": ("area", 1.0), "cm2": ("area", 1e-4), "km2": ("area", 1e6), "hectare": ("area", 1e4),
    "pe2": ("area", 0.09290304), "acre": ("area", 4046.8564224),
    "alqueire paulista": ("area", 24200.0), "alqueire mineiro": ("area", 48400.0),
    # volume (metro cúbico)
    "m3": ("volume", 1.0), "litro": ("volume", 0.001), "cm3": ("volume", 1e-6),
    # pressão / tensão (pascal)
    "mpa": ("pressao", 1e6), "kpa": ("pressao", 1e3), "pa": ("pressao", 1.0),
    "kgf/cm2": ("pressao", 98066.5), "psi": ("pressao", 6894.757), "bar": ("pressao", 1e5),
    # força (newton)
    "kn": ("forca", 1e3), "n": ("forca", 1.0), "kgf": ("forca", 9.80665), "tf": ("forca", 9806.65),
}
APELIDOS = {
    "metro": "m", "metros": "m", "centimetro": "cm", "centimetros": "cm", "milimetro": "mm",
    "milimetros": "mm", "quilometro": "km", "quilometros": "km", "pes": "pe", "ft": "pe",
    "polegadas": "polegada", "pol": "polegada", "in": "polegada", "jardas": "jarda", "milhas": "milha",
    "metro quadrado": "m2", "metros quadrados": "m2", "m²": "m2", "centimetro quadrado": "cm2",
    "hectares": "hectare", "ha": "hectare", "pe quadrado": "pe2", "pes quadrados": "pe2", "ft2": "pe2",
    "acres": "acre", "alqueire": "alqueire paulista", "alqueires": "alqueire paulista",
    "metro cubico": "m3", "metros cubicos": "m3", "m³": "m3", "litros": "litro", "l": "litro",
    "megapascal": "mpa", "quilopascal": "kpa", "kgf/cm²": "kgf/cm2", "quilonewton": "kn",
    "newton": "n", "tonelada forca": "tf",
}


def _unidade(texto: str) -> str | None:
    t = b.normal(texto).replace("²", "2").replace("³", "3")
    for tentativa in (t, " ".join(p[:-1] if p.endswith("s") and len(p) > 3 else p for p in t.split())):
        tentativa = APELIDOS.get(tentativa, tentativa)
        if tentativa in UNIDADES:
            return tentativa
    return None


@plugin.ferramenta(
    descricao=("Converte unidades de obra e engenharia: comprimento (m, cm, pé, polegada), área "
               "(m², hectare, alqueire paulista ou mineiro, pé², acre), volume (m³, litro), "
               "pressão (MPa, kgf/cm², psi, bar) e força (kN, kgf, tf)."),
    parametros={"valor": {"type": "number"}, "de": {"type": "string"}, "para": {"type": "string"}},
    obrigatorios=["valor", "de", "para"])
def obra_converter(valor: float, de: str, para: str) -> Resultado:
    u1, u2 = _unidade(de), _unidade(para)
    if not u1 or not u2:
        return Resultado(False, f"Não conheço a unidade {de if not u1 else para}.")
    if UNIDADES[u1][0] != UNIDADES[u2][0]:
        return Resultado(False, "Essas unidades medem coisas diferentes.")
    r = valor * UNIDADES[u1][1] / UNIDADES[u2][1]
    casas = 2 if abs(r) >= 1 else 6
    return Resultado(True, f"{b.numero(valor, 4)} {de} dá {b.numero(r, casas)} {para}.",
                     dados={"resultado": r})


# ------------------------------------------------------------------ materiais

BLOCOS = {   # face assentada (comprimento x altura, em metros)
    "bloco ceramico 9x19x19": (0.19, 0.19),
    "bloco ceramico 14x19x29": (0.29, 0.19),
    "bloco de concreto 14x19x39": (0.39, 0.19),
    "tijolo macico 5x10x20": (0.20, 0.05),
}
TRACOS = {   # por m³ de concreto: cimento (kg), areia (m³), brita (m³), água (litros)
    "1:2:3": (350, 0.56, 0.84, 200),
    "1:2,5:3": (320, 0.62, 0.80, 190),
    "1:3:4": (270, 0.70, 0.90, 180),
}


@plugin.ferramenta(
    descricao=("Estima material de obra para orçamento, já com a perda: piso/revestimento "
               "(m² e caixas), tinta (litros e latas), blocos ou tijolos por área de parede, "
               "e concreto por volume (cimento, areia, brita e água pelo traço)."),
    parametros={
        "material": {"type": "string", "enum": ["piso", "tinta", "bloco", "concreto"]},
        "area": {"type": "number", "description": "m² (piso, tinta, bloco)."},
        "volume": {"type": "number", "description": "m³ (concreto). Ou use largura x comprimento x espessura."},
        "m2_por_caixa": {"type": "number"}, "demaos": {"type": "integer", "minimum": 1, "maximum": 5},
        "tipo_bloco": {"type": "string", "enum": list(BLOCOS)},
        "traco": {"type": "string", "enum": list(TRACOS)},
        "largura": {"type": "number"}, "comprimento": {"type": "number"}, "espessura": {"type": "number"},
    },
    obrigatorios=["material"])
def obra_materiais(material: str, area: float = 0, volume: float = 0, m2_por_caixa: float = 0,
                   demaos: int = 2, tipo_bloco: str = "bloco ceramico 9x19x19",
                   traco: str = "1:2:3", largura: float = 0, comprimento: float = 0,
                   espessura: float = 0) -> Resultado:
    perda = float(plugin.configuracao("perda", 10)) / 100
    if material == "concreto":
        vol = volume or (largura * comprimento * espessura)
        if vol <= 0:
            return Resultado(False, "Preciso do volume em metros cúbicos, ou largura, comprimento e espessura.")
        vol_p = vol * (1 + perda)
        cim, areia, brita, agua = TRACOS.get(traco, TRACOS["1:2:3"])
        sacos = math.ceil(round(cim * vol_p / 50, 6))
        msg = (f"Para {b.numero(vol, 2)} metros cúbicos de concreto traço {traco}: {sacos} sacos de "
               f"cimento de 50 quilos, {b.numero(areia * vol_p, 2)} "
               f"{'metros cúbicos' if areia * vol_p >= 2 else 'metro cúbico'} de areia, "
               f"{b.numero(brita * vol_p, 2)} de brita e uns {round(agua * vol_p)} litros de água.")
        return Resultado(True, f"{msg} {ESTIMATIVA}", dados={"sacos": sacos, "volume_com_perda": vol_p})
    if area <= 0:
        return Resultado(False, "Preciso da área em metros quadrados.")
    if material == "piso":
        total = area * (1 + perda)
        msg = f"Compre {b.numero(total, 2)} metros quadrados de piso"
        dados = {"m2": total}
        if m2_por_caixa > 0:
            caixas = math.ceil(total / m2_por_caixa - 1e-9)
            msg += f", ou seja, {caixas} caixas"
            dados["caixas"] = caixas
        return Resultado(True, f"{msg} (com {round(perda * 100)}% de perda). {ESTIMATIVA}", dados=dados)
    if material == "tinta":
        rendimento = float(plugin.configuracao("rendimento_tinta", 10))
        litros = area * demaos / rendimento * (1 + perda / 2)
        latas = math.floor(litros / 18)
        resto = litros - latas * 18
        galoes = math.ceil(resto / 3.6 - 1e-9) if resto > 0 else 0
        if galoes >= 4:
            latas, galoes = latas + 1, 0
        partes = [f"{latas} lata{'s' if latas != 1 else ''} de 18 litros" if latas else "",
                  f"{galoes} galã{'o' if galoes == 1 else 'os'} de 3,6" if galoes else ""]
        msg = (f"Uns {b.numero(litros, 1)} litros para {demaos} demãos: "
               f"{b.lista_falada([p for p in partes if p])}.")
        return Resultado(True, f"{msg} {ESTIMATIVA}", dados={"litros": litros, "latas": latas, "galoes": galoes})
    if material == "bloco":
        comp, alt = BLOCOS.get(tipo_bloco, BLOCOS["bloco ceramico 9x19x19"])
        junta = 0.01
        por_m2 = 1 / ((comp + junta) * (alt + junta))
        total = math.ceil(round(area * por_m2 * (1 + perda), 6))
        return Resultado(True, f"Uns {total} {'tijolos' if 'tijolo' in tipo_bloco else 'blocos'} "
                         f"({b.numero(por_m2, 1)} por metro quadrado, com perda). {ESTIMATIVA}",
                         dados={"unidades": total, "por_m2": por_m2})
    return Resultado(False, "Sei estimar piso, tinta, blocos e concreto.")


# ------------------------------------------------------------------ cronograma

def _feriados(ano):
    f = b.feriados_nacionais(ano)
    f.update(b.ler_feriados_extras(plugin.configuracao("feriados_locais", ""), ano))
    return f


def _util(d: date) -> bool:
    if d in _feriados(d.year):
        return False
    if d.weekday() == 5:
        return bool(plugin.configuracao("trabalha_sabado", False))
    return d.weekday() < 5


def _fim(inicio: date, dias: int) -> date:
    d, contados = inicio, 0
    while True:
        if _util(d):
            contados += 1
            if contados >= dias:
                return d
        d += timedelta(days=1)


def _proximo_util(d: date) -> date:
    while not _util(d):
        d += timedelta(days=1)
    return d


@plugin.ferramenta(
    descricao=("Põe uma etapa no cronograma de uma obra (fundação, alvenaria, elétrica...): começo "
               "numa data ou logo depois de outra etapa, e duração em dias úteis de obra."),
    parametros={"obra": {"type": "string"}, "etapa": {"type": "string"},
                "dias": {"type": "integer", "minimum": 1, "maximum": 400},
                "inicio": {"type": "string", "description": "Data de começo, se não for depois de outra etapa."},
                "depois_de": {"type": "string", "description": "Nome da etapa anterior."}},
    obrigatorios=["obra", "etapa", "dias"])
def obra_etapa(obra: str, etapa: str, dias: int, inicio: str = "", depois_de: str = "") -> Resultado:
    with banco.mudar() as d:
        chave = b.normal(obra)
        # a obra só entra no banco se a etapa for marcada (erro não deixa obra vazia para trás)
        o = d["obras"].get(chave) or {"nome": obra.strip(), "etapas": []}
        if depois_de:
            anterior = b.achar(o["etapas"], depois_de)
            if not anterior:
                return Resultado(False, f"Não achei a etapa {depois_de} na obra {o['nome']}.")
            comeco = _proximo_util(date.fromisoformat(anterior["fim"]) + timedelta(days=1))
        else:
            comeco = b.ler_data(inicio) if inicio else b.hoje()
            if not comeco:
                return Resultado(False, "Não entendi a data de começo.")
            comeco = _proximo_util(comeco)
        fim = _fim(comeco, int(dias))
        existente = b.achar(o["etapas"], etapa)
        if existente and b.normal(existente["nome"]) == b.normal(etapa):
            existente.update(inicio=comeco.isoformat(), fim=fim.isoformat(), dias=dias)
        else:
            o["etapas"].append({"nome": etapa.strip(), "inicio": comeco.isoformat(),
                                "fim": fim.isoformat(), "dias": dias, "feita": False})
        d["obras"][chave] = o
    return Resultado(True, f"{etapa.strip().capitalize()}: de {b.data_falada(comeco)} a {b.data_falada(fim)}.",
                     dados={"inicio": comeco.isoformat(), "fim": fim.isoformat()})


@plugin.ferramenta(
    descricao="Mostra o cronograma de uma obra: etapa atual, o que está atrasado e quando termina.",
    parametros={"obra": {"type": "string"}}, obrigatorios=[])
def obra_cronograma(obra: str = "") -> Resultado:
    obras = banco.ler()["obras"]
    if not obras:
        return Resultado(True, "Ainda não tem nenhuma obra no cronograma.")
    if obra:
        o = obras.get(b.normal(obra)) or b.achar(list(obras.values()), obra)
        if not o:
            return Resultado(False, f"Não achei a obra {obra}.")
    elif len(obras) == 1:
        o = next(iter(obras.values()))
    else:
        return Resultado(True, "Qual obra? Tenho " + b.lista_falada([x["nome"] for x in obras.values()]) + ".")
    hj = b.hoje()
    etapas = sorted(o["etapas"], key=lambda e: e["inicio"])
    atrasadas = [e for e in etapas if not e["feita"] and date.fromisoformat(e["fim"]) < hj]
    agora = [e for e in etapas if not e["feita"] and date.fromisoformat(e["inicio"]) <= hj <= date.fromisoformat(e["fim"])]
    fim = max(date.fromisoformat(e["fim"]) for e in etapas) if etapas else None
    partes = []
    if agora:
        partes.append("Agora: " + b.lista_falada([e["nome"] for e in agora]))
    if atrasadas:
        partes.append("Atrasada: " + b.lista_falada([e["nome"] for e in atrasadas]))
    if fim:
        partes.append(f"Termina {b.data_falada(fim)}")
    if not partes:
        partes.append("Nenhuma etapa ainda")
    return Resultado(True, f"Obra {o['nome']}. " + ". ".join(partes) + ".",
                     dados={"etapas": etapas})


@plugin.ferramenta(
    descricao="Marca uma etapa da obra como concluída.",
    parametros={"obra": {"type": "string"}, "etapa": {"type": "string"}},
    obrigatorios=["etapa"], nivel="avisa")
def obra_etapa_concluida(etapa: str, obra: str = "") -> Resultado:
    with banco.mudar() as d:
        candidatas = [o for o in d["obras"].values() if not obra or b.normal(obra) in b.normal(o["nome"])]
        for o in candidatas:
            e = b.achar(o["etapas"], etapa)
            if e:
                e["feita"] = True
                return Resultado(True, f"{e['nome'].capitalize()} da obra {o['nome']} concluída.")
    return Resultado(False, f"Não achei a etapa {etapa}.")
