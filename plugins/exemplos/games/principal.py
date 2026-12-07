# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Games (Steam e Minecraft).

Fontes grátis:
- Steam: loja pública (store.steampowered.com/api: promoções e busca de preço em reais), sem
  conta. Amigos online usam a Web API da Steam: precisa do SteamID e de uma chave grátis que a
  pessoa cola em Configurar (fica em plugins_tokens.json, nunca no log).
- Minecraft: api.mcsrvstat.us (status de servidor Java) e o manifesto público da Mojang (versão).
Sem internet, responde com calma. Cache curto para não repetir a mesma consulta.
"""
import datetime as dt
import gzip
import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
AGENTE = "Mozilla/5.0 (X11; Linux x86_64) AtlasAssistente/1.0"
LOJA = "https://store.steampowered.com/api"
SEM_NET = "Não consegui falar com a {0} agora. Pode ser a internet."
_cache: dict = {}


def sem_acento(t) -> str:
    t = unicodedata.normalize("NFD", str(t or ""))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def baixar(url: str, tempo: float = 10.0) -> dict:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
    with urllib.request.urlopen(pedido, timeout=tempo) as r:
        corpo = r.read()
    if corpo[:2] == b"\x1f\x8b":
        corpo = gzip.decompress(corpo)
    return json.loads(corpo.decode("utf-8"))


def _pegar(url: str, validade: float = 600.0, chave_cache: str = "") -> dict:
    chave = chave_cache or url
    agora = time.time()
    velho = _cache.get(chave)
    if velho and agora - velho[0] < validade:
        return velho[1]
    try:
        dados = baixar(url)
    except Exception as e:
        raise OSError(type(e).__name__) from None       # sem a URL (pode ter a chave)
    _cache[chave] = (agora, dados)
    return dados


def reais(centavos) -> str:
    v = int(centavos or 0) / 100
    if v == 0:
        return "de graça"
    inteiro, cent = divmod(round(v * 100), 100)
    return f"{inteiro} reais" + (f" e {cent} centavos" if cent else "")


def _lista(itens) -> str:
    itens = list(itens)
    return ", ".join(itens[:-1]) + " e " + itens[-1] if len(itens) > 1 else "".join(itens)


# ---------------------------------------------------------------- Steam (loja)

@plugin.ferramenta(
    descricao="Promoções em destaque na Steam agora, com o desconto e o preço em reais. Pode "
              "limitar pelo preço máximo.",
    parametros={"preco_maximo": {"type": "number", "description": "em reais; vazio = configurações"}},
    tempo_maximo=20)
def promocoes_steam(preco_maximo: float = None) -> Resultado:
    try:
        dados = _pegar(f"{LOJA}/featuredcategories?cc=br&l=portuguese")
    except OSError:
        return Resultado(False, SEM_NET.format("Steam"))
    teto = preco_maximo if preco_maximo not in (None, "") else plugin.configuracao("preco_maximo", 0)
    teto = float(teto or 0)
    vistos, itens = set(), []
    for i in (dados.get("specials") or {}).get("items", []):
        if not i.get("discounted") or i.get("id") in vistos:
            continue
        if teto and int(i.get("final_price") or 0) > teto * 100:
            continue
        vistos.add(i.get("id"))
        itens.append(i)
    if not itens:
        return Resultado(True, "Não achei promoção" + (f" até {reais(teto * 100)}." if teto else "."),
                         dados={"promocoes": []})
    itens.sort(key=lambda i: -int(i.get("discount_percent") or 0))
    falas = [f"{i['name']} com {i['discount_percent']}% de desconto, {reais(i['final_price'])}"
             for i in itens[:4]]
    plugin.mostrar("🎮 " + " · ".join(f"{i['name']} -{i['discount_percent']}%" for i in itens[:3]))
    return Resultado(True, "Na Steam: " + "; ".join(falas) + ".",
                     dados={"promocoes": [{k: i.get(k) for k in ("id", "name", "discount_percent",
                                                                 "original_price", "final_price")}
                                          for i in itens]})


@plugin.ferramenta(
    descricao="Preço de um jogo na Steam em reais (e se está em promoção).",
    parametros={"jogo": {"type": "string"}}, obrigatorios=["jogo"], tempo_maximo=20)
def preco_steam(jogo: str) -> Resultado:
    termo = " ".join(str(jogo).split())[:80]
    if not termo:
        return Resultado(False, "Qual jogo?")
    url = f"{LOJA}/storesearch/?" + urllib.parse.urlencode({"term": termo, "l": "portuguese", "cc": "BR"})
    try:
        dados = _pegar(url)
    except OSError:
        return Resultado(False, SEM_NET.format("Steam"))
    itens = [i for i in dados.get("items", []) if i.get("type") == "app"]
    if not itens:
        return Resultado(False, f"Não achei {termo} na Steam.")
    alvo = sem_acento(termo)
    item = next((i for i in itens if sem_acento(i["name"]) == alvo), itens[0])
    preco = item.get("price") or {}
    if not preco:
        return Resultado(True, f"{item['name']} é de graça na Steam.", dados={"jogo": item})
    final, inicial = int(preco.get("final") or 0), int(preco.get("initial") or 0)
    fala = f"{item['name']} está {reais(final)}"
    if inicial > final:
        fala += f", em promoção: era {reais(inicial)}"
    plugin.mostrar(f"🎮 {item['name']}: R$ {final / 100:.2f}".replace(".", ","))
    return Resultado(True, fala + ".", dados={"jogo": item})


# ---------------------------------------------------------------- Steam (amigos)

ESTADOS = {1: "online", 2: "ocupado", 3: "ausente", 4: "dormindo", 5: "querendo trocar",
           6: "querendo jogar"}


@plugin.ferramenta(
    descricao="Quais amigos da Steam do usuário estão online agora e o que estão jogando. Precisa "
              "do SteamID e da chave da Web API em Configurar.",
    tempo_maximo=25)
def amigos_steam() -> Resultado:
    steam_id = re.sub(r"\D", "", str(plugin.configuracao("steam_id", "") or ""))
    chave = plugin.token("steam")
    if len(steam_id) != 17 or not chave:
        return Resultado(False, "Para ver os amigos, coloque seu SteamID e a chave da Steam em "
                                "Configurar, no plugin Games.")
    api = "https://api.steampowered.com/ISteamUser"
    try:
        amigos = _pegar(f"{api}/GetFriendList/v1/?key={chave}&steamid={steam_id}&relationship=friend",
                        validade=300, chave_cache=f"amigos:{steam_id}")
        ids = [a["steamid"] for a in (amigos.get("friendslist") or {}).get("friends", [])][:100]
        if not ids:
            return Resultado(True, "Não achei amigos. O perfil pode estar privado.")
        perfis = _pegar(f"{api}/GetPlayerSummaries/v2/?key={chave}&steamids={','.join(ids)}",
                        validade=60, chave_cache=f"perfis:{steam_id}")
    except OSError:
        return Resultado(False, "A Steam não respondeu. Confira a chave e se o perfil é público.")
    jogadores = (perfis.get("response") or {}).get("players", [])
    online = [p for p in jogadores if int(p.get("personastate") or 0) > 0]
    if not online:
        return Resultado(True, "Nenhum amigo online na Steam agora.", dados={"online": []})
    jogando = [p for p in online if p.get("gameextrainfo")]
    falas = [f"{p['personaname']} jogando {p['gameextrainfo']}" for p in jogando[:5]]
    so_online = [p["personaname"] for p in online if not p.get("gameextrainfo")]
    if so_online:
        falas.append(_lista(so_online[:5]) + (" online" if len(so_online) > 1 else " online"))
    return Resultado(True, f"{len(online)} online: " + "; ".join(falas) + ".",
                     dados={"online": [{"nome": p["personaname"], "jogo": p.get("gameextrainfo", ""),
                                        "estado": ESTADOS.get(int(p.get("personastate") or 0), "")}
                                       for p in online]})


# ---------------------------------------------------------------- Minecraft

_ENDERECO = re.compile(r"^[a-z0-9.-]{1,100}(:\d{1,5})?$")


@plugin.ferramenta(
    descricao="Diz se um servidor de Minecraft (Java) está ligado, quantos jogadores tem e a "
              "versão. Sem endereço = o servidor das configurações.",
    parametros={"endereco": {"type": "string", "description": "ex.: mc.hypixel.net"}},
    tempo_maximo=20)
def servidor_minecraft(endereco: str = "") -> Resultado:
    end = sem_acento(endereco or plugin.configuracao("servidor_minecraft", "") or "").replace(" ", "")
    end = re.sub(r"^\w+://", "", end).strip("/")
    if not end:
        return Resultado(False, "Qual o endereço do servidor? Dá para deixar salvo em Configurar.")
    if not _ENDERECO.match(end):
        return Resultado(False, "Esse endereço não parece de servidor de Minecraft.")
    try:
        d = _pegar(f"https://api.mcsrvstat.us/3/{urllib.parse.quote(end)}", validade=60)
    except OSError:
        return Resultado(False, SEM_NET.format("internet"))
    if not d.get("online"):
        plugin.mostrar(f"⛏️ {end}: desligado")
        return Resultado(True, f"O servidor {end} está desligado ou não respondeu.",
                         dados={"online": False})
    jog = d.get("players") or {}
    versao = d.get("version") or (d.get("protocol") or {}).get("name") or ""
    versao = re.sub(r"(?i)^requires mc\s*", "", versao)
    plugin.mostrar(f"⛏️ {end}: {jog.get('online', 0)}/{jog.get('max', 0)}")
    fala = f"O servidor está ligado, com {jog.get('online', 0)} jogadores de {jog.get('max', 0)}"
    return Resultado(True, fala + (f", versão {versao}." if versao else "."),
                     dados={"online": True, "jogadores": jog.get("online", 0),
                            "maximo": jog.get("max", 0), "versao": versao})


@plugin.ferramenta(descricao="Qual é a versão mais nova do Minecraft Java (e o snapshot de teste).",
                   tempo_maximo=20)
def versao_minecraft() -> Resultado:
    try:
        d = _pegar("https://launchermeta.mojang.com/mc/game/version_manifest_v2.json", validade=3600)
    except OSError:
        return Resultado(False, SEM_NET.format("Mojang"))
    ultima = (d.get("latest") or {}).get("release")
    snap = (d.get("latest") or {}).get("snapshot")
    if not ultima:
        return Resultado(False, "Não achei a versão do Minecraft.")
    info = next((v for v in d.get("versions", []) if v.get("id") == ultima), {})
    quando = ""
    if info.get("releaseTime"):
        data = dt.datetime.fromisoformat(info["releaseTime"]).date()
        quando = f", saiu em {data.day}/{data.month}/{data.year}"
    fala = f"A versão mais nova do Minecraft Java é a {ultima}{quando}."
    if snap and snap != ultima:
        fala += f" O snapshot de teste é o {snap}."
    return Resultado(True, fala, dados={"release": ultima, "snapshot": snap})
