# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: TV (Roku por enquanto; Android TV, Chromecast, LG e Samsung depois).

A lógica mora em tv/ (roku.py fala ECP com a TV, ferramentas.py tem as ferramentas e
titulos.py acha o número do título sem o Chrome). Este plugin é o DONO dessas ferramentas
(o núcleo não as registra mais) e das configurações: IP da TV, streamings e busca rápida.
"""
from atlas_sdk import Plugin
from tv import ferramentas as f
from tv import roku, titulos

plugin = Plugin()

for _ferr in f.FERRAMENTAS:            # as mesmas ferramentas de sempre (nada muda para o Haiku)
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_ferr.funcao)

_PADRAO = list(f.ORDEM_STREAMINGS)
_NOMES = {"netflix": "netflix", "disney": "disney", "disney+": "disney", "prime": "prime",
          "amazon": "prime", "prime video": "prime", "amazon prime": "prime"}


def streamings(texto: str) -> list:
    """'Netflix, Disney+, Amazon' -> ['netflix', 'disney', 'prime'] (sem repetir)."""
    saida = []
    for parte in (texto or "").replace(";", ",").split(","):
        nome = _NOMES.get(parte.strip().lower())
        if nome and nome not in saida:
            saida.append(nome)
    return saida or list(_PADRAO)


def _aplicar(config: dict):
    f.ORDEM_STREAMINGS[:] = streamings(config.get("streamings", ""))
    titulos.LIGADA = bool(config.get("busca_rapida", True))
    ip = (config.get("ip") or "").strip()
    if ip and ip != (roku.endereco_guardado() or "").split(":")[0]:
        resultado = f.configurar_tv(ip)
        if not resultado.ok:
            plugin.mostrar(f"TV: {resultado.mensagem}")


@plugin.ao_ligar
def ligar():
    _aplicar(plugin.configuracoes)


@plugin.ao_mudar_configuracoes
def mudou(novas: dict):
    _aplicar(novas)


@plugin.ao_desligar
def desligar():
    f.ORDEM_STREAMINGS[:] = _PADRAO
    titulos.LIGADA = True
