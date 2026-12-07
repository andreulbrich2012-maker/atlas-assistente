"""Quanto o Atlas gasta de verdade, por dia, em <DADOS>/gastos.json.

Categorias:
  haiku        tokens de cada chamada ao Haiku (response.usage: entrada, saída, cache)
  groq         segundos de áudio transcritos pelo Groq Whisper (cobrado no mínimo 10 s)
  tts          caracteres mandados para a voz (Edge TTS é grátis: só conta)
  claude_code  custo das sessões do Claude Code abertas pelo Atlas (total_cost_usd do log)

Os preços ficam em config/ajustes.py (PRECOS_*), com a data em que foram conferidos.
Nada aqui pode derrubar o Atlas: qualquer erro ao contar só vai para o log.

Formato do arquivo:
  {"dias": {"2026-12-06": {"haiku": {...}, "groq": {...}, ...}},
   "limite_mensal_usd": 5.0 | null,
   "avisos": {"2026-12": [80, 100]},          # avisos de limite já dados no mês
   "claude_vistos": ["<hash da linha result>", ...]}

O núcleo e a janela de ajustes (outro processo) escrevem no mesmo arquivo: cada escrita
trava <DADOS>/gastos.lock (flock) e troca o arquivo de uma vez.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import logging
import threading
import wave
from contextlib import contextmanager
from pathlib import Path

from config import ajustes
from plataforma import sistema as plat_sistema

log = logging.getLogger("atlas.gastos")

CATEGORIAS = ("haiku", "groq", "tts", "claude_code")
# O que sai do bolso de verdade. O Claude Code roda pela assinatura (sem a key da API no
# ambiente), então o total_cost_usd dele é só a estimativa do próprio Claude: aparece à parte
# e não entra no total nem no limite do mês.
COBRADAS = ("haiku", "groq", "tts")


def _groq_gratis() -> bool:
    return bool(getattr(ajustes, "GROQ_GRATIS", False))
NOMES = {"haiku": "Haiku (conversa)", "groq": "Groq (ouvir, grátis)", "tts": "Voz (Edge, grátis)",
         "claude_code": "Claude Code"}
LIMIARES = (80, 100)          # % do limite mensal que gera aviso (uma vez por mês cada)
MAX_VISTOS = 2000             # linhas "result" do Claude Code lembradas para não contar duas vezes

_trava = threading.Lock()
ao_passar_limite: list = []   # funções(porcento: int, gasto_mes: float, limite: float)


# ------------------------------------------------------------------ arquivo
def arquivo() -> Path:
    return Path(ajustes.DADOS) / "gastos.json"


def _vazio() -> dict:
    return {"dias": {}, "limite_mensal_usd": None, "avisos": {}, "claude_vistos": []}


def ler() -> dict:
    try:
        d = json.loads(arquivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _vazio()
    if not isinstance(d, dict):
        return _vazio()
    base = _vazio()
    base.update({k: v for k, v in d.items() if k in base})
    if not isinstance(base["dias"], dict):
        base["dias"] = {}
    return base


@contextmanager
def _mexer():
    """Lê, deixa mudar e grava (com trava entre threads e entre processos)."""
    arq = arquivo()
    arq.parent.mkdir(parents=True, exist_ok=True)
    with _trava, open(arq.with_suffix(".lock"), "a") as lock:
        plat_sistema.travar_arquivo(lock)
        try:
            dados = ler()
            yield dados
            tmp = arq.with_suffix(".tmp")
            tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(arq)
        finally:
            plat_sistema.destravar_arquivo(lock)


def _hoje(quando: dt.date | None = None) -> str:
    return (quando or dt.date.today()).isoformat()


def _somar(dados: dict, categoria: str, valores: dict, dia: str | None = None):
    cat = dados["dias"].setdefault(dia or _hoje(), {}).setdefault(categoria, {})
    for k, v in valores.items():
        cat[k] = round(cat.get(k, 0) + v, 8) if isinstance(v, float) else cat.get(k, 0) + v


# ------------------------------------------------------------------ preços
def preco_anthropic(modelo: str, entrada: int, saida: int, cache_5m: int = 0, cache_1h: int = 0,
                    cache_lido: int = 0) -> float:
    """US$ de uma chamada. Modelo sem preço na tabela: 0 (e avisa no log)."""
    tabela = ajustes.PRECOS_ANTHROPIC.get(modelo)
    if tabela is None:
        log.warning("Sem preço para o modelo %s em config/ajustes.py; contei 0.", modelo)
        return 0.0
    prompt = entrada + cache_5m + cache_1h + cache_lido
    faixa = tabela["normal"]
    if "longo" in tabela and prompt > tabela.get("limite_prompt", float("inf")):
        faixa = tabela["longo"]
    return (entrada * faixa["entrada"] + saida * faixa["saida"] + cache_5m * faixa["cache_5m"]
            + cache_1h * faixa["cache_1h"] + cache_lido * faixa["cache_lido"]) / 1_000_000


def preco_groq(modelo: str, segundos: float) -> tuple[float, float]:
    """(segundos cobrados, US$) de uma transcrição."""
    cobrados = max(float(segundos), ajustes.GROQ_MINIMO_S)
    por_hora = 0.0 if _groq_gratis() else ajustes.PRECOS_GROQ_HORA.get(modelo, 0.0)
    return cobrados, cobrados / 3600 * por_hora


# ------------------------------------------------------------------ registrar
def _campo(obj, nome, padrao=0):
    if obj is None:
        return padrao
    v = obj.get(nome, padrao) if isinstance(obj, dict) else getattr(obj, nome, padrao)
    return padrao if v is None else v


def registrar_anthropic(resposta_ou_usage, modelo: str | None = None, onde: str = ""):
    """Conta uma resposta da API (Message) ou só o usage dela. Nunca levanta erro."""
    try:
        usage = getattr(resposta_ou_usage, "usage", None) or resposta_ou_usage
        if not isinstance(_campo(usage, "input_tokens", None), int):
            return 0.0               # resposta falsa (testes) ou sem usage: nada a contar
        modelo = modelo if isinstance(modelo, str) and modelo else ajustes.MODELO_CONVERSA
        entrada = int(_campo(usage, "input_tokens"))
        saida = int(_campo(usage, "output_tokens"))
        lido = int(_campo(usage, "cache_read_input_tokens"))
        gravado = int(_campo(usage, "cache_creation_input_tokens"))
        detalhe = _campo(usage, "cache_creation", None)
        c1h = int(_campo(detalhe, "ephemeral_1h_input_tokens")) if detalhe is not None else 0
        c5m = gravado - c1h if gravado >= c1h else int(_campo(detalhe, "ephemeral_5m_input_tokens"))
        usd = preco_anthropic(modelo, entrada, saida, c5m, c1h, lido)
        with _mexer() as dados:
            _somar(dados, "haiku", {"chamadas": 1, "entrada": entrada, "saida": saida,
                                    "cache_gravado": c5m + c1h, "cache_lido": lido, "usd": float(usd)})
        _conferir_limite()
        return usd
    except Exception:
        log.exception("Não consegui contar o gasto do Haiku (%s)", onde)
        return 0.0


def duracao_wav(wav: bytes) -> float:
    """Segundos de um WAV em bytes (0 se não der para ler)."""
    try:
        with wave.open(io.BytesIO(wav)) as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:
        return 0.0


def registrar_groq(segundos: float, modelo: str | None = None):
    try:
        modelo = modelo or ajustes.MODELO_TRANSCRICAO
        cobrados, usd = preco_groq(modelo, segundos)
        with _mexer() as dados:
            _somar(dados, "groq", {"chamadas": 1, "segundos": float(segundos),
                                   "segundos_cobrados": float(cobrados), "usd": float(usd)})
        _conferir_limite()
        return usd
    except Exception:
        log.exception("Não consegui contar o gasto do Groq")
        return 0.0


def registrar_tts(caracteres: int):
    try:
        with _mexer() as dados:
            _somar(dados, "tts", {"chamadas": 1, "caracteres": int(caracteres),
                                  "usd": float(caracteres * ajustes.PRECO_TTS / 1_000_000)})
    except Exception:
        log.exception("Não consegui contar os caracteres da voz")


# ------------------------------------------------------------------ Claude Code (logs stream-json)
def custos_do_log(caminho) -> list[tuple[str, float]]:
    """[(hash da linha, total_cost_usd)] de cada linha "result" do log .jsonl."""
    saida = []
    try:
        with open(caminho, "rb") as f:
            linhas = f.read().splitlines()
    except OSError:
        return saida
    for linha in linhas:
        if b'"result"' not in linha or b"total_cost_usd" not in linha:
            continue
        try:
            d = json.loads(linha)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("type") == "result":
            custo = d.get("total_cost_usd")
            if isinstance(custo, (int, float)) and custo > 0:
                saida.append((hashlib.sha1(linha).hexdigest()[:16], float(custo)))
    return saida


def contar_claude_code(tarefas: list | None = None) -> float:
    """Soma ao dia de hoje o custo das sessões do Claude Code que ainda não foram contadas.
    Cada "result" é uma rodada (pedir ou continuar); quem já foi visto não conta de novo."""
    try:
        if tarefas is None:
            from executor.ferramentas import claude_trabalhos
            tarefas = claude_trabalhos.ler_registro()
        achados = []
        for t in tarefas:
            if t.get("log"):
                achados += custos_do_log(t["log"])
        if not achados:
            return 0.0
        novo = 0.0
        with _mexer() as dados:
            vistos = list(dados.get("claude_vistos") or [])
            ja = set(vistos)
            sessoes = 0
            for h, custo in achados:
                if h in ja:
                    continue
                ja.add(h)
                vistos.append(h)
                novo += custo
                sessoes += 1
            if sessoes:
                _somar(dados, "claude_code", {"sessoes": sessoes, "usd": float(novo)})
            dados["claude_vistos"] = vistos[-MAX_VISTOS:]
        if novo:
            _conferir_limite()
        return novo
    except Exception:
        log.exception("Não consegui contar o custo das sessões do Claude Code")
        return 0.0


# ------------------------------------------------------------------ resumos
def _usd_dia(dia: dict) -> float:
    return sum(float(c.get("usd", 0) or 0) for c in dia.values() if isinstance(c, dict))


def periodo_datas(periodo: str, hoje: dt.date | None = None) -> tuple[dt.date, dt.date, str]:
    """(início, fim, nome falado) de 'hoje', 'ontem', 'semana', 'mes', 'mes_passado', 'total'."""
    hoje = hoje or dt.date.today()
    p = (periodo or "hoje").strip().lower().replace("ê", "e").replace(" ", "_")
    if p == "ontem":
        d = hoje - dt.timedelta(days=1)
        return d, d, "ontem"
    if p in ("semana", "7_dias", "esta_semana"):
        return hoje - dt.timedelta(days=6), hoje, "nos últimos sete dias"
    if p in ("mes", "este_mes", "mes_atual"):
        return hoje.replace(day=1), hoje, "este mês"
    if p in ("mes_passado", "ultimo_mes"):
        fim = hoje.replace(day=1) - dt.timedelta(days=1)
        return fim.replace(day=1), fim, "no mês passado"
    if p in ("total", "tudo", "sempre"):
        return dt.date(2000, 1, 1), hoje, "desde que comecei a contar"
    return hoje, hoje, "hoje"


def resumo(inicio: dt.date, fim: dt.date, dados: dict | None = None) -> dict:
    """{"usd", "por_categoria": {cat: usd}, "dias_com_uso", "haiku": {...}, "groq": {...}, "tts": {...}}"""
    dados = dados if dados is not None else ler()
    total = {c: 0.0 for c in CATEGORIAS}
    detalhes = {c: {} for c in CATEGORIAS}
    dias = 0
    for nome, dia in dados["dias"].items():
        try:
            d = dt.date.fromisoformat(nome)
        except ValueError:
            continue
        if not (inicio <= d <= fim) or not isinstance(dia, dict):
            continue
        dias += 1
        for cat, valores in dia.items():
            if cat not in total or not isinstance(valores, dict):
                continue
            if not (cat == "groq" and _groq_gratis()):     # plano grátis: os dias antigos também
                total[cat] += float(valores.get("usd", 0) or 0)
            for k, v in valores.items():
                if isinstance(v, (int, float)):
                    detalhes[cat][k] = detalhes[cat].get(k, 0) + v
    return {"usd": sum(total[c] for c in COBRADAS), "por_categoria": total, "dias_com_uso": dias,
            **detalhes}


def painel(hoje: dt.date | None = None, dados: dict | None = None) -> dict:
    """O que a janela de ajustes mostra: hoje, mês, média por dia, categorias e limite."""
    hoje = hoje or dt.date.today()
    dados = dados if dados is not None else ler()
    r_hoje = resumo(hoje, hoje, dados)
    r_mes = resumo(hoje.replace(day=1), hoje, dados)
    limite = dados.get("limite_mensal_usd")
    limite = float(limite) if isinstance(limite, (int, float)) and limite > 0 else None
    return {"hoje": r_hoje["usd"], "mes": r_mes["usd"], "media_dia": r_mes["usd"] / hoje.day,
            "por_categoria": r_mes["por_categoria"], "mes_detalhes": r_mes, "limite": limite,
            "porcento": (100 * r_mes["usd"] / limite) if limite else None}


def definir_limite(usd: float | None):
    """Limite mensal em US$ (None ou 0 = sem limite)."""
    with _mexer() as dados:
        dados["limite_mensal_usd"] = float(usd) if usd and usd > 0 else None


def _conferir_limite(hoje: dt.date | None = None):
    """Passou de 80% ou 100% do limite do mês? Avisa uma vez só por limiar."""
    hoje = hoje or dt.date.today()
    mes = hoje.strftime("%Y-%m")
    disparar = []
    with _mexer() as dados:
        limite = dados.get("limite_mensal_usd")
        if not isinstance(limite, (int, float)) or limite <= 0:
            return
        gasto = resumo(hoje.replace(day=1), hoje, dados)["usd"]
        dados.setdefault("avisos", {})
        feitos = dados["avisos"].setdefault(mes, [])
        for lim in LIMIARES:
            if 100 * gasto >= lim * limite and lim not in feitos:
                feitos.append(lim)
                disparar.append(lim)
    if disparar:
        lim = max(disparar)       # passou dos dois de uma vez: só o maior
        for f in list(ao_passar_limite):
            try:
                f(lim, gasto, float(limite))
            except Exception:
                log.exception("aviso de limite")


# ------------------------------------------------------------------ texto falado
def dinheiro(usd: float) -> str:
    """'quatro centavos de dólar' fica longo: o Haiku lê '0,04 dólar' bem; aqui formato curto."""
    if usd < 0.01:
        return "menos de um centavo de dólar"
    return f"{usd:.2f}".replace(".", ",") + " dólares"


def frase_periodo(periodo: str = "hoje", hoje: dt.date | None = None) -> tuple[str, dict]:
    ini, fim, nome = periodo_datas(periodo, hoje)
    r = resumo(ini, fim)
    partes = [f"{NOMES[c].split(' (')[0]} {dinheiro(r['por_categoria'][c])}" for c in COBRADAS
              if r["por_categoria"][c] >= 0.005]
    frase = f"Gastei {dinheiro(r['usd'])} {nome}."
    if len(partes) > 1:
        frase += " " + "; ".join(partes) + "."
    estimativa = r["por_categoria"]["claude_code"]
    if estimativa >= 0.005:
        frase += (f" O Claude Code pela assinatura daria {dinheiro(estimativa)}, mas não é "
                  "cobrado à parte.")
    return frase, r
