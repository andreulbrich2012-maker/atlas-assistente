# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Som e Bluetooth.

Saídas de som e Bluetooth pela camada plataforma.dispositivos (no Linux, PipeWire e
bluetoothctl; no Windows, Core Audio e a API de Bluetooth). Só aparelhos já pareados; parear
um novo pede o botão do aparelho, melhor nas configurações do sistema. Nada pede sudo. O volume do PC fica com o plugin "controle_pc".
"""
import difflib
import logging
import time

from atlas_sdk import Plugin, Resultado
from executor.ferramentas._comum import normalizar
from plataforma import dispositivos

log = logging.getLogger("atlas.som_bluetooth")
plugin = Plugin()

TEMPO_BT = 15


def _saidas() -> list:
    try:
        return dispositivos.saidas_de_som()
    except Exception as e:          # noqa: BLE001 — sem PipeWire / sem Core Audio
        log.info("saídas de som: %s", e)
        return []


_VAZIAS = {"meu", "minha", "caixa", "caixinha", "bluetooth", "som", "para", "pro", "pra", "the"}


def _parecido(pedido: str, nomes: list, minimo: float = 0.5) -> int | None:
    alvo = normalizar(pedido)
    sinonimos = {"fone": ["fone", "headphone", "headset", "earbuds", "buds", "airpods"],
                 "caixa": ["caixa", "speaker", "jbl", "som"],
                 "monitor": ["hdmi", "displayport", "monitor"],
                 "pc": ["interno", "analogico", "analog", "built-in"]}
    melhor, nota = None, 0.0
    for i, nome in enumerate(nomes):
        n = normalizar(nome)
        r = difflib.SequenceMatcher(None, alvo, n).ratio()
        if alvo and alvo in n:
            r = max(r, 0.9)
        palavras = [w for w in alvo.split() if len(w) >= 3 and w not in _VAZIAS]
        if palavras and any(w in n.split() for w in palavras):
            r = max(r, 0.8)
        for chave, palavras in sinonimos.items():
            if chave in alvo and any(p in n for p in palavras):
                r = max(r, 0.7)
        if r > nota:
            melhor, nota = i, r
    return melhor if nota >= minimo else None


@plugin.ferramenta(descricao="Diz por onde está saindo o som do PC e quais saídas existem "
                             "(fone, caixa, monitor, Bluetooth).")
def saidas_de_som() -> Resultado:
    saidas = _saidas()
    if not saidas:
        return Resultado(False, "Não consegui ver as saídas de som (o PipeWire respondeu vazio).")
    atual = next((s["nome"] for s in saidas if s["padrao"]), "nenhuma")
    outras = [s["nome"] for s in saidas if not s["padrao"]]
    frase = f"O som está saindo em {atual}."
    if outras:
        frase += " Também tem: " + ", ".join(outras) + "."
    return Resultado(True, frase, dados=saidas)


def _mandar_para(saida: dict) -> bool:
    try:
        dispositivos.definir_saida(saida["id"])
    except Exception as e:          # noqa: BLE001
        log.info("trocar a saída: %s", e)
    return any(s["padrao"] and s["id"] == saida["id"] for s in _saidas())


@plugin.ferramenta(
    descricao="Troca por onde sai o som do PC: fone, caixa de som, monitor/HDMI, o fone "
              "Bluetooth... Use em 'passa o som para o fone'.",
    parametros={"saida": {"type": "string", "description": "Como a pessoa chamou a saída."}},
    obrigatorios=["saida"])
def trocar_saida_de_som(saida: str) -> Resultado:
    saidas = _saidas()
    if not saidas:
        return Resultado(False, "Não consegui ver as saídas de som.")
    i = _parecido(saida, [s["nome"] for s in saidas])
    if i is None:
        nomes = ", ".join(s["nome"] for s in saidas)
        return Resultado(False, f"Não achei {saida}. As saídas são: {nomes}.")
    if not _mandar_para(saidas[i]):
        return Resultado(False, f"Tentei, mas o som não mudou para {saidas[i]['nome']}.")
    return Resultado(True, f"O som agora sai em {saidas[i]['nome']}.")


# ---------------------------------------------------------------- Bluetooth
def _pareados() -> list:
    return dispositivos.bluetooth_pareados()


def _conectado(mac: str) -> bool:
    return dispositivos.bluetooth_conectado(mac)


SEM_BT = ("Não achei nenhum aparelho Bluetooth pareado (ou o PC está sem Bluetooth). "
          "Pareie uma vez nas configurações de Bluetooth do sistema.")


@plugin.ferramenta(descricao="Lista os fones e caixas Bluetooth pareados com o PC e diz quais "
                             "estão conectados.", tempo_maximo=20)
def aparelhos_bluetooth() -> Resultado:
    lista = _pareados()
    if not lista:
        return Resultado(False, SEM_BT)
    for a in lista:
        a["conectado"] = _conectado(a["mac"])
    partes = [a["nome"] + (" (conectado)" if a["conectado"] else "") for a in lista]
    return Resultado(True, "Bluetooth: " + ", ".join(partes) + ".", dados=lista)


def _achar_bt(nome: str):
    lista = _pareados()
    if not lista:
        return None, SEM_BT
    i = _parecido(nome, [a["nome"] for a in lista], 0.45)
    if i is None:
        return None, f"Não achei {nome} nos pareados: " + ", ".join(a["nome"] for a in lista) + "."
    return lista[i], ""


@plugin.ferramenta(
    descricao="Conecta um fone ou caixa de som Bluetooth JÁ PAREADO (ex.: 'conecta a JBL', "
              "'liga o fone bluetooth') e manda o som para ele.",
    parametros={"nome": {"type": "string"}}, obrigatorios=["nome"], nivel="avisa",
    tempo_maximo=30)
def conectar_bluetooth(nome: str) -> Resultado:
    aparelho, erro = _achar_bt(nome)
    if aparelho is None:
        return Resultado(False, erro)
    if not _conectado(aparelho["mac"]):
        dispositivos.bluetooth_conectar(aparelho["mac"], TEMPO_BT)
        if not _conectado(aparelho["mac"]):
            return Resultado(False, f"Não conectou no {aparelho['nome']}. Ele está ligado e perto?")
    if plugin.configuracao("trocar_ao_conectar", True):
        for _ in range(6):                 # o PipeWire leva um tempinho para criar a saída
            saidas = _saidas()
            i = _parecido(aparelho["nome"], [s["nome"] for s in saidas], 0.6)
            if i is not None:
                if _mandar_para(saidas[i]):
                    return Resultado(True, f"Conectei o {aparelho['nome']} e o som saiu nele.")
                return Resultado(True, f"Conectei o {aparelho['nome']}, mas o som não mudou para ele.")
            time.sleep(1.0)
    return Resultado(True, f"Conectei o {aparelho['nome']}.")


@plugin.ferramenta(descricao="Desconecta um fone ou caixa Bluetooth (o som volta para o PC).",
                   parametros={"nome": {"type": "string"}}, obrigatorios=["nome"],
                   nivel="avisa", tempo_maximo=20)
def desconectar_bluetooth(nome: str) -> Resultado:
    aparelho, erro = _achar_bt(nome)
    if aparelho is None:
        return Resultado(False, erro)
    dispositivos.bluetooth_desconectar(aparelho["mac"])
    if _conectado(aparelho["mac"]):
        return Resultado(False, f"O {aparelho['nome']} não desconectou.")
    return Resultado(True, f"Desconectei o {aparelho['nome']}.")
