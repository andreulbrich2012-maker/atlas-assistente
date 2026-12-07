# SPDX-License-Identifier: MIT
"""Plugin de exemplo: o assistente passa a se chamar outro nome (padrão: Jarvis).

Troca "Atlas" pelo nome escolhido no prompt do Haiku e nos textos que o Atlas mostra ou fala.
O nome fica na pasta de dados do plugin (config.json) e muda por voz: "agora você se chama Sexta".
A palavra de ativação ("Ei, Atlas") não muda: ela depende de um modelo de voz treinado.
"""
import re

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
PADRAO = "Jarvis"
_ATLAS = re.compile(r"\bAtlas\b")


def nome_atual() -> str:
    nome = plugin.config.ler("nome", PADRAO) if plugin.ligado else PADRAO
    return nome if isinstance(nome, str) and nome.strip() else PADRAO


def trocar(texto: str) -> str:
    return _ATLAS.sub(nome_atual(), texto)


@plugin.filtro("prompt")
def no_prompt(texto: str) -> str:
    return trocar(texto)


@plugin.filtro("texto")
def nos_textos(texto: str) -> str:
    return trocar(texto)


@plugin.ferramenta(
    descricao="Muda o nome do assistente. Use quando o usuário der um nome novo para você "
              "(por exemplo: 'agora você se chama Sexta').",
    parametros={"nome": {"type": "string", "description": "o nome novo, uma ou duas palavras"}},
    obrigatorios=["nome"],
    nivel="avisa")
def mudar_nome_assistente(nome: str) -> Resultado:
    nome = " ".join(nome.split())[:30]
    if not re.fullmatch(r"[\wÀ-ÿ' -]{2,30}", nome):
        return Resultado(False, "Esse nome não dá. Use só letras.")
    nome = nome[:1].upper() + nome[1:]
    plugin.config.salvar(nome=nome)
    plugin.mostrar(f"Agora eu sou {nome}")
    return Resultado(True, f"Pronto, agora meu nome é {nome}.", verificado=True)
