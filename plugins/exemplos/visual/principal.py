# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Visual do bonequinho (acessórios e nome do assistente).

- Acessórios: os mesmos da central da ilha (hud/miniapps/mapinha/acessorios.py), liberados
  pela amizade. A escolha fica no mesmo lugar que a central usa (preferencias.json, chave
  "acessorio"), então a tela e a voz nunca discordam. Vale a partir da próxima vez que o
  bonequinho aparecer.
- Nome: juntou o antigo exemplo "nome_assistente". Troca "Atlas" pelo nome escolhido no prompt do
  Haiku e nos textos. Vazio = Atlas (nada muda). O nome dito por voz vai para a configuração do
  plugin, para aparecer no app. A palavra de ativação não muda (depende de um modelo treinado).
"""
import re

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
_ATLAS = re.compile(r"\bAtlas\b")
_nome_falado = None              # nome dito por voz, até o app confirmar a configuração


# ---------------------------------------------------------------- nome

def nome_atual() -> str:
    if not plugin.ligado:
        return "Atlas"
    nome = _nome_falado if _nome_falado is not None else plugin.configuracao("nome", "")
    return nome.strip() if isinstance(nome, str) and nome.strip() else "Atlas"


def trocar(texto: str) -> str:
    nome = nome_atual()
    return texto if nome == "Atlas" else _ATLAS.sub(nome, texto)


@plugin.filtro("prompt")
def no_prompt(texto: str) -> str:
    return trocar(texto)


@plugin.filtro("texto")
def nos_textos(texto: str) -> str:
    return trocar(texto)


def _gravar_nome(nome: str):
    """Grava em preferencias.json → plugins.visual.config.nome (o campo do app)."""
    from config import preferencias
    tudo = dict(preferencias.extra("plugins") or {})
    meu = dict(tudo.get(plugin.nome) or {})
    config = dict(meu.get("config") or plugin.configuracoes or {})
    config["nome"] = nome
    meu["config"] = config
    tudo[plugin.nome] = meu
    preferencias.salvar_extra("plugins", tudo)


@plugin.ao_mudar_configuracoes
def mudou(_novas: dict):
    global _nome_falado
    _nome_falado = None


@plugin.ao_desligar
def desligou():
    global _nome_falado
    _nome_falado = None


@plugin.ferramenta(
    descricao="Muda o nome do assistente. Use quando a pessoa der um nome novo para você "
              "(por exemplo: 'agora você se chama Sexta') ou pedir para voltar a ser Atlas.",
    parametros={"nome": {"type": "string", "description": "o nome novo, uma ou duas palavras"}},
    obrigatorios=["nome"],
    nivel="avisa")
def mudar_nome_assistente(nome: str) -> Resultado:
    global _nome_falado
    nome = " ".join(str(nome).split())[:30]
    if not re.fullmatch(r"[\wÀ-ÿ' -]{2,30}", nome) or re.search(r"\d|_", nome):
        return Resultado(False, "Esse nome não dá. Use só letras.")
    nome = nome[:1].upper() + nome[1:]
    guardar = "" if nome.lower() == "atlas" else nome
    _nome_falado = guardar
    try:
        _gravar_nome(guardar)
    except Exception:
        pass                                   # vale até reiniciar, mesmo sem gravar
    plugin.mostrar(f"Agora eu sou {nome}")
    return Resultado(True, f"Pronto, agora meu nome é {nome}.", verificado=True)


# ---------------------------------------------------------------- acessórios

def _acessorios() -> list:
    """[{chave, nome, liberado, como}] na ordem do guarda-roupa."""
    from amizade import amizade
    from hud.miniapps.mapinha import acessorios as ac
    a = amizade.atual() or amizade.Amizade()
    e = a.estado(ultimos=0)
    info = {"pontos": e["pontos"], "conquistas": [c for c, _n, _d in e["conquistas"]]}
    livres = set(ac.desbloqueados(info))
    niveis = {m: n for m, n in amizade.NIVEIS}
    saida = []
    for chave, _nome, (tipo, valor) in ac.ACESSORIOS:
        como = (f"chegar no nível {niveis.get(valor, valor)} da amizade" if tipo == "pontos"
                else f"ganhar a conquista {amizade.NOME_CONQUISTA.get(valor, valor)}")
        saida.append({"chave": chave, "nome": NOMES_FALADOS.get(chave, chave),
                      "liberado": chave in livres, "como": como})
    return saida


NOMES_FALADOS = {"lacinho": "lacinho", "bone": "boné", "cachecol": "cachecol",
                 "oculos": "óculos escuros", "cartola": "cartola", "capinha": "capinha",
                 "coroinha": "coroinha"}


def _lista(itens) -> str:
    itens = list(itens)
    return ", ".join(itens[:-1]) + " e " + itens[-1] if len(itens) > 1 else "".join(itens)


@plugin.ferramenta(
    descricao="Diz quais acessórios do bonequinho já foram liberados pela amizade, qual ele "
              "está usando e o que falta para liberar os outros.",
    tempo_maximo=5)
def ver_acessorios() -> Resultado:
    lista = _acessorios()
    livres = [a["nome"] for a in lista if a["liberado"]]
    presos = [a for a in lista if not a["liberado"]]
    from config import preferencias
    escolha = preferencias.extra("acessorio") or "auto"
    partes = [f"Você já liberou {_lista(livres)}." if livres else "Ainda não liberou nenhum."]
    if escolha != "auto" and escolha in NOMES_FALADOS:
        partes.append(f"Ele está usando {NOMES_FALADOS[escolha]}.")
    if presos:
        partes.append(f"Próximo: {presos[0]['nome']}, é só {presos[0]['como']}.")
    return Resultado(True, " ".join(partes), dados={"acessorios": lista, "escolha": escolha})


@plugin.ferramenta(
    descricao="Escolhe o acessório que o bonequinho usa (lacinho, boné, cachecol, óculos, "
              "cartola, capinha, coroinha) ou 'auto' para ele alternar sozinho. Só vale para os "
              "já liberados pela amizade.",
    parametros={"acessorio": {"type": "string",
                              "enum": ["auto", "lacinho", "bone", "cachecol", "oculos",
                                       "cartola", "capinha", "coroinha"]}},
    obrigatorios=["acessorio"],
    nivel="avisa", tempo_maximo=5)
def escolher_acessorio(acessorio: str) -> Resultado:
    import unicodedata
    chave = "".join(c for c in unicodedata.normalize("NFD", str(acessorio).lower())
                    if unicodedata.category(c) != "Mn").strip()
    chave = {"bone": "bone", "oculos escuros": "oculos", "coroa": "coroinha",
             "laco": "lacinho", "capa": "capinha", "automatico": "auto"}.get(chave, chave)
    from config import preferencias
    if chave == "auto":
        preferencias.salvar_extra("acessorio", "auto")
        return Resultado(True, "Pronto, ele vai alternar os acessórios sozinho.", verificado=True)
    item = next((a for a in _acessorios() if a["chave"] == chave), None)
    if item is None:
        return Resultado(False, "Esse acessório não existe.")
    if not item["liberado"]:
        return Resultado(False, f"Ainda não liberou: {item['nome']}. Para liberar, é só {item['como']}.")
    preferencias.salvar_extra("acessorio", chave)
    plugin.mostrar(f"👕 {item['nome']}")
    return Resultado(True, f"Pronto, ele vai usar {item['nome']}.", verificado=True)
