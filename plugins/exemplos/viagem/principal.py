# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Viagem: mala, documentos, clima do destino, contagem e fuso.

Open-Meteo (grátis, sem chave): geocoding (dá o país e o fuso do lugar) e previsão (até 16
dias). A viagem fica em <dados>/viagem.json (uma viagem por vez). A lista da mala nasce do
clima e dos dias; documentos: os de sempre para o Brasil, RG no Mercosul, passaporte fora.
Não compra passagem nem reserva nada. Passagem barata: vigia o preço no Google Voos (uma
vez por dia, a página sem o Chrome) e as promoções do feed do Melhores Destinos, e avisa.
"""
from __future__ import annotations

import html
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

GEO = "https://geocoding-api.open-meteo.com/v1/search"
PREVISAO = "https://api.open-meteo.com/v1/forecast"
AQUI = "America/Sao_Paulo"
MERCOSUL_RG = {"AR", "UY", "PY", "CL", "BO", "PE", "CO", "EC", "VE"}
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


class SemInternet(Exception):
    pass


def pedir(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Atlas/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise SemInternet(str(e)) from e


def agora() -> datetime:
    return datetime.now(ZoneInfo(AQUI))


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def _falar(itens: list) -> str:
    itens = list(itens)
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


_trava = threading.Lock()


def _ler() -> dict:
    try:
        d = json.loads((plugin.pasta / "viagem.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _gravar(d: dict):
    arq = plugin.pasta / "viagem.json"
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def lugar(nome: str) -> dict | None:
    d = pedir(GEO + "?" + urllib.parse.urlencode({"name": nome.split(",")[0].strip(),
                                                    "count": 5, "language": "pt"}))
    res = (d or {}).get("results") or []
    if not res:
        return None
    extra = _normal(",".join(nome.split(",")[1:]))
    r = next((x for x in res if extra and (extra in _normal(x.get("admin1", "")) or
                                           extra in _normal(x.get("country", "")))), res[0])
    return {"nome": r["name"], "estado": r.get("admin1", ""), "pais": r.get("country", ""),
            "cc": r.get("country_code", ""), "tz": r.get("timezone", AQUI),
            "lat": r["latitude"], "lon": r["longitude"]}


def previsao(l: dict, inicio: date, fim: date) -> list:
    """[{dia, max, min, chuva}] dentro dos 16 dias que o Open-Meteo prevê; [] fora disso."""
    hoje = agora().date()
    inicio, fim = max(inicio, hoje), min(fim, hoje + timedelta(days=15))
    if fim < inicio:
        return []
    d = pedir(PREVISAO + "?" + urllib.parse.urlencode({
        "latitude": l["lat"], "longitude": l["lon"], "timezone": "auto",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "start_date": inicio.isoformat(), "end_date": fim.isoformat()}))
    dd = (d or {}).get("daily") or {}
    return [{"dia": t, "max": mx, "min": mn, "chuva": ch or 0}
            for t, mx, mn, ch in zip(dd.get("time", []), dd.get("temperature_2m_max", []),
                                     dd.get("temperature_2m_min", []),
                                     dd.get("precipitation_probability_max", []))
            if mx is not None and mn is not None]          # dia ainda sem previsão vem null


def _fuso(tz: str) -> tuple[float, str]:
    """(diferença em horas para o horário de Brasília, hora de lá agora)."""
    agora_ = agora()
    la = agora_.astimezone(ZoneInfo(tz))
    dif = (la.utcoffset() - agora_.utcoffset()).total_seconds() / 3600
    return dif, la.strftime("%H:%M")


def _dif_falada(dif: float) -> str:
    if dif == 0:
        return "mesmo horário daqui"
    horas = abs(dif)
    n = f"{int(horas)}" if horas == int(horas) else f"{horas:.1f}".replace(".", ",")
    plural = "hora" if horas == 1 else "horas"
    return f"{n} {plural} {'a mais' if dif > 0 else 'a menos'} que aqui"


# ------------------------------------------------------------------ listas
def montar_mala(dias: int, prev: list, internacional: bool, praia: bool) -> list:
    roupas = max(2, min(dias + 1, 8))
    itens = [f"{roupas} camisetas", f"{roupas} cuecas ou calcinhas", f"{roupas} pares de meia",
             "pijama", "escova e pasta de dente", "desodorante", "carregador do celular",
             "fone de ouvido", "remédios que você usa", "documento com foto"]
    frio = any(p["min"] is not None and p["min"] < 14 for p in prev)
    calor = any(p["max"] is not None and p["max"] > 26 for p in prev)
    chuva = any((p["chuva"] or 0) >= 50 for p in prev)
    if frio:
        itens += ["casaco", "blusa de frio", "calça comprida", "meia grossa"]
    if calor or praia:
        itens += ["protetor solar", "boné", "bermuda", "óculos de sol"]
    if praia:
        itens += ["roupa de banho", "chinelo", "toalha de praia"]
    if chuva:
        itens += ["guarda-chuva", "tênis extra"]
    if not prev:
        itens += ["uma blusa de frio (sem previsão ainda)"]
    if internacional:
        itens += ["adaptador de tomada", "cartão que funciona no exterior"]
    return itens


def documentos(cc: str, menor: bool) -> list:
    docs = []
    if cc == "BR":
        docs.append("RG ou CNH (no avião, documento original com foto)")
    elif cc in MERCOSUL_RG:
        docs += ["RG em bom estado (vale no Mercosul) ou passaporte", "seguro viagem"]
    else:
        docs += ["passaporte válido por mais 6 meses",
                 "visto, se o país pedir (confira no site do consulado)", "seguro viagem"]
    if menor:
        docs.append("autorização de viagem dos pais, se for sem eles (cartório)")
    return docs


# ------------------------------------------------------------------ ferramentas
@plugin.ferramenta(
    descricao="Prepara uma viagem: destino, data de ida (AAAA-MM-DD) e quantos dias. Monta a "
              "lista da mala pelo clima de lá, diz os documentos e o fuso. praia=true se for "
              "praia. Uma viagem por vez (a nova troca a anterior).",
    parametros={"destino": {"type": "string", "description": "Cidade (e estado/país se ajudar)."},
                "ida": {"type": "string", "description": "AAAA-MM-DD"},
                "dias": {"type": "integer", "minimum": 1, "maximum": 90},
                "praia": {"type": "boolean"}},
    obrigatorios=["destino", "ida", "dias"], nivel="avisa", tempo_maximo=20)
def preparar_viagem(destino: str, ida: str, dias: int, praia: bool = False) -> Resultado:
    try:
        dia_ida = date.fromisoformat(ida[:10])
    except ValueError:
        return Resultado(False, "Qual o dia da ida?")
    if dia_ida < agora().date():
        return Resultado(False, "Esse dia já passou. Qual o dia da ida?")
    if int(dias) < 1:
        return Resultado(False, "Quantos dias de viagem?")
    try:
        l = lugar(destino)
    except SemInternet:
        return Resultado(False, "Estou sem internet para achar o destino.")
    if not l:
        return Resultado(False, f"Não achei {destino}. Diga com o estado ou o país.")
    try:
        prev = previsao(l, dia_ida, dia_ida + timedelta(days=int(dias) - 1))
    except SemInternet:
        prev = []
    internacional = l["cc"] != "BR"
    mala = montar_mala(int(dias), prev, internacional, praia)
    docs = documentos(l["cc"], bool(plugin.configuracao("menor_de_idade", False)))
    with _trava:
        _gravar({"destino": l, "ida": dia_ida.isoformat(), "dias": int(dias), "praia": praia,
                 "mala": [{"item": i, "feito": False} for i in mala], "documentos": docs})
    falta = (dia_ida - agora().date()).days
    quando = "hoje" if falta == 0 else "amanhã" if falta == 1 else f"em {falta} dias"
    clima = _clima_curto(prev)
    fuso = ""
    if internacional:
        dif, _ = _fuso(l["tz"])
        fuso = f" Fuso: {_dif_falada(dif)}."
    return Resultado(True, f"Viagem para {l['nome']} {quando}, {dias} dias.{clima}{fuso} Montei "
                           f"a mala com {len(mala)} itens. Documentos: {_falar(docs)}.",
                     dados={"mala": mala, "documentos": docs}, verificado=True)


def _clima_curto(prev: list) -> str:
    if not prev:
        return " A previsão sai uns 15 dias antes."
    mx = max(p["max"] for p in prev)
    mn = min(p["min"] for p in prev)
    chuva = [p for p in prev if (p["chuva"] or 0) >= 50]
    txt = f" Lá vai fazer de {round(mn)} a {round(mx)} graus"
    return txt + (f", com chance de chuva em {len(chuva)} dia{'s' if len(chuva) > 1 else ''}."
                  if chuva else ".")


@plugin.ferramenta(
    descricao="A lista da mala da viagem: ver o que falta, marcar o que já pôs ('já pus o "
              "casaco'), adicionar ou tirar itens.",
    parametros={"acao": {"type": "string", "enum": ["ver", "marcar", "adicionar", "tirar"]},
                "itens": {"type": "array", "items": {"type": "string"}}},
    obrigatorios=["acao"], nivel="avisa", tempo_maximo=3)
def mala(acao: str, itens: list | None = None) -> Resultado:
    with _trava:
        d = _ler()
        if not d:
            return Resultado(False, "Não tem viagem preparada. Para onde e quando?")
        lista = d["mala"]
        if acao == "ver":
            faltam = [x["item"] for x in lista if not x["feito"]]
            if not faltam:
                return Resultado(True, "A mala está pronta!", verificado=True)
            return Resultado(True, f"Faltam {len(faltam)}: {_falar(faltam)}.", verificado=True)
        itens = [i.strip() for i in (itens or []) if i and i.strip()]
        if not itens:
            return Resultado(False, "Quais itens?")
        feitos, nao = [], []
        for i in itens:
            alvo = _normal(i)
            x = next((x for x in lista if alvo in _normal(x["item"])
                      or _normal(x["item"]) in alvo), None)
            if acao == "adicionar":
                if not x:
                    lista.append({"item": i, "feito": False})
                feitos.append(i)
            elif x is None:
                nao.append(i)
            elif acao == "marcar":
                x["feito"] = True
                feitos.append(x["item"])
            else:
                lista.remove(x)
                feitos.append(x["item"])
        _gravar(d)
        faltam = sum(1 for x in lista if not x["feito"])
    verbo = {"marcar": "Marquei", "adicionar": "Pus na lista", "tirar": "Tirei"}[acao]
    msg = f"{verbo}: {_falar(feitos)}." if feitos else ""
    if nao:
        msg += f" Não achei na lista: {_falar(nao)}."
    msg += " A mala está pronta!" if faltam == 0 else f" Faltam {faltam}."
    return Resultado(bool(feitos), msg.strip(), verificado=True)


@plugin.ferramenta(
    descricao="Como está a viagem preparada: quanto falta, documentos e o que falta na mala "
              "('quanto falta para a viagem?', 'quais documentos eu levo?').",
    tempo_maximo=3)
def ver_viagem() -> Resultado:
    d = _ler()
    if not d:
        return Resultado(True, "Não tem viagem preparada.", verificado=True)
    ida = date.fromisoformat(d["ida"])
    falta = (ida - agora().date()).days
    if falta < -d["dias"]:
        return Resultado(True, f"A viagem para {d['destino']['nome']} já passou. Como foi?",
                         verificado=True)
    quando = ("é hoje!" if falta == 0 else "é amanhã!" if falta == 1 else
              f"faltam {falta} dias ({DIAS[ida.weekday()]}, {ida:%d/%m})." if falta > 0 else
              "está acontecendo agora.")
    faltam = [x["item"] for x in d["mala"] if not x["feito"]]
    mala_txt = "mala pronta" if not faltam else f"faltam {len(faltam)} itens na mala"
    return Resultado(True, f"Viagem para {d['destino']['nome']}: {quando} Documentos: "
                           f"{_falar(d['documentos'])}; {mala_txt}.", verificado=True)


@plugin.ferramenta(
    descricao="Previsão do tempo no destino da viagem ou em outra cidade nos próximos dias "
              "('como vai estar o tempo em Salvador?'). Vazio = o destino da viagem preparada.",
    parametros={"cidade": {"type": "string"}}, tempo_maximo=15)
def clima_no_destino(cidade: str = "") -> Resultado:
    d = _ler()
    try:
        if cidade:
            l = lugar(cidade)
            inicio, fim = agora().date(), agora().date() + timedelta(days=4)
        elif d:
            l = d["destino"]
            inicio = date.fromisoformat(d["ida"])
            fim = inicio + timedelta(days=d["dias"] - 1)
        else:
            return Resultado(False, "De qual cidade?")
        if not l:
            return Resultado(False, f"Não achei {cidade}.")
        prev = previsao(l, inicio, fim)
    except SemInternet:
        return Resultado(False, "Estou sem internet para ver a previsão.")
    if not prev:
        return Resultado(True, f"Ainda não tem previsão para {l['nome']} nessas datas: ela sai "
                               "uns 15 dias antes.", verificado=True)
    partes = []
    for p in prev[:7]:
        dia = date.fromisoformat(p["dia"])
        chuva = f", {p['chuva']}% de chuva" if (p["chuva"] or 0) >= 30 else ""
        partes.append(f"{DIAS[dia.weekday()]} {round(p['min'])} a {round(p['max'])} graus{chuva}")
    return Resultado(True, f"{l['nome']}: " + "; ".join(partes) + ".", verificado=True)


@plugin.ferramenta(
    descricao="Que horas são numa cidade e a diferença de fuso para cá ('que horas são em "
              "Tóquio?', 'qual o fuso de Lisboa?').",
    parametros={"cidade": {"type": "string"}}, obrigatorios=["cidade"], tempo_maximo=10)
def fuso_horario(cidade: str) -> Resultado:
    try:
        l = lugar(cidade)
    except SemInternet:
        return Resultado(False, "Estou sem internet para achar a cidade.")
    if not l:
        return Resultado(False, f"Não achei {cidade}.")
    dif, hora = _fuso(l["tz"])
    return Resultado(True, f"Em {l['nome']} agora são {hora} ({_dif_falada(dif)}).",
                     verificado=True)


# ------------------------------------------------------------ passagem barata
# O preço vem do Google Voos (a página já chega com os voos, sem abrir o Chrome) e as promoções
# do feed grátis do Melhores Destinos. Uma olhada por vigia por dia, nunca de noite. Não compra.
VOOS = "https://www.google.com/travel/flights"
PROMOS = "https://www.melhoresdestinos.com.br/feed"
NAVEGADOR = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/140.0 Safari/537.36")
_parar = threading.Event()
_DURACAO = re.compile(r"^\d+ h( \d+ min)?$|^\d+ min$")
_PRECO = re.compile(r"^R\$\s?([\d.]+)$")
_NAO_CIA = re.compile(r"parada|escala|direto|\d", re.I)


def pagina(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": NAVEGADOR,
                                               "Accept-Language": "pt-BR,pt;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode("utf-8", "ignore")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SemInternet(str(e)) from e


def _pedacos(html_: str) -> list:
    html_ = re.sub(r"<script.*?</script>|<style.*?</style>", "", html_, flags=re.S)
    t = html.unescape(re.sub(r"<[^>]+>", "\n", html_)).replace("\xa0", " ")
    return [x.strip() for x in t.split("\n") if x.strip()]


def ler_voos(html_: str) -> list:
    """[{"preco", "cia"}] do mais barato ao mais caro (sem repetir)."""
    p = _pedacos(html_)
    voos = {}
    for i, x in enumerate(p):
        m = _PRECO.match(x)
        if not m:
            continue
        cia = ""
        for j in range(i - 1, max(0, i - 30), -1):
            if _DURACAO.match(p[j]) and j > 0 and not _NAO_CIA.search(p[j - 1]):
                cia = p[j - 1]
                break
        preco = int(m.group(1).replace(".", ""))
        if preco > 0 and cia:
            voos.setdefault((preco, cia), {"preco": preco, "cia": cia})
    return sorted(voos.values(), key=lambda v: v["preco"])


def url_voos(origem: str, destino: str, ida: str, volta: str = "") -> str:
    # a frase em inglês é a que o Google entende com ida e volta (a página vem em português)
    q = f"Flights from {origem} to {destino} on {ida}"
    q += f" through {volta}" if volta else " one way"
    return VOOS + "?" + urllib.parse.urlencode({"q": q, "curr": "BRL", "hl": "pt-BR",
                                                "gl": "BR"})


def menor_preco(origem: str, destino: str, ida: str, volta: str = "") -> dict | None:
    voos = ler_voos(pagina(url_voos(origem, destino, ida, volta)))
    return voos[0] if voos else None


def _reais(v: int) -> str:
    return "R$ " + f"{v:,}".replace(",", ".")


def _vigias() -> list:
    try:
        d = json.loads((plugin.pasta / "passagens.json").read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _gravar_vigias(v: list):
    arq = plugin.pasta / "passagens.json"
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def _origem(origem: str) -> str:
    o = (origem or plugin.configuracao("sair_de", "") or "").strip()
    if not o:
        o = str((plugin.usuario or {}).get("cidade") or "").strip()
    return o


def olhar(v: dict) -> str:
    """Olha o preço de uma vigia agora. Devolve o aviso (vazio se não tem o que avisar)."""
    voo = menor_preco(v["origem"], v["destino"], v["ida"], v.get("volta", ""))
    hoje = agora().date().isoformat()
    v["olhado"] = hoje
    if not voo:
        return ""
    preco = voo["preco"]
    antes = v.get("menor")
    v["atual"], v["cia"] = preco, voo["cia"]
    v.setdefault("historico", []).append([hoje, preco])
    v["historico"] = v["historico"][-60:]
    v["menor"] = min(preco, antes or preco)
    avisado = v.get("avisado")
    if avisado and preco >= avisado:
        return ""
    alvo = int(v.get("alvo") or 0)
    if alvo and preco <= alvo:
        motivo = f"abaixo dos {_reais(alvo)} que você queria"
    elif not alvo and antes and preco <= antes * 0.9:
        motivo = f"o mais barato desde que estou olhando (era {_reais(antes)})"
    else:
        return ""
    v["avisado"] = preco
    return f"Passagem para {v['destino']} baixou: {_reais(preco)} pela {voo['cia']}, {motivo}."


def promocoes(vistas: list) -> list:
    """Títulos novos do Melhores Destinos que falam de um destino vigiado ou dos sonhos."""
    alvos = {_normal(v["destino"]) for v in _vigias()}
    for d in str(plugin.configuracao("destinos_sonho", "") or "").split(","):
        if _normal(d):
            alvos.add(_normal(d))
    if not alvos:
        return []
    xml = pagina(PROMOS)
    novas = []
    for item in re.findall(r"<item>(.*?)</item>", xml, flags=re.S)[:30]:
        t = re.search(r"<title>(.*?)</title>", item, flags=re.S)
        link = re.search(r"<link>(.*?)</link>", item, flags=re.S)
        if not t:
            continue
        titulo = html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", t.group(1))).strip()
        chave = link.group(1).strip() if link else titulo
        if chave in vistas:
            continue
        vistas.append(chave)
        n = " " + _normal(titulo) + " "
        if any(" " + a + " " in n for a in alvos) and "R$" in titulo:
            novas.append(titulo)
    del vistas[:-200]
    return novas


def _noite() -> bool:
    h = agora().hour
    return h >= 22 or h < 8


def vigiar_uma_vez(estado: dict) -> list:
    """Uma rodada: cada vigia uma vez por dia e as promoções a cada 3 horas. Devolve os avisos."""
    if _noite():
        return []
    avisos = []
    hoje = agora().date().isoformat()
    with _trava:
        vigias = [v for v in _vigias() if v["ida"] >= hoje]
    olhadas = {}
    for v in vigias:                      # a rede fica fora da trava: a mala e as passagens não esperam
        if v.get("olhado") != hoje:
            try:
                a = olhar(v)
            except SemInternet:
                break
            olhadas[(_normal(v["destino"]), v["ida"])] = v
            if a:
                avisos.append(a)
    with _trava:                          # junta com o que mudou enquanto olhava (vigia nova ou parada)
        _gravar_vigias([olhadas.get((_normal(v["destino"]), v["ida"]), v)
                        for v in _vigias() if v["ida"] >= hoje])
    if plugin.configuracao("avisar_promocoes", True) and \
            time.time() - estado.get("promos", 0) > 3 * 3600:
        try:
            for titulo in promocoes(estado.setdefault("vistas", [])):
                avisos.append("Promoção: " + titulo)
            estado["promos"] = time.time()
        except SemInternet:
            pass
    return avisos


def _vigia():
    estado = {"vistas": []}
    if _parar.wait(60):
        return
    try:
        promocoes(estado["vistas"])          # o que já está no feed não é novidade
        estado["promos"] = time.time()
    except Exception:
        pass
    while not _parar.wait(5):
        try:
            for a in vigiar_uma_vez(estado):
                plugin.avisar(a)
        except Exception:
            pass
        if _parar.wait(1800):
            break


@plugin.ao_ligar
def _ligou():
    _parar.clear()
    threading.Thread(target=_vigia, daemon=True, name="viagem-passagens").start()


@plugin.ao_desligar
def _desligou():
    _parar.set()


@plugin.ferramenta(
    descricao="Vigia o preço de uma passagem de avião e avisa quando ficar barata ('me avisa "
              "quando a passagem pra Salvador em julho baixar'). ida/volta em AAAA-MM-DD (se "
              "a pessoa disse só o mês, use o dia 15). volta vazia = só ida. preco_maximo = o "
              "valor que a pessoa quer pagar (0 = avisa quando cair bem). origem vazia = a cidade "
              "de sempre. Olha uma vez por dia. Nunca compra.",
    parametros={"destino": {"type": "string"}, "ida": {"type": "string"},
                "volta": {"type": "string"}, "preco_maximo": {"type": "integer", "minimum": 0},
                "origem": {"type": "string"}},
    obrigatorios=["destino", "ida"], nivel="avisa", tempo_maximo=30)
def vigiar_passagem(destino: str, ida: str, volta: str = "", preco_maximo: int = 0,
                    origem: str = "") -> Resultado:
    try:
        dia = date.fromisoformat(ida[:10])
        volta = date.fromisoformat(volta[:10]).isoformat() if volta else ""
    except ValueError:
        return Resultado(False, "Qual o dia da ida?")
    if dia < agora().date():
        return Resultado(False, "Esse dia já passou.")
    de = _origem(origem)
    if not de:
        return Resultado(False, "De qual cidade você sai?")
    v = {"origem": de, "destino": destino.strip(), "ida": dia.isoformat(), "volta": volta,
         "alvo": int(preco_maximo or 0)}
    try:
        aviso = olhar(v)
    except SemInternet:
        return Resultado(False, "Estou sem internet para olhar o preço.")
    with _trava:
        vigias = [x for x in _vigias() if _normal(x["destino"]) != _normal(v["destino"])]
        vigias.append(v)
        _gravar_vigias(vigias)
    if not v.get("atual"):
        return Resultado(True, f"Não achei voo para {v['destino']} nesse dia agora, mas vou "
                               "olhar todo dia e te aviso.")
    agora_ = f"Agora está {_reais(v['atual'])} pela {v['cia']}."
    if aviso:
        return Resultado(True, f"{agora_} Já está abaixo do que você queria!", verificado=True)
    quando = f"ficar abaixo de {_reais(v['alvo'])}" if v["alvo"] else "baixar bem"
    return Resultado(True, f"{agora_} Vou olhar todo dia e te aviso quando {quando}.",
                     verificado=True)


@plugin.ferramenta(
    descricao="As passagens que o Atlas está vigiando: preço de agora e o menor que já viu. "
              "parar=destino para de vigiar essa.",
    parametros={"parar": {"type": "string"}}, tempo_maximo=5)
def passagens(parar: str = "") -> Resultado:
    with _trava:
        vigias = _vigias()
        if parar:
            resto = [v for v in vigias if _normal(parar) not in _normal(v["destino"])]
            if len(resto) == len(vigias):
                return Resultado(False, f"Não estou vigiando passagem para {parar}.")
            _gravar_vigias(resto)
            return Resultado(True, f"Parei de vigiar a passagem para {parar}.")
    if not vigias:
        return Resultado(True, "Não estou vigiando nenhuma passagem.")
    partes = []
    for v in vigias:
        d = date.fromisoformat(v["ida"])
        txt = f"{v['destino']} dia {d.day}/{d.month}"
        if v.get("atual"):
            txt += f": {_reais(v['atual'])}"
            if v.get("menor") and v["menor"] < v["atual"]:
                txt += f" (o menor foi {_reais(v['menor'])})"
        partes.append(txt)
    return Resultado(True, "Vigiando: " + "; ".join(partes) + ".", dados={"passagens": vigias})
