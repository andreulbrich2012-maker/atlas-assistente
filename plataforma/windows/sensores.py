"""Windows: sensores do vigia do PC pelo psutil. Temperatura só quando o Windows deixa
(plataforma.windows.sistema.temperaturas, pela WMI)."""
from __future__ import annotations

import os
import time

import psutil


class Sensores:
    def __init__(self, *_pastas, nucleos: int | None = None, **_kw):
        self.nucleos = nucleos or os.cpu_count() or 1
        psutil.getloadavg()          # no Windows a média começa a ser contada na 1ª chamada

    def temperaturas(self) -> dict:
        from plataforma.windows.sistema import temperaturas
        t = temperaturas()
        return {"cpu": t["x86_pkg_temp"]} if "x86_pkg_temp" in t else {}

    def carga(self) -> float:
        try:
            return float(psutil.getloadavg()[0])
        except (OSError, AttributeError):
            return psutil.cpu_percent(interval=None) / 100.0 * self.nucleos

    def memoria(self) -> dict:
        m = psutil.virtual_memory()
        total, livre = m.total / 1024 ** 3, m.available / 1024 ** 3
        return {"total_gb": round(total, 1), "livre_gb": round(livre, 1),
                "usada": round(1 - livre / total, 3) if total else 0.0}

    @staticmethod
    def _foto() -> dict:
        foto = {}
        for p in psutil.process_iter(["name", "cpu_times", "memory_info"]):
            try:
                t, m = p.info["cpu_times"], p.info["memory_info"]
                if t is None or m is None:
                    continue
                foto[p.pid] = (p.info["name"] or "", t.user + t.system, m.rss)
            except psutil.Error:
                continue
        return foto

    def processos(self, espera: float = 1.0, dormir=time.sleep) -> list:
        from vigia.pc import nome_amigavel
        antes = self._foto()
        dormir(espera)
        depois = self._foto()
        grupos: dict = {}
        for pid, (nome_exe, cpu, rss) in depois.items():
            delta = cpu - antes[pid][1] if pid in antes and antes[pid][0] == nome_exe else 0
            comm = nome_exe[:-4] if nome_exe.lower().endswith(".exe") else nome_exe
            cmd = ""
            if comm.lower().startswith(("java", "python", "node")):
                try:
                    cmd = " ".join(psutil.Process(pid).cmdline())
                except psutil.Error:
                    pass
            nome = "o próprio Atlas" if pid == os.getpid() else nome_amigavel(comm, cmd)
            g = grupos.setdefault(nome, {"nome": nome, "cpu": 0.0, "mem_gb": 0.0})
            g["cpu"] += 100.0 * delta / max(espera, 0.01)
            g["mem_gb"] += rss / 1024 ** 3
        lista = [dict(g, cpu=round(g["cpu"]), mem_gb=round(g["mem_gb"], 1)) for g in grupos.values()]
        return sorted(lista, key=lambda g: (-g["cpu"], -g["mem_gb"]))

    def leitura(self) -> dict:
        t = self.temperaturas()
        carga = self.carga()
        return {"cpu_graus": t.get("cpu"), "temperaturas": t, "carga": carga,
                "nucleos": self.nucleos, "carga_frac": round(carga / self.nucleos, 2),
                "memoria": self.memoria()}
