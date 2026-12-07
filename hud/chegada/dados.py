"""Junta os dados reais que a animação da chegada mostra nos painéis.

Tudo é lido na hora (CPU, memória, temperatura, agenda) e vira um dicionário simples
que vai para a página. Se alguma leitura falhar, o painel mostra zero ou "—": a
animação nunca deixa de rodar por causa de um dado.
"""
import logging
import time
from pathlib import Path

log = logging.getLogger("atlas.chegada")

DIAS_CURTOS = ["SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM"]
TIPOS = {"timer": "Timer", "alarme": "Alarme", "lembrete": "Lembrete", "compromisso": "Compromisso"}
SEMANA = 7 * 86400


def _seguro(funcao, padrao):
    try:
        return funcao()
    except Exception:
        log.exception("Dado da chegada não lido")
        return padrao


def _data_hoje() -> str:
    from executor.ferramentas.sistema import DIAS, MESES
    t = time.localtime()
    return f"{DIAS[t.tm_wday]}, {t.tm_mday} de {MESES[t.tm_mon - 1]} de {t.tm_year}".upper()


def _temperatura() -> float:
    from executor.ferramentas.sistema import ler_temperaturas
    temps = ler_temperaturas()
    return temps.get("x86_pkg_temp") or (max(temps.values()) if temps else 0.0)


def _eventos(agora: float) -> list:
    from tempo import banco
    from tempo.horas import agora as agora_local, de_epoca
    hoje = agora_local().date()
    saida = []
    for ev in banco.pendentes(desde=agora, ate=agora + SEMANA)[:4]:
        d = de_epoca(ev["quando"])
        dif = (d.date() - hoje).days
        dia = "HOJE" if dif == 0 else "AMANHÃ" if dif == 1 else f"{DIAS_CURTOS[d.weekday()]} {d:%d/%m}"
        saida.append({"quando": f"{d:%H:%M}", "tipo": dia,
                      "texto": ev.get("texto") or TIPOS.get(ev["tipo"], ev["tipo"])})
    return saida


def _ligado_ha() -> str:
    seg = float(Path("/proc/uptime").read_text().split()[0])
    h, m = int(seg // 3600), int(seg % 3600 // 60)
    return f"{h} H {m:02d} MIN" if h else f"{m} MIN"


def coletar(saiu_em, duracao: float = 20.0, nome: str = "") -> dict:
    """saiu_em: instante (time.time()) em que a pessoa saiu, ou None. nome: o do perfil (pode ser vazio)."""
    from executor.ferramentas import sistema
    from tempo.horas import falar_duracao

    agora = time.time()
    fora = max(0.0, agora - saiu_em) if saiu_em else 0.0
    cpu = _seguro(lambda: sistema.uso_cpu(0.3), 0.0)
    mem = _seguro(sistema.uso_memoria, {"porcento": 0, "usada_gb": 0, "total_gb": 0})
    temp = _seguro(_temperatura, 0.0)
    eventos = _seguro(lambda: _eventos(agora), [])

    n = len(eventos)
    log_linhas = [
        ["NÚCLEO", "OK"],
        ["OUVIDO", "OK"],
        ["VOZ", "OK"],
        ["AGENDA", f"{n} EVENTO" + ("" if n == 1 else "S")],
        ["TEMPERATURA", "ALTA", 1] if temp >= 85 else ["TEMPERATURA", "NORMAL"],
        ["MEMÓRIA", "CHEIA", 1] if mem["porcento"] >= 90 else ["MEMÓRIA", "OK"],
    ]
    return {
        "duracao": duracao,
        "nome": nome,
        "data": _seguro(_data_hoje, ""),
        "fora_seg": round(fora),
        "fora_texto": falar_duracao(fora) if fora >= 1 else "",
        "saiu": time.strftime("%H:%M", time.localtime(saiu_em)) if saiu_em else "—",
        "cpu": cpu,
        "ram_pct": mem["porcento"],
        "temp": temp,
        "eventos": eventos,
        "log": log_linhas,
        "uptime": _seguro(_ligado_ha, "—"),
    }
