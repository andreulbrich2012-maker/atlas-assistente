# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: atualizações do Atlas (a lógica fica no núcleo, em config/atualizacao.py).

A cada hora pergunta ao GitHub se tem versão nova. Mostra na ilha uma vez por versão, sem
falar (o Atlas não deve falar demais). Instalar é sempre pedido pela pessoa: por voz
("atualiza o Atlas") ou pelo botão Atualizar dos Ajustes.
"""
import logging
import threading

from atlas_sdk import Plugin, Resultado

plugin = Plugin()
log = logging.getLogger("atlas.plugin.atualizacoes")

ESPERA_INICIAL = 120                    # deixa o Atlas ligar com calma antes da 1ª procura
_parar = threading.Event()
_instalando = threading.Lock()


def nucleo():
    from config import atualizacao
    return atualizacao


def procurar_e_mostrar(at=None) -> dict | None:
    at = at or nucleo()
    nova = at.checar()
    if nova:
        dados = plugin.config.ler() or {}
        if dados.get("mostrou") != nova["versao"]:
            plugin.mostrar(f"⬆️ Atlas {nova['versao']} disponível: diga \"atualiza o Atlas\"")
            plugin.config.salvar(mostrou=nova["versao"])
    return nova


def _laco():
    if _parar.wait(ESPERA_INICIAL):
        return
    at = nucleo()
    while True:
        if at.pode_atualizar():
            try:
                procurar_e_mostrar(at)
            except Exception:
                log.exception("Atualizações: a procura falhou")
        if _parar.wait(at.INTERVALO):
            return


@plugin.ao_ligar
def ligou():
    _parar.clear()
    threading.Thread(target=_laco, name="atlas-atualizacoes", daemon=True).start()


@plugin.ao_desligar
def desligou():
    _parar.set()


def instalar_e_reiniciar(info: dict, at=None) -> tuple[bool, str]:
    at = at or nucleo()
    if not _instalando.acquire(blocking=False):
        return False, "Já estou atualizando."
    try:
        ok, msg = at.instalar(info)
        if ok:
            at.reiniciar_atualizado()
        else:
            plugin.mostrar(msg)
        return ok, msg
    finally:
        _instalando.release()


@plugin.ferramenta(
    descricao="Versão do Atlas: diz a versão atual e se tem versão nova. Com atualizar=true, "
              "baixa e instala a versão nova (o Ubuntu pede a senha da pessoa) e reinicia o "
              "Atlas. Só use atualizar=true quando a pessoa pedir para atualizar.",
    parametros={"atualizar": {"type": "boolean"}}, nivel="avisa", tempo_maximo=20)
def versao_do_atlas(atualizar: bool = False) -> Resultado:
    at = nucleo()
    atual = at.versao_atual()
    if not at.pode_atualizar():
        return Resultado(True, f"Este Atlas é a versão {atual or 'de desenvolvimento'} e não se "
                               "atualiza sozinho (não foi instalado pelo .deb).")
    nova = at.nova_disponivel() or at.checar()
    if not nova:
        return Resultado(True, f"O Atlas está na versão mais nova ({atual}).")
    if not atualizar:
        return Resultado(True, f"Tem versão nova: {nova['versao']} (esta é a {atual}). "
                               "Quer que eu atualize?")
    threading.Thread(target=instalar_e_reiniciar, args=(nova,), daemon=True).start()
    return Resultado(True, f"Baixando a versão {nova['versao']}. Digite a sua senha na janela "
                           "que vai abrir; depois eu reinicio sozinho.")
