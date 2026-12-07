# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Jogos de voz (forca, adivinha, charadas, perguntas, par ou ímpar, sorteio, dados).

Tudo funciona sem internet e sem tela: a ilha só mostra o placar ou a forca. Um jogo por vez,
guardado em jogo.json na pasta de dados do plugin (continua depois de reiniciar).

Os dados vieram do antigo plugin de exemplo "dado" (mesmas ferramentas rolar_dado e
ultima_rolagem, mesma resposta). As palavras da forca e as perguntas vêm do Modo festa
(hud/miniapps/festa/jogos), para não ter duas listas para cuidar.
"""
import json
import random
import re
import unicodedata

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
_sorte = random.Random()

# ---------------------------------------------------------------- conteúdo

try:
    from hud.miniapps.festa.jogos.forca import PALAVRAS
except Exception:                                   # sem Qt: uma lista pequena basta
    PALAVRAS = {n: {"animal": ["gato", "girafa", "tartaruga"], "fruta": ["banana", "abacaxi"]}
                for n in ("facil", "medio", "dificil")}
try:
    from hud.miniapps.festa.jogos.quiz_perguntas import PERGUNTAS
except Exception:
    PERGUNTAS = [{"categoria": "geografia", "pergunta": "Qual é a capital do Brasil?",
                  "certa": "Brasília", "erradas": ["Rio de Janeiro", "São Paulo", "Salvador"]}]

# Charadas populares (folclore): (pergunta, resposta, outras respostas aceitas)
CHARADAS = [
    ("O que é, o que é: quanto mais se tira, maior fica?", "buraco", ()),
    ("O que é, o que é: tem dentes mas não morde?", "pente", ("serrote", "garfo")),
    ("O que é, o que é: anda com os pés na cabeça?", "piolho", ()),
    ("O que é, o que é: cai em pé e corre deitado?", "chuva", ()),
    ("O que é, o que é: tem pescoço mas não tem cabeça?", "garrafa", ()),
    ("O que é, o que é: quanto mais seca, mais molhada fica?", "toalha", ()),
    ("O que é, o que é: tem cauda, tem cabeça, mas não tem corpo?", "moeda", ()),
    ("O que é, o que é: passa diante do sol e não faz sombra?", "vento", ("ar",)),
    ("O que é, o que é: está no meio do começo e no começo do meio?", "letra m", ("m", "eme")),
    ("O que é, o que é: tem coroa mas não é rei, tem escamas mas não é peixe?", "abacaxi", ()),
    ("O que é, o que é: nasce grande e morre pequeno?", "lapis", ("vela",)),
    ("O que é, o que é: tem olhos mas não vê?", "agulha", ("batata",)),
    ("O que é, o que é: quanto mais quente, mais fresco é?", "pao", ()),
    ("O que é, o que é: sobe e desce mas não sai do lugar?", "escada", ("termometro",)),
    ("O que é, o que é: tem asa mas não voa, tem bico mas não bica?", "bule", ("chaleira",)),
    ("O que é, o que é: é feito para andar e não anda?", "rua", ("caminho", "estrada")),
    ("O que é, o que é: todo mundo tem, mas ninguém pode perder?", "sombra", ()),
    ("O que é, o que é: quanto mais rugas tem, mais novo é?", "pneu", ()),
    ("O que é, o que é: tem cama mas não dorme, tem boca mas não fala?", "rio", ()),
    ("O que é, o que é: quebra quando se fala o nome dele?", "silencio", ()),
    ("O que é, o que é: anda deitado e dorme em pé?", "pe", ("pes",)),
    ("O que é, o que é: tem chaves mas não abre porta nenhuma?", "teclado", ("piano",)),
    ("O que é, o que é: vive no ar e quando cai vira água?", "nuvem", ("granizo",)),
    ("O que é, o que é: é seu, mas os outros usam mais do que você?", "nome", ("seu nome",)),
    ("O que é, o que é: quanto mais cresce, menos se vê?", "escuridao", ("escuro",)),
    ("O que é, o que é: tem mãos mas não bate palma?", "relogio", ()),
]

NIVEIS = ("facil", "medio", "dificil")
ADIVINHA_ATE = {"facil": 50, "medio": 100, "dificil": 1000}
VIDAS_FORCA = {"facil": 8, "medio": 6, "dificil": 5}
JOGOS = ("forca", "adivinha", "charada", "pergunta")


def sem_acento(texto) -> str:
    t = unicodedata.normalize("NFD", str(texto or ""))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def _limpo(texto) -> str:
    t = " ".join(re.sub(r"[^a-z0-9 ]", " ", sem_acento(texto)).split())
    m = re.fullmatch(r"(?:(?:a|e|o) )?(?:letra )?([a-z])", t)
    if m:                                           # "a", "letra e", "é o": uma letra só
        return m.group(1)
    t = re.sub(r"\b(e|o|a|um|uma|os|as|eh|é|resposta|acho que|sera que)\b", " ", t)
    return " ".join(t.split())


def _nivel(nivel) -> str:
    n = sem_acento(nivel)
    for v in NIVEIS:
        if n.startswith(v[:3]):
            return v
    padrao = plugin.configuracao("nivel", "medio") if plugin.ligado else "medio"
    return padrao if padrao in NIVEIS else "medio"


# ---------------------------------------------------------------- estado

def _arquivo():
    return plugin.pasta / "jogo.json"


def _ler() -> dict:
    try:
        d = json.loads(_arquivo().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("jogo") in JOGOS else {}
    except Exception:
        return {}


def _gravar(estado: dict):
    if estado:
        _arquivo().write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    else:
        _arquivo().unlink(missing_ok=True)


def _amizade(jogo: str):
    try:
        from amizade import amizade                 # conta como "coisa feita junto"
        amizade.avisar("junto", detalhe=f"jogo de voz: {jogo}")
    except Exception:
        pass


# ---------------------------------------------------------------- dados e sorteios

@plugin.ferramenta(
    descricao="Rola dados. Use quando pedirem para jogar um dado, tirar a sorte ou rolar d20.",
    parametros={
        "quantidade": {"type": "integer", "minimum": 1, "maximum": 10,
                       "description": "quantos dados (padrão 1)"},
        "lados": {"type": "integer", "minimum": 2, "maximum": 100,
                  "description": "lados de cada dado (padrão 6)"},
    })
def rolar_dado(quantidade: int = 1, lados: int = 6) -> Resultado:
    quantidade, lados = max(1, min(int(quantidade), 10)), max(2, min(int(lados), 100))
    valores = [_sorte.randint(1, lados) for _ in range(quantidade)]
    total = sum(valores)
    (plugin.pasta / "ultima.json").write_text(
        json.dumps({"lados": lados, "valores": valores}), encoding="utf-8")
    plugin.mostrar("🎲 " + " + ".join(map(str, valores)) + (f" = {total}" if quantidade > 1 else ""))
    if quantidade == 1:
        return Resultado(True, f"Deu {total}.", dados={"valores": valores})
    return Resultado(True, f"Deu {', '.join(map(str, valores))}. Total {total}.",
                     dados={"valores": valores, "total": total})


@plugin.ferramenta(descricao="Diz qual foi a última rolagem de dado.")
def ultima_rolagem() -> Resultado:
    try:
        u = json.loads((plugin.pasta / "ultima.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return Resultado(False, "Ainda não rolei nenhum dado.")
    return Resultado(True, f"Foi {', '.join(map(str, u['valores']))} num dado de {u['lados']}.")


@plugin.ferramenta(descricao="Joga uma moeda: cara ou coroa.")
def cara_ou_coroa() -> Resultado:
    lado = _sorte.choice(("Cara", "Coroa"))
    plugin.mostrar(f"🪙 {lado}")
    return Resultado(True, f"Deu {lado.lower()}.", dados={"lado": lado.lower()})


@plugin.ferramenta(
    descricao="Sorteia: um nome ou coisa de uma lista (quem lava a louça, qual filme ver), ou "
              "números de um intervalo (de 1 a 100). Também tira a ordem de quem joga.",
    parametros={
        "opcoes": {"type": "array", "items": {"type": "string"},
                   "description": "as opções ditas; vazio = sorteia número"},
        "de": {"type": "integer", "description": "menor número (padrão 1)"},
        "ate": {"type": "integer", "description": "maior número (padrão 10)"},
        "quantos": {"type": "integer", "minimum": 1, "maximum": 20,
                    "description": "quantos sorteados (sem repetir)"},
        "ordem": {"type": "boolean", "description": "true = embaralha a lista toda (ordem de jogar)"},
    })
def sortear(opcoes: list = None, de: int = 1, ate: int = 10, quantos: int = 1,
            ordem: bool = False) -> Resultado:
    opcoes = [str(o).strip() for o in (opcoes or []) if str(o).strip()]
    quantos = max(1, min(int(quantos or 1), 20))
    if opcoes:
        if ordem:
            lista = opcoes[:]
            _sorte.shuffle(lista)
            plugin.mostrar("🎲 " + " → ".join(lista))
            return Resultado(True, "A ordem é: " + ", ".join(lista) + ".", dados={"ordem": lista})
        if len(opcoes) < 2:
            return Resultado(False, "Preciso de pelo menos duas opções para sortear.")
        escolhidos = _sorte.sample(opcoes, min(quantos, len(opcoes)))
    else:
        de, ate = int(de), int(ate)
        if de > ate:
            de, ate = ate, de
        if ate - de > 10_000_000:
            return Resultado(False, "Esse intervalo é grande demais.")
        escolhidos = [str(n) for n in sorted(_sorte.sample(range(de, ate + 1),
                                                            min(quantos, ate - de + 1)))]
    texto = ", ".join(escolhidos[:-1]) + " e " + escolhidos[-1] if len(escolhidos) > 1 else escolhidos[0]
    plugin.mostrar("🎉 " + texto)
    return Resultado(True, f"Saiu {texto}.", dados={"sorteados": escolhidos})


@plugin.ferramenta(
    descricao="Par ou ímpar com o usuário: ele escolhe par ou ímpar e diz quantos dedos pôs; "
              "o Atlas põe os dele na hora (sorteado) e diz quem ganhou.",
    parametros={"escolha": {"type": "string", "enum": ["par", "impar"]},
                "numero": {"type": "integer", "minimum": 0, "maximum": 10,
                           "description": "os dedos que o usuário pôs"}},
    obrigatorios=["escolha", "numero"])
def par_ou_impar(escolha: str, numero: int) -> Resultado:
    meu = _sorte.randint(0, 5)
    soma = int(numero) + meu
    deu = "par" if soma % 2 == 0 else "impar"
    ganhou = sem_acento(escolha).startswith(deu[:3])
    plugin.mostrar(f"✋ {numero} + {meu} = {soma}")
    falado = "par" if deu == "par" else "ímpar"
    return Resultado(True, f"Eu pus {meu}. Deu {soma}, {falado}. "
                           + ("Você ganhou!" if ganhou else "Ganhei!"),
                     dados={"atlas": meu, "soma": soma, "ganhou": ganhou})


# ---------------------------------------------------------------- jogos com rodadas

def _forca_tela(e: dict) -> str:
    palavra = e["palavra"]
    letras = set(e["letras"])
    return " ".join(c.upper() if (sem_acento(c) in letras or not c.isalpha()) else "_"
                    for c in palavra)


def _opcoes_faladas(opcoes: list) -> str:
    return ", ".join(opcoes[:-1]) + " ou " + opcoes[-1] + "?"


def _nova_pergunta(nivel: str) -> dict:
    p = _sorte.choice(PERGUNTAS)
    opcoes = [p["certa"]] + list(p["erradas"])[:3]
    if nivel == "facil":                            # fácil: só duas opções
        opcoes = [p["certa"], _sorte.choice(p["erradas"])]
    _sorte.shuffle(opcoes)
    return {"pergunta": p["pergunta"], "certa": p["certa"], "opcoes": opcoes}


@plugin.ferramenta(
    descricao="Começa um jogo de voz: 'forca' (o usuário chuta letras), 'adivinha' (o Atlas pensa "
              "num número e diz maior ou menor), 'charada' (o que é, o que é?) ou 'pergunta' "
              "(conhecimentos gerais com opções). Use quando pedirem para jogar algo só "
              "conversando. Para jogos com tela, use o modo festa.",
    parametros={"jogo": {"type": "string", "enum": list(JOGOS)},
                "nivel": {"type": "string", "enum": list(NIVEIS),
                          "description": "vazio = o nível das configurações"}},
    obrigatorios=["jogo"])
def comecar_jogo_de_voz(jogo: str, nivel: str = "") -> Resultado:
    jogo = sem_acento(jogo)
    if jogo not in JOGOS:
        return Resultado(False, "Esse jogo eu não tenho. Tenho forca, adivinha, charada e pergunta.")
    nivel = _nivel(nivel)
    e = {"jogo": jogo, "nivel": nivel, "pontos": 0, "rodadas": 0}
    if jogo == "forca":
        tema = _sorte.choice(sorted(PALAVRAS[nivel]))
        e.update(tema=tema, palavra=_sorte.choice(PALAVRAS[nivel][tema]), letras=[],
                 erradas=[], vidas=VIDAS_FORCA[nivel])
        n = sum(c.isalpha() for c in e["palavra"])
        plugin.mostrar(f"🔤 {_forca_tela(e)}  ❤️{e['vidas']}")
        fala = f"Pensei numa palavra de {n} letras. O tema é {tema}. Pode chutar uma letra."
    elif jogo == "adivinha":
        ate = ADIVINHA_ATE[nivel]
        e.update(numero=_sorte.randint(1, ate), ate=ate, tentativas=0)
        plugin.mostrar(f"🔢 1 a {ate}")
        fala = f"Pensei num número de 1 a {ate}. Chuta!"
    elif jogo == "charada":
        i = _sorte.randrange(len(CHARADAS))
        e.update(indice=i, chances=3)
        fala = CHARADAS[i][0]
    else:
        e.update(_nova_pergunta(nivel))
        fala = f"{e['pergunta']} {_opcoes_faladas(e['opcoes'])}"
    _gravar(e)
    return Resultado(True, fala, dados={"jogo": jogo, "nivel": nivel})


def _fim(e: dict, fala: str, ganhou: bool) -> Resultado:
    _gravar({})
    _amizade(e["jogo"])
    return Resultado(True, fala, dados={"fim": True, "ganhou": ganhou})


@plugin.ferramenta(
    descricao="Responde no jogo de voz que está rolando (forca, adivinha, charada ou pergunta): "
              "uma letra, uma palavra, um número ou a resposta. Use para o que o usuário disser "
              "enquanto um jogo de voz está aberto. 'dica' pede uma dica.",
    parametros={"resposta": {"type": "string", "description": "o que o usuário disse"}},
    obrigatorios=["resposta"])
def responder_jogo_de_voz(resposta: str) -> Resultado:
    e = _ler()
    if not e:
        return Resultado(False, "Não tem jogo de voz rolando. Quer começar um?")
    r = _limpo(resposta)
    jogo = e["jogo"]
    if jogo == "forca":
        return _responder_forca(e, r)
    if jogo == "adivinha":
        return _responder_adivinha(e, r)
    if jogo == "charada":
        return _responder_charada(e, r)
    return _responder_pergunta(e, r)


def _responder_forca(e: dict, r: str) -> Resultado:
    palavra = sem_acento(e["palavra"])
    letras_palavra = {c for c in palavra if c.isalpha()}
    if r.startswith("dica"):
        faltam = sorted(letras_palavra - set(e["letras"]))
        if len(faltam) <= 1 or e["vidas"] <= 1:
            return Resultado(True, "Agora não dá dica, falta pouco!")
        letra = _sorte.choice(faltam)
        e["letras"].append(letra)
        e["vidas"] -= 1
        _gravar(e)
        plugin.mostrar(f"🔤 {_forca_tela(e)}  ❤️{e['vidas']}")
        return Resultado(True, f"Te dei a letra {letra.upper()}, mas custou uma vida. {e['vidas']} vidas.")
    r = r.replace("letra ", "").strip()
    if len(r) == 1 and r.isalpha():
        if r in e["letras"] or r in e["erradas"]:
            return Resultado(True, f"A letra {r.upper()} já foi.")
        if r in letras_palavra:
            e["letras"].append(r)
        else:
            e["erradas"].append(r)
            e["vidas"] -= 1
    elif r.replace(" ", "") == palavra.replace(" ", ""):
        e["letras"] = sorted(letras_palavra)
    elif len(r) > 1:
        e["vidas"] -= 2 if e["nivel"] == "dificil" else 1
    else:
        return Resultado(False, "Fala uma letra ou a palavra inteira.")
    tela = _forca_tela(e)
    plugin.mostrar(f"🔤 {tela}  ❤️{max(e['vidas'], 0)}")
    if letras_palavra <= set(e["letras"]):
        return _fim(e, f"Acertou! Era {e['palavra']}.", True)
    if e["vidas"] <= 0:
        return _fim(e, f"Acabaram as vidas. Era {e['palavra']}.", False)
    _gravar(e)
    acertou = len(r) == 1 and r in letras_palavra
    return Resultado(True, ("Tem! " if acertou else "Não tem. ")
                     + f"Faltam {sum(1 for c in tela.split() if c == '_')} letras, {e['vidas']} vidas.",
                     dados={"tela": tela})


def _responder_adivinha(e: dict, r: str) -> Resultado:
    if r.startswith("dica"):
        n = e["numero"]
        return Resultado(True, "É par." if n % 2 == 0 else "É ímpar.")
    m = re.search(r"\d+", r)
    if not m:
        return Resultado(False, "Fala um número.")
    chute = int(m.group())
    e["tentativas"] += 1
    if chute == e["numero"]:
        return _fim(e, f"Acertou! Era {chute}, em {e['tentativas']} tentativas.", True)
    _gravar(e)
    dica = "maior" if e["numero"] > chute else "menor"
    plugin.mostrar(f"🔢 {chute}? É {dica}")
    return Resultado(True, f"É {dica} que {chute}.", dados={"dica": dica})


def _bate(r: str, certos) -> bool:
    for c in certos:
        c = _limpo(c)
        if c and (r == c or re.search(rf"\b{re.escape(c)}\b", r)):
            return True
    return False


def _responder_charada(e: dict, r: str) -> Resultado:
    pergunta, certa, outras = CHARADAS[e["indice"]]
    if r.startswith("dica"):
        return Resultado(True, f"Começa com {certa[0].upper()} e tem {len(certa.replace(' ', ''))} letras.")
    if _bate(r, (certa,) + tuple(outras)):
        return _fim(e, f"Isso! É {certa}.", True)
    e["chances"] -= 1
    if e["chances"] <= 0:
        return _fim(e, f"Não foi. A resposta é {certa}.", False)
    _gravar(e)
    return Resultado(True, f"Não é. Mais {e['chances']} chances.")


def _responder_pergunta(e: dict, r: str) -> Resultado:
    certa = e["certa"]
    if r.startswith("dica"):
        erradas = [o for o in e["opcoes"] if o != certa]
        if len(erradas) <= 1:
            return Resultado(True, "Agora são só duas, vai na intuição!")
        tira = _sorte.choice(erradas)
        e["opcoes"].remove(tira)
        _gravar(e)
        return Resultado(True, f"Não é {tira}. Sobrou: {_opcoes_faladas(e['opcoes'])}")
    letras = {"a": 0, "b": 1, "c": 2, "d": 3}
    escolhida = None
    if r in letras and letras[r] < len(e["opcoes"]):
        escolhida = e["opcoes"][letras[r]]
    else:
        for o in e["opcoes"]:
            if _bate(r, (o,)):
                escolhida = o
                break
    if escolhida is None:
        return Resultado(False, "Escolhe uma das opções: " + _opcoes_faladas(e["opcoes"]))
    e["rodadas"] += 1
    acertou = escolhida == certa
    e["pontos"] += int(acertou)
    inicio = "Certo!" if acertou else f"Não, é {certa}."
    if e["rodadas"] >= 5:
        return _fim(e, f"{inicio} Fim: você fez {e['pontos']} de 5.", e["pontos"] >= 3)
    e.update(_nova_pergunta(e["nivel"]))
    _gravar(e)
    plugin.mostrar(f"❓ {e['pontos']}/{e['rodadas']}")
    return Resultado(True, f"{inicio} Próxima: {e['pergunta']} {_opcoes_faladas(e['opcoes'])}",
                     dados={"acertou": acertou, "pontos": e["pontos"]})


@plugin.ferramenta(descricao="Desiste ou para o jogo de voz que está rolando e conta a resposta.")
def parar_jogo_de_voz() -> Resultado:
    e = _ler()
    if not e:
        return Resultado(False, "Não tem jogo de voz rolando.")
    _gravar({})
    resposta = {"forca": lambda: e["palavra"], "adivinha": lambda: str(e["numero"]),
                "charada": lambda: CHARADAS[e["indice"]][1], "pergunta": lambda: e["certa"]}
    return Resultado(True, f"Tudo bem. A resposta era {resposta[e['jogo']]()}.")
