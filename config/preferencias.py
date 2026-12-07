"""Preferências que o usuário muda pela central da ilha e que o núcleo lê.

Ficam em <DADOS>/preferencias.json:
  palavra_ativacao  true/false  acordar com "Ei, Atlas" (a tecla Home sempre funciona)
  orbe              "nunca" (padrão: só a ilha) ou "conversa" (o orbe grande aparece nas conversas)
  aviso_agenda_min  minutos antes de cada compromisso da agenda para avisar (0 = não avisa)
  silencio          horário silencioso {"inicio": "23:30", "fim": "07:00"}: avisos que não são
                    urgentes (ex.: PC quente) esperam; null = sem horário silencioso
  acessorio         acessório da gotinha escolhido na aba Amizade da central: "auto" (padrão:
                    o mapinha escolhe, alternando os desbloqueados) ou a chave de um acessório
                    de hud/miniapps/mapinha/acessorios.py ("lacinho", "bone", ...)
  ferias            {"modo": "auto"|"ferias"|"aulas", "ate": "AAAA-MM-DD"} (escola/ferias.py)
  rotina_noite      o que a rotina da madrugada faz e quando (tempo/noite.py)
  teclas            {"acordar": "Home", "privado": "<Super><Shift>m"}: teclas do Atlas
                    escolhidas nos Ajustes (formato do GTK; plataforma/atalhos.py)
  plugins           {"<nome>": {"ligado": true, "permissoes": [...aceitas], "config": {...}}}
                    (plugins/carregador.py; logins ficam fora, em plugins_tokens.json)

A pasta vem de config.ajustes.DADOS na hora da leitura (os testes trocam por uma temporária).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("atlas.preferencias")

PADRAO = {"palavra_ativacao": True, "orbe": "nunca"}
# lidas à parte com extra() (ler() continua devolvendo só o que a central mostra)
EXTRAS = {"aviso_agenda_min": 10, "silencio": {"inicio": "23:30", "fim": "07:00"},
          "acessorio": "auto", "ferias": {"modo": "auto", "ate": None},
          "rotina_noite": {}, "plugins": {}, "teclas": {},
          # configurador do primeiro uso (config/primeiro_uso.py)
          "cerebro": {"modo": "chaves"}, "perfil": {"nome": "", "idade": None, "cidade": ""}, "voz": None,
          "configurado": False,
          # fase 2: de onde vem cada parte (config/primeiro_uso.py)
          "ouvido": "groq", "voz_provedor": "edge", "voz_openai": None}
ORBES = ("nunca", "conversa")


def arquivo() -> Path:
    from config import ajustes
    return Path(ajustes.DADOS) / "preferencias.json"


def ler() -> dict:
    """Preferências com os padrões preenchidos; arquivo quebrado = padrões."""
    prefs = dict(PADRAO)
    try:
        dados = json.loads(arquivo().read_text(encoding="utf-8"))
        if isinstance(dados, dict):
            if isinstance(dados.get("palavra_ativacao"), bool):
                prefs["palavra_ativacao"] = dados["palavra_ativacao"]
            if dados.get("orbe") in ORBES:
                prefs["orbe"] = dados["orbe"]
    except FileNotFoundError:
        pass
    except Exception:
        log.warning("preferencias.json ilegível; usando os padrões")
    return prefs


def _bruto() -> dict:
    try:
        dados = json.loads(arquivo().read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}


def extra(nome: str):
    """aviso_agenda_min (0 a 1440) ou silencio ({"inicio","fim"} ou None); inválido = padrão."""
    dados = _bruto()
    if nome not in dados:
        return EXTRAS.get(nome)
    v = dados[nome]
    if nome == "aviso_agenda_min":
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 24 * 60
    elif nome == "silencio":
        ok = v is None or _horario_ok(v)
    elif nome == "teclas":
        from plataforma.atalhos import tecla_valida
        ok = isinstance(v, dict) and all(k in ("acordar", "privado") and tecla_valida(t)
                                         for k, t in v.items())
    elif nome == "acessorio":
        import re
        ok = isinstance(v, str) and bool(re.fullmatch(r"[a-z_]{1,30}", v))
    else:
        ok = True
    return v if ok else EXTRAS.get(nome)


def _horario_ok(v) -> bool:
    import re
    return (isinstance(v, dict) and all(isinstance(v.get(k), str)
                                        and re.fullmatch(r"\d{1,2}:\d{2}", v[k]) for k in ("inicio", "fim")))


def em_silencio(prefs: dict | None = None, agora=None) -> bool:
    """Agora está dentro do horário silencioso? (atravessa a meia-noite: 23:30 → 07:00)"""
    import datetime as dt
    s = prefs.get("silencio") if prefs is not None else extra("silencio")
    if not _horario_ok(s):
        return False
    agora = agora or dt.datetime.now()
    m = agora.hour * 60 + agora.minute
    ini = [int(x) for x in s["inicio"].split(":")]
    fim = [int(x) for x in s["fim"].split(":")]
    a, b = ini[0] * 60 + ini[1], fim[0] * 60 + fim[1]
    return (a <= m < b) if a <= b else (m >= a or m < b)


def salvar(**mudancas) -> dict:
    prefs = ler()
    for k, v in mudancas.items():
        if k in PADRAO:
            prefs[k] = v
    destino = arquivo()
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    tudo = {k: v for k, v in _bruto().items() if k in EXTRAS}    # não apaga os extras
    tudo.update(prefs)
    tmp.write_text(json.dumps(tudo, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(destino)
    return prefs


def salvar_extra(nome: str, valor) -> None:
    """Grava um dos EXTRAS (ex.: acessorio) sem mexer no resto do arquivo."""
    if nome not in EXTRAS:
        raise KeyError(nome)
    destino = arquivo()
    destino.parent.mkdir(parents=True, exist_ok=True)
    tudo = _bruto()
    tudo[nome] = valor
    tmp = destino.with_suffix(".tmp")
    tmp.write_text(json.dumps(tudo, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(destino)
