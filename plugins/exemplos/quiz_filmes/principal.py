# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Quiz de filmes, séries e músicas (só com a voz e a ilha).

Só dicas escritas aqui, nada de áudio, trecho de letra ou fala copiada. Os filmes e músicas são os
mesmos do jogo "Qual é o filme?" do Modo festa (hud/miniapps/festa/jogos/filme.py); as séries e
os emojis estão aqui. Modos: "filme", "serie", "musica", "emoji" ou "misturado".
Pontos por rodada: acertou na 1ª dica = 4, na 2ª = 3... Placar e rodada ficam em quiz.json.
"""
import difflib
import json
import random
import re
import unicodedata

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
_sorte = random.Random()

try:
    from hud.miniapps.festa.jogos.filme import ITENS as _ITENS_FESTA
except Exception:                                    # sem Qt: alguns para não ficar vazio
    _ITENS_FESTA = [
        ("filme", "O Rei Leão", ["Animação de 1994", "Savana africana", "Um filhote perde o pai e foge",
                                 "Um leãozinho chamado Simba"]),
        ("musica", "Asa Branca", ["Clássico do baião", "Fala da seca no sertão",
                                  "Uma ave que vai embora", "Luiz Gonzaga"]),
    ]

SERIES = [
    ("Stranger Things", ["Série de 2016 que se passa nos anos 80", "Uma cidadezinha chamada Hawkins",
                         "Crianças de bicicleta e um mundo invertido", "Onze tem poderes"]),
    ("Chaves", ["Série mexicana que passa no Brasil há décadas", "Uma vila com seu Madruga",
                "Um menino que mora num barril", "Isso, isso, isso!"]),
    ("Os Simpsons", ["A série animada mais longa dos Estados Unidos", "Cidade de Springfield",
                     "Uma família amarela", "Homer, Marge, Bart e Lisa"]),
    ("Bob Esponja", ["Desenho que começou em 1999", "Fenda do Biquíni", "Trabalha no Siri Cascudo",
                     "Mora num abacaxi no fundo do mar"]),
    ("Friends", ["Comédia dos anos 90 em Nova York", "Um café chamado Central Perk",
                 "Seis amigos", "Ross, Rachel, Joey e Chandler"]),
    ("Naruto", ["Anime de ninjas", "A Vila da Folha", "Um menino com uma raposa de nove caudas",
                "Quer ser Hokage"]),
    ("Pokémon", ["Anime que começou em 1997", "Treinadores e insígnias de ginásio",
                 "Pokébola", "Ash e o Pikachu"]),
    ("Avatar: A Lenda de Aang", ["Desenho de 2005", "Quatro nações: água, terra, fogo e ar",
                                 "Um bisão voador chamado Appa", "O último dobrador de ar"]),
    ("Wandinha", ["Série de 2022", "Escola Nunca Mais", "Uma mão que anda sozinha, o Mãozinha",
                  "A filha da Família Addams"]),
    ("La Casa de Papel", ["Série espanhola", "Macacões vermelhos", "Máscaras de Salvador Dalí",
                          "O Professor planeja um assalto"]),
    ("One Piece", ["Anime de piratas que começou em 1999", "Chapéu de palha",
                   "Um corpo de borracha", "Luffy quer ser o Rei dos Piratas"]),
    ("Hora de Aventura", ["Desenho de 2010", "Terra de Ooo", "Um cachorro que estica",
                          "Finn e Jake"]),
    ("Dragon Ball", ["Anime dos anos 80", "Sete esferas que realizam um desejo",
                     "Um rabo de macaco e uma nuvem voadora", "Goku"]),
    ("The Office", ["Comédia gravada como documentário", "Uma empresa de papel em Scranton",
                    "Um chefe que se acha engraçado", "Michael Scott"]),
    ("Round 6", ["Série coreana de 2021", "Agasalhos verdes e números",
                 "Guardas de macacão rosa", "Batatinha frita 1, 2, 3"]),
]

EMOJIS = [
    ("O Rei Leão", "🦁👑🌅"), ("Titanic", "🚢🧊💔"), ("Frozen", "❄️👸⛄"),
    ("Jurassic Park", "🦖🏝️🧬"), ("Procurando Nemo", "🐠🔍🌊"), ("Harry Potter", "⚡🧙🦉"),
    ("O Senhor dos Anéis", "💍🌋🧝"), ("WALL-E", "🤖🌱❤️"), ("Up – Altas Aventuras", "🏠🎈👴"),
    ("Ratatouille", "🐀👨‍🍳🍲"), ("Toy Story", "🤠🚀🧸"), ("Carros", "🏎️⚡🏁"),
    ("Kung Fu Panda", "🐼🥋🥟"), ("Shrek", "🟢👹🏰"), ("Tubarão", "🦈🏖️😱"),
    ("E.T. – O Extraterrestre", "👽🚲🌕"), ("A Fantástica Fábrica de Chocolate", "🍫🏭🎫"),
    ("Homem-Aranha", "🕷️🧑🏙️"), ("Divertida Mente", "😀😢😡🧠"), ("Matrix", "💊🕶️💻"),
    ("Star Wars", "⚔️🌌🤖"), ("Os Incríveis", "🦸‍♂️👨‍👩‍👧‍👦🔥"), ("Moana", "🌊🛶🐔"),
    ("Pinóquio", "🤥👃🪵"), ("A Era do Gelo", "🦣🐿️🌰"),
]

# Outros jeitos de dizer o nome (sem acento, minúsculo)
APELIDOS = {
    "E.T. – O Extraterrestre": ["et"], "Up – Altas Aventuras": ["up"],
    "Harry Potter e a Pedra Filosofal": ["harry potter", "pedra filosofal"],
    "Coco: A Vida é uma Festa": ["coco", "viva"], "Os Vingadores": ["vingadores", "avengers"],
    "Avatar: A Lenda de Aang": ["avatar", "aang", "a lenda de aang"],
    "Mad Max: Estrada da Fúria": ["mad max"], "La Casa de Papel": ["casa de papel"],
    "Os Simpsons": ["simpsons"], "Homem-Aranha": ["homem aranha", "spider man", "spiderman"],
    "WALL-E": ["wall e", "wally"], "O Senhor dos Anéis": ["senhor dos aneis"],
    "Pokémon": ["pokemon"], "Round 6": ["round six", "squid game"],
    "A Fantástica Fábrica de Chocolate": ["fantastica fabrica de chocolate", "fabrica de chocolate"],
}
MODOS = ("filme", "serie", "musica", "emoji", "misturado")


def sem_acento(t) -> str:
    t = unicodedata.normalize("NFD", str(t or ""))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def _forma(t: str) -> str:
    t = re.sub(r"[^a-z0-9 ]", " ", sem_acento(t))
    t = re.sub(r"^(e |eh |acho que e |sera que e |seria )", "", " ".join(t.split()))
    t = re.sub(r"^(o|a|os|as|um|uma) ", "", t)
    return " ".join(t.split())


def acertou(resposta: str, titulo: str) -> bool:
    r = _forma(resposta)
    if not r:
        return False
    nomes = {_forma(titulo), _forma(titulo.split(":")[0]), _forma(titulo.split("–")[0])}
    nomes |= {_forma(a) for a in APELIDOS.get(titulo, [])}
    nomes.discard("")
    for n in nomes:
        if r == n or (len(n) >= 4 and re.search(rf"\b{re.escape(n)}\b", r)):
            return True
        if len(n) >= 5 and difflib.SequenceMatcher(None, r, n).ratio() >= 0.85:
            return True
    return False


def _banco(modo: str) -> list:
    """[(tipo, titulo, dicas)] do modo; emoji vira 1 "dica" (os emojis) + dicas faladas."""
    filmes = [(t, ti, d) for t, ti, d in _ITENS_FESTA if t == "filme"]
    musicas = [(t, ti, d) for t, ti, d in _ITENS_FESTA if t == "musica"]
    series = [("serie", ti, d) for ti, d in SERIES]
    emojis = [("emoji", ti, [e]) for ti, e in EMOJIS]
    return {"filme": filmes, "musica": musicas, "serie": series, "emoji": emojis}.get(
        modo, filmes + series + musicas + emojis)


# ---------------------------------------------------------------- estado

def _ler() -> dict:
    try:
        d = json.loads((plugin.pasta / "quiz.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("item") else {}
    except Exception:
        return {}


def _gravar(e: dict):
    arq = plugin.pasta / "quiz.json"
    if e:
        arq.write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
    else:
        arq.unlink(missing_ok=True)


NOME_TIPO = {"filme": "filme", "serie": "série", "musica": "música", "emoji": "filme"}


def _apresentar(e: dict) -> str:
    tipo, _titulo, dicas = e["item"]
    if tipo == "emoji":
        plugin.mostrar(f"🎬 {dicas[0]}")
        return "Olha a ilha: que filme é esse?"
    plugin.mostrar(f"🎬 Dica {e['dica'] + 1}: {dicas[e['dica']]}")
    return f"Que {NOME_TIPO[tipo]} é? Dica {e['dica'] + 1}: {dicas[e['dica']]}."


def _sortear(e: dict) -> bool:
    banco = [i for i in _banco(e["modo"]) if i[1] not in e["usados"]]
    if not banco:
        return False
    tipo, titulo, dicas = _sorte.choice(banco)
    e["item"] = [tipo, titulo, list(dicas)]
    e["dica"] = 0
    e["usados"].append(titulo)
    return True


def _proxima(e: dict, inicio: str) -> Resultado:
    if e["rodada"] >= e["rodadas"] or not _sortear(e):
        pontos, maximo = e["pontos"], e["rodada"] * 4      # as rodadas jogadas (o banco pode acabar antes)
        _gravar({})
        try:
            from amizade import amizade
            amizade.avisar("junto", detalhe="quiz de filmes")
        except Exception:
            pass
        plugin.mostrar(f"🏆 {pontos} pontos")
        return Resultado(True, f"{inicio} Fim do quiz: {pontos} pontos de {maximo}.",
                         dados={"fim": True, "pontos": pontos})
    e["rodada"] += 1
    _gravar(e)
    return Resultado(True, f"{inicio} Rodada {e['rodada']}. {_apresentar(e)}".strip(),
                     dados={"rodada": e["rodada"], "pontos": e["pontos"]})


# ---------------------------------------------------------------- ferramentas

@plugin.ferramenta(
    descricao="Começa um quiz por voz de adivinhar: 'filme', 'serie', 'musica' (pelas dicas), "
              "'emoji' (filme pelos emojis na ilha) ou 'misturado'.",
    parametros={"modo": {"type": "string", "enum": list(MODOS)},
                "rodadas": {"type": "integer", "minimum": 1, "maximum": 15,
                            "description": "vazio = configurações"}})
def comecar_quiz_filmes(modo: str = "misturado", rodadas: int = 0) -> Resultado:
    modo = sem_acento(modo or "misturado").replace("series", "serie")
    modo = modo if modo in MODOS else "misturado"
    rodadas = int(rodadas or plugin.configuracao("rodadas", 5) or 5)
    e = {"modo": modo, "rodadas": max(1, min(rodadas, 15)), "rodada": 0, "pontos": 0,
         "usados": [], "item": None, "dica": 0}
    return _proxima(e, "Valendo!")


@plugin.ferramenta(
    descricao="Responde no quiz de filmes e séries que está rolando: o nome que a pessoa chutou. "
              "Se ele pedir outra dica ou disser 'passa', use pedir_dica_quiz.",
    parametros={"resposta": {"type": "string"}}, obrigatorios=["resposta"])
def responder_quiz_filmes(resposta: str) -> Resultado:
    e = _ler()
    if not e:
        return Resultado(False, "Não tem quiz rolando. Quer começar um?")
    tipo, titulo, dicas = e["item"]
    if acertou(resposta, titulo):
        ganhou = max(1, 4 - e["dica"])
        e["pontos"] += ganhou
        return _proxima(e, f"Acertou, é {titulo}! Mais {ganhou}.")
    if e["dica"] + 1 < len(dicas):
        e["dica"] += 1
        _gravar(e)
        return Resultado(True, f"Não é. {_apresentar(e)}", dados={"dica": e["dica"]})
    return _proxima(e, f"Não. Era {titulo}.")


@plugin.ferramenta(
    descricao="No quiz de filmes e séries: dá a próxima dica, ou pula a rodada se a pessoa disser "
              "'passa' (pular=true).",
    parametros={"pular": {"type": "boolean"}})
def pedir_dica_quiz(pular: bool = False) -> Resultado:
    e = _ler()
    if not e:
        return Resultado(False, "Não tem quiz rolando.")
    tipo, titulo, dicas = e["item"]
    if pular or e["dica"] + 1 >= len(dicas):
        return _proxima(e, f"Era {titulo}.")
    e["dica"] += 1
    _gravar(e)
    return Resultado(True, _apresentar(e), dados={"dica": e["dica"]})


@plugin.ferramenta(descricao="Para o quiz de filmes e séries e diz o placar.")
def parar_quiz_filmes() -> Resultado:
    e = _ler()
    if not e:
        return Resultado(False, "Não tem quiz rolando.")
    _gravar({})
    return Resultado(True, f"Parei. Era {e['item'][1]}. Você fez {e['pontos']} pontos.")
