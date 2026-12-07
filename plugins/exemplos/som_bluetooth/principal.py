# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Som e Bluetooth.

Saídas de som pelo PipeWire (`wpctl status` / `wpctl set-default`) e Bluetooth pelo
`bluetoothctl` (só aparelhos já pareados; parear um novo pede o botão do aparelho, melhor no
GNOME). Nada pede sudo. O volume do PC fica com o plugin "controle_pc".
"""
import difflib
import logging
import re
import subprocess
import time

from atlas_sdk import Plugin, Resultado
from executor.ferramentas._comum import normalizar

log = logging.getLogger("atlas.som_bluetooth")
plugin = Plugin()

TEMPO_BT = 15


def _rodar(args: list, tempo: float = 5) -> str:
    """Roda um comando e devolve a saída (texto). Erro de programa faltando vira ''."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=tempo,
                           stdin=subprocess.DEVNULL)
        return r.stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("%s: %s", args[0], e)
        return ""


# ---------------------------------------------------------------- saídas (PipeWire)
_LINHA = re.compile(r"^[\s│├└─]*(\*)?\s*(\d+)\.\s+(.+?)\s*(?:\[vol:.*)?$")


def ler_saidas(status: str) -> list:
    """Texto do `wpctl status` -> [{"id", "nome", "padrao"}] das saídas de áudio (Sinks)."""
    saidas, dentro, audio = [], False, False
    for linha in status.splitlines():
        limpa = linha.strip(" │├└─")
        if linha.startswith("Audio"):
            audio = True
            continue
        if linha.startswith(("Video", "Settings")):
            audio = False
        if not audio:
            continue
        if limpa.endswith(":"):
            dentro = limpa.startswith("Sinks")
            continue
        if dentro:
            m = _LINHA.match(linha)
            if m:
                saidas.append({"id": m.group(2), "nome": m.group(3).strip(), "padrao": bool(m.group(1))})
    return saidas


def _saidas() -> list:
    return ler_saidas(_rodar(["wpctl", "status"]))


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
    _rodar(["wpctl", "set-default", saida["id"]])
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
_DEVICE = re.compile(r"^Device\s+([0-9A-F:]{17})\s+(.+)$", re.I)


def ler_aparelhos(texto: str) -> list:
    """Saída do `bluetoothctl devices` -> [{"mac", "nome"}]."""
    saida = []
    for linha in texto.splitlines():
        m = _DEVICE.match(linha.strip())
        if m:
            saida.append({"mac": m.group(1).upper(), "nome": m.group(2).strip()})
    return saida


def _pareados() -> list:
    texto = _rodar(["bluetoothctl", "--timeout", "3", "devices", "Paired"], 6)
    return ler_aparelhos(texto)


def _conectado(mac: str) -> bool:
    return "Connected: yes" in _rodar(["bluetoothctl", "--timeout", "3", "info", mac], 6)


SEM_BT = ("Não achei nenhum aparelho Bluetooth pareado (ou o PC está sem Bluetooth). "
          "Pareie uma vez nas Configurações do Ubuntu → Bluetooth.")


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
        _rodar(["bluetoothctl", "power", "on"], 5)
        _rodar(["bluetoothctl", "--timeout", str(TEMPO_BT), "connect", aparelho["mac"]], TEMPO_BT + 3)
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
    _rodar(["bluetoothctl", "--timeout", "5", "disconnect", aparelho["mac"]], 8)
    if _conectado(aparelho["mac"]):
        return Resultado(False, f"O {aparelho['nome']} não desconectou.")
    return Resultado(True, f"Desconectei o {aparelho['nome']}.")
