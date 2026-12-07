# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Mestre de RPG.

Quem narra é o próprio Haiku. Este plugin dá a ele o que uma conversa não guarda:
- dados com expressão de RPG ("2d6+3", "d20 com vantagem"), com crítico e falha crítica;
- fichas dos personagens (fichas.json na pasta de dados do plugin);
- a aventura em andamento (aventura.json): o mundo, onde parou e o que já aconteceu.
Enquanto há uma aventura aberta, um filtro de prompt lembra o Haiku do papel de mestre, do
estilo escolhido e de onde a história parou (curto, para não gastar).
"""
import json
import random
import re
import time
import unicodedata

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
_sorte = random.Random()

ESTILOS = {
    "fantasia": "fantasia medieval (magia, dragões, masmorras)",
    "ficcao": "ficção científica (naves, robôs, planetas)",
    "misterio": "mistério de detetive (pistas, suspeitos, cidade)",
    "terror_leve": "terror leve, sem nada pesado ou sangrento",
}
ATRIBUTOS = ("forca", "destreza", "inteligencia", "carisma")
_DADOS = re.compile(r"^(\d*)d(\d+)((?:[+-]\d+)*)$")
_MAX_NOTAS = 12


def sem_acento(t) -> str:
    t = unicodedata.normalize("NFD", str(t or ""))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def _chave(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", sem_acento(nome)).strip("_")[:40]


# ---------------------------------------------------------------- arquivos

def _ler(arquivo: str, padrao):
    try:
        return json.loads((plugin.pasta / arquivo).read_text(encoding="utf-8"))
    except Exception:
        return padrao


def _gravar(arquivo: str, dados):
    caminho = plugin.pasta / arquivo
    tmp = caminho.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(caminho)


def _fichas() -> dict:
    f = _ler("fichas.json", {})
    return f if isinstance(f, dict) else {}


def _aventura() -> dict:
    a = _ler("aventura.json", {})
    return a if isinstance(a, dict) and a.get("ativa") else {}


# ---------------------------------------------------------------- dados

def rolar_expressao(expressao: str, vantagem: str = "", sorte=None) -> dict:
    """'2d6+3', 'd20-1', '1d8+2+1'. vantagem: 'vantagem' / 'desvantagem' (só para 1d20)."""
    sorte = sorte or _sorte
    e = sem_acento(expressao).replace(" ", "").replace("mais", "+").replace("menos", "-")
    m = _DADOS.match(e)
    if not m:
        raise ValueError("expressão inválida")
    qtd, lados = int(m.group(1) or 1), int(m.group(2))
    if not (1 <= qtd <= 20 and 2 <= lados <= 100):
        raise ValueError("dados demais")
    mod = sum(int(x) for x in re.findall(r"[+-]\d+", m.group(3) or ""))
    valores = [sorte.randint(1, lados) for _ in range(qtd)]
    descartado = None
    vant = sem_acento(vantagem)
    if qtd == 1 and lados == 20 and vant.startswith(("vant", "desv")):
        outro = sorte.randint(1, 20)
        par = sorted([valores[0], outro])
        valores, descartado = ([par[1]], par[0]) if vant.startswith("vant") else ([par[0]], par[1])
    total = sum(valores) + mod
    critico = qtd == 1 and lados == 20 and valores[0] == 20
    falha = qtd == 1 and lados == 20 and valores[0] == 1
    return {"expressao": f"{qtd}d{lados}{mod:+d}" if mod else f"{qtd}d{lados}",
            "valores": valores, "modificador": mod, "total": total,
            "descartado": descartado, "critico": critico, "falha_critica": falha}


@plugin.ferramenta(
    descricao="Rola dados de RPG por expressão: 'd20', '2d6+3', '1d8-1', com vantagem ou "
              "desvantagem no d20. Pode somar o atributo de um personagem (força, destreza, "
              "inteligência, carisma). Use nos testes e ataques durante a aventura.",
    parametros={
        "expressao": {"type": "string", "description": "ex.: d20, 2d6+3"},
        "vantagem": {"type": "string", "enum": ["", "vantagem", "desvantagem"]},
        "personagem": {"type": "string", "description": "nome do personagem (opcional)"},
        "atributo": {"type": "string", "enum": ["", *ATRIBUTOS]},
        "motivo": {"type": "string", "description": "para que é a rolagem (ex.: ataque)"},
    },
    obrigatorios=["expressao"])
def rolar_rpg(expressao: str, vantagem: str = "", personagem: str = "", atributo: str = "",
              motivo: str = "") -> Resultado:
    extra = 0
    if personagem and atributo:
        ficha = _fichas().get(_chave(personagem))
        if ficha is None:
            return Resultado(False, f"Não achei a ficha de {personagem}.")
        extra = int(ficha.get("atributos", {}).get(sem_acento(atributo), 0))
    try:
        r = rolar_expressao(expressao + (f"{extra:+d}" if extra else ""), vantagem)
    except ValueError:
        return Resultado(False, "Não entendi os dados. Fala tipo d20 ou dois d6 mais três.")
    partes = " + ".join(map(str, r["valores"]))
    if r["modificador"]:
        partes += f" {r['modificador']:+d}".replace("+", "+ ").replace("-", "- ")
    plugin.mostrar(f"🎲 {r['expressao']}: {partes} = {r['total']}")
    fala = f"Deu {r['total']}"
    if r["critico"]:
        fala += ". Crítico!"
    elif r["falha_critica"]:
        fala += ". Falha crítica!"
    else:
        fala += "."
    if r["descartado"] is not None:
        fala += f" O outro dado deu {r['descartado']}."
    if motivo and _aventura():
        _anotar(f"Rolou {motivo}: {r['total']}")
    return Resultado(True, fala, dados=r)


# ---------------------------------------------------------------- fichas

def _texto_ficha(f: dict) -> str:
    attrs = f.get("atributos", {})
    pedacos = [f"{f['nome']}, {f.get('classe') or 'aventureiro'}", f"vida {f['vida']} de {f['vida_max']}"]
    if any(attrs.values()):
        nomes = {"forca": "força", "destreza": "destreza", "inteligencia": "inteligência",
                 "carisma": "carisma"}
        pedacos.append(", ".join(f"{nomes[k]} {v:+d}" for k, v in attrs.items() if v))
    if f.get("itens"):
        pedacos.append("itens: " + ", ".join(f["itens"][:8]))
    if f.get("nivel", 1) > 1 or f.get("xp"):
        pedacos.append(f"nível {f.get('nivel', 1)}, {f.get('xp', 0)} de experiência")
    return ". ".join(pedacos) + "."


@plugin.ferramenta(
    descricao="Cria (ou refaz) a ficha de um personagem de RPG: nome, classe (ex.: elfa "
              "arqueira), vida e atributos de -2 a +4. Sem atributos, o mestre sorteia.",
    parametros={
        "nome": {"type": "string"},
        "classe": {"type": "string", "description": "raça e classe, ex.: anão guerreiro"},
        "vida": {"type": "integer", "minimum": 1, "maximum": 200},
        "forca": {"type": "integer", "minimum": -2, "maximum": 4},
        "destreza": {"type": "integer", "minimum": -2, "maximum": 4},
        "inteligencia": {"type": "integer", "minimum": -2, "maximum": 4},
        "carisma": {"type": "integer", "minimum": -2, "maximum": 4},
        "itens": {"type": "array", "items": {"type": "string"}},
    },
    obrigatorios=["nome"])
def criar_ficha(nome: str, classe: str = "", vida: int = 0, itens: list = None,
                **atributos) -> Resultado:
    nome = " ".join(str(nome).split())[:30]
    chave = _chave(nome)
    if not chave:
        return Resultado(False, "Preciso de um nome para o personagem.")
    attrs = {}
    sorteou = not any(atributos.get(a) not in (None, "") for a in ATRIBUTOS)
    for a in ATRIBUTOS:
        v = atributos.get(a)
        attrs[a] = _sorte.choice((-1, 0, 1, 1, 2, 3)) if sorteou else max(-2, min(int(v or 0), 4))
    vida = int(vida) if vida else 10 + max(0, attrs["forca"]) * 2
    ficha = {"nome": nome, "classe": " ".join(str(classe).split())[:40], "vida": vida,
             "vida_max": vida, "atributos": attrs, "itens": [str(i)[:40] for i in (itens or [])][:20],
             "nivel": 1, "xp": 0, "criada": time.time()}
    fichas = _fichas()
    fichas[chave] = ficha
    _gravar("fichas.json", fichas)
    plugin.mostrar(f"📜 {nome}: ❤️{vida}")
    return Resultado(True, "Ficha pronta. " + _texto_ficha(ficha), dados=ficha)


@plugin.ferramenta(
    descricao="Lê a ficha de um personagem de RPG, ou lista todas as fichas se não disser o nome.",
    parametros={"nome": {"type": "string", "description": "vazio = todas"}})
def ver_ficha(nome: str = "") -> Resultado:
    fichas = _fichas()
    if not fichas:
        return Resultado(False, "Ainda não tem nenhuma ficha. Quer criar uma?")
    if not nome:
        return Resultado(True, "Fichas: " + ", ".join(f["nome"] for f in fichas.values()) + ".",
                         dados={"fichas": list(fichas.values())})
    f = fichas.get(_chave(nome))
    if f is None:
        return Resultado(False, f"Não achei a ficha de {nome}.")
    return Resultado(True, _texto_ficha(f), dados=f)


@plugin.ferramenta(
    descricao="Muda a ficha durante o jogo: dano ou cura na vida (número negativo = dano), "
              "ganhar ou perder item, ganhar experiência, mudar atributo.",
    parametros={
        "nome": {"type": "string"},
        "vida": {"type": "integer", "description": "quanto muda: -4 = levou 4 de dano"},
        "ganhou_item": {"type": "string"},
        "perdeu_item": {"type": "string"},
        "xp": {"type": "integer", "description": "experiência ganha"},
        "atributo": {"type": "string", "enum": ["", *ATRIBUTOS]},
        "valor_atributo": {"type": "integer", "minimum": -2, "maximum": 6},
    },
    obrigatorios=["nome"])
def mudar_ficha(nome: str, vida: int = 0, ganhou_item: str = "", perdeu_item: str = "",
                xp: int = 0, atributo: str = "", valor_atributo: int = None) -> Resultado:
    fichas = _fichas()
    chave = _chave(nome)
    f = fichas.get(chave)
    if f is None:
        return Resultado(False, f"Não achei a ficha de {nome}.")
    falas = []
    if vida:
        f["vida"] = max(0, min(f["vida"] + int(vida), f["vida_max"]))
        falas.append(f"vida {f['vida']} de {f['vida_max']}")
        if f["vida"] == 0:
            falas.append(f"{f['nome']} caiu")
    if ganhou_item:
        f.setdefault("itens", []).append(str(ganhou_item)[:40])
        falas.append(f"ganhou {ganhou_item}")
    if perdeu_item:
        alvo = sem_acento(perdeu_item)
        achado = next((i for i in f.get("itens", []) if sem_acento(i) == alvo), None) or \
            next((i for i in f.get("itens", []) if alvo in sem_acento(i)), None)
        if achado is None:
            falas.append(f"não tinha {perdeu_item}")
        else:
            f["itens"].remove(achado)
            falas.append(f"perdeu {achado}")
    if xp:
        f["xp"] = f.get("xp", 0) + int(xp)
        novo_nivel = 1 + f["xp"] // 100
        if novo_nivel > f.get("nivel", 1):
            f["nivel"] = novo_nivel
            f["vida_max"] += 3
            f["vida"] += 3
            falas.append(f"subiu para o nível {novo_nivel}")
        else:
            falas.append(f"{f['xp']} de experiência")
    if atributo and valor_atributo is not None:
        a = sem_acento(atributo)
        if a in ATRIBUTOS:
            f["atributos"][a] = int(valor_atributo)
            falas.append(f"{atributo} agora {int(valor_atributo):+d}")
    if not falas:
        return Resultado(False, "O que muda na ficha?")
    fichas[chave] = f
    _gravar("fichas.json", fichas)
    plugin.mostrar(f"📜 {f['nome']}: ❤️{f['vida']}/{f['vida_max']}")
    return Resultado(True, f"{f['nome']}: " + ", ".join(falas) + ".", dados=f)


@plugin.ferramenta(descricao="Apaga a ficha de um personagem de RPG (pergunta antes).",
                   parametros={"nome": {"type": "string"}}, obrigatorios=["nome"],
                   nivel="confirma")
def apagar_ficha(nome: str) -> Resultado:
    fichas = _fichas()
    f = fichas.pop(_chave(nome), None)
    if f is None:
        return Resultado(False, f"Não achei a ficha de {nome}.")
    _gravar("fichas.json", fichas)
    return Resultado(True, f"Apaguei a ficha de {f['nome']}.", verificado=True)


# ---------------------------------------------------------------- aventura

def _anotar(texto: str):
    a = _aventura()
    if not a:
        return
    a.setdefault("notas", []).append(str(texto)[:200])
    a["notas"] = a["notas"][-_MAX_NOTAS:]
    a["quando"] = time.time()
    _gravar("aventura.json", a)


@plugin.ferramenta(
    descricao="Começa uma aventura de RPG nova com o Atlas de mestre. Diga o tema se o usuário "
              "pedir um (senão vale o estilo das configurações). Depois disso, narre você mesmo, "
              "em poucas frases, e pergunte o que ele faz.",
    parametros={"tema": {"type": "string", "description": "ex.: resgatar um dragão bebê"},
                "estilo": {"type": "string", "enum": ["", *ESTILOS]}})
def comecar_aventura(tema: str = "", estilo: str = "") -> Resultado:
    estilo = estilo if estilo in ESTILOS else plugin.configuracao("estilo", "fantasia")
    estilo = estilo if estilo in ESTILOS else "fantasia"
    a = {"ativa": True, "estilo": estilo, "tema": str(tema)[:120], "notas": [],
         "comecou": time.time(), "quando": time.time()}
    _gravar("aventura.json", a)
    fichas = list(_fichas().values())
    plugin.mostrar("🐉 Aventura começando")
    msg = f"Aventura de {ESTILOS[estilo]} aberta."
    msg += (" Personagens: " + ", ".join(f["nome"] for f in fichas) + ".") if fichas else \
        " Ninguém tem ficha ainda: pergunte o nome e a classe do personagem."
    return Resultado(True, msg, dados={"estilo": estilo, "tema": a["tema"],
                                       "fichas": [f["nome"] for f in fichas]})


@plugin.ferramenta(
    descricao="Guarda onde a aventura de RPG parou (um resumo curto do que aconteceu). Use "
              "depois de cada cena importante e quando o usuário for parar de jogar.",
    parametros={"resumo": {"type": "string", "description": "uma ou duas frases"}},
    obrigatorios=["resumo"])
def anotar_aventura(resumo: str) -> Resultado:
    if not _aventura():
        return Resultado(False, "Não tem aventura aberta.")
    _anotar(resumo)
    return Resultado(True, "Anotado.")


@plugin.ferramenta(
    descricao="Continua a aventura de RPG que parou: devolve o estilo, o tema, as fichas e o "
              "que já aconteceu, para você retomar a narração de onde parou.")
def continuar_aventura() -> Resultado:
    a = _aventura()
    if not a:
        return Resultado(False, "Não tem aventura guardada. Quer começar uma?")
    notas = a.get("notas", [])
    fichas = list(_fichas().values())
    resumo = " ".join(notas[-4:]) if notas else "A aventura tinha acabado de começar."
    return Resultado(True, f"Onde paramos: {resumo}",
                     dados={"estilo": ESTILOS.get(a.get("estilo"), ""), "tema": a.get("tema", ""),
                            "notas": notas, "fichas": fichas})


@plugin.ferramenta(descricao="Encerra a aventura de RPG atual (as fichas continuam guardadas).",
                   parametros={"final": {"type": "string", "description": "como acabou (opcional)"}})
def encerrar_aventura(final: str = "") -> Resultado:
    a = _aventura()
    if not a:
        return Resultado(False, "Não tem aventura aberta.")
    a["ativa"] = False
    if final:
        a.setdefault("notas", []).append(str(final)[:200])
    historico = _ler("historico.json", [])
    historico = (historico if isinstance(historico, list) else [])[-19:] + [a]
    _gravar("historico.json", historico)
    (plugin.pasta / "aventura.json").unlink(missing_ok=True)
    try:
        from amizade import amizade
        amizade.avisar("junto", detalhe="aventura de RPG")
    except Exception:
        pass
    return Resultado(True, "Aventura encerrada. As fichas ficam guardadas para a próxima.")


@plugin.filtro("prompt")
def papel_de_mestre(texto: str) -> str:
    a = _aventura() if plugin.ligado else {}
    if not a:
        return texto
    tamanho = "2 ou 3 frases" if plugin.configuracao("tamanho", "curta") == "curta" else "até 5 frases"
    ultima = (a.get("notas") or [""])[-1]
    extra = (f"\n\n[RPG] Há uma aventura de {ESTILOS.get(a.get('estilo'), 'fantasia')} aberta"
             + (f" ({a['tema']})" if a.get("tema") else "") + ". Quando o usuário falar do jogo, "
             f"seja o mestre: narre em {tamanho}, termine perguntando o que ele faz, use "
             "rolar_rpg nos testes e mudar_ficha no dano, itens e experiência, e anotar_aventura "
             "nas cenas importantes. Nada violento demais."
             + (f" Última nota: {ultima}" if ultima else ""))
    return texto + extra
