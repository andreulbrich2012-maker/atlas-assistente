# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Navegador do Atlas (o Chrome só dele, controlado pelo OpenClaw).

A lógica continua em executor/ferramentas/navegador.py (o assistir_na_tv da TV também usa
o Chrome de lá quando a busca rápida não acha). Este plugin é o DONO das ferramentas do
navegador (o núcleo não as registra mais) e das configurações, que vão para o ajustes.json
do navegador (~/.atlas/navegador/ajustes.json).
"""
import json

from atlas_sdk import Plugin
from executor.ferramentas import navegador as nav

plugin = Plugin()

for _ferr in nav.FERRAMENTAS:          # as mesmas ferramentas de sempre (nada muda para o Haiku)
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome, tempo_maximo=_ferr.tempo_maximo,
                      perguntar_se="perguntar_antes_de_enviar" if _ferr.nome == "enviar_whatsapp"
                      else None)(_ferr.funcao)

PADROES = {"desligar_apos_min": 5, "perfil_netflix": ""}


def _aplicar(config: dict, so_mudados: bool = False):
    """so_mudados: na partida, o padrão do plugin não apaga o que já estava no ajustes.json."""
    try:
        atual = json.loads(nav.AJUSTES.read_text())
    except (OSError, ValueError):
        atual = {}
    novo = dict(atual)
    for chave in PADROES:
        if chave not in config or config[chave] is None:
            continue
        if so_mudados and config[chave] == PADROES[chave]:
            continue
        novo[chave] = int(config[chave]) if chave == "desligar_apos_min" else str(config[chave]).strip()
    if novo != atual:
        nav.AJUSTES.parent.mkdir(parents=True, exist_ok=True)
        nav.AJUSTES.write_text(json.dumps(novo, ensure_ascii=False, indent=1))


@plugin.ao_ligar
def ligar():
    _aplicar(plugin.configuracoes, so_mudados=True)


@plugin.ao_mudar_configuracoes
def mudou(novas: dict):
    _aplicar(novas)
