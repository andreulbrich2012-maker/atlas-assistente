# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Celular (app Android do Atlas).

O servidor (FastAPI na porta 8765, QR, ponte com o Atlas) continua no núcleo em celular/,
porque ele também atende o relógio e o mostrador mesmo com este plugin desligado. Este plugin
é o DONO das ferramentas do celular (o núcleo não as registra mais): parear, listar, remover,
notificações e achar o celular.
"""
from atlas_sdk import Plugin, Resultado
from celular import ferramentas as cel
from celular import notificacoes as notif

plugin = Plugin()

for _ferr in [*cel.FERRAMENTAS, *notif.FERRAMENTAS]:
    plugin.ferramenta(descricao=_ferr.descricao, parametros=dict(_ferr.parametros),
                      nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_ferr.funcao)

PADRAO_ACHAR = "📱 Achou! O Atlas está chamando."


def _servidor():
    from celular.servidor import servidor_atual
    return servidor_atual()


@plugin.ferramenta(
    descricao="Faz o celular do usuário vibrar e mostrar um aviso, para achar o celular "
              "('cadê meu celular', 'acha meu celular'). Só funciona com o app do Atlas aberto "
              "ou rodando no celular.")
def achar_celular() -> Resultado:
    s = _servidor()
    if s is None:
        return Resultado(False, cel.DESLIGADO)
    texto = (plugin.configuracao("texto_achar", PADRAO_ACHAR) or PADRAO_ACHAR).strip()
    if not s.aviso(texto, so="celular"):
        return Resultado(False, "O celular não está conectado ao Atlas agora; "
                                "pode estar sem internet ou com o app fechado.")
    return Resultado(True, "Mandei o celular vibrar.")
