# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial e obrigatório: rotinas do dia.

O motor continua no núcleo, porque mexe na tela, no microfone e no despertador:
  - tempo/manha.py: 10 min antes do despertador junta o dia em silêncio; nas 3 palmas que
    param o alarme o núcleo dá o bom dia com esse resumo (nucleo/principal.py → bom_dia);
  - hud/chegada/: "vou sair" apaga a tela e liga as 3 palmas (palmas SÓ depois do "vou sair");
    na volta, a animação com a música; boa noite apaga as telas (tela preta) sem animação;
  - tempo/noite.py: a rotina da madrugada (relatório contado na primeira conversa).
O alarme não passa por aqui: ele é do plugin "lembretes" e do agendador do núcleo.

Este plugin é o DONO das ferramentas (resumo_do_dia, vou_sair, cheguei_em_casa, vou_dormir,
configurar_rotina_noite, ver_rotina_noite), com os mesmos nomes, descrições e parâmetros de
antes, e das configurações (o que entra no resumo, a janela da manhã, o som da chegada...).
Se ele não ligar, o núcleo registra as mesmas ferramentas de reserva (nunca as duas juntas).
"""
from atlas_sdk import Plugin
from executor.registro import mensagem_amigavel
from executor.contrato import Resultado
from hud.chegada import ferramentas as chegada
from hud.chegada import som as som_chegada
from tempo import manha, noite

plugin = Plugin()

DESTE_PLUGIN = ("resumo_do_dia", "vou_sair", "cheguei_em_casa", "vou_dormir",
                "configurar_rotina_noite", "ver_rotina_noite")


def _embrulhar(f):
    """Mesma função do núcleo, com a verificação dela e sem deixar erro virar exceção
    (3 exceções seguidas desligariam o plugin)."""
    def rodar(**argumentos):
        try:
            res = f.funcao(**argumentos)
        except Exception as e:      # noqa: BLE001
            return Resultado(False, mensagem_amigavel(e))
        if isinstance(res, Resultado) and res.ok and f.verificar is not None:
            try:
                res.verificado = bool(f.verificar(**argumentos, resultado=res))
            except Exception:       # noqa: BLE001
                res.verificado = False
        return res
    rodar.__name__ = f.nome
    return rodar


def _origens():
    return [*manha.FERRAMENTAS, *chegada.FERRAMENTAS,
            *(f for f in noite._ferramentas() if f.nome in noite.DO_PLUGIN_ROTINAS)]


for _f in _origens():
    if _f.nome in DESTE_PLUGIN:
        plugin.ferramenta(descricao=_f.descricao, parametros=_f.parametros, nivel=_f.nivel.value,
                          nome=_f.nome, tempo_maximo=_f.tempo_maximo)(_embrulhar(_f))


def _hora(texto, padrao: int) -> int:
    try:
        return int(str(texto).split(":")[0])
    except (TypeError, ValueError):
        return padrao


def _aplicar(c: dict):
    de, ate = _hora(c.get("manha_de"), 4), _hora(c.get("manha_ate"), 12)
    if ate == 0:
        ate = 24                                  # "até meia-noite"
    manha.definir(whatsapp=c.get("resumo_whatsapp"), email=c.get("resumo_email"),
                  escola=c.get("resumo_escola"), manha_de=de, manha_ate=ate)
    som_chegada.definir(modo=c.get("musica_chegada"), arquivo=c.get("arquivo_musica"))
    chegada.definir(minimizar_ao_sair=c.get("minimizar_ao_sair"),
                    pausar_tv_ao_dormir=c.get("pausar_tv_ao_dormir"))


@plugin.ao_ligar
def ligar():
    _aplicar(plugin.configuracoes)


@plugin.ao_mudar_configuracoes
def mudou(novas: dict):
    _aplicar(novas)


@plugin.ao_desligar
def desligar():
    """Volta ao jeito de sempre do núcleo."""
    manha.padrao()
    som_chegada.definir(modo="musica", arquivo="")
    chegada.definir(minimizar_ao_sair=True, pausar_tv_ao_dormir=True)
