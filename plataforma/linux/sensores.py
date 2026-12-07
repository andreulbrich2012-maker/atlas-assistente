"""Linux: sensores do vigia do PC lendo só arquivos do kernel (/sys e /proc)."""
from __future__ import annotations

import os
import time
from pathlib import Path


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
            from vigia.pc import nome_amigavel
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
