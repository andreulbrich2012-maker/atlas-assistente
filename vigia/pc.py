"""Vigia do PC: avisa por voz, com calma, quando o PC está quente ou pesado demais.

A cada INTERVALO segundos lê só arquivos do kernel (nada instalado, nada de polling pesado):
  /sys/class/hwmon/*/temp*_input   temperatura do processador (coretemp "Package id 0",
                                   k10temp "Tctl"/"Tdie"); sem hwmon, /sys/class/thermal
  /proc/loadavg                    carga do último minuto (comparada ao número de núcleos)
  /proc/meminfo                    memória usada (MemTotal - MemAvailable)
e só quando vai avisar olha /proc/<pid>/stat (duas fotos com 1 s) para dizer QUEM está pesando,
pelo nome amigável ("o Google Chrome", "o Minecraft").

Quando avisa:
  - processador acima de QUENTE (85 °C) por mais de 1 min;
  - carga acima de CARGA_ALTA × núcleos ou memória acima de MEMORIA_ALTA por mais de 2 min;
  - PERIGO (95 °C) por ~15 s: avisa mesmo em jogo de tela cheia e no horário silencioso.
Depois de um aviso, espera COOLDOWN (25 min) antes de avisar de novo (perigo: COOLDOWN_PERIGO).
Não avisa no horário silencioso (preferencias.json "silencio"), a não ser que ele esteja usando
o Atlas agora, nem com algo em tela cheia (jogo, filme), a não ser que seja perigo.

Ferramenta como_esta_o_pc: ele pergunta "como está o PC?" e ouve temperatura, carga, memória
e quem mais está usando.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from pathlib import Path

from executor.contrato import Ferramenta, Nivel, Resultado

log = logging.getLogger("atlas.vigia")

INTERVALO = 20.0          # s entre leituras
QUENTE = 85.0             # °C
PERIGO = 95.0             # °C
TEMPO_QUENTE = 60.0       # s acima de QUENTE para avisar
TEMPO_PERIGO = 15.0       # s acima de PERIGO para avisar (duas leituras seguidas)
TEMPO_PESADO = 120.0      # s com carga/memória alta para avisar
CARGA_ALTA = 1.0          # carga de 1 min ÷ núcleos
MEMORIA_ALTA = 0.92       # fração da memória usada
COOLDOWN = 25 * 60.0      # s entre avisos
COOLDOWN_PERIGO = 10 * 60.0

# ---------------- nomes amigáveis ----------------
_NOMES = [
    (r"^(chrome|chromium|google-chrome)", "o Google Chrome"),
    (r"^(firefox|isolated web co|web content|privileged cont|rdd process|socket process)", "o Firefox"),
    (r"^(blender)", "o Blender"),
    (r"^(godot)", "o Godot"),
    (r"^(code|code-oss)$", "o VS Code"),
    (r"^(steam|steamwebhelper)", "a Steam"),
    (r"^(sober)", "o Roblox"),
    (r"^(claude)", "o app do Claude"),
    (r"^(obs)", "o OBS"),
    (r"^(ffmpeg)", "uma conversão de vídeo (ffmpeg)"),
    (r"^(kdenlive|melt)", "o Kdenlive"),
    (r"^(gimp)", "o GIMP"),
    (r"^(krita)", "o Krita"),
    (r"^(discord)", "o Discord"),
    (r"^(spotify)", "o Spotify"),
    (r"^(ollama)", "o Ollama (IA local)"),
    (r"^(gnome-shell)$", "a interface do Ubuntu"),
    (r"^(xwayland)$", "o Xwayland"),
    (r"^(nautilus)$", "o gerenciador de arquivos"),
    (r"^(tracker-miner|localsearch)", "a indexação de arquivos do Ubuntu"),
    (r"^(snapd|snap)$", "a atualização de apps (snap)"),
    (r"^(packagekitd|apt|apt-get|dpkg|unattended-upgr)", "as atualizações do sistema"),
    (r"(wine|\.exe$)", "um programa do Windows (Wine)"),
]
_NOMES = [(re.compile(p, re.I), n) for p, n in _NOMES]


def nome_amigavel(comm: str, cmdline: str = "") -> str:
    """'chrome' -> 'o Google Chrome'; java com minecraft -> 'o Minecraft'; o Atlas -> 'o próprio Atlas'."""
    c = (comm or "").strip()
    linha = (cmdline or "").lower()
    if c.lower() == "atlas" or "nucleo.atlas" in linha:
        return "o próprio Atlas"
    if c.lower().startswith("java"):
        if "minecraft" in linha or "lwjgl" in linha:
            return "o Minecraft"
        return "um programa em Java"
    if c.lower().startswith("python"):
        if "nucleo.principal" in linha or "nucleo/principal" in linha:
            return "o próprio Atlas"
        return "um programa em Python"
    if c.lower() in ("node", "nodejs"):
        return "um programa em Node"
    for padrao, nome in _NOMES:
        if padrao.search(c):
            return nome
    return c or "um programa"


# ---------------- sensores ----------------
class Sensores:
    """Lê /sys e /proc. As pastas mudam nos testes (leituras falsas)."""

    def __init__(self, hwmon="/sys/class/hwmon", thermal="/sys/class/thermal", proc="/proc",
                 nucleos: int | None = None):
        self.hwmon, self.thermal, self.proc = Path(hwmon), Path(thermal), Path(proc)
        self.nucleos = nucleos or os.cpu_count() or 1
        self._pagina = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
        self._tique = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100

    @staticmethod
    def _ler(p: Path) -> str:
        try:
            return p.read_text().strip()
        except OSError:
            return ""

    def temperaturas(self) -> dict:
        """{'cpu': 49.0, 'Core 0': 48.0, 'nvme': 43.9, 'pch_cometlake': 58.0, ...} em °C."""
        out = {}
        for d in sorted(self.hwmon.glob("hwmon*")):
            chip = self._ler(d / "name")
            for f in sorted(d.glob("temp*_input")):
                try:
                    graus = int(self._ler(f)) / 1000.0
                except ValueError:
                    continue
                if not -20 < graus < 150:
                    continue
                rotulo = self._ler(f.with_name(f.name.replace("_input", "_label")))
                if chip in ("coretemp", "k10temp", "zenpower", "cpu_thermal") and (
                        rotulo in ("Package id 0", "Tctl", "Tdie") or (not rotulo and "cpu" not in out)):
                    out["cpu"] = max(graus, out.get("cpu", -99)) if rotulo != "Tdie" else graus
                elif chip in ("coretemp",) and rotulo.startswith("Core"):
                    out[rotulo] = graus
                elif chip == "nvme":
                    out.setdefault("nvme", graus)       # "Composite" vem primeiro
                elif chip:
                    out.setdefault(chip, graus)
        if "cpu" not in out:
            zonas = {}
            for z in sorted(self.thermal.glob("thermal_zone*")):
                try:
                    zonas[self._ler(z / "type")] = int(self._ler(z / "temp")) / 1000.0
                except ValueError:
                    continue
            if zonas:
                out["cpu"] = zonas.get("x86_pkg_temp") or zonas.get("cpu-thermal") or max(zonas.values())
            cores = [v for k, v in out.items() if k.startswith("Core")]
            if cores and "cpu" not in out:
                out["cpu"] = max(cores)
        return out

    def carga(self) -> float:
        try:
            return float(self._ler(self.proc / "loadavg").split()[0])
        except (IndexError, ValueError):
            return 0.0

    def memoria(self) -> dict:
        """{'total_gb', 'livre_gb', 'usada': fração}"""
        campos = {}
        for linha in self._ler(self.proc / "meminfo").splitlines():
            nome, _, resto = linha.partition(":")
            try:
                campos[nome] = int(resto.split()[0]) / (1024 * 1024)
            except (IndexError, ValueError):
                pass
        total = campos.get("MemTotal", 0.0)
        livre = campos.get("MemAvailable", campos.get("MemFree", 0.0))
        return {"total_gb": round(total, 1), "livre_gb": round(livre, 1),
                "usada": round(1 - livre / total, 3) if total else 0.0}

    def _foto(self) -> dict:
        """{pid: (comm, ticks de CPU, bytes de memória)}"""
        foto = {}
        for d in self.proc.iterdir() if self.proc.exists() else []:
            if not d.name.isdigit():
                continue
            stat = self._ler(d / "stat")
            if not stat:
                continue
            abre, fecha = stat.find("("), stat.rfind(")")
            comm = stat[abre + 1:fecha]
            campos = stat[fecha + 2:].split()
            try:
                ticks = int(campos[11]) + int(campos[12])         # utime + stime
                rss = int(campos[21]) * self._pagina                # rss em páginas
            except (IndexError, ValueError):
                continue
            foto[d.name] = (comm, ticks, rss)
        return foto

    def processos(self, espera: float = 1.0, dormir=time.sleep) -> list:
        """Quem está usando o PC, juntando por nome amigável:
        [{'nome', 'cpu' (% de UM núcleo), 'mem_gb'}] do que mais usa CPU ao que menos."""
        antes = self._foto()
        dormir(espera)
        depois = self._foto()
        grupos: dict = {}
        cmd_cache: dict = {}
        for pid, (comm, ticks, rss) in depois.items():
            delta = ticks - antes[pid][1] if pid in antes and antes[pid][0] == comm else 0
            precisa_cmd = comm.lower().startswith(("java", "python", "node"))
            if precisa_cmd and pid not in cmd_cache:
                cmd_cache[pid] = self._ler(self.proc / pid / "cmdline").replace("\x00", " ")
            nome = ("o próprio Atlas" if pid == str(os.getpid())
                    else nome_amigavel(comm, cmd_cache.get(pid, "")))
            g = grupos.setdefault(nome, {"nome": nome, "cpu": 0.0, "mem_gb": 0.0})
            g["cpu"] += 100.0 * delta / self._tique / max(espera, 0.01)
            g["mem_gb"] += rss / 1024 ** 3
        lista = [dict(g, cpu=round(g["cpu"]), mem_gb=round(g["mem_gb"], 1)) for g in grupos.values()]
        return sorted(lista, key=lambda g: (-g["cpu"], -g["mem_gb"]))

    def leitura(self) -> dict:
        t = self.temperaturas()
        carga = self.carga()
        return {"cpu_graus": t.get("cpu"), "temperaturas": t, "carga": carga,
                "nucleos": self.nucleos, "carga_frac": round(carga / self.nucleos, 2),
                "memoria": self.memoria()}


# ---------------- frases ----------------
def _graus(g) -> str:
    return f"{round(g)} graus"


def _gb(g: float) -> str:
    return f"{g:.1f}".replace(".", ",") + " giga"


def mensagem(problema: str, l: dict, procs: list) -> str:
    if problema == "memoria":
        procs = sorted(procs, key=lambda p: -p["mem_gb"])
    top = procs[0] if procs else None
    if problema == "perigo":
        quem = f" Quem mais está puxando é {top['nome']}." if top else ""
        return (f"Atenção: o processador chegou a {_graus(l['cpu_graus'])}, quente demais.{quem} "
                "Salva o que estiver fazendo e fecha alguma coisa pesada.")
    if problema == "quente":
        quem = f" Quem mais está puxando é {top['nome']}." if top else ""
        return (f"Ei, o PC está esquentando: o processador está a {_graus(l['cpu_graus'])} faz mais de "
                f"um minuto.{quem} Se der, fecha alguma coisa.")
    if problema == "memoria":
        quem = f" Quem mais ocupa é {top['nome']}, com {_gb(top['mem_gb'])}." if top else ""
        return (f"A memória do PC está quase cheia, {round(l['memoria']['usada'] * 100)} por cento usada."
                f"{quem} Fechar alguma coisa deixa ele mais leve.")
    quem = f" Quem mais está pesando é {top['nome']}." if top else ""
    return f"O PC está bem carregado faz uns minutos.{quem} Se estiver lento, vale fechar alguma coisa."


# ---------------- vigia ----------------
class Vigia:
    def __init__(self, avisar, sensores: Sensores | None = None, relogio=time.time,
                 em_tela_cheia=lambda: False, silencio=lambda: False, acordado=lambda: False,
                 intervalo: float = INTERVALO, espera_processos: float = 1.0):
        self.avisar = avisar                    # avisar(frase): fala (pode demorar)
        self.sensores = sensores or Sensores()
        self.relogio = relogio
        self.em_tela_cheia = em_tela_cheia      # algo em tela cheia (jogo, filme)?
        self.silencio = silencio                # horário silencioso agora?
        self.acordado = acordado                # ele está usando o Atlas agora?
        self.intervalo = intervalo
        self.espera_processos = espera_processos
        self._desde: dict = {}                  # condição -> desde quando está valendo
        self._ultimo = None                     # instante do último aviso
        self._ultimo_perigo = None
        self._parar = threading.Event()
        self._thread = None
        self.ultima_leitura = None

    def _segurar(self, nome: str, vale: bool, agora: float) -> float:
        """Há quantos segundos a condição vale (0 se não vale)."""
        if not vale:
            self._desde.pop(nome, None)
            return 0.0
        return agora - self._desde.setdefault(nome, agora)

    def problema(self, l: dict, agora: float) -> str | None:
        g = l.get("cpu_graus")
        perigo = self._segurar("perigo", g is not None and g >= PERIGO, agora)
        quente = self._segurar("quente", g is not None and g >= QUENTE, agora)
        memoria = self._segurar("memoria", l["memoria"]["usada"] >= MEMORIA_ALTA, agora)
        carga = self._segurar("carga", l["carga_frac"] >= CARGA_ALTA, agora)
        if g is not None and g >= PERIGO and perigo >= TEMPO_PERIGO:
            return "perigo"
        if quente >= TEMPO_QUENTE:
            return "quente"
        if memoria >= TEMPO_PESADO:
            return "memoria"
        if carga >= TEMPO_PESADO:
            return "carga"
        return None

    def passo(self) -> str | None:
        """Uma leitura. Devolve a frase se avisou."""
        agora = self.relogio()
        l = self.sensores.leitura()
        self.ultima_leitura = l
        p = self.problema(l, agora)
        if p is None:
            return None
        urgente = p == "perigo"
        if urgente:
            if self._ultimo_perigo is not None and agora - self._ultimo_perigo < COOLDOWN_PERIGO:
                return None
        else:
            if self._ultimo is not None and agora - self._ultimo < COOLDOWN:
                return None
            if self._chamar(self.em_tela_cheia):
                return None                       # jogando/vendo filme: só avisa se for perigo
            if self._chamar(self.silencio) and not self._chamar(self.acordado):
                return None                       # dormindo
        procs = []
        try:
            procs = [x for x in self.sensores.processos(self.espera_processos) if x["nome"] != "o próprio Atlas"]
        except Exception:
            log.exception("vigia: não consegui ver os processos")
        frase = mensagem(p, l, procs)
        self._ultimo = agora
        if urgente:
            self._ultimo_perigo = agora
        log.info("vigia: %s (%s)", p, l)
        try:
            self.avisar(frase)
        except Exception:
            log.exception("vigia: erro ao avisar")
        return frase

    @staticmethod
    def _chamar(f) -> bool:
        try:
            return bool(f())
        except Exception:
            return False

    def iniciar(self):
        if self._thread and self._thread.is_alive():
            return
        self._parar.clear()
        self._thread = threading.Thread(target=self._laco, daemon=True, name="vigia-pc")
        self._thread.start()

    def parar(self):
        self._parar.set()

    def _laco(self):
        while not self._parar.wait(self.intervalo):
            try:
                self.passo()
            except Exception:
                log.exception("vigia: erro na leitura")


def tela_cheia_da_ilha() -> bool:
    """Algum monitor em tela cheia (pela extensão do GNOME, via ilha)?"""
    try:
        from hud.ilha.janela import ilha_atual
        ilha = ilha_atual()
        estado = ilha.tela_cheia.estado if ilha is not None and ilha.tela_cheia is not None else None
    except Exception:
        return False
    if not isinstance(estado, dict):
        return False
    return any(isinstance(m, dict) and m.get("tela_cheia") for m in estado.get("monitores") or [])


# ---------------- ferramenta ----------------
def _nivel_carga(frac: float) -> str:
    if frac < 0.3:
        return "tranquilo"
    if frac < 0.7:
        return "com uso médio"
    if frac < 1.0:
        return "bem ocupado"
    return "sobrecarregado"


def como_esta_o_pc(sensores: Sensores | None = None) -> Resultado:
    s = sensores or Sensores()
    l = s.leitura()
    procs = s.processos(1.0)
    partes = []
    g = l["cpu_graus"]
    if g is not None:
        estado = "perigoso" if g >= PERIGO else "quente" if g >= QUENTE else "morno" if g >= 70 else "tranquilo"
        partes.append(f"O processador está a {_graus(g)}, {estado}.")
    m = l["memoria"]
    partes.append(f"A carga está {_nivel_carga(l['carga_frac'])} e a memória está "
                  f"{round(m['usada'] * 100)} por cento usada, sobrando {_gb(m['livre_gb'])}.")
    outros = [p for p in procs if p["nome"] != "o próprio Atlas"]
    if outros and outros[0]["cpu"] >= 15:
        partes.append(f"Quem mais usa o processador agora é {outros[0]['nome']}.")
    por_mem = sorted(outros, key=lambda p: -p["mem_gb"])
    if por_mem and por_mem[0]["mem_gb"] >= 0.5:
        partes.append(f"Quem mais ocupa memória é {por_mem[0]['nome']}, com {_gb(por_mem[0]['mem_gb'])}.")
    if g is not None and g >= QUENTE or l["carga_frac"] >= CARGA_ALTA or m["usada"] >= MEMORIA_ALTA:
        partes.append("Se estiver lento, fecha alguma coisa.")
    return Resultado(True, " ".join(partes), dados={**l, "processos": procs[:5]}, verificado=True)


FERRAMENTAS = [
    Ferramenta(
        nome="como_esta_o_pc",
        descricao="Diz como o PC está agora: temperatura do processador, carga, memória e qual "
                  "programa está pesando mais. Ex.: 'como está o PC?', 'o PC tá quente?', "
                  "'por que o PC tá lento?'.",
        parametros={"type": "object", "properties": {}, "required": []},
        nivel=Nivel.LIVRE, funcao=como_esta_o_pc, tempo_maximo=10.0, tags=["sistema"]),
]
