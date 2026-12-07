# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial: Casa inteligente.

Dois caminhos, os dois só na rede de casa (nada passa por nuvem do Atlas):
- Home Assistant pela API REST (endereço + token de longa duração). O HA já fala com Tuya,
  Alexa, Philips Hue, Xiaomi, Sonoff... então é o caminho que cobre mais coisa.
- Tuya/Smart Life direto (local, protocolo 3.3/3.4) com o pacote tinytuya, para quem não tem HA.
Fechadura, alarme e portão ficam de fora de propósito: abrir a casa por voz é arriscado.
"""
import difflib
import logging
import re

import requests

from atlas_sdk import Plugin, Resultado
from executor.ferramentas._comum import normalizar

log = logging.getLogger("atlas.casa")
plugin = Plugin()

TEMPO = 6
DOMINIOS = ("light", "switch", "fan", "climate", "media_player", "input_boolean", "humidifier",
            "vacuum", "scene", "script")
PROIBIDOS = ("lock", "alarm_control_panel", "cover")      # porta, alarme, portão: nunca por aqui
SEM_NADA = ("A casa inteligente ainda não está configurada: ponha o endereço e o token do Home "
            "Assistant (ou os aparelhos Tuya) em Plugins → Casa inteligente → Configurar.")


# ---------------------------------------------------------------- Home Assistant
def _ha():
    endereco = (plugin.configuracao("ha_endereco", "") or "").strip().rstrip("/")
    token = plugin.token("home_assistant")
    if not endereco or not token:
        return None
    if not re.match(r"https?://", endereco):
        endereco = "http://" + endereco
    return endereco, {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _estados(ha) -> list:
    endereco, cab = ha
    r = requests.get(f"{endereco}/api/states", headers=cab, timeout=TEMPO)
    r.raise_for_status()
    return r.json()


def _servico(ha, dominio: str, servico: str, dados: dict):
    endereco, cab = ha
    r = requests.post(f"{endereco}/api/services/{dominio}/{servico}", headers=cab, json=dados,
                      timeout=TEMPO)
    r.raise_for_status()


def _nome_ha(e: dict) -> str:
    return (e.get("attributes") or {}).get("friendly_name") or e["entity_id"].split(".", 1)[-1]


# ---------------------------------------------------------------- Tuya local
def tuya_lista(texto: str) -> list:
    """'Luz = id, ip, chave; Tomada = ...' -> [{"nome", "id", "ip", "chave"}]."""
    saida = []
    for linha in re.split(r"[;\n]", texto or ""):
        if "=" not in linha:
            continue
        nome, resto = linha.split("=", 1)
        partes = [p.strip() for p in resto.split(",")]
        if nome.strip() and len(partes) >= 3 and all(partes[:3]):
            try:
                versao = float(partes[3]) if len(partes) > 3 and partes[3] else 3.3
            except ValueError:            # versão escrita errada ("v3.4"): usa a padrão
                versao = 3.3
            saida.append({"nome": nome.strip(), "id": partes[0], "ip": partes[1], "chave": partes[2],
                          "versao": versao})
    return saida


def _tuya_aparelho(a: dict):
    import tinytuya                    # opcional: só quem usa Tuya direto precisa
    d = tinytuya.OutletDevice(a["id"], a["ip"], a["chave"])
    d.set_version(a["versao"])
    d.set_socketTimeout(TEMPO)
    return d


# ---------------------------------------------------------------- achar pelo nome
def _parecido(pedido: str, nomes: list) -> int | None:
    alvo = normalizar(pedido)
    melhor, nota = None, 0.0
    for i, nome in enumerate(nomes):
        n = normalizar(nome)
        r = 1.0 if n == alvo else difflib.SequenceMatcher(None, alvo, n).ratio()
        if alvo and (alvo in n or n in alvo):
            r = max(r, 0.85)
        if r > nota:
            melhor, nota = i, r
    return melhor if nota >= 0.6 else None


def _achar(nome: str):
    """-> ("ha", estado) | ("tuya", aparelho) | (None, mensagem)."""
    ha = _ha()
    tuya = tuya_lista(plugin.configuracao("tuya_aparelhos", ""))
    if ha is None and not tuya:
        return None, SEM_NADA
    if ha is not None:
        try:
            estados = [e for e in _estados(ha) if e["entity_id"].split(".")[0] in DOMINIOS]
        except requests.RequestException as e:
            log.info("Home Assistant não respondeu: %s", e)
            estados = None
        if estados:
            i = _parecido(nome, [_nome_ha(e) for e in estados])
            if i is not None:
                return "ha", estados[i]
        elif estados is None and not tuya:
            return None, "O Home Assistant não respondeu. Ele está ligado na rede de casa?"
    if tuya:
        i = _parecido(nome, [a["nome"] for a in tuya])
        if i is not None:
            return "tuya", tuya[i]
    return None, f"Não achei {nome} na casa."


# ---------------------------------------------------------------- ferramentas
def _ligar(nome: str, ligar: bool) -> Resultado:
    tipo, coisa = _achar(nome)
    if tipo is None:
        return Resultado(False, coisa)
    verbo = "Liguei" if ligar else "Desliguei"
    try:
        if tipo == "ha":
            dominio = coisa["entity_id"].split(".")[0]
            if dominio in ("scene", "script"):
                if not ligar:
                    return Resultado(False, "Cena não desliga; peça outra cena.")
                _servico(_ha(), dominio, "turn_on", {"entity_id": coisa["entity_id"]})
                return Resultado(True, f"Pronto: {_nome_ha(coisa)}.")
            _servico(_ha(), "homeassistant", "turn_on" if ligar else "turn_off",
                     {"entity_id": coisa["entity_id"]})
            return Resultado(True, f"{verbo} {_nome_ha(coisa)}.")
        d = _tuya_aparelho(coisa)
        resposta = d.turn_on() if ligar else d.turn_off()
        if isinstance(resposta, dict) and resposta.get("Error"):
            return Resultado(False, f"O aparelho {coisa['nome']} não respondeu.")
        return Resultado(True, f"{verbo} {coisa['nome']}.")
    except ImportError:
        return Resultado(False, "Para Tuya direto falta o pacote tinytuya no Python do Atlas.")
    except requests.RequestException:
        return Resultado(False, "O Home Assistant não respondeu.")
    except Exception as e:
        log.warning("casa: %s", e)
        return Resultado(False, "O aparelho não respondeu.")


@plugin.ferramenta(
    descricao="Liga um aparelho da casa inteligente pelo nome: luz, lâmpada, tomada, ventilador, "
              "ar-condicionado, TV da Alexa, cena ('modo cinema'). Use em 'acende a luz do quarto'.",
    parametros={"nome": {"type": "string", "description": "Como o usuário chamou: 'luz do quarto'."}},
    obrigatorios=["nome"], nivel="avisa")
def ligar_aparelho_casa(nome: str) -> Resultado:
    return _ligar(nome, True)


@plugin.ferramenta(
    descricao="Desliga um aparelho da casa inteligente pelo nome (luz, tomada, ventilador, ar...).",
    parametros={"nome": {"type": "string"}}, obrigatorios=["nome"], nivel="avisa")
def desligar_aparelho_casa(nome: str) -> Resultado:
    return _ligar(nome, False)


@plugin.ferramenta(
    descricao="Ajusta um aparelho da casa: brilho da luz em por cento ou temperatura do "
              "ar-condicionado em graus. Só pelo Home Assistant.",
    parametros={"nome": {"type": "string"},
                "brilho": {"type": "integer", "minimum": 1, "maximum": 100},
                "temperatura": {"type": "number", "minimum": 16, "maximum": 30}},
    obrigatorios=["nome"], nivel="avisa")
def ajustar_aparelho_casa(nome: str, brilho: int = 0, temperatura: float = 0) -> Resultado:
    tipo, coisa = _achar(nome)
    if tipo is None:
        return Resultado(False, coisa)
    if tipo != "ha":
        return Resultado(False, "Brilho e temperatura só pelo Home Assistant.")
    dominio, nome_certo = coisa["entity_id"].split(".")[0], _nome_ha(coisa)
    try:
        if temperatura and dominio == "climate":
            _servico(_ha(), "climate", "set_temperature",
                     {"entity_id": coisa["entity_id"], "temperature": float(temperatura)})
            return Resultado(True, f"Pus {nome_certo} em {temperatura:g} graus.")
        if brilho and dominio == "light":
            _servico(_ha(), "light", "turn_on",
                     {"entity_id": coisa["entity_id"], "brightness_pct": int(brilho)})
            return Resultado(True, f"Deixei {nome_certo} em {int(brilho)} por cento.")
    except requests.RequestException:
        return Resultado(False, "O Home Assistant não respondeu.")
    return Resultado(False, f"{nome_certo} não tem esse ajuste.")


_ESTADOS = {"on": "ligado", "off": "desligado", "unavailable": "fora do ar", "cool": "gelando",
            "heat": "esquentando", "playing": "tocando", "paused": "pausado", "idle": "parado",
            "auto": "no automático", "heat_cool": "no automático", "dry": "desumidificando",
            "fan_only": "só ventilando", "unknown": "sem informação"}


@plugin.ferramenta(
    descricao="Diz se um aparelho da casa está ligado ou desligado (ou a temperatura do ar). "
              "Sem nome: lista os aparelhos ligados agora.",
    parametros={"nome": {"type": "string", "description": "Vazio = o que está ligado."}})
def estado_casa(nome: str = "") -> Resultado:
    if nome.strip():
        tipo, coisa = _achar(nome)
        if tipo is None:
            return Resultado(False, coisa)
        if tipo == "tuya":
            try:
                status = _tuya_aparelho(coisa).status()
            except Exception:
                return Resultado(False, f"{coisa['nome']} não respondeu.")
            if not isinstance(status, dict) or status.get("Error") or "dps" not in status:
                return Resultado(False, f"{coisa['nome']} não respondeu.")   # erro não é "desligado"
            ligado = (status.get("dps") or {}).get("1")
            return Resultado(True, f"{coisa['nome']} está {'ligado' if ligado else 'desligado'}.")
        estado = _ESTADOS.get(coisa.get("state"), coisa.get("state"))
        extra = ""
        alvo = (coisa.get("attributes") or {}).get("temperature")
        if alvo:
            extra = f", em {alvo:g} graus" if isinstance(alvo, (int, float)) else ""
        return Resultado(True, f"{_nome_ha(coisa)} está {estado}{extra}.")
    ha = _ha()
    if ha is None:
        return Resultado(False, SEM_NADA if not plugin.configuracao("tuya_aparelhos", "") else
                         "Diga qual aparelho você quer saber.")
    try:
        ligados = [_nome_ha(e) for e in _estados(ha)
                   if e["entity_id"].split(".")[0] in ("light", "switch", "fan", "climate")
                   and e.get("state") not in ("off", "unavailable", "unknown")]
    except requests.RequestException:
        return Resultado(False, "O Home Assistant não respondeu.")
    if not ligados:
        return Resultado(True, "Está tudo desligado.")
    return Resultado(True, "Ligados agora: " + ", ".join(ligados[:8]) + ".", dados=ligados)
