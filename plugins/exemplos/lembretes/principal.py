# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial e obrigatório: lembretes e alarmes.

O motor continua no núcleo, porque o alarme é sagrado e precisa tocar mesmo se um plugin der
erro: tempo/banco.py (tabela eventos em ~/.atlas/atlas.db), tempo/agendador.py (tolerância de
120 s, repetição, avisos do que passou com o PC desligado), tempo/som.py e as 3 palmas do
despertador (nucleo/principal.py). Os alarmes já salvos continuam no mesmo banco.

Este plugin é o DONO das ferramentas que o Haiku usa (criar_timer, criar_alarme,
criar_lembrete, listar_eventos, cancelar_evento, adiar, quanto_falta, apagar_todos_eventos)
e das configurações (som, soneca, tocar até ouvir). A lógica das ferramentas mora em
tempo/ferramentas.py, que também segura a reserva: se este plugin não ligar, o núcleo
registra as ferramentas de lá (nunca as duas juntas).

Compromissos da agenda ficam com o plugin "agenda" (marcar_compromisso, ver_agenda...).
"""
from atlas_sdk import Plugin
from tempo import ferramentas as f
from tempo import som

plugin = Plugin()

# As mesmas ferramentas, descrições e parâmetros de sempre (nada muda para o Haiku).
DESTE_PLUGIN = ("criar_timer", "criar_alarme", "criar_lembrete", "listar_eventos",
                "cancelar_evento", "adiar", "quanto_falta", "apagar_todos_eventos")
_DESCRICOES_NOVAS = {
    "listar_eventos": "Diz o que está marcado: timers, alarmes, lembretes e agenda. "
                      "Para só os compromissos com hora, lugar e duração, use ver_agenda.",
    "adiar": "Soneca: adia o último alarme/timer/lembrete que tocou. Ex.: 'mais cinco minutos'. "
             "Sem minutos = a soneca que o usuário escolheu nas configurações.",
}


def _adiar(minutos=None):
    if minutos in (None, ""):
        minutos = plugin.configuracao("soneca_min", f.SONECA_PADRAO)
    return f.adiar(minutos)


_FUNCOES = {"adiar": _adiar}

for _ferr in f.FERRAMENTAS:
    if _ferr.nome not in DESTE_PLUGIN:
        continue
    _esquema = dict(_ferr.parametros)
    if _ferr.nome == "adiar":
        _esquema = {"type": "object", "required": [], "properties": {
            "minutos": {"type": "integer", "description": "Vazio = a soneca configurada."}}}
    plugin.ferramenta(descricao=_DESCRICOES_NOVAS.get(_ferr.nome, _ferr.descricao),
                      parametros=_esquema, nivel=_ferr.nivel.value, nome=_ferr.nome,
                      tempo_maximo=_ferr.tempo_maximo)(_FUNCOES.get(_ferr.nome, _ferr.funcao))


def _aplicar(config: dict):
    som.definir(estilo=config.get("som"), ate_ouvir=config.get("ate_ouvir"))


@plugin.ao_ligar
def ligar():
    _aplicar(plugin.configuracoes)


@plugin.ao_mudar_configuracoes
def mudou(novas: dict):
    _aplicar(novas)


@plugin.ao_desligar
def desligar():
    som.definir(estilo="classico", ate_ouvir=True)       # volta ao padrão do núcleo
