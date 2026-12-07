# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Notícias: as notícias do dia em cartões e em tela cheia.

O motor continua no núcleo, porque está ligado à ilha e à voz: hud/noticias/ (busca no Google
Notícias e no Bing, escolha e resumo pelo Haiku, cartões, tela cheia e o ciclo que lê cada
resumo) e o ControleNoticias criado em nucleo/principal.py. Este plugin é o DONO das
ferramentas que o Haiku usa (ver_noticias, noticia_detalhe, noticias_todas, noticia_so_essa,
ler_noticia, fechar_noticias), com os mesmos nomes, descrições e parâmetros de antes, e das
configurações (cidade e assuntos). Configuração vazia = o que o Atlas já usava.
"""
from atlas_sdk import Plugin
from config import ajustes
from hud.noticias import ferramentas as f

plugin = Plugin()

for _ferr in f.FERRAMENTAS:
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_ferr.funcao)

_ORIGINAL = {"NOTICIAS_LOCAL": getattr(ajustes, "NOTICIAS_LOCAL", ""),
             "NOTICIAS_INTERESSES": list(getattr(ajustes, "NOTICIAS_INTERESSES", []))}


def _aplicar(config: dict):
    cidade = (config.get("cidade") or "").strip()
    assuntos = [a.strip() for a in (config.get("assuntos") or "").split(",") if a.strip()]
    ajustes.NOTICIAS_LOCAL = cidade or _ORIGINAL["NOTICIAS_LOCAL"]
    ajustes.NOTICIAS_INTERESSES = assuntos or list(_ORIGINAL["NOTICIAS_INTERESSES"])


@plugin.ao_ligar
def ligar():
    _aplicar(plugin.configuracoes)


@plugin.ao_mudar_configuracoes
def mudou(novas: dict):
    _aplicar(novas)


@plugin.ao_desligar
def desligar():
    ajustes.NOTICIAS_LOCAL = _ORIGINAL["NOTICIAS_LOCAL"]
    ajustes.NOTICIAS_INTERESSES = list(_ORIGINAL["NOTICIAS_INTERESSES"])
