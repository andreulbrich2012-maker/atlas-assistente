"""O Haiku escolhe as notícias de quem usa o Atlas e escreve os resumos.

Duas chamadas curtas, sem ferramentas e sem histórico:
  1. escolher(): recebe as manchetes do dia (busca.buscar) e devolve as 3 de tecnologia mais
     importantes PARA A PESSOA (perfil e interesses dos ajustes) e, só se houver algo realmente
     importante, 1 da cidade dela;
  2. resumir(): com o texto das páginas escolhidas (busca.enriquecer), escreve para cada uma a
     manchete do cartão, UMA frase curta (falada quando o cartão aparece) e um resumo maior
     (falado quando a pessoa clica no cartão). O resumo sai do texto da notícia, não da imaginação.
Os gastos vão para gastos.json (onde = "notícias"). Sem API (sem internet, sem crédito), um
plano B simples escolhe por palavras-chave e usa a própria manchete como resumo.

preparar() junta tudo e guarda o resultado em ~/.atlas/noticias/ultimas.json: pedindo de novo
em menos de REUSO_S, os mesmos cartões voltam na hora, sem gastar nada.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

from config import ajustes
from hud.noticias import busca
from hud.noticias.busca import Noticia

log = logging.getLogger("atlas.noticias")

REUSO_S = 45 * 60            # pedindo de novo em menos disso: as mesmas notícias
VISTAS_S = 36 * 3600         # manchetes já mostradas não voltam por esse tempo
MAX_TEC, MAX_LOCAL = 70, 15  # candidatas mandadas ao Haiku

PEDIDO_ESCOLHER = """Você escolhe as notícias do dia para {quem}, que mora em {cidade}.{gostos}

Escolha as 3 notícias de TECNOLOGIA mais importantes para essa pessoa hoje: o que mudou de verdade
no mundo da tecnologia, com preferência para o que ela gosta. Nada de propaganda, promoção, lista de
compras, "como fazer", golpe repetido, fofoca ou notícia velha requentada. Não escolha duas
sobre o mesmo assunto.
Das notícias LOCAIS (de {cidade}), escolha uma SÓ se for realmente importante para quem mora
lá (por exemplo: alerta de tempo, falta de luz ou de água, obra que muda o trânsito, algo grande
que aconteceu na cidade, evento grande). Na dúvida, nenhuma.
{vistas}
Responda só com JSON, sem mais nada: {{"tecnologia": [n, n, n], "local": n ou null}}"""

PEDIDO_RESUMIR = """Você é o Atlas, o assistente de voz de {quem}. Para cada notícia abaixo, escreva
em português do Brasil, a partir SÓ do que está no texto (não invente nada):
- "manchete": a manchete para o cartão, clara e curta (até 80 letras), sem o nome do site;
- "curto": UMA frase curta (até 18 palavras) contando a notícia, para ser falada;
- "longo": um resumo de 3 a 5 frases faladas com o que importa e, se fizer sentido, por que
  isso interessa à pessoa.
"curto" e "longo" vão virar voz: frases naturais, sem listas, siglas soletradas, emojis ou
links; escreva números como se fala. Nada de "segundo a matéria" nem de comentar as regras.
Responda só com JSON, sem mais nada: [{{"n": número, "manchete": "...", "curto": "...", "longo": "..."}}]"""


def _quem() -> str:
    """Quem recebe as notícias, do perfil do configurador: "Ana (15 anos)" ou "a pessoa que usa o Atlas"."""
    try:
        from config import primeiro_uso
        p = primeiro_uso.perfil()
    except Exception:
        p = {}
    nome = (p.get("nome") or "").strip() if isinstance(p.get("nome"), str) else ""
    nome = nome or ajustes.nome_usuario()
    idade = p.get("idade")
    quem = nome or "a pessoa que usa o Atlas"
    if isinstance(idade, int) and idade > 0:
        quem += f" ({idade} anos)"
    return quem


def _gostos() -> str:
    interesses = [str(i) for i in getattr(ajustes, "NOTICIAS_INTERESSES", []) or [] if str(i).strip()]
    return f" Gosta de: {', '.join(interesses)}." if interesses else ""


# plano B (sem API): pontos por palavra na manchete. Termos gerais de tecnologia; os
# interesses da pessoa (ajustes.NOTICIAS_INTERESSES) valem mais (6 pontos cada)
INTERESSES = {"anthropic": 3, "claude": 3, "openai": 3, "chatgpt": 3, "gemini": 3, " ia ": 3,
              "inteligencia artificial": 3, "game": 2, "jogo": 2, "playstation": 2, "xbox": 2,
              "nintendo": 2, "steam": 2, "nvidia": 2, "placa de video": 2, "processador": 2,
              "celular": 1, "pc": 1, "hacker": 1}
RUINS = ("promocao", "desconto", "cupom", "lembrancinha", "oferta", "como ", "melhores ")

_trava = threading.Lock()


# ------------------------------------------------------------------ Haiku
def _cliente(cliente=None):
    if cliente is not None:
        return cliente
    import anthropic
    return anthropic.Anthropic(timeout=25, max_retries=1)


def _perguntar(cliente, sistema: str, conteudo: str, max_tokens: int) -> str:
    modelo = getattr(ajustes, "MODELO_CONVERSA", "claude-haiku-5-5")
    r = cliente.messages.create(model=modelo, max_tokens=max_tokens, thinking={"type": "disabled"},
                                system=sistema, messages=[{"role": "user", "content": conteudo}])
    if getattr(r, "usage", None) is not None:
        from gastos import contador
        contador.registrar_anthropic(r, modelo, "notícias")
    return "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")


def _json(texto: str):
    m = re.search(r"(\{.*\}|\[.*\])", texto or "", re.S)
    if not m:
        raise ValueError(f"sem JSON na resposta: {texto[:120]!r}")
    return json.loads(m.group(1))


def lista_para_haiku(candidatas: list[Noticia], agora: float | None = None) -> str:
    linhas = []
    for tipo, titulo in (("tecnologia", "TECNOLOGIA"), ("local", "LOCAIS")):
        itens = [(i, n) for i, n in enumerate(candidatas) if n.tipo == tipo]
        if not itens:
            continue
        linhas.append(f"{titulo}:")
        for i, n in itens:
            extra = f" — {n.descricao[:160]}" if n.descricao else ""
            quando = busca.idade_texto(n.quando, agora)
            linhas.append(f"{i}. [{n.fonte or '?'}{', ' + quando if quando else ''}] {n.titulo}{extra}")
    return "\n".join(linhas)


def escolher(candidatas: list[Noticia], cliente=None, vistas=()) -> list[Noticia]:
    """As escolhidas, na ordem: 3 de tecnologia e, talvez, 1 local no fim."""
    tec = [n for n in candidatas if n.tipo == "tecnologia"][:MAX_TEC]
    loc = [n for n in candidatas if n.tipo == "local"][:MAX_LOCAL]
    candidatas = tec + loc
    if not candidatas:
        return []
    texto_vistas = ""
    if vistas:
        texto_vistas = ("\nA pessoa já viu estas hoje (só repita se for muito mais importante que as "
                        "outras):\n" + "\n".join(f"- {v}" for v in list(vistas)[:12]) + "\n")
    sistema = PEDIDO_ESCOLHER.format(quem=_quem(), cidade=ajustes.NOTICIAS_LOCAL or "uma cidade não informada",
                                     gostos=_gostos(), vistas=texto_vistas)
    try:
        resposta = _json(_perguntar(_cliente(cliente), sistema, lista_para_haiku(candidatas), 80))
        ids = [int(i) for i in (resposta.get("tecnologia") or [])]
        escolhidas = []
        for i in ids:
            if 0 <= i < len(candidatas) and candidatas[i].tipo == "tecnologia" \
                    and candidatas[i] not in escolhidas:
                escolhidas.append(candidatas[i])
        escolhidas = escolhidas[:3]
        local = resposta.get("local")
        if isinstance(local, (int, str)) and str(local).strip().lstrip("-").isdigit():
            i = int(local)
            if 0 <= i < len(candidatas) and candidatas[i].tipo == "local":
                escolhidas.append(candidatas[i])
        if escolhidas:
            return escolhidas
        log.info("O Haiku não escolheu nada válido: %s", resposta)
    except Exception as e:      # noqa: BLE001 — sem API: plano B
        log.warning("Escolha das notícias pelo Haiku falhou (%s): plano B.", e)
    return escolher_simples(candidatas)


def _pontos(n: Noticia) -> float:
    t = f" {busca.normalizar(n.titulo)} "
    if any(r in t for r in RUINS):
        return -10
    pessoais = {busca.normalizar(str(i)) for i in getattr(ajustes, "NOTICIAS_INTERESSES", []) or []}
    pontos = sum(p for k, p in INTERESSES.items() if k in t)
    pontos += sum(6 for k in pessoais if k and k in t)
    return pontos + (n.quando / 1e10)


def escolher_simples(candidatas: list[Noticia]) -> list[Noticia]:
    tec = sorted((n for n in candidatas if n.tipo == "tecnologia"), key=_pontos, reverse=True)
    return tec[:3]          # local, só com o Haiku dizendo que é importante


def resumir(escolhidas: list[Noticia], cliente=None) -> list[Noticia]:
    """Preenche manchete, curto e longo de cada uma (plano B: a manchete e a descrição)."""
    if not escolhidas:
        return escolhidas
    blocos = []
    for i, n in enumerate(escolhidas):
        corpo = (n.texto or n.descricao or "")[:2000]
        blocos.append(f"### Notícia {i}\nFonte: {n.fonte}\nTítulo: {n.titulo}\n"
                      f"Descrição: {n.descricao[:300]}\nTexto: {corpo}")
    try:
        resposta = _json(_perguntar(_cliente(cliente), PEDIDO_RESUMIR.format(quem=_quem()), "\n\n".join(blocos), 1400))
        for item in resposta if isinstance(resposta, list) else []:
            try:
                n = escolhidas[int(item.get("n"))]
            except (TypeError, ValueError, IndexError):
                continue
            n.manchete = str(item.get("manchete") or "").strip()
            n.curto = str(item.get("curto") or "").strip()
            n.longo = str(item.get("longo") or "").strip()
    except Exception as e:      # noqa: BLE001
        log.warning("Resumo das notícias pelo Haiku falhou (%s): plano B.", e)
    for n in escolhidas:
        n.manchete = n.manchete or n.titulo
        n.curto = n.curto or n.titulo.rstrip(".") + "."
        if not n.longo:
            base = n.descricao or n.texto
            frases = re.split(r"(?<=[.!?])\s+", base)
            n.longo = " ".join(frases[:3]).strip() or n.curto
    return escolhidas


# ------------------------------------------------------------------ juntando tudo
def _arquivo():
    p = ajustes.DADOS / "noticias"
    p.mkdir(parents=True, exist_ok=True)
    return p / "ultimas.json"


def _ler_guardado() -> dict:
    try:
        return json.loads(_arquivo().read_text(encoding="utf-8"))
    except Exception:
        return {}


def guardadas(max_idade: float = REUSO_S) -> list[Noticia]:
    d = _ler_guardado()
    if time.time() - float(d.get("quando", 0)) > max_idade:
        return []
    return [Noticia.de_dict(x) for x in d.get("noticias", [])]


def _guardar(lista: list[Noticia]):
    d = _ler_guardado()
    agora = time.time()
    vistas = {t: q for t, q in (d.get("vistas") or {}).items() if agora - q < VISTAS_S}
    for n in lista:
        vistas[n.titulo] = agora
    d = {"quando": agora, "noticias": [n.para_dict() for n in lista], "vistas": vistas}
    try:
        _arquivo().write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:
        log.info("Não guardei as notícias: %s", e)


def preparar(cliente=None, sessao=None, buscar=None, enriquecer=None,
             reusar: bool = True) -> list[Noticia]:
    """Notícias prontas para os cartões (com foto e resumos). [] se não deu (sem internet)."""
    with _trava:                         # a chegada e a ferramenta não buscam duas vezes juntas
        if reusar:
            prontas = guardadas()
            if prontas:
                log.info("Notícias: reusando as de agora há pouco.")
                return prontas
        t0 = time.time()
        candidatas = (buscar or busca.buscar)(sessao)
        if not candidatas:
            return []
        vistas = list((_ler_guardado().get("vistas") or {}).keys())
        escolhidas = escolher(candidatas, cliente, vistas)
        (enriquecer or busca.enriquecer_todas)(escolhidas, sessao)
        resumir(escolhidas, cliente)
        _guardar(escolhidas)
        log.info("Notícias prontas em %.1f s: %s", time.time() - t0,
                 " | ".join(n.manchete for n in escolhidas))
        return escolhidas
