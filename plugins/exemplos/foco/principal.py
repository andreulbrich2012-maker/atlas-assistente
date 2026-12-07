# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin oficial Foco: pomodoro, não perturbe e aviso de distração.

- Pomodoro: rodadas de foco + pausa; no fim de cada fase o Atlas avisa (ilha + voz).
- Não perturbe: GNOME (org.gnome.desktop.notifications show-banners); volta como estava no
  fim, ao parar ou ao desligar o plugin.
- Distração: durante o foco, a cada 15 s olha o título da janela em foco (extensão do GNOME do
  Atlas). Se for um site/app da lista, avisa (no máximo 1 vez a cada 2 min). Bloquear de
  verdade precisaria de senha de administrador, que o Atlas não usa: é um empurrãozinho.
- Minutos focados por dia ficam em <dados>/historico.json.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from datetime import date

from atlas_sdk import Plugin, Resultado

plugin = Plugin()

VIGIA_S = 15
AVISO_S = 120
CHAVE_DND = ("org.gnome.desktop.notifications", "show-banners")


def relogio() -> float:
    return time.monotonic()


def hoje() -> str:
    return date.today().isoformat()


def gsettings(*args) -> str | None:
    """gsettings get/set; None se não tem (os testes trocam)."""
    if not shutil.which("gsettings"):
        return None
    try:
        r = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def janela_em_foco() -> str:
    """Título + app da janela em foco ('' se não der para saber). Os testes trocam."""
    try:
        from executor.ferramentas import janelas
        for j in janelas.listar():
            if j.get("em_foco"):
                return f"{j.get('titulo', '')} {j.get('app', '')} {j.get('wm_class', '')}"
    except Exception:      # noqa: BLE001 — sem extensão: só não vigia
        pass
    return ""


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


# ------------------------------------------------------------------ estado
_trava = threading.RLock()
_e: dict = {"ativo": False}
_parar = threading.Event()
_thread: threading.Thread | None = None


def _min(chave: str, padrao: int) -> int:
    try:
        return int(plugin.configuracao(chave, padrao) or padrao)
    except (TypeError, ValueError):
        return padrao


def _historico() -> dict:
    try:
        d = json.loads((plugin.pasta / "historico.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _somar_minutos(minutos: float):
    if minutos <= 0:
        return
    h = _historico()
    h[hoje()] = round(h.get(hoje(), 0) + minutos, 1)
    h = dict(sorted(h.items())[-60:])                    # guarda 60 dias
    (plugin.pasta / "historico.json").write_text(json.dumps(h), encoding="utf-8")


def _dnd(ligar: bool):
    if ligar:
        if not plugin.configuracao("nao_perturbe", True):
            return
        antes = gsettings("get", *CHAVE_DND)
        if antes is not None:
            _e["dnd_antes"] = antes
            gsettings("set", *CHAVE_DND, "false")
    elif "dnd_antes" in _e:
        gsettings("set", *CHAVE_DND, _e.pop("dnd_antes"))


def _distrai(titulo: str) -> str:
    alvo = _normal(titulo)
    for site in (plugin.configuracao("sites", "") or "").split(","):
        s = _normal(site).strip().replace(".com", "")
        # palavra inteira: "X.com" vira "x", que como pedaço casaria com Firefox, Linux...
        if s and re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])", alvo):
            return site.strip()
    return ""


def passo(agora: float):
    """Uma batida do relógio do foco (a thread chama a cada segundo; os testes, à mão)."""
    with _trava:
        if not _e.get("ativo"):
            return
        if _e["fase"] == "foco" and plugin.configuracao("vigiar_sites", True) \
                and agora - _e.get("vigiou", 0) >= VIGIA_S:
            _e["vigiou"] = agora
            site = _distrai(janela_em_foco())
            if site and agora - _e.get("avisou", -AVISO_S) >= AVISO_S:
                _e["avisou"] = agora
                _e["distracoes"] = _e.get("distracoes", 0) + 1
                falta = max(1, round((_e["fim"] - agora) / 60))
                plugin.avisar(f"Ei, foco! {site} fica para a pausa. Faltam {falta} minutos.")
        if agora < _e["fim"]:
            return
        if _e["fase"] == "foco":
            _somar_minutos(_e["minutos_foco"])
            if _e["rodada"] >= _e["ciclos"]:
                _terminar(agora)
                total = _e["ciclos"] * _e["minutos_foco"]
                plugin.avisar(f"Foco terminado: {total} minutos hoje nessa sessão. Mandou bem!")
                return
            _e.update(fase="pausa", fim=agora + _e["minutos_pausa"] * 60)
            _dnd(False)
            plugin.avisar(f"Pomodoro {_e['rodada']} feito! {_e['minutos_pausa']} minutos de "
                          "pausa: levanta, bebe água.")
        else:
            _e.update(fase="foco", rodada=_e["rodada"] + 1, inicio=agora,
                      fim=agora + _e["minutos_foco"] * 60)
            _dnd(True)
            plugin.avisar(f"Pausa acabou. Rodada {_e['rodada']} de {_e['ciclos']}: bora focar!")


def _terminar(agora: float, interrompido: bool = False):
    if interrompido and _e.get("fase") == "foco":
        _somar_minutos((agora - _e["inicio"]) / 60)
    _dnd(False)
    _e["ativo"] = False


def _rodar():
    while not _parar.wait(1.0):
        try:
            passo(relogio())
        except Exception:      # noqa: BLE001
            import logging
            logging.getLogger("atlas.plugin.foco").exception("foco: erro no relógio")
        if not _e.get("ativo"):
            return


def iniciar_relogio():
    """Começa a thread do relógio (os testes trocam por nada e chamam passo())."""
    global _thread
    _parar.clear()
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_rodar, name="atlas-foco", daemon=True)
        _thread.start()


# ------------------------------------------------------------------ ferramentas
@plugin.ferramenta(
    descricao="Começa o modo foco com pomodoro ('vamos focar', 'pomodoro de 50 minutos', "
              "'quero estudar sem distração por uma hora'). Sem números = o das configurações "
              "(25 de foco, 5 de pausa, 4 rodadas). 'Uma hora direto' = minutos 60, ciclos 1. "
              "Durante o foco o Atlas esconde notificações e avisa se abrir algo que distrai.",
    parametros={"minutos": {"type": "integer", "minimum": 5, "maximum": 180},
                "pausa": {"type": "integer", "minimum": 1, "maximum": 30},
                "ciclos": {"type": "integer", "minimum": 1, "maximum": 8},
                "assunto": {"type": "string", "description": "No que ele vai focar, se disser."}},
    nivel="avisa", tempo_maximo=5)
def comecar_foco(minutos: int = 0, pausa: int = 0, ciclos: int = 0, assunto: str = "") -> Resultado:
    with _trava:
        if _e.get("ativo"):
            return Resultado(False, "Já tem um foco rolando. Quer parar ou saber quanto falta?")
        agora = relogio()
        m = int(minutos or _min("minutos_foco", 25))
        _e.clear()
        _e.update(ativo=True, fase="foco", rodada=1, ciclos=int(ciclos or _min("ciclos", 4)),
                  minutos_foco=m, minutos_pausa=int(pausa or _min("minutos_pausa", 5)),
                  inicio=agora, fim=agora + m * 60, assunto=(assunto or "").strip(),
                  vigiou=agora)
        _dnd(True)
        escondeu = "dnd_antes" in _e
    iniciar_relogio()
    sobre = f" em {_e['assunto']}" if _e["assunto"] else ""
    rodadas = "" if _e["ciclos"] == 1 else f", {_e['ciclos']} rodadas com {_e['minutos_pausa']} " \
                                             "de pausa"
    plugin.mostrar(f"🎯 Foco: {m} min")
    aviso = " Notificações escondidas." if escondeu else ""
    return Resultado(True, f"Foco ligado{sobre}: {m} minutos{rodadas}.{aviso}",
                     verificado=True)


@plugin.ferramenta(
    descricao="Diz como está o foco agora: quanto falta, em que rodada, se é pausa ('quanto "
              "falta do foco?', 'tô na pausa?').",
    tempo_maximo=3)
def como_esta_o_foco() -> Resultado:
    with _trava:
        if not _e.get("ativo"):
            return Resultado(True, "Não tem foco ligado agora.", verificado=True)
        falta = max(0, _e["fim"] - relogio())
        mm, ss = int(falta // 60), int(falta % 60)
        tempo = f"{mm} minutos" if mm else f"{ss} segundos"
        fase = "de foco" if _e["fase"] == "foco" else "de pausa"
        return Resultado(True, f"Faltam {tempo} {fase}, rodada {_e['rodada']} de "
                               f"{_e['ciclos']}.", dados=dict(_e), verificado=True)


@plugin.ferramenta(
    descricao="Para o modo foco antes da hora ('para o foco', 'cancela o pomodoro', 'chega "
              "de foco'). Os minutos já focados contam.",
    nivel="avisa", tempo_maximo=3)
def parar_foco() -> Resultado:
    with _trava:
        if not _e.get("ativo"):
            return Resultado(True, "Não tinha foco ligado.", verificado=True)
        _terminar(relogio(), interrompido=True)
    _parar.set()
    return Resultado(True, "Foco desligado. As notificações voltaram.", verificado=True)


@plugin.ferramenta(
    descricao="Diz quanto tempo o usuário focou hoje e na semana ('quanto eu focei hoje?').",
    tempo_maximo=3)
def tempo_focado() -> Resultado:
    h = _historico()
    hoje_min = h.get(hoje(), 0)
    semana = sum(v for k, v in h.items() if k >= _ha_dias(6))
    def falado(m):
        m = int(round(m))
        return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m} minutos"
    if not semana:
        return Resultado(True, "Você ainda não usou o modo foco esta semana.", verificado=True)
    return Resultado(True, f"Hoje: {falado(hoje_min)} de foco. Nos últimos 7 dias: "
                           f"{falado(semana)}.", verificado=True)


def _ha_dias(n: int) -> str:
    from datetime import timedelta
    return (date.fromisoformat(hoje()) - timedelta(days=n)).isoformat()


@plugin.ao_desligar
def desligar():
    with _trava:
        if _e.get("ativo"):
            _terminar(relogio(), interrompido=True)
    _parar.set()
