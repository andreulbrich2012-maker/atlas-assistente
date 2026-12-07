"""Hora e data, uso de CPU e memória, temperatura do processador."""
import time
from pathlib import Path

from executor.contrato import Ferramenta, Nivel, Resultado

DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]
QUENTE = 85.0        # graus: acima disso o Atlas avisa
SEM_PARAMETROS = {"type": "object", "properties": {}, "required": []}


def hora_data() -> Resultado:
    t = time.localtime()
    msg = (f"São {t.tm_hour}:{t.tm_min:02d} de {DIAS[t.tm_wday]}, "
           f"{t.tm_mday} de {MESES[t.tm_mon - 1]} de {t.tm_year}.")
    return Resultado(True, msg, dados={"iso": time.strftime("%Y-%m-%dT%H:%M:%S", t)},
                     verificado=True)


def _ler_cpu():
    campos = Path("/proc/stat").read_text().splitlines()[0].split()[1:]
    valores = [int(v) for v in campos]
    ocioso = valores[3] + (valores[4] if len(valores) > 4 else 0)
    return sum(valores), ocioso


def uso_cpu(intervalo: float = 0.4) -> float:
    total1, ocioso1 = _ler_cpu()
    time.sleep(intervalo)
    total2, ocioso2 = _ler_cpu()
    dt = total2 - total1
    return 0.0 if dt <= 0 else round(100.0 * (1 - (ocioso2 - ocioso1) / dt), 1)


def uso_memoria() -> dict:
    info = {}
    for linha in Path("/proc/meminfo").read_text().splitlines():
        chave, valor = linha.split(":", 1)
        info[chave] = int(valor.split()[0])            # kB
    total = info["MemTotal"]
    livre = info.get("MemAvailable", info.get("MemFree", 0))
    return {"total_gb": round(total / 1048576, 1), "usada_gb": round((total - livre) / 1048576, 1),
            "porcento": round(100.0 * (total - livre) / total)}


def uso_pc() -> Resultado:
    cpu = uso_cpu()
    mem = uso_memoria()
    msg = (f"O processador está em {round(cpu)} por cento e a memória em {mem['porcento']} "
           f"por cento, {str(mem['usada_gb']).replace('.', ',')} de "
           f"{str(mem['total_gb']).replace('.', ',')} gigas.")
    return Resultado(True, msg, dados={"cpu": cpu, "memoria": mem}, verificado=True)


def ler_temperaturas(base: Path = Path("/sys/class/thermal")) -> dict:
    """{tipo da zona: graus}. Ex.: {'x86_pkg_temp': 67.0, 'acpitz': 27.8}"""
    temps = {}
    for zona in sorted(base.glob("thermal_zone*")):
        try:
            tipo = (zona / "type").read_text().strip()
            graus = int((zona / "temp").read_text().strip()) / 1000.0
        except (OSError, ValueError):
            continue
        if -20 < graus < 150:
            temps[tipo] = round(graus, 1)
    return temps


def temperatura() -> Resultado:
    temps = ler_temperaturas()
    if not temps:
        return Resultado(False, "Não consegui ler a temperatura deste PC.")
    # a zona do processador é a que interessa; senão, a mais quente
    graus = temps.get("x86_pkg_temp") or max(temps.values())
    msg = f"O processador está a {round(graus)} graus."
    if graus >= QUENTE:
        msg += " Está bem quente. Melhor fechar coisas pesadas."
    return Resultado(True, msg, dados={"graus": graus, "zonas": temps}, verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="ver_hora_data",
        descricao="Diz a hora certa, o dia da semana e a data de hoje.",
        parametros=SEM_PARAMETROS, nivel=Nivel.LIVRE, funcao=hora_data,
        tempo_maximo=3, tags=["sistema"]),
    Ferramenta(
        nome="ver_uso_pc",
        descricao="Mostra quanto o processador (CPU) e a memória RAM estão sendo usados agora.",
        parametros=SEM_PARAMETROS, nivel=Nivel.LIVRE, funcao=uso_pc,
        tempo_maximo=5, tags=["sistema"]),
    Ferramenta(
        nome="ver_temperatura",
        descricao="Diz a temperatura do processador. Use quando perguntarem se o PC está quente.",
        parametros=SEM_PARAMETROS, nivel=Nivel.LIVRE, funcao=temperatura,
        tempo_maximo=3, tags=["sistema"]),
]
