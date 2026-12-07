"""Vigia do PC: avisa por voz, com calma, quando o PC está quente ou pesado demais.

A cada INTERVALO segundos lê temperatura, carga e memória (plataforma.sensores; no Linux só
arquivos do kernel: /sys/class/hwmon, /proc/loadavg, /proc/meminfo) e só quando vai avisar
olha os processos (duas fotos com 1 s) para dizer QUEM está pesando, pelo nome amigável
("o Google Chrome", "o Minecraft").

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
import re
import threading
import time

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
# Quem lê a temperatura, a carga, a memória e os processos é a camada de plataforma:
# /sys e /proc no Linux (o código de antes), psutil no Windows.
from plataforma.sensores import Sensores  # noqa: E402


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
