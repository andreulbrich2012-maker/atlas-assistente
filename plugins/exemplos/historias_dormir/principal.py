# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Histórias para dormir (desligado por padrão).

A ferramenta sorteia os ingredientes (personagem, lugar, objeto, missão calma, final) sem
repetir as últimas combinações, junta o nome, a idade e os favoritos da criança e devolve ao
Haiku o roteiro com as regras de uma história de ninar (frases curtas, nada de susto, termina
com o personagem dormindo). Também monta, sem internet e sem IA, uma versão pronta da
história com os mesmos ingredientes: serve de base para modelos menores.

Voz calma: enquanto o "modo história" dura (20 min), um filtro de prompt pede ao Haiku frases
curtas, tranquilas e pausadas. A velocidade da voz em si é do núcleo (o SDK ainda não deixa um
plugin mudar a voz).
"""
from __future__ import annotations

import json
import random
import threading
import unicodedata
from datetime import datetime, timedelta

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

PERSONAGENS = [
    "um coelho chamado Pipoca", "uma tartaruga astronauta chamada Lúcia",
    "um dragãozinho que soltava bolhas de sabão", "uma coruja que colecionava estrelas",
    "um ursinho que morava num farol", "uma raposa que tocava flauta",
    "um robô jardineiro chamado Parafuso", "uma baleia que cantava canções de ninar",
    "um gatinho que sabia ler mapas", "uma joaninha muito curiosa",
    "um dinossauro gentil chamado Bento", "uma nuvem que queria conhecer o mar",
    "um pinguim que adorava chocolate quente", "uma girafa que via o mundo lá do alto",
    "um vaga-lume tímido chamado Lume", "uma ovelha que contava pessoas para dormir",
]
LUGARES = [
    "uma floresta de árvores que brilhavam de leve", "uma ilha feita de travesseiros",
    "um vilarejo em cima das nuvens", "o fundo do mar, onde as conchas cantam",
    "uma biblioteca escondida dentro de uma árvore", "uma montanha de neve macia",
    "um jardim onde as flores fecham ao anoitecer", "a Lua, numa casinha redonda",
    "um barco que navegava num rio de estrelas", "uma cidade de casinhas coloridas",
    "um campo de girassóis", "uma caverna cheia de cristais que brilham",
]
OBJETOS = [
    "um cobertor que esquentava na medida certa", "uma lanterna com luz de vela",
    "um mapa que se desenhava sozinho", "uma concha que guardava o barulho do mar",
    "uma caixinha de música", "um balão que levava para qualquer lugar",
    "um guarda-chuva que segurava o vento", "uma chave dourada bem pequenininha",
    "um caderno que guardava sonhos", "um pote de mel que nunca acabava",
]
MISSOES = [
    "ajudar uma estrelinha a voltar para o céu", "achar o travesseiro mais macio do mundo",
    "levar um bilhete de boa noite para a Lua", "ensinar um passarinho a assobiar baixinho",
    "plantar uma semente de sonho", "devolver uma melodia perdida para o vento",
    "arrumar a casa de um amigo antes da chuva", "encontrar a cor que faltava no pôr do sol",
    "ajudar um amigo a não ter medo do escuro", "acender as luzes do caminho dos vaga-lumes",
]
FINAIS = [
    "voltou para casa devagar, bocejou bem grande e dormiu sorrindo",
    "deitou embaixo das estrelas, fechou os olhos e sonhou com o dia seguinte",
    "se enrolou no cobertor quentinho e dormiu ouvindo a chuva fina",
    "deu boa noite a cada amigo, um por um, e adormeceu bem tranquilo",
]
TEMAS = {  # tema pedido -> personagem que combina
    "dinossauro": "um dinossauro gentil chamado Bento", "dragao": "um dragãozinho que soltava bolhas de sabão",
    "espaco": "uma tartaruga astronauta chamada Lúcia", "mar": "uma baleia que cantava canções de ninar",
    "robo": "um robô jardineiro chamado Parafuso", "gato": "um gatinho que sabia ler mapas",
    "coelho": "um coelho chamado Pipoca", "urso": "um ursinho que morava num farol",
}
MODO_MIN = 20
MEMORIA = 12                      # não repete nenhum ingrediente das últimas N histórias

_trava = threading.Lock()
_modo_ate: dict = {"t": None}


def _agora() -> datetime:
    return datetime.now()


def _simples(texto) -> str:
    sem = unicodedata.normalize("NFKD", str(texto or "").lower())
    return " ".join("".join(c for c in sem if not unicodedata.combining(c)).split())


def _ler() -> list:
    try:
        with open(plugin.pasta / "historias.json", encoding="utf-8") as f:
            dado = json.load(f)
        return dado if isinstance(dado, list) else []
    except Exception:
        return []


def _gravar(lista: list) -> None:
    destino = plugin.pasta / "historias.json"
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(lista[-50:], ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(destino)


def _nome() -> str:
    return (plugin.configuracao("nome_crianca", "") or plugin.usuario.get("nome", "")).strip()


def _sortear(opcoes: list, usados: set, sorte: random.Random) -> str:
    livres = [o for o in opcoes if o not in usados] or opcoes
    return sorte.choice(livres)


def ingredientes(tema: str = "", personagem: str = "", sorte: random.Random | None = None) -> dict:
    sorte = sorte or random.Random()
    velhas = _ler()[-MEMORIA:]
    usados = {v for h in velhas for v in h.get("ingredientes", {}).values()}
    escolhido = (personagem or "").strip()
    if not escolhido:
        chave = next((k for k in TEMAS if k in _simples(tema)), "")
        escolhido = TEMAS[chave] if chave else _sortear(PERSONAGENS, usados, sorte)
    return {"personagem": escolhido, "lugar": _sortear(LUGARES, usados, sorte),
            "objeto": _sortear(OBJETOS, usados, sorte), "missao": _sortear(MISSOES, usados, sorte),
            "final": _sortear(FINAIS, usados, sorte)}


def historia_pronta(ing: dict, nome: str = "") -> str:
    """Uma versão simples, sem IA, com os mesmos ingredientes."""
    p = ing["personagem"]
    quem = p[0].upper() + p[1:]
    dele = "dela" if p.lower().startswith(("uma ", "a ")) else "dele"
    amigo = f" O melhor amigo {dele} era {nome}, que sempre aparecia na hora certa." if nome else ""
    return (f"Era uma vez {p}, que morava em {ing['lugar']}.{amigo} "
            f"Numa noite bem calma, chegou um pedido especial: {ing['missao']}. "
            f"Para isso, levou {ing['objeto']}. O caminho era tranquilo, com um ventinho fresco "
            f"e o céu cheio de pontinhos de luz. Passo a passo, sem pressa, a missão foi "
            f"cumprida, e todo mundo ficou feliz. "
            f"{quem} {ing['final']}. Boa noite{', ' + nome if nome else ''}.")


def _regras(idade: int, tamanho: str, nome: str, favoritos: str) -> str:
    palavras = 120 if tamanho == "curta" else 280
    regras = [f"Conte AGORA, inteira, uma história para dormir de umas {palavras} palavras.",
              "Voz calma: frases curtas, ritmo lento, repetições suaves, nada de susto, briga, "
              "monstro ou perigo; o problema é pequeno e se resolve com gentileza.",
              f"Palavras para uma criança de {idade} anos.",
              "Termine com o personagem dormindo e um boa noite baixinho. Não faça pergunta no fim."]
    if nome:
        regras.append(f"A criança se chama {nome}: ela pode aparecer como amiga do personagem.")
    if favoritos:
        regras.append(f"Ela gosta de: {favoritos}. Use um desses detalhes.")
    return " ".join(regras)


# ---------- ferramentas ----------

@plugin.ferramenta(
    descricao="Conta uma história para dormir inventada na hora (calma, sem sustos, com o nome da "
              "criança). Use para 'conta uma história', 'história para dormir', 'história de "
              "dinossauro'. Depois de chamar, conte a história inteira.",
    parametros={"tema": {"type": "string", "description": "Ex.: dinossauro, espaço, mar"},
                "personagem": {"type": "string", "description": "Se a criança escolheu um (ex.: 'a gata Mel')"},
                "tamanho": {"type": "string", "enum": ["curta", "media"]}})
def contar_historia_para_dormir(tema: str = "", personagem: str = "", tamanho: str = "") -> Resultado:
    nome = _nome()
    idade = int(plugin.configuracao("idade", 6) or 6)
    tamanho = tamanho if tamanho in ("curta", "media") else plugin.configuracao("tamanho", "media")
    favoritos = str(plugin.configuracao("favoritos", "") or "")
    ing = ingredientes(tema, personagem)
    if tema and not any(k in _simples(tema) for k in TEMAS):
        ing["tema"] = str(tema)[:60]
    with _trava:
        lista = _ler()
        lista.append({"quando": _agora().isoformat(timespec="minutes"), "ingredientes": ing,
                      "capitulo": 1})
        _gravar(lista)
        _modo_ate["t"] = _agora() + timedelta(minutes=MODO_MIN)
    plugin.mostrar("🌙 Hora da história")
    roteiro = "; ".join(f"{k}: {v}" for k, v in ing.items())
    return Resultado(True, f"Roteiro — {roteiro}. {_regras(idade, tamanho, nome, favoritos)}",
                     dados={"base_sem_ia": historia_pronta(ing, nome)})


@plugin.ferramenta(
    descricao="Continua a última história para dormir (o próximo capítulo, com os mesmos "
              "personagens). Use para 'continua a história de ontem'. Depois de chamar, conte.",
    parametros={})
def continuar_historia() -> Resultado:
    with _trava:
        lista = _ler()
        if not lista:
            return Resultado(False, "Ainda não contei nenhuma história. Quer uma nova?")
        ultima = lista[-1]
        ing = dict(ultima["ingredientes"])
        sorte = random.Random()
        ing["missao"] = _sortear([m for m in MISSOES if m != ing.get("missao")], set(), sorte)
        ing["final"] = _sortear(FINAIS, {ing.get("final")}, sorte)
        capitulo = int(ultima.get("capitulo", 1)) + 1
        lista.append({"quando": _agora().isoformat(timespec="minutes"), "ingredientes": ing,
                      "capitulo": capitulo})
        _gravar(lista)
        _modo_ate["t"] = _agora() + timedelta(minutes=MODO_MIN)
    nome = _nome()
    regras = _regras(int(plugin.configuracao("idade", 6) or 6),
                     plugin.configuracao("tamanho", "media"), nome,
                     str(plugin.configuracao("favoritos", "") or ""))
    return Resultado(True, f"Capítulo {capitulo}, com os mesmos personagens. Comece lembrando em "
                           f"uma frase o que aconteceu antes ({ultima['ingredientes']['missao']}). "
                           f"Nova missão: {ing['missao']}. Final: {ing['final']}. {regras}",
                     dados={"base_sem_ia": historia_pronta(ing, nome)})


# ---------- voz calma ----------

def modo_historia() -> bool:
    return bool(_modo_ate["t"] and _agora() < _modo_ate["t"])


@plugin.filtro("prompt")
def _calma(texto: str) -> str:
    if not modo_historia():
        return texto
    return (texto + "\n\nModo história para dormir: fale baixinho e devagar, com frases curtas e "
            "pausas (use vírgulas e reticências). Nada de exclamações, piadas agitadas ou "
            "perguntas longas. Se a criança disser boa noite, responda só 'Boa noite, durma bem.'")


@plugin.ao_ligar
def _ligar():
    _modo_ate["t"] = None
