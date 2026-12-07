# SPDX-License-Identifier: MIT
"""Pacote Motorista e entregas: ganhos, resumo com R$/km e R$/hora, abastecimento com consumo,
etanol ou gasolina, turno com aviso de pausa e rota com paradas.

- Consumo pelo método do tanque cheio: entre dois abastecimentos de tanque cheio, km rodados
  divididos pelos litros colocados depois do primeiro.
- Turno: uma thread parada num threading.Event (sem gastar CPU) acorda a cada X minutos e
  avisa para pausar. Motorista profissional tem descanso obrigatório previsto na Lei
  13.103/2015 (Lei do Motorista); o plugin não substitui conferir as regras do seu caso.
- Rota: monta o link do Google Maps com as paradas e abre no navegador.
"""
from __future__ import annotations

import threading
import urllib.parse
import webbrowser
from datetime import date, datetime, timedelta

from atlas_sdk import Plugin, Resultado

from . import _base as b

plugin = Plugin()

banco = b.Banco(lambda: plugin.pasta / "motorista.json",
                {"ganhos": [], "abastecimentos": [], "turnos": [], "turno": None, "seq": 0})

SEGUNDOS_POR_MINUTO = 60          # os testes encurtam
AVISO_LEI = ("Motorista profissional tem descanso obrigatório previsto na Lei 13.103/2015; "
             "confira as regras do seu caso.")


def _app(nome: str) -> str:
    nome = (nome or "").strip()
    if not nome:
        return "sem app"
    conhecidos = [a.strip() for a in str(plugin.configuracao("apps", "") or "").split(",") if a.strip()]
    achado = b.achar([{"nome": a} for a in conhecidos], nome)
    return achado["nome"] if achado else nome


# ------------------------------------------------------------------ ganhos

@plugin.ferramenta(
    descricao=("Anota um ganho de motorista/entregador: uma corrida, uma entrega ou o total do dia "
               "num app, com km e tempo se disser. Use para 'ganhei 32 numa corrida de 14 km no Uber'."),
    parametros={"valor": {"type": "number", "description": "Reais recebidos (já com gorjeta)."},
                "app": {"type": "string", "description": "Uber, 99, iFood, particular..."},
                "km": {"type": "number", "description": "Quilômetros rodados."},
                "minutos": {"type": "number", "description": "Tempo gasto, em minutos."},
                "corridas": {"type": "integer", "minimum": 1, "description": "Quantas corridas/entregas o valor soma (padrão 1)."},
                "data": {"type": "string", "description": "Padrão: hoje."}},
    obrigatorios=["valor"])
def motorista_ganho(valor: float, app: str = "", km: float = 0, minutos: float = 0,
                    corridas: int = 1, data: str = "") -> Resultado:
    dia = b.ler_data(data) if str(data).strip() else b.hoje()
    if not dia:
        return Resultado(False, "Não entendi o dia.")
    if float(valor) <= 0:
        return Resultado(False, "O valor precisa ser maior que zero.")
    with banco.mudar() as d:
        d["ganhos"].append({"id": banco.novo_id(d), "data": dia.isoformat(), "app": _app(app),
                            "valor": round(float(valor), 2), "km": float(km or 0),
                            "minutos": float(minutos or 0), "corridas": int(corridas or 1)})
        total_dia = sum(g["valor"] for g in d["ganhos"] if g["data"] == dia.isoformat())
    msg = f"Anotado: {b.reais(valor)}"
    if km:
        msg += f", {b.reais(float(valor) / float(km))} por km"
    msg += f". {'Hoje' if dia == b.hoje() else 'No dia'} já são {b.reais(total_dia)}."
    plugin.mostrar(f"🚗 +{b.reais(valor)} ({_app(app)})")
    return Resultado(True, msg)


def _periodo(nome: str) -> tuple[date, date, str]:
    hj = b.hoje()
    n = b.normal(nome or "hoje")
    if n == "ontem":
        return hj - timedelta(days=1), hj - timedelta(days=1), "ontem"
    if n == "semana":
        return hj - timedelta(days=hj.weekday()), hj, "nesta semana"
    if n == "semana passada":
        ini = hj - timedelta(days=hj.weekday() + 7)
        return ini, ini + timedelta(days=6), "na semana passada"
    if n == "mes":
        return hj.replace(day=1), hj, "neste mês"
    return hj, hj, "hoje"


def custo_por_km() -> float | None:
    """Média do custo por km dos últimos 3 trechos medidos (tanque cheio a tanque cheio)."""
    medidos = [a for a in banco.ler()["abastecimentos"] if a.get("custo_km")]
    if not medidos:
        return None
    ult = medidos[-3:]
    return sum(a["custo_km"] for a in ult) / len(ult)


@plugin.ferramenta(
    descricao=("Resumo dos ganhos de motorista/entregador: total, por app, número de corridas, "
               "reais por km, reais por hora e o gasto estimado de combustível. Períodos: hoje, "
               "ontem, semana, semana passada, mês."),
    parametros={"periodo": {"type": "string", "enum": ["hoje", "ontem", "semana", "semana passada", "mes"]}})
def motorista_resumo(periodo: str = "hoje") -> Resultado:
    ini, fim, falado = _periodo(periodo)
    d = banco.ler()
    gs = [g for g in d["ganhos"] if ini.isoformat() <= g["data"] <= fim.isoformat()]
    if not gs:
        return Resultado(True, f"Nenhum ganho anotado {falado}.", dados={"total": 0})
    total = sum(g["valor"] for g in gs)
    corridas = sum(g.get("corridas", 1) for g in gs)
    km = sum(g["km"] for g in gs)
    minutos = sum(g["minutos"] for g in gs)
    if not minutos:                                   # sem tempo nas corridas: usa os turnos
        minutos = sum(t["minutos"] for t in d["turnos"]
                      if ini.isoformat() <= t["inicio"][:10] <= fim.isoformat())
    por_app: dict[str, float] = {}
    for g in gs:
        por_app[g["app"]] = por_app.get(g["app"], 0) + g["valor"]
    msg = f"{falado[0].upper() + falado[1:]} você fez {b.reais(total)} em {corridas} {'corrida' if corridas == 1 else 'corridas'}"
    if len(por_app) > 1:
        msg += " (" + ", ".join(f"{a} {b.reais(v)}" for a, v in sorted(por_app.items(), key=lambda x: -x[1])) + ")"
    msg += "."
    dados = {"total": round(total, 2), "corridas": corridas, "km": km, "minutos": minutos,
             "por_app": por_app}
    km_com_valor = sum(g["km"] for g in gs if g["km"])
    if km_com_valor:
        rkm = sum(g["valor"] for g in gs if g["km"]) / km_com_valor
        dados["reais_km"] = round(rkm, 2)
        msg += f" {b.reais(rkm)} por km"
    if minutos:
        rh = total / (minutos / 60)
        dados["reais_hora"] = round(rh, 2)
        msg += (" e " if km_com_valor else " ") + f"{b.reais(rh)} por hora"
    if km_com_valor or minutos:
        msg += "."
    ckm = custo_por_km()
    if ckm and km:
        gasto = ckm * km
        dados["combustivel"] = round(gasto, 2)
        msg += f" Combustível estimado {b.reais(gasto)}, sobra {b.reais(total - gasto)}."
    return Resultado(True, msg, dados=dados)


# ------------------------------------------------------------------ abastecimento

@plugin.ferramenta(
    descricao=("Anota um abastecimento (litros, valor pago, hodômetro, combustível). Com tanque "
               "cheio duas vezes, calcula o consumo em km por litro e o custo por km."),
    parametros={"litros": {"type": "number"}, "valor": {"type": "number", "description": "Reais pagos."},
                "odometro": {"type": "number", "description": "Km no painel na hora de abastecer."},
                "combustivel": {"type": "string", "enum": ["gasolina", "etanol", "diesel", "gnv"]},
                "tanque_cheio": {"type": "boolean", "description": "Encheu o tanque? (padrão sim)"}},
    obrigatorios=["litros", "valor", "odometro"])
def motorista_abastecer(litros: float, valor: float, odometro: float, combustivel: str = "gasolina",
                        tanque_cheio: bool = True) -> Resultado:
    litros, valor, odometro = float(litros), float(valor), float(odometro)
    if litros <= 0 or valor <= 0 or odometro <= 0:
        return Resultado(False, "Preciso dos litros, do valor e do hodômetro.")
    with banco.mudar() as d:
        ab = d["abastecimentos"]
        if ab and odometro <= ab[-1]["odometro"]:
            return Resultado(False, f"O hodômetro está menor que o do último abastecimento ({b.numero(ab[-1]['odometro'], 0)} km). Confere?")
        novo = {"id": banco.novo_id(d), "data": b.hoje().isoformat(), "litros": litros,
                "valor": valor, "odometro": odometro, "combustivel": combustivel,
                "cheio": bool(tanque_cheio), "preco_litro": round(valor / litros, 3)}
        msg = f"Abastecimento anotado: {b.reais(valor / litros)} o litro."
        if tanque_cheio:
            anterior = next((i for i in range(len(ab) - 1, -1, -1) if ab[i]["cheio"]), None)
            if anterior is not None:
                depois = ab[anterior + 1:] + [novo]
                l_total = sum(a["litros"] for a in depois)
                v_total = sum(a["valor"] for a in depois)
                km = odometro - ab[anterior]["odometro"]
                if km > 0 and l_total > 0:
                    novo["km_l"] = round(km / l_total, 2)
                    novo["custo_km"] = round(v_total / km, 3)
                    novo["km"] = km
                    msg += (f" Desde o último tanque cheio: {b.numero(km, 0)} km, "
                            f"{b.numero(km / l_total, 1)} km por litro, {b.reais(v_total / km)} por km.")
            else:
                msg += " No próximo tanque cheio eu calculo o consumo."
        ab.append(novo)
    plugin.mostrar(f"⛽ {b.numero(litros, 1)} L {combustivel} — {b.reais(valor)}")
    return Resultado(True, msg, dados={k: novo.get(k) for k in ("km_l", "custo_km", "preco_litro")})


@plugin.ferramenta(
    descricao=("Diz se compensa abastecer com etanol ou gasolina. Usa o consumo medido do carro "
               "quando tiver os dois; senão a regra dos 70% (etanol compensa até 70% do preço da gasolina)."),
    parametros={"preco_etanol": {"type": "number"}, "preco_gasolina": {"type": "number"}},
    obrigatorios=["preco_etanol", "preco_gasolina"])
def motorista_etanol_ou_gasolina(preco_etanol: float, preco_gasolina: float) -> Resultado:
    pe, pg = float(preco_etanol), float(preco_gasolina)
    if pe <= 0 or pg <= 0:
        return Resultado(False, "Preciso dos dois preços.")
    medidos: dict[str, list] = {}
    for a in banco.ler()["abastecimentos"]:
        if a.get("km_l"):
            medidos.setdefault(a["combustivel"], []).append(a["km_l"])
    if medidos.get("etanol") and medidos.get("gasolina"):
        ke = sum(medidos["etanol"][-3:]) / len(medidos["etanol"][-3:])
        kg = sum(medidos["gasolina"][-3:]) / len(medidos["gasolina"][-3:])
        ce, cg = pe / ke, pg / kg
        melhor = "etanol" if ce < cg else "gasolina"
        msg = (f"Pelo consumo do seu carro ({b.numero(ke, 1)} km por litro no etanol e "
               f"{b.numero(kg, 1)} na gasolina), o km sai {b.reais(ce)} no etanol e "
               f"{b.reais(cg)} na gasolina. Compensa {melhor}.")
        return Resultado(True, msg, dados={"melhor": melhor, "custo_km_etanol": round(ce, 3),
                                           "custo_km_gasolina": round(cg, 3), "metodo": "consumo"})
    razao = pe / pg
    melhor = "etanol" if razao <= 0.7 else "gasolina"
    msg = (f"O etanol está a {b.numero(razao * 100, 0)}% da gasolina. Pela regra dos 70%, compensa {melhor}."
           " Com dois tanques cheios de cada eu uso o consumo real do seu carro.")
    return Resultado(True, msg, dados={"melhor": melhor, "razao": round(razao, 3), "metodo": "70%"})


# ------------------------------------------------------------------ turno

_parar = threading.Event()
_thread: threading.Thread | None = None


def _lembrar():
    while True:
        intervalo = float(plugin.configuracao("pausa_minutos", 120) or 120)
        if _parar.wait(max(1.0, intervalo) * SEGUNDOS_POR_MINUTO):
            return
        turno = banco.ler().get("turno")
        if not turno:
            return
        horas = (b.agora() - datetime.fromisoformat(turno["inicio"])).total_seconds() / 3600
        plugin.avisar(f"Você está no volante há {b.numero(max(horas, 0), 1)} horas. "
                      "Que tal uma pausa para descansar, beber água e esticar as pernas?")


def _iniciar_thread():
    global _thread
    if _thread and _thread.is_alive():
        return
    _parar.clear()
    _thread = threading.Thread(target=_lembrar, daemon=True, name="motorista-pausa")
    _thread.start()


@plugin.ferramenta(
    descricao=("Começa ou encerra o turno de trabalho do motorista/entregador, ou diz há quanto "
               "tempo está rodando. Durante o turno o Atlas lembra de fazer pausa de tempos em tempos."),
    parametros={"acao": {"type": "string", "enum": ["comecar", "encerrar", "status"]}},
    obrigatorios=["acao"], nivel="avisa")
def motorista_turno(acao: str) -> Resultado:
    agora = b.agora()
    intervalo = int(float(plugin.configuracao("pausa_minutos", 120) or 120))
    if acao == "comecar":
        with banco.mudar() as d:
            if d.get("turno"):
                return Resultado(True, "O turno já está rolando.")
            d["turno"] = {"inicio": agora.isoformat(timespec="minutes")}
        _iniciar_thread()
        plugin.mostrar(f"🚦 Turno começou às {agora.strftime('%H:%M')}")
        return Resultado(True, f"Turno começou. Vou lembrar de pausar a cada {intervalo} minutos. {AVISO_LEI}")
    turno = banco.ler().get("turno")
    if not turno:
        return Resultado(True if acao == "status" else False, "Nenhum turno aberto.")
    inicio = datetime.fromisoformat(turno["inicio"])
    minutos = max(0, int((agora - inicio).total_seconds() // 60))
    tempo = f"{minutos // 60}h{minutos % 60:02d}"
    if acao == "status":
        return Resultado(True, f"Você está rodando há {tempo}.")
    _parar.set()
    with banco.mudar() as d:
        d["turnos"].append({"inicio": turno["inicio"], "fim": agora.isoformat(timespec="minutes"),
                            "minutos": minutos})
        d["turno"] = None
        ganho = sum(g["valor"] for g in d["ganhos"] if turno["inicio"][:10] <= g["data"] <= agora.date().isoformat())
    msg = f"Turno encerrado: {tempo} rodando"
    if ganho:
        msg += f", {b.reais(ganho)} ganhos"
        if minutos:
            msg += f", {b.reais(ganho / (minutos / 60))} por hora"
    return Resultado(True, msg + ".", dados={"minutos": minutos, "ganho": ganho})


@plugin.ao_ligar
def _ligar():
    if banco.ler().get("turno"):
        _iniciar_thread()


@plugin.ao_desligar
def _desligar():
    _parar.set()


# ------------------------------------------------------------------ rota

@plugin.ferramenta(
    descricao=("Monta uma rota de carro no Google Maps com várias paradas (entregas) e abre no "
               "navegador. A última parada é o destino. Sem origem, começa de onde a pessoa está."),
    parametros={"paradas": {"type": "array", "items": {"type": "string"},
                            "description": "Endereços na ordem das entregas."},
                "origem": {"type": "string"}},
    obrigatorios=["paradas"])
def motorista_rota(paradas: list, origem: str = "") -> Resultado:
    paradas = [str(p).strip() for p in paradas or [] if str(p).strip()]
    if not paradas:
        return Resultado(False, "Diga pelo menos um endereço.")
    if len(paradas) > 10:
        return Resultado(False, "O Google Maps aceita até 9 paradas mais o destino. Divida em duas rotas.")
    q = {"api": "1", "destination": paradas[-1], "travelmode": "driving"}
    if origem.strip():
        q["origin"] = origem.strip()
    if len(paradas) > 1:
        q["waypoints"] = "|".join(paradas[:-1])
    url = "https://www.google.com/maps/dir/?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)
    aberto = webbrowser.open(url)
    n = len(paradas)
    msg = f"Rota com {n} {'parada' if n == 1 else 'paradas'} aberta no Google Maps." if aberto else \
        f"Não consegui abrir o navegador. O link é: {url}"
    return Resultado(True, msg, dados={"url": url})
